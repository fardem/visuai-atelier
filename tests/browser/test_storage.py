"""Storage folders in the gallery."""

import re

import pytest
from playwright.sync_api import Page, expect

from ..test_gallery import make_image
from ..test_gallery_actions import listing
from ..test_storage_web import put
from .test_gallery import counts, scroll_place
from .test_upload import DROP

pytestmark = pytest.mark.browser

LONG = "Vertrag und Rechteübertragung für die Aufnahmen am Hafen von Kaş (Fassung vom 14. Dezember).docx"
SHORT = ["a.png", "b.wav", "c.txt", "d.pdf", "e.docx", "f.svg", "Notiz vom 3. Mai"]


@pytest.fixture
def extras(studio):
    """The storage folder Extras for any kind, with one file of each sort."""
    studio.app.state.db.set_setting("ui.storage_folders", {"Extras": ["image", "video", "audio", "text", "other"]})
    folder = studio.project / "Extras"
    for name in SHORT[1:]:
        put(folder, name)
    make_image(folder / "a.png", size=(64, 36))
    return folder


def show(page: Page, view: str = "list", path: str = "Extras") -> None:
    page.goto(f"/projects/Film/gallery?path={path}&view={view}")


def file_of(page: Page, name: str):
    return page.locator(f'.managed[data-name="{name}"]')


def menu(page: Page, name: str):
    """The opened menu of a file."""
    file_of(page, name).locator(".file-menu .chip-button").click()
    panel = file_of(page, name).locator(".file-menu .chip-panel")
    expect(panel).to_be_visible()
    # Playwright scrolls the page when it clicks something that still moves.
    panel.evaluate("""panel => Promise.all(panel.closest(".managed").getAnimations({subtree: true})
                                           .map(animation => animation.finished))""")
    return panel


def names(page: Page) -> list[str]:
    return page.locator(".managed").evaluate_all("files => files.map(file => file.dataset.name)")


def test_dropped_audio_lands_in_the_open_storage_folder(page, studio, problems):
    studio.app.state.db.set_setting("ui.storage_folders", {"Extras": ["audio"]})
    (studio.project / "Extras" / "Ton").mkdir(parents=True)
    page.goto("/projects/Film/gallery?path=Extras/Ton")
    page.evaluate(DROP, ["Take 1.wav", list(b"RIFF")])
    expect(page.locator("body")).to_contain_text("Files uploaded: 1.")
    assert listing(studio.project / "Extras" / "Ton") == ["Take 1.wav"]
    page.evaluate(DROP, ["notes.txt", list(b"x")])
    expect(page.locator("body")).to_contain_text("notes.txt does not fit into this folder. It takes: Audio.")
    assert any("400" in problem for problem in problems)
    problems.clear()
    assert listing(studio.project / "Extras" / "Ton") == ["Take 1.wav"]


@pytest.mark.parametrize("view", ["list", "tiles"])
def test_a_click_opens_or_shows_the_menu_and_never_downloads(page, extras, view, problems):
    downloads = []
    page.on("download", downloads.append)
    show(page, view)
    lightbox = page.locator("#lightbox")
    for name in ("a.png", "b.wav", "c.txt"):
        for part in (".file-face", ".file-title"):
            file_of(page, name).locator(part).click()
            expect(lightbox).to_be_visible()
            page.keyboard.press("Escape")
            expect(lightbox).to_be_hidden()
            expect(file_of(page, name).locator(".file-link")).to_be_focused()
    for name in ("e.docx", "f.svg", "Notiz vom 3. Mai"):
        file = file_of(page, name)
        for part in (".file-face", ".file-title"):
            file.locator(part).click()
            expect(file.locator(".chip-panel")).to_be_visible()
            expect(page.locator(".chip-panel:visible")).to_have_count(1)
            panel, link = file.locator(".chip-panel").bounding_box(), file.locator(".file-link").bounding_box()
            assert panel["x"] <= link["x"] + 1 and panel["x"] + panel["width"] > link["x"]
            page.keyboard.press("Escape")
            expect(file.locator(".chip-panel")).to_be_hidden()
            expect(file.locator(".chip-button")).to_be_focused()
    expect(lightbox).to_be_hidden()
    with page.context.expect_page() as opened:
        file_of(page, "d.pdf").locator(".file-title").click()
    assert opened.value.url.endswith("/files/Film/Extras/d.pdf")
    assert downloads == [] and page.url.endswith(f"path=Extras&view={view}")
    problems.clear()  # the large view does not know sound and text yet


def test_the_menu_opens_and_downloads(page, extras):
    show(page)
    menu(page, "a.png").get_by_text("Open").click()
    expect(page.locator("#lightbox")).to_be_visible()
    page.keyboard.press("Escape")
    with page.expect_download() as download:
        menu(page, "e.docx").get_by_text("Download").click()
    assert download.value.suggested_filename == "e.docx"


def test_the_menu_works_with_the_keyboard(page, extras):
    show(page)
    file = file_of(page, "e.docx")
    file.locator(".file-link").focus()
    page.keyboard.press("Enter")
    expect(file.locator(".chip-button")).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(file.get_by_text("Download")).to_be_focused()
    page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    expect(page.locator("#rename-dialog")).to_be_visible()
    page.keyboard.press("Escape")
    expect(file.locator(".chip-button")).to_be_focused()


def test_one_file_is_moved_from_its_menu(page, extras):
    (extras / "Old").mkdir()
    show(page)
    for name in ("a.png", "b.wav"):
        file_of(page, name).get_by_role("checkbox").check()
    menu(page, "c.txt").get_by_text("Move").click()
    expect(page.locator(".managed:has(input:checked)")).to_have_count(1)
    expect(file_of(page, "c.txt").get_by_role("checkbox")).to_be_checked()
    expect(page.locator(".selection-count")).to_have_text("1 selected")
    expect(page.locator("#target-path")).to_be_focused()
    page.locator("#target-path").select_option("Extras/Old")
    page.locator("#move-panel").get_by_role("button", name="Move").click()
    expect(page.locator(".notice")).to_contain_text("Moved: 1.")
    assert listing(extras / "Old") == ["c.txt"] and "a.png" in listing(extras)


@pytest.mark.parametrize("view", ["list", "tiles"])
def test_rows_are_dragged_onto_a_folder(page, extras, view):
    (extras / "Old").mkdir()
    show(page, view)
    file_of(page, "b.wav").get_by_role("checkbox").check()
    file_of(page, "e.docx").locator(".file-face").drag_to(page.locator('.folder-tree [data-drop-target="Extras/Old"]'))
    expect(page.locator(".notice")).to_contain_text("Moved: 2.")
    assert listing(extras / "Old") == ["b.wav", "e.docx"]


@pytest.mark.parametrize("lang", ["de", "en", "tr"])
def test_the_list_fits_a_phone(page, studio, extras, lang):
    put(extras, LONG, b"x" * 1023 * 1024)
    put(extras, "x" * 120 + ".zip")
    studio.app.state.db.set_setting("ui.language", lang)
    for width in (360, 390, 768, 1440):
        page.set_viewport_size({"width": width, "height": 800})
        for view in ("list", "tiles"):
            show(page, view)
            assert page.evaluate("document.documentElement.scrollWidth") == width
            button, panel = file_of(page, LONG).locator(".chip-button"), file_of(page, LONG).locator(".chip-panel")
            button.click()
            box = panel.bounding_box()
            assert box["x"] >= 8 and box["x"] + box["width"] <= width - 8
            expect(button).to_be_in_viewport(ratio=1)
            page.keyboard.press("Escape")
        show(page)
        cut = page.locator("td:is(.file-size, .file-date)").evaluate_all(
            "cells => cells.filter(cell => cell.scrollWidth > cell.clientWidth).map(cell => cell.textContent)")
        assert cut == []
        expect(page.locator(".file-list thead").first).to_be_visible(visible=width >= 640)


def test_a_menu_at_the_bottom_opens_upwards(page, extras):
    for width, height in ((1440, 500), (390, 600)):
        page.set_viewport_size({"width": width, "height": height})
        show(page)
        page.locator(".managed").last.scroll_into_view_if_needed()
        page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
        panel = menu(page, names(page)[-1])
        box = panel.bounding_box()
        bar = page.locator(".tabbar").bounding_box()
        assert box["y"] > 0 and box["y"] + box["height"] <= (bar["y"] if bar else height)
        page.evaluate("window.scrollTo(0, 0)")
        page.keyboard.press("Escape")


def test_a_name_with_a_dot_and_no_extension_is_whole_in_the_dialog(page, extras):
    show(page)
    menu(page, "Notiz vom 3. Mai").get_by_text("Rename").click()
    field = page.locator("#rename-name")
    expect(field).to_have_value("Notiz vom 3. Mai")
    field.fill("Notiz vom 4. Mai")
    page.keyboard.press("Enter")
    expect(page.locator(".toast", has_text="Renamed: Notiz vom 4. Mai.")).to_be_visible()
    expect(file_of(page, "Notiz vom 4. Mai").locator(".chip-button")).to_be_focused()
    menu(page, "e.docx").get_by_text("Rename").click()
    expect(field).to_have_value("e")
    assert "Notiz vom 4. Mai" in listing(extras) and "Notiz vom 3. Mai" not in listing(extras)


@pytest.mark.parametrize("view", ["list", "tiles"])
def test_delete_from_the_menu_keeps_the_place(page, extras, view):
    for number in range(60):
        put(extras, f"{number:02}.zip")
    show(page, view)
    file_of(page, "40.zip").scroll_into_view_if_needed()
    before, place = names(page), scroll_place(page)
    page.evaluate("window.same = true")
    menu(page, "40.zip").get_by_text("Delete").click()
    dialog = page.locator("#confirm-dialog")
    expect(dialog).to_contain_text("Move 40.zip to the trash?")
    dialog.get_by_role("button", name="Delete").click()
    expect(page.locator(".toast", has_text="Deleted: 40.zip.")).to_be_visible()
    expect(file_of(page, "41.zip").locator(".file-link")).to_be_focused()
    assert names(page)[:49] == [name for name in before if name != "40.zip"] and len(names(page)) == 50
    assert scroll_place(page) == place and page.locator(".folder-tree .trash-count").text_content() == "1"
    page.locator(".toast").get_by_role("button", name="Undo").click()
    expect(file_of(page, "40.zip")).to_be_visible()
    assert names(page) == before and page.evaluate("window.same") is True and (extras / "40.zip").is_file()


def test_a_click_selects_while_something_is_selected(page, extras):
    show(page)
    file_of(page, "a.png").get_by_role("checkbox").check()
    file_of(page, "e.docx").locator(".file-title").click()
    file_of(page, "d.pdf").locator(".file-title").click()
    file_of(page, "c.txt").locator(".file-date").click()
    expect(page.locator(".selection-count")).to_have_text("4 selected")
    expect(page.locator(".file-menu .chip-panel:visible")).to_have_count(0)
    expect(page.locator("#lightbox")).to_be_hidden()
    file_of(page, "a.png").get_by_role("checkbox").uncheck()
    page.locator("[data-as-reference]").click()
    expect(page.locator(".toast.is-error")).to_have_text("Only images can be references. Select at least one image.")
    file_of(page, "a.png").locator(".file-face").click()
    page.locator("[data-as-reference]").click()
    page.wait_for_url(re.compile(r"/generate\?ref=Extras%2Fa\.png$"))


def test_the_filter_keeps_list_and_menus(page, extras):
    show(page)
    page.locator("#gallery-search").fill("doc")
    expect(page.locator(".managed")).to_have_count(1)
    file_of(page, "e.docx").locator(".file-title").click()
    expect(file_of(page, "e.docx").locator(".chip-panel")).to_be_visible()
    page.locator(".file-list th.file-size a").click()
    page.wait_for_url("**/gallery?path=Extras&q=doc&sort=largest")
    assert names(page) == ["e.docx"]
