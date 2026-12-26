"""The gallery and the large view."""

import os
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
