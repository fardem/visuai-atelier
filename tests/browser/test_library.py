"""Library of the Generate page: the tab Selected follows the references of the card."""

import re

import pytest
from playwright.sync_api import Page, expect

from ..test_gallery import make_image
from .conftest import open_with_draft

pytestmark = pytest.mark.browser

A, B, C = (f"References/{name}.png" for name in "abc")


@pytest.fixture
def more(studio):
    make_image(studio.project / "Images" / "boat.png", size=(64, 36))
    make_image(studio.project / "Inbox" / "new.png", size=(64, 36))


def draft(*paths: str) -> dict:
    return {"prompt": "A lake", "references": list(paths), "fields": {"kind": "image"}, "folder": ""}


def choose_view(page: Page, name: str) -> None:
    page.locator(".library-head .seg label", has_text=name).click()
    expect(page.get_by_role("radio", name=re.compile(name))).to_be_checked()


def tile(page: Page, path: str):
    return page.locator(f'.library .tile[data-path="{path}"]')


def expect_tiles(page: Page, *paths: str) -> None:
    expect(page.locator(".library .tile")).to_have_count(len(paths))
    page.wait_for_function("""paths => JSON.stringify(paths) ===
      JSON.stringify([...document.querySelectorAll(".library .tile")].map(tile => tile.dataset.path))""",
                           arg=list(paths))


def expect_counts(page: Page, *numbers: int) -> None:
    expect(page.locator(".library-head .seg .mono")).to_have_text([str(number) for number in numbers])


def library_requests(page: Page) -> list[str]:
    """Filled with the address of each request for the library from now on."""
    seen: list[str] = []
    page.on("request", lambda request: "/library?" in request.url and seen.append(request.url))
    return seen


def test_selected_shows_the_references_of_the_card_in_their_order(page, more):
    open_with_draft(page, draft("Inbox/new.png", C, "Images/boat.png"))
    expect_counts(page, 4, 5, 3)
    expect(page.get_by_role("radio", name=re.compile("References"))).to_be_checked()
    choose_view(page, "Selected")
    expect_tiles(page, "Inbox/new.png", C, "Images/boat.png")
    expect(page.locator(".library .ref-badge")).to_have_text(["1", "2", "3"])
    for chip in (".folder-chip", ".sort-chip", ".size-chip"):
        expect(page.locator(f".library {chip}")).to_be_hidden()
    page.locator("#library-search").fill("boat")
    expect_tiles(page, "Images/boat.png")
    choose_view(page, "References")
    expect(page.locator(".library .folder-chip")).to_be_visible()
    page.reload()
    expect(page.get_by_role("radio", name=re.compile("References"))).to_be_checked()


def test_a_deselected_image_stays_until_the_list_is_loaded_again(page):
    open_with_draft(page, draft(A, B, C))
    choose_view(page, "Selected")
    expect_tiles(page, A, B, C)
    seen = library_requests(page)
    tile(page, B).click()
    expect_counts(page, 3, 3, 2)
    expect(page.locator(".library .ref-badge")).to_have_text(["1", "", "2"])
    page.wait_for_timeout(500)
    expect_tiles(page, A, B, C)
    assert seen == []
    tile(page, B).click()  # chosen again it stands last in the card
    expect_tiles(page, A, C, B)
    expect_counts(page, 3, 3, 3)
    assert len(seen) == 1


def test_selected_follows_a_new_order_an_upload_and_the_undo_of_clear(page):
    open_with_draft(page, draft(A, B))
    choose_view(page, "Selected")
    expect_tiles(page, A, B)
    page.locator(f'.ref-tile[data-path="{B}"] .ref-number').click()
    expect_tiles(page, B, A)
    seen = library_requests(page)
    page.locator("#library-files").set_input_files(
        {"name": "boat.png", "mimeType": "image/png", "buffer": page.request.get(f"/files/Film/{C}").body()})
    expect_tiles(page, B, A, "References/boat.png")
    page.wait_for_timeout(500)
    assert len(seen) == 1
    page.locator('[data-action="clear-draft"]').click()
    expect_counts(page, 4, 4, 0)
    page.locator("#library-search").fill("a")
    expect(page.locator(".library-empty")).to_have_text("No image selected.")
    page.locator("#library-search").fill("")
    page.locator("#toasts button", has_text="Undo").click()
    expect_tiles(page, B, A, "References/boat.png")


def test_dragging_a_reference_loads_the_new_order(page):
    open_with_draft(page, draft(A, B, C))
    choose_view(page, "Selected")
    expect_tiles(page, A, B, C)
    first, last = (page.locator(f'.ref-tile[data-path="{path}"]').bounding_box() for path in (A, C))
    page.mouse.move(first["x"] + 20, first["y"] + 20)
    page.mouse.down()
    page.mouse.move(last["x"] + last["width"] - 5, last["y"] + 20, steps=8)
    page.mouse.up()
    expect_tiles(page, B, C, A)


def test_a_missing_file_is_counted_and_not_shown(page, studio, problems):
    open_with_draft(page, draft(A, "References/gone.png"))
    choose_view(page, "Selected")
    expect_tiles(page, A)
    expect_counts(page, 3, 3, 2)
    expect(page.locator(".ref-tile.is-missing")).to_have_count(1)
    problems.clear()  # the thumbnail of the missing file


def test_after_a_failed_request_the_next_change_loads_the_tab(page, problems):
    open_with_draft(page, draft(A, B))
    choose_view(page, "Selected")
    expect_tiles(page, A, B)
    page.route("**/library?*", lambda route: route.abort())
    page.locator(f'.ref-tile[data-path="{B}"] .ref-number').click()
    expect(page.locator(".toast")).to_be_visible()
    page.unroute("**/library?*")
    page.locator(f'.ref-tile[data-path="{A}"] .ref-remove').click()
    expect_tiles(page, B)
    problems.clear()


@pytest.mark.parametrize("lang, name", [("en", "Selected"), ("de", "Gewählt"), ("tr", "Seçilen")])
def test_the_three_tabs_fit(page, more, lang, name):
    page.request.post("/language", form={"lang": lang})
    for width in (360, 390, 1240, 1680):
        page.set_viewport_size({"width": width, "height": 900})
        open_with_draft(page, draft(A, B))
        choose_view(page, name)
        expect_tiles(page, A, B)
        library, tabs = page.locator(".library").bounding_box(), page.locator(".library-head .seg").bounding_box()
        assert tabs["x"] + tabs["width"] <= library["x"] + library["width"], width
        assert tabs["height"] < 45, width
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth"), width
