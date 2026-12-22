"""Snippets: insert at the caret, take out again, find in the text; the list and the dialog."""

import re

import pytest
from playwright.sync_api import Page, expect

from ..conftest import TEST_PASSWORD, TEST_USER
from .test_layout import SHELF, add_preset, add_snippet

pytestmark = pytest.mark.browser


def open_page(page: Page, text: str = "", start: int | None = None, end: int | None = None) -> None:
    """With this prompt and, if `start` is given, the caret or a selection in it."""
    page.goto("/projects/Film/generate")
    expect(page.locator("#price > span:not(.muted)")).to_have_text(re.compile("≈"))
    if text:
        page.locator("#prompt").fill(text)
    if start is not None:
        page.locator("#prompt").evaluate(
            "(field, [start, end]) => { field.focus(); field.setSelectionRange(start, end); }",
            [start, start if end is None else end])


def tag(page: Page, name: str):
    return page.locator("#snippet-row .tags .tag").filter(has=page.get_by_text(name, exact=True))


def expect_prompt(page: Page, text: str) -> None:
    expect(page.locator("#prompt")).to_have_value(text)


@pytest.mark.parametrize("text, start, end, expected", [
    ("", None, None, "slow push-in"),
    ("Night at the lake.", None, None, "Night at the lake.\nslow push-in"),
    ("Night at the lake.", 5, None, "Night slow push-in at the lake."),
    ("Night at the lake.", 2, None, "Night slow push-in at the lake."),
    ("Night, at the lake.", 5, None, "Night slow push-in, at the lake."),
    ("Night at the lake.", 6, 8, "Night slow push-in the lake."),
    ("Night.\n\nEnd.", 7, None, "Night.\nslow push-in\nEnd."),
])
def test_insert(page, text, start, end, expected):
    add_snippet(page, "Push", "slow push-in")
    open_page(page, text, start, end)
    tag(page, "Push").click()
    expect_prompt(page, expected)
    expect(page.locator("#prompt")).to_be_focused()
    expect(tag(page, "Push")).to_have_class(re.compile("is-on"))


def test_ctrl_z_takes_it_back(page):
    add_snippet(page, "Push", "slow push-in")
    open_page(page, "Night at the lake.", 5)
    tag(page, "Push").click()
    page.keyboard.press("Control+Z")
    expect_prompt(page, "Night at the lake.")
    expect(tag(page, "Push")).not_to_have_class(re.compile("is-on"))


def test_a_second_click_takes_it_out(page):
    add_snippet(page, "Push", "slow push-in")
    open_page(page, "Night, slow push-in at the lake.")
    tag(page, "Push").click()
    expect_prompt(page, "Night, at the lake.")
    page.locator(".toast", has_text="removed from the prompt").get_by_role("button", name="Undo").click()
    expect_prompt(page, "Night, slow push-in at the lake.")


def test_only_whole_words_and_the_longer_snippet_count(page):
    add_snippet(page, "Push", "slow push-in")
    add_snippet(page, "Door", "slow push-in towards the door")
    open_page(page, "slow push-ins")
    expect(tag(page, "Push")).not_to_have_class(re.compile("is-on"))
    page.locator("#prompt").fill("slow push-in towards the door")
    expect(tag(page, "Door")).to_have_class(re.compile("is-on"))
    expect(tag(page, "Push")).not_to_have_class(re.compile("is-on"))


def test_a_snippet_beside_the_prompt_is_not_doubled(page):
    add_snippet(page, "Clean", "no text, no logo")
    add_preset(page, "Film still", after="Sharp, no text, no logo.")
    open_page(page, "Night.")
    with page.expect_response(re.compile("/fields")):
        page.locator("#preset-row .tags .tag").first.click()
    expect(page.locator("#around-after")).to_be_visible()
    tag(page, "Clean").click()
    expect_prompt(page, "Night.")
    note = page.locator(".toast", has_text="“Clean” is already in the text after the prompt.")
    note.get_by_role("button", name="Insert anyway").click()
    expect_prompt(page, "Night.\nno text, no logo")


def test_a_new_snippet_takes_the_marked_text(page):
    open_page(page, "Night at the lake, red boat.", 19, 27)
    page.locator("#snippet-row [data-first]").click()
    dialog = page.locator("#snippet-dialog")
    expect(dialog.locator("#snippet-text")).to_have_value("red boat")
    dialog.locator("#snippet-name").fill("Boat")
    page.keyboard.press("Enter")
    expect(dialog).to_be_hidden()
    expect(tag(page, "Boat")).to_have_class(re.compile("is-on"))


def test_an_edited_snippet_is_replaced_in_the_prompt_on_request(page):
    add_snippet(page, "Boat", "red boat")
    open_page(page, "Night, red boat, ice.")
    page.locator("#snippet-row [data-all]").click()
    page.locator("#snippet-row .list-row .edit").click()
    page.locator("#snippet-text").fill("blue boat $& $1")
    page.locator("#snippet-dialog [type=submit]").click()
    expect_prompt(page, "Night, red boat, ice.")
    note = page.locator(".toast", has_text="still has the old text")
    note.get_by_role("button", name="Replace in the prompt").click()
    expect_prompt(page, "Night, blue boat $& $1, ice.")


def test_the_row_with_the_presets_follows_every_change(page):
    add_preset(page, "Film still")
    open_page(page)
    assert page.evaluate(SHELF)["one_row"]
    name = page.locator("#snippet-name")
    page.locator("#snippet-row [data-first]").click()
    name.fill("Long name " * 6)
    page.locator("#snippet-text").fill("backlight")
    page.locator("#snippet-dialog [type=submit]").click()
    expect(tag(page, ("Long name " * 6).strip())).to_be_visible()
    found = page.evaluate(SHELF)
    assert (found["one_row"], found["cut"]) == (False, [])

    page.locator("#snippet-row [data-all]").click()
    page.locator("#snippet-row .list-row .edit").click()
    name.fill("Light")
    page.locator("#snippet-dialog [type=submit]").click()
    expect(tag(page, "Light")).to_be_visible()
    assert page.evaluate(SHELF)["one_row"]

    page.locator("#snippet-row [data-all]").click()
    page.locator("#snippet-row .list-row .edit").click()
    page.locator("#snippet-dialog [data-delete]").click()
    expect(page.locator("#snippet-row [data-first]")).to_be_visible()
    assert page.evaluate(SHELF)["one_row"]


def test_sort_with_the_keyboard(page):
    for name in ("One", "Two", "Three"):
        add_snippet(page, name, f"text {name}")
    open_page(page)
    page.locator("#snippet-row [data-all]").click()
    page.locator(".list-row .pick").first.focus()
    with page.expect_response(re.compile("/order")):
        page.keyboard.press("Alt+ArrowDown")
    expect(page.locator(".list-row .pick").nth(1)).to_be_focused()
    page.keyboard.press("Escape")
    expect(page.locator(".list-panel")).to_have_count(0)
    page.reload()
    expect(tag(page, "One")).to_be_visible()
    assert page.locator("#snippet-row .tags .tag > span:first-child").all_inner_texts() == ["Two", "One", "Three"]


def test_an_entry_of_a_project_that_is_gone_is_only_in_the_list(page, studio):
    entry = add_snippet(page, "Lost", "red boat")
    with studio.app.state.db.connect() as conn:
        conn.execute("UPDATE snippets SET project = 'Gone' WHERE id = ?", (entry["id"],))
        conn.commit()
    open_page(page)
    expect(tag(page, "Lost")).to_have_count(0)
    page.locator("#snippet-row [data-all]").click()
    expect(page.locator(".list-row")).to_contain_text("without a project")
    page.locator(".list-row .pick").click()
    page.locator("#snippet-dialog label", has_text="Only Film").click()
    page.locator("#snippet-dialog [type=submit]").click()
    expect(tag(page, "Lost")).to_be_visible()


def test_by_touch(studio, chromium, problems):
    context = chromium.new_context(base_url=studio.url, viewport={"width": 390, "height": 844}, has_touch=True,
                                   is_mobile=True, locale="en-US")
    page = context.new_page()
    page.on("pageerror", lambda error: problems.append(str(error)))
    assert page.request.post("/login", form={"username": TEST_USER, "password": TEST_PASSWORD}).ok
    add_snippet(page, "Boat", "red boat")
    open_page(page)
    tag(page, "Boat").tap()
    expect_prompt(page, "red boat")
    tag(page, "Boat").tap()
    expect_prompt(page, "")
    context.close()
    assert problems == []


def test_a_snippet_that_starts_with_a_comma(page):
    add_snippet(page, "Soft", ", soft light")
    open_page(page, "Start here. End here.", 10)
    tag(page, "Soft").click()
    expect_prompt(page, "Start here, soft light. End here.")


def test_a_snippet_at_the_end_of_a_long_prompt_is_in_view(page):
    add_snippet(page, "Push", "slow push-in")
    open_page(page, "A line.\n" * 60)
    page.wait_for_timeout(600)  # the draft is written
    page.reload()
    expect(page.locator("#prompt")).to_have_value(re.compile("A line"))
    tag(page, "Push").click()
    prompt = page.locator("#prompt")
    assert prompt.evaluate("field => field.scrollHeight - field.scrollTop - field.clientHeight") <= 1


def test_undo_goes_with_the_text_it_belongs_to(page):
    add_snippet(page, "Lake", "at the lake")
    open_page(page, "Night at the lake.")
    tag(page, "Lake").click()
    expect(page.locator(".toast", has_text="Lake")).to_have_count(1)
    page.locator("[data-action=clear-draft]").click()
    expect(page.locator(".toast", has_text="Lake")).to_have_count(0)


def test_a_finger_that_rests_chooses_the_entry_and_nothing_else(studio, chromium):
    """The click after the release would go to what the closed list has covered, for example Generate."""
    context = chromium.new_context(base_url=studio.url, viewport={"width": 390, "height": 844}, has_touch=True,
                                   is_mobile=True, locale="en-US")
    page = context.new_page()
    assert page.request.post("/login", form={"username": TEST_USER, "password": TEST_PASSWORD}).ok
    for number in range(18):
        add_snippet(page, f"Snippet {number}", f"text {number}.")
    open_page(page, "Night.")
    page.evaluate("""() => {
      window.clicks = [];
      addEventListener("click", event => event.isTrusted && clicks.push(event.target.className || event.target.tagName));
    }""")
    touch = context.new_cdp_session(page)

    def hold(box, ms):
        point = {"x": box["x"] + 30, "y": box["y"] + box["height"] / 2}
        touch.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [point]})
        page.wait_for_timeout(ms)
        touch.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})

    hold(tag(page, "Snippet 0").bounding_box(), 400)
    expect_prompt(page, "Night.\ntext 0.")
    for number in range(1, 13):
        page.locator("#snippet-row [data-all]").tap()
        entry = page.locator(".list-row .pick").nth(number)
        entry.scroll_into_view_if_needed()
        page.evaluate("clicks.length = 0")
        hold(entry.bounding_box(), 270 + 10 * number)
        expect(page.locator("#prompt")).to_have_value(re.compile(rf"text {number}\."))
        expect(page.locator(".list-panel")).to_have_count(0)
        page.wait_for_timeout(100)
        assert page.evaluate("clicks") == [], number
    assert studio.reapi.submits == studio.kie.submits == []
    context.close()


def test_escape_closes_the_list_before_the_text(page):
    add_preset(page, "Film still", before="Film still.")
    open_page(page, "Night.")
    with page.expect_response(re.compile("/fields")):
        page.locator("#preset-row .tags .tag").first.click()
    page.locator("#around-before .line").click()
    page.locator("#snippet-row [data-first]").wait_for()
    page.locator("#preset-row [data-all]").click()
    expect(page.locator(".list-panel")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator(".list-panel")).to_have_count(0)
    expect(page.locator("#around-before")).to_have_class(re.compile("is-open"))
    page.keyboard.press("Escape")
    expect(page.locator("#around-before")).not_to_have_class(re.compile("is-open"))
