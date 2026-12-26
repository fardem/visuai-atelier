"""Storage folders in the gallery, and their files in the large view."""

import re
import shutil

import pytest
from playwright.sync_api import Page, expect

from ..conftest import make_sound
from ..test_gallery import make_image
from ..test_gallery_actions import listing
from ..test_storage_web import put
from .test_gallery import scroll_place
from .test_upload import DROP

pytestmark = pytest.mark.browser

LONG = "Vertrag und Rechteübertragung für die Aufnahmen am Hafen von Kaş (Fassung vom 14. Dezember).docx"
SHORT = ["a.png", "b.wav", "c.txt", "d.pdf", "e.docx", "f.svg", "Notiz vom 3. Mai"]


@pytest.fixture
def extras(studio):
    """The storage folder Extras for any kind, with one file of each sort."""
    studio.app.state.db.set_setting("ui.storage_folders", {"Extras": ["image", "video", "audio", "text", "other"]})
    folder = studio.project / "Extras"
    for name in SHORT[2:]:
        put(folder, name)
    make_image(folder / "a.png", size=(64, 36))
    make_sound(folder / "b.wav")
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
def test_a_click_opens_or_shows_the_menu_and_never_downloads(page, extras, view):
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
    assert downloads == []
    # The headless shell of Chromium has no PDF viewer: it saves the file and leaves the new tab empty.
    with page.context.expect_page(), page.context.expect_event("response") as answer:
        file_of(page, "d.pdf").locator(".file-title").click()
    headers = answer.value.headers
    assert answer.value.url.endswith("/files/Film/Extras/d.pdf") and headers["content-type"] == "application/pdf"
    assert not headers.get("content-disposition", "").startswith("attachment")
    assert page.url.endswith(f"path=Extras&view={view}")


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


@pytest.mark.parametrize("key", ["Enter", "Space"])
@pytest.mark.parametrize("view", ["list", "tiles"])
def test_the_opener_of_a_text_or_other_file_works_as_a_button(page, extras, view, key):
    for number in range(40):
        put(extras, f"{number:02}.zip")
    show(page, view)
    opener = page.get_by_role("button", name="c.txt", exact=True)
    opener.focus()
    place = scroll_place(page)
    page.keyboard.press(key)
    expect(page.locator(".lightbox-text")).to_contain_text("0123456789")
    page.keyboard.press("Escape")
    expect(opener).to_be_focused()
    file = file_of(page, "e.docx")
    file.locator(".file-link").focus()
    page.keyboard.press(key)
    expect(file.locator(".chip-panel")).to_be_visible()
    page.keyboard.press("Escape")
    expect(file.locator(".chip-button")).to_be_focused()
    assert scroll_place(page) == place  # Space scrolls the page where it is no button


@pytest.mark.parametrize("key", ["ArrowDown", "ArrowUp"])
def test_the_menu_stays_in_its_place_on_the_first_arrow_key(page, extras, key):
    show(page)
    file = file_of(page, "e.docx")
    file.locator(".file-title").click()
    place = file.locator(".chip-panel").bounding_box()
    page.keyboard.press(key)
    expect(file.locator(".chip-panel :focus")).to_have_count(1)
    assert file.locator(".chip-panel").bounding_box() == place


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
def test_the_list_fits_every_width(page, studio, extras, lang):
    put(extras, LONG, b"x" * 1023 * 1024)
    put(extras, "x" * 120 + ".zip")
    studio.app.state.db.set_setting("ui.language", lang)
    for width in (360, 390, 640, 667, 700, 768, 1440):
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
        head = page.locator(".file-list thead").first
        expect(head).to_be_visible(visible=width >= 640)
        if width >= 640:  # the columns stand below their heads
            for column in ("name", "size", "date"):
                cell = file_of(page, LONG).locator(f".file-{column}").bounding_box()
                above = head.locator(f".file-{column}").bounding_box()
                assert abs(cell["x"] - above["x"]) < 1 and abs(cell["width"] - above["width"]) < 1


def test_the_head_of_the_list_keeps_its_colour_under_the_mouse(page, extras):
    colours = "row => [...row.children].map(cell => getComputedStyle(cell).backgroundColor)"
    show(page)
    head = page.locator(".file-list thead tr")
    before = head.evaluate(colours)
    head.locator(".file-type").hover()
    assert head.evaluate(colours) == before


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
    page.wait_for_url("**/gallery?path=Extras&sort=largest&q=doc")
    assert names(page) == ["e.docx"]


def test_a_column_head_sorts_in_place(page, extras):
    (extras / "Ton").mkdir()
    for number in range(30):
        put(extras, f"Ton/{number:02}.zip", b"x" * number)
    show(page)
    page.evaluate("window.same = true")
    sections = page.locator(".folder-section")
    sections.nth(0).locator("summary").click()
    before = scroll_place(page)
    head = sections.nth(1).locator("th.file-size a")
    head.click()
    expect(sections.nth(1).locator("th.file-size")).to_have_attribute("aria-sort", "descending")
    expect(head).to_be_focused()
    expect(sections.nth(0)).not_to_have_attribute("open", "")
    assert sections.nth(1).locator(".managed").first.get_attribute("data-name") == "29.zip"
    assert scroll_place(page) == before and page.evaluate("window.same") is True
    sort = page.locator("[aria-controls=sort-panel]")
    expect(sort).to_contain_text("Largest first")
    page.keyboard.press("Enter")
    expect(sections.nth(1).locator("th.file-size")).to_have_attribute("aria-sort", "ascending")
    expect(head).to_be_focused()
    expect(sort).to_contain_text("Smallest first")
    sort.click()
    expect(page.locator("#sort-panel [aria-current]")).to_have_text("Smallest first")
    page.reload()
    expect(sort).to_contain_text("Smallest first")


def test_a_second_click_on_a_new_column_head_sorts_in_place(page, extras):
    show(page)
    page.evaluate("""() => {
      window.same = true;
      document.addEventListener("htmx:afterSwap", () => setTimeout(() => document.querySelector("th.file-size a").click()),
        { once: true });
    }""")
    page.locator("th.file-size a").click()
    expect(page.locator("th.file-size")).to_have_attribute("aria-sort", "ascending")
    expect(page.locator("th.file-size a")).to_be_focused()
    assert page.evaluate("window.same") is True


def test_a_column_head_sorts_what_the_filter_shows(page, extras):
    show(page)
    page.locator("#gallery-search").fill("doc")  # its answer is still to come
    page.locator(".file-list th.file-type a").click()
    expect(page.locator(".file-list th.file-type")).to_have_attribute("aria-sort", "ascending")
    expect(page.locator(".managed")).to_have_count(1)
    page.wait_for_timeout(400)
    assert names(page) == ["e.docx"] and page.url.endswith("q=doc")


# --- the large view --------------------------------------------------------------------------


def large(page: Page, name: str) -> None:
    """Open the file in the large view."""
    file_of(page, name).locator(".file-title").click()
    expect(page.locator("#lightbox")).to_be_visible()
    expect(page.locator(".details-name-text")).to_have_text(name)


def sound(page: Page) -> dict:
    return page.locator(".lightbox-audio").evaluate("""audio => ({
        src: audio.getAttribute("src"), paused: audio.paused, loads: audio.networkState === audio.NETWORK_LOADING})""")


def play(page: Page) -> None:
    """Space plays the sound shown, which has the focus."""
    page.wait_for_function("document.querySelector('.lightbox-audio').readyState >= 1")
    expect(page.locator(".lightbox-audio")).to_be_focused()
    page.keyboard.press("Space")
    page.wait_for_function("document.querySelector('.lightbox-audio').currentTime > 0")


def test_audio_plays_and_stops_with_the_next_file(page, extras):
    make_sound(extras / "bb.wav")
    show(page)
    large(page, "b.wav")
    expect(page.locator(".lightbox-count")).to_have_text("2 / 4")  # a.png, b.wav, bb.wav and c.txt
    play(page)
    page.keyboard.press("ArrowRight")
    expect(page.locator(".details-name-text")).to_have_text("bb.wav")
    assert sound(page)["src"] == "/files/Film/Extras/bb.wav" and sound(page)["paused"]
    stopped = {"src": None, "paused": True, "loads": False}
    play(page)
    page.keyboard.press("ArrowRight")
    expect(page.locator(".lightbox-text")).to_be_focused()
    expect(page.locator(".lightbox-audio")).to_be_hidden()
    assert sound(page) == stopped
    page.keyboard.press("ArrowLeft")
    play(page)
    page.keyboard.press("Escape")
    expect(page.locator("#lightbox")).to_be_hidden()
    page.wait_for_function("!document.querySelector('.lightbox-audio').hasAttribute('src')")  # on the close event
    assert sound(page) == stopped


def test_unplayable_audio_says_so(page, extras):
    make_sound(extras / "b.aiff")  # only Safari plays it
    show(page)
    large(page, "b.aiff")
    note = page.locator(".lightbox-note")
    expect(note).to_have_text(UNPLAYABLE)
    expect(page.locator(".lightbox-audio")).to_be_hidden()
    expect(page.locator(".lightbox-close")).to_be_focused()
    page.keyboard.press("ArrowRight")
    expect(page.locator(".lightbox-audio")).to_be_visible()
    expect(note).to_be_hidden()


UNPLAYABLE = "This browser does not play the file. Download it."
NO_CONNECTION = "Request failed: no connection to the server."


def test_audio_that_is_gone_shows_the_answer_of_the_server(page, extras, problems):
    show(page)
    (extras / "b.wav").unlink()
    file_of(page, "b.wav").locator(".file-title").click()
    expect(page.locator(".lightbox-note")).to_have_text("Request failed: the server answered with error 404.")
    expect(page.locator(".lightbox-audio")).to_be_hidden()
    problems.clear()  # the browser logs the 404


def test_audio_without_a_server_names_the_connection(page, extras, problems):
    show(page)
    page.route("**/*", lambda route: route.abort())
    file_of(page, "b.wav").locator(".file-title").click()
    expect(page.locator(".lightbox-note")).to_have_text(NO_CONNECTION)
    problems.clear()  # the browser logs the failed requests


def test_an_empty_audio_file_is_unplayable(page, extras, problems):
    put(extras, "b.wav", b"")
    show(page)
    large(page, "b.wav")
    expect(page.locator(".lightbox-note")).to_have_text(UNPLAYABLE)
    problems.clear()  # the browser logs the 416


def test_a_connection_lost_while_listening_keeps_the_player(page, extras, problems):
    show(page)
    large(page, "b.wav")
    play(page)
    place = page.locator(".lightbox-audio").evaluate("""audio => {
        Object.defineProperty(audio, "error", {configurable: true, value: {code: MediaError.MEDIA_ERR_NETWORK}});
        audio.addEventListener("emptied", () => delete audio.error, {once: true});
        audio.dispatchEvent(new Event("error"));
        return audio.currentTime;
    }""")
    expect(page.locator(".lightbox-note")).to_have_text(NO_CONNECTION)
    expect(page.locator(".lightbox-audio")).to_be_visible()
    assert place > 0 and page.locator(".lightbox-audio").evaluate("audio => audio.currentTime") == place
    assert sound(page)["src"] == "/files/Film/Extras/b.wav" and sound(page)["paused"]
    page.keyboard.press("Space")
    page.wait_for_function("place => document.querySelector('.lightbox-audio').currentTime > place", arg=place)
    expect(page.locator(".lightbox-note")).to_be_hidden()
    assert page.locator(".lightbox-audio").evaluate("audio => audio.currentTime") < place + 1
    problems.clear()  # the server refuses the HEAD request that asks for it


def test_a_late_reason_does_not_stand_below_the_next_file(page, extras):
    make_sound(extras / "b.aiff")
    held = []

    def hold(route):
        if route.request.headers.get("range") == "bytes=0-0":
            held.append(route)
        else:
            route.continue_()

    page.route("**/b.aiff", hold)
    show(page)
    large(page, "b.aiff")
    expect(page.locator(".lightbox-audio")).to_be_hidden()
    page.keyboard.press("ArrowRight")
    expect(page.locator(".details-name-text")).to_have_text("b.wav")
    with page.expect_response("**/b.aiff"):
        held[0].continue_()
    page.wait_for_timeout(100)
    expect(page.locator(".lightbox-note")).to_be_hidden()


def test_a_damaged_clip_has_its_details_and_says_why(page, extras, problems):
    put(extras, "b.mp4")
    show(page)
    large(page, "b.mp4")
    expect(page.locator(".lightbox-details")).to_contain_text("MP4 · 36 B")
    expect(page.locator(".lightbox-note")).to_have_text(UNPLAYABLE)
    expect(page.locator(".lightbox-image")).to_be_hidden()
    expect(page.get_by_role("button", name="Rename")).to_be_visible()
    page.goto("about:blank")  # ends the requests for the missing thumbnail, each of which the browser logs
    problems.clear()


def rename_to(page: Page, name: str) -> None:
    page.get_by_role("button", name="Rename").click()
    page.locator(".rename-inline [name=new_name]").fill(name)
    page.keyboard.press("Enter")
    expect(page.locator(".details-name-text")).to_contain_text(name)


def test_a_rename_keeps_what_plays(page, extras, studio):
    shutil.copyfile(studio.project / "Shots" / "S01.mp4", extras / "a.mp4")
    show(page)
    large(page, "b.wav")
    play(page)
    page.locator(".lightbox-audio").evaluate("audio => { audio.playbackRate = 0.5; audio.currentTime = 2; }")
    page.wait_for_function("document.querySelector('.lightbox-audio').currentTime > 2")
    rename_to(page, "Ton")
    page.wait_for_function("document.querySelector('.lightbox-audio').currentTime > 2.1")
    assert sound(page)["src"] == "/files/Film/Extras/Ton.wav" and not sound(page)["paused"]
    assert page.locator(".lightbox-audio").evaluate("audio => audio.playbackRate") == 0.5
    page.keyboard.press("Escape")
    large(page, "a.mp4")
    page.wait_for_function("document.querySelector('.lightbox-video').readyState >= 2")
    page.keyboard.press(".")
    page.keyboard.press(".")
    page.wait_for_function("document.querySelector('.lightbox-video').currentTime > 0.08")
    place = page.locator(".lightbox-video").evaluate("video => video.currentTime")
    rename_to(page, "Clip")
    page.wait_for_function("document.querySelector('.lightbox-video').readyState >= 2")
    after = page.locator(".lightbox-video").evaluate("video => [video.currentTime, video.paused, video.src]")
    assert abs(after[0] - place) < 0.01 and after[1] and after[2].endswith("/files/Film/Extras/Clip.mp4")


def test_a_rename_leaves_the_text_where_it_is(page, extras):
    (extras / "c.txt").write_bytes(b"Line\n" * 5000)
    asked = []
    page.on("request", lambda request: "/text?" in request.url and asked.append(request.url))
    show(page)
    large(page, "c.txt")
    text = page.locator(".lightbox-text")
    expect(text).to_contain_text("Line")
    text.evaluate("text => { text.scrollTop = 500; }")
    rename_to(page, "Notes")
    page.wait_for_timeout(100)
    assert text.evaluate("text => text.scrollTop") == 500 and len(asked) == 1
    assert text.get_attribute("aria-label") == "Notes.txt"


def test_a_rename_keeps_the_zoom_of_an_image(page, extras):
    make_image(extras / "a.png", size=(4000, 3000))
    show(page)
    large(page, "a.png")
    page.locator(".lightbox-fit.can-zoom img").click()
    expect(page.locator(".lightbox-fit")).to_have_class(re.compile("is-actual"))
    with page.expect_response("**/files/Film/Extras/Hafen.png"):
        rename_to(page, "Hafen")
    page.wait_for_timeout(200)
    expect(page.locator(".lightbox-fit")).to_have_class(re.compile("is-actual"))
    expect(page.locator(".lightbox-image")).to_have_attribute("alt", "Hafen.png")


def test_text_is_never_html(page, extras):
    text = ('<img src="x" onerror="window.ran = true"><script>window.ran = true</script>\n<b>Çekim</b> &amp; '
            + "x" * 3000)
    (extras / "c.txt").write_text(text, "utf-8")
    show(page)
    large(page, "c.txt")
    shown = page.locator(".lightbox-text")
    expect(shown).to_have_text(text, use_inner_text=False)
    assert shown.evaluate("text => [text.textContent, text.childElementCount]") == [text, 0]
    assert page.evaluate("window.ran") is None
    assert shown.evaluate("text => text.scrollWidth <= text.clientWidth")
    expect(page.locator(".lightbox-note")).to_be_hidden()


def test_a_long_text_is_shortened_and_an_empty_one_named(page, extras):
    (extras / "c.txt").write_bytes(b"Line\n" * 50_000)
    (extras / "cc.txt").write_bytes(b"")
    show(page)
    large(page, "c.txt")
    text, note = page.locator(".lightbox-text"), page.locator(".lightbox-note")
    expect(note).to_have_text("Only the first 200 KB are shown.")
    expect(note).to_be_in_viewport(ratio=1)
    assert text.evaluate("text => text.textContent.length") == 200 * 1024
    page.keyboard.press("PageDown")
    page.wait_for_function("document.querySelector('.lightbox-text').scrollTop > 0")
    page.keyboard.press("ArrowRight")
    expect(note).to_have_text("The file is empty.")
    expect(text).to_be_hidden()
    page.keyboard.press("ArrowLeft")
    expect(text).to_contain_text("Line")
    assert text.evaluate("text => text.scrollTop") == 0


def test_a_late_text_does_not_replace_the_next_one(page, extras):
    put(extras, "cc.txt", b"the second")
    held = []
    first = re.compile(r"/text\?path=Extras/c\.txt$")
    page.route(first, held.append)
    show(page)
    large(page, "c.txt")
    page.keyboard.press("ArrowRight")
    expect(page.locator(".lightbox-text")).to_have_text("the second")
    with page.expect_response(first):
        held[0].continue_()
    page.wait_for_timeout(100)
    expect(page.locator(".lightbox-text")).to_have_text("the second")


def test_a_text_that_cannot_be_read_says_why(page, extras, problems):
    show(page)
    page.route(re.compile(r"/text\?"), lambda route: route.fulfill(status=500, body="{}"))
    large(page, "c.txt")
    expect(page.locator(".lightbox-note")).to_have_text("Request failed: the server answered with error 500.")
    problems.clear()  # the browser logs the 500


def test_a_login_page_in_place_of_the_text_is_named(page, extras):
    """A proxy with its own login answers with status 200."""
    show(page)
    page.route(re.compile(r"/text\?"), lambda route: route.fulfill(body="<html>Login</html>", content_type="text/html"))
    large(page, "c.txt")
    expect(page.locator(".lightbox-note")).to_have_text("The text could not be loaded.")
    expect(page.locator(".lightbox-text")).to_be_hidden()


def test_a_text_is_renamed_in_the_large_view(page, extras):
    show(page)
    large(page, "c.txt")
    page.get_by_role("button", name="Rename").click()
    page.locator(".rename-inline [name=new_name]").fill("Çekim 1")
    page.keyboard.press("Enter")
    expect(page.locator(".details-name-text")).to_have_text("Çekim 1.txt")
    expect(page.locator(".lightbox-text")).to_contain_text("0123456789")
    page.keyboard.press("ArrowLeft")
    page.keyboard.press("ArrowRight")
    expect(page.locator(".details-name-text")).to_have_text("Çekim 1.txt")
    expect(page.locator(".lightbox-text")).to_contain_text("0123456789")
    page.keyboard.press("Escape")
    expect(file_of(page, "Çekim 1.txt").locator(".file-link")).to_be_focused()


@pytest.mark.parametrize("view", ["list", "tiles"])
def test_delete_in_the_large_view_removes_the_row_and_undo_brings_it_back(page, extras, view):
    show(page, view)
    large(page, "b.wav")
    play(page)
    page.locator(".lightbox-delete").click()
    expect(page.locator(".details-name-text")).to_have_text("c.txt")
    assert sound(page)["paused"] and sound(page)["src"] is None
    expect(file_of(page, "b.wav")).to_have_count(0)
    expect(page.locator(".lightbox-count")).to_have_text("2 / 2")
    page.locator(".toast").get_by_role("button", name="Undo").click()
    expect(file_of(page, "b.wav")).to_have_count(1)
    expect(page.locator(".lightbox-count")).to_have_text("3 / 3")
    assert "b.wav" in listing(extras)


@pytest.mark.parametrize("lang", ["de", "tr"])
def test_sound_and_text_fit_the_large_view(page, studio, extras, lang):
    studio.app.state.db.set_setting("ui.language", lang)
    long = LONG.removesuffix(".docx")
    make_sound(extras / f"{long}.wav")
    put(extras, f"{long}.txt", "\n".join(f"{number} {'Sahne ' * 40}" for number in range(300)).encode())
    for width in (360, 390, 768, 1440):
        page.set_viewport_size({"width": width, "height": 800})
        show(page)
        for name, shown in ((f"{long}.wav", ".lightbox-audio"), (f"{long}.txt", ".lightbox-text")):
            large(page, name)
            media = page.locator(shown).bounding_box()
            assert media["x"] >= 0 and media["x"] + media["width"] <= width and media["width"] >= 280
            for arrow in page.locator(".lightbox-step").all():
                box = arrow.bounding_box()
                beside = box["x"] + box["width"] <= media["x"] or box["x"] >= media["x"] + media["width"]
                assert beside or box["y"] >= media["y"] + media["height"] or box["y"] + box["height"] <= media["y"]
                expect(arrow).to_be_in_viewport(ratio=1)
            assert page.locator("#lightbox").evaluate("dialog => dialog.scrollWidth <= dialog.clientWidth")
            page.keyboard.press("Escape")
