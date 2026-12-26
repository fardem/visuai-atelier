"""BeatAPI REST client; a create whose answer was lost is repeated only with the same Idempotency-Key and the same
bytes, for which BeatAPI gives the stored answer again."""

import json
import logging
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
from pydantic import SecretStr

from ..services import (GET_ATTEMPTS, MAX_DOWNLOAD_BYTES, MAX_WAIT_SECONDS, NOT_SENT, RETRYABLE_STATUS, FileDownloader,
                        ServiceError, SubmitOutcomeUnknown, TaskState)

logger = logging.getLogger("visuai_atelier.beatapi")

RESEND_WAITS = (2.0, 5.0, 10.0, 20.0)  # between the tries of one create; 409 while the first request still runs
MAX_CREATE_SECONDS = 180.0  # no further try of a create after this time
MAX_RATE_WAIT_SECONDS = 60.0  # the rate limit counts tasks per minute


def open_http(base_url: str, api_key: SecretStr, transport: httpx.BaseTransport | None, timeout: float) -> httpx.Client:
    return httpx.Client(base_url=base_url.rstrip("/"), transport=transport, timeout=timeout,
                        headers={"Authorization": f"Bearer {api_key.get_secret_value()}"})


def answer_part(response: httpx.Response, name: str) -> dict[str, Any]:
    """`data` or `error` of an answer; empty for anything else, e.g. a gateway's HTML page."""
    try:
        body = response.json()
    except ValueError:
        return {}
    part = body.get(name) if isinstance(body, dict) else None
    return part if isinstance(part, dict) else {}


def answer_error(response: httpx.Response) -> ServiceError:
    error = answer_part(response, "error")
    try:
        retry_after = float(response.headers["retry-after"])
    except (KeyError, ValueError):
        retry_after = None
    return ServiceError(response.status_code, error.get("code"),
                        error.get("message") or response.reason_phrase or "request failed",
                        error.get("request_id"), retry_after)


class BeatClient:
    poll_interval = 5.0  # BeatAPI asks for 5 s with images and 8 s with clips; reading a task has no rate limit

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

    def __repr__(self) -> str:
        return f"BeatClient({self._api.base_url})"

    def stop(self) -> None:
        """End the waits; a create that is being repeated gives up."""
        self._stopping.set()

    def close(self) -> None:
        self._api.close()
        self._downloader.close()

    def submit_image(self, payload: dict[str, Any]) -> str:
        return self._create("/v1/images/tasks", payload)

    def submit_video(self, payload: dict[str, Any]) -> str:
        return self._create("/v1/videos/tasks", payload)

    def _create(self, path: str, payload: dict[str, Any]) -> str:
        """Create one task and return its id. Every call has its own key: the images of a job have equal payloads."""
        body = json.dumps(payload, ensure_ascii=False).encode()  # BeatAPI compares the tries byte by byte
        headers = {"Content-Type": "application/json", "Idempotency-Key": uuid.uuid4().hex}
        deadline = self._monotonic() + MAX_CREATE_SECONDS
        lost = ""  # why a task may exist although its id is unknown
        cause: Exception | None = None  # the broken connection behind `lost`
        refused: ServiceError | None = None
        for wait in (*RESEND_WAITS, None):
            try:
                response = self._api.post(path, content=body, headers=headers)
            except NOT_SENT as exc:
                if not lost:
                    raise ServiceError(http_status=0, message=f"connection failed: {exc}") from exc
            except httpx.TransportError as exc:
                lost, cause = f"no answer from BeatAPI: {exc}", exc
            else:
                task_id = answer_part(response, "data").get("id") if response.is_success else None
                if isinstance(task_id, str) and task_id:
                    return task_id
                refused = answer_error(response)
                own = refused.code and refused.request_id  # in every error of BeatAPI, not in those of a gateway
                if refused.http_status == 500:
                    # Only 2xx answers are stored under the key: if a task exists, a repeat would create a second one.
                    request = f" (request_id {refused.request_id})" if refused.request_id else ""
                    raise SubmitOutcomeUnknown(f"{refused}{request}")
                elif (response.is_success or refused.code == "idempotency_conflict"
                        or (refused.http_status > 500 and not own)):
                    lost, cause = f"unclear answer from BeatAPI ({refused})", None
                elif refused.http_status == 429:
                    if wait is not None and refused.retry_after is not None:
                        wait = min(refused.retry_after, MAX_RATE_WAIT_SECONDS)
                elif lost:
                    logger.warning("%s", lost)
                    raise SubmitOutcomeUnknown(f"asked again: {refused}")
                else:
                    raise refused
            if wait is None or self._monotonic() + wait > deadline:
                break
            self._sleep(wait)
            if self._stopping.is_set():
                break
        if lost:
            raise SubmitOutcomeUnknown(lost) from cause
        raise refused

    def get_task(self, task_id: str) -> TaskState:
        """Read a task's state; retries 429 and server errors up to three attempts."""
        error: ServiceError | None = None
        for attempt in range(GET_ATTEMPTS):
            if attempt:
                wait = error.retry_after if error and error.retry_after is not None else 2.0**attempt
                if self._sleep(min(wait, MAX_WAIT_SECONDS)):  # stop() was called
                    break
            try:
                response = self._api.get(f"/v1/tasks/{task_id}")
            except httpx.TransportError as exc:
                error = ServiceError(http_status=0, message=f"connection failed: {exc}")
                continue
            data = answer_part(response, "data")
            if response.status_code == 200 and data:
                return _task_state(data)
            error = answer_error(response)
            if error.http_status not in RETRYABLE_STATUS | {500}:
                break
        raise error

    def download(self, url: str, dest: Path, max_bytes: int = MAX_DOWNLOAD_BYTES) -> Path:
        return self._downloader.download(url, dest, max_bytes)


def _task_state(data: dict[str, Any]) -> TaskState:
    credits = (data.get("usage") or {}).get("credits_settled")
    credits = float(credits) if isinstance(credits, int | float) else None
    if data.get("status") == "succeeded":
        media = (data.get("output") or {}).get("media") or []
        urls = [item["url"] for item in media if isinstance(item, dict) and isinstance(item.get("url"), str)]
        return TaskState("completed", urls, credits)
    if data.get("status") == "failed":
        return TaskState("failed", [], credits, ServiceError(
            200, data.get("error_code"), data.get("error_message") or "", data.get("request_id")))
    return TaskState("processing")
