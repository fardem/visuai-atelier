"""kie.ai client and account: envelope errors, lost answers, task states, submit limit, key handling."""

import json
import threading
import time

import httpx
import pytest
from pydantic import SecretStr

from visuai_atelier.kie.account import KieAccount
from visuai_atelier.kie.client import KieClient
from visuai_atelier.services import AccountError, ServiceError, SubmitOutcomeUnknown, TaskState

KEY = SecretStr("kie-secret-1234")
BASE = "https://api.kie.test"
PAYLOAD = {"model": "z-image", "input": {"prompt": "p", "aspect_ratio": "1:1"}}


def envelope(data=None, code=200, msg="success", status=200, **headers):
    return httpx.Response(status, json={"code": code, "msg": msg, "data": data}, headers=headers)


def client_for(*answers, waits=None, **kwargs):
    requests: list[httpx.Request] = []
    queue = list(answers)

    def handle(request):
        requests.append(request)
        answer = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(answer, Exception):
            raise answer
        return answer

    client = KieClient(BASE, KEY, transport=httpx.MockTransport(handle),
                       sleep=(waits if waits is not None else []).append, **kwargs)
    return client, requests


def test_submit_sends_model_and_input_and_returns_the_task_id():
    client, requests = client_for(envelope({"taskId": "t-1"}))
    assert client.submit_image(PAYLOAD) == "t-1"
    [request] = requests
    assert request.url == f"{BASE}/api/v1/jobs/createTask" and json.loads(request.content) == PAYLOAD
    assert request.headers["authorization"] == "Bearer kie-secret-1234"


@pytest.mark.parametrize("status", [200, 402])
def test_refusal_in_the_envelope_is_an_error(status):
    client, requests = client_for(envelope(None, 402, "Credits insufficient", status))
    with pytest.raises(ServiceError) as caught:
        client.submit_image(PAYLOAD)
    assert (caught.value.http_status, caught.value.code, caught.value.message) == (402, 402, "Credits insufficient")
    assert len(requests) == 1


def test_error_500_in_the_envelope_is_a_refusal():
    client, requests = client_for(envelope(None, 500, "server exception"))
    with pytest.raises(ServiceError):
        client.submit_image(PAYLOAD)
    assert len(requests) == 1


@pytest.mark.parametrize("answer", [
    httpx.Response(502, text="<html>bad gateway</html>"), httpx.Response(200, text="<html></html>"),
    envelope(None, 504, "gateway timeout", 504), envelope(None, 500, "server exception", 500),
    httpx.ReadTimeout("timeout"), envelope({}), envelope(None)])
def test_lost_answer_is_unknown_and_never_resent(answer):
    client, requests = client_for(answer)
    with pytest.raises(SubmitOutcomeUnknown):
        client.submit_image(PAYLOAD)
    assert len(requests) == 1


def test_connection_failure_before_sending_is_an_error():
    client, _ = client_for(httpx.ConnectError("refused"))
    with pytest.raises(ServiceError):
        client.submit_image(PAYLOAD)


def test_twenty_tasks_in_ten_seconds():
    now = [100.0]
    waits = []

    def sleep(seconds):
        waits.append(seconds)
        now[0] += seconds

    client, _ = client_for(envelope({"taskId": "t"}), monotonic=lambda: now[0])
    client._sleep = sleep
    for _ in range(20):
        client.submit_image(PAYLOAD)
        now[0] += 0.1
    assert waits == []
    client.submit_image(PAYLOAD)
    assert waits == [pytest.approx(8.0)]
    client.submit_image(PAYLOAD)
    assert waits[1] == pytest.approx(0.1)


def test_stop_ends_the_wait_for_a_slot_without_sending():
    requests, caught = [], []
    client = KieClient(BASE, KEY, transport=httpx.MockTransport(
        lambda request: (requests.append(request), envelope({"taskId": "t"}))[1]))
    for _ in range(20):
        client.submit_image(PAYLOAD)

    def submit():
        try:
            client.submit_image(PAYLOAD)
        except Exception as exc:
            caught.append(exc)

    threads = [threading.Thread(target=submit, daemon=True) for _ in range(3)]
    for thread in threads:
        thread.start()
    time.sleep(0.1)
    client.stop()
    for thread in threads:
        thread.join(2)
    assert len(requests) == 20 and [type(exc) for exc in caught] == [ServiceError] * 3
    assert {(exc.http_status, exc.message) for exc in caught} == {(0, "the app stopped before sending")}


@pytest.mark.parametrize("state", ["waiting", "queuing", "generating", "something new"])
def test_unfinished_states_are_processing(state):
    client, requests = client_for(envelope({"taskId": "t", "state": state}))
    assert client.get_task("t").status == "processing"
    assert requests[0].url == f"{BASE}/api/v1/jobs/recordInfo?taskId=t"


@pytest.mark.parametrize("result", [
    {"response": {"resultUrls": ["https://f.test/1.png", "https://f.test/2.png"]}},
    {"response": None, "resultJson": json.dumps({"resultUrls": ["https://f.test/1.png", "https://f.test/2.png"]})}])
def test_success_with_urls_and_credits(result):
    client, _ = client_for(envelope({"state": "success", "creditsConsumed": 4.5, **result}))
    state = client.get_task("t")
    assert (state.status, state.credits) == ("completed", 4.5)
    assert state.result_urls == ["https://f.test/1.png", "https://f.test/2.png"]


@pytest.mark.parametrize("result", ["", "{}", "not json", '{"resultUrls": []}', "[]"])
def test_success_without_a_file_has_no_urls(result):
    client, _ = client_for(envelope({"state": "success", "resultJson": result, "creditsConsumed": 1}))
    assert client.get_task("t") == TaskState("completed", [], 1)


def test_a_failure_without_a_reason_has_an_empty_message():
    client, _ = client_for(envelope({"state": "fail", "failMsg": None}))
    assert client.get_task("t").error.message == ""


@pytest.mark.parametrize("fail_code,code", [("422", 422), (500, 500), ("", None), (None, None)])
def test_failed_task_carries_the_message(fail_code, code):
    client, _ = client_for(envelope({"state": "fail", "failCode": fail_code, "failMsg": "blocked"}))
    state = client.get_task("t")
    assert (state.status, state.error.code, state.error.message) == ("failed", code, "blocked")


def test_status_is_read_again_after_429_in_the_envelope():
    waits = []
    client, requests = client_for(envelope(None, 429, "slow down"), envelope({"state": "waiting"}), waits=waits)
    assert client.get_task("t").status == "processing"
    assert len(requests) == 2 and waits == [2.0]


def test_rejected_key_is_reported_as_401():
    client, requests = client_for(envelope(None, 401, "You do not have access permissions"))
    with pytest.raises(ServiceError) as caught:
        client.get_task("t")
    assert caught.value.http_status == 401 and len(requests) == 1


def test_result_download_does_not_send_the_key(tmp_path):
    client, requests = client_for(httpx.Response(200, content=b"image"))
    client.download("https://files.test/1.png", tmp_path / "1.png")
    assert (tmp_path / "1.png").read_bytes() == b"image"
    assert "authorization" not in requests[0].headers


def account_for(answer):
    def handle(request):
        if isinstance(answer, Exception):
            raise answer
        return answer

    return KieAccount(BASE, KEY, transport=httpx.MockTransport(handle))


def test_balance():
    assert account_for(envelope(1046.22)).get_balance() == 1046.22


@pytest.mark.parametrize("answer", [
    envelope(None, 401, "no access"), httpx.Response(502, text="x"), httpx.ConnectError("refused"), envelope("12")])
def test_balance_error(answer):
    with pytest.raises(AccountError) as caught:
        account_for(answer).get_balance()
    assert "kie-secret" not in str(caught.value)


def test_price_differences_are_read_without_the_key():
    requests = []

    def handle(request):
        requests.append(request)
        rows = [{"modelDescription": "nano-banana-2-lite, 1k", "creditPrice": "99"}]
        return envelope({"total": 1, "records": rows})

    account = KieAccount(BASE, KEY, transport=httpx.MockTransport(handle))
    found = {difference.name: difference for difference in account.price_differences()}
    assert found["nano-banana-2-lite, 1k"].theirs == 99 and found["nano-banana-2-lite, 1k"].listed
    assert [request.url.host for request in requests] == ["api.kie.test"]
    assert "authorization" not in requests[0].headers


def test_estimates_use_the_prices_taken_over_from_the_list():
    changed = {}
    account = KieAccount(BASE, KEY, prices=lambda: changed)
    task = {"input": {"aspect_ratio": "16:9"}}
    assert account.estimate_cost("nano-banana-2-lite", task) == 4
    changed["nano-banana-2-lite"] = 5.5  # by a check while the app runs
    assert account.estimate_cost("nano-banana-2-lite", task) == 5.5


@pytest.mark.parametrize("answer", [httpx.Response(503), httpx.Response(200, text="<html>"), envelope({}),
                                    httpx.ConnectError("refused")])
def test_unreadable_price_list_is_an_account_error(answer):
    with pytest.raises(AccountError, match="price list not readable") as caught:
        account_for(answer).price_differences()
    assert "\n" not in str(caught.value)


def test_key_is_not_in_the_representation():
    assert "secret" not in repr(client_for(envelope())[0]) + repr(account_for(envelope()))


def test_veo_result_in_the_ordered_resolution_comes_first():
    result = {"resultUrls": ["https://f.test/720.mp4"], "data": {"result_urls": ["https://f.test/1080.mp4"]}}
    client, _ = client_for(envelope({"state": "success", "resultJson": json.dumps(result), "creditsConsumed": 35}))
    assert client.get_task("t").result_urls == ["https://f.test/1080.mp4"]
