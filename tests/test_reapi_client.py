import json

import httpx
import pytest
from pydantic import SecretStr

from visuai_atelier.reapi.client import ReapiClient
from visuai_atelier.services import ServiceError, SubmitOutcomeUnknown, TaskState

BASE = "https://api.reapi.test/v1"
KEY = "sk-test-123"
PAYLOAD = {"model": "gpt-image-2.6-sunburst", "prompt": "a lighthouse", "size": "1920x1088", "n": 1}


class Recorder:
    """MockTransport handler that answers from a list and records every request."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def make_client(recorder: Recorder, sleeps: list | None = None) -> ReapiClient:
    return ReapiClient(
        BASE,
        SecretStr(KEY),
        transport=httpx.MockTransport(recorder),
        sleep=(sleeps.append if sleeps is not None else lambda seconds: None),
    )


def error_body(code: int, message: str, request_id: str = "req_abc") -> dict:
    return {"error": {"code": code, "message": message, "request_id": request_id}}


def accepted(task_id: str = "task_01") -> httpx.Response:
    return httpx.Response(200, json={"id": task_id, "model": PAYLOAD["model"], "status": "processing", "created_at": 1})


def test_submit_returns_task_id():
    recorder = Recorder(accepted("task_42"))
    assert make_client(recorder).submit_image(PAYLOAD) == "task_42"
    request = recorder.requests[0]
    assert request.method == "POST"
    assert str(request.url) == f"{BASE}/images/generations"
    assert json.loads(request.content) == PAYLOAD


def test_submit_sends_bearer():
    recorder = Recorder(accepted())
    make_client(recorder).submit_image(PAYLOAD)
    assert recorder.requests[0].headers["authorization"] == f"Bearer {KEY}"


def test_submit_400_parsed():
    recorder = Recorder(httpx.Response(400, json=error_body(20003, "Invalid parameter value: size", "req_1")))
    with pytest.raises(ServiceError) as info:
        make_client(recorder).submit_image(PAYLOAD)
    error = info.value
    assert (error.http_status, error.code, error.request_id) == (400, 20003, "req_1")
    assert "size" in error.message


def test_submit_402_insufficient():
    recorder = Recorder(httpx.Response(402, json=error_body(30001, "Insufficient credits")))
    with pytest.raises(ServiceError) as info:
        make_client(recorder).submit_image(PAYLOAD)
    assert (info.value.http_status, info.value.code) == (402, 30001)


def test_submit_429_not_retried():
    recorder = Recorder(
        httpx.Response(429, json=error_body(50001, "Rate limit exceeded"), headers={"Retry-After": "7"}), accepted()
    )
    with pytest.raises(ServiceError) as info:
        make_client(recorder).submit_image(PAYLOAD)
    assert len(recorder.requests) == 1
    assert info.value.retry_after == 7.0


def test_submit_500_not_retried():
    recorder = Recorder(httpx.Response(500, json=error_body(60099, "Internal error")), accepted())
    with pytest.raises(ServiceError):
        make_client(recorder).submit_image(PAYLOAD)
    assert len(recorder.requests) == 1


def test_submit_non_json_error_body():
    recorder = Recorder(httpx.Response(502, text="<html>Bad gateway</html>"))
    with pytest.raises(SubmitOutcomeUnknown, match="HTTP 502"):
        make_client(recorder).submit_image(PAYLOAD)


@pytest.mark.parametrize("answer", [
    httpx.Response(502, text="<html>Bad gateway</html>"), httpx.Response(504), httpx.Response(520, text="unknown error"),
    httpx.Response(503, json=["busy"]), httpx.Response(500, json={"error": None}),
    httpx.Response(504, json={"error": "upstream request timeout"}),
    httpx.Response(502, json={"error": {"message": "Bad gateway"}}),
    httpx.Response(504, json={"error": {"code": "504", "message": "A server error has occurred"}}),
    httpx.Response(502, json={"error": {"code": 502, "message": "Bad gateway"}})])
def test_a_gateway_answer_to_a_submit_is_unknown(answer):
    recorder = Recorder(answer, accepted())
    with pytest.raises(SubmitOutcomeUnknown):
        make_client(recorder).submit_image(PAYLOAD)
    assert len(recorder.requests) == 1


@pytest.mark.parametrize("answer,code", [
    (httpx.Response(500, json=error_body(60099, "Internal error")), 60099),
    (httpx.Response(503, json=error_body(70001, "Upstream temporarily unavailable")), 70001),
    (httpx.Response(403, text="<html>Forbidden</html>"), None)])
def test_a_refusal_by_reapi_stays_a_refusal(answer, code):
    with pytest.raises(ServiceError) as info:
        make_client(Recorder(answer)).submit_image(PAYLOAD)
    assert (info.value.http_status, info.value.code) == (answer.status_code, code)


def test_submit_timeout_is_unknown():
    recorder = Recorder(httpx.ReadTimeout("read timed out"), accepted())
    with pytest.raises(SubmitOutcomeUnknown):
        make_client(recorder).submit_image(PAYLOAD)
    assert len(recorder.requests) == 1


def test_submit_dropped_connection_is_unknown():
    recorder = Recorder(httpx.RemoteProtocolError("server disconnected"))
    with pytest.raises(SubmitOutcomeUnknown):
        make_client(recorder).submit_image(PAYLOAD)


def test_submit_200_without_id_is_unknown():
    recorder = Recorder(httpx.Response(200, text="not json"))
    with pytest.raises(SubmitOutcomeUnknown):
        make_client(recorder).submit_image(PAYLOAD)


def test_submit_reads_the_id_from_any_success():
    recorder = Recorder(httpx.Response(202, json={"id": "task_7", "status": "processing"}))
    assert make_client(recorder).submit_image(PAYLOAD) == "task_7"


def test_submit_connect_error_is_reapi_error():
    # The connection was never made, so nothing was sent and nothing billed.
    recorder = Recorder(httpx.ConnectError("connection refused"))
    with pytest.raises(ServiceError) as info:
        make_client(recorder).submit_image(PAYLOAD)
    assert not isinstance(info.value, SubmitOutcomeUnknown)
    assert info.value.http_status == 0


def test_get_task_processing():
    recorder = Recorder(httpx.Response(200, json={"id": "t", "status": "processing", "output": None, "usage": {"credits": 0}}))
    state = make_client(recorder).get_task("t")
    assert state == TaskState(status="processing", result_urls=[], credits=0, error=None)
    assert str(recorder.requests[0].url) == f"{BASE}/tasks/t"


def test_get_task_completed():
    body = {
        "id": "t",
        "status": "completed",
        "output": {"image_urls": ["https://cdn.reapi.test/0.png", "https://cdn.reapi.test/1.png"]},
        "usage": {"credits": 20},
        "error": None,
    }
    state = make_client(Recorder(httpx.Response(200, json=body))).get_task("t")
    assert state.status == "completed"
    assert state.result_urls == ["https://cdn.reapi.test/0.png", "https://cdn.reapi.test/1.png"]
    assert state.credits == 20
    assert state.error is None


def test_get_task_failed_has_error():
    body = {"id": "t", "status": "failed", "output": None, "usage": {"credits": 0},
            "error": {"code": 80006, "message": "Request violates content policy"}}
    state = make_client(Recorder(httpx.Response(200, json=body))).get_task("t")
    assert state.status == "failed"
    assert state.error.code == 80006
    assert "content policy" in state.error.message


@pytest.mark.parametrize("answer", [
    httpx.Response(200, text="<html>Checking your browser</html>"), httpx.Response(200, text="null"), httpx.Response(200, json=[1]),
    httpx.Response(200, json={})])
def test_an_unreadable_status_is_a_service_error(answer):
    with pytest.raises(ServiceError) as info:
        make_client(Recorder(answer)).get_task("t")
    assert info.value.http_status == 200


def test_an_error_as_text_is_the_message():
    body = {"id": "t", "status": "failed", "output": "none", "usage": 3, "error": "blocked"}
    state = make_client(Recorder(httpx.Response(200, json=body))).get_task("t")
    assert (state.status, state.result_urls, state.credits) == ("failed", [], None)
    assert (state.error.message, state.error.code, state.error.request_id) == ("blocked", None, None)


@pytest.mark.parametrize("error,message,code,request_id", [
    ({"code": "80006", "message": None, "request_id": 7}, "", None, None),
    ({"code": 80006, "request_id": "req_7"}, "", 80006, "req_7")])
def test_an_error_without_a_message_has_none(error, message, code, request_id):
    body = {"id": "t", "status": "failed", "error": error, "output": {"image_urls": [None, 1]}, "usage": {"credits": "2"}}
    state = make_client(Recorder(httpx.Response(200, json=body))).get_task("t")
    assert (state.error.message, state.error.code, state.error.request_id) == (message, code, request_id)
    assert (state.result_urls, state.credits) == ([], None)


def test_get_task_429_waits_and_retries():
    sleeps: list[float] = []
    ok = httpx.Response(200, json={"id": "t", "status": "processing", "usage": {"credits": 0}})
    recorder = Recorder(
        httpx.Response(429, json=error_body(50001, "Rate limit"), headers={"Retry-After": "3"}),
        httpx.Response(503, text="unavailable"),
        ok,
    )
    assert make_client(recorder, sleeps).get_task("t").status == "processing"
    assert len(recorder.requests) == 3
    assert sleeps[0] == 3.0


def test_get_task_gives_up_after_three_attempts():
    recorder = Recorder(*[httpx.Response(429, json=error_body(50001, "Rate limit")) for _ in range(3)])
    with pytest.raises(ServiceError):
        make_client(recorder, []).get_task("t")
    assert len(recorder.requests) == 3


def test_get_task_404_not_retried():
    recorder = Recorder(httpx.Response(404, json=error_body(40001, "Task not found")))
    with pytest.raises(ServiceError) as info:
        make_client(recorder, []).get_task("t")
    assert info.value.code == 40001
    assert len(recorder.requests) == 1


def test_download_streams_to_file(tmp_path):
    recorder = Recorder(httpx.Response(200, content=b"\x89PNG fake image bytes"))
    dest = make_client(recorder).download("https://cdn.reapi.test/media/0.png", tmp_path / "out.png")
    assert dest.read_bytes() == b"\x89PNG fake image bytes"
    assert list(tmp_path.iterdir()) == [dest]


def test_download_does_not_send_api_key(tmp_path):
    recorder = Recorder(httpx.Response(200, content=b"x"))
    make_client(recorder).download("https://cdn.reapi.test/media/0.png", tmp_path / "out.png")
    assert "authorization" not in recorder.requests[0].headers


def test_download_error_leaves_no_file(tmp_path):
    recorder = Recorder(httpx.Response(404, text="gone"))
    with pytest.raises(ServiceError):
        make_client(recorder).download("https://cdn.reapi.test/media/0.png", tmp_path / "out.png")
    assert list(tmp_path.iterdir()) == []


def test_api_key_not_in_repr():
    client = make_client(Recorder())
    assert KEY not in repr(client)


def test_download_network_error_is_reapi_error(tmp_path):
    recorder = Recorder(*(httpx.ReadError("connection reset") for _ in range(3)))
    with pytest.raises(ServiceError):
        make_client(recorder).download("https://cdn.reapi.test/media/0.png", tmp_path / "out.png")
    assert list(tmp_path.iterdir()) == []


def test_download_retries_transient_errors(tmp_path):
    sleeps: list[float] = []
    recorder = Recorder(httpx.ReadError("reset"), httpx.Response(503), httpx.Response(200, content=b"ok"))
    dest = make_client(recorder, sleeps).download("https://cdn.reapi.test/media/0.png", tmp_path / "out.png")
    assert dest.read_bytes() == b"ok"
    assert len(recorder.requests) == 3
    assert len(sleeps) == 2
    assert list(tmp_path.iterdir()) == [dest]


def test_download_not_found_is_not_retried(tmp_path):
    recorder = Recorder(httpx.Response(404), httpx.Response(200, content=b"ok"))
    with pytest.raises(ServiceError):
        make_client(recorder).download("https://cdn.reapi.test/media/0.png", tmp_path / "out.png")
    assert len(recorder.requests) == 1


def redirect(location: str) -> httpx.Response:
    return httpx.Response(302, headers={"location": location})


def addresses(recorder: Recorder) -> list[str]:
    return [str(request.url) for request in recorder.requests]


@pytest.mark.parametrize("location, target", [
    ("https://files.example/b.png?sig=1", "https://files.example/b.png?sig=1"),
    ("https://files.example:8443/b.png", "https://files.example:8443/b.png"),
    ("/b.png", "https://cdn.reapi.test/b.png")])
def test_download_follows_a_redirect_to_a_public_address(tmp_path, location, target):
    recorder = Recorder(redirect(location), httpx.Response(200, content=b"x"))
    dest = make_client(recorder).download("https://cdn.reapi.test/a.png", tmp_path / "out.png")
    assert dest.read_bytes() == b"x"
    assert addresses(recorder) == ["https://cdn.reapi.test/a.png", target]


@pytest.mark.parametrize("location, host", [
    ("https://192.168.1.5/x?sig=secret", "192.168.1.5"), ("https://[::ffff:10.0.0.5]/x?sig=secret", "::ffff:10.0.0.5"),
    ("https://nas.local/x?sig=secret", "nas.local"), ("https://nas/x?sig=secret", "nas"),
    ("//127.0.0.1/x?sig=secret", "127.0.0.1"), ("http://cdn.reapi.test/x?sig=secret", "http://cdn.reapi.test")])
def test_download_stops_at_a_redirect_that_is_not_public(tmp_path, location, host):
    recorder = Recorder(redirect("https://files.example/b.png"), redirect(location))
    with pytest.raises(ServiceError) as info:
        make_client(recorder).download("https://cdn.reapi.test/a.png", tmp_path / "out.png")
    assert addresses(recorder) == ["https://cdn.reapi.test/a.png", "https://files.example/b.png"]
    assert "download refused, no public https address" in str(info.value) and host in str(info.value)
    assert "secret" not in str(info.value)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("url", ["http://10.0.0.1/a.png", "https://10.0.0.1/a.png", "https://localhost/a.png",
                                 "https://nas/a.png"])
def test_download_checks_the_first_address(tmp_path, url):
    recorder = Recorder()
    with pytest.raises(ServiceError, match="download refused"):
        make_client(recorder).download(url, tmp_path / "out.png")
    assert recorder.requests == [] and list(tmp_path.iterdir()) == []


def test_download_uses_https_for_a_first_address_with_http(tmp_path):
    recorder = Recorder(httpx.Response(200, content=b"x"))
    dest = make_client(recorder).download("http://cdn.reapi.test/a.png?u=http://x", tmp_path / "out.png")
    assert dest.read_bytes() == b"x"
    assert addresses(recorder) == ["https://cdn.reapi.test/a.png?u=http://x"]


def test_submit_video_and_read_its_result():
    done = httpx.Response(200, json={"id": "v1", "status": "completed", "usage": {"credits": 19},
                                     "output": {"video_urls": ["https://cdn.reapi.test/v.mp4"]}})
    recorder = Recorder(accepted("v1"), done)
    client = make_client(recorder)
    assert client.submit_video({"model": "pixverse-v6"}) == "v1"
    assert recorder.requests[0].url.path == "/v1/videos/generations"
    assert client.get_task("v1") == TaskState("completed", ["https://cdn.reapi.test/v.mp4"], 19)
