"""reAPI REST client: submit image and video tasks, poll them, download results.

Submitting is billed and not idempotent, so a submit is never retried. If the
request may have reached reAPI but the answer was lost, the outcome is
unknown (SubmitOutcomeUnknown) and the caller must not resubmit blindly.
Reading task status is safe and is retried on 429 and gateway errors.
"""

import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
from pydantic import SecretStr

from ..services import (GET_ATTEMPTS, MAX_DOWNLOAD_BYTES, MAX_WAIT_SECONDS, NOT_SENT, RETRYABLE_STATUS, FileDownloader,
                        ServiceError, SubmitOutcomeUnknown, TaskState)

FIRST_OWN_CODE = 10000  # reAPI's error codes have five digits; a gateway gives the HTTP status, a text or none


def _retry_after(response: httpx.Response) -> float | None:
    try:
        return float(response.headers["retry-after"])
    except (KeyError, ValueError):
        return None


def _body(response: httpx.Response) -> dict[str, Any]:
    """The answer as a dict; empty for anything else, e.g. a gateway's HTML page."""
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}


def _part(body: dict[str, Any], name: str) -> dict[str, Any]:
    part = body.get(name)
    return part if isinstance(part, dict) else {}


def _error(body: dict[str, Any], http_status: int, retry_after: float | None = None) -> ServiceError | None:
    """The `error` of an answer, an object or a plain text; None without one. The message is empty if it has none."""
    raw = body.get("error")
    if not raw:
        return None
    error = _part(body, "error") or {"message": raw}
    code, request_id = error.get("code"), error.get("request_id")
    return ServiceError(http_status, code if isinstance(code, int) else None, str(error.get("message") or ""),
                        request_id if isinstance(request_id, str) else None, retry_after)


def _error_from_response(response: httpx.Response) -> ServiceError:
    retry_after = _retry_after(response)
    return _error(_body(response), response.status_code, retry_after) or ServiceError(
        response.status_code, message=response.reason_phrase or "request failed", retry_after=retry_after)


class ReapiClient:
    def __init__(
        self,
        base_url: str,
        api_key: SecretStr,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 60.0,
        sleep: Callable[[float], object] | None = None,
    ) -> None:
        self._stopping = threading.Event()
        self._sleep = sleep or self._stopping.wait  # wakes up at once on stop()
        self._api = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {api_key.get_secret_value()}"},
            transport=transport,
            timeout=timeout,
        )
        self._downloader = FileDownloader(transport, timeout, self._sleep)

    def __repr__(self) -> str:
        return f"ReapiClient({self._api.base_url})"

    def stop(self) -> None:
        """End the waits; reading a status or a file is not tried again."""
        self._stopping.set()

    def close(self) -> None:
        self._api.close()
        self._downloader.close()

    def submit_image(self, payload: dict[str, Any]) -> str:
        """Create one image task and return its id. Never retried."""
        return self._submit("/images/generations", payload)

    def submit_video(self, payload: dict[str, Any]) -> str:
        """Create one video task and return its id. Never retried."""
        return self._submit("/videos/generations", payload)

    def _submit(self, path: str, payload: dict[str, Any]) -> str:
        try:
            response = self._api.post(path, json=payload)
        except NOT_SENT as exc:
            raise ServiceError(http_status=0, message=f"connection failed: {exc}") from exc
        except httpx.TransportError as exc:
            raise SubmitOutcomeUnknown(f"no answer from reAPI: {exc}") from exc
        if not response.is_success:
            error = _error_from_response(response)
            if response.status_code >= 500 and (error.code or 0) < FIRST_OWN_CODE:
                # A gateway between the Atelier and reAPI answered: the task may exist.
                raise SubmitOutcomeUnknown(f"unclear answer from reAPI (HTTP {response.status_code}): {error.message}")
            raise error
        try:
            task_id = response.json()["id"]
        except (ValueError, KeyError, TypeError) as exc:
            raise SubmitOutcomeUnknown("reAPI accepted the request but sent no task id") from exc
        if not isinstance(task_id, str) or not task_id:
            raise SubmitOutcomeUnknown("reAPI accepted the request but sent no task id")
        return task_id

    def get_task(self, task_id: str) -> TaskState:
        """Read a task's state; retries 429 and gateway errors up to three attempts."""
        error: ServiceError | None = None
        for attempt in range(GET_ATTEMPTS):
            if attempt:
                wait = error.retry_after if error and error.retry_after is not None else 2.0**attempt
                if self._sleep(min(wait, MAX_WAIT_SECONDS)):  # stop() was called
                    break
            try:
                response = self._api.get(f"/tasks/{task_id}")
            except httpx.TransportError as exc:
                error = ServiceError(http_status=0, message=f"connection failed: {exc}")
                continue
            body = _body(response)
            if response.status_code == 200 and body:
                return self._task_state(body)
            error = _error_from_response(response)
            if response.status_code not in RETRYABLE_STATUS:
                break
        raise error

    @staticmethod
    def _task_state(body: dict[str, Any]) -> TaskState:
        output = _part(body, "output")
        urls = output.get("image_urls") or output.get("video_urls")
        credits = _part(body, "usage").get("credits")
        return TaskState(
            status=str(body.get("status", "unknown")),
            result_urls=[url for url in urls if isinstance(url, str)] if isinstance(urls, list) else [],
            credits=credits if isinstance(credits, int | float) else None,
            error=_error(body, 200),
        )

    def download(self, url: str, dest: Path, max_bytes: int = MAX_DOWNLOAD_BYTES) -> Path:
        return self._downloader.download(url, dest, max_bytes)
