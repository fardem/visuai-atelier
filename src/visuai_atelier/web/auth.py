"""The Atelier's own login: the middleware that enforces it, login and first-run setup, account routes.

Without a session only the login with its code step, the setup, the health check, the favicon, static files and the hand-over
under /webtemp (reAPI fetches references there) are reachable. Failed attempts are throttled per client IP, an
IPv6 client per /64 network; there is deliberately no counter per username, so nobody who reaches /login can
lock the owner out.
"""

import hmac
import ipaddress
import logging
import math
import secrets
import threading
import unicodedata
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, Form, Query, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from ..clock import Clock
from ..errors import UserError
from ..users import MIN_PASSWORD_LENGTH, SESSION_LIFETIME, SessionCheck, UserStore, normalize_code, readable_code
from .deps import json_error, render, wants_json

logger = logging.getLogger("visuai_atelier.auth")
router = APIRouter()

COOKIE_NAME = "atelier_session"
PENDING_COOKIE = "atelier_login"
PENDING_LIFETIME = timedelta(minutes=5)
PENDING_ATTEMPTS = 5
PUBLIC_PATHS = frozenset({"/login", "/login/code", "/setup", "/healthz", "/favicon.ico"})
# /login?code=…: why the code step (_back_to_login) or the session (_refuse, atelierSignIn in ui.js) ended.
LOGIN_NOTICES = {"expired": "login.error.code_expired", "attempts": "login.error.code_attempts",
                 "ended": "error.session_ended"}
PUBLIC_PREFIXES = ("/static/", "/webtemp/")
LOG_NAME_LENGTH = 64


def throttle_key(ip: str) -> str:
    """The unit the throttle counts: an IPv4 address, or the /64 network of an IPv6 address."""
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return ip
    if address.version == 4:
        return str(address)
    if address.ipv4_mapped:
        return str(address.ipv4_mapped)
    return str(ipaddress.ip_network(f"{address}/64", strict=False))  # one connection owns a whole /64


class LoginThrottle:
    """At most `limit` failed attempts per `throttle_key` of the client IP within a sliding `window`."""

    def __init__(self, clock: Clock, limit: int = 10, window: timedelta = timedelta(minutes=15)) -> None:
        self.clock = clock
        self.limit = limit
        self.window = window
        self._failures: dict[str, deque[datetime]] = {}
        self._lock = threading.Lock()
        self._swept_at = clock()

    def _recent(self, key: str, now: datetime) -> deque[datetime] | None:
        """The failures of `key` inside the window; drops the entry once none are left."""
        failures = self._failures.get(key)
        if failures is None:
            return None
        while failures and failures[0] <= now - self.window:
            failures.popleft()
        if not failures:
            del self._failures[key]
            return None
        return failures

    def wait_for(self, ip: str) -> timedelta | None:
        """How long `ip` must wait before the next attempt; None if it may try at once."""
        with self._lock:
            now = self.clock()
            failures = self._recent(throttle_key(ip), now)
            if failures is None or len(failures) < self.limit:
                return None
            return failures[-self.limit] + self.window - now

    def record_failure(self, ip: str) -> None:
        key = throttle_key(ip)
        with self._lock:
            now = self.clock()
            if now - self._swept_at >= self.window:  # addresses that never came back
                for other in list(self._failures):
                    self._recent(other, now)
                self._swept_at = now
            self._recent(key, now)
            self._failures.setdefault(key, deque()).append(now)


@dataclass
class PendingLogin:
    user_id: int
    username: str
    next_url: str
    expires_at: datetime
    attempts: int = 0


class PendingLogins:
    """Sign-ins with the right password that still lack the second factor; in memory, like LoginThrottle."""

    def __init__(self, clock: Clock) -> None:
        self.clock = clock
        self._pending: dict[str, PendingLogin] = {}
        self._lock = threading.Lock()

    def start(self, user_id: int, username: str, next_url: str) -> str:
        token = secrets.token_urlsafe(32)
        with self._lock:
            now = self.clock()
            for other in [key for key, item in self._pending.items() if item.expires_at <= now]:
                del self._pending[other]
            self._pending[token] = PendingLogin(user_id, username, next_url, now + PENDING_LIFETIME)
        return token

    def get(self, token: str) -> PendingLogin | None:
        with self._lock:
            pending = self._pending.get(token)
            if pending is not None and pending.expires_at <= self.clock():
                del self._pending[token]
                return None
            return pending

    def begin_attempt(self, token: str) -> PendingLogin | None:
        """The sign-in with one more attempt counted, or None once it has run out or used PENDING_ATTEMPTS.

        Counted before the code is checked, so requests sent at the same time cannot get past the limit.
        """
        with self._lock:
            pending = self._pending.get(token)
            if pending is None or pending.expires_at <= self.clock() or pending.attempts >= PENDING_ATTEMPTS:
                self._pending.pop(token, None)
                return None
            pending.attempts += 1
            return pending

    def finish(self, token: str) -> None:
        with self._lock:
            self._pending.pop(token, None)


def safe_next(value: str | None) -> str:
    """`value` if it is a path on this site, else "/". Never another host, scheme or a path a browser rewrites."""
    if (
        not value
        or not value.startswith("/")
        or value.startswith("//")
        or "\\" in value
        or any(unicodedata.category(ch) == "Cc" for ch in value)
    ):
        return "/"
    return value


def new_setup_code() -> str:
    return readable_code()


def setup_code_matches(entered: str, code: str) -> bool:
    """Compare in constant time; spaces, hyphens and case do not matter."""
    return hmac.compare_digest(normalize_code(entered).encode(), normalize_code(code).encode())


def _log_value(value: str) -> str:
    """One line in the fixed log format: no control characters, no double quote, at most 64 characters."""
    kept = "".join(ch for ch in value if not unicodedata.category(ch).startswith("C") and ch not in "\u2028\u2029")
    return kept.replace('"', "'")[:LOG_NAME_LENGTH]


def client_ip(request: Request) -> str:
    """The client address; uvicorn has already resolved the headers of trusted proxies."""
    return request.client.host if request.client else "unknown"


def set_session_cookie(response: Response, request: Request, token: str) -> None:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=int(SESSION_LIFETIME.total_seconds()),
        path="/",
        secure=request.url.scheme == "https",
        httponly=True,
        samesite="lax",
    )


def set_pending_cookie(response: Response, request: Request, token: str) -> None:
    response.set_cookie(
        PENDING_COOKIE,
        token,
        max_age=int(PENDING_LIFETIME.total_seconds()),
        path="/login",
        secure=request.url.scheme == "https",
        httponly=True,
        samesite="lax",
    )


def clear_pending_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(
        PENDING_COOKIE, path="/login", secure=request.url.scheme == "https", httponly=True, samesite="lax"
    )


def clear_session_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(
        COOKIE_NAME, path="/", secure=request.url.scheme == "https", httponly=True, samesite="lax"
    )


def _sets_session_cookie(response: Response) -> bool:
    return any(value.startswith(f"{COOKIE_NAME}=") for value in response.headers.getlist("set-cookie"))


def _check(request: Request) -> SessionCheck | None:
    token = request.cookies.get(COOKIE_NAME)
    return request.app.state.users.check_session(token) if token else None


def _is_public(path: str) -> bool:
    return path in PUBLIC_PATHS or path.startswith(PUBLIC_PREFIXES)


def _from_script(request: Request) -> bool:
    """A fetch() call: it asks for JSON, or it changes something and is no form submit (Sec-Fetch-Mode navigate)."""
    return wants_json(request) or (
        request.method not in ("GET", "HEAD") and request.headers.get("sec-fetch-mode", "navigate") != "navigate"
    )


def open_page(request: Request) -> str:
    """Path and query of the page that sent an htmx request; never its host, because anyone can write the header."""
    try:
        parts = urlsplit(request.headers.get("hx-current-url", ""))
    except ValueError:
        return "/"
    return safe_next(parts.path + (f"?{parts.query}" if parts.query else ""))


def _refuse(request: Request, target: str) -> Response:
    """Answer a request without a valid session: htmx and scripts get 401, a page or a form goes to `target`."""
    if request.headers.get("hx-request") == "true":
        if target == "/login":
            target = f"/login?next={quote(open_page(request), safe='/')}&code=ended"
        return Response(status_code=401, headers={"HX-Redirect": target})  # htmx follows it, no fragment
    if _from_script(request):
        return json_error(request, 401, "error.session_ended")  # a script would follow a redirect to the login
    if target == "/login" and request.method in ("GET", "HEAD"):
        wanted = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        target = f"/login?next={quote(wanted, safe='/')}"
    return RedirectResponse(target, status_code=303)


async def auth_middleware(request: Request, call_next):
    """Let a request through only with a valid session; before the first user exists, lead to /setup."""
    if _is_public(request.url.path):
        return await call_next(request)
    check = await run_in_threadpool(_check, request)
    if check is None:
        has_users = await run_in_threadpool(request.app.state.users.has_users)
        return await run_in_threadpool(_refuse, request, "/login" if has_users else "/setup")
    request.state.user = check.user
    response = await call_next(request)
    if check.renewed and not _sets_session_cookie(response):  # logout deletes the cookie; that must win
        set_session_cookie(response, request, request.cookies[COOKIE_NAME])
    return response


def record_failed_attempt(request: Request, ip: str, username: str, action: str = "login") -> None:
    request.app.state.login_throttle.record_failure(ip)
    logger.warning('%s failed ip=%s user="%s"', action, _log_value(ip), _log_value(username))


def _minutes(wait: timedelta) -> int:
    return max(1, math.ceil(wait / timedelta(minutes=1)))


def _signed_in(request: Request, user_id: int, target: str) -> RedirectResponse:
    users: UserStore = request.app.state.users
    user_agent = request.headers.get("user-agent", "")[:200] or None
    token = users.create_session(user_id, user_agent, client_ip(request))
    response = RedirectResponse(target, status_code=303)
    set_session_cookie(response, request, token)
    return response


def _login_page(
    request: Request, status_code: int = 200, next_url: str = "/", username: str = "", error: str | None = None,
    **params: object,
) -> HTMLResponse:
    return render(
        request, "login.html", status_code=status_code, next=next_url, username=username, error=error,
        error_params=params,
    )


@router.get("/login", response_model=None)
def login_page(
    request: Request, next_url: str = Query("/", alias="next"), notice: str = Query("", alias="code")
) -> Response:
    check = _check(request)
    if check is not None:
        response = RedirectResponse(safe_next(next_url), status_code=303)
        if check.renewed:
            set_session_cookie(response, request, request.cookies[COOKIE_NAME])
        return response
    if not request.app.state.users.has_users():
        return RedirectResponse("/setup", status_code=303)
    return _login_page(request, next_url=safe_next(next_url), error=LOGIN_NOTICES.get(notice))


@router.post("/login", response_model=None)
def login(
    request: Request,
    username: str = Form(""),
    password: str = Form(""),
    next_url: str = Form("/", alias="next"),
) -> Response:
    ip = client_ip(request)
    target = safe_next(next_url)
    wait = request.app.state.login_throttle.wait_for(ip)
    if wait is not None:
        return _login_page(request, 429, target, username, "login.error.throttled", minutes=_minutes(wait))
    users: UserStore = request.app.state.users
    user = users.authenticate(username, password)
    if user is None:
        record_failed_attempt(request, ip, username)
        return _login_page(request, 400, target, username, "login.error.invalid")
    if users.has_two_factor(user.id):
        token = request.app.state.pending_logins.start(user.id, user.username, target)
        response = RedirectResponse("/login/code", status_code=303)
        set_pending_cookie(response, request, token)
        return response
    return _signed_in(request, user.id, target)


def _pending(request: Request) -> tuple[str, PendingLogin | None] | None:
    """The pending sign-in of the cookie; None without a cookie, (token, None) once it has run out."""
    token = request.cookies.get(PENDING_COOKIE)
    if not token:
        return None
    return token, request.app.state.pending_logins.get(token)


def _back_to_login(request: Request, notice: str | None = None) -> RedirectResponse:
    response = RedirectResponse(f"/login?code={notice}" if notice else "/login", status_code=303)
    clear_pending_cookie(response, request)
    return response


def _code_page(
    request: Request, recovery: bool, status_code: int = 200, error: str | None = None, **params: object
) -> HTMLResponse:
    return render(
        request, "login_code.html", status_code=status_code, recovery=recovery, error=error, error_params=params
    )


@router.get("/login/code", response_model=None)
def login_code_page(request: Request, recovery: str = Query("")) -> Response:
    found = _pending(request)
    if found is None:
        return RedirectResponse("/login", status_code=303)
    if found[1] is None:
        return _back_to_login(request, "expired")
    return _code_page(request, recovery == "1")


@router.post("/login/code", response_model=None)
def login_code(request: Request, code: str = Form(""), recovery: str = Form("")) -> Response:
    found = _pending(request)
    if found is None:
        return RedirectResponse("/login", status_code=303)
    token, pending = found
    if pending is None:
        return _back_to_login(request, "expired")
    ip = client_ip(request)
    user_key = f"user {pending.user_id}"
    waits = [
        wait
        for wait in (request.app.state.login_throttle.wait_for(ip), request.app.state.code_throttle.wait_for(user_key))
        if wait is not None
    ]
    if waits:
        return _code_page(request, recovery == "1", 429, "login.error.throttled", minutes=_minutes(max(waits)))
    pending = request.app.state.pending_logins.begin_attempt(token)
    if pending is None:
        return _back_to_login(request, "attempts")
    if not request.app.state.users.check_second_factor(pending.user_id, code):
        record_failed_attempt(request, ip, pending.username, "login code")
        request.app.state.code_throttle.record_failure(user_key)
        if pending.attempts >= PENDING_ATTEMPTS:
            request.app.state.pending_logins.finish(token)
            return _back_to_login(request, "attempts")
        return _code_page(request, recovery == "1", 400, "login.error.code_invalid")
    request.app.state.pending_logins.finish(token)
    response = _signed_in(request, pending.user_id, pending.next_url)
    clear_pending_cookie(response, request)
    return response


def _setup_page(
    request: Request, status_code: int = 200, username: str = "", error: str | None = None, **params: object
) -> HTMLResponse:
    return render(
        request, "setup.html", status_code=status_code, username=username, error=error, error_params=params,
        min_length=MIN_PASSWORD_LENGTH,
    )


@router.get("/setup", response_model=None)
def setup_page(request: Request) -> Response:
    if request.app.state.users.has_users():
        return RedirectResponse("/login", status_code=303)
    return _setup_page(request)


@router.post("/setup", response_model=None)
def setup(
    request: Request,
    code: str = Form(""),
    username: str = Form(""),
    password: str = Form(""),
    password2: str = Form(""),
) -> Response:
    users: UserStore = request.app.state.users
    if users.has_users():
        return RedirectResponse("/login", status_code=303)
    ip = client_ip(request)
    wait = request.app.state.login_throttle.wait_for(ip)
    if wait is not None:
        return _setup_page(request, 429, username, "login.error.throttled", minutes=_minutes(wait))
    expected = request.app.state.setup_code
    if not expected or not setup_code_matches(code, expected):
        record_failed_attempt(request, ip, username)
        return _setup_page(request, 400, username, "setup.error.code")
    if password != password2:
        return _setup_page(request, 400, username, "account.error.password_mismatch")
    try:
        user = users.create_user(username, password)
    except UserError as exc:
        return _setup_page(request, 400, username, exc.key, **exc.params)
    request.app.state.setup_code = None
    return _signed_in(request, user.id, "/")


@router.post("/logout")
def logout(request: Request) -> RedirectResponse:
    token = request.cookies.get(COOKIE_NAME)
    if token:
        request.app.state.users.end_session(token)
    response = RedirectResponse("/login", status_code=303)
    clear_session_cookie(response, request)
    return response


def _account_error(key: str) -> RedirectResponse:
    return RedirectResponse(f"/settings?account_error={quote(key)}#account", status_code=303)


@router.post("/account/password")
def change_password(
    request: Request, current: str = Form(""), password: str = Form(""), password2: str = Form("")
) -> RedirectResponse:
    users: UserStore = request.app.state.users
    user = request.state.user
    ip = client_ip(request)
    if request.app.state.login_throttle.wait_for(ip) is not None:  # shared with login and setup
        return _account_error("account.error.throttled")
    confirmed = users.authenticate(user.username, current)
    if confirmed is None or confirmed.id != user.id:
        record_failed_attempt(request, ip, user.username, "password change")
        return _account_error("account.error.password_wrong")
    if password != password2:
        return _account_error("account.error.password_mismatch")
    try:
        users.set_password(user.id, password, keep_token=request.cookies[COOKIE_NAME])
    except UserError as exc:
        return _account_error(exc.key)
    return RedirectResponse("/settings?account=saved#account", status_code=303)


@router.post("/account/logout-all")
def logout_everywhere(request: Request) -> RedirectResponse:
    request.app.state.users.end_all_sessions(request.state.user.id)
    response = RedirectResponse("/login", status_code=303)
    clear_session_cookie(response, request)
    return response
