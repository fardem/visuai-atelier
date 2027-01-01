"""Extending a clip: the button of the large view, and what the page Generate does while it holds a clip."""

import re

import pytest
from playwright.sync_api import Page, expect

from .conftest import open_with_draft
from .test_clip_length import choose, price

pytestmark = pytest.mark.browser

CLIP = "Shots/S01.mp4"
LEAD = "Continue from the last frame of @Video1."
KLING = {"kind": "video", "provider": "kuaishou", "model": "kling-4.5-preview", "inputs": "frames", "aspect": "16:9",
         "tier": "480p", "duration": "5"}


def extend(page: Page) -> None:
    page.goto("/projects/Film/gallery?path=Shots")
    page.locator("a[data-lightbox]").first.click()
    page.get_by_role("link", name="Extend clip").click()
    page.wait_for_function("window.atelierCard && !atelierCard.loading")
    page.locator("#price > span:not(.muted)").wait_for()


def tiles(page: Page):
    return page.locator("#selected-references .ref-tile")


def model(page: Page):
    return page.locator("#model-chip .chip-value")


def inputs(page: Page) -> str:
    return page.evaluate("new FormData(document.querySelector('form.job-card')).get('inputs')")


def test_from_the_large_view_to_the_job(page, studio):
    extend(page)
    expect(model(page)).to_have_text("Muse Video 2")
    expect(tiles(page)).to_have_count(1)
    expect(tiles(page).locator(".ref-number")).to_have_text("Clip")
    expect(tiles(page).locator(".role")).to_be_hidden()
    expect(page.locator(".ref-hint .if-filled")).to_contain_text("Starts with the last frame")
    expect(page.locator("[data-chip=aspect], [data-chip=inputs]")).to_have_count(0)
    expect(page.locator(".library-full")).to_have_text("A clip is being extended. Take it out to choose images.")
    assert page.url.endswith("/generate?mode=video")
    page.locator("#prompt").fill("She opens the door.")
    page.locator(".count-chip .chip-button").click()
    expect(page.locator("#sent-panel dd").first).to_have_text(LEAD)
    page.keyboard.press("Escape")
    page.locator(".job-card button[type=submit]").click()
    page.locator("#send-dialog button[type=submit]").click()
    expect(page.locator("#toasts")).to_contain_text("Job started at reAPI")
    expect(page.locator("#last-job")).to_contain_text("Rendering")
    (payload,) = studio.reapi.submits
    assert payload["prompt"] == f"{LEAD}\n\nShe opens the door." and payload["previous_video"].endswith("/ref-01.mp4")


def test_a_reload_keeps_the_clip(page):
    extend(page)
    page.locator("#prompt").fill("She opens the door.")
    page.reload()
    page.wait_for_function("window.atelierCard && !atelierCard.loading")
    expect(tiles(page)).to_have_attribute("data-path", CLIP)
    expect(page.locator("#prompt")).to_have_value("She opens the door.")
    assert inputs(page) == "extend"


def test_taking_the_clip_out_brings_images_back(page):
    extend(page)
    tiles(page).locator("[data-action=remove]").click()
    expect(page.locator("[data-chip=inputs] .chip-value")).to_have_text("Frames")
    assert inputs(page) == "frames"
    page.locator("#model-chip .chip-button").click()
    assert page.locator("#model-panel input[name=provider]").count() > 1
    page.keyboard.press("Escape")
    page.locator(".tile.pick[data-path='References/a.png']").click()
    expect(tiles(page).locator(".ref-number")).to_have_text("Start")


def test_clear_and_undo(page):
    extend(page)
    page.locator("#prompt").fill("She opens the door.")
    page.locator("[data-action=clear-draft]").click()
    expect(tiles(page)).to_have_count(0)
    expect(page.locator("[data-chip=inputs]")).to_be_visible()
    page.locator("#toasts").get_by_role("button", name="Undo").click()
    expect(tiles(page)).to_have_count(1)
    expect(page.locator("[data-chip=inputs]")).to_have_count(0)
    assert inputs(page) == "extend"


def test_the_clip_replaces_the_images_until_undo(page):
    open_with_draft(page, {"prompt": "Waves roll in", "references": ["References/a.png"], "fields": KLING})
    extend(page)
    expect(model(page)).to_have_text("Muse Video 2")
    expect(page.locator("#prompt")).to_have_value("Waves roll in")
    toast = page.locator("#toasts .toast", has_text="The clip replaces the images chosen before.")
    toast.get_by_role("button", name="Undo").click()
    expect(model(page)).to_have_text("Kling 4.5 Preview")
    expect(tiles(page)).to_have_attribute("data-path", "References/a.png")
    expect(tiles(page).locator(".ref-number")).to_have_text("Start")


def test_a_preset_of_another_model_leaves_the_clip(page):
    page.request.post("/projects/Film/presets", data={
        "kind": "video", "name": "Draft", "project": "", "before": "Film still.", "after": "", "service": "",
        "values": {"model": "kling-4.5-preview", "inputs": "frames", "tier": "480p", "duration": "7"}})
    extend(page)
    page.locator(".shelf").get_by_text("Draft", exact=True).click()
    expect(page.locator("#around-before .line")).to_have_text("Film still.")
    expect(page.locator("#duration")).to_have_value("7")
    expect(model(page)).to_have_text("Muse Video 2")
    expect(tiles(page)).to_have_count(1)
    assert inputs(page) == "extend"


def test_another_service_goes_on_extending(page):
    extend(page)
    choose(page, ".service-chip", "kie.ai")
    expect(page.locator("#model-row")).to_have_attribute("data-lead", re.compile("the previous video"))
    expect(tiles(page)).to_have_count(1)
    assert inputs(page) == "extend"
    expect(price(page)).to_have_text(re.compile(r"≈ \$"))
