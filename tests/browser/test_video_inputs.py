"""What a video model takes as images: a required one, another meaning after a switch, and limits by their number."""

import re

import pytest
from playwright.sync_api import Page, expect

from visuai_atelier.service_choice import save_choice, set_active

from .conftest import open_with_draft
from .test_clip_length import choose, open_video, price

pytestmark = pytest.mark.browser

MEANING, NEEDED = "#reference-meaning", "#reference-needed"
MUSE = {"kind": "video", "provider": "meta", "model": "muse-video-2", "inputs": "frames", "aspect": "3:2",
        "tier": "720p", "duration": "5"}
GROK = {"kind": "video", "provider": "xai", "model": "grok-imagine-video-1.5", "inputs": "frames", "aspect": "3:2",
        "tier": "1080p", "duration": "1", "audio": "on"}


def open_model(page: Page, fields: dict, *images: str) -> None:
    open_with_draft(page, {"prompt": "Waves roll in", "references": [f"References/{name}.png" for name in images],
                           "fields": fields})


def pick(page: Page, name: str) -> None:
    page.locator(f".tile.pick[data-path='References/{name}.png']").click()


def submit(page: Page):
    return page.locator(".job-card button[type=submit]")


def switch(page: Page, service: str) -> None:
    choose(page, ".service-chip", service)


def test_a_required_image_blocks_the_button_and_not_the_price(page):
    open_model(page, MUSE)
    expect(page.locator(NEEDED)).to_be_hidden()
    choose(page, "#model-chip", "Vidu")
    expect(page.locator(NEEDED)).to_have_text("This model needs a start frame.")
    expect(submit(page)).to_be_disabled()
    expect(price(page)).to_have_text("≈ $0.050")
    expect(page.locator("[data-chip=aspect]")).to_have_count(0)
    choose(page, "[data-chip=inputs]", "References")
    expect(page.locator(NEEDED)).to_have_text("This model needs at least one reference.")
    expect(page.locator("[data-chip=aspect]")).to_be_visible()
    pick(page, "a")
    expect(page.locator(NEEDED)).to_be_hidden()
    expect(submit(page)).to_be_enabled()
    pick(page, "a")
    expect(page.locator(NEEDED)).to_be_visible()
    page.reload()
    expect(page.locator(NEEDED)).to_be_visible()
    expect(submit(page)).to_be_disabled()


def test_frames_have_no_numbers_to_miss(page):
    open_model(page, MUSE, "a")
    page.locator("#prompt").fill("@Image2 walks in.")
    note = page.locator("#mention-over")
    expect(note).to_be_hidden()
    choose(page, "[data-chip=inputs]", "References")
    expect(note).to_have_text("The prompt names @Image2. Images chosen: 1.")


def test_a_switch_that_gives_the_images_another_meaning_says_so(page):
    open_model(page, MUSE, "a", "b")
    expect(page.locator(MEANING)).to_be_hidden()
    switch(page, "kie.ai")
    expect(page.locator(MEANING)).to_have_text("The images now count as references.")
    expect(page.locator(".ref-tile")).to_have_count(2)
    expect(submit(page)).to_be_enabled()
    switch(page, "reAPI")
    expect(page.locator(MEANING)).to_be_visible()  # reAPI takes references too
    choose(page, "[data-chip=inputs]", "Frames")
    expect(page.locator(MEANING)).to_be_hidden()

    switch(page, "kie.ai")
    expect(page.locator(MEANING)).to_be_visible()
    pick(page, "b")
    expect(page.locator(MEANING)).to_be_hidden()
    choose(page, "#model-chip", "Kuaishou")
    expect(page.locator(MEANING)).to_have_text("The first image is now the start frame.")
    page.reload()
    expect(page.locator(".ref-tile")).to_have_count(1)
    expect(price(page)).to_be_visible()
    expect(page.locator(MEANING)).to_be_hidden()


def test_an_input_and_a_service_clicked_quickly_show_no_note(page):
    open_model(page, MUSE, "a", "b")
    asked = []
    page.route(re.compile("/model-fields"), lambda route: route.continue_() if asked else asked.append(route))
    page.locator("[data-chip=inputs] > .chip-button").click()
    with page.expect_request(re.compile("/model-fields")):
        page.locator("#inputs-panel label", has_text="References").click()
    page.keyboard.press("Escape")
    switch(page, "kie.ai")
    expect(page.locator(".ref-number").first).to_have_text("@Image1")
    expect(page.locator(MEANING)).to_be_hidden()


def test_references_stay_references_after_a_reload(page):
    """kie.ai takes only references for Muse Video 2; a reload goes back to the service from the settings."""
    open_model(page, MUSE, "a", "b")
    switch(page, "kie.ai")
    expect(page.locator(".ref-number").first).to_have_text("@Image1")
    page.reload()
    page.wait_for_function("window.atelierCard && !atelierCard.loading")
    expect(page.locator(".service-chip .chip-value")).to_have_text("reAPI")
    expect(page.locator(".ref-number").first).to_have_text("@Image1")
    assert page.evaluate("atelierCard.fields().inputs") == "references"


def test_a_start_frame_for_a_service_without_frames_says_what_it_becomes(page, studio):
    save_choice(studio.app.state.db, {"muse-video": "kie"})
    open_model(page, MUSE)
    page.goto("/projects/Film/generate?mode=video&start=References/a.png")
    expect(page.locator(".ref-number")).to_have_text("@Image1")
    expect(page.locator(MEANING)).to_have_text("The image now counts as a reference.")
    pick(page, "b")
    expect(page.locator(MEANING)).to_be_hidden()


def use_as_start_frame(page: Page, name: str) -> None:
    page.goto("/projects/Film/gallery?folder=References")
    page.locator(f"a[data-lightbox][data-src$='{name}.png']").click()
    page.locator("#lightbox").get_by_role("link", name="Use as start frame").click()
    page.wait_for_function("window.atelierCard && !atelierCard.loading")


def paths(page: Page) -> list[str]:
    return page.locator(".ref-tile").evaluate_all("all => all.map(tile => tile.dataset.path)")


def test_an_image_from_the_large_view_becomes_the_start_frame(page):
    open_model(page, MUSE)
    use_as_start_frame(page, "b")
    expect(page.locator(".mode-switch [aria-current=page]")).to_have_text("Video")
    assert paths(page) == ["References/b.png"]
    expect(page.locator(".ref-number")).to_have_text("Start")
    expect(page.locator("#prompt")).to_have_value("Waves roll in")
    expect(page.locator(".toast")).to_have_count(0)
    use_as_start_frame(page, "b")
    expect(page.locator(".toast")).to_have_count(0)


def test_undo_brings_the_replaced_frames_back(page):
    open_model(page, MUSE, "c", "a")
    use_as_start_frame(page, "b")
    assert paths(page) == ["References/b.png"]
    message = page.locator(".toast")
    expect(message).to_contain_text("The image replaces the ones chosen before.")
    message.get_by_role("button", name="Undo").click()
    expect(page.locator(".ref-tile")).to_have_count(2)
    assert paths(page) == ["References/c.png", "References/a.png"]
    page.wait_for_function("!atelierCard.loading")
    page.reload()
    expect(page.locator(".ref-tile")).to_have_count(2)
    expect(page.locator("#prompt")).to_have_value("Waves roll in")


def test_undo_brings_references_back_as_references(page):
    open_model(page, MUSE | {"inputs": "references"}, "a", "c")
    use_as_start_frame(page, "a")
    expect(page.locator(".ref-number")).to_have_text("Start")
    page.locator(".toast").get_by_role("button", name="Undo").click()
    expect(page.locator(".ref-number").first).to_have_text("@Image1")
    assert paths(page) == ["References/a.png", "References/c.png"]


def test_a_job_and_a_draft_that_open_at_another_service_say_what_the_images_become(page, studio):
    open_model(page, MUSE, "a", "b")
    submit(page).click()
    page.locator("#send-dialog button[type=submit]").click()
    expect(page.locator(".toast")).to_contain_text("Job started at reAPI")
    with studio.app.state.db.connect() as conn:
        job = conn.execute("SELECT id FROM jobs").fetchone()["id"]
    page.goto(f"/projects/Film/generate?from={job}")
    expect(page.locator(".toast")).to_be_visible()
    expect(page.locator(MEANING)).to_be_hidden()
    save_choice(studio.app.state.db, {"muse-video": "kie"})
    set_active(studio.app.state.db, "reapi", False)
    page.goto("/projects/Film/generate?mode=video")
    expect(page.locator(MEANING)).to_have_text("The images now count as references.")
    page.goto(f"/projects/Film/generate?from={job}")
    expect(page.locator(".service-chip .chip-value")).to_have_text("kie.ai")
    expect(page.locator(MEANING)).to_have_text("The images now count as references.")


def test_a_preset_that_gives_the_images_another_meaning_says_so(page):
    values = {"model": "kling-4.5-preview", "channel": "standard", "inputs": "frames", "aspect": "16:9", "tier": "480p",
              "duration": "5"}
    saved = page.request.post("/projects/Film/presets", data={"kind": "video", "name": "Kling", "values": values})
    assert saved.ok, saved.text()
    open_model(page, MUSE | {"inputs": "references"}, "a", "b")
    page.locator("#preset-row .tag", has_text="Kling").click()
    expect(page.locator(MEANING)).to_have_text("The first image is now the start frame, the second one the end frame.")
    page.locator(".toast button", has_text="Undo").click()
    expect(page.locator(".ref-number").first).to_have_text("@Image1")
    expect(page.locator(MEANING)).to_be_hidden()


def test_a_refused_job_says_what_the_images_become(page, studio, problems):
    page.goto("/projects/Film/generate?mode=video")
    choose(page, "#model-chip", "Meta")
    pick(page, "a")
    pick(page, "b")
    page.locator("#prompt").fill("Waves roll in")
    expect(submit(page)).to_be_enabled()
    set_active(studio.app.state.db, "reapi", False)
    submit(page).click()
    page.locator("#send-dialog button[type=submit]").click()
    expect(page.locator(".service-chip .chip-value")).to_have_text("kie.ai")
    expect(page.locator(MEANING)).to_have_text("The images now count as references.")
    problems.clear()  # the browser logs the 409


def test_both_notes_stand_when_too_many_references_become_frames(page):
    open_model(page, MUSE | {"inputs": "references"}, "a", "b", "c")
    choose(page, "#model-chip", "Kuaishou")
    expect(page.locator(MEANING)).to_have_text(
        "The first image is now the start frame, the second one the end frame.")
    expect(page.locator("#reference-over")).to_have_text("This model takes at most 2 here. Remove 1.")
    choose(page, "#model-chip", "ByteDance")  # takes references too, but the input stays
    expect(page.locator(MEANING)).to_be_visible()
    choose(page, "[data-chip=inputs]", "References")
    expect(page.locator(MEANING)).to_be_hidden()


def test_the_meaning_that_comes_back_ends_the_note(page):
    open_model(page, MUSE | {"inputs": "references"}, "a")
    choose(page, "#model-chip", "Kuaishou")
    expect(page.locator(MEANING)).to_be_visible()
    choose(page, "#model-chip", "Meta")
    choose(page, ".service-chip", "kie.ai")
    expect(page.locator(".ref-number")).to_have_text("@Image1")
    expect(page.locator(MEANING)).to_be_hidden()


def last_priced(studio) -> tuple[str, int]:
    """Resolution and length that kie.ai was last asked for a price of."""
    sent = [fields["input"] for _, fields in studio.prices.estimates if "input" in fields][-1]
    return sent["resolution"], sent["duration"]


def test_a_resolution_gives_way_to_an_end_frame(page, studio):
    open_model(page, GROK, "a")
    tier = page.locator("[data-chip=tier] .chip-value")
    expect(tier).to_have_text("1080p")
    assert last_priced(studio) == ("1080p", 1)
    pick(page, "b")
    expect(tier).to_have_text("720p")
    expect(page.locator("input[name=tier][value='1080p']")).to_be_disabled()
    expect(page.locator("#duration")).to_have_value("3")
    expect(price(page)).to_be_visible()
    assert last_priced(studio) == ("720p", 3)
    page.locator("[data-chip=tier] > .chip-button").click()
    expect(page.locator("#tier-panel .chip-note")).to_contain_text("1080p is only possible with a single image or none.")
    blocked = page.locator("#tier-panel label", has_text="1080p")
    blocked.hover()
    page.wait_for_timeout(300)  # the transition of the hover colour
    expect(blocked).to_have_css("background-color", "rgba(0, 0, 0, 0)")
    page.keyboard.press("Escape")
    pick(page, "b")
    expect(page.locator("input[name=tier][value='1080p']")).to_be_enabled()
    expect(tier).to_have_text("720p")


def test_a_draft_with_such_a_resolution_and_two_images_opens(page, studio):
    open_model(page, GROK, "a", "b")
    expect(page.locator("[data-chip=tier] .chip-value")).to_have_text("720p")
    assert last_priced(studio) == ("720p", 3)
    submit(page).click()
    page.locator("#send-dialog button[type=submit]").click()
    expect(page.locator(".toast")).to_contain_text("Job started at kie.ai")
    with studio.app.state.db.connect() as conn:
        assert tuple(conn.execute("SELECT tier, duration FROM jobs").fetchone()) == ("720p", 3)


def test_a_reference_gives_the_clip_its_shape(page):
    open_model(page, GROK | {"inputs": "references", "tier": "480p"})
    aspect = page.locator("[data-chip=aspect]")
    expect(aspect).to_be_visible()
    pick(page, "a")
    expect(aspect).to_be_hidden()
    expect(page.locator(".ref-hint .if-filled")).to_have_text(
        "In the prompt, the image is called @image1. The ratio is that of the reference.")


def test_a_preset_names_no_ratio_where_none_applies(page):
    open_model(page, GROK | {"tier": "480p"}, "a")
    page.locator("#preset-row [data-new], #preset-row [data-first]").first.click()
    values = page.locator("#preset-dialog .entry-values p")
    expect(values).to_contain_text("Grok Imagine Video 1.5 · 480p")
    page.keyboard.press("Escape")
    switch(page, "reAPI")
    page.locator("#preset-row [data-new], #preset-row [data-first]").first.click()
    expect(values).to_contain_text("Grok Imagine Video 1.5 · 480p")
    page.locator("#preset-name").fill("Shot")
    page.locator("#preset-dialog [type=submit]").click()
    expect(page.locator("#preset-row .is-on")).to_have_count(1)
    (entry,) = page.request.get("/projects/Film/presets?kind=video").json()["entries"]
    assert "aspect" not in entry["values"]
    choose(page, "#model-chip", "PixVerse")  # offers the ratio that Grok had at kie.ai
    pick(page, "a")
    expect(page.locator("[data-chip=aspect] .chip-value")).to_have_text("3:2")


def test_the_number_of_a_reference_is_readable_in_a_narrow_tile(page):
    page.set_viewport_size({"width": 390, "height": 900})
    open_model(page, MUSE | {"provider": "vidu", "model": "vidu-q4", "inputs": "references", "tier": "540p"}, "a", "b")
    name = page.locator(".ref-number").nth(1)
    expect(name).to_have_text("reference image 2")
    assert name.evaluate("""button => {
      const text = document.createRange();
      text.selectNodeContents(button);
      return text.getBoundingClientRect().right <= button.getBoundingClientRect().right;
    }""")


@pytest.mark.parametrize("width", [1440, 390])
def test_the_names_of_the_models_are_readable(page, width):
    page.set_viewport_size({"width": width, "height": 900})
    open_video(page)
    choose(page, "#model-chip", "xAI")
    page.locator("#model-chip > .chip-button").click()
    labels = page.locator("#model-panel .model-columns label")
    assert labels.filter(has_text=re.compile("Grok Imagine Video 1.5")).count() == 1
    assert labels.evaluate_all("all => all.filter(one => one.scrollWidth > one.clientWidth).length") == 0
