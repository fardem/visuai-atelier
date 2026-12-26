"""The trash: select, restore and delete for good."""

import pytest
from playwright.sync_api import Page, expect

from visuai_atelier.fileops import delete_images

from ..test_gallery import make_image

pytestmark = pytest.mark.browser

NAMES = ["F1.png", "F2.png", "F3.png"]


@pytest.fixture
def trash(page, studio) -> Page:
    """The trash page with three images."""
    for name in NAMES:
        make_image(studio.project / "Images" / name)
    state = studio.app.state
    delete_images(state.settings, state.db, "Film", "Images", NAMES, state.clock())
    page.goto("/projects/Film/trash")
    return page


def left(studio) -> list[str]:
    return sorted(path.name for path in (studio.project / "_trash").rglob("*.png"))


def test_select_all_and_delete_for_good(trash, studio):
    bar, question = trash.locator("#trash-form"), trash.locator("#confirm-dialog")
    expect(bar).to_be_hidden()
    trash.get_by_label("Select all").check()
    expect(bar.locator(".selection-count")).to_have_text("3 selected")
    bar.get_by_role("button", name="Delete for good").click()
    expect(question).to_contain_text("Delete 3 files for good? This cannot be undone.")
    expect(question.get_by_role("button", name="Cancel")).to_be_focused()
    question.get_by_role("button", name="Cancel").click()
    assert left(studio) == NAMES
    bar.get_by_role("button", name="Delete for good").click()
    question.get_by_role("button", name="Delete for good").click()
    expect(trash.locator(".notice")).to_contain_text("Deleted for good: 3.")
    expect(trash.get_by_text("The trash is empty.")).to_be_visible()
    assert left(studio) == []


def test_a_click_while_selecting_selects(trash, studio):
    tiles = trash.locator(".trash-grid .tile")
    tiles.nth(0).hover()
    tiles.nth(0).locator("[name=ids]").check()
    tiles.nth(1).locator(".tile-image").click(position={"x": 60, "y": 80})
    expect(trash.locator(".selection-count")).to_have_text("2 selected")
    expect(trash.locator("#lightbox")).to_be_hidden()
    expect(trash.get_by_label("Select all")).not_to_be_checked()
    trash.locator("#trash-form").get_by_role("button", name="Clear selection").click()
    expect(trash.locator("#trash-form")).to_be_hidden()
    tiles.nth(1).locator(".tile-image").click(position={"x": 60, "y": 80})
    expect(trash.locator("#lightbox")).to_be_visible()


def test_restore_the_selected(trash, studio):
    trash.get_by_label("Select: F2.png").check(force=True)
    trash.locator("#trash-form").get_by_role("button", name="Restore").click()
    expect(trash.locator(".notice")).to_contain_text("Restored: 1.")
    expect(trash.locator(".trash-grid .tile")).to_have_count(2)
    assert left(studio) == ["F1.png", "F3.png"] and (studio.project / "Images" / "F2.png").is_file()
