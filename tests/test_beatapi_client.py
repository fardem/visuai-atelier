"""BeatAPI client and account against a fake that stores tasks and answers under their Idempotency-Key."""

import json
import threading
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr

from visuai_atelier.beatapi.account import BeatAccount
from visuai_atelier.beatapi.client import BeatClient
from visuai_atelier.jobs import MODEL_GONE_CODE
from visuai_atelier.services import AccountError, ServiceError, SubmitOutcomeUnknown

KEY = SecretStr("sk-secret-1234")
BASE = "https://api.beatapi.test"
PAYLOAD = {"model": "muse-image-2", "prompt": "ü"}


def error(status, code, **more):
    headers = {"Retry-After": str(more["retry_after_seconds"])} if "retry_after_seconds" in more else {}
    body = {"code": code, "message": "m", "retryable": False, "request_id": "r-1"} | more
    return httpx.Response(status, json={"error": body}, headers=headers)


class Fake:
    """One step of the script per request: "ok"; "lost", the task is created and the connection breaks; "gone", the
    connection breaks before the request arrives; or an answer."""

    def __init__(self, *script):
        self.script, self.tasks, self.stored, self.requests = list(script), [], {}, []

    def __call__(self, request):
        self.requests.append(request)
        step = self.script.pop(0) if self.script else "ok"
        if isinstance(step, Exception):
            raise step
        if isinstance(step, httpx.Response):
            return step
        if step == "gone":
            raise httpx.ReadTimeout("t")
        key = request.headers["idempotency-key"]
        if key in self.stored:
            body, answer = self.stored[key]
            if body != request.content:
                return error(409, "idempotency_conflict")
        else:
            self.tasks.append(json.loads(request.content))
            answer = {"data": {"id": f"task_{len(self.tasks)}", "status": "queued"}}
            self.stored[key] = (request.content, answer)
        if step == "lost":
            raise httpx.RemoteProtocolError("cut")
        return httpx.Response(201, json=answer)


def make(*script):
    fake, waits = Fake(*script), []
    return BeatClient(BASE, KEY, transport=httpx.MockTransport(fake), sleep=waits.append), fake, waits


@pytest.mark.parametrize("script, waits", [
    (["ok"], []), (["lost"], [2]), (["gone"], [2]), (["lost", "gone"], [2, 5]),
    ([httpx.Response(502, text="<html>")], [2]), ([httpx.Response(524, text="x")], [2]),
    ([httpx.Response(504, json={"error": {"code": "timeout", "message": "x"}})], [2]),
    ([httpx.Response(502, json={"error": {"code": 502, "message": "x"}})], [2]),
    (["lost", error(409, "idempotency_conflict"), error(409, "idempotency_conflict")], [2, 5, 10]),
    ([error(429, "rate_limit_exceeded", retry_after_seconds=45)], [45]),
    (["lost", error(429, "rate_limit_exceeded", retry_after_seconds=90)], [2, 60]),
    (["lost", httpx.ConnectError("down")], [2, 5]),
])
def test_one_task_and_its_id(script, waits):
    client, fake, slept = make(*script)
    assert client.submit_image(PAYLOAD) == "task_1" and len(fake.tasks) == 1 and slept == waits
    assert len({(r.content, r.headers["idempotency-key"]) for r in fake.requests}) == 1


def test_equal_images_have_keys_of_their_own():
    client, fake, _ = make()
    assert [client.submit_image(PAYLOAD), client.submit_image(PAYLOAD)] == ["task_1", "task_2"]
    assert len({r.headers["idempotency-key"] for r in fake.requests}) == 2


@pytest.mark.parametrize("answer, status, code", [
    (error(400, "bad_request"), 400, "bad_request"), (error(402, "insufficient_credits"), 402, "insufficient_credits"),
    (error(403, "forbidden"), 403, "forbidden"), (error(410, MODEL_GONE_CODE), 410, "model_retired"),
    (error(503, "processing_unavailable"), 503, "processing_unavailable"),
    (httpx.Response(403, text="error code: 1010"), 403, None)])
def test_refusal_is_an_error_and_not_repeated(answer, status, code):
    client, fake, slept = make(answer)
    with pytest.raises(ServiceError) as caught:
        client.submit_video(PAYLOAD)
    assert (caught.value.http_status, caught.value.code) == (status, code) and len(fake.requests) == 1 and not slept


@pytest.mark.parametrize("script, tries", [
    ([error(500, "internal_error")], 1), ([httpx.Response(500, text="<html>")], 1),
    ([httpx.Response(500, json={"error": {"code": "internal", "message": "x"}})], 1),
    (["lost", error(402, "insufficient_credits")], 2), (["gone"] * 5, 5), ([httpx.Response(201, text="x")] * 5, 5)])
def test_unknown(script, tries):
    client, fake, _ = make(*script)
    with pytest.raises(SubmitOutcomeUnknown):
        client.submit_image(PAYLOAD)
    assert len(fake.requests) == tries


@pytest.mark.parametrize("script, text, connection", [
    ([httpx.Response(500, text="<html>")], "HTTP 500: Internal Server Error", False),
    ([error(500, "internal_error")], "HTTP 500, code internal_error", False),
    ([httpx.Response(502, text="<html>")] * 5, "unclear answer from BeatAPI (HTTP 502: Bad Gateway)", False),
    (["gone"] * 5, "no answer from BeatAPI", True),
    (["gone", error(402, "insufficient_credits")], "asked again: HTTP 402, code insufficient_credits", False),
    (["gone", *[httpx.Response(502, text="<html>")] * 4], "unclear answer from BeatAPI", False)])
def test_unknown_names_only_what_is_known(script, text, connection):
    client, *_ = make(*script)
    with pytest.raises(SubmitOutcomeUnknown) as caught:
        client.submit_image(PAYLOAD)
    assert text in str(caught.value) and "None" not in str(caught.value)
    assert isinstance(caught.value.__cause__, httpx.TransportError) == connection


def test_rate_limit_to_the_end_is_an_error():
    client, fake, _ = make(*[error(429, "rate_limit_exceeded", retry_after_seconds=1)] * 5)
    with pytest.raises(ServiceError) as caught:
        client.submit_image(PAYLOAD)
    assert caught.value.http_status == 429 and fake.tasks == []


def test_no_further_try_after_three_minutes():
    fake, now = Fake(*["gone"] * 5), [0.0]

    def answer(request):
        now[0] += 60  # the time until the client gives up on an answer
        return fake(request)

    client = BeatClient(BASE, KEY, transport=httpx.MockTransport(answer), monotonic=lambda: now[0],
                        sleep=lambda seconds: now.__setitem__(0, now[0] + seconds))
    with pytest.raises(SubmitOutcomeUnknown):
        client.submit_image(PAYLOAD)
    assert len(fake.requests) == 3 and now[0] < 190


@pytest.mark.parametrize("step, error_class", [
    ("gone", SubmitOutcomeUnknown), (error(429, "rate_limit_exceeded", retry_after_seconds=60), ServiceError)])
def test_stop_ends_the_wait(step, error_class):
    waiting = threading.Event()

    def answer(request):
        waiting.set()
        return Fake(step)(request)

    client, caught = BeatClient(BASE, KEY, transport=httpx.MockTransport(answer)), []

    def submit():
        try:
            client.submit_image(PAYLOAD)
        except Exception as exc:
            caught.append(type(exc))

    thread = threading.Thread(target=submit)
    thread.start()
    assert waiting.wait(5)
    client.stop()
    thread.join(5)
    assert not thread.is_alive() and caught == [error_class]


def test_not_sent():
    client, fake, slept = make(httpx.ConnectError("down"))
    with pytest.raises(ServiceError):
        client.submit_image(PAYLOAD)
    assert not slept


def state(**data):
    client, _, _ = make(httpx.Response(200, json={"data": {"id": "t", "request_id": "r-2"} | data}))
    return client.get_task("t")


def test_states():
    assert [state(status=s).status for s in ("queued", "processing", "editing")] == ["processing"] * 3
    done = state(status="succeeded", usage={"credits_settled": 0.035},
                 output={"media": [{"type": "image", "url": "https://media.beatapi.io/0.png"}], "url": "x"})
    assert (done.status, done.result_urls, done.credits) == ("completed", ["https://media.beatapi.io/0.png"], 0.035)
    empty = state(status="succeeded", output=None, usage={"credits_settled": 0.01})
    assert (empty.status, empty.result_urls, empty.credits, empty.error) == ("completed", [], 0.01, None)
    assert state(status="failed").error.message == ""
    bad = state(status="failed", error_code="content_policy_violation", error_message="blocked",
                usage={"credits_settled": 0.01})
    assert (bad.status, bad.credits, bad.error.code, bad.error.request_id) == (
        "failed", 0.01, "content_policy_violation", "r-2")


def test_reading_a_task_is_repeated_only_where_it_can_help():
    done = httpx.Response(200, json={"data": {"status": "succeeded", "output": {"media": [{"url": "https://x/0.png"}]}}})
    client, fake, slept = make(error(500, "internal_error"), error(429, "rate_limit_exceeded", retry_after_seconds=7), done)
    assert client.get_task("t").status == "completed" and slept == [2, 7]
    client, fake, _ = make(error(404, "task_not_found"))
    with pytest.raises(ServiceError):
        client.get_task("t")
    assert len(fake.requests) == 1


def account(answer, **more):
    return BeatAccount(BASE, KEY, transport=httpx.MockTransport(lambda request: answer), **more)


def test_balance():
    assert account(httpx.Response(200, json={"data": {"credit_balance": -1.25}})).get_balance() == -1.25
    for answer in (error(401, "invalid_api_key"), httpx.Response(200, json={"data": {}}),
                   httpx.Response(200, text="x")):
        with pytest.raises(AccountError):
            account(answer).get_balance()


def test_estimate_and_price_list():
    listed = httpx.Response(200, text=(Path(__file__).parent / "data" / "beatapi_pricing.json").read_text())
    assert account(listed).price_differences() == []
    changed = {"muse-image-2-image": 0.01}
    assert account(listed, prices=lambda: changed).estimate_cost("muse-image-2", {}) == 0.01
    with pytest.raises(AccountError, match="price list not readable"):
        account(httpx.Response(503, text="x")).price_differences()


def test_the_price_list_is_read_without_the_key():
    sent = []

    def answer(request):
        sent.append(request)
        return httpx.Response(200, json={"data": {"groups": [], "credit_balance": 1}})

    reader = BeatAccount(BASE, KEY, transport=httpx.MockTransport(answer))
    reader.get_balance()
    with pytest.raises(AccountError):
        reader.price_differences()
    assert ["authorization" in request.headers for request in sent] == [True, False]


def test_the_schemas_are_read_without_the_key():
    sent, schema = [], {"properties": {"prompt": {"type": "string"}}, "required": ["prompt"]}
    listed = [{"id": f"some-{kind}", "media_type": kind, "input_schema": schema} for kind in ("image", "video", "audio")]

    def reader(*answers):
        script = iter(answers)

        def answer(request):
            sent.append(request)
            return next(script)

        return BeatAccount(BASE, KEY, transport=httpx.MockTransport(answer))

    found = reader(httpx.Response(200, json={"data": {"object": "list", "data": listed}})).model_schemas()
    assert found == {"some-image": schema, "some-video": schema}
    assert [request.url.path for request in sent] == ["/v1/media/models"] and "authorization" not in sent[0].headers
    for wrong in (httpx.Response(200, text="<html>"), httpx.Response(503, text="x"), httpx.Response(200, json={"data": listed}),
                  httpx.Response(200, json={"data": {"data": [{"id": "a", "media_type": "image", "input_schema": {}}]}}),
                  httpx.Response(200, json={"data": {"data": []}})):
        with pytest.raises(AccountError, match="model list not readable"):
            reader(wrong).model_schemas()


def test_the_key_stands_in_no_description():
    client, _, _ = make()
    assert KEY.get_secret_value() not in repr(client) + repr(account(None))
