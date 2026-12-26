"""The main paths through the app: sign in, generate, choose references, sort the inbox, large view, settings."""

import re
import time
from types import SimpleNamespace

import pytest
from playwright.sync_api import Page, expect

from visuai_atelier import totp
from visuai_atelier.service_choice import group_services
from visuai_atelier.web import settings_page

from ..conftest import TEST_PASSWORD, TEST_USER, make_clip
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


def test_the_code_boxes_fit_a_narrow_phone(visitor, studio):
    users = studio.app.state.users
    user = users.authenticate(TEST_USER, TEST_PASSWORD)
    secret = users.start_two_factor(user.id)
    assert users.enable_two_factor(user.id, totp.code_at(secret, totp.step_of(users.clock())))
    visitor.set_viewport_size({"width": 360, "height": 740})
    visitor.goto("/login")
    visitor.locator("[name=username]").fill(TEST_USER)
    visitor.locator("[name=password]").fill(TEST_PASSWORD)
    visitor.keyboard.press("Enter")
    expect(visitor.locator(".otp-digit")).to_have_count(6)
    card = visitor.locator(".auth-card").bounding_box()
    assert card["x"] >= 0 and card["x"] + card["width"] <= 360
    assert visitor.evaluate("document.documentElement.scrollWidth") == 360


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


def test_save_and_discard_in_the_inbox(page, studio):
    for number in (1, 2):
        add_result(studio.app.state.db, studio.project, number)
    page.goto("/projects/Film/inbox")
    tile = page.locator(".tile[data-result=r1]")
    tile.get_by_label("File name").fill("boat_v1.png")
    tile.get_by_role("button", name="Save").click()
    expect(toast(page, "Saved as References/boat_v1.png.")).to_be_visible()
    assert (studio.project / "References" / "boat_v1.png").is_file()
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


def test_closing_the_large_view_goes_to_the_last_image(page):
    page.goto("/projects/Film/gallery?folder=References&sort=name")
    tiles = page.locator("a[data-lightbox]")
    tiles.first.click()
    for name in ("b.png", "c.png"):
        page.keyboard.press("ArrowRight")
        expect(page.locator(".details-name-text")).to_have_text(name)
    page.keyboard.press("Escape")
    expect(page.locator("#lightbox")).to_be_hidden()
    expect(tiles.nth(2)).to_be_focused()


@pytest.mark.parametrize("lang", ["en", "de", "tr"])
@pytest.mark.parametrize("width, height", [(1680, 920), (390, 844)])
def test_the_counter_stands_centred_above_the_buttons_that_save_a_frame(page, width, height, lang):
    page.set_viewport_size({"width": width, "height": height})
    page.request.post("/language", form={"lang": lang})
    page.goto("/projects/Film/gallery")
    page.locator(".folder-section[data-rel=Shots] a[data-lightbox]").click()
    page.wait_for_function("document.querySelector('.lightbox-video').duration > 0")
    expect(page.locator(".clip-time")).to_have_text(re.compile(r"^0[.,]00 s$"))

    def box(selector):
        at = page.locator(selector).bounding_box()
        return SimpleNamespace(**at, right=at["x"] + at["width"], bottom=at["y"] + at["height"],
                               middle=at["y"] + at["height"] / 2)

    back, time_text, forward = box("[data-frame-step='-1']"), box(".clip-time"), box("[data-frame-step='1']")
    label, this, last = box(".clip-save-label"), box("[data-frame-save=current]"), box("[data-frame-save=last]")
    assert back.middle == pytest.approx(time_text.middle, abs=1) and back.y == forward.y
    assert this.y == last.y and this.middle == pytest.approx(label.middle, abs=1)
    assert label.right < this.x and this.right < last.x and back.bottom < this.y
    centre = (this.x + last.right) / 2
    assert (back.x + forward.right) / 2 == pytest.approx(centre, abs=1)
    assert time_text.x + time_text.width / 2 == pytest.approx(centre, abs=1)
    assert label.height < 30 and last.right <= box(".details").right
    page.locator("[data-frame-step='1']").click()
    expect(page.locator(".clip-time")).not_to_have_text(re.compile(r"^0[.,]00 s$"))
    assert (box("[data-frame-step='-1']"), box(".clip-time"), box("[data-frame-step='1']")) == (back, time_text, forward)


def test_the_counter_of_a_small_clip_stands_on_the_left(page, studio):
    make_clip(studio.project / "Shots" / "S01.mp4", size=(1280, 720), codec="libvpx-vp9")
    page.goto("/projects/Film/gallery")
    page.locator(".folder-section[data-rel=Shots] a[data-lightbox]").click()
    expect(page.locator(".clip-time")).to_have_text("0.00 s")
    expect(page.locator("[data-frame-save]")).to_have_count(0)
    assert page.locator("[data-frame-step='-1']").bounding_box()["x"] == page.locator(".clip-tools").bounding_box()["x"]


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
    names = rows.locator("label.check").all_text_contents()
    rows.nth(1).get_by_role("button", name="Move up").click()
    page.locator("#folder-order").get_by_role("button", name="Save").click()
    expect(page.locator("#folder-order .notice")).to_have_text("Folders saved.")
    assert rows.locator("label.check").all_text_contents() == [names[1], names[0], *names[2:]]


@pytest.mark.parametrize("width", [390, 1280])
def test_storage_kinds_are_chosen_in_the_row_of_a_folder(page, width):
    page.set_viewport_size({"width": width, "height": 844})
    page.goto("/settings")
    rows = page.locator(".folder-order li")
    names = rows.locator("label.check").all_text_contents()
    row = page.locator(".folder-order li", has=page.locator("[name=order][value=Assets]"))
    chip, panel = row.locator(".folder-kinds .chip-button"), row.locator(".folder-kinds .chip-panel")
    expect(chip).to_have_text(re.compile(r"Storage folder\s+off"))
    chip.click()
    panel.get_by_text("Audio", exact=True).click()
    panel.get_by_text("Text files", exact=True).click()
    expect(row.locator(".chip-value")).to_have_text("Audio, Text files")
    for name in ("Image", "Video", "Other files (any file)"):
        panel.get_by_text(name, exact=True).click()
    frame, inside = page.locator("#folder-order").bounding_box(), panel.bounding_box()
    assert frame["x"] <= inside["x"] and inside["x"] + inside["width"] <= frame["x"] + frame["width"]
    assert page.evaluate("document.documentElement.scrollWidth") == width
    panel.get_by_text("Other files (any file)", exact=True).click()
    box = panel.get_by_text("Text files", exact=True).bounding_box()
    page.mouse.move(box["x"] + 5, box["y"] + 5)
    page.mouse.down()
    page.mouse.move(box["x"] + 5, box["y"] - 200, steps=5)
    expect(page.locator(".folder-order .dragging")).to_have_count(0)
    page.mouse.up()
    assert rows.locator("label.check").all_text_contents() == names
    page.locator("#folder-order").get_by_role("button", name="Save").click()
    expect(row.locator(".chip-value")).to_have_text("Image, Video, Audio, Text files")


def test_the_kinds_of_a_folder_are_named_after_back(page):
    page.goto("/settings")
    row = page.locator(".folder-order li", has=page.locator("[name=order][value=Assets]"))
    row.locator(".chip-button").click()
    row.get_by_text("Audio", exact=True).click()
    page.goto("/projects")
    page.go_back()
    expect(row.locator("[name=kinds]:checked")).to_have_count(1)  # Chromium brings the tick back
    expect(row.locator(".chip-value")).to_have_text("Audio")


def expect_in_view(page: Page, selector: str) -> None:
    """The whole element lies in the window, above the tab bar of a phone."""
    page.wait_for_function("""selector => {
      const box = document.querySelector(selector).getBoundingClientRect();
      const bar = document.querySelector(".tabbar").getBoundingClientRect();
      return box.height > 0 && box.top >= 0 && box.bottom <= (bar.height ? bar.top : innerHeight);
    }""", arg=selector)


@pytest.mark.parametrize("width", [390, 1440])
def test_a_test_link_is_in_view_after_sending(page, width):
    page.set_viewport_size({"width": width, "height": 844})
    page.goto("/settings")
    page.locator("#handover-test").get_by_role("button", name="Create test link").click()
    expect(page.locator("#handover-test a")).to_have_attribute("href", re.compile("/webtemp/"))
    expect_in_view(page, "#handover-test a")
