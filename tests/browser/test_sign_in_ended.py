"""An ended sign-in: that of a sign-in page in front of the app is named, that of the app leads back to the open page."""

import re
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import Page, expect
from starlette.responses import RedirectResponse

from ..conftest import TEST_PASSWORD, TEST_USER
from ..test_generate_web import png_bytes
from .test_roles import open_page, sent_jobs

pytestmark = pytest.mark.browser

SIGNED_OUT = "You are signed out. Nothing was changed. Sign in again."


@pytest.fixture
def gate(studio, problems):
    """Called, it answers every request like a proxy whose sign-in has expired."""
    def close() -> None:
        async def send_away(scope, receive, send):
            await RedirectResponse("https://auth.example.com/?rd=x", 302)(scope, receive, send)

        studio.app.middleware_stack = send_away

    yield close
    problems.clear()  # the refused way to auth.example.com


def message(page: Page, text: str):
    return page.locator(".toast.is-error", has_text=text)


def clear_messages(page: Page) -> None:
    page.locator(".toast").evaluate_all("toasts => toasts.forEach(toast => toast.remove())")


def test_a_sign_in_in_front_of_the_app_is_named(page, gate):
    open_page(page)
    page.locator("#prompt").fill("Night at the harbour.")
    gate()
    page.locator("#library-search").fill("a")
    expect(message(page, "The sign-in has expired. Reload the page.")).to_be_visible()
    clear_messages(page)
    page.get_by_role("button", name="Generate").click()
    expect(message(page, "The sign-in has expired. Reload the page.")).to_be_visible()
    expect(page.locator("#prompt")).to_have_value("Night at the harbour.")


def test_an_upload_names_the_ended_sign_in(page, gate):
    open_page(page)
    gate()
    page.locator("#library-files").set_input_files({"name": "d.png", "mimeType": "image/png", "buffer": png_bytes()})
    expect(message(page, "The sign-in has expired. Reload the page.")).to_be_visible()


def test_a_lost_connection_is_named_as_before(page, problems):
    open_page(page)
    page.locator("#prompt").fill("Night at the harbour.")
    page.route("**/*", lambda route: route.abort())
    page.locator("#library-search").fill("a")
    expect(message(page, "no connection to the server")).to_be_visible()
    clear_messages(page)
    page.get_by_role("button", name="Generate").click()
    expect(message(page, "no connection to the server")).to_be_visible()
    problems.clear()


def expect_sign_in(page: Page) -> None:
    """The sign-in page with the reason and the way back to Generate."""
    expect(page).to_have_url(re.compile("/login"))
    assert parse_qs(urlsplit(page.url).query) == {"next": ["/projects/Film/generate?mode=image"], "code": ["ended"]}
    expect(page.locator(".error")).to_have_text(SIGNED_OUT)


def test_the_way_back_after_a_session_has_ended(page, problems):
    open_page(page, "?mode=image")
    page.locator("#prompt").fill("Night at the harbour.")
    page.context.clear_cookies()
    page.locator(".library-head .seg label", has_text="Recent").click()
    expect_sign_in(page)
    page.locator("[name=username]").fill(TEST_USER)
    page.locator("[name=password]").fill(TEST_PASSWORD)
    page.keyboard.press("Enter")
    expect(page).to_have_url(re.compile("/projects/Film/generate"))
    expect(page.locator("#prompt")).to_have_value("Night at the harbour.")
    problems.clear()  # the browser logs the 401


def test_sending_without_a_session_names_the_reason(page, studio, problems):
    open_page(page, "?mode=image")
    page.locator("#prompt").fill("Night at the harbour.")
    page.context.clear_cookies()
    page.get_by_role("button", name="Generate").click()
    expect_sign_in(page)
    assert sent_jobs(studio) == []
    problems.clear()  # the browser logs the 401


def test_the_gallery_leads_back_after_a_session_has_ended(page, studio, problems):
    page.goto("/projects/Film/gallery?path=References")
    page.locator("[data-lightbox]").first.click()
    dialog = page.locator("#lightbox")
    dialog.locator("[data-rename-open]").click()

    def end_session(route) -> None:  # after the renaming, before the list is loaded again
        studio.app.state.users.end_all_sessions(1)
        route.continue_()

    page.route(re.compile("/gallery\\?"), end_session)
    dialog.locator("input[name=new_name]").fill("boat")
    dialog.locator("input[name=new_name]").press("Enter")
    expect(page).to_have_url(re.compile("/login"))
    expect(page.locator("input[name=next]")).to_have_value("/projects/Film/gallery?path=References")
    expect(page.locator(".error")).to_have_text(SIGNED_OUT)
    problems.clear()  # the browser logs the 401
