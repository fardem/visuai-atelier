"""The main paths through the app: sign in, generate, choose references, sort the inbox, large view, settings."""

import re
import time

import pytest
from playwright.sync_api import Page, expect

from visuai_atelier.service_choice import group_services
from visuai_atelier.web import settings_page

from ..conftest import TEST_PASSWORD, TEST_USER
from ..test_inbox import add_result

pytestmark = pytest.mark.browser


def toast(page: Page, text: str):
    return page.locator(".toast", has_text=text)


def test_sign_in_and_choose_a_project(visitor):
    visitor.goto("/projects")
    visitor.locator("[name=username]").fill(TEST_USER)
    visitor.locator("[name=password]").fill(TEST_PASSWORD)
    visitor.keyboard.press("Enter")
    visitor.locator(".project-card", has_text="Film").click()
    expect(visitor).to_have_url(re.compile("/projects/Film/generate"))
    expect(visitor.locator("h1")).to_contain_text("Film")


def test_send_a_job_and_follow_it(page, studio):
    page.goto("/projects/Film/generate")
    expect(page.locator("#price > span").first).to_contain_text("≈ $0.010")
    page.locator("textarea[name=prompt]").fill("F1 at the harbour")
    studio.reapi.hold = studio.kie.hold = True
    page.keyboard.press("Control+Enter")
    expect(toast(page, "Job started at")).to_be_visible()
    expect(page.locator("#last-job-line")).to_contain_text("Rendering")
    studio.reapi.hold = studio.kie.hold = False
    expect(page.locator("#last-job-line")).to_contain_text("Done")
    expect(page.locator("#last-job-line")).to_contain_text("1 in the inbox")
    expect(page.locator("textarea[name=prompt]")).to_have_value("F1 at the harbour")


def references(page: Page) -> list[str]:
    return page.locator("#selected-references .ref-tile").evaluate_all(
        "tiles => tiles.map(tile => tile.dataset.path.slice(11, 12)"
        " + tile.querySelector('.ref-number').textContent.replace('Image ', ''))")


def test_references_are_added_sorted_and_removed(page):
    page.goto("/projects/Film/generate")
    for name in "abc":
        page.locator(f".tile.pick[data-path='References/{name}.png']").click()
    expect(page.locator("#reference-count")).to_have_text(re.compile("^3/"))
    assert references(page) == ["a1", "b2", "c3"]
    first, last = (page.locator("#selected-references .ref-tile").nth(n).bounding_box() for n in (0, 2))
    page.mouse.move(last["x"] + last["width"] / 2, last["y"] + last["height"] / 2)
    page.mouse.down()
    page.mouse.move(first["x"] + 4, first["y"] + first["height"] / 2, steps=8)
    page.mouse.up()
    assert references(page) == ["c1", "a2", "b3"]
    page.locator("#selected-references .ref-tile[data-path='References/b.png'] .ref-number").click()
    assert references(page) == ["b1", "c2", "a3"]
    tile = page.locator("#selected-references .ref-tile[data-path='References/c.png']")
    tile.hover()
    tile.locator(".ref-remove").click()
    assert references(page) == ["b1", "a2"]
    page.reload()
    expect(page.locator("#reference-count")).to_have_text(re.compile("^2/"))
    assert references(page) == ["b1", "a2"]


def test_keep_and_discard_in_the_inbox(page, studio):
    for number in (1, 2):
        add_result(studio.app.state.db, studio.project, number)
    page.goto("/projects/Film/inbox")
    tile = page.locator(".tile[data-result=r1]")
    tile.locator("summary").click()
    tile.get_by_label("ID").fill("F1")
    expect(tile.locator("input[name=filename]")).to_have_value("F1_v1.png")
    tile.get_by_role("button", name="Save").click()
    expect(toast(page, "Saved as References/F1_v1.png.")).to_be_visible()
    assert (studio.project / "References" / "F1_v1.png").is_file()
    tile = page.locator(".tile[data-result=r2]")
    tile.hover()
    tile.get_by_role("button", name="Discard").first.click()
    expect(page.locator(".inbox-empty")).to_be_visible()
    toast(page, "Discarded").get_by_role("button", name="Undo").click()
    expect(page.locator(".tile[data-result=r2]")).to_be_visible()
    assert len(list((studio.project / "Inbox").iterdir())) == 1


def test_large_view_pages_plays_and_saves_a_frame(page, studio):
    page.goto("/projects/Film/gallery?sort=name")
    page.locator(".folder-section[data-rel=References] a[data-lightbox]").first.click()
    count = page.locator(".lightbox-count")
    expect(page.locator(".details-name-text")).to_have_text("a.png")
    before = count.text_content()
    page.keyboard.press("ArrowRight")
    expect(page.locator(".details-name-text")).to_have_text("b.png")
    assert count.text_content() != before
    page.keyboard.press("Escape")
    expect(page.locator("#lightbox")).to_be_hidden()
    page.locator(".folder-section[data-rel=Shots] a[data-lightbox]").first.click()
    page.wait_for_function("document.querySelector('.lightbox-video').videoWidth > 0")
    expect(page.locator(".clip-unplayable")).to_be_hidden()
    page.get_by_role("button", name="Save last frame").click()
    page.locator("[data-frame-use=keep]").click()
    expect(toast(page, "Saved as")).to_be_visible()


def test_a_model_group_changes_its_service(page, studio):
    page.goto("/settings")
    kie = page.locator("#service-choice input[value=kie]:not(:checked)").first
    name = kie.get_attribute("name")
    with page.expect_response(re.compile("/settings/services/choice")):
        page.locator("#service-choice label.tag", has=page.locator(f"input[name='{name}'][value=kie]")).click()
    page.reload()
    expect(page.locator(f"#service-choice input[name='{name}'][value=kie]")).to_be_checked()


def test_a_click_still_waiting_is_saved_when_the_page_is_left(page, studio, monkeypatch):
    save = settings_page.save_choice

    def slow(db, choice):
        time.sleep(0.5)
        save(db, choice)

    monkeypatch.setattr(settings_page, "save_choice", slow)
    page.goto("/settings")
    names = page.locator("#service-choice input[value=kie]:not(:checked)").evaluate_all("all => all.map(i => i.name)")
    for name in names[:2]:
        page.locator("#service-choice label.tag", has=page.locator(f"input[name='{name}'][value=kie]")).click()
    page.goto("about:blank")
    for _ in range(100):
        chosen = [group_services(studio.app.state.db)[name.removeprefix("group-")] for name in names[:2]]
        if chosen == ["kie", "kie"]:
            return
        time.sleep(0.05)
    raise AssertionError(chosen)


def test_the_folder_order_is_saved(page):
    page.goto("/settings")
    rows = page.locator(".folder-order li")
    names = rows.locator("label").all_text_contents()
    rows.nth(1).get_by_role("button", name="Move up").click()
    page.locator("#folder-order").get_by_role("button", name="Save").click()
    expect(page.locator("#folder-order .notice")).to_have_text("Folder order saved.")
    assert rows.locator("label").all_text_contents() == [names[1], names[0], *names[2:]]
