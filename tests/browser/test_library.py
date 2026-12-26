"""Library of the Generate page: Selected follows the references of the card, Recent the jobs that end."""

import re
from types import SimpleNamespace

import pytest
from playwright.sync_api import Page, expect

from ..test_gallery import make_image
from ..test_generate_web import make_job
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


def test_without_the_share_no_reference_counts_as_missing(page, studio, problems):
    open_with_draft(page, draft(A))
    base = studio.project.parent
    base.rename(base.with_name("elsewhere"))
    page.locator('[data-action="clear-draft"]').click()
    with page.expect_response(lambda answer: answer.url.endswith(f"/thumbs/Film/{A}")) as asked:
        page.locator("#toasts button", has_text="Undo").click()
    assert asked.value.status == 503
    with page.expect_response(lambda answer: answer.url.endswith("?again")) as asked:
        page.locator(".ref-tile img").evaluate("image => { image.src += '?again'; }")  # the picture fails too
    assert asked.value.status == 503
    page.wait_for_load_state("networkidle")
    expect(page.locator(".ref-tile")).to_have_count(1)
    expect(page.locator(".ref-tile.is-missing")).to_have_count(0)
    base.with_name("elsewhere").rename(base)
    problems.clear()  # the browser logs the 503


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


# --- the end of a job -------------------------------------------------------------------


def test_recent_shows_the_image_of_a_job_that_ended(page, studio):
    open_with_draft(page, draft())
    choose_view(page, "Recent")
    expect(page.locator(".library .tile")).to_have_count(3)
    count = page.locator(".topbar .inbox-count")
    expect(count).to_be_hidden()
    studio.reapi.hold = studio.kie.hold = True
    page.locator("#prompt").press("Control+Enter")
    expect(page.locator("#last-job-line")).to_contain_text("Rendering")
    studio.reapi.hold = studio.kie.hold = False
    expect(page.locator("#last-job-line")).to_contain_text("Done")
    expect(page.locator(".library .tile")).to_have_count(4, timeout=1500)
    expect(count).to_have_text("1")
    expect(count).to_be_visible()


def test_recent_follows_an_older_job_too(page, studio):
    page.context.clock.install()
    older = make_job(studio)
    studio.app.state.clock.advance(seconds=1)
    newest = make_job(studio)
    open_with_draft(page, draft())
    choose_view(page, "Recent")
    page.locator("#library-search").fill("Inbox")
    tiles = page.locator(".library .tile")
    expect(tiles).to_have_count(0)
    studio.app.state.jobs.run_job(newest)
    expect(tiles).to_have_count(1)
    studio.app.state.jobs.run_job(older)
    page.context.clock.fast_forward(5000)  # the next round of finished.js
    expect(tiles).to_have_count(2)
    expect(page.locator("#library-search")).to_have_value("Inbox")
    expect(page.locator("#library-search")).to_be_focused()


def test_references_are_not_loaded_again_when_a_job_ends(page, studio):
    job_id = make_job(studio)
    open_with_draft(page, draft())
    seen = library_requests(page)
    studio.app.state.jobs.run_job(job_id)
    expect(page.locator(".topbar .inbox-count")).to_be_visible()
    page.wait_for_timeout(300)
    assert seen == []


@pytest.fixture
def many(studio):
    """Two pages in Recent, 50 images and the last 10 of the 60 that it holds."""
    for number in range(60):
        make_image(studio.project / "Images" / f"n{number}.png", size=(16, 9))


@pytest.fixture
def held(page):
    """The requests for the library wait from start() to go()."""
    waiting = []
    return SimpleNamespace(
        start=lambda: page.route(re.compile(r"/library\?"), waiting.append),
        go=lambda: [route.continue_() for route in waiting], count=lambda: len(waiting))


def end_a_job(page: Page, studio, job_id: str) -> None:
    studio.app.state.jobs.run_job(job_id)
    expect(page.locator(".topbar .inbox-count")).to_have_text("1")


def test_a_page_on_its_way_comes_although_a_job_ends(page, studio, many, held):
    job_id = make_job(studio)
    open_with_draft(page, draft())
    choose_view(page, "Recent")
    expect(page.locator(".library .tile")).to_have_count(50)
    held.start()
    page.locator(".library button[data-page='2']").first.click()
    end_a_job(page, studio, job_id)
    page.wait_for_timeout(100)
    assert held.count() == 2
    held.go()
    expect(page.locator(".library")).to_have_attribute("data-page", "2")
    expect(page.locator(".library .tile")).to_have_count(10)


def test_a_search_on_its_way_starts_at_its_first_page_although_a_job_ends(page, studio, many, held):
    job_id = make_job(studio)
    open_with_draft(page, draft())
    choose_view(page, "Recent")
    page.locator(".library button[data-page='2']").first.click()
    expect(page.locator(".library .tile")).to_have_count(10)
    held.start()
    page.locator("#library-search").fill("n")
    end_a_job(page, studio, job_id)
    page.wait_for_timeout(100)
    held.go()
    expect(page.locator(".library .tile")).to_have_count(50)
    expect(page.locator(".library")).to_have_attribute("data-page", "1")
