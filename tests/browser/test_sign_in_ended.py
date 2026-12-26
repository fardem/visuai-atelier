"""An ended sign-in: that of a sign-in page in front of the app is named, that of the app leads back to the open page."""

import re
from urllib.parse import parse_qs, urlsplit

import pytest
from playwright.sync_api import Page, expect
from starlette.responses import RedirectResponse

from ..conftest import TEST_PASSWORD, TEST_USER
from ..test_generate_web import png_bytes
from .test_layout import add_preset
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


def test_an_upload_without_a_session_leads_back(page, problems):
    open_page(page, "?mode=image")
    page.locator("#prompt").fill("Night at the harbour.")
    page.context.clear_cookies()
    page.locator("#library-files").set_input_files({"name": "d.png", "mimeType": "image/png", "buffer": png_bytes()})
    expect_sign_in(page)
    problems.clear()  # the browser logs the 401


def test_an_upload_without_a_session_keeps_the_text_of_a_dialog(page, studio, problems):
    open_page(page, "?mode=image")
    held = []
    page.route("**/references", held.append)
    with page.expect_request("**/references"):
        page.locator("#library-files").set_input_files({"name": "d.png", "mimeType": "image/png", "buffer": png_bytes()})
    page.locator("#snippet-row [data-first]").click()
    text = page.locator("#snippet-text")
    text.fill("slow push-in")
    studio.app.state.users.end_all_sessions(1)
    held[0].continue_()
    expect(message(page, SIGNED_OUT)).to_be_visible()
    expect(text).to_have_value("slow push-in")
    problems.clear()  # the browser logs the 401


def test_a_preset_without_a_session_leads_back(page, problems):
    add_preset(page, "Film still")
    open_page(page, "?mode=image")
    page.context.clear_cookies()
    page.locator("#preset-row .tag", has_text="Film still").click()
    expect_sign_in(page)
    problems.clear()  # the browser logs the 401


GALLERY = "/projects/Film/gallery?path=References"


def expect_way_back_to_the_gallery(page: Page) -> None:
    expect(page).to_have_url(re.compile("/login"))
    expect(page.locator("input[name=next]")).to_have_value(GALLERY)
    expect(page.locator(".error")).to_have_text(SIGNED_OUT)


def delete_a(page: Page) -> None:
    tile = page.locator('.tile[data-name="a.png"]')
    tile.hover()
    tile.locator("form.delete button").click()
    page.locator("#confirm-dialog").get_by_role("button", name="Delete").click()


def test_deleting_at_a_tile_without_a_session_leads_back(page, studio, problems):
    page.goto(GALLERY)
    page.context.clear_cookies()
    delete_a(page)
    expect_way_back_to_the_gallery(page)
    assert (studio.project / "References" / "a.png").exists()
    problems.clear()  # the browser logs the 401


def test_the_way_back_after_a_refused_upload_is_the_gallery(page, problems):
    page.goto(GALLERY)
    page.locator("input[type=file]").first.set_input_files({"name": "d.png", "mimeType": "image/png", "buffer": b"no image"})
    expect(page).to_have_url(re.compile("/gallery/upload"))
    page.context.clear_cookies()
    delete_a(page)
    expect_way_back_to_the_gallery(page)
    problems.clear()  # the browser logs the 400 and the 401


def test_deleting_at_a_tile_names_a_sign_in_in_front_of_the_app(page, gate):
    page.goto(GALLERY)
    gate()
    delete_a(page)
    expect(message(page, "The sign-in has expired. Reload the page.")).to_be_visible()


def test_undo_of_a_delete_without_a_session_leads_back(page, studio, problems):
    page.goto(GALLERY)
    delete_a(page)
    undo = page.locator(".toast").get_by_role("button", name="Undo")
    undo.wait_for()
    page.wait_for_load_state("networkidle")
    page.context.clear_cookies()
    undo.click()
    expect_way_back_to_the_gallery(page)
    problems.clear()  # the browser logs the 401


def test_a_typed_name_outlasts_an_ended_session(page, problems):
    page.goto(GALLERY)
    page.locator("[data-lightbox]").first.click()
    dialog = page.locator("#lightbox")
    dialog.locator("[data-rename-open]").click()
    name = dialog.locator("input[name=new_name]")
    name.fill("boat")
    page.context.clear_cookies()
    name.press("Enter")
    expect(dialog.locator(".rename-error")).to_have_text(SIGNED_OUT)
    expect(name).to_have_value("boat")
    problems.clear()  # the browser logs the 401
