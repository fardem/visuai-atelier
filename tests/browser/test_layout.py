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


@pytest.mark.parametrize("width, height", [(800, 900), (1024, 768)])
def test_many_references_scroll_in_one_column_too(page, many, width, height):
    page.set_viewport_size({"width": width, "height": height})
    open_with_draft(page, draft(16, "image"))
    button = page.get_by_role("button", name="Generate").bounding_box()
    assert button["y"] + button["height"] <= height


def test_generate_is_above_the_tab_bar_of_a_phone(page, many):
    page.set_viewport_size({"width": 390, "height": 844})
    add_preset(page, "Film still")
    open_with_draft(page, draft(3, "image"))
    button = page.get_by_role("button", name="Generate")
    box = button.bounding_box()
    assert box["y"] + box["height"] <= page.locator(".tabbar").bounding_box()["y"]
    page.locator("#preset-row .tag", has_text="Film still").click()
    message = page.locator(".toast").bounding_box()
    assert message["y"] + message["height"] < button.bounding_box()["y"]


@pytest.mark.parametrize("width", [360, 390])
def test_a_message_leaves_the_tags_of_a_phone_free(page, width):
    page.set_viewport_size({"width": width, "height": 844})
    add_preset(page, "Kie still", service="kie")
    add_preset(page, "Plain")
    for lang in ("en", "de", "tr"):
        page.request.post("/language", form={"lang": lang})
        open_with_draft(page, draft(0, "image"))
        page.locator("#preset-row .tag", has_text="Kie still").click()
        message = page.locator(".toast").bounding_box()
        assert message["y"] + message["height"] < page.locator("#preset-row").bounding_box()["y"], lang


def test_a_tap_goes_through_a_message_on_a_phone(page):
    page.set_viewport_size({"width": 390, "height": 844})
    add_preset(page, "Kie still", service="kie")
    open_with_draft(page, draft(0, "image"))
    page.locator("#preset-row .tag", has_text="Kie still").click()
    expect(page.locator(".toast")).to_be_visible()
    hit = page.evaluate("""() => {
      const at = document.querySelector(".toast").getBoundingClientRect();
      return document.elementFromPoint(at.left + 20, at.top + at.height / 2).closest(".toast") === null;
    }""")
    assert hit
    page.locator(".toast").get_by_role("button", name="Undo").click()
    expect(page.locator("#preset-row .is-on")).to_have_count(0)


def test_marks_and_roles_on_a_phone(page, many):
    page.set_viewport_size({"width": 390, "height": 844})
    open_with_draft(page, draft(3, "image"))
    removes, marks = page.locator(".ref-remove"), page.locator(".ref-number")
    for number in (0, 1):
        remove = removes.nth(number).bounding_box()
        assert remove["x"] + remove["width"] <= marks.nth(number + 1).bounding_box()["x"]
    role = page.locator(".ref-tile .role").nth(1)
    role.click()
    short = role.bounding_box()["height"]
    role.fill(ROLE * 3)
    assert role.bounding_box()["height"] > short + 30
    assert role.bounding_box()["y"] + role.bounding_box()["height"] <= page.locator(".role-switch").bounding_box()["y"]


# The visible buttons of a row that reach into the next one, and names that are cut.
CRAMPED = """row => {
  const shown = [...row.querySelectorAll(".tag")].filter(tag => tag.offsetWidth);
  const boxes = shown.map(tag => tag.getBoundingClientRect());
  return shown.filter((tag, at) => boxes[at + 1] && boxes[at + 1].top < boxes[at].bottom &&
    boxes[at + 1].left < boxes[at].right - 0.5 || tag.firstElementChild.scrollWidth > tag.firstElementChild.clientWidth + 1)
    .map(tag => tag.textContent);
}"""


@pytest.mark.parametrize("width", [360, 412, 800])
def test_tags_keep_their_room_after_a_change_in_the_card(page, many, width):
    page.request.post("/language", form={"lang": "de"})
    for name in ("Film still", "Shot", "Reference", "Sheet", "Night"):
        add_preset(page, name)
        data = {"name": name[:5], "text": name}
        assert page.request.post("/projects/Film/snippets", data=data).ok
    page.set_viewport_size({"width": width, "height": 900})
    page.goto("/projects/Film/generate")
    page.locator("#preset-row .tags .tag", has_text="Film still").click()
    expect(page.locator("#preset-row .tags .is-on")).to_have_count(1)
    page.locator(".tile.pick").first.click()
    expect(page.locator(".ref-tile")).to_have_count(1)
    for row in ("#preset-row", "#snippet-row"):
        assert page.locator(row).evaluate(CRAMPED) == [], row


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


@pytest.mark.parametrize("lang", ["en", "de", "tr"])
@pytest.mark.parametrize("width", [1440, 1649, 1650, 1680])
def test_the_head_of_the_library_is_one_row(page, many, width, lang):
    page.set_viewport_size({"width": width, "height": 920})
    page.goto("/projects/Film/generate")
    page.request.post("/language", form={"lang": lang})
    open_with_draft(page, draft(12, "image"))
    expect(page.locator("#selected-count")).to_have_text("12")
    middles = page.locator(".library-head > *").evaluate_all(
        "all => all.map(e => e.getBoundingClientRect()).map(box => Math.round((box.top + box.bottom) / 2))")
    assert max(middles) - min(middles) <= 2, middles
    upload = page.locator(".library-upload .btn")
    assert (upload.bounding_box()["width"] < 45) == (width < 1650)
    assert upload.get_attribute("title")


def test_five_references_keep_their_width(page, many):
    page.set_viewport_size({"width": 1240, "height": 800})
    for count in (2, 5, 8):
        open_with_draft(page, draft(count, "image"))
        expect(page.locator(".ref-tile")).to_have_count(count)
        widths = page.locator(".ref-tile").evaluate_all("tiles => tiles.map(tile => tile.offsetWidth)")
        assert min(widths) >= 110 and max(widths) <= 145, count


def test_the_numbers_of_the_library_pass_below_the_tags(page, many):
    add_preset(page, "Film still")
    page.set_viewport_size({"width": 1680, "height": 700})
    open_with_draft(page, draft(8, "image"))
    above = page.evaluate("""() => {
      const badge = [...document.querySelectorAll(".tile .ref-badge")].find(one => one.textContent === "1");
      const shelf = document.getElementById("shelf");
      document.body.style.minHeight = "3000px";
      scrollBy(0, badge.getBoundingClientRect().top - 20);
      const at = badge.getBoundingClientRect();
      const top = document.elementFromPoint(at.left + at.width / 2, at.top + at.height / 2);
      return [shelf.getBoundingClientRect().top, at.top, at.bottom, shelf.getBoundingClientRect().bottom, top.className];
    }""")
    assert above[:4] == sorted(above[:4])
    assert "ref-badge" not in above[4]


def test_an_open_list_stays_in_the_window(page):
    for number in range(20):
        add_preset(page, f"Preset number {number}")
    page.set_viewport_size({"width": 844, "height": 390})
    page.goto("/projects/Film/generate")
    page.locator("#preset-row [data-all]").click()
    page.set_viewport_size({"width": 390, "height": 844})
    expect(page.locator(".list-panel")).to_be_in_viewport(ratio=1)


def test_a_long_name_leaves_the_button_of_a_message_visible(page):
    page.set_viewport_size({"width": 390, "height": 844})
    add_preset(page, "N" * 60, values={"model": "gpt-image-2.6:sunburst", "tier": "QHD"})
    open_with_draft(page, draft(0, "image"))
    page.locator("#preset-row [data-all]").click()
    page.locator(".list-row .pick").click()
    expect(page.locator(".toast").get_by_role("button", name="Undo")).to_be_in_viewport(ratio=1)


def test_a_tag_dropped_at_the_chosen_one_stays_visible(page):
    for number in range(30):
        add_preset(page, f"Preset number {number}")
    page.set_viewport_size({"width": 1680, "height": 920})
    page.goto("/projects/Film/generate")
    row = page.locator("#preset-row")
    row.locator("[data-all]").click()
    page.locator(".list-row .pick", has_text="Preset number 29").click()
    chosen = row.locator(".tags .is-on")
    expect(chosen).to_be_visible()
    first, last = row.locator(".tags .tag").first.bounding_box(), chosen.bounding_box()
    page.mouse.move(first["x"] + 10, first["y"] + 8)
    page.mouse.down()
    page.mouse.move(last["x"] + last["width"] - 4, last["y"] + 8, steps=8)
    with page.expect_response(re.compile("/order")):
        page.mouse.up()
    moved = row.locator(".tags .tag", has_text=re.compile("^Preset number 0$"))
    expect(moved).to_be_visible()
    assert moved.bounding_box()["y"] == pytest.approx(chosen.bounding_box()["y"], abs=2)


@pytest.mark.parametrize("kind", ["image", "video"])
def test_the_names_of_the_references_are_shown(page, many, kind):
    open_with_draft(page, draft(1, kind) | {"prompt": ""})
    mention = page.locator("#model-row").get_attribute("data-mention").format(n=1)
    expect(page.locator(".ref-hint .if-filled")).to_contain_text(mention)
    expect(page.locator("#prompt")).to_have_attribute("placeholder", re.compile(re.escape(mention)))


@pytest.mark.parametrize("height", [650, 800])
def test_a_panel_of_the_card_lies_over_the_tags(page, height):
    add_preset(page, "Film still")
    page.set_viewport_size({"width": 1240, "height": height})
    page.goto("/projects/Film/generate")
    page.locator("#model-chip > .chip-button").click()
    covered = page.evaluate("""() => {
      const panel = document.getElementById("model-panel");
      panel.style.width = "900px";
      panel.style.maxWidth = "none";
      const shelf = document.getElementById("shelf").getBoundingClientRect();
      const at = panel.getBoundingClientRect();
      const x = Math.max(at.left, shelf.left) + 20;
      const y = Math.max(at.top, shelf.top) + 4;
      return y < shelf.bottom && !panel.contains(document.elementFromPoint(x, y));
    }""")
    assert covered is False
