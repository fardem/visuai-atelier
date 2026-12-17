"""reAPI REST client: submit image tasks, poll them, download results.

Submitting is billed and not idempotent, so a submit is never retried. If the
request may have reached reAPI but the answer was lost, the outcome is
unknown (SubmitOutcomeUnknown) and the caller must not resubmit blindly.
Reading task status is safe and is retried on 429 and gateway errors.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
from pydantic import SecretStr

GET_ATTEMPTS = 3
MAX_WAIT_SECONDS = 30.0
MAX_DOWNLOAD_BYTES = 200 * 1024 * 1024
RETRYABLE_STATUS = {429, 502, 503, 504}
# Errors raised before any byte of the request left this machine.
NOT_SENT = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout, httpx.ProxyError,
            httpx.UnsupportedProtocol, httpx.LocalProtocolError)


class ReapiError(Exception):
    def __init__(
        self,
        http_status: int,
        code: int | None = None,
        message: str = "",
        request_id: str | None = None,
        retry_after: float | None = None,
    ) -> None:
        self.http_status = http_status
        self.code = code
        self.message = message
        self.request_id = request_id
        self.retry_after = retry_after
        super().__init__(f"HTTP {http_status}, code {code}: {message}")


class SubmitOutcomeUnknown(Exception):
    """The submit request was sent, but no usable answer came back."""


@dataclass
class TaskState:
    status: str
    image_urls: list[str] = field(default_factory=list)
    credits: int | None = None
    error: ReapiError | None = None


def _retry_after(response: httpx.Response) -> float | None:
    try:
        return float(response.headers["retry-after"])
    except (KeyError, ValueError):
        return None


def _error_from_response(response: httpx.Response) -> ReapiError:
    code = message = request_id = None
    try:
        error = response.json().get("error") or {}
        code, message, request_id = error.get("code"), error.get("message"), error.get("request_id")
    except (ValueError, AttributeError):
        pass
    return ReapiError(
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
        # Result files live on a CDN: never send the API key there.
        self._files = httpx.Client(transport=transport, timeout=timeout, follow_redirects=True)
        self._sleep = sleep

    def __repr__(self) -> str:
        return f"ReapiClient({self._api.base_url})"

    def close(self) -> None:
        self._api.close()
        self._files.close()

    def submit_image(self, payload: dict[str, Any]) -> str:
        """Create one image task and return its id. Never retried."""
        try:
            response = self._api.post("/images/generations", json=payload)
        except NOT_SENT as exc:
            raise ReapiError(http_status=0, message=f"connection failed: {exc}") from exc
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
        error: ReapiError | None = None
        for attempt in range(GET_ATTEMPTS):
            if attempt:
                wait = error.retry_after if error and error.retry_after is not None else 2.0**attempt
                self._sleep(min(wait, MAX_WAIT_SECONDS))
            try:
                response = self._api.get(f"/tasks/{task_id}")
            except httpx.TransportError as exc:
                error = ReapiError(http_status=0, message=f"connection failed: {exc}")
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
            error = ReapiError(
                http_status=200,
                code=raw_error.get("code"),
                message=raw_error.get("message") or "task failed",
                request_id=raw_error.get("request_id"),
            )
        return TaskState(
            status=body.get("status", "unknown"),
            image_urls=list(output.get("image_urls") or []),
            credits=usage.get("credits"),
            error=error,
        )

    def download(self, url: str, dest: Path) -> Path:
        """Stream a result file to dest; retries connection and gateway errors up to three attempts.

        A failed download leaves nothing behind. Reading is free, so retrying is safe.
        """
        error: ReapiError | None = None
        for attempt in range(GET_ATTEMPTS):
            if attempt:
                self._sleep(min(2.0**attempt, MAX_WAIT_SECONDS))
            try:
                return self._download_once(url, dest)
            except ReapiError as exc:
                error = exc
                if exc.http_status != 0 and exc.http_status not in RETRYABLE_STATUS | {500}:
                    break
        raise error

    def _download_once(self, url: str, dest: Path) -> Path:
        partial = dest.with_name(f".{dest.name}.partial")
        try:
            with self._files.stream("GET", url) as response:
                if response.status_code != 200:
                    raise ReapiError(http_status=response.status_code, message=f"download failed: {url}")
                size = 0
                with partial.open("wb") as out:
                    for chunk in response.iter_bytes():
                        size += len(chunk)
                        if size > MAX_DOWNLOAD_BYTES:
                            raise ReapiError(http_status=200, message=f"download larger than {MAX_DOWNLOAD_BYTES} bytes")
                        out.write(chunk)
            partial.replace(dest)
        except httpx.TransportError as exc:
            partial.unlink(missing_ok=True)
            raise ReapiError(http_status=0, message=f"download failed: {exc}") from exc
        except BaseException:
            partial.unlink(missing_ok=True)
            raise
        return dest
