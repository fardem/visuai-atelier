"""The length of a clip follows the times in the prompt, and the price follows the length."""

import re

import pytest
from playwright.sync_api import Page, expect

pytestmark = pytest.mark.browser

TIMES = "Single continuous shot.\n0–2 s: she looks up.\n2–5 s: the camera moves in.\n5–8 s: she smiles."


def open_video(page: Page, query: str = "") -> None:
    page.goto(f"/projects/Film/generate?mode=video{query}")
    expect(price(page)).to_have_text(re.compile("≈"))


def price(page: Page):
    return page.locator("#price > span:not(.muted)")


def expect_length(page: Page, seconds: int) -> None:
    expect(page.locator("#duration")).to_have_value(str(seconds))
    expect(page.locator("#duration-range")).to_have_value(str(seconds))
    expect(price(page)).to_have_text(f"≈ ${seconds / 100:.3f}")


def choose(page: Page, chip: str, label: str) -> None:
    """Pick an entry of a chip and close its panel."""
    button = page.locator(f"{chip} > .chip-button")
    with page.expect_response(re.compile("model-fields")):
        button.click()
        page.locator(f"{chip} .chip-panel label", has_text=label).first.click()
    page.keyboard.press("Escape")


def set_length(page: Page, seconds: int) -> None:
    page.locator("#duration").fill(str(seconds))
    page.locator("#duration").blur()
    expect_length(page, seconds)


def prompt(page: Page):
    return page.locator("textarea[name=prompt]")


def test_a_pasted_prompt_sets_length_and_price(page):
    open_video(page)
    prompt(page).fill(TIMES)
    expect_length(page, 8)
    prompt(page).fill(TIMES.replace("5–8 s", "5–12 s"))
    expect_length(page, 12)
    prompt(page).fill("A harbour at dusk, 4800K, 16:9.")
    expect_length(page, 12)


def test_a_length_chosen_by_hand_stays_until_the_times_change(page):
    open_video(page)
    prompt(page).fill(TIMES)
    set_length(page, 5)
    prompt(page).fill(TIMES + " Warm light.")
    page.locator(".tile.pick[data-path='References/a.png']").click()
    expect(page.locator("#reference-count")).to_have_text(re.compile("^1/"))
    expect_length(page, 5)
    prompt(page).fill(TIMES.replace("5–8 s", "5–9 s"))
    expect_length(page, 9)


def test_a_reload_keeps_the_length_of_the_draft(page):
    open_video(page)
    start = page.locator("#duration").input_value()  # what the page shows before the draft is back
    prompt(page).fill(f"0–{start} s: she looks up.")
    set_length(page, 9)
    page.reload()
    expect(prompt(page)).to_have_value(re.compile("she looks up"))
    expect_length(page, 9)
    prompt(page).press_sequentially(" Rain.")
    expect_length(page, 9)


def test_a_model_with_other_lengths_gets_the_nearest_that_suffices(page):
    open_video(page)
    long = TIMES.replace("5–8 s", "5–20 s")
    prompt(page).fill(long)
    expect_length(page, 20)
    expect(page.locator("#length-note")).to_be_hidden()
    choose(page, "#model-chip", "Google")
    expect_length(page, 8)
    expect(page.locator("#length-note")).to_have_text("The prompt describes 20 s; this model makes at most 8 s.")
    choose(page, "#model-chip", "Kuaishou")
    expect_length(page, 20)
    expect(page.locator("#length-note")).to_be_hidden()


def test_a_length_chosen_by_hand_survives_a_model_that_allows_only_that_one(page):
    open_video(page)
    prompt(page).fill(TIMES.replace("5–8 s", "5–20 s"))
    set_length(page, 8)
    choose(page, "#model-chip", "Google")
    expect_length(page, 8)
    choose(page, "#model-chip", "Kuaishou")
    expect_length(page, 8)


def test_an_earlier_job_keeps_its_own_length(page, studio):
    open_video(page)
    prompt(page).fill(TIMES)
    set_length(page, 6)
    page.get_by_role("button", name="Generate").click()
    page.locator("#send-dialog button[type=submit]").click()
    expect(page.locator(".toast")).to_be_visible()
    with studio.app.state.db.connect() as conn:
        job_id, duration = conn.execute("SELECT id, duration FROM jobs").fetchone()
    assert duration == 6
    page.evaluate("localStorage.clear()")
    open_video(page, f"&from={job_id}")
    expect(prompt(page)).to_have_value(TIMES)
    expect_length(page, 6)
