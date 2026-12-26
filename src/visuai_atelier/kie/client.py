"""kie.ai REST client: create tasks, poll them, download results.

Every answer is an envelope `{code, msg, data}`, and an error can come with HTTP 200. Creating a task is billed
and never retried; if the answer was lost, the outcome is unknown (SubmitOutcomeUnknown).
"""

import json
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
from pydantic import SecretStr

from ..services import (GET_ATTEMPTS, MAX_DOWNLOAD_BYTES, MAX_WAIT_SECONDS, NOT_SENT, RETRYABLE_STATUS, FileDownloader,
                        ServiceError, SubmitOutcomeUnknown, TaskState)

# kie.ai refuses more than 20 new tasks per 10 seconds and account.
SUBMIT_LIMIT = 20
SUBMIT_WINDOW_SECONDS = 10.0


def open_http(base_url: str, api_key: SecretStr, transport: httpx.BaseTransport | None, timeout: float) -> httpx.Client:
    return httpx.Client(base_url=base_url.rstrip("/"), transport=transport, timeout=timeout,
                        headers={"Authorization": f"Bearer {api_key.get_secret_value()}"})


def read_envelope(response: httpx.Response) -> dict[str, Any] | None:
    """The answer as a dict with an integer `code`; None for anything else, e.g. a gateway's HTML page."""
    try:
        body = response.json()
    except ValueError:
        return None
    return body if isinstance(body, dict) and isinstance(body.get("code"), int) else None


def envelope_error(response: httpx.Response, body: dict[str, Any] | None) -> ServiceError:
    """The error of an answer; `http_status` is the envelope's code, which says more than HTTP 200."""
    retry_after = None
    try:
        retry_after = float(response.headers["retry-after"])
    except (KeyError, ValueError):
        pass
    if body is None:
        return ServiceError(response.status_code, message=response.reason_phrase or "request failed",
                            retry_after=retry_after)
    return ServiceError(body["code"], body["code"], str(body.get("msg") or "request failed"), retry_after=retry_after)


class KieClient:
    poll_interval = 5.0  # images take 20 seconds and more

    def __init__(
        self,
        base_url: str,
        api_key: SecretStr,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 60.0,
        sleep: Callable[[float], object] | None = None,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._stopping = threading.Event()
        self._sleep = sleep or self._stopping.wait  # wakes up at once on stop()
        self._monotonic = monotonic
        self._api = open_http(base_url, api_key, transport, timeout)
        self._downloader = FileDownloader(transport, timeout, self._sleep)
        self._submit_lock = threading.Lock()
        self._submitted: deque[float] = deque(maxlen=SUBMIT_LIMIT)

    def __repr__(self) -> str:
        return f"KieClient({self._api.base_url})"

    def stop(self) -> None:
        """End the waits; a task that waits for its slot is not sent."""
        self._stopping.set()

    def close(self) -> None:
        self._api.close()
        self._downloader.close()

    def _wait_for_slot(self) -> None:
        with self._submit_lock:
            if len(self._submitted) == SUBMIT_LIMIT:
                wait = self._submitted[0] + SUBMIT_WINDOW_SECONDS - self._monotonic()
                if wait > 0:
                    self._sleep(wait)
            if self._stopping.is_set():
                raise ServiceError(http_status=0, message="the app stopped before sending")
            self._submitted.append(self._monotonic())

    def submit_image(self, payload: dict[str, Any]) -> str:
        """Create one task from `{model, input}` and return its id. Never retried."""
        self._wait_for_slot()
        try:
            response = self._api.post("/api/v1/jobs/createTask", json=payload)
        except NOT_SENT as exc:
            raise ServiceError(http_status=0, message=f"connection failed: {exc}") from exc
        except httpx.TransportError as exc:
            raise SubmitOutcomeUnknown(f"no answer from kie.ai: {exc}") from exc
        body = read_envelope(response)
        if response.status_code >= 500 or (body is None and response.is_success):
            # kie.ai refuses with HTTP 200 and a code in the envelope. Here a gateway answered: the task may exist.
            raise SubmitOutcomeUnknown(f"unclear answer from kie.ai (HTTP {response.status_code}): "
                                       f"{envelope_error(response, body).message}")
        if body is None or body["code"] != 200:
            raise envelope_error(response, body)
        data = body.get("data")
        task_id = data.get("taskId") if isinstance(data, dict) else None
        if not isinstance(task_id, str) or not task_id:
            raise SubmitOutcomeUnknown("kie.ai accepted the request but sent no task id")
        return task_id

    submit_video = submit_image  # one address for all kinds

    def get_task(self, task_id: str) -> TaskState:
        """Read a task's state; retries 429 and gateway errors up to three attempts."""
        error: ServiceError | None = None
        for attempt in range(GET_ATTEMPTS):
            if attempt:
                wait = error.retry_after if error and error.retry_after is not None else 2.0**attempt
                if self._sleep(min(wait, MAX_WAIT_SECONDS)):  # stop() was called
                    break
            try:
                response = self._api.get("/api/v1/jobs/recordInfo", params={"taskId": task_id})
            except httpx.TransportError as exc:
                error = ServiceError(http_status=0, message=f"connection failed: {exc}")
                continue
            body = read_envelope(response)
            if body is not None and body["code"] == 200 and isinstance(body.get("data"), dict):
                return _task_state(body["data"])
            error = envelope_error(response, body)
            if error.http_status not in RETRYABLE_STATUS:
                break
        raise error

    def download(self, url: str, dest: Path, max_bytes: int = MAX_DOWNLOAD_BYTES) -> Path:
        return self._downloader.download(url, dest, max_bytes)


def _result_urls(data: dict[str, Any]) -> list[str]:
    sources = [data.get("response")]
    try:
        sources.append(json.loads(data.get("resultJson") or "{}"))
    except (TypeError, ValueError):
        pass
    # Veo in 1080p and 4K: resultUrls holds the 720p clip, data.result_urls the one that was ordered.
    ordered = [source["data"] for source in sources if isinstance(source, dict) and isinstance(source.get("data"), dict)]
    lists = [source.get("result_urls") for source in ordered]
    lists += [source.get("resultUrls") for source in sources if isinstance(source, dict)]
    for urls in lists:
        if isinstance(urls, list) and urls:
            return [url for url in urls if isinstance(url, str)]
    return []


def _task_state(data: dict[str, Any]) -> TaskState:
    credits = data.get("creditsConsumed")
    credits = float(credits) if isinstance(credits, int | float) else None
    state = data.get("state")
    if state == "success":
        return TaskState("completed", _result_urls(data), credits)
    if state == "fail":
        code = data.get("failCode")
        code = int(code) if isinstance(code, int) or (isinstance(code, str) and code.isdecimal()) else None
        return TaskState("failed", [], credits, ServiceError(200, code, str(data.get("failMsg") or "")))
    return TaskState("processing", [], credits)
