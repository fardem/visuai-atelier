"""Sending on Generate: one press, one job; and how long the line about a refused job stays."""

import pytest
from playwright.sync_api import Page, expect

from visuai_atelier.service_choice import set_active

from .test_layout import add_preset
from .test_roles import open_page, pick, role, sent_jobs, tile

pytestmark = pytest.mark.browser

REFUSAL = "#send-refusal"
HELD = pytest.mark.parametrize("place, keys", [
    ("#prompt", "Control+Enter"), (".job-card button[type=submit]", "Enter")], ids=["prompt", "button"])


def submit(page: Page):
    return page.locator(".job-card button[type=submit]")


def ready(page: Page, query: str = "") -> None:
    open_page(page, query)
    page.locator("#prompt").fill("Night at the harbour.")
    expect(submit(page)).to_be_enabled()


def hold(page: Page, place: str, keys: str) -> None:
    """The keys are held for 1.8 s: the last one goes down once and then repeats, as a keyboard does it."""
    page.locator(place).focus()
    *modifiers, last = keys.split("+")
    for modifier in modifiers:
        page.keyboard.down(modifier)
    for _ in range(60):
        page.keyboard.down(last)
        page.wait_for_timeout(30)
    for key in (last, *modifiers):
        page.keyboard.up(key)


@pytest.mark.parametrize("gap", [0, 60, 150, 400])
def test_two_clicks_send_one_job(page, studio, gap):
    ready(page)
    box = submit(page).bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.click(x, y)
    page.wait_for_timeout(gap)
    page.mouse.click(x, y)
    expect(page.locator(".toast", has_text="Job started at")).to_have_count(1)
    expect(submit(page)).to_be_enabled()
    assert len(sent_jobs(studio)) == 1
    submit(page).click()
    expect(page.locator(".toast", has_text="Job started at")).to_have_count(2)
    assert len(sent_jobs(studio)) == 2


@HELD
def test_a_held_key_sends_one_job(page, studio, place, keys):
    ready(page)
    hold(page, place, keys)
    expect(page.locator(".toast", has_text="Job started at")).to_have_count(1)
    assert len(sent_jobs(studio)) == 1


@HELD
def test_a_held_key_does_not_answer_the_question(page, studio, place, keys):
    ready(page, "?mode=video")
    hold(page, place, keys)
    expect(page.locator("#send-dialog")).to_be_visible()
    assert sent_jobs(studio) == []


def test_a_refusal_goes_with_the_next_change(page, studio, problems):
    ready(page)
    pick(page, "a")
    (studio.project / "References" / "a.png").unlink()
    submit(page).click()
    expect(page.locator(REFUSAL)).to_contain_text("References/a.png")
    page.wait_for_timeout(600)  # the draft is saved every 300 ms
    expect(page.locator(REFUSAL)).to_be_visible()
    tile(page, "a").hover()
    tile(page, "a").locator(".ref-remove").click()
    expect(page.locator(REFUSAL)).to_have_count(0)
    problems.clear()  # the browser logs the 400 and the missing thumbnail


def test_a_refusal_goes_with_the_next_job(page, studio, problems):
    ready(page)
    set_active(studio.app.state.db, "reapi", False)
    submit(page).click()
    expect(page.locator(REFUSAL)).to_be_visible()
    submit(page).click()  # at once: a refusal holds nothing back
    expect(page.locator(".toast", has_text="Job started at kie.ai")).to_be_visible()
    expect(page.locator(REFUSAL)).to_have_count(0)
    problems.clear()  # the browser logs the 409


def refused(page: Page, studio, query: str = "") -> None:
    """The line about a job whose service was switched off in another tab; pictures a and b are chosen."""
    ready(page, query)
    pick(page, "a")
    pick(page, "b")
    set_active(studio.app.state.db, "reapi", False)
    submit(page).click()
    if query:
        page.locator("#send-dialog button[type=submit]").click()
    expect(page.locator(REFUSAL)).to_be_visible()
    expect(submit(page)).to_be_enabled()


def drag_b_first(page: Page) -> None:
    first, last = tile(page, "a").bounding_box(), tile(page, "b").bounding_box()
    page.mouse.move(last["x"] + 20, last["y"] + 40)
    page.mouse.down()
    page.mouse.move(first["x"] + 4, first["y"] + 40, steps=8)
    page.mouse.up()


@pytest.mark.parametrize("change", [
    lambda page: tile(page, "b").locator(".ref-number").click(),
    lambda page: tile(page, "b").press("ArrowLeft"),
    drag_b_first,
    lambda page: role(page, "a").press_sequentially("r"),
    lambda page: page.locator("#roles-on").uncheck(),
    lambda page: page.locator("#preset-row .tag", has_text="Film still").click(),
], ids=["first", "arrow", "drag", "role", "send roles", "preset"])
def test_a_refusal_goes_with_every_kind_of_change(page, studio, problems, change):
    add_preset(page, "Film still")
    refused(page, studio)
    role(page, "a").focus()  # looking at a role changes nothing
    page.locator("#prompt").focus()
    page.wait_for_timeout(300)
    expect(page.locator(REFUSAL)).to_be_visible()
    change(page)
    expect(page.locator(REFUSAL)).to_have_count(0)
    problems.clear()  # the browser logs the 409


def test_a_refusal_that_goes_moves_nothing_under_a_click(page, studio, problems):
    refused(page, studio, "?mode=video")
    page.locator("#duration").fill("7")
    box = submit(page).bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down()  # the length counts now
    page.wait_for_timeout(80)
    expect(page.locator(REFUSAL)).to_be_visible()
    page.mouse.up()
    expect(page.locator("#send-dialog")).to_be_visible()
    expect(page.locator(REFUSAL)).to_have_count(0)
    problems.clear()  # the browser logs the 409
