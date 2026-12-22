"""Generate page: what stands where, at the window sizes the app is used with."""

import re

import pytest
from playwright.sync_api import Page, expect

from ..test_gallery import make_image
from .conftest import open_with_draft

pytestmark = pytest.mark.browser

TEXTS = {"before": "Photorealistic cinematic film still, natural light", "after": "No text, no logo.",
         "omitBefore": False, "omitAfter": False}
ROLE = "figure F1, 34, black hair, long coat with a hood, walks with a cane"
VIDEO = {"provider": "bytedance", "model": "seedance-2.6", "inputs": "references", "tier": "1080p", "duration": "8"}


def draft(count: int, kind: str) -> dict:
    paths = [f"References/r{number:02}.png" for number in range(count)]
    return {"prompt": "Night at the lake. " * 60, "references": paths, "folder": "", "lengthByHand": False,
            "fields": {"kind": kind} | (VIDEO if kind == "video" else {}), "texts": TEXTS, "sendRoles": True,
            "roles": dict.fromkeys(paths, ROLE), "typedRoles": paths, "clearedRoles": []}


@pytest.fixture
def many(studio):
    for number in range(16):
        make_image(studio.project / "References" / f"r{number:02}.png", size=(64, 36))


def no_sideways_scrolling(page: Page) -> bool:
    return page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")


def add_preset(page: Page, name: str, **parts) -> dict:
    data = {"kind": "image", "name": name, "values": {"model": "gpt-image-2.6:sunburst"}} | parts
    answer = page.request.post("/projects/Film/presets", data=data)
    assert answer.ok, answer.text()
    return answer.json()["entry"]


@pytest.mark.parametrize("kind", ["image", "video"])
@pytest.mark.parametrize("width, height", [(1240, 800), (1440, 900), (1680, 920)])
def test_generate_stays_in_the_window(page, many, width, height, kind):
    page.set_viewport_size({"width": width, "height": height})
    for count in (0, 3, 16):
        open_with_draft(page, draft(count, kind))
        expect(page.locator(".ref-tile")).to_have_count(count)
        expect(page.locator("#around-after")).to_be_visible()
        button = page.get_by_role("button", name="Generate").bounding_box()
        assert button["y"] + button["height"] <= height, count
        assert page.locator("#prompt").bounding_box()["height"] >= 150, count
        assert no_sideways_scrolling(page), count


@pytest.mark.parametrize("width", [360, 390])
def test_a_phone_never_scrolls_sideways(page, many, width):
    page.set_viewport_size({"width": width, "height": 844})
    for kind in ("image", "video"):
        for lang in ("en", "de", "tr"):
            page.request.post("/language", form={"lang": lang})
            open_with_draft(page, draft(3, kind))
            expect(page.locator(".ref-tile")).to_have_count(3)
            assert no_sideways_scrolling(page), (kind, lang)


def test_generate_is_above_the_tab_bar_of_a_phone(page, many):
    page.set_viewport_size({"width": 390, "height": 844})
    open_with_draft(page, draft(3, "image"))
    button = page.get_by_role("button", name="Generate").bounding_box()
    assert button["y"] + button["height"] <= page.locator(".tabbar").bounding_box()["y"]


# Puts the row of each model and service into the page, as a click in the chip does, and measures the "i".
MISPLACED = """async kind => {
  const row = () => document.getElementById("model-row");
  const load = async values => {
    const answer = await fetch("/projects/Film/model-fields?" + new URLSearchParams({ kind, images: 0, ...values }));
    const rows = await answer.text();
    atelierCard.abort(); // the price of the row before
    atelierCard.swap(rows);
  };
  const values = name => [...row().querySelectorAll(`input[name="${name}"]`)].map(radio => radio.value);
  const out = [];
  let seen = 0;
  for (const provider of values("provider")) {
    await load({ provider });
    for (const model of values("model")) {
      await load({ provider, model });
      for (const service of values("service")) {
        await load({ provider, model, service, service_for: row().dataset.group, service_from: "hand" });
        const info = row().querySelector(".info-chip .chip-button").getBoundingClientRect();
        const chips = [...row().querySelectorAll(".chip:not(.info-chip) > .chip-button")]
          .map(chip => chip.getBoundingClientRect());
        const covered = chips.some(chip => chip.right > info.left && chip.left < info.right &&
          chip.bottom > info.top && chip.top < info.bottom);
        const middle = info.top + info.height / 2;
        seen += 1;
        if (covered || middle < chips[0].top || middle > chips[0].bottom || info.right > innerWidth) {
          out.push(model + " " + service);
        }
      }
    }
  }
  return { seen, out };
}"""


@pytest.mark.parametrize("lang", ["en", "de", "tr"])
def test_the_limits_stand_in_the_first_line_on_a_phone(page, lang):
    page.set_viewport_size({"width": 360, "height": 740})
    page.request.post("/language", form={"lang": lang})
    for kind in ("image", "video"):
        page.goto(f"/projects/Film/generate?mode={kind}")
        found = page.evaluate(MISPLACED, kind)
        assert found["seen"] > 15
        assert found["out"] == [], kind


@pytest.mark.parametrize("width", [390, 1240, 1680])
def test_the_chosen_preset_is_always_visible(page, width):
    for number in range(25):
        add_preset(page, f"Preset number {number}")
    page.set_viewport_size({"width": width, "height": 900})
    page.goto("/projects/Film/generate")
    row = page.locator("#preset-row")
    row.locator("[data-all]").click()
    page.locator(".list-row .pick", has_text="Preset number 24").click()
    chosen = row.locator(".tags .is-on")
    expect(chosen).to_have_text(re.compile("^Preset number 24"))
    expect(chosen).to_be_in_viewport()
    assert row.bounding_box()["height"] <= (80 if width >= 1100 else 45)
    assert no_sideways_scrolling(page)


def test_the_tags_move_with_the_width(page):
    add_preset(page, "Film still")
    page.goto("/projects/Film/generate")
    expect(page.locator("#shelf #preset-row")).to_be_visible()
    expect(page.locator("#shelf #snippet-row")).to_be_visible()
    page.set_viewport_size({"width": 1000, "height": 900})
    expect(page.locator("#head-tags #preset-row")).to_be_visible()
    expect(page.locator("#snippet-slot #snippet-row")).to_be_visible()
    expect(page.locator("#shelf")).to_be_hidden()
    page.set_viewport_size({"width": 1440, "height": 900})
    expect(page.locator("#shelf #preset-row")).to_be_visible()


def test_images_per_page_are_chosen_below_the_library(page, many):
    page.goto("/projects/Film/generate")
    chip = page.locator('[data-chip="library-size"]')
    grid, foot = page.locator(".library-grid").bounding_box(), chip.bounding_box()
    assert foot["y"] >= grid["y"] + grid["height"]
    chip.locator(".chip-button").click()
    expect(page.locator("#library-size-panel")).to_be_in_viewport(ratio=1)
    page.locator("#library-size-panel label", has_text=re.compile("^25$")).click()
    expect(chip.locator(".chip-value")).to_have_text("25")
