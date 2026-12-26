"""What the services have in common: names, money, errors, task state, download and address checks."""

import ipaddress
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from pydantic import SecretStr

from .errors import UserError

MICROS_PER_USD = 1_000_000
GET_ATTEMPTS = 3
MAX_WAIT_SECONDS = 30.0
MAX_DOWNLOAD_BYTES = 200 * 1024 * 1024
RETRYABLE_STATUS = {429, 502, 503, 504}
# Errors raised before any byte of the request left this machine.
NOT_SENT = (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout, httpx.ProxyError,
            httpx.UnsupportedProtocol, httpx.LocalProtocolError)
NETWORK_ERRORS = (httpx.HTTPError, httpx.InvalidURL)


@dataclass(frozen=True)
class Service:
    key: str
    label: str
    micros_per_credit: int  # micro-USD per credit
    has_channels: bool = False  # offers some models at several prices

    def micros(self, credits: float | None) -> int | None:
        """The amount in micro-USD that the database stores."""
        return None if credits is None else round(credits * self.micros_per_credit)

    @property
    def in_dollars(self) -> bool:
        """Whether a credit is a dollar, so that naming both says the same twice."""
        return self.micros_per_credit == MICROS_PER_USD


SERVICES: dict[str, Service] = {service.key: service for service in (
    Service("reapi", "reAPI", 1_000, has_channels=True),
    Service("kie", "kie.ai", 5_000),
    Service("beatapi", "BeatAPI", MICROS_PER_USD, has_channels=True),
)}


def service_label(key: str) -> str:
    return SERVICES[key].label if key in SERVICES else key


def stop_waiting(client: object) -> None:
    """End the waits of a client that has a stop()."""
    stop = getattr(client, "stop", None)
    if callable(stop):
        stop()


def has_channels(key: str) -> bool:
    return key in SERVICES and SERVICES[key].has_channels


class ServiceError(Exception):
    def __init__(
        self,
        http_status: int,
        code: int | str | None = None,
        message: str = "",
        request_id: str | None = None,
        retry_after: float | None = None,
    ) -> None:
        self.http_status = http_status
        self.code = code
        self.message = message
        self.request_id = request_id
        self.retry_after = retry_after
        named = "" if code is None else f", code {code}"
        super().__init__(f"HTTP {http_status}{named}: {message}")


class SubmitOutcomeUnknown(Exception):
    """The submit request was sent, but no usable answer came back."""


class AccountError(Exception):
    """Price or balance could not be read."""


@dataclass
class TaskState:
    status: str  # processing, completed or failed
    result_urls: list[str] = field(default_factory=list)  # empty also when a service says completed without a file
    credits: float | None = None  # in the service's own credits
    error: ServiceError | None = None


def _require_public(request: httpx.Request) -> None:
    try:
        validate_service_url(str(request.url))
    except UserError:
        raise ServiceError(http_status=200, message="download refused, no public https address: "
                                                    f"{request.url.scheme}://{request.url.host}") from None


class FileDownloader:
    """Fetches result files with a client of its own: the API key never goes to the file host."""

    def __init__(self, transport: httpx.BaseTransport | None, timeout: float, sleep: Callable[[float], object]) -> None:
        """`sleep` returns True once the app stops, as Event.wait does; then nothing is tried again."""
        # The hook runs before each request, so also before each redirect is followed.
        self._files = httpx.Client(transport=transport, timeout=timeout, follow_redirects=True,
                                   event_hooks={"request": [_require_public]})
        self._sleep = sleep

    def close(self) -> None:
        self._files.close()

    def download(self, url: str, dest: Path, max_bytes: int = MAX_DOWNLOAD_BYTES) -> Path:
        """Stream a result file to dest; retries connection and gateway errors up to three attempts.

        A failed download leaves nothing behind. Reading is free, so retrying is safe.
        """
        url = re.sub(r"^http:", "https:", url)  # refused as http, and the result is paid already
        error: ServiceError | None = None
        for attempt in range(GET_ATTEMPTS):
            if attempt:
                if self._sleep(min(2.0**attempt, MAX_WAIT_SECONDS)):
                    break
            try:
                return self._download_once(url, dest, max_bytes)
            except ServiceError as exc:
                error = exc
                if exc.http_status != 0 and exc.http_status not in RETRYABLE_STATUS | {500}:
                    break
        raise error

    def _download_once(self, url: str, dest: Path, max_bytes: int) -> Path:
        partial = dest.with_name(f".{dest.name}.partial")
        try:
            with self._files.stream("GET", url) as response:
                if response.status_code != 200:
                    raise ServiceError(http_status=response.status_code, message=f"download failed: {url}")
                size = 0
                with partial.open("wb") as out:
                    for chunk in response.iter_bytes():
                        size += len(chunk)
                        if size > max_bytes:
                            raise ServiceError(http_status=200, message=f"download larger than {max_bytes} bytes")
                        out.write(chunk)
            partial.replace(dest)
        except httpx.TransportError as exc:
            partial.unlink(missing_ok=True)
            raise ServiceError(http_status=0, message=f"download failed: {exc}") from exc
        except BaseException:
            partial.unlink(missing_ok=True)
            raise
        return dest


@dataclass(frozen=True)
class KeyConfig:
    """The stored key of a service; a subclass adds the addresses."""

    api_key: str = field(repr=False)

    @property
    def has_key(self) -> bool:
        return bool(self.api_key)

    @property
    def masked_key(self) -> str:
        if not self.api_key:
            return ""
        return "••••" + self.api_key[-4:] if len(self.api_key) >= 8 else "••••"

    def secret(self) -> SecretStr:
        return SecretStr(self.api_key)


def validate_key(key: str) -> str:
    """The trimmed key, or raise if it cannot be sent: a header takes only printable ASCII."""
    key = key.strip()
    if not key.isascii() or not key.isprintable():
        raise UserError("the key has characters that no key has", "settings.service.error.key")
    return key


def without_key(text: str, api_key: str) -> str:
    """`text` of a service for the page or the log: it may quote the key."""
    return text.replace(api_key, "••••") if api_key else text


URL_ERROR_KEY = "settings.service.error.url"
_NUMERIC_LABEL = re.compile(r"\d+|0x[0-9a-f]*")
_LOCAL_SUFFIXES = (".localhost", ".local", ".internal", ".lan", ".home.arpa")


def _url_error(url: str) -> UserError:
    return UserError(f"Invalid service address: {url!r}", URL_ERROR_KEY)


def validate_service_url(url: str) -> str:
    """Return the trimmed address, or raise if it is not https or points into the own network."""
    cleaned = url.strip().rstrip("/")
    try:
        parts = urlsplit(cleaned)
        _ = parts.port  # raises ValueError for a broken port
        httpx.URL(cleaned)  # refuses a host that no client can be built with, e.g. in typographic quotes
    except (ValueError, httpx.InvalidURL):
        raise _url_error(url) from None
    host = (parts.hostname or "").rstrip(".").lower()
    if (parts.scheme != "https" or not host or parts.username is not None or parts.password is not None
            or not cleaned.isprintable()):
        raise _url_error(url)
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        # A numeric or hex last label ("127.1", "0x7f.0.0.1") is an IPv4 short form the OS resolver
        # accepts; no real top-level domain looks like that.
        if (host == "localhost" or "." not in host or host.endswith(_LOCAL_SUFFIXES)
                or _NUMERIC_LABEL.fullmatch(host.rsplit(".", 1)[1])):
            raise _url_error(url) from None
    else:
        # is_global also leaves out carrier NAT (100.64.0.0/10, e.g. Tailscale); multicast counts as global
        if (not address.is_global or address.is_private or address.is_loopback or address.is_link_local
                or address.is_reserved or address.is_multicast or address.is_unspecified):
            raise _url_error(url)
    return cleaned
