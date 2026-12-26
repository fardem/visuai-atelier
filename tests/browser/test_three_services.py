"""Balances, the card Services and the costs with three services and long texts, at every width and language."""

import re

import pytest
from playwright.sync_api import expect

from visuai_atelier.models.catalog import GROUPS
from visuai_atelier.projects import create_project
from visuai_atelier.service_choice import GROUPS_SETTING, set_active
from visuai_atelier.services import SERVICES, ServiceError

from .test_layout import no_sideways_scrolling
from .test_services import MIDDLES, Account, Service

pytestmark = pytest.mark.browser

LANGUAGES = ("en", "de", "tr")
LONG_NAME = "Autumn campaign of the harbour museum"
BALANCES = {"reapi": 123456.78, "kie": 123456.78, "beatapi": 1234.56}
TOPS = "parts => parts.map(part => Math.round(part.getBoundingClientRect().top))"


@pytest.fixture
def three(page, studio, vp9_clip):
    """Every service has a key and money, and the project has a long name."""
    app = studio.app
    app.state.db.set_settings({f"{service}.api_key": "sk-abcdefgh1234" for service in SERVICES})
    for service, balance in BALANCES.items():
        app.state.jobs.clients[service], app.state.accounts[service] = Service(vp9_clip), Account(balance=balance)
    create_project(app.state.settings, LONG_NAME)
    assert page.request.post(f"/projects/{LONG_NAME}/select").ok
    return app


def go(page, path: str) -> None:
    page.goto(path)
    page.wait_for_load_state("networkidle")


@pytest.mark.parametrize("width", [360, 390, 768, 1024, 1099, 1100, 1240, 1279, 1280, 1439, 1440, 1535, 1536, 1680])
def test_project_and_balances_stand_in_one_line(page, three, width):
    page.set_viewport_size({"width": width, "height": 900})
    for lang in LANGUAGES:
        page.request.post("/language", form={"lang": lang})
        go(page, f"/projects/{LONG_NAME}/generate")
        expect(page.locator(".topbar .balance-service b")).to_have_text(["$123.46", "$617.28", "$1234.56"])
        assert no_sideways_scrolling(page), lang
        boxes = [page.locator(f".topbar {part}").first.bounding_box() for part in (".project-chip", ".balance")]
        middles = [box["y"] + box["height"] / 2 for box in boxes]
        assert abs(middles[0] - middles[1]) <= 2, (lang, middles)
        assert boxes[1]["height"] <= 50 and boxes[0]["x"] + boxes[0]["width"] <= boxes[1]["x"], (lang, boxes)


@pytest.mark.parametrize("width", [390, 768, 1024, 1240, 1280, 1440, 1680])
def test_the_card_services_and_the_costs(page, three, width):
    page.set_viewport_size({"width": width, "height": 900})
    three.state.db.set_setting(GROUPS_SETTING, {key: "beatapi" for key, _, _ in GROUPS})
    for lang in LANGUAGES:
        page.request.post("/language", form={"lang": lang})
        go(page, "/settings")
        heads = page.locator(".service-head")
        expect(heads).to_have_count(3)
        assert no_sideways_scrolling(page), lang
        if width >= 768:
            for head in heads.all():
                middles = head.evaluate(MIDDLES)
                assert max(middles) - min(middles) <= 1, (lang, middles)
            ticks = heads.locator("label.check").evaluate_all("all => all.map(tick => tick.getBoundingClientRect().left)")
            assert max(ticks) - min(ticks) <= 1, (lang, ticks)
        go(page, f"/projects/{LONG_NAME}/costs")
        balances = page.locator(".cost-cards > *").filter(has_text="$")
        assert no_sideways_scrolling(page), lang
        tops = page.locator(".cost-cards > *").evaluate_all(TOPS)
        assert balances.count() >= 3 and len(set(tops)) == (1 if width >= 1000 else 2), (lang, tops)


def add_costs(app) -> None:
    """Three jobs of the project with long model names and large amounts, one for each service."""
    with app.state.db.connect() as conn:
        for number, (service, model, channel) in enumerate((
                ("reapi", "grok-imagine-video-1.5-official", "official"),
                ("kie", "flux-3/klein-text-to-image", "standard"),
                ("beatapi", "gpt-image-2.6-sunburst-beta", "standard"))):
            conn.execute(
                """INSERT INTO jobs (id, client_token, project, family, variant, service, model_id, channel, prompt,
                       references_json, options_json, aspect, tier, target_width, target_height, count, status, cost,
                       created_at)
                   VALUES (?, ?, ?, 'f', 'v', ?, ?, ?, 'p', '[]', '{}', '16:9', 'Full HD', 1920, 1080, 1, 'completed',
                       1234567000, '2026-12-17T10:00:00+00:00')""",
                (f"c{number}", f"c{number}", LONG_NAME, service, model, channel))


@pytest.mark.parametrize("width", [360, 390])
def test_the_amounts_are_in_the_window_on_a_phone(page, three, width):
    add_costs(three)
    page.set_viewport_size({"width": width, "height": 844})
    for lang in LANGUAGES:
        page.request.post("/language", form={"lang": lang})
        for path in (f"/projects/{LONG_NAME}/costs", "/costs"):
            go(page, path)
            amounts = page.locator("tr:is(.cost, .total) > :last-child")
            expect(amounts).to_have_text(["$1234.567"] * 3 + ["$3703.701"])
            ends = amounts.evaluate_all("cells => cells.map(cell => cell.getBoundingClientRect().right)")
            assert max(ends) <= width and no_sideways_scrolling(page), (lang, path, ends)
            cards = page.locator(".cost-amount").evaluate_all("all => all.map(p => p.scrollWidth - p.clientWidth)")
            assert max(cards) <= 0, (lang, path, cards)


def test_a_project_name_without_spaces_fits_on_a_phone(page, studio):
    name = "Autumn_campaign_of_the_harbour_museum_2026_interiors_at_night"
    create_project(studio.app.state.settings, name)
    page.set_viewport_size({"width": 360, "height": 844})
    go(page, f"/projects/{name}/costs")
    assert no_sideways_scrolling(page)


@pytest.mark.parametrize("width", [1440, 1535])
def test_the_header_keeps_one_line_beside_a_scrollbar_and_a_full_inbox(page, three, width):
    page.set_viewport_size({"width": width, "height": 900})
    for lang in LANGUAGES:
        page.request.post("/language", form={"lang": lang})
        go(page, f"/projects/{LONG_NAME}/generate")
        expect(page.locator(".topbar .balance-service b")).to_have_text(["$123.46", "$617.28", "$1234.56"])
        page.add_style_tag(content=".topbar { width: calc(100% - 15px); }")
        page.locator(".topbar .inbox-count").evaluate("badge => { badge.textContent = '128'; badge.hidden = false; }")
        middles = page.locator(".topbar").evaluate(MIDDLES)
        assert max(middles) - min(middles) <= 2, (lang, middles)


def test_without_a_service_the_header_says_what_is_missing(page, studio):
    page.set_viewport_size({"width": 1440, "height": 900})
    for service in SERVICES:
        set_active(studio.app.state.db, service, False)
    go(page, "/settings")
    expect(page.locator(".topbar .balance-label")).to_be_visible()


def test_a_refusal_shows_on_the_open_page_and_a_success_ends_it(page, studio, problems):
    page.goto("/projects/Film/generate")
    warning = page.locator("#model-row [data-warning]")
    expect(page.locator("#price > span").first).to_contain_text("$")
    expect(warning).to_have_count(0)
    page.locator("textarea[name=prompt]").fill("F1 at the harbour")
    studio.reapi.submit_error = studio.kie.submit_error = ServiceError(200, 80007, "The model is no longer available.")
    page.keyboard.press("Control+Enter")
    expect(warning).to_contain_text("refused the last job")
    expect(page.locator("textarea[name=prompt]")).to_have_value("F1 at the harbour")
    studio.reapi.submit_error = studio.kie.submit_error = None
    expect(page.locator(".job-card button[type=submit]")).to_be_enabled()
    page.locator("textarea[name=prompt]").press("Control+Enter")
    expect(page.locator("#last-job-line")).to_contain_text("Done")
    expect(warning).to_have_count(0)


def test_low_stays_low_over_beatapi_and_google(page, three):
    def pick(chip: str, label: str) -> None:
        page.locator(f'[data-chip="{chip}"] > .chip-button').click()
        with page.expect_response(re.compile("/model-fields")):
            page.locator(f'[data-chip="{chip}"] .chip-panel label', has_text=label).click()
        page.keyboard.press("Escape")

    quality = page.locator('[data-chip="quality"] .chip-value')
    go(page, f"/projects/{LONG_NAME}/generate")
    page.locator('[data-chip="quality"] > .chip-button').click()
    page.locator('[data-chip="quality"] .chip-panel label').get_by_text("low", exact=True).click()
    page.keyboard.press("Escape")
    for chip, there, back in (("service", "BeatAPI", "kie.ai"), ("model", "Google", "OpenAI")):
        pick(chip, there)
        expect(quality).to_have_count(0)
        pick(chip, back)
        expect(quality).to_have_text("low")
    pick("model", "Google")
    page.wait_for_timeout(600)  # the draft is written every 300 ms
    page.reload()
    page.wait_for_function("window.atelierCard && !atelierCard.loading")
    expect(quality).to_have_count(0)
    pick("model", "OpenAI")
    expect(quality).to_have_text("low")


def test_the_header_does_not_jump_while_the_balances_load(page, three):
    waiting = []
    page.route("**/balance", waiting.append)
    page.goto(f"/projects/{LONG_NAME}/generate")
    expect(page.locator(".topbar .balance-service")).to_have_count(3)
    before = page.locator(".topbar").bounding_box()
    waiting[0].continue_()
    expect(page.locator(".topbar .balance")).to_contain_text("$")
    assert page.locator(".topbar").bounding_box() == before
