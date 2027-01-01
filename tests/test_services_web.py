"""Several services: preselection per model group, the service chip, prices, balance and the card Services."""

import os
import re
import threading
import time
from dataclasses import replace
from types import SimpleNamespace

import pytest

from visuai_atelier import main
from visuai_atelier.connections import CONNECTORS
from visuai_atelier.main import create_app
from visuai_atelier.projects import create_project
from visuai_atelier.models import ADAPTERS_BY_SERVICE, KIE_ADAPTERS
from visuai_atelier.models.catalog import GROUPS
from visuai_atelier.service_check import FINDINGS
from visuai_atelier.service_choice import (DEFAULT_SETTING, GROUPS_SETTING, PRESELECTED, group_services,
                                           services_by_group, set_active)
from visuai_atelier.services import SERVICES, AccountError, KeyConfig, Service, ServiceError, TaskState
from visuai_atelier.web import generate as generate_module

from .conftest import make_settings, signed_in
from .test_generate_web import FakeMcp, checked, form, generate, radio_values, text_of, wait_final
from .test_jobs import CDN, FakeClient
from .test_settings_web import open_dialogs, service_block, setup_dialog, tick

KIE_KEY = "kie-abcdefgh5678"
KIE_URL = "https://api.kie.ai"


def client(credits=10):
    return FakeClient(states=[TaskState("completed", [f"{CDN}/0.png"], credits)])


@pytest.fixture
def both(tmp_path, clock):
    """Signed in, both services with a key."""
    settings = make_settings(tmp_path)
    project = create_project(settings, "Film")
    reapi, kie = client(), client(4)
    accounts = SimpleNamespace(reapi=FakeMcp(), kie=FakeMcp(credits=6, balance=1046.22))
    app = create_app(settings, clock, connections={"reapi": (reapi, accounts.reapi), "kie": (kie, accounts.kie)})
    with signed_in(app) as web:
        web.post("/projects/Film/select")
        yield SimpleNamespace(client=web, app=app, db=app.state.db, project=project, reapi=reapi, kie=kie,
                              accounts=accounts, settings=settings)


def choose(both, everything="", **groups):
    """Assign groups as a click in the card does; `everything` first gives all groups to one service."""
    values = {key: everything for key, _, _ in GROUPS if everything}
    values |= {key.replace("_", "-"): value for key, value in groups.items()}
    response = both.client.post("/settings/services/choice", data={f"group-{key}": v for key, v in values.items()})
    assert response.status_code == 204


def choice_card(both) -> str:
    page = both.client.get("/settings").text
    return page[page.index('id="service-choice"'):page.index('id="account"')]


def assigned(card: str) -> dict[str, str]:
    """Group → service of the checked tag; fails if a group is checked twice."""
    found = re.findall(r'name="group-([\w-]+)" value="(\w+)" checked', card)
    assert len(found) == len(dict(found))
    return dict(found)


def fields(both, **query):
    response = both.client.get("/projects/Film/model-fields", params=query)
    assert response.status_code == 200
    return response.text


def nano(**query):
    return {"provider": "google", "model": "nano-banana-3"} | query


def test_every_registry_has_the_same_services_in_the_same_order():
    # the order decides which service is taken when neither the assigned nor the chosen one takes the job
    assert [list(registry) for registry in (CONNECTORS, ADAPTERS_BY_SERVICE, FINDINGS)] == [list(SERVICES)] * 3


def test_first_start_uses_reapi_and_the_preselected_services(both):
    services = group_services(both.db)
    assert len(services) == len(GROUPS)
    assert {key: service for key, service in services.items() if service != "reapi"} == {
        "vidu": "kie", "grok": "kie",
        "kling-video": "beatapi", "happywan": "beatapi", "veo": "kie", "gemini-omni": "beatapi"}
    page = both.client.get("/projects/Film/generate").text
    assert radio_values(page, "service") == ["reapi", "kie"] and checked(page, "service") == "reapi"


def test_a_stored_choice_goes_before_the_preselection(both):
    assert group_services(both.db)["gemini-omni"] == "beatapi"
    both.db.set_setting(GROUPS_SETTING, {"gemini-omni": "kie"})
    assert group_services(both.db)["gemini-omni"] == "kie"


def test_each_group_has_its_own_service(both):
    choose(both, "kie", gpt_image="reapi")
    assert checked(both.client.get("/projects/Film/generate").text, "service") == "reapi"
    assert checked(fields(both, **nano()), "service") == "kie"
    choose(both, "reapi", nano_banana="kie")
    assert checked(fields(both, **nano()), "service") == "kie"
    assert checked(fields(both, provider="alibaba", model="z-image"), "service") == "reapi"


def test_last_job_does_not_change_the_preselection(both):
    job = wait_final(both.app, generate(both, model="nano-banana-3", provider="google", service="kie"))
    assert job["service"] == "kie" and both.reapi.submits == []
    page = both.client.get("/projects/Film/generate").text
    assert checked(page, "model") == "nano-banana-3" and checked(page, "service") == "reapi"
    assert "service" not in both.db.get_setting("ui.last_generation")


def test_choice_by_hand_lasts_within_the_model_group(both):
    text = fields(both, **nano(service="kie", service_for="nano-banana"))
    assert checked(text, "service") == "kie" and 'name="service_for" value="nano-banana"' in text
    text = fields(both, provider="google", model="nano-banana-2.1", service="kie", service_for="nano-banana")
    assert checked(text, "service") == "kie"
    text = fields(both, provider="alibaba", model="z-image", service="kie", service_for="nano-banana")
    assert checked(text, "service") == "reapi" and 'name="service_for" value=""' in text


def test_preselected_service_is_not_taken_for_a_choice_by_hand(both):
    choose(both, "kie")
    text = fields(both, **nano(service="reapi", service_for=""))
    assert checked(text, "service") == "kie"


def test_switched_off_service_is_not_offered(both):
    choose(both, "kie")
    set_active(both.db, "kie", False)
    text = fields(both, **nano())
    assert checked(text, "service") == "reapi"
    assert radio_values(text, "service") == ["reapi"] and 'data-offered="reapi kie beatapi"' in text
    response = both.client.post("/projects/Film/generate", data=form(service="kie"))
    assert response.status_code == 409 and "This service does not take the job" in response.text
    assert both.kie.submits == [] and both.reapi.submits == []


def test_model_missing_at_the_assigned_service_uses_the_other(both):
    choose(both, "kie")
    text = fields(both, provider="minimax", model="minimax-h3-image:highspeed")
    assert radio_values(text, "service") == ["reapi"] and checked(text, "service") == "reapi"
    response = both.client.post("/projects/Film/generate", data=form(
        provider="minimax", model="minimax-h3-image:highspeed", service="kie"))
    assert response.status_code == 400 and both.kie.submits == []


def test_model_without_a_usable_service_cannot_be_sent(both):
    set_active(both.db, "reapi", False)
    text = fields(both, provider="alibaba", model="z-image-pro")
    assert re.search(r'Z-Image Pro is offered by reAPI only\.[^<]*<a href="/settings#service-reapi">', text)
    assert re.search(r'<button type="submit"[^>]*\bdisabled\b', text)
    assert "is offered by" not in fields(both, provider="alibaba", model="z-image")


def test_a_model_without_a_usable_service_has_no_service_menu(both):
    set_active(both.db, "reapi", False)
    text = fields(both, provider="alibaba", model="z-image-pro")
    assert 'id="service-panel"' not in text and 'type="radio" name="service"' not in text
    assert '<input type="hidden" name="service" value="reapi"' in text and 'data-offered="reapi"' in text
    assert "Z-Image Pro is offered by reAPI only." in text


def test_form_without_a_service_is_refused(both):
    data = form()
    del data["service"]
    response = both.client.post("/projects/Film/generate", data=data)
    assert response.status_code == 400 and both.reapi.submits == [] and both.kie.submits == []


def test_draft_from_an_older_version_gets_the_preselection(both):
    choose(both, "kie", gpt_image="kie")
    draft = {"provider": "openai", "model": "gpt-image-2.6:sunburst", "channel": "official", "quality": "max",
             "complexity": "high", "aspect": "16:9", "tier": "Full HD", "count": "2"}
    text = fields(both, **draft)
    assert checked(text, "service") == "kie" and checked(text, "quality") == "max"
    assert 'name="channel" value="standard"' in text and 'type="radio" name="channel"' not in text


def test_channels_belong_to_reapi(both):
    both_channels = fields(both, provider="openai", model="gpt-image-2.6:flare", channel="official")
    assert checked(both_channels, "channel") == "official"
    assert "quality" not in fields(both, provider="openai", model="gpt-image-2.5:flare", service="kie",
                                   service_for="gpt-image")


def test_estimate_shows_both_prices(both):
    text = both.client.post("/projects/Film/estimate", data=form(
        provider="google", model="nano-banana-3", service="kie", count="2")).text
    assert "≈ $0.060" in text and 'name="estimated_cost" value="60000"' in text  # two tasks of 6 credits
    assert 'data-service-price="reapi">≈ $0.020<' in text
    assert 'data-service-price="kie">≈ $0.060<' in text


def test_estimate_failure_of_one_service_keeps_the_other(both):
    both.accounts.reapi.error = AccountError("down")
    text = both.client.post("/projects/Film/estimate", data=form(
        provider="google", model="nano-banana-3", service="kie")).text
    assert "≈ $0.030" in text and 'data-service-price="reapi">Price unknown<' in text


def cost_row(page: str) -> list[str]:
    """The cells of the only row in the table of the costs page."""
    [row] = re.findall(r'<tr class="cost">(.*?)</tr>', page, re.S)
    return [text_of(cell) for cell in re.findall(r"<td.*?</td>", row, re.S)]


def test_kie_job_from_form_to_costs(both):
    job = wait_final(both.app, generate(both, provider="google", model="nano-banana-3", service="kie",
                                        estimated_cost="30000"))
    assert (job["status"], job["cost"], job["estimated_cost"]) == ("completed", 20_000, 30_000)
    page = both.client.get(f"/jobs/{job['id']}").text
    assert "kie.ai" in page and "$0.020" in page and "Channel" not in page
    assert "kie.ai" in both.client.get("/projects/Film/jobs").text
    costs = both.client.get("/projects/Film/costs").text
    assert cost_row(costs) == ["2026-12", "kie.ai", "nano-banana-3 Jobs: 1", "—", "1", "$0.020"]
    path = job["results"][0]["inbox_path"]
    details = both.client.get("/projects/Film/details", params={"path": path, "from": "inbox"}).text
    assert "<dd>kie.ai</dd>" in details and "<dd>$0.020</dd>" in details


def test_repeat_uses_the_service_of_the_job(both):
    job_id = generate(both, provider="google", model="nano-banana-3", service="kie")
    assert checked(both.client.get(f"/projects/Film/generate?from={job_id}").text, "service") == "kie"


def test_same_token_at_another_service_is_refused(both):
    generate(both, provider="google", model="nano-banana-3", service="kie")
    response = both.client.post("/projects/Film/generate", data=form(provider="google", model="nano-banana-3"))
    assert response.status_code == 409 and both.reapi.submits == []


def test_balance_of_each_service(both):
    text = both.client.get("/balance").text
    assert "reAPI <b>$19.92</b>" in text and "kie.ai <b>$5.23</b>" in text
    both.app.state.balance_cache.clear()
    both.accounts.kie.error = AccountError("down")
    text = both.client.get("/balance").text
    assert "reAPI <b>$19.92</b>" in text and "kie.ai <b>—</b>" in text
    set_active(both.db, "kie", False)
    assert "kie.ai" not in both.client.get("/balance").text


def test_the_header_asks_the_services_at_the_same_time(both):
    together = threading.Barrier(2, timeout=5)  # breaks when one service is asked after the other

    def balance():
        together.wait()
        return 1000

    both.accounts.reapi.get_balance = both.accounts.kie.get_balance = balance
    text = both.client.get("/balance").text
    assert "reAPI <b>$1.00</b>" in text and "kie.ai <b>$5.00</b>" in text


def test_hover_text_of_the_balance_names_credits_and_dollars(both):
    text = both.client.get("/balance").text
    assert 'title="reAPI: 19\u202f921 credits ($19.92)&#10;kie.ai: 1\u202f046.22 credits ($5.23)"' in text
    both.app.state.balance_cache.clear()
    both.accounts.kie.error = AccountError("down")
    assert 'credits ($19.92)&#10;kie.ai: —"' in both.client.get("/balance").text


def test_settings_show_what_is_left_at_each_service(both):
    both.db.set_settings({"reapi.api_key": "key-reapi", "kie.api_key": "key-kie"})
    page = both.client.get("/settings").text
    assert both.accounts.reapi.balance_calls == 0  # the page does not wait for the services
    for service, credits, amount in (("reapi", "19\u202f921 credits", "$19.92"), ("kie", "1\u202f046.22 credits", "$5.23")):
        assert f'hx-get="/settings/services/{service}/balance"' in service_block(page, service)
        assert (both.client.get(f"/settings/services/{service}/balance").text.strip()
                == f"<span>{credits}</span> <b>{amount}</b>")
    set_active(both.db, "kie", False)
    assert "/services/kie/balance" in both.client.get("/settings").text  # the money is still there
    assert both.client.get("/settings/services/other/balance").status_code == 404


def test_settings_say_when_the_balance_is_not_available(both):
    both.accounts.kie.error = AccountError("down")
    text = both.client.get("/settings/services/kie/balance").text
    assert "Balance not readable" in text and "“Test connection” shows the reason" in text


def test_settings_show_no_balance_without_a_key(client):
    assert "/balance" not in re.sub(r'hx-get="/balance"', "", client.get("/settings").text)


# --- settings ---------------------------------------------------------------------------


def test_kie_key_is_saved_tested_and_removed(tmp_path, clock):
    configs = []

    def factory(config):
        configs.append(config)
        return (client(), FakeMcp(balance=1046.22)) if config.has_key else (None, None)

    with signed_in(create_app(make_settings(tmp_path), clock, factories={"kie": factory})) as web:
        tested = web.post("/settings/services/kie/test", data={"api_key": KIE_KEY, "base_url": KIE_URL}).text
        assert "Connected: balance $5.23" in tested
        assert web.app.state.jobs.clients["kie"] is None
        saved = web.post("/settings/services/kie", data={"api_key": KIE_KEY, "base_url": KIE_URL}).text
        assert "••••5678" in saved and KIE_KEY not in saved and "Connected: balance $5.23" in saved
        assert web.app.state.jobs.clients["kie"] is not None and web.app.state.jobs.clients["reapi"] is None
        web.post("/settings/services/kie/active", data={"active": "0"})
        off = web.post("/settings/services/kie", data={"base_url": KIE_URL}).text
        assert "••••5678" in off and web.app.state.db.get_setting("kie.active") is False
        web.post("/settings/services/kie", data={"remove_key": "1"})
        assert web.app.state.jobs.clients["kie"] is None and web.app.state.db.get_setting("kie.active") is False
        assert KIE_KEY not in web.get("/settings").text


def test_kie_error_does_not_show_the_key(tmp_path, clock):
    error = AccountError(f"bad key {KIE_KEY}")
    factories = {"kie": lambda config: (client(), FakeMcp(error=error)) if config.has_key else (None, None)}
    with signed_in(create_app(make_settings(tmp_path), clock, factories=factories)) as web:
        text = web.post("/settings/services/kie/test", data={"api_key": KIE_KEY, "base_url": KIE_URL}).text
        assert "bad key ••••" in text and KIE_KEY not in text


def test_kie_address_must_be_safe(both):
    response = both.client.post("/settings/services/kie", data={"api_key": KIE_KEY, "base_url": "http://10.0.0.1"})
    assert response.status_code == 400 and response.text.count("The address must start with https://") == 1
    assert both.db.get_setting("kie.api_key") is None


def test_unknown_service_is_404(both):
    assert both.client.post("/settings/services/other", data={}).status_code == 404
    assert both.client.post("/settings/services/other/test", data={}).status_code == 404


def test_running_job_blocks_only_its_own_service(both):
    both.app.state.factories.update(reapi=lambda config: (None, None), kie=lambda config: (None, None))
    both.kie.states = [ServiceError(0, message="offline")]
    generate(both, provider="google", model="nano-banana-3", service="kie")
    assert both.client.post("/settings/services/kie", data={"remove_key": "1"}).status_code == 409
    assert both.client.post("/settings/services/reapi", data={"remove_key": "1"}).status_code == 200


def test_choice_card_shows_every_group_at_each_service(both):
    choose(both, seedream="kie", wan="kie")
    card = choice_card(both)
    # kie.ai has no model of Muse Image and Seedance, BeatAPI none of Wan Image, Z-Image, FLUX, Veo and Vidu
    assert card.count('type="radio"') == 3 * len(GROUPS) - 7 and "<select" not in card
    services = assigned(card)
    assert set(services) == {key for key, _, _ in GROUPS}
    assert {key for key, service in services.items() if service == "kie"} == {
        "seedream", "wan", "veo", "vidu", "grok"}
    counts = dict(re.findall(r'data-count-of="(\w+)">(\d+) groups<', card))
    assert counts == {"reapi": str(len(GROUPS) - 8), "kie": "5", "beatapi": "3"}


def test_a_single_group_is_named_in_the_singular(both):
    choose(both, vidu="reapi", veo="reapi")
    count = re.search(r'data-one="([^"]+)" data-many="([^"]+)" data-count-of="kie">([^<]+)<', choice_card(both))
    assert count.groups() == ("1 group", "{n} groups", "1 group")


def test_tags_belong_to_their_own_form(both):
    card = choice_card(both)
    form = card[card.index('<form id="choice-form"'):card.index("</form>")]
    assert "<input" not in form and "<dialog" not in card
    assert card.count('form="choice-form"') == card.count('type="radio"')


def test_choice_changes_only_what_it_names(both):
    choose(both, seedream="kie")
    choose(both, veo="kie", wan="other")
    services = group_services(both.db)
    assert (services["seedream"], services["veo"], services["wan"]) == ("kie", "kie", "reapi")


def test_settings_from_before_the_cards_change_keep_their_effect(both):
    both.db.set_setting(DEFAULT_SETTING, "kie")
    both.db.set_setting(GROUPS_SETTING, {"gpt-image": "reapi", "wan": "gone"})
    # the Muse groups are preselected there, and kie.ai has no Seedance
    at_reapi = {"gpt-image", "muse-image", "muse-video", "seedance"}
    assert {key for key, service in group_services(both.db).items() if service == "reapi"} == at_reapi
    choose(both, veo="reapi")
    assert {key for key, service in group_services(both.db).items() if service == "reapi"} == at_reapi | {"veo"}


def test_a_service_chosen_for_all_groups_stays_for_the_groups_it_had(both):
    both.db.set_setting(DEFAULT_SETTING, "kie")
    services = group_services(both.db)
    assert (services["kling-video"], services["happywan"], services["veo"]) == ("kie", "kie", "kie")
    assert services["muse-image"] == "reapi"


def test_a_new_group_starts_at_its_preselected_service(both, monkeypatch):
    both.db.set_setting(DEFAULT_SETTING, "reapi")
    both.db.set_setting(GROUPS_SETTING, {"seedream": "reapi"})
    for group in ("seedream", "qwen"):
        monkeypatch.setitem(PRESELECTED, group, "kie")
    services = group_services(both.db)
    assert (services["seedream"], services["qwen"], services["wan"]) == ("reapi", "kie", "reapi")
    choose(both, qwen="reapi")
    assert group_services(both.db)["qwen"] == "reapi"


def test_a_group_goes_only_to_a_service_that_has_one_of_its_models(both, monkeypatch):
    for family in [family for family in KIE_ADAPTERS if family.startswith("doubao-seedream-")]:
        monkeypatch.delitem(KIE_ADAPTERS, family)
    monkeypatch.setitem(PRESELECTED, "seedream", "kie")
    assert services_by_group()["seedream"] == ["reapi", "beatapi"]
    assert services_by_group()["vidu"] == ["reapi", "kie"] and services_by_group()["veo"] == ["reapi", "kie"]
    choose(both, "kie")
    assert {key for key, service in group_services(both.db).items() if service == "reapi"} == {
        "seedream", "muse-image", "seedance"}
    assert re.findall(r'name="group-seedream" value="(\w+)"', choice_card(both)) == ["reapi", "beatapi"]


def test_the_tick_says_which_service_takes_jobs(both):
    both.db.set_settings({"reapi.api_key": "key-reapi", "kie.api_key": "key-kie"})
    set_active(both.db, "kie", False)
    page = both.client.get("/settings").text
    assert tick(page, "reapi") == "checked" and tick(page, "kie") == ""


def test_choice_card_names_models_that_a_service_does_not_have(both):
    tags = dict(re.findall(r'<label class="tag" title="([^"]+)"><input type="radio" name="group-([\w-]+)"', choice_card(both)))
    assert tags == {
        "Not at reAPI: FLUX 3 Klein": "flux",
        "Not at kie.ai: MiniMax H3 Highspeed": "minimax",
        "Not at kie.ai: Z-Image Pro": "z-image",
        "Not at kie.ai: FLUX 3.1 Image, FLUX 3 Video": "flux",
        "Not at kie.ai: Veo 3.1 Quality": "veo",
        "Not at BeatAPI: Seedream 5.0 Flash": "seedream",
        "Not at BeatAPI: Qwen Image 3.0 Pro, Qwen Image 3.0, Qwen Image 2": "qwen",
        "Not at BeatAPI: PixVerse V6": "pixverse",
    }


# --- BeatAPI ----------------------------------------------------------------------------


@pytest.fixture
def three(tmp_path, clock):
    """Signed in, all services with a key."""
    settings = make_settings(tmp_path)
    create_project(settings, "Film")
    clients = SimpleNamespace(reapi=client(), kie=client(4), beatapi=client(0.025))
    accounts = SimpleNamespace(reapi=FakeMcp(), kie=FakeMcp(credits=6, balance=1046.22),
                               beatapi=FakeMcp(credits=0.025, balance=12.345))
    app = create_app(settings, clock, connections={key: (getattr(clients, key), getattr(accounts, key))
                                                   for key in SERVICES})
    with signed_in(app) as web:
        web.post("/projects/Film/select")
        yield SimpleNamespace(client=web, app=app, db=app.state.db, clients=clients, accounts=accounts)


def test_a_job_at_beatapi_from_form_to_costs(three):
    job = wait_final(three.app, generate(three, provider="google", model="nano-banana-3", service="beatapi",
                                         estimated_cost="25000"))
    assert (job["status"], job["cost"], job["model_id"]) == ("completed", 25_000, "nano-banana-3-beta")
    assert three.clients.beatapi.submits[0]["resolution"] == "2K" and three.clients.reapi.submits == []
    costs = three.client.get("/projects/Film/costs").text
    assert cost_row(costs) == ["2026-12", "BeatAPI", "nano-banana-3-beta standard · Jobs: 1", "standard", "1", "$0.025"]


def test_channels_of_beatapi(three):
    page = fields(three, provider="openai", model="gpt-image-2.6:flare", service="beatapi", service_for="gpt-image",
                  channel="official")
    assert radio_values(page, "channel") == ["standard", "official"] and checked(page, "quality") == "max"
    page = fields(three, provider="openai", model="gpt-image-2.6:flare", service="beatapi", service_for="gpt-image")
    assert checked(page, "channel") == "standard" and 'name="quality"' not in page


def test_a_quality_chosen_by_hand_survives_a_service_without_it(three):
    model = {"provider": "openai", "model": "gpt-image-2.6:flare", "service_for": "gpt-image", "quality": "low"}
    page = fields(three, **model, service="beatapi")
    assert '<input type="hidden" name="quality" value="low" data-kept>' in page and 'type="radio" name="quality"' not in page
    page = fields(three, **model, service="kie")
    assert checked(page, "quality") == "low" and 'type="hidden" name="quality"' not in page
    three.client.post("/projects/Film/estimate", data=form(**model, service="beatapi"))
    assert three.accounts.kie.estimates[-1][1]["input"]["quality"] == "low"
    assert "quality" not in three.accounts.beatapi.estimates[-1][1]


def test_the_balance_of_beatapi_is_in_dollars(three):
    text = three.client.get("/balance").text
    assert "BeatAPI <b>$12.35</b>" in text and '($5.23)&#10;BeatAPI: $12.35"' in text
    assert three.client.get("/settings/services/beatapi/balance").text.strip() == "<b>$12.35</b>"


def test_the_place_of_the_balance_is_kept_while_it_loads(three):
    page = three.client.get("/projects/Film/generate").text
    place = page[page.index('<span class="balance"'):]
    assert re.findall(r'<span class="balance-service">([^<]+) <b>…</b></span>', place) == ["reAPI", "kie.ai", "BeatAPI"]


def test_a_job_of_veo_fast_at_beatapi_opens_and_repeats_with_veo_lite(three):
    three.clients.reapi.submit_video = three.clients.reapi.submit_image
    job = wait_final(three.app, generate(three, kind="video", provider="google", model="veo-3.1:lite", service="reapi",
                                         tier="720p", duration="8", inputs="frames"))
    with three.db.connect() as conn:
        conn.execute("UPDATE jobs SET variant = 'fast', service = 'beatapi', model_id = 'veo-3.1-fast'")
        conn.execute("UPDATE job_tasks SET service = 'beatapi'")
    for address in (f"/jobs/{job['id']}", "/projects/Film/jobs", "/projects/Film/costs", "/projects/Film/inbox"):
        assert three.client.get(address).status_code == 200, address
    page = three.client.get(f"/projects/Film/generate?from={job['id']}").text
    assert (checked(page, "model"), checked(page, "tier")) == ("veo-3.1:lite", "720p")


def menu_prices(app, kind="video", **values) -> dict[str, str]:
    """What the menu "Service" shows at each service: the price or the reason for none."""
    page = app.client.post("/projects/Film/estimate", data=form(kind=kind, **values)).text
    return dict(re.findall(r'data-service-price="(\w+)">([^<]+)<', page))


def test_the_menu_names_what_a_service_does_not_have(three):
    def prices(**values) -> dict[str, str]:
        return menu_prices(three, provider="alibaba", model="happywan:prime", service="kie", inputs="frames", **values)

    assert all(text.startswith("≈ $") for text in prices(tier="1080p", duration="5").values())
    for tier, duration, reason in (("4K", "5", "no 4K"), ("1080p", "2", "no 2 s"), ("4K", "2", "no 4K")):
        shown = prices(tier=tier, duration=duration)
        assert shown["beatapi"] == reason and shown["kie"].startswith("≈ $")


def test_the_menu_names_the_limit_of_images(three):
    images = [f"References/r{number}.png" for number in range(16)]
    shown = menu_prices(three, provider="kuaishou", model="kling-4.5-preview", service="reapi", inputs="frames",
                        tier="1080p", duration="5", references=images[:2])
    assert len(shown) == 3 and all(text.startswith("≈ $") for text in shown.values())
    for service in ("reapi", "kie"):  # at the chosen service and at the other
        assert menu_prices(three, provider="vidu", model="vidu-q4", service=service, inputs="references", tier="720p",
                           duration="5", references=images) == dict.fromkeys(("reapi", "kie"), "References: max. 15")
    frames = {"provider": "xai", "model": "grok-imagine-video-1.5", "service": "kie", "inputs": "frames", "tier": "480p",
              "duration": "6", "references": images[:2]}
    assert menu_prices(three, **frames)["reapi"] == "Images: max. 1"


def test_the_menu_names_a_service_that_takes_no_images(three):
    one = {"references": ["References/a.png"]}
    assert menu_prices(three, "image", provider="alibaba", model="z-image", service="reapi", **one)["kie"] == "no references"
    assert menu_prices(three, provider="google", model="veo-3.1:lite", service="kie", inputs="frames", tier="720p",
                       duration="8", **one)["reapi"] == "no images"


def test_the_menu_names_the_limits_of_a_model_for_images(three):
    references = [f"References/r{number}.png" for number in range(12)]
    assert menu_prices(three, "image", model="gpt-image-2.6:flare", references=references)["beatapi"] == "References: max. 10"
    qwen = menu_prices(three, "image", provider="alibaba", model="qwen-image-3.0", service="kie", count="10")
    assert qwen["reapi"] == "Images: max. 6" and qwen["kie"].startswith("≈ $")
    off = menu_prices(three, "image", provider="minimax", model="minimax-h3-image", service="reapi",
                      prompt_enhancement="off", references=references[:1])
    assert off["reapi"] == "only with prompt enhancement"


def test_a_slow_service_holds_the_price_back_for_two_seconds(both):
    ended = threading.Event()

    def slow_estimate(model, payload):
        ended.wait(3)
        return 10

    both.accounts.reapi.estimate_cost = slow_estimate
    text = both.client.post("/projects/Film/estimate", data=form(
        provider="google", model="nano-banana-3", service="kie")).text
    ended.set()
    assert 'data-service-price="kie">≈ $0.030<' in text and 'data-service-price="reapi">Price unknown<' in text


def test_a_service_that_hangs_does_not_delay_the_others(both, monkeypatch):
    monkeypatch.setattr(generate_module, "OTHER_ESTIMATE_SECONDS", 0.05)
    asked, ended = [], threading.Event()

    def hang(model, payload):
        asked.append(model)
        ended.wait(10)
        return 10

    both.accounts.reapi.estimate_cost = hang
    start = time.monotonic()
    for _ in range(min(32, os.cpu_count() + 4) + 2):  # more than the pool of asyncio.to_thread has threads
        assert menu_prices(both, "image", **nano(service="kie")) == {"reapi": "Price unknown", "kie": "≈ $0.030"}
    assert time.monotonic() - start < 5
    ended.set()
    time.sleep(0.1)
    assert len(asked) == main.PRICE_THREADS  # the calls that waited for a thread are cancelled


def test_the_stop_does_not_wait_for_a_price(both, monkeypatch):
    monkeypatch.setattr(generate_module, "OTHER_ESTIMATE_SECONDS", 0.05)
    ended = threading.Event()
    both.accounts.reapi.estimate_cost = lambda model, payload: ended.wait(10) and None
    menu_prices(both, "image", **nano(service="kie"))
    start = time.monotonic()
    both.client.__exit__(None, None, None)
    took = time.monotonic() - start
    ended.set()
    both.client.__enter__()
    assert took < 2


def test_a_replaced_client_stops_waiting_with_the_app(three):
    stopped = []
    three.app.state.retired_clients.append(SimpleNamespace(stop=lambda: stopped.append(True)))
    three.client.__exit__(None, None, None)
    three.client.__enter__()
    assert stopped == [True]


def test_a_refused_model_is_named_before_sending(three):
    three.clients.beatapi.submit_error = ServiceError(410, "model_retired", "gone")
    form_at = {"provider": "google", "model": "nano-banana-3", "service": "beatapi"}
    assert wait_final(three.app, generate(three, **form_at))["status"] == "failed"
    text = "BeatAPI refused the last job with Nano Banana 3: the model is no longer available there."
    assert text in fields(three, **form_at, service_for="nano-banana")
    assert text not in fields(three, **form_at | {"service": "kie"}, service_for="nano-banana")


def test_a_refusal_names_the_channel_where_the_model_has_several(three):
    three.clients.beatapi.submit_error = ServiceError(410, "model_retired", "gone")
    form_at = {"provider": "openai", "model": "gpt-image-2.6:sunburst", "service": "beatapi"}
    assert wait_final(three.app, generate(three, **form_at, channel="standard"))["status"] == "failed"
    text = "BeatAPI refused the last job with GPT Image 2.6 Sunburst on the channel standard"
    assert text in fields(three, **form_at, channel="standard", service_for="gpt-image")
    assert text not in fields(three, **form_at, channel="official", service_for="gpt-image")


# --- a fourth service --------------------------------------------------------------------


FOURTH_KEY = "fourth-abcdefgh7777"


@pytest.fixture
def fourth(tmp_path, clock, monkeypatch):
    """Signed in, with a service "fourth" beside the real ones: one credit is one dollar, and it has only Seedream."""
    def load(db):
        return KeyConfig(db.get_setting("fourth.api_key", ""))

    def save(db, api_key, also=None):
        db.set_settings(({} if api_key is None else {"fourth.api_key": api_key}) | (also or {}))
        return load(db)

    def build(config):
        return (client(), FakeMcp(balance=12.5)) if config.has_key else (None, None)

    seedream = {family: adapter for family, adapter in KIE_ADAPTERS.items() if family.startswith("doubao-seedream-")}
    monkeypatch.setitem(SERVICES, "fourth", Service("fourth", "Fourth", 1_000_000))
    monkeypatch.setitem(CONNECTORS, "fourth", replace(CONNECTORS["kie"], addresses={}, config=KeyConfig, load=load,
                                                     save=save, build=build))
    monkeypatch.setitem(ADAPTERS_BY_SERVICE, "fourth", seedream)
    monkeypatch.setitem(FINDINGS, "fourth", lambda db, account, stopped: ([["gone", "seedream-0"]], {}))
    with signed_in(create_app(make_settings(tmp_path), clock)) as web:
        yield web


def test_a_fourth_service_has_its_block_dialog_and_tick(fourth):
    page = fourth.get("/settings").text
    assert "No key" in service_block(page, "fourth") and tick(page, "fourth") == "disabled"
    assert re.findall(r'name="group-([\w-]+)" value="fourth"', page) == ["seedream"]
    assert "Set up Fourth" in setup_dialog(page, "fourth") and 'type="url"' not in setup_dialog(page, "fourth")
    saved = fourth.post("/settings/services/fourth", data={"api_key": FOURTH_KEY}).text
    assert open_dialogs(saved) == ["fourth"] and tick(saved, "fourth") == "checked"
    assert "Connected: balance $12.50" in setup_dialog(saved, "fourth") and FOURTH_KEY not in saved
    assert fourth.get("/settings/services/fourth/balance").text.strip() == "<b>$12.50</b>"  # a credit is a dollar
    assert fourth.post("/settings/services/fourth/active", data={"active": "0"}).status_code == 200
    page = fourth.get("/settings").text
    assert tick(page, "fourth") == "" and tick(page, "kie") == tick(page, "reapi") == "disabled"


def test_a_group_goes_to_the_fourth_service(fourth):
    answer = fourth.post("/settings/services/choice", data={"group-seedream": "fourth", "group-veo": "fourth"})
    assert answer.status_code == 204
    services = group_services(fourth.app.state.db)
    assert services["seedream"] == "fourth" and services["veo"] == "kie"
    page = fourth.get("/settings").text
    assert 'data-count-of="fourth">1 group<' in page and 'name="group-seedream" value="fourth" checked' in page


def test_a_model_of_two_services_without_a_key_links_to_the_card(fourth):
    create_project(fourth.app.state.settings, "Film")
    fourth.post("/settings/services/fourth", data={"api_key": FOURTH_KEY})
    text = fourth.get("/projects/Film/model-fields", params={"provider": "alibaba", "model": "z-image"}).text
    assert re.search(r'is offered by reAPI, kie\.ai only\.[^<]*<a href="/settings#service-choice">', text)


def test_the_findings_of_the_fourth_service_stand_in_its_block(fourth):
    fourth.post("/settings/services/fourth", data={"api_key": FOURTH_KEY})
    fourth.app.state.service_check.run("fourth")
    page = fourth.get("/settings").text
    assert "No longer offered: seedream-0" in service_block(page, "fourth")
    assert "seedream-0" not in service_block(page, "kie") + service_block(page, "reapi")
