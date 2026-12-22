"""Snippets: insert at the caret, take out again, find in the text; the list and the dialog."""

import re

import pytest
from playwright.sync_api import Page, expect

from ..conftest import TEST_PASSWORD, TEST_USER
from .test_layout import add_preset

pytestmark = pytest.mark.browser


def add_snippet(page: Page, name: str, text: str, **parts) -> dict:
    answer = page.request.post("/projects/Film/snippets", data={"name": name, "text": text} | parts)
    assert answer.ok, answer.text()
    return answer.json()["entry"]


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
