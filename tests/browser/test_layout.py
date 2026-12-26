"""Generate page: what stands where, at the window sizes the app is used with."""

import re
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from visuai_atelier import web
from visuai_atelier.fileops import delete_images
from visuai_atelier.jobs import JobRequest
from visuai_atelier.projects import create_project

from ..test_gallery import make_image
from ..test_inbox import add_result
from .conftest import open_with_draft

pytestmark = pytest.mark.browser

TEXTS = {"before": "Photorealistic cinematic film still, natural light", "after": "No text, no logo.",
         "omitBefore": False, "omitAfter": False}
ROLE = "figure F1, 34, black hair, long coat with a hood, walks with a cane"
FONTS = Path(web.__file__).parent / "static" / "fonts"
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


def add_snippet(page: Page, name: str, text: str, **parts) -> dict:
    answer = page.request.post("/projects/Film/snippets", data={"name": name, "text": text} | parts)
    assert answer.ok, answer.text()
    return answer.json()["entry"]


# one_row: both groups side by side; cut: tags that are hidden or shortened; free: pixels behind the last button.
SHELF = """() => {
  const shelf = document.getElementById("shelf");
  const box = shelf.getBoundingClientRect();
  const names = [...shelf.querySelectorAll(".shelf-name")].map(name => name.getBoundingClientRect());
  const texts = [...shelf.querySelectorAll(".tags .tag > span:first-child")];
  const ends = [...shelf.querySelectorAll(".tag")].map(tag => tag.getBoundingClientRect().right);
  return {
    one_row: names[0].top === names[1].top,
    cut: texts.filter(text => !text.offsetWidth || text.scrollWidth > text.clientWidth).map(text => text.textContent),
    free: box.right - (names[0].left - box.left) - Math.max(...ends),
    height: box.height,
  };
}"""


def shelf_at(page: Page, width: int) -> dict:
    page.set_viewport_size({"width": width, "height": 900})
    page.evaluate("async () => { for (let i = 0; i < 3; i++) await new Promise(requestAnimationFrame); }")
    return page.evaluate(SHELF)


def narrowest_row(page: Page) -> int:
    """The smallest window width at which presets and snippets share a row; the entries need more than 1200 px."""
    below, width = 1200, 2600
    assert not shelf_at(page, below)["one_row"]
    assert shelf_at(page, width)["one_row"]
    while width - below > 1:
        middle = (below + width) // 2
        if shelf_at(page, middle)["one_row"]:
            width = middle
        else:
            below = middle
    return width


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


def cut_texts(elements):
    """The texts that are wider than the room inside the padding of their element; scrollWidth is rounded."""
    return elements.evaluate_all("""all => all.filter(element => {
      const text = document.createRange();
      text.selectNodeContents(element);
      const style = getComputedStyle(element);
      const room = element.getBoundingClientRect().width - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight)
        - parseFloat(style.borderLeftWidth) - parseFloat(style.borderRightWidth);
      return text.getBoundingClientRect().width > room + 0.05;
    }).map(element => element.textContent)""")


def test_the_tab_bar_fits_in_turkish(page):
    page.set_viewport_size({"width": 360, "height": 740})
    page.request.post("/language", form={"lang": "tr"})
    page.goto("/projects/Film/inbox")
    labels = page.locator(".tabbar .tab > span:not(.badge):not(.dot)")
    expect(labels).to_have_text(["Projeler", "Oluştur", "Gelen kutusu", "Galeri", "Diğer"])
    assert cut_texts(labels) == []


@pytest.mark.parametrize("lang", ["en", "de", "tr"])
def test_words_stay_inside_badge_and_button_on_a_phone(page, lang):
    page.set_viewport_size({"width": 360, "height": 800})
    page.request.post("/language", form={"lang": lang})
    page.goto("/projects")
    badge = page.locator(".project-foot .badge")
    expect(badge).to_be_visible()
    assert cut_texts(badge) == []
    page.goto("/projects/Film/gallery?path=Shots")
    page.locator("a[data-lightbox]").first.click()
    page.locator("[data-frame-save=last]").click()
    choices = page.locator(".frame-choices .btn")
    expect(choices).to_have_count(3)
    assert cut_texts(choices) == []


def test_a_long_reason_does_not_move_the_card(page, studio):
    page.request.post("/language", form={"lang": "de"})
    job = studio.app.state.jobs.create_job(JobRequest(
        project="Film", family="gpt-image-2.6", variant="sunburst", channel="standard", prompt="Lake", references=[],
        aspect="16:9", tier="Full HD"), "token")

    def cards(reason: str | None) -> list[float]:
        with studio.app.state.db.connect() as conn:
            conn.execute("UPDATE jobs SET status = 'failed', error_message = ? WHERE id = ?", (reason, job))
        page.goto("/projects/Film/generate")
        expect(page.locator("#last-job-line")).to_contain_text("Fehlgeschlagen")
        expect(page.locator(".last-job-reason")).to_have_count(1 if reason else 0)
        found = []
        for width in (1100, 1240, 1440, 1920):
            page.set_viewport_size({"width": width, "height": 900})
            assert no_sideways_scrolling(page), (width, reason)
            found.append(page.locator(".job-card").bounding_box()["y"])
        return found

    assert cards("The content filter of the service refused this prompt. " * 3) == cards(None)


@pytest.mark.parametrize("word", ["content_policy_violation_detected_in_reference_image_number_2", "x" * 3000],
                         ids=["error code", "3000 characters"])
def test_a_long_word_in_a_reason_breaks(page, studio, word):
    jobs = studio.app.state.jobs
    job = jobs.create_job(JobRequest(
        project="Film", family="gpt-image-2.6", variant="sunburst", channel="standard", prompt="Lake", references=[],
        aspect="16:9", tier="Full HD"), "token")
    with studio.app.state.db.connect() as conn:
        conn.execute("UPDATE jobs SET status = 'failed', error_message = ? WHERE id = ?", (word, job))
    for width in (360, 1100):
        page.set_viewport_size({"width": width, "height": 844})
        for url, reason in (("/projects/Film/generate", ".last-job-reason"), (f"/jobs/{job}", "#job-status .error")):
            page.goto(url)
            expect(page.locator(reason)).to_contain_text(word[:60])
            assert no_sideways_scrolling(page), (width, url)


# Opens each menu of the page and names those that are cut off by the window or squeezed.
BAD_MENUS = """() => {
  const bad = [], seen = [];
  for (const button of document.querySelectorAll("[data-chip] > .chip-button")) {
    if (!button.checkVisibility()) continue;
    button.click();
    const id = button.getAttribute("aria-controls");
    const box = document.getElementById(id).getBoundingClientRect();
    seen.push(id);
    if (box.left < 0 || box.right > document.documentElement.clientWidth || box.width < 100) {
      bad.push([id, box.left, box.right]);
    }
    button.click();
  }
  return { bad, seen };
}"""


@pytest.mark.parametrize("width", [360, 390, 768])
def test_every_menu_stays_in_the_window(page, many, width):
    page.set_viewport_size({"width": width, "height": 844})
    for lang in ("en", "de", "tr"):
        page.request.post("/language", form={"lang": lang})
        for kind in ("image", "video"):
            open_with_draft(page, draft(2, kind))
            found = page.evaluate(BAD_MENUS)
            assert found["bad"] == [], (lang, kind)
            assert {"model-panel", "limits-panel", "sent-panel", "library-sort-panel", "tier-panel"} <= set(found["seen"])
        page.goto("/projects/Film/gallery")
        page.locator(".tile.managed > input[type=checkbox]").first.check(force=True)
        found = page.evaluate(BAD_MENUS)
        assert found["bad"] == [], lang
        assert {"sort-panel", "density-panel", "size-panel", "move-panel"} <= set(found["seen"])


# The row with ratio, size and number of images ends at the bottom of the window or at the tab bar.
AT_THE_BOTTOM = """() => {
  const end = document.querySelector(".tabbar").offsetHeight ? document.querySelector(".tabbar").getBoundingClientRect().top
    : innerHeight;
  window.scrollBy(0, document.getElementById("output-row").getBoundingClientRect().bottom - end);
  return end;
}"""


@pytest.mark.parametrize("width, height", [(390, 844), (360, 740), (1240, 800)])
@pytest.mark.parametrize("kind", ["image", "video"])
def test_the_menus_below_the_prompt_open_where_they_fit(page, many, width, height, kind):
    page.set_viewport_size({"width": width, "height": height})
    open_with_draft(page, draft(2, kind))
    end = page.evaluate(AT_THE_BOTTOM)
    chips = page.locator("#output-row .chip:not([hidden])")
    assert chips.count() == 3
    for chip in chips.all():
        chip.locator(".chip-button").click()
        box = chip.locator(".chip-panel").bounding_box()
        assert box["y"] >= 0 and box["y"] + box["height"] <= end + 1, chip.get_attribute("data-chip")


@pytest.mark.parametrize("kind, name", [("image", "aspect"), ("video", "inputs")])
def test_a_menu_open_upwards_stays_there_with_the_arrow_keys(page, many, kind, name):
    page.set_viewport_size({"width": 1240, "height": 800})
    open_with_draft(page, draft(2, kind))
    page.evaluate(AT_THE_BOTTOM)
    page.locator(f"#output-row [data-chip={name}] .chip-button").click()
    page.locator(f"#output-row [name={name}]:checked").focus()
    with page.expect_response(re.compile("/model-fields")):
        page.keyboard.press("ArrowDown")
    page.wait_for_timeout(100)  # htmx settles 20 ms after the swap
    box = page.locator(f"#output-row [data-chip={name}] .chip-panel").bounding_box()
    assert box["y"] >= 0 and box["y"] + box["height"] <= 800


def test_an_empty_prompt_has_no_menu_with_the_text_sent(page):
    open_with_draft(page, {"prompt": "Lake", "references": [], "fields": {"kind": "image"}})
    counter = page.locator(".count-chip > .chip-button")
    counter.click()
    expect(page.locator("#sent-panel")).to_be_visible()
    page.locator("#prompt").evaluate("""field => {
      field.value = "";
      field.dispatchEvent(new Event("input", { bubbles: true }));
    }""")
    expect(page.locator("#sent-panel")).to_be_hidden()
    expect(counter).to_be_disabled()
    page.locator("#prompt").fill("Boat")
    expect(counter).to_be_enabled()


def test_the_tabs_of_the_library_fit_a_narrow_phone(page):
    page.set_viewport_size({"width": 320, "height": 700})
    for lang in ("en", "de", "tr"):
        page.request.post("/language", form={"lang": lang})
        page.goto("/projects/Film/generate?mode=video")
        assert no_sideways_scrolling(page), lang


def test_a_portrait_image_keeps_the_height_of_a_project_card(page, studio):
    for count in (1, 3, 4):
        project = create_project(studio.app.state.settings, f"Tall {count}")
        for number in range(count):
            make_image(project / "References" / f"{number}.png", size=(90, 1600))
    page.goto("/projects")
    page.wait_for_function("""[...document.querySelectorAll(".project-mosaic img")].every(image => image.naturalWidth)""")
    ratios = page.locator(".project-mosaic").evaluate_all(
        "all => all.map(one => one.getBoundingClientRect()).map(box => box.width / box.height)")
    assert ratios == [pytest.approx(1.6, abs=0.02)] * 4


def test_a_long_name_in_the_access_log_keeps_the_page_narrow(page, studio):
    with studio.app.state.db.connect() as conn:
        conn.execute("""INSERT INTO webtemp_access (ts, ip, filename, status, user_agent)
                        VALUES ('2026-12-19T10:00:00', '203.0.113.9', ?, 200, 'Agent')""", ("n" * 200 + ".png",))
    for width in (1440, 768, 390):
        page.set_viewport_size({"width": width, "height": 900})
        page.goto("/settings")
        expect(page.locator(".access-log")).to_contain_text("nnn")
        assert no_sideways_scrolling(page), width
        assert page.locator(".access-log td").nth(1).evaluate("""cell => {
          const text = document.createRange();
          text.selectNodeContents(cell);
          return text.getClientRects().length;
        }""") == 1, width  # the address stays in one line


@pytest.mark.parametrize("width", [360, 390])
def test_the_link_of_the_handover_test_stays_in_its_card(page, width):
    page.set_viewport_size({"width": width, "height": 844})
    page.goto("/settings")
    page.locator("#handover-test form button").click()
    link = page.locator("#handover-test a[target=_blank]")
    expect(link).to_contain_text("/webtemp/")
    card, text = page.locator("#handover-test").bounding_box(), link.bounding_box()
    assert text["x"] + text["width"] <= card["x"] + card["width"]
    assert no_sideways_scrolling(page)


@pytest.mark.parametrize("width", [360, 1440])
def test_a_long_project_name_keeps_every_page_narrow(page, studio, width):
    name = "n" * 64
    project = create_project(studio.app.state.settings, name)
    make_image(project / "References" / "a.png")
    (project.parent / ("u" * 80)).mkdir()
    page.set_viewport_size({"width": width, "height": 844})
    base = f"/projects/{name}"
    assert page.request.post(f"{base}/select").ok
    data = {"path": "References", "names": "a.png"}
    assert page.request.post(f"{base}/gallery/delete", form=data).ok
    for url in ("/projects", f"{base}/generate", f"{base}/generate?mode=video", f"{base}/inbox", f"{base}/gallery",
                f"{base}/trash", f"{base}/jobs", f"{base}/costs", "/costs", "/settings"):
        page.goto(url)
        assert no_sideways_scrolling(page), url


STATUSES = ("queued", "publishing", "submitting", "processing", "downloading", "completed", "failed", "unknown")


@pytest.mark.parametrize("width", [360, 390, 1200, 1440])
def test_the_rows_of_the_jobs_fit_the_window(page, studio, width):
    page.set_viewport_size({"width": width, "height": 844})
    jobs = [studio.app.state.jobs.create_job(JobRequest(
        project="Film", family="gpt-image-2.6", variant="sunburst", channel="standard", prompt="Night at the lake " * 9,
        references=[], aspect="16:9", tier="Full HD", count=4, estimated_cost=40_000), f"token-{number}")
        for number in range(len(STATUSES))]
    with studio.app.state.db.connect() as conn:
        conn.executemany("UPDATE jobs SET status = ?, finished_at = created_at WHERE id = ?", zip(STATUSES, jobs))
    for lang in ("en", "de", "tr"):
        page.request.post("/language", form={"lang": lang})
        page.goto("/projects/Film/jobs")
        expect(page.locator(".job-row")).to_have_count(len(STATUSES))
        cut = page.locator(".job-row > .status-chip").evaluate_all("all => all.filter(e => e.scrollWidth > e.clientWidth).length")
        assert cut == 0, lang
        for row in page.locator(".job-row").all():
            assert row.locator(".job-time").bounding_box()["height"] < 24, lang
            assert row.evaluate("row => row.scrollWidth <= row.clientWidth"), lang
        assert no_sideways_scrolling(page), lang


def test_the_notes_in_the_size_list_fit_a_phone(page):
    page.set_viewport_size({"width": 390, "height": 844})
    entry = draft(0, "image")
    entry["fields"] |= {"provider": "alibaba", "model": "qwen-image-2", "aspect": "21:9", "tier": "Full HD"}
    for lang in ("en", "de", "tr"):
        page.request.post("/language", form={"lang": lang})
        open_with_draft(page, entry)
        page.locator('[data-chip="tier"] > .chip-button').click()
        expect(page.locator("#tier-panel .tier-note")).to_have_count(2)
        assert no_sideways_scrolling(page), lang
        size = page.locator("#tier-panel label")
        assert size.evaluate("one => one.scrollWidth <= one.clientWidth"), lang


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


# Whether the last button (×) stands beside another entry of the bar and covers none.
CLEAR_BESIDE = """bar => {
  const boxes = [...bar.children].filter(child => child.offsetHeight).map(child => child.getBoundingClientRect());
  const clear = boxes.pop();
  const beside = boxes.filter(box => box.top < clear.bottom && box.bottom > clear.top);
  return beside.length > 0 && beside.every(box => box.right <= clear.left) && clear.right < bar.getBoundingClientRect().right;
}"""


@pytest.mark.parametrize("lang", ["en", "de", "tr"])
def test_the_selection_bar_keeps_its_cross_beside_the_rest_on_a_phone(page, studio, many, lang):
    state = studio.app.state
    add_result(state.db, studio.project)
    delete_images(state.settings, state.db, "Film", "References", ["r00.png"], state.clock())
    page.request.post("/language", form={"lang": lang})
    for place in ("trash", "gallery?path=References", "inbox"):
        page.goto(f"/projects/Film/{place}")
        page.locator(".tile input[type=checkbox]").first.check(force=True)
        for width in (360, 390, 430, 639):
            page.set_viewport_size({"width": width, "height": 800})
            assert page.locator(".selection-bar").evaluate(CLEAR_BESIDE), (place, width)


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


@pytest.mark.parametrize("lang", ["en", "de", "tr"])
def test_presets_and_snippets_share_a_row_while_all_fits(page, lang):
    page.goto("/projects/Film/generate")
    page.request.post("/language", form={"lang": lang})
    widths = (1100, 1240, 1440, 1680)
    rows = []
    for presets, snippets in (("", ""), ("Still Clip", "Fog Rain"), ("Poster Detail Story Night", "Ice Snow Sun")):
        for name in presets.split():
            add_preset(page, name)
        for name in snippets.split():
            add_snippet(page, name, f"text {name}")
        page.goto("/projects/Film/generate")
        found = [shelf_at(page, width) for width in widths + widths[::-1]]
        for one in found:
            assert one["free"] >= 0, found
            assert one["cut"] == []
            assert one["height"] < 50 or not one["one_row"]
        assert no_sideways_scrolling(page)
        assert found[:4] == found[:3:-1]  # the way to a width does not matter
        rows.append([one["one_row"] for one in found[:4]])
    assert rows[0][2:] == [True, True]
    assert rows[1][3] is True
    assert rows[2] == [False] * 4


def add_some(page: Page) -> None:
    for name in ("Film still", "Porträt"):
        add_preset(page, name)
    for name in ("Backlight", "Handheld camera"):
        add_snippet(page, name, f"text {name}")


def test_the_shared_row_ends_with_the_last_pixel(page):
    add_some(page)
    page.goto("/projects/Film/generate")
    edge = narrowest_row(page)
    assert 1 <= shelf_at(page, edge)["free"] < 2.5
    library = page.locator(".library")
    top = library.bounding_box()["y"]
    for width, one_row in ((edge - 1, False), (edge, True), (1100, False), (edge, True)):
        shelf_at(page, width)
        seen = page.evaluate(f"""async () => {{
          const seen = [];
          for (let i = 0; i < 8; i++) {{
            await new Promise(requestAnimationFrame);
            seen.push(JSON.stringify(({SHELF})()));
          }}
          return [...new Set(seen)];
        }}""")
        assert len(seen) == 1, seen
        assert (library.bounding_box()["y"] == top) is one_row
        assert page.evaluate(SHELF)["one_row"] is one_row
    add_snippet(page, "x", "one more")
    page.reload()
    assert not shelf_at(page, edge)["one_row"]


def test_two_rows_apply_in_the_same_frame(page):
    """A narrower window never paints a row that is too wide for it."""
    add_some(page)
    page.goto("/projects/Film/generate")
    edge = narrowest_row(page)
    assert shelf_at(page, edge)["one_row"]
    page.evaluate(f"""() => {{
      window.painted = [];
      addEventListener("resize", () => requestAnimationFrame(() => painted.push(({SHELF})().one_row)));
    }}""")
    shelf_at(page, edge - 100)
    painted = page.evaluate("painted")
    assert painted and not any(painted)


def test_the_line_beside_the_card_decides_too(page):
    add_some(page)
    page.goto("/projects/Film/generate")
    edge = narrowest_row(page)
    assert shelf_at(page, edge)["one_row"]
    handle = page.locator(".split-handle")
    handle.press("ArrowRight")
    assert not shelf_at(page, edge)["one_row"]
    handle.press("ArrowLeft")
    assert shelf_at(page, edge)["one_row"]

    page.evaluate(f"""() => {{
      const after = new MessageChannel(); // its message comes once the frame is painted
      const look = () => {{ after.port2.postMessage(0); requestAnimationFrame(look); }};
      window.painted = [];
      after.port1.onmessage = () => painted.push(({SHELF})().free);
      look();
    }}""")
    handle.press("Shift+ArrowRight")
    assert not shelf_at(page, edge)["one_row"]
    painted = page.evaluate("painted")
    assert painted and min(painted) >= 0


def test_measuring_leaves_focus_and_scroll_position(page, many):
    for number in range(9):
        add_preset(page, f"Preset number {number}")
    page.goto("/projects/Film/generate")
    shelf_at(page, 1440)
    page.locator("#preset-row [data-new]").focus()
    page.add_style_tag(content="html { overflow-anchor: none } .library { min-height: 2000px }")  # not in every browser
    page.evaluate("scrollTo(0, 5000)")
    before = page.evaluate("scrollY")
    assert before > 0
    page.evaluate("window.dispatchEvent(new Event('resize'))")
    assert page.evaluate("scrollY") == before
    for width in (2600, 1240):
        shelf_at(page, width)
        expect(page.locator("#preset-row [data-new]")).to_be_focused()


def test_the_fonts_of_the_page_count_without_an_event(page):
    """Also in a browser that does not report loadingdone."""
    waiting = []
    page.route(re.compile("jakarta-sans-latin-500"), waiting.append)
    page.add_init_script("""const listen = FontFaceSet.prototype.addEventListener;
      FontFaceSet.prototype.addEventListener = function (type, action) {
        if (type !== "loadingdone") listen.call(this, type, action);
      };""")
    add_some(page)
    page.goto("/projects/Film/generate", wait_until="domcontentloaded")
    edge = narrowest_row(page)
    assert shelf_at(page, edge)["one_row"]
    waiting[0].fulfill(path=FONTS / "jetbrains-mono-latin-500-normal.woff2")  # wider letters
    page.wait_for_function("document.fonts.status === 'loaded'")
    found = shelf_at(page, edge)
    assert (found["one_row"], found["cut"]) == (False, [])


def test_a_font_that_loads_late_counts(page):
    """Letters like į stand in a font file of their own, which the page asks for when it needs it."""
    waiting = []
    page.route(re.compile("jakarta-sans-latin-ext-500"), waiting.append)
    add_some(page)
    page.goto("/projects/Film/generate")
    page.locator("#snippet-row [data-new]").click()
    page.locator("#snippet-name").fill("į" * 20)
    page.locator("#snippet-text").fill("lake")
    page.locator("#snippet-dialog [type=submit]").click()
    added = page.locator("#snippet-row .tags .tag").last
    expect(added).to_contain_text("įį")
    edge, before = narrowest_row(page), added.bounding_box()["width"]
    assert shelf_at(page, edge)["one_row"]
    waiting[0].fulfill(path=FONTS / "jetbrains-mono-latin-ext-500-normal.woff2")  # į is much wider there
    page.wait_for_function("document.fonts.status === 'loaded'")
    found = shelf_at(page, edge)
    assert added.bounding_box()["width"] > before + 20
    assert (found["one_row"], found["cut"]) == (False, [])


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
