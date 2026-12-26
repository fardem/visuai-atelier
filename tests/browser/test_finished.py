"""The message when a job ends: in the app, from the browser, or as a mark in the title of the tab."""

import re

import pytest
from playwright.sync_api import Page, expect

from visuai_atelier.projects import create_project

from ..test_generate_web import make_job
from ..test_inbox import add_result
from ..test_job_time_and_service import end_job

pytestmark = pytest.mark.browser

MARK = "● "
# setFront plays a change to another tab or window, `pending` counts the open requests of fetch, and Notification
# collects its messages in `shown`.
STUB = """(() => {
  let front = true;
  Object.defineProperty(document, "visibilityState", { get: () => front ? "visible" : "hidden" });
  document.hasFocus = () => front;
  window.setFront = value => {
    front = value;
    document.dispatchEvent(new Event("visibilitychange"));
    window.dispatchEvent(new Event(value ? "focus" : "blur"));
  };
  const send = window.fetch;
  window.pending = 0;
  window.fetch = (...all) => {
    pending += 1;
    return send(...all).finally(() => { pending -= 1; });
  };
  window.shown = [];
  window.Notification = class {
    static permission = localStorage.getItem("test.permission") || "default";
    static answer = "granted";
    static asked = 0;
    static async requestPermission() {
      Notification.asked += 1;
      Notification.permission = Notification.answer;
      return Notification.answer;
    }
    constructor(title, options) {
      if (Notification.permission === "granted") shown.push(Object.assign(this, { title }, options));
    }
    close() { this.closed = true; }
  };
})()"""
INSECURE = """Object.defineProperty(window, "isSecureContext", { get: () => false }); delete window.Notification;"""
THROWS = """window.Notification = class { static permission = "granted"; constructor() { throw new TypeError("Illegal"); } }"""
PHONE = """window.Notification = class { static permission = "default"; constructor() { throw new TypeError("Illegal"); } }"""
STORAGE_THROWS = """for (const name of ["getItem", "setItem"]) Storage.prototype[name] = () => { throw new Error("no storage"); }"""

STORAGE_FULL = """Storage.prototype.setItem = () => { throw new DOMException("full", "QuotaExceededError"); }"""


@pytest.fixture
def tab(page) -> Page:
    """A tab in front, signed in, with the switch in the settings still off."""
    page.context.clock.install()
    page.add_init_script(STUB)
    return page


@pytest.fixture
def second(tab, problems) -> Page:
    """Another tab of the same browser."""
    page = tab.context.new_page()
    page.on("pageerror", lambda error: problems.append(f"script error: {error}"))
    page.add_init_script(STUB)
    return page


def allow(tab: Page) -> None:
    """Switched on in the settings, with the permission of the browser."""
    tab.goto("/healthz")
    tab.evaluate("localStorage.setItem('atelier.notify', 'true'); localStorage.setItem('test.permission', 'granted')")


def settle(*tabs: Page) -> None:
    """Until each tab has handled the answers to its requests."""
    for tab in tabs:
        tab.wait_for_function("pending === 0")
        tab.evaluate("fetch('/healthz').then(answer => answer.text())")


def ask(*tabs: Page, seconds: int = 5) -> None:
    """The next round of the tabs: each asks for the state of its jobs and handles the answer."""
    settle(*tabs)  # a round is skipped while a request is open
    tabs[0].context.clock.fast_forward(seconds * 1000)
    settle(*tabs)


def leave(*tabs: Page) -> None:
    """Another program is in front, for longer than a time stamp of a tab in front counts."""
    for tab in tabs:
        tab.evaluate("setFront(false)")
    ask(*tabs, seconds=11)


def toasts(tab: Page):
    return tab.locator(".toast")


def messages(tab: Page) -> list[list[str]]:
    return tab.evaluate("shown.map(note => [note.title, note.body, note.tag])")


def requests(tab: Page) -> list[str]:
    """The addresses of the requests for the state of jobs from now on."""
    found = []
    tab.on("request", lambda request: "/jobs/state" in request.url and found.append(request.url))
    return found


def test_in_front_the_app_shows_it(tab, studio):
    allow(tab)
    job_id = make_job(studio, prompt="Boat at the harbour")
    tab.goto("/projects")
    settle(tab)
    expect(toasts(tab)).to_have_count(0)
    end_job(studio, job_id, "completed")
    ask(tab)
    expect(toasts(tab)).to_contain_text("Done · Film · 1 image · Boat at the harbour")
    assert messages(tab) == [] and not tab.title().startswith(MARK)
    toasts(tab).get_by_role("link", name="Open job").click()
    expect(tab).to_have_url(re.compile(f"/jobs/{job_id}$"))


def test_without_a_running_job_nothing_is_asked(tab, studio):
    sent = requests(tab)
    job_id = make_job(studio)
    end_job(studio, job_id, "completed")
    tab.goto("/projects")
    ask(tab, seconds=20)
    assert sent == []


def test_the_asking_ends_with_the_last_job(tab, studio):
    job_id = make_job(studio)
    tab.goto("/projects")
    ask(tab)
    end_job(studio, job_id, "completed")
    ask(tab)
    expect(toasts(tab)).to_have_count(1)
    sent = requests(tab)
    ask(tab, seconds=20)
    assert sent == []


def test_a_failed_job_in_front(tab, studio):
    job_id = make_job(studio, prompt="Boat at the harbour", count=2)
    tab.goto("/projects")
    end_job(studio, job_id, "failed", "blocked")
    ask(tab)
    expect(tab.locator(".toast.is-error")).to_contain_text("Failed · Film · 2 images · Boat at the harbour")


def test_not_where_the_job_itself_is_shown(tab, studio):
    for address in ("/jobs/{}", "/projects/Film/jobs", "/projects/Film/generate"):
        job_id = make_job(studio)
        tab.goto(address.format(job_id))
        tab.locator(f"[data-status='/jobs/{job_id}/status'], a[href='/jobs/{job_id}']").first.wait_for()
        end_job(studio, job_id, "completed")
        ask(tab)
        assert tab.evaluate("JSON.parse(localStorage.getItem('atelier.jobs.open'))") == []
        expect(toasts(tab)).to_have_count(0)


def test_not_while_the_line_last_job_is_still_loading(tab, studio):
    older = make_job(studio, prompt="Boat at the harbour")
    end_job(studio, older, "completed")
    studio.app.state.clock.advance(seconds=1)
    newest = make_job(studio, prompt="Night at the harbour")
    with studio.app.state.db.connect() as conn:
        conn.execute("UPDATE jobs SET status = 'processing' WHERE id = ?", (older,))
    tab.goto("/projects")
    settle(tab)
    for job_id in (older, newest):
        with studio.app.state.db.connect() as conn:
            conn.execute("UPDATE jobs SET status = 'completed', finished_at = created_at WHERE id = ?", (job_id,))
    held = []
    tab.route("**/last-job", held.append)
    tab.goto("/projects/Film/generate")
    settle(tab)
    expect(toasts(tab)).to_have_count(0)
    held[0].continue_()
    expect(tab.locator(f"#last-job-line a[href='/jobs/{newest}']")).to_contain_text("Done")
    ask(tab)
    expect(toasts(tab)).to_have_count(1)
    expect(toasts(tab)).to_contain_text("Boat at the harbour")


def test_the_message_waits_until_a_dialog_is_closed(tab, studio):
    job_id = make_job(studio)
    tab.goto("/projects")
    settle(tab)
    tab.get_by_role("link", name="New project").first.click()
    tab.locator("dialog:modal").wait_for()
    end_job(studio, job_id, "completed")
    ask(tab)
    ask(tab)
    expect(toasts(tab)).to_have_count(0)
    tab.keyboard.press("Escape")
    ask(tab)
    toasts(tab).get_by_role("link", name="Open job").click()
    expect(tab).to_have_url(re.compile(f"/jobs/{job_id}$"))


def test_in_the_large_view_it_is_shown_at_once(tab, studio):
    job_id = make_job(studio)
    tab.goto("/projects/Film/gallery")
    settle(tab)
    tab.locator("[data-lightbox]").first.click()
    tab.locator("#lightbox[open]").wait_for()
    end_job(studio, job_id, "completed")
    ask(tab)
    toasts(tab).get_by_role("link", name="Open job").click()
    expect(tab).to_have_url(re.compile(f"/jobs/{job_id}$"))


def test_the_line_outside_the_window_does_not_count(tab, studio):
    tab.set_viewport_size({"width": 390, "height": 600})
    job_id = make_job(studio)
    tab.goto("/projects/Film/generate")
    tab.locator(f"#last-job-line a[href='/jobs/{job_id}']").wait_for()
    tab.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    end_job(studio, job_id, "completed")
    ask(tab)
    expect(toasts(tab)).to_contain_text("Done · Film")


def test_the_large_view_covers_the_line(tab, studio):
    job_id = make_job(studio)
    tab.goto("/projects/Film/generate")
    tab.locator(f"#last-job-line a[href='/jobs/{job_id}']").wait_for()
    tab.locator(".tile.pick").first.hover()
    tab.locator(".tile.pick [data-lightbox]").first.click()
    tab.locator("#lightbox[open]").wait_for()
    end_job(studio, job_id, "completed")
    ask(tab)
    expect(toasts(tab)).to_contain_text("Done · Film")


@pytest.mark.parametrize("path", ["/projects/Film/inbox", "/projects/Film/generate"])
def test_many_jobs_stay_on_the_screen_of_a_phone(tab, studio, path):
    tab.set_viewport_size({"width": 390, "height": 844})
    prompts = [f"Boat {number} at the harbour in the evening, with a long description of the light" for number in range(6)]
    jobs = [make_job(studio, prompt=prompt) for prompt in prompts]
    make_job(studio)  # takes the line Last job
    tab.goto(path)
    leave(tab)
    for job_id in jobs:
        end_job(studio, job_id, "completed")
    ask(tab)
    tab.evaluate("setFront(true)")
    expect(toasts(tab)).to_have_count(4)
    box = tab.locator("#toasts").bounding_box()
    assert box["y"] >= 0 and box["y"] + box["height"] <= 844
    seen = toasts(tab).all_inner_texts()
    for _ in range(3):
        ask(tab)
    expect(toasts(tab)).to_have_count(2)
    seen += toasts(tab).all_inner_texts()
    assert all(any(prompt in text for text in seen) for prompt in prompts)


def test_a_job_sent_from_the_page_is_followed(tab, studio):
    studio.reapi.hold = studio.kie.hold = True
    tab.goto("/projects/Film/generate")
    expect(tab.locator("#price > span").first).to_contain_text("≈ $0.010")
    tab.locator("textarea[name=prompt]").fill("Boat at the harbour")
    tab.keyboard.press("Control+Enter")
    expect(tab.locator(".toast", has_text="Job started at")).to_be_visible()
    [job_id] = studio.app.state.jobs.running_ids()
    tab.wait_for_function("id => localStorage.getItem('atelier.jobs.open') === JSON.stringify([id])", arg=job_id)
    make_job(studio)  # takes the line Last job
    tab.reload()
    expect(tab.locator("#last-job-line")).to_contain_text("Queued")
    studio.reapi.hold = studio.kie.hold = False
    for _ in range(100):
        if job_id not in studio.app.state.jobs.running_ids():
            break
        tab.wait_for_timeout(50)
    ask(tab)
    expect(tab.locator(".toast", has_text="Done · Film · 1 image · Boat at the harbour")).to_be_visible()


def test_in_the_background_the_browser_shows_it(tab, studio):
    allow(tab)
    job_id = make_job(studio, prompt="Boat at the harbour")
    tab.goto("/projects")
    leave(tab)
    end_job(studio, job_id, "completed")
    ask(tab)
    assert messages(tab) == [["Done · Film", "1 image · Boat at the harbour", job_id]]
    assert re.search(r"/static/apple-touch-icon\.png", tab.evaluate("shown[0].icon"))
    assert not tab.title().startswith(MARK)
    tab.evaluate("setFront(true)")
    settle(tab)
    expect(toasts(tab)).to_have_count(0)
    tab.evaluate("window.focus = () => sessionStorage.setItem('focused', 'yes'); shown[0].onclick()")
    expect(tab).to_have_url(re.compile(f"/jobs/{job_id}$"))
    assert tab.evaluate("sessionStorage.getItem('focused')") == "yes"


def test_a_failed_job_in_the_background(tab, studio):
    allow(tab)
    job_id = make_job(studio, prompt="Boat at the harbour")
    tab.goto("/projects")
    leave(tab)
    end_job(studio, job_id, "unknown", "no answer")
    ask(tab)
    assert messages(tab) == [["Outcome unknown · Film", "1 image · Boat at the harbour", job_id]]


def test_two_tabs_in_the_background_show_one_message(tab, second, studio):
    allow(tab)
    job_id = make_job(studio)
    tab.goto("/projects")
    second.goto("/projects/Film/inbox")
    leave(tab, second)
    end_job(studio, job_id, "completed")
    ask(tab, second)
    ask(tab, second)
    assert [note[2] for note in messages(tab) + messages(second)] == [job_id]


def test_the_other_tab_follows_a_job_that_was_reported_first(tab, second, studio):
    job_id = make_job(studio)
    tab.goto("/projects")
    second.goto("/projects/Film/gallery")
    settle(tab, second)
    second.evaluate("window.ends = []; document.addEventListener('job-ended', event => ends.push(event.detail.id))")
    second.evaluate("setFront(false)")
    studio.app.state.jobs.run_job(job_id)
    sent = requests(second)
    tab.evaluate("setFront(true)")  # asks and reports before the next round of the other tab
    expect(toasts(tab)).to_have_count(1)
    expect(second.locator(".topbar .inbox-count")).to_have_text("1")
    ask(tab, second)
    assert second.evaluate("ends") == [job_id]
    assert len(sent) == 1
    expect(toasts(second)).to_have_count(0)
    assert not second.title().startswith(MARK)


def test_one_tab_in_front_and_one_in_the_background(tab, second, studio):
    allow(tab)
    job_id = make_job(studio)
    tab.goto("/projects")
    leave(tab)
    second.goto("/projects/Film/inbox")
    end_job(studio, job_id, "completed")
    ask(tab, second)
    expect(toasts(second)).to_have_count(1)
    expect(toasts(tab)).to_have_count(0)
    assert messages(tab) + messages(second) == []


def test_a_tab_in_front_that_was_closed_leaves_the_message_to_the_other(tab, second, studio):
    allow(tab)
    job_id = make_job(studio)
    tab.goto("/projects")
    leave(tab)
    second.goto("/projects/Film/inbox")
    settle(tab, second)
    second.close()
    end_job(studio, job_id, "completed")
    ask(tab)
    assert messages(tab) == []
    ask(tab, seconds=6)
    assert [note[2] for note in messages(tab)] == [job_id]


@pytest.mark.parametrize("stub", ["", INSECURE, THROWS], ids=["without permission", "http", "constructor throws"])
def test_the_title_carries_a_mark_until_the_tab_is_in_front(tab, studio, stub):
    if stub == THROWS:
        allow(tab)
    tab.add_init_script(stub)
    job_id = make_job(studio, prompt="Boat at the harbour")
    tab.goto("/projects")
    title = tab.title()
    leave(tab)
    end_job(studio, job_id, "completed")
    ask(tab)
    assert tab.title() == MARK + title
    expect(toasts(tab)).to_have_count(0)
    sent = requests(tab)
    ask(tab)
    assert tab.title() == MARK + title and sent == []
    tab.evaluate("setFront(true)")
    expect(toasts(tab)).to_contain_text("Done · Film · 1 image · Boat at the harbour")
    assert tab.title() == title


def test_the_mark_goes_when_another_tab_has_shown_it(tab, second, studio):
    job_id = make_job(studio)
    tab.goto("/projects")
    second.goto("/projects/Film/inbox")
    leave(tab, second)
    end_job(studio, job_id, "completed")
    ask(tab, second)
    assert tab.title().startswith(MARK) and second.title().startswith(MARK)
    second.evaluate("setFront(true)")
    expect(toasts(second)).to_have_count(1)
    tab.wait_for_function("mark => !document.title.startsWith(mark)", arg=MARK)
    tab.evaluate("setFront(true)")
    settle(tab)
    expect(toasts(tab)).to_have_count(0)


def test_a_change_of_page_between_the_end_and_the_question(tab, studio):
    job_id = make_job(studio)
    tab.goto("/projects")
    settle(tab)
    end_job(studio, job_id, "completed")
    tab.goto("/projects/Film/inbox")
    assert tab.locator("body").get_attribute("data-running-jobs") == ""
    expect(toasts(tab)).to_have_count(1)


def test_an_old_page_does_not_report_a_job_again_but_a_new_check_does(tab, studio):
    job_id = make_job(studio)
    tab.goto("/projects")
    settle(tab)
    old = tab.content()
    end_job(studio, job_id, "failed")
    ask(tab)
    expect(toasts(tab)).to_have_count(1)
    tab.route("**/projects", lambda route: route.fulfill(body=old, content_type="text/html"))
    with tab.expect_response("**/jobs/state*"):
        tab.goto("/projects")
    settle(tab)
    assert tab.locator("body").get_attribute("data-running-jobs") == job_id
    expect(tab.locator(".toast.is-error")).to_have_count(0)
    with studio.app.state.db.connect() as conn:
        conn.execute("UPDATE jobs SET status = 'completed', finished_at = '2026-12-17T12:09:00+00:00'")
    with tab.expect_response("**/jobs/state*"):
        tab.goto("/projects")
    expect(tab.locator(".toast", has_text="Done · Film")).to_be_visible()


def test_a_lost_connection_does_not_end_the_asking(tab, studio, problems):
    job_id = make_job(studio)
    tab.goto("/projects")
    settle(tab)
    tab.route("**/jobs/state*", lambda route: route.abort())
    ask(tab)
    tab.unroute("**/jobs/state*")
    tab.route("**/jobs/state*", lambda route: route.fulfill(status=502, body="<html></html>"))
    ask(tab)
    tab.unroute("**/jobs/state*")
    end_job(studio, job_id, "completed")
    ask(tab)
    expect(toasts(tab)).to_have_count(1)
    problems.clear()


@pytest.mark.parametrize("answer", [
    {"status": 401, "json": {"error": "Signed out"}}, {"status": 303, "headers": {"location": "/login"}},
    {"status": 200, "body": "<html></html>", "content_type": "text/html"}], ids=["401", "redirect", "page"])
def test_a_page_without_a_session_stops_asking(tab, studio, problems, answer):
    make_job(studio)
    tab.goto("/projects")
    settle(tab)
    tab.route("**/jobs/state*", lambda route: route.fulfill(**answer))
    ask(tab)
    sent = requests(tab)
    tab.context.clock.fast_forward(30_000)
    tab.evaluate("setFront(true)")
    settle(tab)
    assert sent == []
    problems.clear()


@pytest.mark.parametrize("stub", [STORAGE_THROWS, STORAGE_FULL], ids=["throws", "full"])
def test_without_storage_the_page_works_and_the_app_shows_it(tab, studio, stub):
    tab.add_init_script(stub)
    job_id = make_job(studio)
    tab.goto("/projects")
    settle(tab)
    end_job(studio, job_id, "completed")
    ask(tab)
    expect(toasts(tab)).to_have_count(1)


def test_storage_that_fills_up_does_not_repeat_the_message(tab, studio):
    job_id = make_job(studio)
    tab.goto("/projects")
    settle(tab)
    tab.evaluate(f"() => {{ {STORAGE_FULL} }}")
    end_job(studio, job_id, "completed")
    for _ in range(3):
        ask(tab)
        tab.wait_for_timeout(50)
    expect(toasts(tab)).to_have_count(1)


# --- card in the settings ---------------------------------------------------------------


def card(tab: Page):
    return tab.locator("#notify")


def test_switch_on_and_off(tab):
    tab.goto("/settings")
    expect(card(tab).get_by_role("status")).to_have_text("Off.")
    assert tab.evaluate("Notification.asked") == 0
    card(tab).get_by_role("button", name="Switch on").click()
    expect(card(tab).get_by_role("status")).to_contain_text("On.")
    assert [note[0] for note in messages(tab)] == ["Test message"]
    tab.evaluate("localStorage.setItem('test.permission', 'granted')")
    tab.reload()
    expect(card(tab).get_by_role("status")).to_contain_text("On.")
    card(tab).get_by_role("button", name="Switch off").click()
    expect(card(tab).get_by_role("status")).to_have_text("Off.")
    assert messages(tab) == []
    tab.reload()
    expect(card(tab).get_by_role("status")).to_have_text("Off.")


@pytest.mark.parametrize("answer,text", [("denied", "Blocked in the browser."), ("default", "Off.")])
def test_the_question_is_refused_or_closed(tab, answer, text):
    tab.goto("/settings")
    tab.evaluate("answer => { Notification.answer = answer; }", answer)
    card(tab).get_by_role("button", name="Switch on").click()
    tab.wait_for_function("Notification.asked === 1")
    expect(card(tab).get_by_role("status")).to_contain_text(text)
    assert messages(tab) == []
    expect(card(tab).get_by_role("button")).to_have_count(0 if answer == "denied" else 1)


@pytest.mark.parametrize("stub,text", [(INSECURE, "Not possible over http."), (PHONE, "This browser does not support")],
                         ids=["http", "phone"])
def test_where_it_is_not_possible(tab, stub, text):
    tab.add_init_script(stub)
    tab.goto("/settings")
    expect(card(tab).get_by_role("status")).to_contain_text(text)
    expect(card(tab).get_by_role("button")).to_have_count(0)


def test_a_browser_that_refuses_the_test_message_stays_unsupported(tab):
    tab.add_init_script(THROWS + "; Notification.requestPermission = async () => 'granted';")
    tab.goto("/settings")
    card(tab).get_by_role("button", name="Switch on").click()
    status = card(tab).get_by_role("status")
    expect(status).to_have_text("This browser does not support it.")
    tab.evaluate("setFront(true)")
    expect(status).to_have_text("This browser does not support it.")


def test_a_double_click_switches_on(tab):
    tab.goto("/settings")
    card(tab).get_by_role("button", name="Switch on").dblclick(delay=50)
    tab.wait_for_function("shown.length === 1")
    expect(card(tab).get_by_role("status")).to_contain_text("On.")


def test_a_change_in_the_browser_is_seen_on_return(tab):
    tab.goto("/settings")
    tab.evaluate("setFront(false); Notification.permission = 'denied'; setFront(true)")
    expect(card(tab).get_by_role("status")).to_contain_text("Blocked in the browser.")


NEWS = "New results have arrived. Reload"


def news(tab: Page):
    """The line of the Inbox about results that its page does not show."""
    return tab.locator(".inbox-news")


def test_the_inbox_names_results_that_came_after_the_page(tab, studio):
    add_result(studio.app.state.db, studio.project)
    job_id = make_job(studio)
    tab.goto("/projects/Film/inbox")
    ask(tab)
    expect(news(tab)).to_be_hidden()
    name = tab.locator(".tile[data-result=r1] [name=filename]")
    name.fill("harbour")
    add_result(studio.app.state.db, studio.project, job=job_id)
    end_job(studio, job_id, "completed")
    ask(tab)
    expect(news(tab)).to_have_text(NEWS)
    expect(tab.locator(".tile")).to_have_count(1)
    news(tab).get_by_role("link", name="Reload").click()
    expect(tab.locator(".tile")).to_have_count(2)
    expect(name).to_have_value("harbour")
    expect(news(tab)).to_be_hidden()


def test_an_empty_inbox_with_new_results_is_not_called_empty(tab, studio):
    job_id = make_job(studio)
    tab.goto("/projects/Film/inbox")
    expect(tab.locator(".inbox-empty")).to_be_visible()
    add_result(studio.app.state.db, studio.project, job=job_id)
    end_job(studio, job_id, "completed")
    ask(tab)
    expect(news(tab)).to_have_text(NEWS)
    expect(tab.locator(".inbox-empty")).to_be_hidden()


def test_the_inbox_names_no_other_results(tab, studio):
    create_project(studio.app.state.settings, "Other")
    known, elsewhere, failed = make_job(studio), make_job(studio, project="Other"), make_job(studio)
    tab.goto("/projects")
    settle(tab)
    add_result(studio.app.state.db, studio.project, job=known)  # in the page, and its end is not reported yet
    end_job(studio, known, "completed")
    tab.goto("/projects/Film/inbox")
    add_result(studio.app.state.db, studio.project, job=elsewhere)
    end_job(studio, elsewhere, "completed")
    end_job(studio, failed, "failed", "blocked")
    ask(tab)
    expect(toasts(tab)).to_have_count(3)
    expect(tab.locator(".tile")).to_have_count(1)
    expect(news(tab)).to_be_hidden()


def test_the_inbox_in_the_folders_counts_like_the_badge(tab, studio):
    job_id = make_job(studio)
    tab.goto("/projects/Film/gallery")
    count = tab.locator(".folder-tree a", has_text="Inbox").locator(".tree-count")
    expect(count).to_have_text("0")
    ask(tab)
    expect(count).to_be_visible()  # the badge is hidden without results
    add_result(studio.app.state.db, studio.project, job=job_id)
    end_job(studio, job_id, "completed")
    ask(tab)
    expect(tab.locator(".nav .inbox-count")).to_have_text("1")
    expect(count).to_have_text("1")
    expect(tab.locator("#tree-panel a", has_text="Inbox").locator("small")).to_have_text("1")
