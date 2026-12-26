"""Presets: apply, undo, compare, change, sort; and what stays when something goes wrong."""

import re

import pytest
from playwright.sync_api import Page, expect

from visuai_atelier.service_choice import set_active

from .conftest import open_with_draft
from .test_layout import add_preset, add_snippet, draft, narrowest_row, shelf_at
from .test_pages import rename
from .test_roles import sent_jobs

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


@pytest.mark.parametrize("kind", ["preset", "snippet"])
def test_an_old_tab_edits_and_duplicates_after_the_project_was_renamed(page, studio, kind):
    if kind == "preset":
        add_preset(page, "Night", values=GPT, project="Film")
    else:
        add_snippet(page, "Night", "red boat", project="Film")
    open_page(page)
    rename(page, "Film", "Kino")
    dialog = page.locator(f"#{kind}-dialog")
    for old, new in (("Night", "Dawn"), ("Dawn", "Dusk"), ("Dusk", "Dusk copy")):
        page.locator(f"#{kind}-row [data-all]").click()
        page.locator(f"#{kind}-row .list-row", has_text=old).locator(".edit").click()
        expect(dialog.locator(f"[name={kind}-project]:checked")).to_have_value("Film")
        if new == "Dusk copy":
            dialog.get_by_role("button", name="Duplicate").click()
        dialog.locator(f"#{kind}-name").fill(new)
        dialog.get_by_role("button", name="Save").click()
        expect(dialog).to_be_hidden()
    stores = studio.app.state
    stored = stores.presets.listed("Kino", "image") if kind == "preset" else stores.snippets.listed("Kino", "")
    assert [(entry.name, entry.project) for entry in stored] == [("Dusk", "Kino"), ("Dusk copy", "Kino")]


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


def shared_row(page: Page) -> int:
    """Two presets and two snippets; returns the smallest window width at which all of them share a row."""
    for name in ("One", "Two"):
        add_preset(page, name, values=GPT)
    for name in ("Backlight", "Handheld camera"):
        add_snippet(page, name, f"text {name}")
    open_page(page)
    return narrowest_row(page)


def test_a_choice_moves_no_tag(page):
    edge = shared_row(page)
    places = """[...document.querySelectorAll("#shelf .tag, .shelf-name")].map(one => {
      const box = one.getBoundingClientRect();
      return [box.x, box.y, box.width];
    })"""
    for width in (edge, edge - 1):
        shelf_at(page, width)
        before = page.evaluate(places)
        apply(page, "Two")
        assert page.evaluate(places) == before
        choose(page, "quality", "low")
        expect(tag(page, "Two")).to_have_class(re.compile("is-changed"))
        assert page.evaluate(places) == before
        apply(page, "One")
        assert page.evaluate(places) == before


def test_an_open_menu_holds_two_rows_but_not_a_row_too_wide(page):
    edge = shared_row(page)
    shelf_at(page, edge - 1)
    apply(page, "One")
    tag(page, "One").click()
    assert not shelf_at(page, edge + 200)["one_row"]
    page.keyboard.press("Escape")
    assert shelf_at(page, edge + 200)["one_row"]

    page.locator("#preset-row [data-all]").click()
    assert shelf_at(page, edge)["one_row"]
    found = shelf_at(page, edge - 1)
    assert (found["one_row"], found["cut"]) == (False, [])
    panel = page.locator(".list-panel")
    expect(panel).to_be_in_viewport(ratio=1)
    button = page.locator("#preset-row [data-all]").bounding_box()
    assert 0 <= panel.bounding_box()["y"] - button["y"] - button["height"] < 12


def test_an_open_list_leaves_the_other_group_two_lines(page):
    for number in range(14):
        add_preset(page, f"Preset {number}", values=GPT)
        add_snippet(page, f"Snippet {number}", f"text {number}")
    open_page(page)
    shelf_at(page, 1680)
    page.locator("#preset-row [data-all]").click()
    shelf_at(page, 1100)
    tops = """[...document.querySelectorAll("#snippet-row .tags .tag")].filter(tag => tag.offsetWidth)
      .map(tag => tag.getBoundingClientRect().top)"""
    assert len(set(page.evaluate(tops))) == 2
    expect(page.locator(".list-panel")).to_be_in_viewport(ratio=1)


def test_a_press_only_delays_the_layout(page):
    edge = shared_row(page)
    shelf_at(page, edge - 1)
    page.locator("#snippet-row .tags .tag").first.hover()
    page.mouse.down()
    assert not shelf_at(page, edge)["one_row"]
    page.mouse.up()
    assert shelf_at(page, edge)["one_row"]


def test_a_drag_holds_two_rows_but_not_a_row_too_wide(page):
    edge = shared_row(page)
    wide = edge + 200
    for start, during, one_row in ((edge - 1, wide, False), (wide, edge - 1, False), (wide, edge, True)):
        shelf_at(page, start)
        box = tag(page, "One").bounding_box()
        page.mouse.move(box["x"] + 10, box["y"] + 10)
        page.mouse.down()
        page.mouse.move(box["x"] + 20, box["y"] + 10, steps=3)
        expect(page.locator(".is-dragging")).to_have_count(1)
        found = shelf_at(page, during)
        assert (found["one_row"], found["cut"]) == (one_row, [])
        page.keyboard.press("Escape")
        page.mouse.up()
        expect(page.locator(".is-dragging")).to_have_count(0)
        assert shelf_at(page, during)["one_row"] is (during >= edge)
        assert names(page) == ["One", "Two"]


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


def test_back_shows_the_entries_of_now(page):
    open_page(page)
    add_preset(page, "Film still", values=GPT)
    page.goto("/projects/Film/gallery")
    page.go_back()
    expect(tag(page, "Film still")).to_be_visible()


def test_a_preset_without_its_model_is_not_duplicated(page, studio):
    add_preset(page, "Old", values=GPT)
    with studio.app.state.db.connect() as conn:
        conn.execute("UPDATE presets SET values_json = ?", ('{"model": "gone", "channel": ""}',))
    open_page(page)
    page.locator("#preset-row [data-all]").click()
    page.locator(".list-row .edit").click()
    dialog = page.locator("#preset-dialog")
    expect(dialog.get_by_role("button", name="Delete")).to_be_visible()
    expect(dialog.get_by_role("button", name="Duplicate")).to_be_hidden()


def test_the_values_of_a_preset_stand_in_one_order(page):
    add_preset(page, "Clip", kind="video", values=CLIP | {"model": "seedance-2.6", "tier": "720p"})
    open_page(page, "?mode=video")
    order = ["16:9", "720p", "Frames", "5 s"]
    for _ in range(2):  # before and after saving
        page.locator("#preset-row [data-all]").click()
        listed = page.locator(".list-row small").inner_text().split(" · ")
        page.locator(".list-row .edit").click()
        dialog = page.locator("#preset-dialog")
        held = dialog.locator(".entry-values p").inner_text().split(" · ")
        assert [part for part in listed if part in order] == [part for part in held if part in order]
        assert len([part for part in held if part in order]) >= 3
        dialog.get_by_role("button", name="Save").click()
        expect(dialog).to_be_hidden()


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
    expect(page.locator('[data-chip="service"] .chip-value')).to_have_text("kie.ai")  # comes with the values of the draft
    expect(tag(page, "Kie")).not_to_have_class(re.compile("is-changed"))
    apply(page, "Settings")
    assert value(page, "service") == "reAPI"


def test_a_fixed_service_that_is_switched_off_is_replaced(page, studio):
    add_preset(page, "Kie", values=GPT, service="kie")
    set_active(studio.app.state.db, "kie", False)
    open_page(page)
    choose(page, "quality", "low")
    apply(page, "Kie")
    expect(toast(page, "kie.ai is not available for this model, reAPI is used.")).to_be_visible()
    assert value(page, "service") == "reAPI"
    expect(tag(page, "Kie")).not_to_have_class(re.compile("is-changed"))


def pick_service(page: Page, name: str) -> None:
    page.locator('[data-chip="service"] > .chip-button').click()
    with page.expect_response(re.compile("/model-fields")):
        page.locator('[data-chip="service"] .chip-panel label').get_by_text(name).click()
    expect(page.locator('[data-chip="service"] .chip-value')).to_have_text(name)
    page.keyboard.press("Escape")


def test_a_preset_can_name_a_service_that_is_off(page, studio):
    set_active(studio.app.state.db, "kie", False)
    preset = add_preset(page, "Look", values=GPT)
    open_page(page)
    offered = page.locator('#service-panel input[name="service"]')
    assert offered.evaluate_all("all => all.map(one => one.value)") == ["reapi"]
    apply(page, "Look")
    dialog = edit(page, "Look")
    dialog.locator("label", has_text="kie.ai").click()
    dialog.locator("[type=submit]").click()
    expect(dialog).to_be_hidden()
    assert stored(page, preset, "image")["service"] == "kie"


def test_a_model_without_a_service_is_left_with_the_names_of_both(page, studio):
    set_active(studio.app.state.db, "reapi", False)
    add_preset(page, "Look", values=GPT)
    open_page(page)
    page.locator('[data-chip="model"] > .chip-button').click()
    with page.expect_response(re.compile("/model-fields")):
        page.locator("#model-panel label", has_text="Black Forest Labs").click()
    expect(page.locator("#model-row .job-note")).to_contain_text("FLUX 3.1 Image is offered by reAPI only.")
    expect(page.locator('[data-chip="service"]')).to_have_count(0)
    page.keyboard.press("Escape")
    apply(page, "Look")
    expect(toast(page, "Service: reAPI → kie.ai.")).to_be_visible()


def pick_model(page: Page, *names: str) -> None:
    """Providers, models and channels in the panel of the model, one after the other."""
    for name in names:
        if page.locator("#model-panel").is_hidden():
            page.locator('[data-chip="model"] > .chip-button').click()
        page.locator("#model-row").evaluate("row => row.setAttribute('data-old', '')")
        page.locator("#model-panel label").get_by_text(name, exact=True).click()
        expect(page.locator("#model-row[data-old]")).to_have_count(0)
    page.keyboard.press("Escape")


def test_a_new_preset_holds_only_settings_of_its_model(page):
    open_page(page)
    choose(page, "quality", "low")
    pick_model(page, "GPT Image 2")
    assert page.evaluate("atelierCard.fields().quality") == "low"  # kept for the next model that has it
    page.locator("#preset-row [data-first]").click()
    dialog = page.locator("#preset-dialog")
    expect(dialog.locator(".entry-values p")).to_contain_text("GPT Image 2")
    expect(dialog.locator(".entry-values p")).not_to_contain_text("low")
    dialog.locator("#preset-name").fill("Plain")
    dialog.locator("[type=submit]").click()
    expect(tag(page, "Plain")).to_have_class(re.compile("is-on"))
    [entry] = page.request.get("/projects/Film/presets?kind=image").json()["entries"]
    assert entry["values"]["model"] == "gpt-image-2" and not {"quality", "complexity"} & set(entry["values"])
    assert "low" not in entry["summary"]


def test_a_kept_setting_is_no_change_and_comes_back_with_undo(page):
    add_preset(page, "Lite", values={"model": "nano-banana-2-lite", "aspect": "16:9", "tier": "Full HD", "count": "1"})
    open_page(page)
    choose(page, "quality", "low")
    pick_model(page, "Google", "Nano Banana 2 Lite")
    choose(page, "count", "2")
    apply(page, "Lite")
    toast(page, "Lite").get_by_role("button", name="Undo").click()
    expect(page.locator('[data-chip="count"] .chip-value')).to_have_text("2")
    assert page.evaluate("atelierCard.fields().quality") == "low"
    expect(page.locator(".toast")).to_have_count(0)
    choose(page, "count", "1")
    apply(page, "Lite")
    page.wait_for_timeout(300)
    expect(page.locator(".toast")).to_have_count(0)


def test_only_a_value_set_by_hand_is_kept_for_another_model(page):
    open_page(page)
    pick_model(page, "GPT Image 2", "adobe")
    assert value(page, "quality") == "high"
    pick_model(page, "Google", "OpenAI")
    assert value(page, "quality") == "max"
    pick_model(page, "GPT Image 2", "adobe")
    choose(page, "quality", "medium")
    pick_model(page, "Google", "OpenAI")
    assert value(page, "quality") == "medium"
    open_with_draft(page, draft(0, "image") | {"fields": {
        "kind": "image", "provider": "alibaba", "model": "qwen-image-2.1", "aspect": "16:9", "tier": "Full HD"}})
    assert value(page, "prompt_extend") == "on"
    pick_model(page, "OpenAI", "Alibaba", "Z-Image Pro")
    assert value(page, "prompt_extend") == "off"


def test_a_default_chosen_over_a_preset_survives_a_service_without_the_setting(page):
    add_preset(page, "Quick", values={"model": "nano-banana-3", "aspect": "16:9", "tier": "Full HD", "count": "1",
                                      "thinking_level": "minimal"})
    open_page(page)
    apply(page, "Quick")
    choose(page, "thinking_level", "high")
    pick_service(page, "kie.ai")
    expect(page.locator('[data-chip="thinking_level"]')).to_have_count(0)
    pick_service(page, "reAPI")
    expect(page.locator('[data-chip="thinking_level"] .chip-value')).to_have_text("high")


# The chip and the tag change before the rows from the server are there.
OFFICIAL_AGAIN = """() => { const fields = atelierCard.fields();
  return fields.channel === "official" && fields.thinking_level === "minimal"; }"""


def test_channel_and_settings_come_back_with_the_service(page):
    add_preset(page, "Official", values={"model": "nano-banana-3", "channel": "official", "aspect": "16:9",
                                         "tier": "Full HD", "count": "1", "thinking_level": "minimal"})
    open_page(page)
    apply(page, "Official")
    before = page.evaluate("atelierCard.fields()")
    assert (before["channel"], before["thinking_level"]) == ("official", "minimal")
    pick_service(page, "kie.ai")
    assert "channel" not in page.evaluate("atelierCard.fields()")
    pick_service(page, "reAPI")
    page.wait_for_function(OFFICIAL_AGAIN)
    expect(tag(page, "Official")).not_to_have_class(re.compile("is-changed"))
    pick_service(page, "kie.ai")
    page.reload()
    expect(page.locator('[data-chip="service"] .chip-value')).to_have_text("reAPI")
    expect(tag(page, "Official")).to_have_class(re.compile("is-on"))
    page.wait_for_function(OFFICIAL_AGAIN)


def test_a_preset_waits_for_the_draft(page):
    add_preset(page, "Film still", values=GPT)
    open_page(page)
    choose(page, "count", "3")
    page.wait_for_timeout(600)  # the draft is written
    drafts, presets = [], []
    page.route(re.compile("/model-fields"), drafts.append)
    page.route(re.compile("/presets/1/fields"), presets.append)
    page.reload()
    tag(page, "Film still").click()
    page.wait_for_timeout(200)
    assert len(drafts) == 1 and presets == []
    drafts[0].continue_()
    page.wait_for_function("atelierCard.fields().count === '3'")
    expect(page.get_by_role("button", name="Generate")).to_be_disabled()
    page.wait_for_timeout(200)
    presets[0].continue_()
    expect(tag(page, "Film still")).to_have_class(re.compile("is-on"))
    page.unroute_all()
    toast(page, "Film still").get_by_role("button", name="Undo").click()
    page.wait_for_function("atelierCard.fields().count === '3'")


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


def stored(page: Page, preset: dict, kind: str = "video") -> dict:
    entries = page.request.get(f"/projects/Film/presets?kind={kind}").json()["entries"]
    return next(entry for entry in entries if entry["id"] == preset["id"])


def edit(page: Page, name: str, item: str = "Edit …"):
    menu(page, name, item)
    dialog = page.locator("#preset-dialog")
    expect(dialog).to_be_visible()
    return dialog


def test_a_draft_that_does_not_load_is_kept(page, problems):
    open_page(page)
    choose(page, "count", "3")
    page.wait_for_timeout(600)  # the draft is written
    page.route(re.compile("/model-fields"), lambda route: route.fulfill(status=503))
    page.reload()
    expect(toast(page, "503")).to_be_visible()
    page.wait_for_timeout(600)
    problems.clear()  # the browser logs the 503
    page.unroute_all()
    page.reload()
    page.wait_for_function("atelierCard.fields().count === '3'")


def test_leaving_while_the_draft_loads_keeps_it(page):
    open_page(page)
    choose(page, "count", "3")
    page.wait_for_timeout(600)  # the draft is written
    page.route(re.compile("/model-fields"), lambda route: None)
    page.reload()
    page.locator("#prompt").fill("Night.")
    page.wait_for_timeout(600)
    page.unroute_all()
    page.reload()
    page.wait_for_function("atelierCard.fields().count === '3'")


def test_undo_can_be_repeated_after_a_failed_request(page, problems):
    add_preset(page, "Film still", values=GPT | {"tier": "QHD"})
    open_page(page)
    choose(page, "count", "3")
    apply(page, "Film still")
    page.route(re.compile("/model-fields"), lambda route: route.fulfill(status=503))
    toast(page, "chosen").get_by_role("button", name="Undo").click()
    expect(toast(page, "503")).to_be_visible()
    problems.clear()  # the browser logs the 503
    expect(page.get_by_role("button", name="Generate")).to_be_enabled()
    assert (value(page, "tier"), value(page, "count")) == ("QHD", "1")
    page.unroute_all()
    toast(page, "chosen").locator("visible=true").last.get_by_role("button", name="Undo").click()
    page.wait_for_function("atelierCard.fields().count === '3'")
    expect(page.locator("#preset-row .is-on")).to_have_count(0)


def test_changed_texts_of_the_chosen_preset_set_the_length(page, studio):
    preset = add_preset(page, "Clip", kind="video", values=CLIP)
    open_page(page, "?mode=video")
    apply(page, "Clip")
    dialog = edit(page, "Clip")
    dialog.locator("#preset-after").fill("Duration: 9 s")
    dialog.locator("[type=submit]").click()
    expect(page.locator("#duration")).to_have_value("9")
    expect(page.locator("#price > span:not(.muted)")).to_have_text("≈ $0.090")
    expect(tag(page, "Clip")).not_to_have_class(re.compile("is-changed"))
    assert stored(page, preset)["values"]["duration"] == "5"


def test_clearing_the_prompt_leaves_the_length_of_the_preset(page):
    add_preset(page, "Clip", kind="video", values=CLIP)
    open_page(page, "?mode=video")
    apply(page, "Clip")
    page.locator("#prompt").fill("0–2 s: she looks up.\n2–7 s: she smiles.")
    expect(page.locator("#duration")).to_have_value("7")
    page.locator("[data-action=clear-draft]").click()
    expect(page.locator("#duration")).to_have_value("5")
    expect(page.locator("#price > span:not(.muted)")).to_have_text("≈ $0.050")
    toast(page, "cleared").get_by_role("button", name="Undo").click()
    expect(page.locator("#duration")).to_have_value("7")
    expect(page.locator("#price > span:not(.muted)")).to_have_text("≈ $0.070")


def test_the_length_waits_while_a_time_is_typed(page):
    add_preset(page, "Clip", kind="video", values=CLIP)
    open_page(page, "?mode=video")
    apply(page, "Clip")
    page.locator("#prompt").fill("Duration: 9 s")
    expect(page.locator("#duration")).to_have_value("9")
    asked = []
    page.on("request", lambda request: "/estimate" in request.url and asked.append(request.url))
    page.keyboard.press("Backspace")
    page.keyboard.type("seconds")
    page.wait_for_timeout(800)
    expect(page.locator("#duration")).to_have_value("9")
    assert asked == []


def test_a_length_typed_during_the_pause_stays(page):
    add_preset(page, "Clip", kind="video", values=CLIP)
    open_page(page, "?mode=video")
    apply(page, "Clip")
    page.locator("#prompt").fill("Duration: 9 s")
    expect(page.locator("#duration")).to_have_value("9")
    page.locator("#prompt").fill("Night.")
    page.locator("#duration").fill("7")
    page.wait_for_timeout(800)
    expect(page.locator("#duration")).to_have_value("7")


def test_a_new_preset_takes_the_service_of_the_form(page):
    add_preset(page, "Fixed", values=GPT, service="reapi")
    open_page(page)
    apply(page, "Fixed")
    pick_service(page, "kie.ai")
    dialog = edit(page, "Fixed", "Save as new preset …")
    expect(dialog.locator("label", has_text="kie.ai").locator("input")).to_be_checked()
    dialog.locator("#preset-name").fill("Second")
    dialog.locator("[type=submit]").click()
    expect(tag(page, "Second")).to_have_class(re.compile("is-on"))
    expect(tag(page, "Second")).not_to_have_class(re.compile("is-changed"))


def save_new(page: Page, name: str, **texts: str) -> None:
    """The form as a new preset with these texts typed in the dialog."""
    page.locator("#preset-row [data-new], #preset-row [data-first]").locator("visible=true").first.click()
    dialog = page.locator("#preset-dialog")
    dialog.locator("#preset-name").fill(name)
    for part, text in texts.items():
        dialog.locator(f"#preset-{part}").fill(text)
    dialog.locator("[type=submit]").click()
    expect(dialog).to_be_hidden()
    expect(tag(page, name)).to_have_class(re.compile("is-on"))
    expect(tag(page, name)).not_to_have_class(re.compile("is-changed"))


def test_texts_typed_for_a_new_preset_are_in_the_form(page, studio):
    open_page(page)
    page.locator("#prompt").fill("Night.")
    page.evaluate("atelierCard.setTexts({ before: 'Old.', after: 'No text.', omitBefore: true, omitAfter: false })")
    choose(page, "count", "2")
    save_new(page, "Film still", before="  Film still.\n")
    expect(page.locator("#around-before .line")).to_have_text("Film still.")
    expect(page.locator("#around-before")).not_to_have_class(re.compile("is-omitted"))
    expect(page.locator("#around-after .line")).to_have_text("No text.")
    assert value(page, "count") == "2"
    page.get_by_role("button", name="Generate").click()
    expect(toast(page, "Job started at")).to_be_visible()
    assert sent_jobs(studio) == ["Film still.\n\nNight.\n\nNo text."]


def test_a_new_preset_leaves_an_omitted_text_omitted(page):
    open_page(page)
    page.evaluate("atelierCard.setTexts({ before: 'Film still.', after: '', omitBefore: true, omitAfter: false })")
    before = state(page)["texts"]
    save_new(page, "Plain")
    assert state(page)["texts"] == before
    expect(page.locator("#around-before")).to_have_class(re.compile("is-omitted"))


def test_a_time_typed_for_a_new_preset_sets_the_length(page):
    open_page(page, "?mode=video")
    expect(page.locator("#duration")).not_to_have_value("8")
    save_new(page, "Clip", after="Duration: 8 seconds")
    expect(page.locator("#duration")).to_have_value("8")
    expect(page.locator("#price > span:not(.muted)")).to_have_text("≈ $0.080")


def test_the_dialog_shows_the_length_it_saves(page):
    preset = add_preset(page, "Clip", kind="video", values=CLIP)
    open_page(page, "?mode=video")
    apply(page, "Clip")
    page.locator("#prompt").fill("Duration: 9 s")
    expect(page.locator("#duration")).to_have_value("9")
    choose(page, "aspect", "9:16")
    dialog = edit(page, "Clip")
    dialog.get_by_role("button", name="Replace with the current ones").click()
    expect(dialog.locator(".entry-values p")).to_contain_text("9:16")
    expect(dialog.locator(".entry-values p")).to_contain_text("5 s")
    expect(dialog.locator("[type=submit]")).to_be_focused()
    page.keyboard.press("Enter")
    expect(dialog).to_be_hidden()
    assert stored(page, preset)["values"]["duration"] == "5"


def test_an_answer_belongs_to_the_dialog_it_was_asked_from(page, problems):
    first, second = (add_preset(page, name, values=GPT) for name in ("One", "Two"))
    open_page(page)
    waiting = []
    page.route(re.compile(f"/presets/{first['id']}$"), waiting.append)
    dialog = page.locator("#preset-dialog")

    def open_dialog(preset):
        page.locator("#preset-row [data-all]").click()
        page.locator(f".list-row[data-id='{preset['id']}'] .edit").click()
        expect(dialog).to_be_visible()

    open_dialog(first)
    dialog.locator("#preset-after").fill("No text.")
    dialog.locator("[type=submit]").click()
    page.keyboard.press("Escape")
    open_dialog(second)
    dialog.locator("#preset-after").fill("No logo.")
    waiting[0].continue_()
    expect(toast(page, "Preset “One” saved.")).to_be_visible()
    expect(dialog).to_be_visible()
    expect(dialog.locator("#preset-after")).to_have_value("No logo.")
    page.keyboard.press("Escape")
    open_dialog(first)
    dialog.locator("[type=submit]").click()
    page.keyboard.press("Escape")
    waiting[1].fulfill(status=409, json={"error": "Refused."})
    expect(toast(page, "Refused.")).to_be_visible()
    problems.clear()  # the browser logs the 409


def test_only_the_last_update_can_be_undone(page):
    add_preset(page, "Film still", values=GPT)
    open_page(page)
    apply(page, "Film still")
    for quality in ("low", "high"):
        choose(page, "quality", quality)
        menu(page, "Film still", "Update preset")
        expect(tag(page, "Film still")).not_to_have_class(re.compile("is-changed"))
    expect(toast(page, "updated")).to_have_count(1)
    toast(page, "updated").get_by_role("button", name="Undo").dblclick()
    tag(page, "Film still").click()
    expect(page.locator(".menu-panel .note")).to_have_text("Changed: Quality low → high")
    expect(page.locator(".toast.is-error")).to_have_count(0)


def test_an_open_menu_follows_the_answer_to_an_undo(page):
    add_preset(page, "Film still", values=GPT)
    open_page(page)
    apply(page, "Film still")
    choose(page, "quality", "low")
    menu(page, "Film still", "Update preset")
    undo = toast(page, "updated").get_by_role("button", name="Undo")
    expect(undo).to_be_visible()
    waiting = []
    page.route(re.compile(r"/presets/\d+$"), waiting.append)
    undo.click()
    tag(page, "Film still").click()
    panel = page.locator(".menu-panel")
    edit = panel.get_by_text("Edit …", exact=True)
    expect(panel.locator("button")).to_have_count(1)
    edit.focus()
    waiting[0].continue_()
    expect(panel.locator(".note")).to_have_text("Changed: Quality max → low")
    expect(edit).to_be_focused()
    page.unroute(re.compile(r"/presets/\d+$"))
    panel.get_by_text("Update preset", exact=True).click()
    expect(toast(page, "updated")).to_have_count(1)
    expect(page.locator(".toast.is-error")).to_have_count(0)


def test_a_preset_is_not_changed_while_the_draft_loads(page):
    add_preset(page, "Film still", values=GPT | {"tier": "QHD"})
    open_page(page)
    apply(page, "Film still")
    page.wait_for_timeout(600)  # the draft is written
    waiting = []
    page.route(re.compile("/model-fields"), waiting.append)
    page.reload()
    expect(tag(page, "Film still")).to_have_class(re.compile("is-on"))
    expect(tag(page, "Film still")).not_to_have_class(re.compile("is-changed"))
    assert value(page, "tier") != "QHD"
    waiting[0].continue_()
    page.wait_for_function("atelierCard.fields().tier === 'QHD'")
    expect(tag(page, "Film still")).not_to_have_class(re.compile("is-changed"))


def test_the_copy_of_a_long_name_can_be_saved(page):
    add_preset(page, "N" * 60, values=GPT)
    open_page(page)
    page.locator("#preset-row [data-all]").click()
    page.locator(".list-row .edit").click()
    dialog = page.locator("#preset-dialog")
    dialog.get_by_role("button", name="Duplicate").click()
    expect(dialog.locator("#preset-name")).to_have_value("N" * 55 + " copy")
    dialog.locator("[type=submit]").click()
    expect(dialog).to_be_hidden()


def test_a_drag_goes_on_when_an_entry_disappears(page, problems):
    presets = [add_preset(page, name, values=GPT) for name in ("One", "Two", "Three")]
    open_page(page)
    waiting = []
    page.route(re.compile(f"/presets/{presets[1]['id']}/fields"), waiting.append)
    tag(page, "Two").click()
    assert page.request.post(f"/projects/Film/presets/{presets[1]['id']}/delete", data={}).ok
    start, end = tag(page, "One").bounding_box(), tag(page, "Three").bounding_box()
    page.mouse.move(start["x"] + 5, start["y"] + 5)
    page.mouse.down()
    page.mouse.move(end["x"] + end["width"] - 2, end["y"] + 5, steps=5)
    with page.expect_response(re.compile("/fields")):
        waiting[0].continue_()
    page.wait_for_timeout(100)
    with page.expect_response(re.compile("/order")):
        page.mouse.up()
    expect(tag(page, "Two")).to_have_count(0)
    assert names(page) == ["Three", "One"]
    assert [problem for problem in problems if "404" not in problem] == []
    problems.clear()


def test_a_press_that_hardly_moves_is_a_click(page):
    add_preset(page, "Film still", values=GPT)
    open_page(page)
    box = tag(page, "Film still").bounding_box()
    page.mouse.move(box["x"] + 10, box["y"] + 8)
    page.mouse.down()
    page.mouse.move(box["x"] + 17, box["y"] + 8, steps=3)
    page.mouse.up()
    expect(tag(page, "Film still")).to_have_class(re.compile("is-on"))


def test_the_input_of_a_clip_comes_back_with_the_service(page):
    """reAPI takes no images for Veo 3.1 Lite."""
    preset = add_preset(page, "Veo", kind="video", service="kie",
                        values={"model": "veo-3.1:lite", "inputs": "references", "tier": "720p", "duration": "8"})
    open_page(page, "?mode=video")
    apply(page, "Veo")
    assert page.evaluate("atelierCard.fields().inputs") == "references"
    pick_service(page, "reAPI")
    tag(page, "Veo").click()
    expect(page.locator(".menu-panel .note")).to_have_text("Changed: Service kie.ai → reAPI")
    page.keyboard.press("Escape")
    pick_service(page, "kie.ai")
    assert page.evaluate("atelierCard.fields().inputs") == "references"
    expect(tag(page, "Veo")).not_to_have_class(re.compile("is-changed"))
    assert stored(page, preset)["values"]["inputs"] == "references"


def test_leaving_during_the_pause_brings_the_length_of_the_preset_back(page):
    add_preset(page, "Clip", kind="video", values=CLIP)
    open_page(page, "?mode=video")
    apply(page, "Clip")
    page.locator("#prompt").fill("Boat, 12 s clip")
    expect(page.locator("#duration")).to_have_value("12")
    page.locator("#prompt").fill("Boat")
    page.reload()
    expect(tag(page, "Clip")).to_have_class(re.compile("is-on"))
    expect(page.locator("#duration")).to_have_value("5")


def test_undo_after_the_session_has_ended(page, problems):
    add_preset(page, "Film still", values=GPT | {"tier": "QHD"})
    open_page(page)
    choose(page, "count", "3")
    apply(page, "Film still")
    page.context.clear_cookies()
    toast(page, "chosen").get_by_role("button", name="Undo").click()
    expect(page).to_have_url(re.compile("/login"))
    expect(page.locator("input[name=next]")).to_have_value("/projects/Film/generate")
    expect(page.locator(".error")).to_contain_text("You are signed out.")
    problems.clear()  # the browser logs the 401


def test_a_new_service_saved_while_the_draft_loads_keeps_the_draft(page):
    add_preset(page, "Film still", values=GPT | {"tier": "QHD", "count": "3"})
    open_page(page)
    apply(page, "Film still")
    page.wait_for_timeout(600)  # the draft is written
    waiting = []
    page.route(re.compile("/model-fields"), waiting.append)
    page.reload()
    dialog = edit(page, "Film still")
    dialog.locator("label", has_text="kie.ai").click()
    dialog.locator("[type=submit]").click()
    expect(dialog).to_be_hidden()
    waiting[0].continue_()
    page.unroute_all()
    expect(page.locator('[data-chip="service"] .chip-value')).to_have_text("kie.ai")
    assert (value(page, "tier"), value(page, "count")) == ("QHD", "3")


def test_replace_follows_the_rules_of_update(page, studio):
    """reAPI is switched off and kie.ai stands in: service and channel of the preset stay."""
    preset = add_preset(page, "Official", service="reapi", values={
        "model": "nano-banana-3", "channel": "official", "aspect": "16:9", "tier": "Full HD", "count": "1"})
    set_active(studio.app.state.db, "reapi", False)
    open_page(page)
    apply(page, "Official")
    choose(page, "count", "3")
    dialog = edit(page, "Official")
    dialog.get_by_role("button", name="Replace with the current ones").click()
    expect(dialog.locator("label", has_text="reAPI").locator("input")).to_be_checked()
    dialog.locator("[type=submit]").click()
    expect(dialog).to_be_hidden()
    entry = stored(page, preset, "image")
    assert (entry["service"], entry["values"]["channel"], entry["values"]["count"]) == ("reapi", "official", "3")


def test_the_price_at_the_other_service_belongs_to_the_preset(page):
    add_preset(page, "Official", values={"model": "nano-banana-3", "channel": "official", "aspect": "16:9",
                                         "tier": "Full HD", "count": "1", "thinking_level": "minimal"})
    open_page(page)
    apply(page, "Official")
    with page.expect_request(re.compile("/estimate")) as asked:
        pick_service(page, "kie.ai")
    assert "channel=official" in asked.value.post_data and "thinking_level=minimal" in asked.value.post_data


def test_a_preset_from_a_service_without_inputs_stores_them(page):
    add_preset(page, "Veo", kind="video", service="reapi", values={"model": "veo-3.1:lite"})
    open_page(page, "?mode=video")
    apply(page, "Veo")
    page.locator("#preset-row [data-new]").click()
    dialog = page.locator("#preset-dialog")
    expect(dialog.locator(".entry-values p")).to_contain_text("Frames")
    dialog.locator("#preset-name").fill("Second")
    dialog.locator("[type=submit]").click()
    expect(tag(page, "Second")).to_have_class(re.compile("is-on"))
    pick_service(page, "kie.ai")
    page.locator('[data-chip="inputs"] > .chip-button').click()
    with page.expect_response(re.compile("/model-fields")):
        page.locator('[data-chip="inputs"] label', has_text="References").click()
    page.keyboard.press("Escape")
    tag(page, "Second").click()
    expect(page.locator(".menu-panel .note")).to_contain_text("Frames → References")


def test_a_change_of_another_preset_leaves_undo(page):
    for name in ("One", "Two"):
        add_preset(page, name, values=GPT)
    open_page(page)
    apply(page, "One")
    choose(page, "quality", "low")
    menu(page, "One", "Update preset")
    expect(toast(page, "updated")).to_be_visible()
    page.locator("#preset-row [data-all]").click()
    page.locator(".list-row .edit").nth(1).click()
    page.locator("#preset-name").fill("Other")
    page.locator("#preset-dialog [type=submit]").click()
    expect(tag(page, "Other")).to_be_visible()
    toast(page, "updated").get_by_role("button", name="Undo").click()
    expect(tag(page, "One")).to_have_class(re.compile("is-changed"))


def test_a_double_click_on_delete_deletes_once(page):
    add_preset(page, "Film still", values=GPT)
    open_page(page)
    page.locator("#preset-row [data-all]").click()
    page.locator(".list-row .edit").click()
    page.locator("#preset-dialog [data-delete]").dblclick()
    expect(toast(page, "deleted.")).to_be_visible()
    page.wait_for_timeout(300)
    expect(page.locator(".toast.is-error")).to_have_count(0)


def test_a_click_that_moves_closes_the_menu(page):
    add_preset(page, "Film still", values=GPT)
    open_page(page)
    apply(page, "Film still")
    tag(page, "Film still").click()
    expect(page.locator(".menu-panel")).to_be_visible()
    box = tag(page, "Film still").bounding_box()
    page.mouse.move(box["x"] + 10, box["y"] + 8)
    page.mouse.down()
    page.mouse.move(box["x"] + 17, box["y"] + 8, steps=3)
    page.mouse.up()
    expect(page.locator(".menu-panel")).to_have_count(0)


def test_a_drag_given_up_after_an_entry_disappeared(page, problems):
    presets = [add_preset(page, f"Preset number {number}", values=GPT) for number in range(30)]
    open_page(page)
    row = page.locator("#preset-row")
    height = row.bounding_box()["height"]
    waiting = []
    page.route(re.compile(f"/presets/{presets[0]['id']}/fields"), waiting.append)
    tag(page, "Preset number 0").click()
    assert page.request.post(f"/projects/Film/presets/{presets[0]['id']}/delete", data={}).ok
    box = tag(page, "Preset number 1").bounding_box()
    page.mouse.move(box["x"] + 5, box["y"] + 5)
    page.mouse.down()
    page.mouse.move(box["x"] + 60, box["y"] + 5, steps=5)
    with page.expect_response(re.compile("/fields")):
        waiting[0].continue_()
    page.wait_for_timeout(100)
    page.keyboard.press("Escape")
    page.mouse.up()
    expect(tag(page, "Preset number 0")).to_have_count(0)
    assert row.bounding_box()["height"] == height
    assert [problem for problem in problems if "404" not in problem] == []
    problems.clear()


def test_a_time_removed_while_the_draft_loads_brings_the_length_of_the_preset(page):
    add_preset(page, "Clip", kind="video", values=CLIP)
    open_page(page, "?mode=video")
    apply(page, "Clip")
    page.locator("#prompt").fill("Boat, 12 s clip")
    expect(page.locator("#duration")).to_have_value("12")
    page.wait_for_timeout(500)  # the draft is written
    waiting = []
    page.route(re.compile("/model-fields"), waiting.append)
    page.reload()
    page.locator("#prompt").fill("Boat")
    page.wait_for_timeout(800)
    waiting[0].continue_()
    expect(page.locator("#price > span:not(.muted)")).to_have_text("≈ $0.050")
    expect(page.locator("#duration")).to_have_value("5")


def test_update_stores_the_input_of_a_service_with_only_one(page):
    preset = add_preset(page, "Clip", kind="video", service="reapi", values=CLIP)
    open_page(page, "?mode=video")
    apply(page, "Clip")
    page.locator("#model-chip > .chip-button").click()
    with page.expect_response(re.compile("/model-fields")):
        page.locator("#model-chip .chip-panel label", has_text="Google").first.click()
    page.keyboard.press("Escape")
    menu(page, "Clip", "Update preset")
    expect(toast(page, "updated")).to_be_visible()
    values = stored(page, preset)["values"]
    assert (values["model"], values["inputs"]) == ("veo-3.1:lite", "frames")
