"""The length of a clip follows the times in the prompt, and the price follows the length."""

import re

import pytest
from playwright.sync_api import Page, expect

from visuai_atelier.service_choice import save_choice

from .conftest import wait_for_missing

pytestmark = pytest.mark.browser

TIMES = "Single continuous shot.\n0–2 s: she looks up.\n2–5 s: the camera moves in.\n5–8 s: she smiles."
LONG = TIMES.replace("5–8 s", "5–20 s")


@pytest.fixture(autouse=True)
def veo_at_reapi(studio):
    """Veo has only one length there."""
    save_choice(studio.app.state.db, {"veo": "reapi"})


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
    """Pick an entry of a chip, wait for the new fields and close its panel."""
    button = page.locator(f"{chip} > .chip-button")
    old = page.locator("#duration").element_handle()
    with page.expect_response(re.compile("model-fields")):
        button.click()
        page.locator(f"{chip} .chip-panel label", has_text=label).first.click()
    page.wait_for_function("field => !field.isConnected", arg=old)
    page.keyboard.press("Escape")


def set_length(page: Page, seconds: int) -> None:
    if page.locator("#duration").get_attribute("readonly") is None:  # a model with one length only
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
    prompt(page).fill(LONG)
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
    prompt(page).fill(LONG)
    set_length(page, 8)
    choose(page, "#model-chip", "Google")
    expect_length(page, 8)
    choose(page, "#model-chip", "Kuaishou")
    expect_length(page, 8)


def test_a_length_chosen_by_hand_survives_a_reload_at_such_a_model(page):
    open_video(page)
    prompt(page).fill(LONG)
    set_length(page, 8)
    choose(page, "#model-chip", "Google")
    expect_length(page, 8)
    page.reload()
    expect(page.locator("#length-note")).to_be_visible()
    choose(page, "#model-chip", "Kuaishou")
    expect_length(page, 8)


def test_a_prompt_pasted_while_the_draft_comes_back_counts(page):
    open_video(page)
    prompt(page).fill(TIMES)
    expect_length(page, 8)
    waiting = []
    page.route(re.compile("model-fields"), waiting.append)
    page.reload()
    expect(prompt(page)).to_have_value(TIMES)
    prompt(page).fill(LONG)
    expect(page.locator("#duration")).to_have_value("20")
    waiting[0].continue_()
    expect_length(page, 20)
    page.wait_for_timeout(200)  # longer than htmx takes to settle the new row
    expect_length(page, 20)


def sent_job(studio) -> tuple[str, int, int | None]:
    with studio.app.state.db.connect() as conn:
        return tuple(conn.execute("SELECT id, duration, estimated_cost FROM jobs").fetchone())


def test_the_question_before_sending_never_shows_an_old_price(page, studio):
    open_video(page)
    studio.prices.delay = 1
    prompt(page).fill(LONG)
    page.keyboard.press("Control+Enter")
    dialog = page.locator("#send-dialog")
    expect(dialog.locator(".send-facts")).to_contain_text("20 s")
    assert dialog.locator(".send-price").text_content() == "Price …"
    expect(dialog.locator(".send-price")).to_have_text("≈ $0.200")
    dialog.locator("button[type=submit]").click()
    expect(page.locator(".toast")).to_be_visible()
    assert sent_job(studio)[1:] == (20, 200_000)


def test_a_job_sent_before_the_price_is_there_stores_none(page, studio):
    open_video(page)
    studio.prices.delay = 1
    prompt(page).fill(LONG)
    page.keyboard.press("Control+Enter")
    page.keyboard.press("Enter")
    expect(page.locator(".toast")).to_be_visible()
    assert sent_job(studio)[1:] == (20, None)


def test_a_failed_price_request_shows_no_old_price(page, problems):
    open_video(page)
    page.route(re.compile("/estimate"), lambda route: route.fulfill(status=500))
    prompt(page).fill(LONG)
    expect(page.locator("#price")).to_have_text("Price unknown")
    problems.clear()  # the browser logs the 500


@pytest.mark.parametrize("provider, length", [("Kuaishou", 6), ("Google", 8)])
def test_an_earlier_job_keeps_its_own_length(page, studio, provider, length):
    open_video(page)
    prompt(page).fill(LONG)
    if provider != "Kuaishou":
        choose(page, "#model-chip", provider)
    set_length(page, length)
    page.get_by_role("button", name="Generate").click()
    page.locator("#send-dialog button[type=submit]").click()
    expect(page.locator(".toast")).to_be_visible()
    job_id, duration, _ = sent_job(studio)
    assert duration == length
    page.evaluate("localStorage.clear()")
    open_video(page, f"&from={job_id}")
    expect(prompt(page)).to_have_value(LONG)
    expect_length(page, length)


def test_nothing_is_sent_while_a_chip_loads(page, studio):
    """The price of the values before would go with the job."""
    open_video(page)
    prompt(page).fill(TIMES)
    expect_length(page, 8)
    waiting = []
    page.route(re.compile("model-fields"), waiting.append)
    page.locator("#model-chip > .chip-button").click()
    page.locator("#model-chip .chip-panel label", has_text="Google").first.click()
    page.keyboard.press("Escape")
    button = page.get_by_role("button", name="Generate")
    expect(button).to_be_disabled()
    page.keyboard.press("Control+Enter")
    expect(page.locator("#send-dialog")).to_be_hidden()
    waiting[0].continue_()
    expect(button).to_be_enabled()
    page.keyboard.press("Control+Enter")
    expect(page.locator("#send-dialog .send-facts")).to_contain_text("Veo")


def test_a_chip_that_does_not_load_unlocks_generate(page, problems):
    open_video(page)
    page.route(re.compile("model-fields"), lambda route: route.fulfill(status=500))
    page.locator("#model-chip > .chip-button").click()
    page.locator("#model-chip .chip-panel label", has_text="Google").first.click()
    expect(page.locator(".toast", has_text="500")).to_be_visible()
    expect(page.get_by_role("button", name="Generate")).to_be_enabled()
    expect(page.locator("#price")).to_have_text("Price unknown")  # the chip shows another model already
    problems.clear()  # the browser logs the 500


def test_the_length_does_not_jump_while_times_are_typed(page):
    open_video(page)
    lengths = []
    page.expose_function("note", lengths.append)
    page.evaluate("document.addEventListener('change', event => event.target.id === 'duration' && note(event.target.value))")
    prompt(page).press_sequentially("0-5 seconds: boat. 5-12 seconds: lake.", delay=20)
    expect_length(page, 12)
    page.wait_for_timeout(800)
    assert lengths in (["12"], ["5", "12"])  # 5 is also what the model starts with
    prompt(page).fill("0-5 seconds: boat.")
    expect_length(page, 5)


def test_a_time_typed_while_the_draft_loads_is_kept(page):
    open_video(page)
    prompt(page).fill("A boat.")
    set_length(page, 5)
    page.wait_for_timeout(500)  # the draft is written
    page.route(re.compile("model-fields"), lambda route: None)
    page.reload()
    prompt(page).fill("A 12 second clip of a boat.")
    expect(page.locator("#duration")).to_have_value("12")
    page.unroute_all()
    page.reload()
    expect(prompt(page)).to_have_value("A 12 second clip of a boat.")
    expect_length(page, 12)
    prompt(page).fill("A 9 second clip of a boat.")
    expect_length(page, 9)


def test_undo_of_clearing_leaves_a_length_chosen_since(page):
    open_video(page)
    prompt(page).fill("A boat.")
    set_length(page, 5)
    page.locator("[data-action=clear-draft]").click()
    set_length(page, 9)
    page.locator(".toast").get_by_role("button", name="Undo").click()
    expect(prompt(page)).to_have_value("A boat.")
    expect_length(page, 9)


def test_a_time_typed_while_a_job_is_refused_has_its_price(page, studio, problems):
    open_video(page)
    page.locator(".tile.pick[data-path='References/a.png']").click()
    prompt(page).fill("0–8 s: a boat.")
    expect_length(page, 8)
    (studio.project / "References" / "a.png").unlink()
    waiting = []
    page.route(re.compile("/generate$"), waiting.append)
    page.get_by_role("button", name="Generate").click()
    page.locator("#send-dialog button[type=submit]").click()
    prompt(page).press_sequentially(" 8–12 s: a lake.")
    waiting[0].continue_()
    page.unroute_all()
    expect(page.locator(".alert, .error").locator("visible=true").first).to_be_visible()
    expect(prompt(page)).to_have_value("0–8 s: a boat. 8–12 s: a lake.")
    expect_length(page, 12)
    wait_for_missing(page, "a.png")
    problems.clear()  # the browser logs the 400 and the missing image


def test_the_note_goes_with_the_time(page):
    open_video(page)
    prompt(page).fill("A 90 second clip of a boat.")
    expect(page.locator("#length-note")).to_be_visible()
    prompt(page).fill("A clip of a boat.")
    page.locator("#duration").fill("9")
    expect(page.locator("#length-note")).to_be_hidden()
    page.locator("#duration").blur()
    page.wait_for_timeout(800)
    expect_length(page, 9)


def test_a_time_removed_while_the_draft_loads_leaves_the_length(page):
    open_video(page)
    prompt(page).fill("Boat, 12 s clip")
    expect_length(page, 12)
    page.wait_for_timeout(500)  # the draft is written
    page.route(re.compile("model-fields"), lambda route: None)
    page.reload()
    prompt(page).fill("Boat")
    page.wait_for_timeout(1200)
    page.unroute_all()
    page.reload()
    expect(prompt(page)).to_have_value("Boat")
    expect_length(page, 12)
