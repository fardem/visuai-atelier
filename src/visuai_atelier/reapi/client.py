"""reAPI REST client: submit image and video tasks, poll them, download results.

Submitting is billed and not idempotent, so a submit is never retried. If the
request may have reached reAPI but the answer was lost, the outcome is
unknown (SubmitOutcomeUnknown) and the caller must not resubmit blindly.
Reading task status is safe and is retried on 429 and gateway errors.
"""

import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
from pydantic import SecretStr

from ..services import (GET_ATTEMPTS, MAX_DOWNLOAD_BYTES, MAX_WAIT_SECONDS, NOT_SENT, RETRYABLE_STATUS, FileDownloader,
                        ServiceError, SubmitOutcomeUnknown, TaskState)


def _retry_after(response: httpx.Response) -> float | None:
    try:
        return float(response.headers["retry-after"])
    except (KeyError, ValueError):
        return None


def _error_from_response(response: httpx.Response) -> ServiceError:
    code = message = request_id = None
    try:
        error = response.json().get("error") or {}
        code, message, request_id = error.get("code"), error.get("message"), error.get("request_id")
    except (ValueError, AttributeError):
        pass
    return ServiceError(
        http_status=response.status_code,
        code=code if isinstance(code, int) else None,
        message=message or response.reason_phrase or "request failed",
        request_id=request_id,
        retry_after=_retry_after(response),
    )


class ReapiClient:
    def __init__(
        self,
        base_url: str,
        api_key: SecretStr,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 60.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._api = httpx.Client(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {api_key.get_secret_value()}"},
            transport=transport,
            timeout=timeout,
        )
        self._downloader = FileDownloader(transport, timeout, sleep)
        self._sleep = sleep

    def __repr__(self) -> str:
        return f"ReapiClient({self._api.base_url})"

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
        if response.status_code != 200:
            raise _error_from_response(response)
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
                self._sleep(min(wait, MAX_WAIT_SECONDS))
            try:
                response = self._api.get(f"/tasks/{task_id}")
            except httpx.TransportError as exc:
                error = ServiceError(http_status=0, message=f"connection failed: {exc}")
                continue
            if response.status_code == 200:
                return self._task_state(response.json())
            error = _error_from_response(response)
            if response.status_code not in RETRYABLE_STATUS:
                break
        raise error

    @staticmethod
    def _task_state(body: dict[str, Any]) -> TaskState:
        output = body.get("output") or {}
        usage = body.get("usage") or {}
        raw_error = body.get("error")
        error = None
        if raw_error:
            error = ServiceError(
                http_status=200,
                code=raw_error.get("code"),
                message=raw_error.get("message") or "task failed",
                request_id=raw_error.get("request_id"),
            )
        return TaskState(
            status=body.get("status", "unknown"),
            result_urls=list(output.get("image_urls") or output.get("video_urls") or []),
            credits=usage.get("credits"),
            error=error,
        )

    def download(self, url: str, dest: Path, max_bytes: int = MAX_DOWNLOAD_BYTES) -> Path:
        return self._downloader.download(url, dest, max_bytes)
