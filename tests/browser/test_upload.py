"""Upload in the gallery: the note while it runs, one upload at a time, the size checked before sending.

On Generate the references are uploaded without leaving the page; until the answer is there nothing is sent.
"""

import json
import re
import threading
from types import SimpleNamespace

import pytest
from playwright.sync_api import Page, expect
from starlette.concurrency import run_in_threadpool

from visuai_atelier.web import gallery_actions

from ..conftest import make_clip
from ..test_gallery_actions import listing, png_bytes
from .test_roles import sent_jobs
from .test_sending import ready, submit

pytestmark = pytest.mark.browser

SHOTS = "/projects/Film/gallery?path=Shots"
CHOICE = "#upload-form input[type=file]"
# A real drop needs a file manager; the page sees the same events.
DROP = """([name, bytes]) => {
  const data = new DataTransfer();
  data.items.add(new File([new Uint8Array(bytes)], name));
  for (const type of ["dragenter", "dragover", "drop"]) {
    document.body.dispatchEvent(new DragEvent(type, { dataTransfer: data, bubbles: true, cancelable: true }));
  }
}"""
# Playwright reaches a page only after its upload, so the page writes down each change of its messages itself.
WATCH = """() => {
  const seen = [""];
  setInterval(() => {
    const now = [...document.querySelectorAll("#toasts .toast")].map(toast => toast.textContent).join("|");
    if (now !== seen.at(-1)) {
      seen.push(now);
      sessionStorage.setItem("seen", JSON.stringify(seen));
    }
  }, 50);
}"""


@pytest.fixture
def held(monkeypatch):
    """Every upload waits at the server until go is set; count is how many arrived."""
    stage, state = gallery_actions.stage_uploads, SimpleNamespace(count=0, go=threading.Event())

    async def wait(*args):
        state.count += 1
        await run_in_threadpool(state.go.wait, 20)
        return await stage(*args)

    monkeypatch.setattr(gallery_actions, "stage_uploads", wait)
    yield state
    state.go.set()


def choose(page: Page, *files: tuple[str, bytes]) -> None:
    page.locator(CHOICE).set_input_files(
        [{"name": name, "mimeType": "application/octet-stream", "buffer": content} for name, content in files])


def test_one_upload_runs_at_a_time_and_is_shown(page, studio, held, tmp_path):
    page.goto(SHOTS)
    page.evaluate(WATCH)
    page.evaluate(f"file => setTimeout({DROP}, 1000, file)", ["second.png", list(png_bytes())])
    clip = make_clip(tmp_path / "clip.mov", container="mov").read_bytes()
    choose(page, ("S02.mov", clip), ("sheet.png", png_bytes()))
    page.wait_for_timeout(5000)  # longer than any other message without a button stays
    held.go.set()
    expect(page.locator("body")).to_contain_text("Files uploaded: 2.")
    assert held.count == 1
    assert json.loads(page.evaluate("sessionStorage.getItem('seen')")) == ["", "Uploading …"]
    assert listing(studio.project / "Shots") == ["S01.mp4", "S02.mov", "sheet.png"]


def test_a_dropped_file_is_uploaded_into_the_open_folder(page, studio):
    page.goto(SHOTS)
    page.evaluate(DROP, ["sheet.png", list(png_bytes())])
    expect(page.locator("body")).to_contain_text("Files uploaded: 1.")
    assert listing(studio.project / "Shots") == ["S01.mp4", "sheet.png"]


def test_a_selection_above_the_limit_is_not_sent(page, studio, held, monkeypatch):
    monkeypatch.setattr(studio.app.state.settings, "upload_max_mb", 1)
    held.go.set()
    page.goto(SHOTS)
    half = png_bytes() + bytes(600 * 1024)
    choose(page, ("a.png", half), ("b.png", half))
    expect(page.locator("#toasts .toast", has_text="larger than 1 MB")).to_be_visible()
    expect(page.locator(CHOICE)).to_have_value("")  # else a browser does not report the same choice again
    assert held.count == 0
    choose(page, ("a.png", half))
    expect(page.locator("body")).to_contain_text("Files uploaded: 1.")
    assert held.count == 1


def test_a_refused_file_is_named_and_another_can_be_chosen(page, studio, problems):
    page.goto(SHOTS)
    choose(page, ("sheet.png", png_bytes()), ("notes.mp4", b"no clip"))
    expect(page.locator("body")).to_contain_text(
        "Nothing was uploaded: notes.mp4 is not a readable image (PNG, JPEG, WebP) or video (MP4, MOV).")
    assert any("400" in problem for problem in problems)
    problems.clear()
    assert listing(studio.project / "Shots") == ["S01.mp4"]
    choose(page, ("sheet.png", png_bytes()))
    expect(page.locator("body")).to_contain_text("Files uploaded: 1.")


def test_a_page_left_during_an_upload_is_ready_for_the_next(page, held):
    # The event stands for Back: Playwright switches off the cache that keeps a page for it.
    page.goto(SHOTS)
    page.evaluate(f"""file => setTimeout(() => {{
      dispatchEvent(new PageTransitionEvent("pagehide", {{ persisted: true }}));
      sessionStorage.setItem("choice", document.querySelector("{CHOICE}").value);
      ({DROP})(file);
    }}, 1000)""", ["b.png", list(png_bytes())])
    choose(page, ("a.png", png_bytes()))
    page.wait_for_timeout(2000)
    held.go.set()
    expect(page.locator("body")).to_contain_text("Files uploaded: 1.")
    assert held.count == 2
    assert page.evaluate("sessionStorage.getItem('choice')") == ""


# --- references on Generate -------------------------------------------------------------


def add_reference(page: Page, content: bytes = b"") -> None:
    page.locator("#library-files").set_input_files(
        {"name": "d.png", "mimeType": "image/png", "buffer": content or png_bytes()})


def error(page: Page, text: str):
    return page.locator(".toast.is-error", has_text=text)


def test_generate_waits_for_an_upload(page, studio):
    ready(page)
    waiting = []
    page.route(re.compile("/references$"), waiting.append)
    add_reference(page)
    expect(page.locator(".toast")).to_have_text("Uploading …")
    expect(submit(page)).to_be_disabled()
    page.locator("#prompt").press("Control+Enter")
    waiting[0].continue_()
    expect(page.locator(".ref-tile")).to_have_attribute("data-path", "References/d.png")
    expect(submit(page)).to_be_enabled()
    expect(page.locator(".toast", has_text="Uploading …")).to_have_count(0)
    assert sent_jobs(studio) == []


@pytest.mark.parametrize("answer, text", [
    (lambda route: route.fulfill(status=500, body="broken"), "Nothing was uploaded"),
    (lambda route: route.abort(), "no connection to the server")], ids=["500", "no answer"])
def test_generate_is_free_after_a_failed_upload(page, problems, answer, text):
    ready(page)
    page.route(re.compile("/references$"), answer)
    add_reference(page)
    expect(error(page, text)).to_be_visible()
    expect(submit(page)).to_be_enabled()
    expect(page.locator(".toast")).to_have_count(1)
    problems.clear()


def test_a_refused_reference_is_named(page, problems):
    ready(page)
    add_reference(page, png_bytes()[:40])
    expect(error(page, "Nothing was uploaded: d.png is not a readable image (PNG, JPEG, WebP).")).to_be_visible()
    problems.clear()


def test_references_that_came_before_a_refusal_are_counted(page, problems):
    ready(page)
    page.route(re.compile("/references$"), lambda route: route.fulfill(
        status=500, json={"error": "Files uploaded: 1 of 2.", "paths": ["References/a.png"]}))
    add_reference(page)
    expect(error(page, "Files uploaded: 1 of 2.")).to_have_text("Files uploaded: 1 of 2.")
    problems.clear()


def test_references_above_the_limit_are_not_sent(page, studio, monkeypatch):
    monkeypatch.setattr(studio.app.state.settings, "upload_max_mb", 1)
    ready(page)
    sent = []
    page.on("request", lambda request: request.url.endswith("/references") and sent.append(request.url))
    large = png_bytes() + bytes(1024 * 1024)
    add_reference(page, large)
    expect(error(page, "larger than 1 MB")).to_have_count(1)
    page.locator(".library-head .seg label", has_text="Recent").click()
    expect(page.locator("input[name=library-view][value=recent][checked]")).to_have_count(1)  # loaded again
    add_reference(page, large)
    expect(error(page, "larger than 1 MB")).to_have_count(2)
    expect(submit(page)).to_be_enabled()
    assert sent == []


def test_the_limit_of_the_proxy_is_named(page, problems):
    ready(page)
    page.route(re.compile("/references$"), lambda route: route.fulfill(
        status=413, content_type="text/html", body="<h1>413 Request Entity Too Large</h1>"))
    add_reference(page)
    expect(error(page, "the proxy in front of the app does not accept uploads this large (413)")).to_be_visible()
    expect(submit(page)).to_be_enabled()
    problems.clear()
