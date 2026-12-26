"""Roles under the references, the texts around the prompt and the text that is sent."""

import re

import pytest
from playwright.sync_api import Page, expect

from .conftest import open_with_draft, wait_for_missing

pytestmark = pytest.mark.browser


def open_page(page: Page, query: str = "") -> None:
    page.goto(f"/projects/Film/generate{query}")
    expect(page.locator("#price > span:not(.muted)")).to_have_text(re.compile("≈"))


def pick(page: Page, name: str) -> None:
    page.locator(f".tile.pick[data-path='References/{name}.png']").click()


def tile(page: Page, name: str):
    return page.locator(f".ref-tile[data-path='References/{name}.png']")


def role(page: Page, name: str):
    return tile(page, name).locator(".role")


def roles(page: Page) -> list[str]:
    return page.locator(".ref-tile").evaluate_all(
        "tiles => tiles.map(tile => tile.dataset.path.slice(11, 12) + ' ' + tile.querySelector('.role').value)")


def set_texts(page: Page, before: str = "", after: str = "") -> None:
    page.evaluate("texts => atelierCard.setTexts(texts)", {"before": before, "after": after})


def send(page: Page) -> None:
    page.locator(".toast").evaluate_all("toasts => toasts.forEach(toast => toast.remove())")
    page.get_by_role("button", name="Generate").click()
    if page.evaluate("atelierCard.kind") == "video":
        page.locator("#send-dialog button[type=submit]").click()
    expect(page.locator(".toast", has_text="Job started at")).to_be_visible()


def sent_jobs(studio) -> list[str]:
    with studio.app.state.db.connect() as conn:
        return [row["prompt"] for row in conn.execute("SELECT prompt FROM jobs ORDER BY created_at, rowid")]


def expect_count(page: Page, text: str) -> None:
    expect(page.locator("#prompt-count")).to_have_text(re.compile(rf"^{len(text)} / "))


def test_roles_and_texts_are_sent_in_order(page, studio):
    open_page(page)
    pick(page, "a")
    pick(page, "b")
    pick(page, "c")
    page.locator("#prompt").fill("Night at the lake.")
    role(page, "a").fill("red boat")
    role(page, "c").fill("light only 😀")
    set_texts(page, "Film still.", "No text.")
    text = "Image 1: red boat\nImage 3: light only 😀\n\nFilm still.\n\nNight at the lake.\n\nNo text."
    expect_count(page, text)
    page.locator(".count-chip .chip-button").click()
    assert page.locator("#sent-panel dd").all_inner_texts() == text.split("\n\n")
    page.keyboard.press("Escape")
    send(page)
    assert sent_jobs(studio) == [text]


def test_without_roles_and_texts_the_typed_prompt_is_sent(page, studio):
    open_page(page)
    pick(page, "a")
    page.locator("#prompt").fill("  Night at the lake. \n")
    send(page)
    assert sent_jobs(studio) == ["  Night at the lake. \n"]


def test_a_role_moves_with_its_image(page):
    open_page(page)
    for name in "abc":
        pick(page, name)
        role(page, name).fill(f"role {name}")
    tile(page, "c").locator(".ref-number").click()
    assert roles(page) == ["c role c", "a role a", "b role b"]
    first, last = tile(page, "c").bounding_box(), tile(page, "b").bounding_box()
    page.mouse.move(last["x"] + 20, last["y"] + 40)
    page.mouse.down()
    page.mouse.move(first["x"] + 4, first["y"] + 40, steps=8)
    page.mouse.up()
    assert roles(page) == ["b role b", "c role c", "a role a"]


def test_enter_goes_to_the_next_role_and_sends_nothing(page, studio):
    open_page(page)
    pick(page, "a")
    pick(page, "b")
    page.locator("#prompt").fill("Night.")
    role(page, "a").click()
    page.keyboard.type("boat")
    page.keyboard.press("Enter")
    expect(role(page, "b")).to_be_focused()
    page.keyboard.type("figure")
    page.keyboard.press("Enter")
    assert roles(page) == ["a boat", "b figure"]
    assert sent_jobs(studio) == []


def test_marking_text_in_a_role_drags_nothing(page):
    open_page(page)
    pick(page, "a")
    pick(page, "b")
    role(page, "a").fill("red boat on the ice")
    box = role(page, "a").bounding_box()
    page.mouse.move(box["x"] + 8, box["y"] + 10)
    page.mouse.down()
    page.mouse.move(box["x"] + 70, box["y"] + 10, steps=6)
    expect(page.locator(".ref-ghost")).to_have_count(0)
    page.mouse.up()
    assert role(page, "a").evaluate("field => field.selectionEnd - field.selectionStart") > 2


def test_a_typed_role_comes_back_with_its_image(page):
    open_page(page)
    pick(page, "a")
    role(page, "a").fill("red boat")
    tile(page, "a").hover()
    tile(page, "a").locator(".ref-remove").click()
    expect(page.locator(".ref-tile")).to_have_count(0)
    page.wait_for_timeout(400)  # the draft is written every 300 ms
    page.reload()
    expect(page.locator("#price > span:not(.muted)")).to_have_text(re.compile("≈"))
    pick(page, "a")
    expect(role(page, "a")).to_have_value("red boat")


def test_a_sent_role_is_remembered_until_it_is_emptied_and_sent(page, studio):
    open_page(page)
    pick(page, "a")
    role(page, "a").fill("red boat")
    page.locator("#prompt").fill("Night.")
    send(page)
    tile(page, "a").hover()
    tile(page, "a").locator(".ref-remove").click()
    pick(page, "a")
    expect(role(page, "a")).to_have_value("red boat")
    page.locator("#roles-on").uncheck()
    expect(role(page, "a")).to_be_hidden()
    send(page)
    assert sent_jobs(studio)[-1] == "Night."
    page.locator("#roles-on").check()
    role(page, "a").fill("")
    page.wait_for_timeout(400)
    page.reload()
    expect(role(page, "a")).to_have_value("")
    send(page)
    expect(page.locator(".ref-tile")).to_have_count(1)
    tile(page, "a").hover()
    tile(page, "a").locator(".ref-remove").click()
    pick(page, "a")
    expect(role(page, "a")).to_have_value("")
    page.locator("[data-action=clear-draft]").click()  # the draft holds the roles typed for images out of the row
    page.reload()
    expect(page.locator(".ref-tile")).to_have_count(0)
    pick(page, "a")
    expect(role(page, "a")).to_have_value("")


def test_renaming_in_the_large_view_keeps_the_role(page):
    open_page(page)
    pick(page, "a")
    role(page, "a").fill("red boat")
    page.locator(".tile.pick[data-path='References/a.png']").hover()
    page.locator(".tile.pick[data-path='References/a.png'] [data-lightbox]").first.click()
    dialog = page.locator("#lightbox")
    dialog.locator("[data-rename-open]").click()
    dialog.locator("input[name=new_name]").fill("boat")
    dialog.locator("input[name=new_name]").press("Enter")
    expect(page.locator(".ref-tile[data-path='References/boat.png'] .role")).to_have_value("red boat")


def test_a_refusal_keeps_everything(page, studio, problems):
    open_page(page)
    for name in "ab":
        pick(page, name)
        role(page, name).fill(f"role {name}")
    page.locator("#prompt").fill("Night.")
    set_texts(page, "Film still.", "No text.")
    page.locator("#around-after").hover()
    page.locator("#around-after [data-action=omit]").click()
    page.locator("#roles-on").uncheck()
    (studio.project / "References" / "b.png").unlink()
    page.get_by_role("button", name="Generate").click()
    expect(page.locator("p.error")).to_contain_text("References/b.png")
    assert roles(page) == ["a role a", "b role b"]
    expect(page.locator("#roles-on")).not_to_be_checked()
    expect(page.locator("#around-before .line")).to_have_text("Film still.")
    expect(page.locator("#around-after")).to_have_class(re.compile("is-omitted"))
    expect_count(page, "Film still.\n\nNight.")
    problems.clear()  # the browser logs the refusal


def test_enter_on_send_roles_sends_nothing(page, studio):
    open_page(page)
    page.locator("#prompt").fill("Night.")
    pick(page, "a")
    page.locator("#roles-on").focus()
    page.keyboard.press("Enter")
    page.wait_for_timeout(300)
    assert sent_jobs(studio) == []
    page.keyboard.press("Control+Enter")
    expect(page.locator(".toast", has_text="Job started")).to_be_visible()


def test_a_text_is_changed_for_this_job_only(page, studio):
    open_page(page)
    page.locator("#prompt").fill("Night.")
    set_texts(page, "Film still.", "No text.")
    page.locator("#around-before .line").click()
    page.keyboard.type(" 35 mm")
    page.keyboard.press("Escape")
    expect(page.locator("#around-before .line")).to_have_text("Film still. 35 mm")
    page.locator("#around-after .line").click()
    page.keyboard.press("Control+A")
    page.keyboard.press("Delete")
    page.locator("#prompt").click()
    expect(page.locator("#around-after")).to_have_class(re.compile("is-omitted"))
    expect(page.locator("#around-after .line")).to_have_text("No text.")
    send(page)
    page.get_by_role("button", name="Put back").click()
    send(page)
    assert sent_jobs(studio) == ["Film still. 35 mm\n\nNight.", "Film still. 35 mm\n\nNight.\n\nNo text."]


def test_generate_works_at_the_first_click_from_an_open_field(page, studio):
    open_page(page)
    pick(page, "a")
    page.locator("#prompt").fill("Night.")
    role(page, "a").click()
    page.keyboard.type("a red boat, its shape, its colour and the ropes at the bow, seen from the shore")
    box = page.get_by_role("button", name="Generate").bounding_box()
    page.mouse.click(box["x"] + 10, box["y"] + 10)
    expect(page.locator(".toast", has_text="Job started at")).to_be_visible()
    assert len(sent_jobs(studio)) == 1


def test_a_draft_of_an_older_version_loads(page):
    draft = {"prompt": "Night.", "references": ["References/b.png", "References/a.png"], "folder": "",
             "fields": {"kind": "image", "provider": "google", "model": "nano-banana-3", "aspect": "9:16",
                        "tier": "Full HD", "count": "2"}, "lengthByHand": False}
    open_with_draft(page, draft)
    expect(page.locator("#model-chip .chip-value")).to_have_text("Nano Banana 3")
    expect(page.locator("#prompt")).to_have_value("Night.")
    assert roles(page) == ["b ", "a "]
    expect(page.locator("[data-chip=count] .chip-value")).to_have_text("2")
    expect(page.locator("#roles-on")).to_be_checked()


def test_frames_have_no_roles_and_references_get_them_back(page):
    open_page(page, "?mode=video")
    page.locator("#model-chip > .chip-button").click()
    with page.expect_response(re.compile("model-fields")):
        page.locator("#model-chip label", has_text="ByteDance").click()
    page.keyboard.press("Escape")

    def inputs(name: str) -> None:
        page.locator("[data-chip=inputs] > .chip-button").click()
        with page.expect_response(re.compile("model-fields")):
            page.locator("#inputs-panel label", has_text=name).click()

    inputs("References")
    pick(page, "a")
    role(page, "a").fill("red boat, 5 s clip")
    page.locator("#prompt").fill("Night.")
    expect_count(page, "@Image 1: red boat, 5 s clip\n\nNight.")
    expect(page.locator(".ref-number")).to_have_text("@Image 1")
    inputs("Frames")
    expect(role(page, "a")).to_be_hidden()
    expect_count(page, "Night.")
    inputs("References")
    expect(role(page, "a")).to_have_value("red boat, 5 s clip")
    expect_count(page, "@Image 1: red boat, 5 s clip\n\nNight.")


def test_a_number_without_an_image_is_named(page):
    open_page(page)
    for name in "abc":
        pick(page, name)
    page.locator("#prompt").fill("image 3 beside Image 1")
    note = page.locator("#mention-over")
    expect(note).to_be_hidden()
    tile(page, "b").hover()
    tile(page, "b").locator(".ref-remove").click()
    expect(note).to_have_text("The prompt names Image 3. Images chosen: 2.")
    expect(page.get_by_role("button", name="Generate")).to_be_enabled()
    for text in ("Image 2 beside Image 1", "An image 16:9, not an image 4K", "image 1920x1080"):
        page.locator("#prompt").fill(text)
        expect(note).to_be_hidden()
    page.locator("#prompt").fill("Image 3: red boat")
    expect(note).to_be_visible()


def test_the_number_is_found_in_the_texts_and_in_the_name_of_the_model(page):
    open_with_draft(page, {"prompt": "Night.", "references": ["References/a.png"], "fields": {
        "kind": "image", "provider": "minimax", "model": "minimax-h3-image"}})
    note = page.locator("#mention-over")
    set_texts(page, "Look of <picture 2>.")
    expect(note).to_have_text("The prompt names <Picture 2>. Images chosen: 1.")
    set_texts(page, "Look of <Picture 1>, not of Image 2.")
    expect(note).to_be_hidden()
    set_texts(page, "", "Light of <Picture 12>.")
    expect(note).to_have_text("The prompt names <Picture 12>. Images chosen: 1.")
    page.evaluate("atelierCard.setTexts(Object.assign(atelierCard.texts(), { omitAfter: true }))")
    expect(note).to_be_hidden()


def test_repeat_brings_the_roles_of_the_job(page, studio):
    open_page(page)
    pick(page, "a")
    pick(page, "b")
    role(page, "a").fill("red boat")
    page.locator("#prompt").fill("Night.")
    set_texts(page, "Film still.")
    send(page)
    page.locator("#last-job-line a").first.click()
    page.locator("a[href*='generate?from=']").click()
    expect(page.locator(".toast", has_text="Settings taken from the job.")).to_be_visible()
    assert roles(page) == ["a red boat", "b "]
    expect(page.locator("#around-before .line")).to_have_text("Film still.")
    expect(page.locator("#prompt")).to_have_value("Night.")


def test_a_job_ends_the_typed_roles_of_removed_images(page, studio):
    open_page(page)
    page.locator("#prompt").fill("Night.")
    pick(page, "a")
    role(page, "a").fill("red boat")
    tile(page, "a").hover()
    tile(page, "a").locator(".ref-remove").click()
    send(page)
    pick(page, "a")
    expect(role(page, "a")).to_have_value("")


def test_a_text_closes_from_its_button_too(page):
    open_page(page)
    set_texts(page, "Film still.")
    page.locator("#around-before .line").click()
    page.keyboard.press("Tab")
    expect(page.locator("#around-before button").locator("visible=true").first).to_be_visible()
    assert page.evaluate("document.getElementById('around-before').contains(document.activeElement)")
    page.locator("#prompt").click()
    expect(page.locator("#around-before")).not_to_have_class(re.compile("is-open"))


def test_a_context_menu_holds_nothing_back(page):
    open_page(page)
    set_texts(page, "Film still.")
    page.locator("#around-before .line").click()
    page.evaluate("""() => {
      const at = { bubbles: true, button: 2, pointerId: 1 };
      document.getElementById("prompt").dispatchEvent(new PointerEvent("pointerdown", at));
      document.getElementById("prompt").focus(); // its release went to the menu
    }""")
    expect(page.locator("#around-before")).not_to_have_class(re.compile("is-open"))


def test_what_is_typed_while_a_job_is_refused_stays(page, studio, problems):
    open_page(page)
    pick(page, "a")
    page.locator("#prompt").fill("Night.")
    (studio.project / "References" / "a.png").unlink()
    waiting = []
    page.route(re.compile("/generate$"), waiting.append)
    page.get_by_role("button", name="Generate").click()
    page.locator("#prompt").press_sequentially(" One more line.")
    waiting[0].continue_()
    page.unroute_all()
    expect(page.locator(".alert, .error").locator("visible=true").first).to_be_visible()
    expect(page.locator("#prompt")).to_have_value("Night. One more line.")
    page.wait_for_timeout(600)  # the draft is written
    page.reload()
    expect(page.locator("#prompt")).to_have_value("Night. One more line.")
    page.wait_for_load_state("networkidle")
    problems.clear()  # the browser logs the 400 and the missing image


def test_text_typed_while_the_draft_loads_is_saved(page):
    open_page(page)
    page.locator("#prompt").fill("Night.")
    page.wait_for_timeout(600)  # the draft is written
    page.route(re.compile("/model-fields"), lambda route: None)
    page.reload()
    page.locator("#prompt").press_sequentially(" One more line.")
    page.wait_for_timeout(600)
    page.reload()
    expect(page.locator("#prompt")).to_have_value("Night. One more line.")


def test_a_refusal_frees_generate_while_a_chip_loads(page, studio, problems):
    open_page(page)
    pick(page, "a")
    page.locator("#prompt").fill("Night.")
    (studio.project / "References" / "a.png").unlink()
    jobs, chips = [], []
    page.route(re.compile("/generate$"), jobs.append)
    page.route(re.compile("/model-fields"), chips.append)
    page.get_by_role("button", name="Generate").click()
    page.locator("#model-chip > .chip-button").click()
    page.locator("#model-chip .chip-panel label", has_text="Google").first.click()
    jobs[0].continue_()
    expect(page.locator(".alert, .error").locator("visible=true").first).to_be_visible()
    chips[0].continue_()
    page.unroute_all()
    tile(page, "a").hover()
    tile(page, "a").locator(".ref-remove").click()
    expect(page.get_by_role("button", name="Generate")).to_be_enabled()
    problems.clear()  # the browser logs the 400 and the missing image


def test_the_caret_stays_when_a_job_is_refused(page, studio, problems):
    open_page(page)
    pick(page, "a")
    page.locator("#prompt").fill("Night at the lake.")
    (studio.project / "References" / "a.png").unlink()
    waiting = []
    page.route(re.compile("/generate$"), waiting.append)
    page.get_by_role("button", name="Generate").click()
    page.locator("#prompt").evaluate("field => { field.focus(); field.setSelectionRange(5, 5); }")
    page.keyboard.type(" fog")
    waiting[0].continue_()
    page.unroute_all()
    expect(page.locator(".alert, .error").locator("visible=true").first).to_be_visible()
    page.keyboard.type(" and rain")
    expect(page.locator("#prompt")).to_have_value("Night fog and rain at the lake.")
    wait_for_missing(page, "a.png")
    problems.clear()  # the browser logs the 400 and the missing image
