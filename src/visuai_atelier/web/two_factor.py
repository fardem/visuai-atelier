"""The two-factor card on the Settings page: set up, switch on, new recovery codes, switch off.

Switching on, new codes and switching off ask for the current password; wrong ones count in the login throttle.
The recovery codes appear only in the answer that creates them.
"""

from urllib.parse import quote

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ..users import UserStore
from .auth import COOKIE_NAME, client_ip, record_failed_attempt
from .settings_page import settings_page_response

router = APIRouter(prefix="/account/two-factor")

CARD = "/settings#two-factor"


def _refused(key: str) -> RedirectResponse:
    return RedirectResponse(f"/settings?two_factor_error={quote(key)}#two-factor", status_code=303)


def _with_codes(request: Request, codes: list[str], notice: str | None = None) -> HTMLResponse:
    """The Settings page with the new recovery codes; kept out of the browser cache and its history."""
    response = settings_page_response(request, recovery_codes=codes, two_factor_notice=notice)
    response.headers["Cache-Control"] = "no-store"
    return response


def _password_refusal(request: Request, current: str) -> RedirectResponse | None:
    """A redirect with the reason if the throttle holds or `current` is not the user's password, else None."""
    user = request.state.user
    ip = client_ip(request)
    if request.app.state.login_throttle.wait_for(ip) is not None:
        return _refused("account.error.throttled")
    confirmed = request.app.state.users.authenticate(user.username, current)
    if confirmed is None or confirmed.id != user.id:
        record_failed_attempt(request, ip, user.username, "two-factor change")
        return _refused("account.error.password_wrong")
    return None


@router.post("/start")
def start(request: Request) -> RedirectResponse:
    request.app.state.users.start_two_factor(request.state.user.id)
    return RedirectResponse(CARD, status_code=303)


@router.post("/cancel")
def cancel(request: Request) -> RedirectResponse:
    request.app.state.users.cancel_two_factor_setup(request.state.user.id)
    return RedirectResponse(CARD, status_code=303)


@router.post("/enable", response_model=None)
def enable(request: Request, code: str = Form(""), current: str = Form("")) -> HTMLResponse | RedirectResponse:
    users: UserStore = request.app.state.users
    user = request.state.user
    refusal = _password_refusal(request, current)
    if refusal is not None:
        return refusal
    state = users.two_factor(user.id)
    if state.pending is None:
        return RedirectResponse(CARD, status_code=303) if state.enabled else _refused("two_factor.error.no_setup")
    codes = users.enable_two_factor(user.id, code)
    if codes is None:
        record_failed_attempt(request, client_ip(request), user.username, "two-factor change")
        return _refused("two_factor.error.code")
    users.end_all_sessions(user.id, except_token=request.cookies[COOKIE_NAME])
    return _with_codes(request, codes, "settings.two_factor.enabled")


@router.post("/recovery-codes", response_model=None)
def recovery_codes(request: Request, current: str = Form("")) -> HTMLResponse | RedirectResponse:
    users: UserStore = request.app.state.users
    refusal = _password_refusal(request, current)
    if refusal is not None:
        return refusal
    if not users.has_two_factor(request.state.user.id):
        return RedirectResponse(CARD, status_code=303)
    return _with_codes(request, users.new_recovery_codes(request.state.user.id))


@router.post("/disable")
def disable(request: Request, current: str = Form("")) -> RedirectResponse:
    refusal = _password_refusal(request, current)
    if refusal is not None:
        return refusal
    request.app.state.users.disable_two_factor(request.state.user.id)
    return RedirectResponse("/settings?two_factor=off#two-factor", status_code=303)
