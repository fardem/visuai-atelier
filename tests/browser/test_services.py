"""The card Services in the settings: the tick, the dialog with key and addresses, and what stands in one line."""

import re
import threading
import time

import pytest
from playwright.sync_api import Page, expect

from visuai_atelier.kie.price_check import Difference
from visuai_atelier.models.catalog import GROUPS
from visuai_atelier.service_choice import GROUPS_SETTING, set_active
from visuai_atelier.services import AccountError
from visuai_atelier.web import settings_page

from ..conftest import TEST_PASSWORD, TEST_USER
from .conftest import Prices, Service
from .test_layout import no_sideways_scrolling

pytestmark = pytest.mark.browser

KIE_KEY = "kie-abcdefgh5678"


class Account(Prices):
    """Prices of a service that also answers the daily check."""

    found: list[Difference] = []

    def price_differences(self):
        return self.found


@pytest.fixture
def connect(studio, vp9_clip):
    """connect(kie=…) stores the keys and gives each service with one a client and an account; reAPI has all groups."""
    app = studio.app
    app.state.db.set_setting(GROUPS_SETTING, {key: "reapi" for key, _, _ in GROUPS})

    def build(config):
        return (Service(vp9_clip), Account(balance=123456.78)) if config.has_key else (None, None)

    def store(reapi="sk-abcdefgh1234", kie=KIE_KEY):
        app.state.db.set_settings({"reapi.api_key": reapi, "kie.api_key": kie})
        for service, key in (("reapi", reapi), ("kie", kie)):
            usable = bool(key) and key.isascii()
            app.state.jobs.clients[service] = Service(vp9_clip) if usable else None
            app.state.accounts[service] = Account(balance=123456.78) if usable else None
        app.state.balance_cache.clear()

    app.state.factories = {"reapi": build, "kie": build}
    store()
    return store


def block(page: Page, service="kie"):
    return page.locator(f"#service-{service}")


def tick(page: Page, service="kie"):
    return block(page, service).get_by_role("checkbox", name="Active")


def dialog(page: Page, service="kie"):
    return page.locator(f"#setup-{service}")


def is_active(studio, service="kie"):
    return studio.app.state.db.get_setting(f"{service}.active")


# ---- Dialog ----


def test_the_first_key_is_tested_and_saved(page, studio, connect):
    connect(kie="")
    set_active(studio.app.state.db, "kie", False)
    page.goto("/settings")
    expect(tick(page)).to_be_disabled()
    expect(page.locator(".topbar .balance")).not_to_contain_text("kie.ai")
    block(page).get_by_role("button", name="No key Set up").click()
    field = dialog(page).get_by_label("Key", exact=True)
    expect(field).to_be_focused()
    field.fill(KIE_KEY)
    dialog(page).get_by_role("button", name="Test connection").click()
    expect(dialog(page).locator(".notice")).to_have_text("Connected: balance $617.28")
    assert studio.app.state.db.get_setting("kie.api_key") == ""
    dialog(page).get_by_role("button", name="Save").click()
    expect(dialog(page).locator(".notice")).to_have_text("Saved. Connected: balance $617.28")
    expect(page).to_have_url(re.compile(r"/settings$"))
    page.keyboard.press("Escape")
    expect(dialog(page)).to_be_hidden()
    expect(block(page).get_by_role("button", name="Key ••••5678")).to_be_focused()
    expect(tick(page)).to_be_checked()
    expect(page.locator(".topbar .balance")).to_contain_text("kie.ai $617.28")
    posts = []
    page.on("request", lambda request: request.method == "POST" and posts.append(request.url))
    page.reload()
    expect(dialog(page)).to_be_hidden()
    assert posts == []


def test_the_focus_stays_on_test_connection(page, studio, connect, monkeypatch):
    asked = []
    answer = threading.Event()

    def balance(self):
        asked.append(self)
        answer.wait(5)
        return 1000

    page.goto("/settings")
    page.locator("[data-dialog=setup-kie]").click()
    monkeypatch.setattr(Account, "get_balance", balance)
    button = dialog(page).get_by_role("button", name="Test connection")
    button.click()
    button.click()  # dropped while the first one runs
    answer.set()
    expect(dialog(page).locator(".notice")).to_contain_text("Connected")
    assert button.evaluate("button => button === document.activeElement")
    assert len(asked) == 1


def test_a_new_address_closes_the_dialog(page, studio, connect):
    page.goto("/settings")
    page.locator("[data-dialog=setup-kie]").click()
    dialog(page).get_by_label("Base address").fill("https://proxy.example.com")
    page.keyboard.press("Enter")
    expect(block(page).locator(".notice.is-ok")).to_have_text("Saved")
    expect(dialog(page)).to_be_hidden()
    assert studio.app.state.db.get_setting("kie.base_url") == "https://proxy.example.com"
    page.locator("[data-dialog=setup-kie]").click()
    dialog(page).get_by_role("button", name="Default").click()
    expect(dialog(page).get_by_label("Base address")).to_have_value("https://api.kie.ai")


def test_a_refused_address_opens_the_dialog_at_its_field(page, connect, problems):
    page.goto("/settings")
    page.locator("[data-dialog=setup-kie]").click()
    page.keyboard.type("sk-typed-9999")
    dialog(page).get_by_label("Base address").fill("http://proxy.example.com")
    page.keyboard.press("Enter")
    expect(dialog(page).get_by_role("alert")).to_contain_text("must start with https://")
    expect(dialog(page).get_by_label("Base address")).to_be_focused()
    expect(dialog(page).get_by_label("Base address")).to_have_value("http://proxy.example.com")
    expect(dialog(page).get_by_label("New key")).to_have_value("")
    assert page.evaluate("document.querySelector('#setup-kie').matches(':modal')")
    expect(page).to_have_url(re.compile(r"/settings$"))
    problems.clear()  # the console names the answer 400


def test_a_reason_at_a_field_goes_when_the_field_changes(page, connect, problems):
    connect(kie="")
    page.goto("/settings")
    page.locator("[data-dialog=setup-kie]").click()
    page.keyboard.press("Enter")
    reason, key = dialog(page).locator(".field-error"), dialog(page).get_by_label("Key", exact=True)
    expect(reason).to_have_text("Enter the key.")
    expect(key).to_have_attribute("aria-invalid", "true")
    key.press_sequentially("s")
    expect(reason).to_have_count(0)
    expect(key).not_to_have_attribute("aria-invalid", "true")
    address = dialog(page).get_by_label("Base address")
    address.fill("http://proxy.example.com")
    page.keyboard.press("Enter")
    expect(reason).to_contain_text("must start with https://")
    dialog(page).get_by_label("Key", exact=True).fill("sk")
    expect(reason).to_have_count(1)  # about the other field
    dialog(page).get_by_role("button", name="Default").click()
    expect(reason).to_have_count(0)
    expect(address).not_to_have_attribute("aria-invalid", "true")
    problems.clear()  # the console names the answers 400


def test_a_key_is_removed_after_a_question(page, studio, connect):
    page.goto("/settings")
    page.locator("[data-dialog=setup-kie]").click()
    remove = dialog(page).get_by_role("button", name="Remove key")
    remove.click()
    question = page.locator("#confirm-dialog")
    expect(question).to_contain_text("Remove the kie.ai key?")
    page.keyboard.press("Escape")
    expect(question).to_be_hidden()
    expect(dialog(page)).to_be_visible()
    remove.click()
    question.get_by_role("button", name="Remove key").click()
    expect(block(page).locator(".notice.is-ok")).to_have_text("Key removed")
    expect(dialog(page)).to_be_hidden()
    expect(tick(page)).to_be_disabled()
    expect(tick(page)).not_to_be_checked()
    assert studio.app.state.db.get_setting("kie.api_key") == ""


def test_the_dialog_works_with_the_keyboard(page, connect):
    page.goto("/settings")
    button = page.locator("[data-dialog=setup-kie]")
    button.focus()
    page.keyboard.press("Enter")
    expect(dialog(page).get_by_label("New key")).to_be_focused()
    dialog(page).get_by_role("button", name="Close").focus()
    page.keyboard.press("Enter")
    expect(dialog(page)).to_be_hidden()
    expect(button).to_be_focused()
    tick(page).focus()
    with page.expect_response(re.compile("/kie/active")):
        page.keyboard.press("Space")
    expect(tick(page)).not_to_be_checked()


def test_closing_the_dialog_leaves_the_focus_where_it_went_meanwhile(page, connect):
    page.goto("/settings")
    page.locator("[data-dialog=setup-kie]").click()
    # the event "close" comes after close() has returned
    assert page.evaluate("""async () => {
      const dialog = document.getElementById("setup-kie");
      const tick = document.querySelector("#service-kie input[name=active]");
      const closed = new Promise(resolve => dialog.addEventListener("close", resolve));
      dialog.close();
      tick.focus();
      await closed;
      return document.activeElement === tick;
    }""")


def test_a_message_is_shown_over_the_open_dialog(page, connect, problems):
    page.route("**/settings/services/kie/test", lambda route: route.abort())
    page.goto("/settings")
    page.locator("[data-dialog=setup-kie]").click()
    dialog(page).get_by_role("button", name="Test connection").click()
    toast = dialog(page).locator("#toasts .toast.is-error")
    toast.click(trial=True)  # nothing covers it
    page.keyboard.press("Escape")
    expect(page.locator("body > #toasts .toast.is-error")).to_be_visible()
    problems.clear()


# ---- Tick ----


def test_the_tick_changes_the_header_without_a_reload(page, studio, connect):
    studio.app.state.accounts["kie"].found = [Difference("z-image", 4.0, 5.0, True, 5.0, "z-image")]
    studio.app.state.service_check.run("kie")
    page.goto("/settings")
    page.evaluate("window.stays = true")
    sent = []
    page.on("request", lambda request: request.method == "POST" and sent.append(request.url.split("/settings/")[1]))
    gear, header = page.locator("#settings-link"), page.locator(".topbar .balance")
    expect(block(page)).to_contain_text("z-image: $0.0250 instead of $0.0200")
    expect(gear).to_have_accessible_name("Settings – Daily check found changes")
    expect(gear.locator(".dot")).to_be_visible()
    expect(header).to_contain_text("kie.ai $617.28")
    tick(page).click()
    expect(block(page)).not_to_contain_text("z-image: ")
    expect(gear).to_have_accessible_name("Settings")
    expect(page.locator(".dot:not([hidden])")).to_have_count(0)
    expect(header).to_contain_text("reAPI $123.46")
    expect(header).not_to_contain_text("kie.ai")
    assert is_active(studio) is False and is_active(studio, "reapi") is None
    tick(page).click()
    expect(block(page)).to_contain_text("z-image: ")
    expect(page.locator(".dot:not([hidden])")).to_have_count(3)
    expect(header).to_contain_text("kie.ai $617.28")
    assert is_active(studio) is True
    assert sent == ["services/kie/active"] * 2 and page.evaluate("window.stays")


@pytest.mark.parametrize("status", [500, 409])
def test_a_failed_request_puts_the_tick_back(page, studio, connect, problems, status):
    page.route("**/settings/services/kie/active", lambda route: route.fulfill(status=status))
    page.goto("/settings")
    tick(page).click()
    expect(page.locator(".toast.is-error")).to_contain_text(str(status))
    expect(tick(page)).to_be_checked()
    assert is_active(studio) is None
    page.unroute("**/settings/services/kie/active")
    with page.expect_response(re.compile("/kie/active")):
        tick(page).click()
    expect(tick(page)).not_to_be_checked()
    problems.clear()


@pytest.fixture
def slow(monkeypatch):
    def store(*args):
        time.sleep(0.4)
        set_active(*args)

    monkeypatch.setattr(settings_page, "set_active", store)


def test_two_quick_clicks_end_in_the_state_of_the_last(page, studio, connect, slow):
    page.goto("/settings")
    tick(page).click()
    with page.expect_response(re.compile("/kie/active")), page.expect_response(re.compile("/kie/active")):
        tick(page).click()
    page.wait_for_load_state("networkidle")
    expect(tick(page)).to_be_checked()
    expect(page.locator(".topbar .balance")).to_contain_text("kie.ai $617.28")
    assert is_active(studio) is True


@pytest.mark.parametrize("clicks", [1, 2, 3])
def test_a_tick_still_waiting_is_saved_when_the_page_is_left(page, studio, connect, slow, clicks):
    page.goto("/settings")
    for _ in range(clicks):  # the first is sent, the others wait
        tick(page).click()
    page.goto("about:blank")
    time.sleep(1.2)
    assert is_active(studio) is (clicks == 2)


def test_back_shows_the_stored_state(page, studio, connect):
    page.goto("/settings")
    with page.expect_response(re.compile("/services/kie/active")):
        tick(page).click()
    with page.expect_response(re.compile("/services/choice")):
        block(page).locator("label.tag", has_text="Seedream").click()
    page.goto("/projects")
    page.go_back()
    expect(block(page).locator(".tag-count")).to_have_text("1 group")
    expect(tick(page)).not_to_be_checked()
    assert is_active(studio) is False


# ---- Tags ----


def test_the_number_of_groups_follows_the_tags(page, connect):
    page.goto("/settings")
    count = block(page).locator(".tag-count")
    expect(count).to_have_text("0 groups")
    for number, name in ((1, "Seedream"), (2, "Veo")):
        with page.expect_response(re.compile("/services/choice")):
            block(page).locator("label.tag", has_text=name).click()
        expect(count).to_have_text("1 group" if number == 1 else "2 groups")


def test_a_refused_choice_goes_back(page, connect, problems):
    page.route("**/settings/services/choice", lambda route: route.fulfill(status=500))
    page.goto("/settings")
    before = block(page, "reapi").locator(".tag-count").text_content()
    block(page).locator("label.tag", has_text="Seedream").click()
    expect(page.locator(".toast.is-error")).to_be_visible()
    expect(block(page).locator(".tag-count")).to_have_text("0 groups")
    expect(block(page, "reapi").locator(".tag-count")).to_have_text(before)
    expect(block(page, "reapi").locator("label.tag", has_text="Seedream").locator("input")).to_be_checked()
    problems.clear()


# ---- Daily check ----


@pytest.mark.service_check
def test_the_end_of_a_check_shows_without_a_reload(visitor, studio, connect):
    page, gate = visitor, threading.Event()
    account = studio.app.state.accounts["kie"]
    account.price_differences = lambda: gate.wait(20) and [Difference("z-image", 4.0, 5.0, True, 5.0, "z-image")]
    set_active(studio.app.state.db, "reapi", False)
    page.request.post("/login", form={"username": TEST_USER, "password": TEST_PASSWORD})
    page.goto("/settings")
    page.locator("[data-dialog=setup-kie]").click()
    page.keyboard.type("typed")
    check = page.locator("#check-kie")
    expect(check).to_contain_text("Checking now")
    gate.set()
    expect(check).to_contain_text("kie.ai has changed")
    expect(check).not_to_have_attribute("hx-get", re.compile("."))
    expect(block(page)).to_contain_text("z-image: ")
    expect(page.locator("#settings-link .dot")).to_be_visible()
    expect(dialog(page).get_by_label("New key")).to_have_value("typed")
    expect(dialog(page).get_by_label("New key")).to_be_focused()
    block(page).evaluate("block => block.querySelector('[id^=read]').form.submit()")
    expect(page).to_have_url(re.compile("/settings#service-kie$"))
    expect(block(page)).not_to_contain_text("z-image: ")


# ---- Layout ----


STATES = ({"kie": KIE_KEY}, {"kie": ""}, {"kie": "sk-abc\u200bdef5678"})
# Vertical middle of name, tick, balance and key button of a service
MIDDLES = """head => Array.from(head.children, part => {
  const box = part.getBoundingClientRect(); return Math.round((box.top + box.bottom) / 2); })"""


@pytest.mark.parametrize("width", [1230, 1240, 1440])
def test_name_tick_balance_and_key_stand_in_one_line(page, studio, connect, width):
    page.set_viewport_size({"width": width, "height": 900})
    for lang in ("en", "de", "tr"):
        page.request.post("/language", form={"lang": lang})
        for state in STATES:
            connect(**state)
            if state["kie"] == KIE_KEY:
                studio.app.state.accounts["kie"].error = AccountError("down")  # a text in place of the amount
            page.goto("/settings")
            page.wait_for_load_state("networkidle")
            for head in page.locator(".service-head").all():
                middles = head.evaluate(MIDDLES)
                assert max(middles) - min(middles) <= 1, (lang, state, middles)
                assert head.bounding_box()["height"] <= 32, (lang, state)
            assert no_sideways_scrolling(page)


@pytest.mark.parametrize("width", [320, 390])
def test_a_phone_shows_the_head_in_two_lines(page, connect, width):
    page.set_viewport_size({"width": width, "height": 844})
    for lang in ("en", "de", "tr"):
        page.request.post("/language", form={"lang": lang})
        for state in STATES:
            connect(**state)
            page.goto("/settings")
            page.wait_for_load_state("networkidle")
            card = page.locator("#service-choice").bounding_box()
            for part in page.locator(".service-head > *").all():
                box = part.bounding_box()
                assert box["x"] + box["width"] <= card["x"] + card["width"] - 16, (lang, state, part.text_content())
                assert part.evaluate("part => part.scrollWidth <= part.clientWidth + 1"), (lang, state, part.text_content())
            for head in page.locator(".service-head").all():
                name, active, *_, key = head.evaluate(MIDDLES)
                assert abs(name - key) <= 1 and active - name > 20, (lang, state)
            assert no_sideways_scrolling(page), (lang, state)
            page.locator("[data-dialog=setup-reapi]").click()
            inside = "dialog => dialog.scrollWidth <= dialog.clientWidth && dialog.getBoundingClientRect().right <= innerWidth"
            assert dialog(page, "reapi").evaluate(inside), (lang, state)


def test_a_long_answer_of_a_service_stays_in_the_dialog(page, studio, connect):
    page.set_viewport_size({"width": 390, "height": 844})
    account = Account()
    account.error = AccountError("HTTP 401: https://api.example.com/" + "long" * 30)
    account.price_differences = account.get_balance
    studio.app.state.factories["kie"] = lambda config: (studio.kie, account)
    studio.app.state.accounts["kie"] = account
    studio.app.state.service_check.run("kie")
    page.goto("/settings")
    page.locator("[data-dialog=setup-kie]").click()
    dialog(page).get_by_role("button", name="Test connection").click()
    expect(dialog(page).locator(".error")).to_contain_text("No connection: HTTP 401")
    expect(dialog(page).locator(".service-check")).to_contain_text("failed: HTTP 401")
    assert dialog(page).evaluate("dialog => dialog.scrollWidth <= dialog.clientWidth")


def test_a_link_to_a_service_leaves_room_above_its_name(page, connect):
    page.set_viewport_size({"width": 390, "height": 600})
    page.goto("/settings#service-kie")
    page.wait_for_load_state("networkidle")
    assert 8 <= block(page).bounding_box()["y"] <= 24
