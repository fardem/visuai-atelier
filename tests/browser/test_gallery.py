"""The gallery and the large view."""

import os
import re
import shutil

import pytest
from playwright.sync_api import Page, expect

from ..test_gallery import make_image

pytestmark = pytest.mark.browser

SHOWN = ".lightbox-stage .lightbox-image"


def open_media(page: Page, name: str) -> None:
    page.locator(f'.tile[data-name="{name}"] a[data-lightbox]').click()
    expect(page.locator("#lightbox")).to_be_visible()


def wait_for_width(page: Page, selector: str, width: int) -> None:
    """Until the image has loaded with this width in the file."""
    page.wait_for_function("([selector, width]) => document.querySelector(selector).naturalWidth === width",
                           arg=[selector, width])


def test_another_file_under_the_same_name_is_shown(page, studio):
    file = make_image(studio.project / "Images" / "F1.png", size=(64, 36))
    os.utime(file, (1_600_000_000, 1_600_000_000))  # a browser keeps an old file for long without asking
    page.goto("/projects/Film/gallery?path=Images")
    for width, size, seconds in ((64, (48, 80), 1_600_000_500), (48, None, 0)):
        wait_for_width(page, ".tile img", width)
        open_media(page, "F1.png")
        wait_for_width(page, SHOWN, width)
        if size:
            make_image(file, size=size)
            os.utime(file, (seconds, seconds))
            page.goto("/projects")
            page.goto("/projects/Film/gallery?path=Images")


@pytest.mark.parametrize("width, height", [(1440, 900), (390, 844)])
def test_a_click_shows_the_image_in_its_own_size(page, studio, width, height):
    for name in ("F1.png", "F2.png"):
        make_image(studio.project / "Images" / name, size=(3840, 2160))
    page.set_viewport_size({"width": width, "height": height})
    page.goto("/projects/Film/gallery?path=Images&sort=name")
    open_media(page, "F1.png")
    frame, image, forward = page.locator(".lightbox-fit"), page.locator(SHOWN), page.locator(".lightbox-step.is-next")
    expect(frame).to_have_class("lightbox-fit can-zoom")
    expect(image).to_have_css("cursor", "zoom-in")
    expect(page.locator(".details-name-text")).to_have_text("F1.png")  # on phones the details move the image up
    fitted, arrow = image.bounding_box(), forward.bounding_box()
    assert fitted["width"] < width

    # A quarter from the left and from the top: that place stands in the middle of the frame afterwards.
    image.click(position={"x": fitted["width"] / 4, "y": fitted["height"] / 4})
    shown, stage = image.bounding_box(), page.locator(".lightbox-stage").bounding_box()
    assert (shown["width"], shown["height"]) == (3840, 2160) and forward.bounding_box() == arrow
    assert shown["x"] + 3840 / 4 == pytest.approx(stage["x"] + stage["width"] / 2, abs=10)
    assert shown["y"] + 2160 / 4 == pytest.approx(stage["y"] + stage["height"] / 2, abs=10)
    assert page.evaluate("document.querySelector('#lightbox').scrollWidth") <= width

    image.click(position={"x": 3840 / 4, "y": 2160 / 4})
    assert image.bounding_box() == fitted
    image.click()
    assert image.bounding_box()["width"] == 3840
    page.keyboard.press("ArrowRight")
    expect(page.locator(".details-name-text")).to_have_text("F2.png")
    expect(frame).to_have_class("lightbox-fit can-zoom")
    assert image.bounding_box() == fitted


def test_the_own_size_ends_with_the_large_view_and_the_window_size(page, studio):
    make_image(studio.project / "Images" / "F1.png", size=(3840, 2160))
    page.goto("/projects/Film/gallery?path=Images")
    frame = page.locator(".lightbox-fit")
    for leave in (lambda: page.keyboard.press("Escape"),
                  lambda: page.set_viewport_size({"width": 1000, "height": 700})):
        if page.locator("#lightbox").is_hidden():
            open_media(page, "F1.png")
        expect(frame).to_have_class("lightbox-fit can-zoom")
        page.locator(SHOWN).click()
        expect(frame).to_have_class("lightbox-fit can-zoom is-actual")
        leave()
        expect(frame).not_to_have_class("lightbox-fit can-zoom is-actual")


def test_a_small_image_has_no_actual_size(page, studio):
    make_image(studio.project / "Images" / "F1.png", size=(64, 36))
    page.goto("/projects/Film/gallery?path=Images")
    open_media(page, "F1.png")
    wait_for_width(page, SHOWN, 64)
    image = page.locator(SHOWN)
    before = image.bounding_box()
    image.click()
    assert image.bounding_box() == before
    expect(image).to_have_css("cursor", "auto")
    expect(page.locator(".lightbox-fit")).to_have_class("lightbox-fit")
    page.locator(".lightbox-fit").click(position={"x": 5, "y": 5})  # beside the image: the background
    expect(page.locator("#lightbox")).to_be_hidden()


def test_space_plays_the_clip(page, studio):
    make_image(studio.project / "Images" / "A.png")
    for name in ("B.mp4", "C.mp4"):
        shutil.copyfile(studio.project / "Shots" / "S01.mp4", studio.project / "Images" / name)
    page.goto("/projects/Film/gallery?path=Images&sort=name")
    open_media(page, "B.mp4")
    for name in ("B.mp4", "C.mp4"):
        expect(page.locator(".details-name-text")).to_have_text(name)
        page.wait_for_function("document.querySelector('.lightbox-video').readyState >= 2")
        expect(page.locator(".lightbox-video")).to_be_focused()
        page.keyboard.press("Space")
        page.wait_for_function("document.querySelector('.lightbox-video').currentTime > 0")
        expect(page.locator("#lightbox")).to_be_visible()
        page.keyboard.press("ArrowRight")  # stays on the last one
    page.keyboard.press("ArrowLeft")
    page.keyboard.press("ArrowLeft")
    expect(page.locator(".details-name-text")).to_have_text("A.png")
    expect(page.locator(".lightbox-close")).to_be_focused()


# --- delete, rename and new folder without a new page ------------------------------------------


@pytest.fixture
def folder(page, studio) -> Page:
    """Images with 60 images, scrolled down to 40.png; a new page would forget window.same."""
    for number in range(60):
        make_image(studio.project / "Images" / f"{number:02}.png", size=(64, 36))
    page.goto("/projects/Film/gallery?path=Images&sort=name")
    tile_of(page, "40.png").scroll_into_view_if_needed()
    page.evaluate("window.same = true")
    assert scroll_place(page) > 500
    return page


def tile_of(page: Page, name: str):
    return page.locator(f'.tile[data-name="{name}"]')


def scroll_place(page: Page) -> float:
    return page.evaluate("window.scrollY")


def names(page: Page) -> list[str]:
    return page.locator(".tile").evaluate_all("tiles => tiles.map(tile => tile.dataset.name)")


def counts(page: Page) -> tuple[str, str]:
    """The numbers of the folder Images and of the trash in the tree."""
    tree = page.locator(".folder-tree")
    return (tree.locator("[data-rel=Images] .tree-count").text_content(), tree.locator(".trash-count").text_content())


def delete_at(page: Page, name: str) -> float:
    """The place at the question: Playwright itself may scroll to reach a button that still slides in."""
    tile_of(page, name).hover()
    tile_of(page, name).locator("form.delete button").click()
    place = scroll_place(page)
    page.locator("#confirm-dialog").get_by_role("button", name="Delete").click()
    return place


def open_rename(page: Page, name: str):
    tile_of(page, name).hover()
    tile_of(page, name).locator("[data-rename]").click()
    dialog = page.locator("#rename-dialog")
    expect(dialog).to_be_visible()
    return dialog


def test_delete_at_a_tile_keeps_the_place(folder, studio):
    before = names(folder)
    assert len(before) == 50 and counts(folder) == ("60", "0")
    place = delete_at(folder, "40.png")
    expect(tile_of(folder, "50.png")).to_be_visible()  # from the next page
    expect(tile_of(folder, "41.png").locator("a[data-lightbox]")).to_be_focused()
    assert names(folder) == [name for name in before if name != "40.png"] + ["50.png"]
    assert scroll_place(folder) == place and counts(folder) == ("59", "1")
    assert not (studio.project / "Images" / "40.png").exists()
    message = folder.locator(".toast", has_text="Deleted: 40.png.")
    message.get_by_role("button", name="Undo").click()
    expect(tile_of(folder, "40.png")).to_be_visible()
    assert names(folder) == before
    assert scroll_place(folder) == place and counts(folder) == ("60", "0")
    assert folder.evaluate("window.same") is True and folder.url.endswith("/gallery?path=Images&sort=name")


def test_an_image_gone_from_the_share_is_named_at_its_tile(folder, studio, problems):
    (studio.project / "Images" / "40.png").unlink()
    delete_at(folder, "40.png")
    expect(folder.locator(".toast.is-error")).to_have_text("This file is no longer in the folder.")
    expect(tile_of(folder, "40.png")).to_be_visible()
    problems.clear()  # the browser logs the 404


def test_a_closed_folder_stays_closed_after_a_delete(page, studio):
    page.goto("/projects/Film/gallery?sort=name")
    closed, other = (page.locator(f".folder-section[data-rel={name}]") for name in ("Shots", "References"))
    closed.locator("summary").click()
    delete_at(page, "b.png")
    expect(tile_of(page, "c.png").locator("a[data-lightbox]")).to_be_focused()
    expect(closed).not_to_have_attribute("open", re.compile(""))
    expect(other).to_have_attribute("open", "")


def test_rename_at_a_tile_keeps_the_place(folder, studio):
    dialog, asked = open_rename(folder, "40.png"), []
    place = scroll_place(folder)  # as in delete_at
    expect(dialog.get_by_label("New name")).to_have_value("40")
    folder.route("**/gallery/rename", asked.append)
    dialog.get_by_label("New name").fill("40 harbour")
    folder.keyboard.press("Enter")
    folder.keyboard.press("Enter")
    folder.wait_for_timeout(100)
    assert len(asked) == 1
    asked[0].continue_()
    expect(dialog).to_be_hidden()
    expect(folder.locator(".toast", has_text="Renamed: 40 harbour.png.")).to_be_visible()
    expect(tile_of(folder, "40 harbour.png").locator("[data-rename]")).to_be_focused()
    assert names(folder)[39:42] == ["39.png", "40 harbour.png", "41.png"]
    assert scroll_place(folder) == place and folder.evaluate("window.same") is True
    assert (studio.project / "Images" / "40 harbour.png").is_file()


def test_the_same_name_only_closes_the_dialog(folder):
    dialog = open_rename(folder, "40.png")
    folder.keyboard.press("Enter")
    expect(dialog).to_be_hidden()
    expect(folder.locator(".toast")).to_have_count(0)


def test_a_refused_name_stays_in_the_dialog(folder, problems):
    address = folder.url
    dialog = open_rename(folder, "40.png")
    field, reason = dialog.get_by_label("New name"), dialog.get_by_role("alert")
    expect(reason).to_be_hidden()
    field.fill("41")
    dialog.get_by_role("button", name="Save name").click()
    expect(reason).to_have_text("41.png already exists in this folder.")
    expect(field).to_have_value("41")
    expect(field).to_be_focused()
    assert folder.url == address and folder.evaluate("window.same") is True
    dialog.get_by_role("button", name="Cancel").click()
    open_rename(folder, "42.png")
    expect(reason).to_be_hidden()
    expect(field).to_have_value("42")
    problems.clear()  # the browser logs the 409


def test_a_refused_folder_name_stays_in_the_dialog(folder, studio, problems):
    address = folder.url
    folder.get_by_role("button", name="New folder").click()
    dialog = folder.locator("#folder-dialog")
    field = dialog.get_by_label("Folder name")
    field.fill("a:b")
    folder.keyboard.press("Enter")
    expect(dialog.get_by_role("alert")).to_contain_text("This folder name is not allowed: at most 64 characters")
    expect(field).to_have_value("a:b")
    assert folder.url == address and folder.evaluate("window.same") is True
    field.fill("Harbour & Pier")
    folder.keyboard.press("Enter")
    expect(folder.locator(".notice")).to_have_text("Folder Harbour & Pier created.")
    expect(folder.locator(".folder-tree").get_by_text("Harbour & Pier")).to_be_visible()
    assert (studio.project / "Images" / "Harbour & Pier").is_dir()
    problems.clear()  # the browser logs the 400


@pytest.mark.parametrize("filtered_first", [True, False])
def test_a_filter_typed_during_the_reload_stays(folder, filtered_first):
    reloads, filters = [], []
    folder.route("**/gallery?path=Images*",
                 lambda route: (filters if "q=" in route.request.url else reloads).append(route))
    delete_at(folder, "40.png")
    folder.locator("#gallery-search").fill("05")
    folder.wait_for_timeout(600)  # the filter asks after 300 ms
    first, second = (filters, reloads) if filtered_first else (reloads, filters)
    for waiting in (first, second):
        with folder.expect_response("**/gallery?path=Images*"):
            waiting[0].continue_()
        folder.wait_for_timeout(200)  # the answer is swapped in
    assert names(folder) == ["05.png"]
    expect(folder.locator(".toast", has_text="Deleted: 40.png.")).to_be_visible()


def test_undo_names_the_file_as_it_came_back(folder, studio):
    delete_at(folder, "40.png")
    undo = folder.locator(".toast", has_text="Deleted: 40.png.").get_by_role("button", name="Undo")
    expect(undo).to_be_visible()  # the file is in the trash
    make_image(studio.project / "Images" / "40.png", size=(64, 36))
    undo.click()
    expect(folder.locator(".toast").last).to_have_text("Restored: 40-2.png.")


@pytest.mark.parametrize("name", ["40 harbour", "41"])
def test_a_late_answer_leaves_the_next_dialog_alone(folder, problems, name):
    asked = []
    folder.route("**/gallery/rename", asked.append)
    dialog = open_rename(folder, "40.png")
    field = dialog.get_by_label("New name")
    field.fill(name)
    folder.keyboard.press("Enter")
    expect(dialog.get_by_role("button", name="Save name")).to_be_disabled()
    folder.keyboard.press("Escape")
    open_rename(folder, "42.png")
    field.fill("42 boat")
    with folder.expect_response("**/gallery/rename"):
        asked[0].continue_()
    if name == "40 harbour":
        expect(tile_of(folder, "40 harbour.png")).to_be_attached()
    folder.wait_for_timeout(200)
    expect(dialog).to_be_visible()
    expect(dialog.get_by_role("alert")).to_be_hidden()
    expect(field).to_have_value("42 boat")
    folder.keyboard.press("Enter")
    expect(dialog.get_by_role("button", name="Save name")).to_be_disabled()
    asked[1].continue_()
    expect(tile_of(folder, "42 boat.png").locator("[data-rename]")).to_be_focused()
    problems.clear()  # the browser logs the 409


def test_a_folder_created_late_does_not_close_the_next_dialog(folder, studio):
    asked = []
    folder.route("**/gallery/folder", asked.append)
    folder.get_by_role("button", name="New folder").click()
    folder.get_by_label("Folder name").fill("Harbour")
    folder.keyboard.press("Enter")
    folder.keyboard.press("Escape")
    dialog = open_rename(folder, "42.png")
    with folder.expect_response("**/gallery/folder"):
        asked[0].continue_()
    folder.wait_for_timeout(200)
    expect(dialog).to_be_visible()
    assert (studio.project / "Images" / "Harbour").is_dir()


@pytest.mark.parametrize("closed, focused", [("Shots", "z.png"), ("Images", "S01.mp4"), ("Shots, Images", "b.png")])
def test_the_focus_skips_a_closed_folder(page, studio, closed, focused):
    make_image(studio.project / "Images" / "z.png")
    page.goto("/projects/Film/gallery?sort=name")
    for name in closed.split(", "):
        page.locator(f".folder-section[data-rel={name}] summary").click()
    delete_at(page, "c.png")
    expect(tile_of(page, focused).locator("a[data-lightbox]")).to_be_focused()


def test_a_message_shows_a_name_as_it_is(folder):
    dialog = open_rename(folder, "40.png")
    dialog.get_by_label("New name").fill("40 $& $' {name}")
    folder.keyboard.press("Enter")
    expect(folder.locator(".toast")).to_have_text("Renamed: 40 $& $' {name}.png.")
    expect(tile_of(folder, "40 $& $' {name}.png").locator("[data-rename]")).to_be_focused()
    delete_at(folder, "40 $& $' {name}.png")
    message = folder.locator(".toast", has_text="Deleted")
    expect(message).to_contain_text("Deleted: 40 $& $' {name}.png.")
    message.get_by_role("button").click()
    expect(folder.locator(".toast", has_text="Restored")).to_have_text("Restored: 40 $& $' {name}.png.")
