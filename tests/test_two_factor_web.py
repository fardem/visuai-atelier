import logging
import re

import pytest
from fastapi.testclient import TestClient

from visuai_atelier import totp
from visuai_atelier.main import create_app
from visuai_atelier.web.auth import COOKIE_NAME, PENDING_COOKIE, PendingLogins

from .conftest import TEST_PASSWORD, TEST_USER, sign_in


def app_code(secret, clock, steps=0):
    return totp.code_at(secret, totp.step_of(clock()) + steps)


def wrong(secret, clock):
    right = {app_code(secret, clock, steps) for steps in (-1, 0, 1)}
    return next(code for code in ("000000", "111111", "222222", "333333") if code not in right)


def location(response) -> str:
    assert response.status_code == 303, (response.status_code, response.text[:300])
    return response.headers["location"]


def login(client, next_url="/"):
    return client.post(
        "/login", data={"username": TEST_USER, "password": TEST_PASSWORD, "next": next_url}, follow_redirects=False
    )


def send_code(client, code, **extra):
    return client.post("/login/code", data={"code": code, **extra}, follow_redirects=False)


@pytest.fixture
def two_factor(settings, clock):
    """A client without a session; TEST_USER has two-factor sign-in on. Returns (client, secret, recovery codes)."""
    app = create_app(settings, clock)
    users = app.state.users
    user = users.create_user(TEST_USER, TEST_PASSWORD)
    secret = users.start_two_factor(user.id)
    codes = users.enable_two_factor(user.id, app_code(secret, clock))
    clock.advance(seconds=30)  # the step used to switch it on counts as used
    with TestClient(app) as client:
        yield client, secret, codes


def test_password_leads_to_the_code_page_without_a_session(two_factor):
    client, _, _ = two_factor
    response = login(client)
    assert location(response) == "/login/code"
    cookies = response.headers.get_list("set-cookie")
    assert not any(value.startswith(f"{COOKIE_NAME}=") for value in cookies)
    pending = next(value for value in cookies if value.startswith(f"{PENDING_COOKIE}="))
    assert "Path=/login" in pending and "HttpOnly" in pending and "Max-Age=300" in pending
    assert location(client.get("/", follow_redirects=False)) == "/login?next=/"


def test_code_page_offers_six_digit_field(two_factor):
    client, _, _ = two_factor
    login(client)
    page = client.get("/login/code")
    assert page.status_code == 200
    assert 'name="code"' in page.text and "data-otp" in page.text and 'autocomplete="one-time-code"' in page.text
    assert "/static/otp.js" in page.text and 'href="/login/code?recovery=1"' in page.text


def test_right_code_signs_in_and_keeps_next(two_factor, clock):
    client, secret, _ = two_factor
    login(client, "/gallery")
    response = send_code(client, app_code(secret, clock))
    assert location(response) == "/gallery"
    cookies = response.headers.get_list("set-cookie")
    assert any(value.startswith(f"{COOKIE_NAME}=") for value in cookies)
    assert any(value.startswith(f'{PENDING_COOKIE}=""') for value in cookies)
    assert client.get("/", follow_redirects=False).status_code == 200


def test_wrong_code_is_refused_and_logged(two_factor, clock, caplog):
    client, secret, _ = two_factor
    caplog.set_level(logging.WARNING)
    login(client)
    response = send_code(client, wrong(secret, clock))
    assert response.status_code == 400 and "already been used" in response.text
    assert f'login code failed ip=testclient user="{TEST_USER}"' in [r.getMessage() for r in caplog.records]
    assert location(send_code(client, app_code(secret, clock))) == "/"


def test_code_is_refused_a_second_time(two_factor, clock):
    client, secret, _ = two_factor
    login(client)
    code = app_code(secret, clock)
    location(send_code(client, code))
    client.post("/logout")
    login(client)
    assert send_code(client, code).status_code == 400


def test_five_wrong_codes_end_the_sign_in(two_factor, clock):
    client, secret, _ = two_factor
    login(client)
    for _ in range(4):
        assert send_code(client, wrong(secret, clock)).status_code == 400
    assert location(send_code(client, wrong(secret, clock))) == "/login?code=attempts"
    assert "Too many wrong codes" in client.get("/login?code=attempts").text
    assert location(send_code(client, app_code(secret, clock))) == "/login"


def test_code_step_ends_after_five_minutes(two_factor, clock):
    client, secret, _ = two_factor
    login(client)
    clock.advance(minutes=5, seconds=1)
    assert location(send_code(client, app_code(secret, clock))) == "/login?code=expired"
    assert "time for the code has run out" in client.get("/login?code=expired").text


def test_code_page_without_password_step_goes_to_login(two_factor):
    client, _, _ = two_factor
    assert location(client.get("/login/code", follow_redirects=False)) == "/login"
    assert location(send_code(client, "123456")) == "/login"
    client.cookies.set(PENDING_COOKIE, "made-up", path="/login")
    assert location(client.get("/login/code", follow_redirects=False)) == "/login?code=expired"


def test_unknown_message_key_is_ignored(two_factor):
    client, _, _ = two_factor
    assert 'class="error"' not in client.get("/login?code=nonsense").text


def test_recovery_code_signs_in_once(two_factor, clock):
    client, _, codes = two_factor
    login(client)
    page = client.get("/login/code?recovery=1")
    assert page.status_code == 200 and "data-otp" not in page.text and 'name="recovery"' in page.text
    assert location(send_code(client, codes[0].lower(), recovery="1")) == "/"
    client.post("/logout")
    login(client)
    refused = send_code(client, codes[0], recovery="1")
    assert refused.status_code == 400 and 'name="recovery"' in refused.text


def test_code_failures_count_in_the_login_throttle(two_factor, clock):
    client, secret, _ = two_factor
    for _ in range(2):
        login(client)
        for _ in range(4):
            send_code(client, wrong(secret, clock))
    for _ in range(2):
        client.post("/login", data={"username": TEST_USER, "password": "wrong-password-1"})
    throttled = send_code(client, app_code(secret, clock))
    assert throttled.status_code == 429 and "Too many attempts" in throttled.text


# --- Settings card --------------------------------------------------------------------

RECOVERY = re.compile(r"\b[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}\b")


def user_id(client):
    return client.app.state.users.find_user(TEST_USER).id


def start(client):
    assert location(client.post("/account/two-factor/start", follow_redirects=False)) == "/settings#two-factor"
    return client.app.state.users.two_factor(user_id(client)).pending


def enable(client, clock, secret, current=TEST_PASSWORD, code=None):
    return client.post(
        "/account/two-factor/enable",
        data={"code": code or app_code(secret, clock), "current": current},
        follow_redirects=False,
    )


def card(page) -> str:
    return page.text.split('id="two-factor"', 1)[1].split("</section>", 1)[0]


def test_settings_offers_the_setup(client):
    assert 'action="/account/two-factor/start"' in card(client.get("/settings"))


def test_setup_shows_qr_code_and_key(client):
    secret = start(client)
    page = card(client.get("/settings"))
    assert 'class="qr"' in page and " ".join(secret[i : i + 4] for i in range(0, 32, 4)) in page
    assert 'action="/account/two-factor/enable#two-factor"' in page and 'formaction="/account/two-factor/cancel"' in page


def test_cancel_drops_the_setup(client):
    start(client)
    assert location(client.post("/account/two-factor/cancel", follow_redirects=False)) == "/settings#two-factor"
    assert client.app.state.users.two_factor(user_id(client)).pending is None


def test_enable_needs_password_and_code(client, clock):
    secret = start(client)
    refused = enable(client, clock, secret, current="wrong-password-1")
    assert location(refused) == "/settings?two_factor_error=account.error.password_wrong#two-factor"
    refused = enable(client, clock, secret, code=wrong(secret, clock))
    assert location(refused) == "/settings?two_factor_error=two_factor.error.code#two-factor"
    assert "The code does not match" in card(client.get("/settings?two_factor_error=two_factor.error.code"))
    assert not client.app.state.users.has_two_factor(user_id(client))
    page = enable(client, clock, secret)
    assert page.status_code == 200 and "Two-factor sign-in is on" in page.text
    assert len(set(RECOVERY.findall(card(page)))) == 10
    assert client.app.state.users.has_two_factor(user_id(client))


def test_enable_without_setup_is_refused(client, clock):
    refused = enable(client, clock, totp.new_secret(), code="123456")
    assert location(refused) == "/settings?two_factor_error=two_factor.error.no_setup#two-factor"


def test_enable_ends_other_sessions(settings, clock, client):
    with TestClient(client.app) as other:
        sign_in(other)
        enable(client, clock, start(client))
        assert location(other.get("/", follow_redirects=False)).startswith("/login")
    assert client.get("/", follow_redirects=False).status_code == 200


def test_recovery_codes_are_shown_only_once(client, clock):
    enable(client, clock, start(client))
    page = card(client.get("/settings"))
    assert not RECOVERY.findall(page)
    assert "On since 2026-12-17. Recovery codes left: 10." in page


def test_new_recovery_codes_need_the_password(client, clock):
    first = RECOVERY.findall(card(enable(client, clock, start(client))))
    refused = client.post("/account/two-factor/recovery-codes", data={"current": "wrong-password-1"}, follow_redirects=False)
    assert location(refused) == "/settings?two_factor_error=account.error.password_wrong#two-factor"
    page = client.post("/account/two-factor/recovery-codes", data={"current": TEST_PASSWORD})
    new = RECOVERY.findall(card(page))
    assert page.status_code == 200 and len(set(new)) == 10 and not set(new) & set(first)
    assert not client.app.state.users.check_second_factor(user_id(client), first[0])


def test_disable_needs_the_password(client, clock):
    enable(client, clock, start(client))
    refused = client.post("/account/two-factor/disable", data={"current": "wrong-password-1"}, follow_redirects=False)
    assert location(refused) == "/settings?two_factor_error=account.error.password_wrong#two-factor"
    done = client.post("/account/two-factor/disable", data={"current": TEST_PASSWORD}, follow_redirects=False)
    assert location(done) == "/settings?two_factor=off#two-factor"
    assert not client.app.state.users.has_two_factor(user_id(client))
    assert "Two-factor sign-in is off." in card(client.get("/settings?two_factor=off"))


def test_two_factor_forms_are_throttled(client, caplog):
    caplog.set_level(logging.WARNING)
    for _ in range(10):
        client.post("/account/two-factor/disable", data={"current": "wrong-password-1"})
    assert f'two-factor change failed ip=testclient user="{TEST_USER}"' in [r.getMessage() for r in caplog.records]
    refused = client.post("/account/two-factor/disable", data={"current": TEST_PASSWORD}, follow_redirects=False)
    assert location(refused) == "/settings?two_factor_error=account.error.throttled#two-factor"


def test_unknown_two_factor_messages_are_ignored(client):
    page = card(client.get("/settings?two_factor_error=nonsense&two_factor=nonsense"))
    assert 'class="error"' not in page and 'class="notice' not in page


# --- review findings ------------------------------------------------------------------


def test_pending_sign_in_counts_an_attempt_before_the_check(clock):
    pending = PendingLogins(clock)
    token = pending.start(1, TEST_USER, "/")
    assert [pending.begin_attempt(token) is not None for _ in range(6)] == [True] * 5 + [False]
    assert pending.get(token) is None


def test_wrong_codes_are_limited_per_user(two_factor, clock):
    client, secret, _ = two_factor

    def sign_in_from(ip, wrong_codes):
        other = TestClient(client.app, client=(ip, 50000))
        login(other)
        for _ in range(wrong_codes):
            assert send_code(other, wrong(secret, clock)).status_code == 400
        return other

    sign_in_from("2001:db8:1::1", 4)
    sign_in_from("2001:db8:1::2", 4)
    sign_in_from("2001:db8:2::1", 2)
    throttled = send_code(sign_in_from("2001:db8:3::1", 0), app_code(secret, clock))
    assert throttled.status_code == 429 and "Too many attempts" in throttled.text


def test_enter_in_the_password_field_presses_no_button(client, clock):
    enable(client, clock, start(client))
    form = card(client.get("/settings")).split('action="/account/two-factor/disable"', 1)[1].split("</form>", 1)[0]
    first = re.search(r"<button[^>]*>", form).group(0)
    assert "disabled" in first and "hidden" in first


def test_pages_with_recovery_codes_are_not_cached(client, clock):
    shown = enable(client, clock, start(client))
    assert shown.headers["cache-control"] == "no-store"
    again = client.post("/account/two-factor/recovery-codes", data={"current": TEST_PASSWORD})
    assert again.headers["cache-control"] == "no-store"


def test_sending_switch_on_again_goes_back_to_the_card(client, clock):
    secret = start(client)
    enable(client, clock, secret)
    assert location(enable(client, clock, secret)) == "/settings#two-factor"
