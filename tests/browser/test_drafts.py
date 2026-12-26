"""The draft of the Generate page goes on at another device; what was typed is never lost on the way."""

import json
import re
import time
from contextlib import contextmanager

import pytest
from playwright.sync_api import Page, expect

from visuai_atelier.web.deps import STATIC_DIR

from ..conftest import TEST_PASSWORD, TEST_USER
from ..test_inbox import JOB, add_result
from .conftest import WAIT_MS
from .test_layout import add_preset
from .test_presets import GPT, apply, choose, menu, pick_service, tag

pytestmark = pytest.mark.browser

QUICK = re.sub(r"SEND_MS = \d+", "SEND_MS = 400", (STATIC_DIR / "drafts.js").read_text("utf-8"))
SAVED_MS = 900  # longer than generate.js and QUICK wait before a change is sent
DRAFTS = re.compile("/drafts/")
OLD = {"prompt": "Night.", "references": ["References/a.png"], "folder": "", "fields": {"kind": "image", "count": "3"}}


def send_quickly(context) -> None:
    """The tests wait 0.4 instead of 3 seconds for each change."""
    context.route("**/static/drafts.js*", lambda route: route.fulfill(body=QUICK, content_type="text/javascript"))


@pytest.fixture(autouse=True)
def quick(page):
    send_quickly(page.context)


@pytest.fixture
def phone(studio, chromium):
    context = chromium.new_context(base_url=studio.url, viewport={"width": 390, "height": 844}, has_touch=True,
                                   is_mobile=True, locale="en-US")
    send_quickly(context)
    page = context.new_page()
    page.set_default_timeout(WAIT_MS)
    assert page.request.post("/login", form={"username": TEST_USER, "password": TEST_PASSWORD}).ok
    yield page
    context.close()


def ready(page: Page) -> None:
    page.wait_for_function("window.atelierCard && !atelierCard.loading")
    page.locator("#price > span:not(.muted)").wait_for()


def open_page(page: Page, kind: str = "image", project: str = "Film") -> None:
    page.goto(f"/projects/{project}/generate?mode={kind}")
    ready(page)


def prompt(page: Page):
    return page.locator("#prompt")


def note(page: Page):
    return page.locator("#draft-note")


def stored(page: Page, kind: str = "image", project: str = "Film") -> dict | None:
    return page.request.get(f"/projects/{project}/drafts/{kind}").json()


def expect_stored(page: Page, text: str, **where) -> dict:
    for _ in range(50):
        found = stored(page, **where)
        if found and found["draft"]["prompt"] == text:
            return found
        page.wait_for_timeout(100)
    raise AssertionError(found)


def expect_saved(page: Page, **where) -> None:
    """Waits until the server has the card as it stands, and the page knows."""
    for _ in range(50):
        found, card = stored(page, **where), json.loads(page.evaluate("JSON.stringify(atelierCard.draft())"))
        if found and found["draft"] == card and unconfirmed(page) == []:
            return
        page.wait_for_timeout(100)
    raise AssertionError((found, card, unconfirmed(page)))


def unconfirmed(page: Page) -> list[str]:
    """The prompts that localStorage keeps for the server."""
    return page.evaluate("""Object.keys(localStorage).filter(key => /draft\\./i.test(key))
      .map(key => JSON.parse(localStorage.getItem(key))).map(record => (record.draft || record).prompt)""")


def come_back(page: Page) -> None:
    page.evaluate("dispatchEvent(new Event('focus'))")


def requests(page: Page) -> list[str]:
    """Filled with the method of each request for a draft from now on."""
    seen: list[str] = []
    page.on("request", lambda request: DRAFTS.search(request.url) and seen.append(request.method))
    return seen


@pytest.fixture
def broken(studio):
    """with broken(): the server saves no draft. Unlike page.route this also holds for a page that is being left."""
    @contextmanager
    def outage():
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(studio.app.state.drafts, "save", lambda *args: 1 / 0)
            yield

    return outage


def write_before_the_prompt(page: Page, text: str) -> None:
    page.evaluate("atelierCard.setTexts({before: 'Film still.'})")
    page.locator("#around-before .line").click()
    page.locator("#around-before textarea").fill(text)


def before_the_prompt(page: Page) -> str:
    return page.evaluate("atelierCard.texts().before")


def undo(page: Page, text: str) -> None:
    page.locator(".toast", has_text=text).get_by_role("button", name="Undo").click()


# --- one device after the other -----------------------------------------------------------------


@pytest.mark.parametrize("kind", ["image", "video"])
def test_nothing_is_sent_while_nothing_changes(page, kind):
    seen = requests(page)
    open_page(page, kind)
    page.wait_for_timeout(SAVED_MS)
    page.reload()
    ready(page)
    assert seen == [] and stored(page, kind) is None and unconfirmed(page) == []
    prompt(page).fill("0–3 s: night. 3–6 s: a lake.")
    page.locator(".tile.pick[data-path='References/a.png']").click()
    expect_stored(page, "0–3 s: night. 3–6 s: a lake.", kind=kind)
    expect_saved(page, kind=kind)
    before = stored(page, kind)
    page.reload()
    ready(page)
    seen.clear()
    page.wait_for_timeout(SAVED_MS)
    page.goto("/projects")
    page.wait_for_timeout(300)
    assert seen == [] and stored(page, kind) == before and unconfirmed(page) == []


def test_the_phone_goes_on_and_the_pc_follows(page, phone):
    open_page(page)
    page.locator(".tile.pick[data-path='References/a.png']").click()
    page.locator(".ref-tile .role").fill("red boat")
    prompt(page).fill("Night.")
    page.locator("[data-chip=count] > .chip-button").click()
    page.locator("[data-chip=count] .chip-panel label", has_text="3").click()
    expect_stored(page, "Night.")
    open_page(phone)
    expect(prompt(phone)).to_have_value("Night.")
    expect(phone.locator(".ref-tile .role")).to_have_value("red boat")
    assert phone.evaluate("atelierCard.fields().count") == "3"
    expect(phone.locator(".toast")).to_have_count(0)
    prompt(phone).fill("Night at the lake.")
    expect_stored(phone, "Night at the lake.")
    come_back(page)
    expect(prompt(page)).to_have_value("Night at the lake.")
    expect(note(page)).to_be_hidden()
    undo(page, "Newer version loaded.")
    expect(prompt(page)).to_have_value("Night.")
    expect_stored(page, "Night.")


def test_the_offer_to_undo_goes_with_the_next_change(page, phone):
    open_page(page)
    prompt(page).fill("Night.")
    expect_stored(page, "Night.")
    open_page(phone)
    toasts = phone.locator(".toast", has_text="Newer version loaded.")
    for text in ("Night at the lake.", "Night in the city."):
        prompt(page).fill(text)
        expect_stored(page, text)
        come_back(phone)
        expect(prompt(phone)).to_have_value(text)
        expect(toasts).to_have_count(1)
    prompt(phone).press_sequentially(" Rain.")
    expect(toasts).to_have_count(0)


def test_generate_waits_after_the_text_was_replaced(page, phone, studio):
    """A click at that moment means the text that stood there before."""
    page.clock.install()
    open_page(page)
    prompt(page).fill("Night.")
    page.clock.run_for(1000)
    expect_stored(page, "Night.")
    expect_saved(page)
    open_page(phone)
    prompt(phone).fill("Night at the lake.")
    expect_stored(phone, "Night at the lake.")
    come_back(page)
    expect(prompt(page)).to_have_value("Night at the lake.")
    page.wait_for_function("!atelierCard.loading")
    page.clock.run_for(800)
    button = page.get_by_role("button", name="Generate")
    expect(button).to_be_disabled()
    prompt(page).press("Control+Enter")
    page.clock.run_for(300)
    expect(button).to_be_enabled()
    assert studio.reapi.submits == []


def test_a_change_while_the_rows_of_the_new_draft_load_is_saved(page, phone):
    open_page(page)
    page.locator(".tile.pick[data-path='References/a.png']").click()
    page.locator(".ref-tile .role").fill("red boat")
    prompt(page).fill("Night.")
    expect_stored(page, "Night.")
    expect_saved(page)
    open_page(phone)
    prompt(phone).fill("Night at the lake.")
    expect_stored(phone, "Night at the lake.")
    page.route("**/model-fields*", lambda route: (time.sleep(0.5), route.continue_()))
    come_back(page)
    expect(prompt(page)).to_have_value("Night at the lake.")
    page.evaluate("document.getElementById('roles-on').click()")
    assert page.evaluate("atelierCard.loading")
    expect_saved(page)
    assert stored(page)["draft"]["sendRoles"] is False and unconfirmed(page) == []


def test_after_a_pause_the_next_movement_looks_at_the_server(page, phone):
    page.clock.install()
    open_page(page)
    open_page(phone)
    prompt(phone).fill("Night.")
    expect_stored(phone, "Night.")
    seen = requests(page)
    page.mouse.move(500, 300)
    page.clock.run_for(20_000)
    page.mouse.move(510, 300)
    assert seen == []
    page.clock.run_for(31_000)
    page.mouse.move(520, 300)
    expect(prompt(page)).to_have_value("Night.")
    page.mouse.move(530, 300)
    assert seen == ["GET"]


def test_while_typing_the_server_hears_of_it_every_three_seconds(page):
    page.context.unroute_all()
    open_page(page)
    seen = requests(page)
    prompt(page).press_sequentially("x" * 100, delay=70, timeout=30_000)
    page.wait_for_timeout(3500)
    assert seen == ["POST"] * len(seen) and 2 <= len(seen) <= 4
    assert stored(page)["draft"]["prompt"] == "x" * 100 and unconfirmed(page) == []


# --- leaving ------------------------------------------------------------------------------------


@pytest.mark.parametrize("leave", ["close", "goto", "reload"])
def test_a_page_left_at_once_has_saved_its_last_change(page, phone, leave):
    tab = page.context.new_page()
    open_page(tab)
    prompt(tab).fill("Night.")
    {"close": tab.close, "goto": lambda: tab.goto("/projects"), "reload": tab.reload}[leave]()
    expect_stored(page, "Night.")
    open_page(phone)
    prompt(phone).fill("Night at the lake.")
    expect_stored(phone, "Night at the lake.")
    tab.close()
    open_page(page)  # knows that the phone went on from its text
    expect(prompt(page)).to_have_value("Night at the lake.")
    expect(note(page)).to_be_hidden()
    assert unconfirmed(page) == []


def test_switching_to_another_app_sends_at_once(page, phone):
    open_page(phone)
    see = """state => {
      Object.defineProperty(document, "visibilityState", {value: state, configurable: true});
      document.dispatchEvent(new Event("visibilitychange"));
    }"""
    prompt(phone).fill("Night.")
    phone.evaluate(see, "hidden")
    phone.wait_for_timeout(500)
    assert stored(page)["draft"]["prompt"] == "Night."
    open_page(page)
    prompt(page).fill("Night at the lake.")
    expect_stored(page, "Night at the lake.")
    phone.evaluate(see, "visible")
    expect(prompt(phone)).to_have_value("Night at the lake.")


def test_a_reload_that_overtakes_the_last_save(page, studio, monkeypatch):
    save = studio.app.state.drafts.save
    monkeypatch.setattr(studio.app.state.drafts, "save", lambda *args: time.sleep(1) or save(*args))
    open_page(page)
    for text in ("a", "ab", "", "abc"):
        prompt(page).fill(text)
        page.reload()
        ready(page)
        expect(prompt(page)).to_have_value(text)
        expect(note(page)).to_be_hidden()
    page.wait_for_timeout(SAVED_MS + 1500)
    expect(note(page)).to_be_hidden()
    assert stored(page)["draft"]["prompt"] == "abc" and unconfirmed(page) == []


def test_back_shows_the_last_text(page, phone):
    open_page(page)
    prompt(page).fill("Night.")
    page.goto("/projects/Film/gallery")
    page.go_back()
    ready(page)
    expect(prompt(page)).to_have_value("Night.")
    page.goto("/projects/Film/gallery")
    open_page(phone)
    prompt(phone).fill("Night at the lake.")
    expect_stored(phone, "Night at the lake.")
    page.go_back()
    expect(prompt(page)).to_have_value("Night at the lake.")
    expect(note(page)).to_be_hidden()


def test_image_video_and_each_project_keep_their_own_text(page):
    assert page.request.post("/projects", form={"name": "Second"}).ok
    places = [("image", "Film"), ("video", "Film"), ("image", "Second"), ("video", "Second")]
    for kind, project in places:
        open_page(page, kind, project)
        expect(prompt(page)).to_have_value("")
        prompt(page).fill(f"{project} {kind}")
    for kind, project in places:
        open_page(page, kind, project)
        expect(prompt(page)).to_have_value(f"{project} {kind}")
        expect_stored(page, f"{project} {kind}", kind=kind, project=project)
    page.get_by_role("link", name="Image", exact=True).click()
    expect(prompt(page)).to_have_value("Second image")


# --- the connection -----------------------------------------------------------------------------


def test_without_a_connection_the_text_stays_here_until_the_server_has_it(page, problems):
    open_page(page)
    page.context.set_offline(True)
    prompt(page).fill("Night.")
    page.wait_for_timeout(SAVED_MS)
    assert unconfirmed(page) == ["Night."]
    page.context.set_offline(False)
    assert stored(page) is None
    come_back(page)
    expect_stored(page, "Night.")
    expect_saved(page)
    assert unconfirmed(page) == []
    problems.clear()  # the browser logs the request without an answer


def test_a_text_the_server_could_not_save_survives_leaving_the_page(page, broken, problems):
    open_page(page)
    with broken():
        for text in ("Night.", "Night at the lake."):
            prompt(page).fill(text)
            page.goto("/projects")
            open_page(page)
            expect(prompt(page)).to_have_value(text)
        assert stored(page) is None and unconfirmed(page) == ["Night at the lake."]
    expect_stored(page, "Night at the lake.")
    problems.clear()  # the browser logs the 500


def test_a_text_the_server_does_not_have_is_found_under_the_new_name(page, broken, problems):
    keep_old(page, "video", OLD | {"fields": {"kind": "video"}, "prompt": "Clip."})
    open_page(page)
    with broken():
        prompt(page).fill("Night.")
        page.goto("/projects")
    assert page.request.post("/projects/Film/rename", form={"new_name": "Kino"}).ok
    assert page.request.post("/projects", form={"name": "Other"}).ok
    open_page(page, project="Other")
    expect(prompt(page)).to_have_value("")
    open_page(page, project="Kino")
    expect(prompt(page)).to_have_value("Night.")
    expect_stored(page, "Night.", project="Kino")
    open_page(page, "video", project="Kino")
    expect(prompt(page)).to_have_value("Clip.")
    expect_saved(page, kind="video", project="Kino")
    assert unconfirmed(page) == []
    problems.clear()  # the browser logs the 500


def test_a_failed_save_is_repeated_without_a_new_change(page, problems):
    page.clock.install()
    open_page(page)
    page.route(DRAFTS, lambda route: route.fulfill(status=503))
    seen = requests(page)
    prompt(page).fill("Night.")
    page.clock.run_for(1000)
    page.wait_for_timeout(300)
    page.unroute_all()
    page.clock.run_for(31_000)
    expect_stored(page, "Night.")
    assert seen == ["POST", "POST"]
    problems.clear()  # the browser logs the 503


def test_a_change_after_a_failed_save_does_not_wait_for_its_repetition(page, problems):
    open_page(page)
    page.route(DRAFTS, lambda route: route.fulfill(status=503))
    prompt(page).fill("Night.")
    page.wait_for_timeout(SAVED_MS)
    page.unroute_all()
    prompt(page).fill("Night at the lake.")
    expect_stored(page, "Night at the lake.")
    problems.clear()  # the browser logs the 503


def test_an_answer_after_the_user_typed_on(page, studio, monkeypatch):
    save = studio.app.state.drafts.save
    monkeypatch.setattr(studio.app.state.drafts, "save", lambda *args: time.sleep(2) or save(*args))
    open_page(page)
    prompt(page).fill("Night.")
    page.wait_for_timeout(SAVED_MS)
    prompt(page).fill("Night at the lake.")
    page.wait_for_timeout(SAVED_MS)
    assert unconfirmed(page) == ["Night at the lake."]
    monkeypatch.setattr(studio.app.state.drafts, "save", save)
    expect_stored(page, "Night at the lake.")
    expect(prompt(page)).to_have_value("Night at the lake.")
    expect_saved(page)
    assert unconfirmed(page) == []


def test_an_answer_that_is_lost_is_no_change_from_elsewhere(page, problems):
    open_page(page)
    page.route(DRAFTS, lambda route: (route.fetch(), route.abort()))
    prompt(page).fill("Night.")
    expect_stored(page, "Night.")
    page.unroute_all()
    prompt(page).fill("Night at the lake.")
    come_back(page)
    expect_stored(page, "Night at the lake.")
    expect(note(page)).to_be_hidden()
    problems.clear()


def test_a_page_restored_by_back_shows_the_newest_text(page, studio, monkeypatch, problems):
    """The answer to the save made while leaving arrives after the return."""
    save = studio.app.state.drafts.save
    open_page(page)
    monkeypatch.setattr(studio.app.state.drafts, "save", lambda *args: (save(*args), time.sleep(2))[0])
    prompt(page).fill("One.")
    page.evaluate("dispatchEvent(new PageTransitionEvent('pagehide', {persisted: true}))")
    expect_stored(page, "One.")
    monkeypatch.setattr(studio.app.state.drafts, "save", save)
    second = page.context.new_page()
    open_page(second)
    prompt(second).fill("Two.")
    expect_stored(second, "Two.")
    second.close()
    page.evaluate("dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true}))")
    expect(prompt(page)).to_have_value("Two.")
    page.wait_for_timeout(2000)
    expect(note(page)).to_be_hidden()
    assert stored(page)["draft"]["prompt"] == "Two."
    problems.clear()  # the 409


def test_a_page_restored_by_back_does_not_wait_for_its_last_answer(page):
    """Playwright switches the cache for whole pages off, so the event comes from here."""
    open_page(page)
    page.route(DRAFTS, lambda route: None)
    prompt(page).fill("Night.")
    page.wait_for_timeout(SAVED_MS)
    page.unroute_all()
    page.evaluate("dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true}))")
    expect_stored(page, "Night.")
    expect_saved(page)
    assert unconfirmed(page) == []


def test_without_local_storage_the_server_keeps_the_draft(page):
    page.add_init_script("Object.defineProperty(window, 'localStorage', {get() { throw new Error('blocked'); }})")
    open_page(page)
    prompt(page).fill("Night.")
    page.reload()
    ready(page)
    expect_stored(page, "Night.")
    page.reload()
    expect(prompt(page)).to_have_value("Night.")


def test_a_prompt_too_long_for_the_server_stays_here(page, problems):
    open_page(page)
    seen = requests(page)
    prompt(page).fill("x" * 300_000)
    page.wait_for_timeout(SAVED_MS)
    assert seen == ["POST"] and stored(page) is None
    page.reload()
    ready(page)
    assert prompt(page).input_value() == "x" * 300_000
    problems.clear()  # the browser logs the 413


# --- both changed -------------------------------------------------------------------------------


def test_a_reference_saved_in_the_inbox_meanwhile_can_be_sent(page, studio):
    state = studio.app.state
    add_result(state.db, studio.project)
    open_page(page)
    page.locator(".library [value=recent]").check(force=True)
    page.locator(f".tile.pick[data-path='Inbox/{JOB[:8]}_1.png']").click()
    page.locator(".ref-tile .role").fill("red boat")
    prompt(page).fill("Night.")
    expect_stored(page, "Night.")
    second = page.context.new_page()
    second.goto("/projects/Film/inbox")
    second.locator("input[name=filename]").fill("F1_v1")
    second.locator(".tile").get_by_role("button", name="Save").click()
    expect(second.locator(".inbox-empty")).to_be_visible()
    [saved] = studio.project.rglob("F1_v1.png")
    path = saved.relative_to(studio.project).as_posix()
    assert stored(page)["draft"]["references"] == [path]

    page.get_by_role("button", name="Generate").click()
    expect(page.locator(".toast", has_text="Job started")).to_be_visible()
    link = page.locator(".toast", has_text="Job started").get_by_role("link").get_attribute("href")
    job = state.jobs.get_job(link.rsplit("/", 1)[1])
    assert job["references"] == [path] and job["roles"] == ["red boat"]
    page.wait_for_timeout(SAVED_MS)
    expect(note(page)).to_be_hidden()
    page.reload()
    ready(page)
    expect(page.locator(f".ref-tile [value='{path}']")).to_have_count(1)
    expect(page.locator(".ref-tile .role")).to_have_value("red boat")


@pytest.fixture
def both(page, phone, problems):
    """The PC shows the note: without a connection it went on with a text that the phone has changed since."""
    open_page(page)
    prompt(page).fill("Night.")
    expect_stored(page, "Night.")
    expect_saved(page)
    open_page(phone)
    page.context.set_offline(True)
    prompt(page).fill("Night on the PC.")
    prompt(phone).fill("Night on the phone.")
    expect_stored(phone, "Night on the phone.")
    page.wait_for_timeout(500)
    page.context.set_offline(False)
    come_back(page)
    expect(note(page)).to_be_visible()
    problems.clear()  # the browser logs the lost request and the 409
    return page, phone


def test_the_user_decides_and_until_then_nothing_is_overwritten(both, problems):
    page, phone = both
    expect(note(page)).to_contain_text("This prompt was also changed elsewhere.")
    expect(prompt(page)).to_have_value("Night on the PC.")
    prompt(page).fill("Night on the PC, more.")
    page.wait_for_timeout(SAVED_MS)
    assert stored(page)["draft"]["prompt"] == "Night on the phone."
    page.reload()
    ready(page)
    expect(prompt(page)).to_have_value("Night on the PC, more.")
    expect(note(page)).to_be_visible()
    note(page).get_by_role("button", name="Show it").click()
    expect(prompt(page)).to_have_value("Night on the phone.")
    expect(note(page)).to_be_hidden()
    undo(page, "Newer version loaded.")
    expect(prompt(page)).to_have_value("Night on the PC, more.")
    expect_stored(page, "Night on the PC, more.")
    come_back(phone)
    expect(prompt(phone)).to_have_value("Night on the PC, more.")
    expect(note(phone)).to_be_hidden()
    problems.clear()


def test_keep_this_one(both):
    page, phone = both
    note(page).get_by_role("button", name="Keep this one").click()
    expect(note(page)).to_be_hidden()
    expect(prompt(page)).to_have_value("Night on the PC.")
    expect_stored(page, "Night on the PC.")
    expect_saved(page)
    assert unconfirmed(page) == []


def test_show_it_brings_what_was_changed_while_the_note_stood_there(both):
    page, phone = both
    prompt(phone).fill("Night on the phone, more.")
    expect_stored(phone, "Night on the phone, more.")
    come_back(page)
    page.wait_for_timeout(300)
    note(page).get_by_role("button", name="Show it").click()
    expect(prompt(page)).to_have_value("Night on the phone, more.")


def test_the_same_change_on_both_sides_is_none(page, phone, problems):
    open_page(page)
    open_page(phone)
    prompt(page).fill("Night.")
    expect_stored(page, "Night.")
    prompt(phone).fill("Night.")
    phone.wait_for_timeout(SAVED_MS)
    expect(note(phone)).to_be_hidden()
    assert stored(page)["draft"]["prompt"] == "Night." and unconfirmed(phone) == []


@pytest.mark.parametrize("closed", [False, True])
def test_a_text_before_the_prompt_counts_like_a_prompt(page, phone, broken, problems, closed):
    open_page(page)
    open_page(phone)
    with broken():
        write_before_the_prompt(page, "A long description of the style.")
        page.wait_for_timeout(SAVED_MS)
        if closed:
            page.goto("/projects")
            page.wait_for_timeout(300)
    prompt(phone).fill("Night.")
    expect_stored(phone, "Night.")
    open_page(page) if closed else come_back(page)
    expect(note(page)).to_be_visible()
    assert (prompt(page).input_value(), before_the_prompt(page)) == ("", "A long description of the style.")
    note(page).get_by_role("button", name="Show it").click()
    expect(prompt(page)).to_have_value("Night.")
    page.wait_for_timeout(SAVED_MS)
    assert before_the_prompt(page) == "" and stored(page)["version"] == 1
    undo(page, "Newer version loaded.")
    page.wait_for_function("atelierCard.texts().before === 'A long description of the style.'")
    problems.clear()  # the browser logs the 500 and the 409


def test_a_text_before_the_prompt_that_is_replaced_comes_back_with_undo(page, phone):
    open_page(page)
    write_before_the_prompt(page, "A long description of the style.")
    expect_stored(page, "")
    open_page(phone)
    phone.evaluate("atelierCard.setTexts({before: 'Other.'})")
    expect(phone.locator("#around-before .line")).to_have_text("Other.")
    expect_saved(phone)
    come_back(page)
    page.wait_for_function("atelierCard.texts().before === 'Other.'")
    undo(page, "Newer version loaded.")
    page.wait_for_function("atelierCard.texts().before === 'A long description of the style.'")


def test_the_note_fits(both):
    page, _ = both
    for width, height in ((390, 844), (1240, 800), (1680, 920)):
        page.set_viewport_size({"width": width, "height": height})
        page.wait_for_timeout(200)
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth"), width
        box, card = note(page).bounding_box(), page.locator("form.job-card").bounding_box()
        assert box["y"] + box["height"] <= card["y"], width
        assert box["height"] <= (90 if width < 640 else 50), width
        if width > 640:
            button = page.get_by_role("button", name="Generate").bounding_box()
            assert button["y"] + button["height"] <= height, width


# --- preset, service and roles on two devices ----------------------------------------------------


def chosen_presets(*pages: Page) -> list[dict | None]:
    return [page.evaluate("atelierCard.chosen && [atelierCard.chosen.id, atelierCard.chosen.version]") for page in pages]


def test_a_preset_made_on_the_pc_stays_chosen_on_the_phone(page, phone):
    open_page(page)
    prompt(page).fill("One.")
    expect_stored(page, "One.")
    open_page(phone)
    preset = add_preset(page, "Still")
    page.reload()
    ready(page)
    apply(page, "Still")
    prompt(page).fill("Night.")
    version = expect_stored(page, "Night.")["version"]
    come_back(phone)
    expect(prompt(phone)).to_have_value("Night.")
    expect(tag(phone, "Still")).to_have_class(re.compile("is-on"))
    phone.wait_for_timeout(SAVED_MS)
    assert chosen_presets(page, phone) == [[preset["id"], 1]] * 2
    expect(phone.locator(".toast", has_text="Newer version loaded.")).to_be_visible()
    assert stored(page)["version"] == version


def test_a_preset_updated_on_the_pc_is_known_on_the_phone(page, phone):
    preset = add_preset(page, "Still", values=GPT)
    open_page(page)
    apply(page, "Still")
    prompt(page).fill("One.")
    expect_stored(page, "One.")
    open_page(phone)
    choose(page, "quality", "low")
    menu(page, "Still", "Update preset")
    expect(page.locator(".toast", has_text="updated")).to_be_visible()
    prompt(page).fill("Night.")
    version = expect_stored(page, "Night.")["version"]
    for device in (phone, page, phone):
        come_back(device)
        device.wait_for_timeout(SAVED_MS)
        expect(prompt(device)).to_have_value("Night.")
        expect(device.locator(".toast", has_text="has been changed")).to_have_count(0)
    assert chosen_presets(page, phone) == [[preset["id"], 2]] * 2
    assert stored(page)["version"] == version


def test_a_service_chosen_by_hand_stays_when_a_newer_version_is_loaded(page, phone):
    open_page(page)
    pick_service(page, "kie.ai")
    prompt(page).fill("One.")
    expect_stored(page, "One.")
    open_page(phone)
    prompt(phone).fill("Night.")
    expect_stored(phone, "Night.")
    service = page.locator('[data-chip="service"] .chip-value')
    come_back(page)
    expect(prompt(page)).to_have_value("Night.")
    page.wait_for_function("!atelierCard.loading")
    expect(service).to_have_text("kie.ai")
    undo(page, "Newer version loaded.")
    expect(prompt(page)).to_have_value("One.")
    page.wait_for_function("!atelierCard.loading")
    expect(service).to_have_text("kie.ai")


def test_the_service_of_a_preset_goes_before_the_one_chosen_by_hand(page, phone):
    add_preset(page, "Fixed", values=GPT, service="reapi")
    open_page(page)
    pick_service(page, "kie.ai")
    prompt(page).fill("One.")
    expect_stored(page, "One.")
    open_page(phone)
    apply(phone, "Fixed")
    prompt(phone).fill("Night.")
    expect_stored(phone, "Night.")
    service = page.locator('[data-chip="service"] .chip-value')
    come_back(page)
    expect(prompt(page)).to_have_value("Night.")
    page.wait_for_function("!atelierCard.loading")
    expect(service).to_have_text("reAPI")
    expect(tag(page, "Fixed")).not_to_have_class(re.compile("is-changed"))
    undo(page, "Newer version loaded.")
    expect(prompt(page)).to_have_value("One.")
    page.wait_for_function("!atelierCard.loading")
    expect(service).to_have_text("kie.ai")


def test_a_role_from_the_pc_comes_back_with_its_image_on_the_phone(page, phone):
    open_page(phone)
    open_page(page)
    page.locator(".tile.pick[data-path='References/a.png']").click()
    page.locator(".ref-tile .role").fill("red boat")
    prompt(page).fill("Night.")
    expect_stored(page, "Night.")
    page.get_by_role("button", name="Generate").click()
    expect(page.locator(".toast", has_text="Job started")).to_be_visible()
    page.wait_for_function("atelierCard.draft().typedRoles.length === 0")
    expect_saved(page)
    come_back(phone)
    role = phone.locator(".ref-tile .role")
    expect(role).to_have_value("red boat")
    image = phone.locator(".tile.pick[data-path='References/a.png']")
    image.click()
    expect(role).to_have_count(0)
    image.click()
    expect(role).to_have_value("red boat")


def send_with_role(page: Page, role: str) -> None:
    page.locator(".ref-tile .role").fill(role)
    page.get_by_role("button", name="Generate").click()
    page.wait_for_function("atelierCard.draft().typedRoles.length === 0")
    expect_saved(page)


@pytest.mark.parametrize("role", ["blue boat", ""])
def test_the_newer_role_of_the_pc_counts_on_the_phone(page, phone, role):
    open_page(page)
    page.locator(".tile.pick[data-path='References/a.png']").click()
    prompt(page).fill("Night.")
    send_with_role(page, "red boat")
    open_page(phone)
    field = phone.locator(".ref-tile .role")
    expect(field).to_have_value("red boat")
    send_with_role(page, role)
    come_back(phone)
    expect(field).to_have_value(role)
    phone.wait_for_function("!atelierCard.loading")
    phone.locator("[data-action=clear-draft]").click()
    phone.locator(".tile.pick[data-path='References/a.png']").click()
    expect(field).to_have_value(role)


def test_a_role_forgotten_since_does_not_come_back_from_an_old_draft(page, studio):
    open_page(page)
    page.locator(".tile.pick[data-path='References/a.png']").click()
    prompt(page).fill("Night.")
    send_with_role(page, "red boat")
    with studio.app.state.db.connect() as conn:
        conn.execute("DELETE FROM reference_roles")
    page.reload()
    ready(page)
    page.locator("[data-action=clear-draft]").click()
    page.locator(".tile.pick[data-path='References/a.png']").click()
    expect(page.locator(".ref-tile .role")).to_have_value("")


def test_the_service_of_a_repeated_job_stays_when_a_newer_version_is_loaded(page, phone):
    open_page(page)
    pick_service(page, "kie.ai")
    prompt(page).fill("One.")
    page.get_by_role("button", name="Generate").click()
    link = page.locator(".toast", has_text="Job started").get_by_role("link").get_attribute("href")
    page.goto(f"/projects/Film/generate?from={link.rsplit('/', 1)[1]}")
    ready(page)
    expect_saved(page)
    open_page(phone)
    prompt(phone).fill("Night.")
    expect_stored(phone, "Night.")
    come_back(page)
    expect(prompt(page)).to_have_value("Night.")
    page.wait_for_function("!atelierCard.loading")
    expect(page.locator('[data-chip="service"] .chip-value')).to_have_text("kie.ai")


# --- two tabs, Clear, an earlier job, an earlier version -----------------------------------------


@pytest.fixture
def tabs(page):
    """The second one opened with "One." and has saved "Two."; the first one still shows "One."."""
    open_page(page)
    prompt(page).fill("One.")
    expect_stored(page, "One.")
    second = page.context.new_page()
    open_page(second)
    expect(prompt(second)).to_have_value("One.")
    prompt(second).fill("Two.")
    expect_stored(second, "Two.")
    return page, second


def test_two_tabs_in_one_browser_keep_their_text(tabs, problems):
    first, second = tabs
    seen = requests(first)
    with first.expect_response(DRAFTS):
        come_back(first)
    first.wait_for_timeout(SAVED_MS)
    assert seen == ["GET"]
    expect(prompt(first)).to_have_value("One.")
    expect(note(first)).to_be_hidden()
    expect(first.locator(".toast")).to_have_count(0)
    prompt(first).fill("Three.")
    expect(note(first)).to_be_visible()
    assert stored(first)["draft"]["prompt"] == "Two."
    note(first).get_by_role("button", name="Keep this one").click()
    expect_stored(first, "Three.")
    expect(prompt(second)).to_have_value("Two.")
    expect(note(second)).to_be_hidden()
    problems.clear()  # the 409


def test_a_tab_follows_another_device_after_a_second_tab(tabs, phone):
    first, second = tabs
    open_page(phone)
    prompt(phone).fill("Night.")
    expect_stored(phone, "Night.")
    for tab in tabs:
        come_back(tab)
        expect(prompt(tab)).to_have_value("Night.")
        expect(note(tab)).to_be_hidden()


def test_clear_in_a_tab_leaves_the_text_of_the_other(tabs, problems):
    first, second = tabs
    first.locator("[data-action=clear-draft]").click()
    first.wait_for_timeout(SAVED_MS)
    come_back(first)
    first.wait_for_timeout(SAVED_MS)
    expect(prompt(first)).to_have_value("")
    expect(note(first)).to_be_hidden()
    assert stored(first)["draft"]["prompt"] == "Two." and unconfirmed(first) == []
    prompt(first).fill("Three.")
    expect(note(first)).to_be_visible()
    problems.clear()  # the 409


def test_repeating_a_job_in_a_second_tab_leaves_the_first_alone(page):
    open_page(page)
    prompt(page).fill("A boat.")
    page.get_by_role("button", name="Generate").click()
    link = page.locator(".toast", has_text="Job started").get_by_role("link").get_attribute("href")
    prompt(page).fill("Night at the lake.")
    expect_stored(page, "Night at the lake.")
    second = page.context.new_page()
    second.goto(f"/projects/Film/generate?from={link.rsplit('/', 1)[1]}")
    expect_stored(second, "A boat.")
    with page.expect_response(DRAFTS):
        come_back(page)
    page.wait_for_timeout(300)
    expect(prompt(page)).to_have_value("Night at the lake.")


def test_the_tab_selected_follows_a_version_from_elsewhere(page, phone):
    open_page(page)
    page.locator(".tile.pick[data-path='References/a.png']").click()
    prompt(page).fill("Night.")
    expect_stored(page, "Night.")
    page.locator(".library [value=selected]").check(force=True)
    expect(page.locator(".library .tile.pick")).to_have_count(1)
    open_page(phone)
    phone.locator(".tile.pick[data-path='References/b.png']").click()
    prompt(phone).fill("Night at the lake.")
    expect_stored(phone, "Night at the lake.")
    come_back(page)
    expect(prompt(page)).to_have_value("Night at the lake.")
    expect(page.locator(".library .tile.pick")).to_have_count(2)


def test_two_tabs_closed_while_the_server_saves_nothing(page, broken, problems):
    open_page(page)
    second = page.context.new_page()
    open_page(second)
    with broken():
        for tab, text in ((page, "One."), (second, "Two.")):
            prompt(tab).fill(text)
            tab.goto("/projects")
        page.wait_for_timeout(300)
    second.close()
    assert sorted(unconfirmed(page)) == ["One.", "Two."]
    open_page(page)
    first = prompt(page).input_value()
    expect_stored(page, first)
    page.reload()
    ready(page)
    expect(note(page)).to_be_visible()
    assert {first, prompt(page).input_value()} == {"One.", "Two."}
    problems.clear()


def test_clear_on_one_device(page, phone):
    open_page(page)
    page.locator(".tile.pick[data-path='References/a.png']").click()
    prompt(page).fill("Night.")
    expect_stored(page, "Night.")
    open_page(phone)
    page.locator("[data-action=clear-draft]").click()
    expect_stored(page, "")
    come_back(phone)
    expect(prompt(phone)).to_have_value("")
    expect(phone.locator(".ref-tile")).to_have_count(0)
    undo(phone, "Newer version loaded.")
    expect(prompt(phone)).to_have_value("Night.")
    expect(phone.locator(".ref-tile")).to_have_count(1)


def test_a_text_goes_before_clear_on_the_other_device(page, phone):
    open_page(page)
    write_before_the_prompt(page, "Film still, dusk.")  # Clear leaves it
    prompt(page).fill("Night.")
    expect_stored(page, "Night.")
    open_page(phone)
    page.locator("[data-action=clear-draft]").click()
    expect_stored(page, "")
    prompt(phone).fill("Night at the lake.")
    expect_stored(phone, "Night at the lake.")
    expect(prompt(phone)).to_have_value("Night at the lake.")
    expect(note(phone)).to_be_hidden()


def test_repeating_a_job_replaces_the_draft_and_offers_it_back(page, phone):
    open_page(page)
    prompt(page).fill("A boat.")
    page.get_by_role("button", name="Generate").click()
    link = page.locator(".toast", has_text="Job started").get_by_role("link").get_attribute("href")
    prompt(page).fill("Night.")
    expect_stored(page, "Night.")
    open_page(phone)
    page.goto(f"/projects/Film/generate?from={link.rsplit('/', 1)[1]}")
    expect(prompt(page)).to_have_value("A boat.")
    expect_stored(page, "A boat.")
    come_back(phone)
    expect(prompt(phone)).to_have_value("A boat.")
    undo(phone, "Newer version loaded.")
    expect_stored(phone, "Night.")
    page.goto(f"/projects/Film/generate?from={link.rsplit('/', 1)[1]}")
    page.locator(".toast").get_by_role("button", name="Undo").click()
    expect(prompt(page)).to_have_value("Night.")
    expect_stored(page, "Night.")
    expect(note(page)).to_be_hidden()


def keep_old(page: Page, kind: str, draft: dict) -> None:
    page.goto("/projects")
    page.evaluate("([key, draft]) => localStorage.setItem(key, draft)",
                  [f"atelier.{'videoDraft' if kind == 'video' else 'draft'}.Film", json.dumps(draft)])


def test_drafts_of_an_earlier_version_are_taken_over_once(page, phone):
    keep_old(page, "image", OLD)
    keep_old(page, "video", OLD | {"fields": {"kind": "video"}, "prompt": "Clip."})
    open_page(page)
    expect(prompt(page)).to_have_value("Night.")
    expect(page.locator(".ref-tile")).to_have_count(1)
    assert page.evaluate("atelierCard.fields().count") == "3"
    expect_stored(page, "Night.")
    open_page(page, "video")
    expect_stored(page, "Clip.", kind="video")
    expect_saved(page, kind="video")
    assert unconfirmed(page) == []
    keep_old(phone, "image", OLD | {"prompt": "Old text of the phone."})
    open_page(phone)
    expect(prompt(phone)).to_have_value("Old text of the phone.")
    expect(note(phone)).to_be_visible()
    note(phone).get_by_role("button", name="Show it").click()
    expect(prompt(phone)).to_have_value("Night.")
    phone.reload()
    ready(phone)
    expect(prompt(phone)).to_have_value("Night.")
    expect(note(phone)).to_be_hidden()
    assert unconfirmed(phone) == []
