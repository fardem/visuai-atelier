import logging
import re
from contextlib import closing
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from visuai_atelier.main import create_app
from visuai_atelier.web.auth import (
    COOKIE_NAME,
    LoginThrottle,
    new_setup_code,
    safe_next,
    setup_code_matches,
    throttle_key,
)

from .conftest import TEST_PASSWORD, TEST_USER, FakeClock, sign_in, signed_in

NEW_PASSWORD = "battery-staple-77"
CODE = re.compile(r"[A-HJ-NP-Z2-9]{4}-[A-HJ-NP-Z2-9]{4}")


def login(client, username=TEST_USER, password=TEST_PASSWORD, **extra):
    return client.post("/login", data={"username": username, "password": password, **extra}, follow_redirects=False)


def location(response) -> str:
    assert response.status_code == 303, response.status_code
    return response.headers["location"]


def setup_form(code, username=TEST_USER, password=TEST_PASSWORD, password2=None):
    return {"code": code, "username": username, "password": password, "password2": password2 or password}


# --- first start ------------------------------------------------------------------------


def test_first_start_leads_to_setup(settings, clock):
    with TestClient(create_app(settings, clock)) as client:
        assert location(client.get("/", follow_redirects=False)) == "/setup"
        assert location(client.post("/projects", data={"name": "Film"}, follow_redirects=False)) == "/setup"
        htmx = client.get("/balance", headers={"HX-Request": "true"})
        assert htmx.status_code == 401 and htmx.headers["HX-Redirect"] == "/setup"
        assert location(client.get("/login", follow_redirects=False)) == "/setup"
        assert client.get("/setup").status_code == 200


def test_setup_code_is_logged(settings, clock, caplog):
    caplog.set_level(logging.WARNING)
    app = create_app(settings, clock)
    code = app.state.setup_code
    assert CODE.fullmatch(code)
    lines = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING and "No user yet" in r.getMessage()]
    assert lines[-1] == f"No user yet. Open /setup and enter the code {code}"
    assert create_app(settings, clock).state.setup_code != code  # a new code at every start


def test_no_setup_code_logged_once_a_user_exists(settings, clock, caplog):
    create_app(settings, clock).state.users.create_user(TEST_USER, TEST_PASSWORD)
    caplog.clear()
    caplog.set_level(logging.WARNING)
    create_app(settings, clock)
    assert not [r for r in caplog.records if "No user yet" in r.getMessage()]


def test_setup_needs_the_code(settings, clock):
    app = create_app(settings, clock)
    users = app.state.users
    with TestClient(app) as client:
        wrong = client.post("/setup", data=setup_form("AAAA-AAAA"), follow_redirects=False)
        assert wrong.status_code == 400
        assert 'role="alert"' in wrong.text
        assert not users.has_users()
        mismatch = client.post("/setup", data=setup_form(app.state.setup_code, password2="something-else-1"))
        assert mismatch.status_code == 400 and not users.has_users()
        entered = app.state.setup_code.replace("-", "").lower()
        response = client.post("/setup", data=setup_form(entered), follow_redirects=False)
        assert location(response) == "/"
        assert COOKIE_NAME in response.headers["set-cookie"]
        assert users.find_user(TEST_USER) is not None
        assert client.get("/projects").status_code == 200


def test_setup_closed_once_a_user_exists(client):
    assert location(client.get("/setup", follow_redirects=False)) == "/login"
    response = client.post("/setup", data=setup_form(client.app.state.setup_code or "AAAA-AAAA", username="other"),
                           follow_redirects=False)
    assert location(response) == "/login"
    assert client.app.state.users.find_user("other") is None


# --- without a session ------------------------------------------------------------------


def test_pages_need_a_session(anon):
    assert location(anon.get("/projects", follow_redirects=False)) == "/login?next=/projects"
    with_query = anon.get("/projects/Film/gallery?path=Images&sort=name", follow_redirects=False)
    assert location(with_query) == "/login?next=/projects/Film/gallery%3Fpath%3DImages%26sort%3Dname"
    assert location(anon.post("/projects", data={"name": "Film"}, follow_redirects=False)) == "/login"


def test_htmx_without_session_gets_401(anon):
    r = anon.get("/balance", headers={"HX-Request": "true"})
    assert r.status_code == 401 and r.headers["HX-Redirect"] == "/login?next=/&code=ended"


@pytest.mark.parametrize("page, wanted", [
    ("http://testserver/projects/New%20York/generate?mode=video#top", "/projects/New%20York/generate?mode=video"),
    ("https://evil.example/projects", "/projects"),
    ("https://evil.example//x", "/"),
    ("http://[", "/"),
])
def test_htmx_redirect_carries_the_open_page(anon, page, wanted):
    r = anon.get("/balance", headers={"HX-Request": "true", "HX-Current-URL": page})
    assert r.status_code == 401
    target = urlsplit(r.headers["HX-Redirect"])
    assert (target.scheme, target.netloc, target.path) == ("", "", "/login")
    assert parse_qs(target.query) == {"next": [wanted], "code": ["ended"]}


def test_the_sign_in_page_names_the_ended_session(anon):
    page = anon.get("/login?next=/projects&code=ended").text
    assert SIGNED_OUT in page and 'name="next" value="/projects"' in page


SIGNED_OUT = "You are signed out. Nothing was changed. Sign in again."


@pytest.mark.parametrize("wanted, target", [
    ("/projects/Film/jobs", "/projects/Film/jobs"),
    ("/projects/New%2520York/gallery%3Fpath%3DShots", "/projects/New%20York/gallery?path=Shots"),
    ("https://evil.example/projects", "/"),
    ("//evil.example", "/"),
])
def test_the_login_page_with_a_session_goes_on_to_next(client, wanted, target):
    assert location(client.get(f"/login?next={wanted}&code=ended", follow_redirects=False)) == target
    assert location(client.get(f"/login?next={wanted}", follow_redirects=False)) == target


@pytest.mark.parametrize("method, headers", [
    ("POST", {"Accept": "application/json"}),
    ("POST", {"Sec-Fetch-Mode": "cors"}),
    ("POST", {"Sec-Fetch-Mode": "same-origin", "Accept": "*/*"}),
    ("GET", {"Accept": "application/json"}),
])
def test_script_requests_without_session_get_401_not_the_login(anon, method, headers):
    response = anon.request(method, "/projects/Film/images/delete", data={"path": "References/sheet.png"},
                            headers=headers, follow_redirects=False)
    assert response.status_code == 401
    assert "location" not in response.headers and "hx-redirect" not in response.headers
    assert response.json() == {"error": SIGNED_OUT}


@pytest.mark.parametrize("headers", [{}, {"Sec-Fetch-Mode": "navigate"}])
def test_form_posts_without_session_still_lead_to_the_login(anon, headers):
    assert location(anon.post("/logout", headers=headers, follow_redirects=False)) == "/login"
    assert location(anon.post("/projects", data={"name": "Film"}, headers=headers, follow_redirects=False)) == "/login"


PAGE_HEADERS = {"x-frame-options": "DENY", "x-content-type-options": "nosniff", "referrer-policy": "same-origin"}


def test_every_answer_refuses_frames_and_sniffing(client):
    answers = [
        client.get("/projects"),
        client.get("/static/app.css"),
        client.get("/balance", headers={"HX-Request": "true"}),
        client.post("/language", data={"lang": "de"}, follow_redirects=False),
        client.post("/language", data={"lang": "de"}, headers={"Origin": "https://evil.example"}),
    ]
    client.cookies.clear()
    answers += [
        client.get("/login"),
        client.get("/projects", follow_redirects=False),
        client.post("/projects/Film/images/delete", headers={"Accept": "application/json"}),
        client.get("/healthz"),
    ]
    for response in answers:
        assert {name: response.headers.get(name) for name in PAGE_HEADERS} == PAGE_HEADERS, response.request.url


def test_public_paths_without_login(anon):
    for path in ("/healthz", "/static/app.css", "/login"):
        assert anon.get(path, follow_redirects=False).status_code == 200, path


def test_webtemp_stays_public(anon, png):
    publication = anon.app.state.handover.publish([png])
    response = anon.get(publication.urls[0].removeprefix("https://atelier.example.com"))
    assert response.status_code == 200
    assert response.content == png.read_bytes()


# --- login ------------------------------------------------------------------------------


def test_login_sets_cookie_and_follows_next(anon):
    page = anon.get("/login?next=/settings")
    assert 'name="next" value="/settings"' in page.text
    response = login(anon, next="/settings")
    assert location(response) == "/settings"
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE_NAME}=")
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie and "Path=/" in cookie
    assert "Max-Age=2592000" in cookie
    assert "Secure" not in cookie
    assert anon.get("/settings").status_code == 200
    assert location(anon.get("/login", follow_redirects=False)) == "/"


def test_wrong_password_shows_one_message(anon):
    unknown = anon.post("/login", data={"username": "nobody", "password": "wrong-wrong-1"})
    wrong = anon.post("/login", data={"username": TEST_USER, "password": "wrong-wrong-1"})
    assert unknown.status_code == wrong.status_code == 400
    assert "Wrong username or password." in unknown.text and "Wrong username or password." in wrong.text
    assert "set-cookie" not in wrong.headers


def test_cookie_is_secure_over_https(settings, clock):
    app = create_app(settings, clock)
    app.state.users.create_user(TEST_USER, TEST_PASSWORD)
    with TestClient(app, base_url="https://testserver") as client:
        response = login(client)
    assert location(response) == "/"
    assert "Secure" in response.headers["set-cookie"]


@pytest.mark.parametrize("target", ["//evil.example", "/\\evil.example", "https://evil.example", "javascript:alert(1)"])
def test_next_stays_on_the_site(anon, target):
    assert location(login(anon, next=target)) == "/"


def test_failed_login_logs_one_fixed_line(anon, caplog):
    anon.post("/login", data={"username": 'a"b\nc', "password": "wrong-wrong-1"})
    assert [r.getMessage() for r in caplog.records if "login failed" in r.getMessage()] == \
        ["login failed ip=testclient user=\"a'bc\""]


def test_failed_login_log_line_is_short(anon, caplog):
    anon.post("/login", data={"username": "x" * 100 + "\u202e\x00", "password": "wrong-wrong-1"})
    [line] = [r.getMessage() for r in caplog.records if "login failed" in r.getMessage()]
    assert line == f'login failed ip=testclient user="{"x" * 64}"'


def test_eleventh_attempt_is_throttled(anon, clock):
    for _ in range(10):
        assert login(anon, password="wrong-wrong-1").status_code == 400
    blocked = login(anon)
    assert blocked.status_code == 429
    assert "Too many attempts. Please try again in 15 minutes." in blocked.text
    assert "set-cookie" not in blocked.headers
    clock.advance(minutes=15)
    assert location(login(anon)) == "/"


def test_wrong_setup_codes_count_as_failed_attempts(settings, clock, caplog):
    app = create_app(settings, clock)
    with TestClient(app) as client:
        for _ in range(10):
            assert client.post("/setup", data=setup_form("AAAA-AAAA")).status_code == 400
        assert client.post("/setup", data=setup_form(app.state.setup_code)).status_code == 429
    assert not app.state.users.has_users()
    assert len([r for r in caplog.records if r.getMessage() == f'login failed ip=testclient user="{TEST_USER}"']) == 10


# --- session ----------------------------------------------------------------------------


def test_logout_ends_the_session(client):
    token = client.cookies[COOKIE_NAME]
    response = client.post("/logout", follow_redirects=False)
    assert location(response) == "/login"
    assert f'{COOKIE_NAME}=""' in response.headers["set-cookie"] and "Max-Age=0" in response.headers["set-cookie"]
    client.cookies.set(COOKIE_NAME, token)
    assert location(client.get("/projects", follow_redirects=False)) == "/login?next=/projects"


def test_session_survives_a_restart(settings, clock):
    with signed_in(create_app(settings, clock)) as first:
        token = first.cookies[COOKIE_NAME]
    with TestClient(create_app(settings, clock), cookies={COOKIE_NAME: token}) as second:
        assert second.get("/projects", follow_redirects=False).status_code == 200


def test_password_change_keeps_only_this_session(client):
    with closing(sign_in(TestClient(client.app))) as other:  # a second device
        response = client.post(
            "/account/password",
            data={"current": TEST_PASSWORD, "password": NEW_PASSWORD, "password2": NEW_PASSWORD},
            follow_redirects=False,
        )
        assert location(response) == "/settings?account=saved#account"
        assert location(other.get("/projects", follow_redirects=False)) == "/login?next=/projects"
    assert client.get("/projects", follow_redirects=False).status_code == 200
    assert client.app.state.users.authenticate(TEST_USER, NEW_PASSWORD) is not None


def test_password_change_needs_the_current_password(client):
    response = client.post(
        "/account/password",
        data={"current": "wrong-wrong-1", "password": NEW_PASSWORD, "password2": NEW_PASSWORD},
        follow_redirects=False,
    )
    assert location(response) == "/settings?account_error=account.error.password_wrong#account"
    assert client.app.state.users.authenticate(TEST_USER, TEST_PASSWORD) is not None


@pytest.mark.parametrize(
    ("password", "password2", "key"),
    [(NEW_PASSWORD, "battery-staple-78", "password_mismatch"), ("short-1", "short-1", "password_short")],
)
def test_password_change_refuses_bad_new_passwords(client, password, password2, key):
    response = client.post(
        "/account/password",
        data={"current": TEST_PASSWORD, "password": password, "password2": password2},
        follow_redirects=False,
    )
    assert location(response) == f"/settings?account_error=account.error.{key}#account"
    assert client.app.state.users.authenticate(TEST_USER, TEST_PASSWORD) is not None


def change_password(client, current):
    data = {"current": current, "password": NEW_PASSWORD, "password2": NEW_PASSWORD}
    return location(client.post("/account/password", data=data, follow_redirects=False))


def test_wrong_current_password_is_a_failed_attempt(client, caplog):
    assert change_password(client, "wrong-wrong-1") == "/settings?account_error=account.error.password_wrong#account"
    assert len(client.app.state.login_throttle._failures["testclient"]) == 1
    assert [r.getMessage() for r in caplog.records if "failed" in r.getMessage()] == \
        [f'password change failed ip=testclient user="{TEST_USER}"']


def test_password_form_is_throttled(client):
    for _ in range(10):
        assert change_password(client, "wrong-wrong-1") == "/settings?account_error=account.error.password_wrong#account"
    assert change_password(client, TEST_PASSWORD) == "/settings?account_error=account.error.throttled#account"
    users = client.app.state.users
    assert users.authenticate(TEST_USER, TEST_PASSWORD) is not None
    assert users.authenticate(TEST_USER, NEW_PASSWORD) is None


def test_password_form_and_login_share_the_counter(client):
    for _ in range(5):
        assert login(client, password="wrong-wrong-1").status_code == 400
        assert change_password(client, "wrong-wrong-1") == "/settings?account_error=account.error.password_wrong#account"
    assert change_password(client, TEST_PASSWORD) == "/settings?account_error=account.error.throttled#account"
    assert login(client).status_code == 429


def test_logout_all_ends_every_session(client):
    with closing(sign_in(TestClient(client.app))) as other:  # a second device
        token = client.cookies[COOKIE_NAME]
        response = client.post("/account/logout-all", follow_redirects=False)
        assert location(response) == "/login"
        assert "Max-Age=0" in response.headers["set-cookie"]
        client.cookies.set(COOKIE_NAME, token)
        for each in (client, other):
            assert location(each.get("/projects", follow_redirects=False)) == "/login?next=/projects"


def test_cookie_renewed_while_in_use(client, clock):
    assert "set-cookie" not in client.get("/projects").headers
    clock.advance(minutes=6)
    response = client.get("/projects")
    assert response.status_code == 200
    cookie = response.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE_NAME}={client.cookies[COOKIE_NAME]};") and "Max-Age=2592000" in cookie


def test_logout_after_a_pause_still_clears_the_cookie(client, clock):
    clock.advance(minutes=6)  # the session is renewed by this request; the logout must win
    response = client.post("/logout", follow_redirects=False)
    [cookie] = response.headers.get_list("set-cookie")
    assert "Max-Age=0" in cookie


def test_expired_session_leads_to_login(client, clock):
    clock.advance(days=31)
    assert location(client.get("/projects", follow_redirects=False)) == "/login?next=/projects"


def test_cross_site_post_still_refused(client):
    response = client.post("/logout", headers={"Origin": "https://evil.example"}, follow_redirects=False)
    assert response.status_code == 403
    assert client.get("/projects", follow_redirects=False).status_code == 200


def test_pages_know_the_user(client):
    assert client.get("/projects").context["user"].username == TEST_USER


# --- building blocks --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (None, "/"),
        ("", "/"),
        ("/projects/Film/gallery?path=Images", "/projects/Film/gallery?path=Images"),
        ("//evil.example", "/"),
        ("/\\evil.example", "/"),
        ("/\t/evil.example", "/"),
        ("/ok\r\nSet-Cookie: x=1", "/"),
        ("https://evil.example", "/"),
        ("javascript:alert(1)", "/"),
        ("evil.example", "/"),
    ],
)
def test_safe_next(value, expected):
    assert safe_next(value) == expected


def test_setup_code_shape_and_match():
    code = new_setup_code()
    assert CODE.fullmatch(code)
    assert setup_code_matches(code, code)
    assert setup_code_matches(f" {code.lower().replace('-', ' ')} ", code)
    assert not setup_code_matches("AAAA-AAAA" if code != "AAAA-AAAA" else "BBBB-BBBB", code)
    assert not setup_code_matches("", code)
    assert not setup_code_matches("ä" * 8, code)


def test_throttle_slides_per_address():
    clock = FakeClock()
    throttle = LoginThrottle(clock, limit=3, window=timedelta(minutes=15))
    for minute in range(3):
        assert throttle.wait_for("1.2.3.4") is None
        throttle.record_failure("1.2.3.4")
        clock.advance(minutes=1)
    assert throttle.wait_for("1.2.3.4") == timedelta(minutes=12)
    assert throttle.wait_for("5.6.7.8") is None
    clock.advance(minutes=12)
    assert throttle.wait_for("1.2.3.4") is None  # the first failure left the window
    clock.advance(minutes=15)
    assert throttle.wait_for("1.2.3.4") is None
    assert "1.2.3.4" not in throttle._failures  # empty entries are removed


@pytest.mark.parametrize(
    ("ip", "key"),
    [
        ("2001:db8:1:2:aaaa::1", "2001:db8:1:2::/64"),
        ("2001:DB8:1:2:ffff:ffff:ffff:ffff", "2001:db8:1:2::/64"),
        ("::ffff:203.0.113.9", "203.0.113.9"),
        ("203.0.113.9", "203.0.113.9"),
        ("testclient", "testclient"),
        ("unknown", "unknown"),
    ],
)
def test_throttle_key_groups_ipv6_by_64(ip, key):
    assert throttle_key(ip) == key


def test_throttle_counts_one_ipv6_network_together():
    throttle = LoginThrottle(FakeClock(), limit=3)
    for host in range(3):
        throttle.record_failure(f"2001:db8:1:2::{host + 1}")
    assert throttle.wait_for("2001:db8:1:2:dead:beef::7") is not None
    assert throttle.wait_for("2001:db8:1:3::1") is None


def test_throttle_keeps_ipv4_addresses_apart():
    throttle = LoginThrottle(FakeClock(), limit=3)
    for _ in range(3):
        throttle.record_failure("203.0.113.9")
    assert throttle.wait_for("203.0.113.9") is not None
    assert throttle.wait_for("203.0.113.10") is None
