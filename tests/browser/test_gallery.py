"""The gallery and the large view."""

import os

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
