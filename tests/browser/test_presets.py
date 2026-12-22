"""Presets: apply, undo, compare, change, sort; and what stays when something goes wrong."""

import re

import pytest
from playwright.sync_api import Page, expect

from visuai_atelier.service_choice import set_active

from .conftest import open_with_draft
from .test_layout import add_preset

pytestmark = pytest.mark.browser

GPT = {"model": "gpt-image-2.6:sunburst", "aspect": "16:9", "tier": "Full HD", "count": "1", "quality": "max"}
CLIP = {"model": "kling-4.5-preview", "inputs": "frames", "aspect": "16:9", "tier": "1080p", "duration": "5"}


def open_page(page: Page, query: str = "") -> None:
    page.goto(f"/projects/Film/generate{query}")
    expect(page.locator("#price > span:not(.muted)")).to_have_text(re.compile("≈"))


def tag(page: Page, name: str):
    return page.locator("#preset-row .tags .tag").filter(has=page.get_by_text(name, exact=True))


def names(page: Page) -> list[str]:
    return page.locator("#preset-row .tags .tag > span:first-child").all_inner_texts()


def value(page: Page, chip: str) -> str:
    return page.locator(f'[data-chip="{chip}"] .chip-value').inner_text()


def choose(page: Page, chip: str, label: str) -> None:
    """In a chip that loads nothing from the server."""
    page.locator(f'[data-chip="{chip}"] > .chip-button').click()
    page.locator(f'[data-chip="{chip}"] .chip-panel label').get_by_text(label, exact=True).click()
    page.keyboard.press("Escape")


def apply(page: Page, name: str) -> None:
    with page.expect_response(re.compile("/fields")):
        tag(page, name).click()
    expect(tag(page, name)).to_have_class(re.compile("is-on"))


def toast(page: Page, text: str):
    return page.locator(".toast", has_text=text)


def menu(page: Page, name: str, item: str) -> None:
    tag(page, name).click()
    page.locator(".menu-panel").get_by_text(item, exact=True).click()


def state(page: Page) -> dict:
    return page.evaluate("({ fields: atelierCard.fields(), texts: atelierCard.texts(), chosen: atelierCard.chosen,"
                         " prompt: document.getElementById('prompt').value,"
                         " references: [...document.querySelectorAll('.ref-tile')].map(tile => tile.dataset.path) })")


def test_apply_and_undo(page):
    add_preset(page, "Film still", values=GPT | {"tier": "QHD", "count": "2"}, before="Film still.", after="No text.")
    open_page(page)
    page.locator("#prompt").fill("Night.")
    page.locator(".tile.pick[data-path='References/a.png']").click()
    choose(page, "quality", "low")
    before = state(page)
    asked = []
    page.on("request", lambda request: "/estimate" in request.url and asked.append(request.url))
    apply(page, "Film still")
    assert (value(page, "tier"), value(page, "count"), value(page, "quality")) == ("QHD", "2", "max")
    expect(page.locator("#around-before .line")).to_have_text("Film still.")
    expect(page.locator("#around-after .line")).to_have_text("No text.")
    after = state(page)
    assert (after["prompt"], after["references"]) == ("Night.", ["References/a.png"])
    expect(page.locator("#price > span:not(.muted)")).to_be_visible()
    assert len(asked) == 1
    toast(page, "Preset “Film still” chosen.").get_by_role("button", name="Undo").click()
    expect(page.locator("#preset-row .is-on")).to_have_count(0)
    expect(page.locator("#around-before")).to_be_hidden()
    assert state(page) == before


def test_a_difference_is_marked_until_the_value_is_back(page):
    add_preset(page, "Film still", values=GPT, after="No text.")
    open_page(page)
    apply(page, "Film still")
    choose(page, "quality", "high")
    expect(tag(page, "Film still")).to_have_class(re.compile("is-changed"))
    chip = page.locator('[data-chip="quality"]')
    expect(chip).to_have_class(re.compile("is-off-preset"))
    assert chip.locator(".chip-button").get_attribute("title") == "In the preset: max"
    tag(page, "Film still").click()
    expect(page.locator(".menu-panel .note")).to_have_text("Changed: Quality max → high")
    page.keyboard.press("Escape")
    choose(page, "quality", "max")
    expect(tag(page, "Film still")).not_to_have_class(re.compile("is-changed"))
    expect(chip).not_to_have_class(re.compile("is-off-preset"))
    page.locator("#around-after").hover()
    page.locator("#around-after [data-action=omit]").click()
    expect(tag(page, "Film still")).to_have_class(re.compile("is-changed"))


def test_the_choice_survives_a_reload_and_a_job(page):
    add_preset(page, "Film still", values=GPT | {"tier": "QHD"}, before="Film still.")
    open_page(page)
    apply(page, "Film still")
    choose(page, "quality", "low")
    page.locator("#prompt").fill("Night.")
    page.get_by_role("button", name="Generate").click()
    expect(toast(page, "Job started at")).to_be_visible()
    page.reload()
    expect(tag(page, "Film still")).to_have_class(re.compile("is-on"))
    expect(tag(page, "Film still")).to_have_class(re.compile("is-changed"))
    assert (value(page, "tier"), value(page, "quality")) == ("QHD", "low")
    expect(page.locator("#around-before .line")).to_have_text("Film still.")


def test_update_reset_and_undo_of_the_update(page):
    add_preset(page, "Film still", values=GPT)
    open_page(page)
    apply(page, "Film still")
    choose(page, "quality", "low")
    menu(page, "Film still", "Update preset")
    expect(toast(page, "Preset “Film still” updated.")).to_be_visible()
    expect(tag(page, "Film still")).not_to_have_class(re.compile("is-changed"))
    toast(page, "updated").get_by_role("button", name="Undo").click()
    expect(tag(page, "Film still")).to_have_class(re.compile("is-changed"))
    assert value(page, "quality") == "low"  # the form stays
    with page.expect_response(re.compile("/fields")):
        menu(page, "Film still", "Reset")
    expect(tag(page, "Film still")).not_to_have_class(re.compile("is-changed"))
    assert value(page, "quality") == "max"


def test_save_the_form_as_a_new_preset(page, problems):
    open_page(page)
    page.locator("#preset-row [data-first]").click()
    dialog = page.locator("#preset-dialog")
    dialog.get_by_role("button", name="Save").click()
    expect(dialog.locator(".error")).to_be_visible()
    expect(dialog.locator("#preset-name")).to_be_focused()
    dialog.locator("#preset-name").fill("<img src=x> {count}")
    dialog.locator("#preset-before").fill("Film still.")
    before = state(page)["fields"]
    dialog.get_by_role("button", name="Save").click()
    expect(dialog).to_be_hidden()
    expect(toast(page, "Preset “<img src=x> {count}” saved.")).to_be_visible()
    assert names(page) == ["<img src=x> {count}"]
    expect(page.locator("#preset-row .is-on")).to_have_count(1)
    assert state(page)["fields"]["model"] == before["model"]
    page.locator("#preset-row [data-new]").click()
    dialog.locator("#preset-name").fill("<IMG src=x> {count}")
    dialog.get_by_role("button", name="Save").click()
    expect(dialog.locator("#preset-name")).to_have_attribute("aria-invalid", "true")
    expect(dialog).to_be_visible()
    problems.clear()  # the browser logs the two refusals


def test_delete_and_undo_keep_the_place(page):
    for name in ("One", "Two", "Three"):
        add_preset(page, name, values=GPT)
    open_page(page)
    apply(page, "Two")
    menu(page, "Two", "Edit …")
    page.locator("#preset-dialog [data-delete]").click()
    expect(tag(page, "Two")).to_have_count(0)
    assert state(page)["chosen"] is None
    toast(page, "deleted").get_by_role("button", name="Undo").click()
    expect(tag(page, "Two")).to_have_class(re.compile("is-on"))
    assert names(page) == ["One", "Two", "Three"]


def test_duplicate(page):
    add_preset(page, "Film still", values=GPT | {"tier": "QHD"}, before="Film still.")
    open_page(page)
    apply(page, "Film still")
    menu(page, "Film still", "Edit …")
    dialog = page.locator("#preset-dialog")
    dialog.get_by_role("button", name="Duplicate").click()
    expect(dialog.locator("#preset-name")).to_have_value("Film still copy")
    dialog.get_by_role("button", name="Save").click()
    expect(tag(page, "Film still copy")).to_be_visible()
    expect(tag(page, "Film still")).to_have_class(re.compile("is-on"))
    apply(page, "Film still copy")
    assert value(page, "tier") == "QHD"
    expect(page.locator("#around-before .line")).to_have_text("Film still.")


def test_drag_to_sort(page):
    for name in ("One", "Two", "Three"):
        add_preset(page, name, values=GPT)
    open_page(page)
    first, last = tag(page, "One").bounding_box(), tag(page, "Three").bounding_box()
    page.mouse.move(first["x"] + 10, first["y"] + 10)
    page.mouse.down()
    page.mouse.move(first["x"] + 40, first["y"] + 12, steps=3)
    page.mouse.move(last["x"] + last["width"] - 4, last["y"] + 12, steps=6)
    with page.expect_response(re.compile("/order")):
        page.mouse.up()
    assert names(page) == ["Two", "Three", "One"]
    expect(page.locator("#preset-row .is-on")).to_have_count(0)  # the drag was no click
    page.reload()
    expect(tag(page, "Two")).to_be_visible()
    assert names(page) == ["Two", "Three", "One"]


def test_the_last_of_two_quick_clicks_counts(page):
    add_preset(page, "Slow", values=GPT | {"tier": "QHD"}, before="Slow.")
    add_preset(page, "Fast", values=GPT | {"tier": "4K UHD"}, before="Fast.")
    open_page(page)
    waiting = []
    page.route(re.compile(r"/presets/1/fields"), waiting.append)
    tag(page, "Slow").click()
    button = page.get_by_role("button", name="Generate")
    expect(button).to_be_disabled()
    assert page.locator("#model-row").evaluate("row => row.inert")
    apply(page, "Fast")
    waiting[0].continue_()
    page.wait_for_timeout(300)
    assert value(page, "tier") == "4K UHD"
    expect(page.locator("#around-before .line")).to_have_text("Fast.")
    expect(tag(page, "Fast")).to_have_class(re.compile("is-on"))
    expect(button).to_be_enabled()


def test_a_price_on_its_way_ends_with_its_rows(page, studio):
    """Its answer names the prices of both services; the next model has only reAPI."""
    add_preset(page, "Flux", kind="video", values={"model": "flux-3-video"})
    open_page(page, "?mode=video")
    studio.prices.delay = 0.5
    page.locator("#duration").fill("10")
    page.keyboard.press("Tab")
    apply(page, "Flux")
    expect(page.locator("#price > span:not(.muted)")).to_have_text(re.compile("≈"))
    page.locator('[data-chip="model"] > .chip-button').click()
    page.locator('[data-chip="model"] .chip-panel label').get_by_text("Google").click()
    expect(page.locator("#price > span.muted").first).to_have_text(re.compile("…"))
    expect(page.locator("#price > span:not(.muted)")).to_have_text(re.compile("≈"))
    page.wait_for_timeout(700)  # both answers would be here; the fixture checks the console


def test_nothing_is_sent_while_a_preset_loads(page, studio):
    add_preset(page, "Film still", values=GPT)
    open_page(page)
    page.locator("#prompt").fill("Night.")
    waiting = []
    page.route(re.compile("/fields"), waiting.append)
    tag(page, "Film still").click()
    page.locator("#prompt").focus()
    page.keyboard.press("Control+Enter")
    page.wait_for_timeout(200)
    assert studio.reapi.submits == studio.kie.submits == []
    waiting[0].continue_()
    expect(tag(page, "Film still")).to_have_class(re.compile("is-on"))


def test_an_error_leaves_everything_as_it_was(page, problems):
    add_preset(page, "Film still", values=GPT | {"tier": "QHD"}, before="Film still.")
    open_page(page)
    before = state(page)
    page.route(re.compile("/fields"), lambda route: route.fulfill(status=500, body=""))
    tag(page, "Film still").click()
    expect(page.locator(".toast.error, .toast.is-error")).to_be_visible()
    assert state(page) == before
    expect(page.get_by_role("button", name="Generate")).to_be_enabled()
    problems.clear()  # the browser logs the 500


def test_a_change_from_another_tab_is_not_overwritten(page, problems):
    preset = add_preset(page, "Film still", values=GPT)
    open_page(page)
    apply(page, "Film still")
    menu(page, "Film still", "Edit …")
    dialog = page.locator("#preset-dialog")
    dialog.locator("#preset-after").fill("No logo.")
    path = f"/projects/Film/presets/{preset['id']}"
    assert page.request.post(path, data={"version": preset["version"], "after": "From another tab."}).ok
    dialog.get_by_role("button", name="Save").click()
    expect(dialog.locator(".error")).to_contain_text("This entry was changed in another tab.")
    expect(dialog.locator("#preset-after")).to_have_value("No logo.")
    dialog.get_by_role("button", name="Reload").click()
    expect(dialog.locator("#preset-after")).to_have_value("From another tab.")
    dialog.locator("#preset-after").fill("No logo.")
    dialog.get_by_role("button", name="Save").click()
    expect(dialog).to_be_hidden()
    problems.clear()  # the browser logs the 409


def test_overwrite_a_change_from_another_tab(page, problems):
    preset = add_preset(page, "Film still", values=GPT)
    open_page(page)
    apply(page, "Film still")
    menu(page, "Film still", "Edit …")
    dialog = page.locator("#preset-dialog")
    dialog.locator("#preset-after").fill("No logo.")
    path = f"/projects/Film/presets/{preset['id']}"
    assert page.request.post(path, data={"version": preset["version"], "after": "From another tab."}).ok
    dialog.get_by_role("button", name="Save").click()
    dialog.get_by_role("button", name="Overwrite").click()
    expect(dialog).to_be_hidden()
    entries = page.request.get("/projects/Film/presets?kind=image").json()["entries"]
    assert [entry["after"] for entry in entries] == ["No logo."]
    problems.clear()  # the browser logs the 409


def test_a_preset_changed_since_the_draft_can_be_applied_again(page):
    preset = add_preset(page, "Film still", values=GPT)
    open_page(page)
    apply(page, "Film still")
    page.wait_for_timeout(400)  # the draft is written every 300 ms
    path = f"/projects/Film/presets/{preset['id']}"
    assert page.request.post(path, data={"version": preset["version"], "after": "No text."}).ok
    page.reload()
    expect(tag(page, "Film still")).to_have_class(re.compile("is-changed"))
    toast(page, "has been changed").get_by_role("button", name="Apply again").click()
    expect(page.locator("#around-after .line")).to_have_text("No text.")
    expect(tag(page, "Film still")).not_to_have_class(re.compile("is-changed"))


def test_a_fixed_service_comes_and_goes_with_its_preset(page):
    add_preset(page, "Kie", values=GPT, service="kie")
    add_preset(page, "Settings", values=GPT)
    open_page(page)
    assert value(page, "service") == "reAPI"
    apply(page, "Kie")
    expect(toast(page, "Service: reAPI → kie.ai.")).to_be_visible()
    assert value(page, "service") == "kie.ai"
    page.reload()
    expect(tag(page, "Kie")).to_have_class(re.compile("is-on"))
    assert value(page, "service") == "kie.ai"
    expect(tag(page, "Kie")).not_to_have_class(re.compile("is-changed"))
    apply(page, "Settings")
    assert value(page, "service") == "reAPI"


def test_a_fixed_service_that_is_switched_off_is_replaced(page, studio):
    add_preset(page, "Kie", values=GPT, service="kie")
    set_active(studio.app.state.db, "kie", False)
    open_page(page)
    choose(page, "quality", "low")
    apply(page, "Kie")
    expect(toast(page, "kie.ai takes no jobs, reAPI is used.")).to_be_visible()
    assert value(page, "service") == "reAPI"
    expect(tag(page, "Kie")).not_to_have_class(re.compile("is-changed"))


def test_the_length_of_the_preset_gives_way_to_the_times(page):
    add_preset(page, "Clip", kind="video", values=CLIP, after="Duration: 9 s")
    add_preset(page, "Plain", kind="video", values=CLIP)
    open_page(page, "?mode=video")
    length = page.locator("#duration")
    apply(page, "Clip")
    expect(length).to_have_value("9")
    expect(page.locator("#price > span:not(.muted)")).to_have_text("≈ $0.090")
    expect(tag(page, "Clip")).not_to_have_class(re.compile("is-changed"))
    page.locator("#prompt").fill("0–2 s: she looks up.\n2–7 s: she smiles.")
    expect(length).to_have_value("7")
    apply(page, "Plain")
    expect(length).to_have_value("7")
    page.locator("#prompt").fill("She smiles.")
    expect(length).to_have_value("5")
    expect(tag(page, "Plain")).not_to_have_class(re.compile("is-changed"))


def test_h265_is_named_only_when_the_browser_does_not_play_it(page, studio):
    add_preset(page, "Clip", kind="video", values=CLIP | {"model": "seedance-2.6", "tier": "1080p"})
    note = page.locator("#hevc-note")
    open_page(page, "?mode=video")
    expect(note).to_be_hidden()
    apply(page, "Clip")
    expect(note).to_have_text("This browser does not play H.265.")
    page.add_init_script("HTMLMediaElement.prototype.canPlayType = () => 'probably'")
    page.reload()
    expect(tag(page, "Clip")).to_have_class(re.compile("is-on"))
    expect(note).to_be_hidden()


def test_a_draft_with_a_deleted_preset_keeps_the_form(page):
    preset = add_preset(page, "Film still", values=GPT)
    assert page.request.post(f"/projects/Film/presets/{preset['id']}/delete", data={}).ok
    open_with_draft(page, {
        "prompt": "Night.", "references": [], "folder": "", "lengthByHand": False,
        "fields": {"kind": "image", "provider": "openai"} | GPT | {"tier": "QHD"},
        "texts": {"before": "Film still.", "after": "", "omitBefore": False, "omitAfter": False},
        "chosen": {"id": preset["id"], "version": 1, "duration": ""}})
    assert state(page)["chosen"] is None
    assert value(page, "tier") == "QHD"
    expect(page.locator("#around-before .line")).to_have_text("Film still.")
