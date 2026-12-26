"""The Inbox: folder in the head of a job, file name and Save at each image, the same two in the large view."""

import json
import re
import shutil
import threading
import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest
from playwright.sync_api import Page, expect

from visuai_atelier.inbox import get_result
from visuai_atelier.web import inbox as inbox_routes

from ..test_inbox import JOB, OTHER_JOB, add_result
from .test_pages import rename, toast

pytestmark = pytest.mark.browser

LAST_NAME = "ui.last_name.Film"


@pytest.fixture
def film(studio) -> SimpleNamespace:
    """Three images of one job in the inbox, References/boat_v1.png saved last."""
    for number in (1, 2, 3):
        add_result(studio.app.state.db, studio.project, number)
    shutil.copyfile(studio.project / "References" / "a.png", studio.project / "References" / "boat_v1.png")
    studio.app.state.db.set_setting(LAST_NAME, "boat_v1.png")
    return studio


def name_of(page: Page, result: str):
    return page.locator(f".tile[data-result={result}] [name=filename]")


def save(page: Page, result: str) -> None:
    page.locator(f".tile[data-result={result}]").get_by_role("button", name="Save").click()


def folder(page: Page):
    return page.locator(".inbox-folder input").first


def files(film, path: str = "References") -> list[str]:
    return sorted(entry.name for entry in (film.project / path).iterdir() if len(entry.stem) > 1)


@pytest.fixture
def held(monkeypatch) -> Callable[..., threading.Event]:
    """Holds back a function of web/inbox.py for the calls that `when` accepts, until the returned event is set."""
    events = []

    def hold(function: str, when: Callable[..., bool] = lambda *args: True) -> threading.Event:
        event, original = threading.Event(), getattr(inbox_routes, function)
        events.append(event)

        def late(*args):
            if when(*args):
                event.wait(5)
            return original(*args)

        monkeypatch.setattr(inbox_routes, function, late)
        return event

    yield hold
    for event in events:
        event.set()


def test_save_by_enter_and_by_button_numbers_the_images_without_gaps(page, film):
    page.goto("/projects/Film/inbox")
    for result in ("r1", "r2", "r3"):
        expect(name_of(page, result)).to_have_value("boat_v2")
    name_of(page, "r2").press("Enter")
    expect(toast(page, "Saved as References/boat_v2.png.")).to_be_visible()
    expect(page.locator(".tile")).to_have_count(2)
    for result in ("r1", "r3"):
        expect(name_of(page, result)).to_have_value("boat_v3")
    save(page, "r1")
    expect(name_of(page, "r3")).to_have_value("boat_v4")
    save(page, "r3")
    expect(page.locator(".inbox-empty")).to_be_visible()
    expect(page.locator(".inbox-group")).to_have_count(0)
    assert files(film) == ["boat_v1.png", "boat_v2.png", "boat_v3.png", "boat_v4.png"]


def test_quick_saves_get_different_names(page, film, held):
    first = held("save_result", lambda settings, db, result_id, *_: result_id == "r1")
    page.goto("/projects/Film/inbox")
    for result in ("r1", "r2", "r3"):
        save(page, result)
        expect(page.locator(f".tile[data-result={result}] button[type=submit]").first).to_be_disabled()
    first.set()
    expect(page.locator(".inbox-empty")).to_be_visible()
    assert files(film) == ["boat_v1.png", "boat_v2.png", "boat_v3.png", "boat_v4.png"]
    expect(page.locator(".toast.is-error")).to_have_count(0)


def test_a_quick_save_keeps_the_name_that_was_shown(page, film, held):
    first = held("save_result", lambda settings, db, result_id, *_: result_id == "r1")
    page.goto("/projects/Film/inbox")
    name_of(page, "r1").fill("pier_v7")
    save(page, "r1")
    save(page, "r2")
    first.set()
    expect(toast(page, "Saved as References/boat_v2.png.")).to_be_visible()
    assert files(film) == ["boat_v1.png", "boat_v2.png", "pier_v7.png"]
    expect(name_of(page, "r3")).to_have_value("boat_v3")


def test_waiting_saves_all_keep_the_name_that_was_shown(page, film, held):
    first = held("save_result", lambda settings, db, result_id, *_: result_id == "r1")
    page.goto("/projects/Film/inbox")
    name_of(page, "r1").fill("pier_v7")
    for result in ("r1", "r2", "r3"):
        save(page, result)
    first.set()
    expect(page.locator(".inbox-empty")).to_be_visible()
    assert files(film) == ["boat_v1.png", "boat_v2.png", "boat_v3.png", "pier_v7.png"]


def test_a_name_cannot_change_while_its_save_waits_or_runs(page, film, held, problems):
    first = held("save_result", lambda settings, db, result_id, *_: result_id == "r1")
    page.goto("/projects/Film/inbox")
    save(page, "r1")
    save(page, "r2")
    for result in ("r1", "r2"):
        expect(name_of(page, result)).not_to_be_editable()
    expect(name_of(page, "r3")).to_be_editable()
    shutil.copyfile(film.project / "References" / "a.png", film.project / "References" / "boat_v2.png")
    first.set()
    expect(toast(page, "This name already exists in the folder.")).to_be_visible()
    expect(name_of(page, "r1")).to_be_editable()
    expect(page.locator(".tile[data-result=r2]")).to_have_count(0)
    problems.clear()  # the browser logs the refusal


def test_a_folder_chosen_after_the_click_on_save_counts_for_the_other_images(page, film, held):
    first = held("save_result", lambda settings, db, result_id, *_: result_id == "r1")
    page.goto("/projects/Film/inbox")
    save(page, "r1")
    save(page, "r2")
    folder(page).fill("Images")
    expect(name_of(page, "r3")).to_have_value("boat_v1")
    first.set()
    expect(page.locator(".tile")).to_have_count(1)
    assert files(film) == ["boat_v1.png", "boat_v2.png", "boat_v3.png"]
    assert files(film, "Images") == []


def test_an_image_discarded_while_its_save_waits_is_not_saved(page, film, held):
    first = held("save_result", lambda settings, db, result_id, *_: result_id == "r1")
    page.goto("/projects/Film/inbox")
    for result in ("r1", "r2", "r3"):
        save(page, result)
    tile = page.locator(".tile[data-result=r2]")
    tile.hover()
    tile.get_by_role("button", name="Discard").click()
    expect(tile).to_have_count(0)
    first.set()
    expect(page.locator(".inbox-empty")).to_be_visible()
    assert files(film) == ["boat_v1.png", "boat_v2.png", "boat_v3.png"]


def test_an_image_saved_in_another_tab_is_named_as_such(page, film, problems):
    page.goto("/projects/Film/inbox")
    other = page.context.new_page()
    other.goto("/projects/Film/inbox")
    save(other, "r1")
    expect(toast(other, "Saved as References/boat_v2.png.")).to_be_visible()
    save(page, "r1")
    expect(toast(page, "This result has already been saved or discarded.")).to_be_visible()
    problems.clear()  # the browser logs the refusal


def test_a_typed_name_stays_and_an_emptied_one_takes_the_suggestion(page, film):
    page.goto("/projects/Film/inbox")
    name_of(page, "r1").fill("pier")
    save(page, "r2")
    expect(name_of(page, "r3")).to_have_value("boat_v3")
    expect(name_of(page, "r1")).to_have_value("pier")
    name_of(page, "r1").fill("")
    name_of(page, "r3").focus()
    expect(name_of(page, "r1")).to_have_value("boat_v3")
    name_of(page, "r1").fill("pier")
    save(page, "r1")
    expect(toast(page, "Saved as References/pier.png.")).to_be_visible()
    expect(name_of(page, "r3")).to_have_value("pier_v2")


def test_without_a_saved_name_the_field_is_empty(page, film):
    film.app.state.db.set_setting(LAST_NAME, "")
    page.goto("/projects/Film/inbox")
    expect(name_of(page, "r1")).to_have_value("")
    expect(name_of(page, "r1")).to_have_attribute("placeholder", "name_v1")
    save(page, "r1")  # the browser asks for a name
    expect(name_of(page, "r1")).to_be_focused()
    name_of(page, "r1").fill("lake_v1")
    save(page, "r1")
    expect(name_of(page, "r2")).to_have_value("lake_v2")


def test_a_long_name_shows_its_end_until_it_is_edited(page, film):
    film.app.state.db.set_setting(LAST_NAME, "boat_in_the_harbour_before_the_storm_17_Start_v1.png")
    page.goto("/projects/Film/inbox")
    field = name_of(page, "r1")
    hidden = "(input) => [input.scrollLeft, input.scrollWidth - input.clientWidth - input.scrollLeft].map(Math.round)"
    start, end = field.evaluate(hidden)
    assert start > 20 and end == 0
    field.focus()
    field.press("Home")
    assert field.evaluate(hidden)[0] == 0
    field.press("Tab")
    page.wait_for_function("(input) => input.scrollLeft > 20", arg=field.element_handle())
    expect(name_of(page, "r2")).to_have_value("boat_in_the_harbour_before_the_storm_17_Start_v1")


def test_a_taken_name_leads_to_the_next_free_one(page, film, problems):
    shutil.copyfile(film.project / "References" / "a.png", film.project / "References" / "pier_v3.png")
    page.goto("/projects/Film/inbox")
    name_of(page, "r1").fill("pier_v3")
    save(page, "r1")
    expect(toast(page, "This name already exists in the folder.")).to_be_visible()
    expect(name_of(page, "r1")).to_have_value("pier_v4")
    expect(name_of(page, "r2")).to_have_value("boat_v2")
    shutil.copyfile(film.project / "References" / "a.png", film.project / "References" / "boat_v2.png")
    save(page, "r2")  # taken since the page was loaded
    expect(name_of(page, "r2")).to_have_value("boat_v3")
    expect(name_of(page, "r3")).to_have_value("boat_v3")
    expect(name_of(page, "r1")).to_have_value("pier_v4")
    expect(page.locator(".tile")).to_have_count(3)
    save(page, "r1")
    expect(toast(page, "Saved as References/pier_v4.png.")).to_be_visible()
    problems.clear()  # the browser logs the two refusals


def test_another_error_leaves_name_and_image(page, film, monkeypatch, problems):
    def refused(*_):
        raise PermissionError(13, "Permission denied")

    page.goto("/projects/Film/inbox")
    name_of(page, "r1").fill("a:b")
    save(page, "r1")
    expect(toast(page, "This file name is not allowed: no")).to_be_visible()
    expect(name_of(page, "r1")).to_have_value("a:b")
    monkeypatch.setattr(inbox_routes, "save_result", refused)
    name_of(page, "r1").fill("pier_v1")
    save(page, "r1")
    expect(toast(page, "The file system refused the change")).to_be_visible()
    expect(name_of(page, "r1")).to_have_value("pier_v1")
    expect(page.locator(".tile")).to_have_count(3)
    expect(page.locator(".tile[data-result=r1] button[type=submit]").first).to_be_enabled()
    problems.clear()


def test_save_and_discard_without_the_share_name_the_reason(page, film, problems):
    page.goto("/projects/Film/inbox")
    base = film.app.state.settings.base_dir
    base.rename(base.with_name("away"))
    base.mkdir()  # the empty mount point
    save(page, "r1")
    expect(toast(page, "The folder with the projects cannot be reached.")).to_have_count(1)
    page.locator(".tile[data-result=r2]").get_by_role("button", name="Discard").click()
    expect(toast(page, "The folder with the projects cannot be reached.")).to_have_count(2)
    expect(page.locator(".toast")).to_have_count(2)
    base.rmdir()
    base.with_name("away").rename(base)
    save(page, "r1")
    expect(toast(page, "Saved as References/boat_v2.png.")).to_be_visible()
    expect(page.locator(".tile")).to_have_count(2)
    problems.clear()  # the browser logs the refusals


def test_an_error_of_the_app_is_shown_as_text(page, film, monkeypatch, problems):
    def broken(*_):
        raise RuntimeError("broken")

    monkeypatch.setattr(inbox_routes, "save_result", broken)
    page.goto("/projects/Film/inbox")
    save(page, "r1")
    expect(toast(page, "That did not work. The reason is in the server log.")).to_be_visible()
    expect(page.locator("#toasts")).to_have_text("That did not work. The reason is in the server log.")
    problems.clear()  # the browser logs the 500


def test_an_image_gone_from_the_share_is_marked_and_leaves_on_save(page, film, problems):
    (film.project / "Inbox" / f"{JOB[:8]}_1.png").unlink()
    page.goto("/projects/Film/inbox")
    tile = page.locator(".tile[data-result=r1]")
    expect(tile.get_by_text("missing")).to_be_visible()
    expect(tile.locator("img")).to_be_hidden()
    expect(page.locator(".tile.is-gone")).to_have_count(1)
    expect(name_of(page, "r1")).to_have_value("boat_v2")
    save(page, "r1")
    expect(toast(page, "This file is no longer in the inbox. The entry has been removed.")).to_have_count(1)
    expect(page.locator(".toast")).to_have_count(1)
    expect(page.locator(".tile")).to_have_count(2)
    expect(page.locator(".inbox-count").first).to_have_text("2")
    expect(name_of(page, "r2")).to_have_value("boat_v2")
    problems.clear()  # the browser logs the missing image and the refusal


def test_an_image_without_a_thumbnail_is_not_marked(page, film, problems):
    (film.project / "Inbox" / f"{JOB[:8]}_1.png").write_bytes(b"not readable")
    with page.expect_response(lambda answer: "/files/" in answer.url) as asked:
        page.goto("/projects/Film/inbox")
    assert asked.value.status == 206 and asked.value.request.headers["range"] == "bytes=0-0"
    page.wait_for_load_state("networkidle")
    expect(page.locator(".tile.is-gone")).to_have_count(0)
    problems.clear()  # the browser logs the refused thumbnail


def test_an_image_that_is_not_there_yet_is_not_marked(page, film):
    for number in range(4, 40):
        add_result(film.app.state.db, film.project, number)
    page.route("**/thumbs/**", lambda route: None)  # no answer; Chrome does not even ask for those further down
    page.goto("/projects/Film/inbox")
    page.wait_for_timeout(300)
    assert page.locator(".tile img").evaluate_all("images => images.every(image => !image.naturalWidth)")
    expect(page.locator(".tile.is-gone")).to_have_count(0)


def test_a_folder_counts_for_all_images_of_its_job_only(page, film):
    add_result(film.app.state.db, film.project, 1, job=OTHER_JOB, created="2026-12-16T10:00:00+00:00")
    asked = []
    page.goto("/projects/Film/inbox")
    page.on("request", lambda request: asked.append(request.url) if "/suggest" in request.url else None)
    folder(page).click()
    page.get_by_role("option", name="Images").click()
    for result in ("r1", "r2", "r3"):
        expect(name_of(page, result)).to_have_value("boat_v1")
    expect(name_of(page, "f0e1-r1")).to_have_value("boat_v2")
    assert len(asked) == 2  # one per folder, not per image
    save(page, "r1")
    expect(toast(page, "Saved as Images/boat_v1.png.")).to_be_visible()
    expect(name_of(page, "r2")).to_have_value("boat_v2")
    folder(page).fill("Images/Night")
    expect(name_of(page, "r2")).to_have_value("boat_v1")
    save(page, "r2")
    expect(toast(page, "Saved as Images/Night/boat_v1.png.")).to_be_visible()


def test_a_late_answer_for_an_earlier_folder_changes_nothing(page, film, held):
    shutil.copytree(film.project / "References", film.project / "Images", dirs_exist_ok=True)
    late = held("suggest_name", lambda db, project, target, *_: target == "Images")
    page.goto("/projects/Film/inbox")
    with page.expect_request(re.compile("target=Images&")):
        folder(page).fill("Images")
    name_of(page, "r1").fill("typed meanwhile")
    folder(page).fill("Shots")
    expect(name_of(page, "r2")).to_have_value("boat_v1")
    with page.expect_response(re.compile("target=Images&")):
        late.set()
    page.wait_for_timeout(100)
    expect(name_of(page, "r2")).to_have_value("boat_v1")
    expect(name_of(page, "r1")).to_have_value("typed meanwhile")


def test_a_save_right_after_a_change_of_the_folder_takes_its_next_name(page, film):
    page.goto("/projects/Film/inbox")
    folder(page).fill("Images")
    save(page, "r2")
    expect(toast(page, "Saved as Images/boat_v1.png.")).to_be_visible()


def test_an_empty_folder_is_not_sent(page, film):
    page.goto("/projects/Film/inbox")
    folder(page).fill("")
    save(page, "r2")
    expect(folder(page)).to_be_focused()
    expect(page.locator(".toast")).to_have_count(0)
    expect(name_of(page, "r2")).to_have_value("boat_v2")


def test_clips_and_images_get_their_own_folder_and_ending(page, film, vp9_clip):
    add_result(film.app.state.db, film.project, 1, job=OTHER_JOB, created="2026-12-16T10:00:00+00:00")
    clip = f"Inbox/{OTHER_JOB[:8]}_1.mp4"
    shutil.copyfile(vp9_clip, film.project / clip)
    with film.app.state.db.connect() as conn:
        conn.execute("UPDATE results SET inbox_path = ? WHERE id = 'f0e1-r1'", (clip,))
    page.goto("/projects/Film/inbox")
    expect(folder(page)).to_have_value("References")
    expect(page.locator(".inbox-folder input").nth(1)).to_have_value("Shots")
    expect(name_of(page, "f0e1-r1")).to_have_value("boat_v1")
    save(page, "f0e1-r1")
    expect(toast(page, "Saved as Shots/boat_v1.mp4.")).to_be_visible()
    expect(name_of(page, "r1")).to_have_value("boat_v2")


def test_undo_of_a_discard_after_a_save_shows_the_next_name(page, film):
    page.goto("/projects/Film/inbox")
    tile = page.locator(".tile[data-result=r1]")
    tile.hover()
    tile.get_by_role("button", name="Discard").click()
    save(page, "r2")
    expect(page.locator(".tile")).to_have_count(1)
    toast(page, "Discarded").get_by_role("button", name="Undo").click()
    expect(page.locator(".tile")).to_have_count(2)
    expect(name_of(page, "r1")).to_have_value("boat_v3")


@pytest.mark.parametrize("where", ["tile", "large view"])
def test_a_double_click_on_save_saves_one_image(page, film, where):
    page.goto("/projects/Film/inbox")
    scope = page.locator(".tile[data-result=r1]")
    if where == "large view":
        scope.locator("a[data-lightbox]").click()
        scope = page.locator(".keep-form")
    box = scope.get_by_role("button", name="Save").bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.click(x, y)
    expect(page.locator(".tile")).to_have_count(2)
    if where == "large view":
        expect(page.locator(".details-name-text")).to_have_text(re.compile("_2.png"))
    page.mouse.move(x, y)
    page.mouse.down(click_count=2)
    page.mouse.up(click_count=2)
    page.wait_for_timeout(500)
    assert files(film) == ["boat_v1.png", "boat_v2.png"]


def test_the_number_in_the_navigation_follows(page, film):
    page.goto("/projects/Film/inbox")
    badge = page.locator(".inbox-count").first
    expect(badge).to_have_text("3")
    save(page, "r1")
    expect(badge).to_have_text("2")
    save(page, "r2")
    expect(name_of(page, "r3")).to_have_value("boat_v4")
    save(page, "r3")
    expect(badge).to_be_hidden()


@pytest.mark.parametrize("how", ["tile", "selection"])
def test_folder_and_typed_name_come_back_with_the_last_image_of_a_job(page, film, how):
    page.goto("/projects/Film/inbox")
    folder(page).fill("Images")
    name_of(page, "r1").fill("pier_v5")
    if how == "tile":
        for result in ("r2", "r3", "r1"):
            tile = page.locator(f".tile[data-result={result}]")
            tile.hover()
            tile.get_by_role("button", name="Discard").click()
            expect(tile).to_have_count(0)
        toast(page, "Discarded").last.get_by_role("button", name="Undo").click()
    else:
        for box in page.locator(".tile [name=ids]").all():
            box.check(force=True)
        page.locator("#discard-form").get_by_role("button", name="Discard").click()
        page.locator(".notice").get_by_role("button", name="Undo").click()
    expect(name_of(page, "r1")).to_have_value("pier_v5")
    expect(folder(page)).to_have_value("Images")


def test_back_does_not_bring_a_saved_image_back(page, film):
    page.goto("/projects/Film/inbox")
    save(page, "r1")
    expect(name_of(page, "r2")).to_have_value("boat_v3")
    page.get_by_role("link", name="Open job").click()
    page.wait_for_url("**/jobs/**")
    page.go_back()
    expect(page.locator(".tile")).to_have_count(2)
    expect(page.locator(".inbox-count").first).to_have_text("2")


def test_folder_and_typed_names_stay_after_undo_and_back(page, film):
    page.goto("/projects/Film/inbox")
    folder(page).fill("Images")
    expect(name_of(page, "r1")).to_have_value("boat_v1")
    name_of(page, "r2").fill("pier_v1")
    tile = page.locator(".tile[data-result=r1]")
    tile.hover()
    tile.get_by_role("button", name="Discard").click()
    toast(page, "Discarded").get_by_role("button", name="Undo").click()
    for _ in range(2):
        expect(page.locator(".tile")).to_have_count(3)
        expect(folder(page)).to_have_value("Images")
        expect(name_of(page, "r1")).to_have_value("boat_v1")
        expect(name_of(page, "r2")).to_have_value("pier_v1")
        page.get_by_role("link", name="Open job").first.click()
        page.wait_for_url("**/jobs/**")
        page.go_back()


def test_folder_and_typed_names_stay_after_the_project_was_renamed(page, film):
    page.goto("/projects/Film/inbox")
    folder(page).fill("Images")
    name_of(page, "r2").fill("pier_v1")
    rename(page, "Film", "Kinö #1")
    page.reload()
    expect(folder(page)).to_have_value("Images")
    expect(name_of(page, "r2")).to_have_value("pier_v1")
    name_of(page, "r2").fill("pier_v7")
    page.reload()
    expect(name_of(page, "r2")).to_have_value("pier_v7")  # not the earlier one again
    rename(page, "Kinö #1", "Drama")
    page.reload()
    expect(folder(page)).to_have_value("Images")
    expect(name_of(page, "r2")).to_have_value("pier_v7")


def test_the_large_view_shares_folder_and_name_with_the_tile(page, film):
    page.goto("/projects/Film/inbox")
    folder(page).fill("Images")
    name_of(page, "r1").fill("pier_v1")
    page.locator(".inbox a[data-lightbox]").first.click()
    form = page.locator(".keep-form")
    name, target = form.locator("[name=filename]"), form.locator("[name=target]")
    expect(target).to_have_value("Images")
    expect(name).to_have_value("pier_v1")
    name.fill("pier_v5")
    target.fill("Shots")
    page.locator(".lightbox-step.is-next").click()
    expect(name).to_have_value("boat_v1")
    expect(target).to_have_value("Shots")
    page.locator(".lightbox-step.is-previous").click()
    expect(name).to_have_value("pier_v5")
    form.get_by_role("button", name="Save").click()
    expect(toast(page, "Saved as Shots/pier_v5.png.")).to_be_visible()
    expect(page.locator(".details-name-text")).to_have_text(re.compile("_2.png"))
    expect(name).to_have_value("pier_v6")
    name.press("Enter")
    expect(name).to_have_value("pier_v7")
    form.get_by_role("button", name="Discard").click()
    expect(page.locator("#lightbox")).to_be_hidden()
    expect(page.locator(".inbox-empty")).to_be_visible()
    assert files(film, "Shots") == ["S01.mp4", "pier_v5.png", "pier_v6.png"]


def test_a_save_in_the_large_view_counts_when_the_next_image_is_shown_meanwhile(page, film, held):
    first = held("save_result")
    page.goto("/projects/Film/inbox")
    page.locator(".inbox a[data-lightbox]").first.click()
    page.locator(".keep-form").get_by_role("button", name="Save").click()
    page.keyboard.press("Escape")
    save(page, "r2")
    first.set()
    expect(page.locator(".tile")).to_have_count(1)
    assert files(film) == ["boat_v1.png", "boat_v2.png", "boat_v3.png"]


def test_a_running_save_stays_locked_in_the_large_view(page, film, held):
    first = held("save_result")
    page.goto("/projects/Film/inbox")
    page.locator(".inbox a[data-lightbox]").first.click()
    form, shown = page.locator(".keep-form"), page.locator(".details-name-text")
    form.locator("[name=filename]").fill("pier_v5")
    form.get_by_role("button", name="Save").click()
    page.locator(".lightbox-step.is-next").click()
    expect(shown).to_have_text(re.compile("_2.png"))
    expect(form.get_by_role("button", name="Save")).to_be_enabled()
    page.locator(".lightbox-step.is-previous").click()
    expect(shown).to_have_text(re.compile("_1.png"))
    expect(form.locator("[name=filename]")).not_to_be_editable()
    expect(form.get_by_role("button", name="Save")).to_be_disabled()
    first.set()
    expect(shown).to_have_text(re.compile("_2.png"))
    expect(page.locator(".lightbox-count")).to_have_text("1 / 2")
    expect(form.get_by_role("button", name="Save")).to_be_enabled()
    expect(page.locator(".toast.is-error")).to_have_count(0)


def test_a_click_while_selecting_selects_but_not_on_the_name(page, film):
    page.goto("/projects/Film/inbox")
    first = page.locator(".tile[data-result=r1]")
    first.hover()
    first.locator("[name=ids]").check()
    page.locator(".tile[data-result=r2] .tile-image").click(position={"x": 100, "y": 120})
    expect(page.locator(".selection-count")).to_contain_text("2")
    name_of(page, "r3").click()
    expect(page.locator(".selection-count")).to_contain_text("2")


def select(page: Page, *results: str) -> None:
    for result in results:
        page.locator(f".tile[data-result={result}] [name=ids]").check(force=True)


def test_the_selected_images_are_saved_with_numbers_without_gaps(page, film):
    page.goto("/projects/Film/inbox")
    select(page, "r3", "r1", "r2")
    page.locator("#discard-form").get_by_role("button", name="Save").click()
    expect(page.locator(".inbox-empty")).to_be_visible()
    expect(page.locator("#discard-form")).to_be_hidden()
    assert files(film) == ["boat_v1.png", "boat_v2.png", "boat_v3.png", "boat_v4.png"]
    with film.app.state.db.connect() as conn:
        saved = [tuple(row) for row in conn.execute("SELECT id, saved_path FROM results ORDER BY id")]
    assert saved == [(f"r{n}", f"References/boat_v{n + 1}.png") for n in (1, 2, 3)]  # in the order of the page
    expect(page.locator(".toast.is-error")).to_have_count(0)


def test_selected_images_of_two_jobs_with_one_name_keep_their_descriptions(page, film, monkeypatch):
    db, exists = film.app.state.db, Path.exists
    results = {"r1": "Shots/S01", add_result(db, film.project, job=OTHER_JOB): "Shots/S02"}

    def late(path, **kwargs):  # so that both requests ask for a free name before one has written its file
        found = exists(path, **kwargs)
        time.sleep(0.05 if path.suffix == ".json" else 0)
        return found

    monkeypatch.setattr(Path, "exists", late)
    page.goto("/projects/Film/inbox")
    for result, target in results.items():
        group = page.locator(".inbox-group", has=page.locator(f".tile[data-result={result}]"))
        group.locator(".inbox-folder input").fill(target)
        name_of(page, result).fill("F1")
    select(page, *results)
    page.locator("#discard-form").get_by_role("button", name="Save").click()
    expect(page.locator(".tile")).to_have_count(2)
    for result, target in results.items():
        saved = get_result(db, result)
        assert saved["saved_path"] == f"{target}/F1.png"
        description = json.loads((film.project / saved["meta_path"]).read_text("utf-8"))
        assert (description["job_id"], description["saved_path"]) == (saved["job_id"], saved["saved_path"])


def test_a_refused_image_stays_selected(page, film, problems):
    page.goto("/projects/Film/inbox")
    select(page, "r1", "r2")
    name_of(page, "r1").fill("a:b")
    page.locator("#discard-form").get_by_role("button", name="Save").click()
    expect(toast(page, "This file name is not allowed: no")).to_be_visible()
    expect(page.locator(".tile")).to_have_count(2)
    expect(page.locator(".selection-count")).to_contain_text("1")
    expect(page.locator(".tile[data-result=r1] [name=ids]")).to_be_checked()
    assert files(film) == ["boat_v1.png", "boat_v2.png"]
    problems.clear()  # the browser logs the refusal


def test_selected_images_without_a_name_are_not_saved(page, film):
    film.app.state.db.set_setting(LAST_NAME, "")
    page.goto("/projects/Film/inbox")
    name_of(page, "r1").fill("lake")
    select(page, "r1", "r2", "r3")
    page.locator("#discard-form").get_by_role("button", name="Save").click()
    expect(toast(page, "Name the selected files first.")).to_be_visible()
    expect(name_of(page, "r2")).to_be_focused()
    expect(page.locator(".tile")).to_have_count(3)
    assert files(film) == ["boat_v1.png"]


def test_phone_two_tiles_per_row_with_save_below_the_name(page, film):
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto("/projects/Film/inbox")
    tiles = [page.locator(".tile").nth(n).bounding_box() for n in range(3)]
    assert tiles[0]["y"] == tiles[1]["y"] < tiles[2]["y"]
    name = name_of(page, "r1").bounding_box()
    button = page.locator(".tile[data-result=r1]").get_by_role("button", name="Save").bounding_box()
    assert name["width"] == button["width"] > tiles[0]["width"] - 20 and button["y"] > name["y"] + name["height"]
    box = page.locator(".tile[data-result=r1] [name=ids]").bounding_box()
    assert box["y"] > button["y"] + button["height"]
    prompt, field = (page.locator(place).bounding_box() for place in (".inbox-prompt", ".inbox-folder .combo"))
    assert field["y"] > prompt["y"] + prompt["height"] - 1 and field["width"] > 250
    assert name_of(page, "r1").evaluate("field => getComputedStyle(field).fontSize") == "16px"
    assert page.evaluate("document.documentElement.scrollWidth") == 390
    page.locator(".inbox a[data-lightbox]").first.click()
    for field in (".keep-form [name=filename]", ".keep-form .btn-primary", ".details-actions .btn >> nth=0"):
        assert page.locator(field).bounding_box()["height"] == 40, field


@pytest.mark.parametrize("width", [700, 820, 1100, 1680])
def test_the_head_of_a_job_fits_at_every_width(page, film, width):
    with film.app.state.db.connect() as conn:
        conn.execute("UPDATE jobs SET model_id = 'doubao-seedance-2-6-fast-long-name', prompt = ?", ("A boat at night. " * 9,))
    page.set_viewport_size({"width": width, "height": 900})
    page.goto("/projects/Film/inbox")
    assert page.evaluate("document.documentElement.scrollWidth") == width
    assert round(page.locator(".inbox-folder .combo").bounding_box()["width"]) == 192
    prompt = page.locator(".inbox-prompt")
    assert prompt.bounding_box()["width"] > 40
    link = page.locator(".inbox-group-head > a").bounding_box()
    assert link["y"] < prompt.bounding_box()["y"] + prompt.bounding_box()["height"]
    assert link["y"] + link["height"] > prompt.bounding_box()["y"]


def test_large_view_sizes_on_the_desktop(page, film):
    page.goto("/projects/Film/inbox")
    page.locator(".inbox a[data-lightbox]").first.click()
    sizes = {".keep-form [name=filename]": (30, "13px"), ".keep-form [name=target]": (30, "13px"),
             ".keep-form .btn-primary": (30, "12.5px"), ".keep-form .btn-danger": (30, "12.5px"),
             ".details-actions .btn >> nth=0": (30, "12.5px")}
    for place, (height, font) in sizes.items():
        element = page.locator(place)
        assert (element.bounding_box()["height"], element.evaluate("e => getComputedStyle(e).fontSize")) == (height, font), place
    assert page.locator(".details dd").first.evaluate("e => getComputedStyle(e).fontSize") == "12.5px"
    assert page.locator(".keep-form [name=filename]").evaluate("e => getComputedStyle(e).textOverflow") == "ellipsis"
    save_box, discard, target = (page.locator(f".keep-form {place}").bounding_box()
                                 for place in (".btn-primary", ".btn-danger", "[name=target]"))
    assert save_box["y"] == discard["y"] == target["y"]
