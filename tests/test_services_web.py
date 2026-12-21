"""Two services: preselection per model group, the service chip, prices, balance and the settings cards."""

import re
from types import SimpleNamespace

import pytest

from visuai_atelier.main import create_app
from visuai_atelier.projects import create_project
from visuai_atelier.service_choice import default_service, group_services, set_active
from visuai_atelier.services import AccountError, ServiceError, TaskState

from .conftest import make_settings, signed_in
from .test_generate_web import FakeMcp, checked, form, generate, radio_values, wait_final
from .test_jobs import CDN, FakeClient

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


def choose(both, default="reapi", **groups):
    data = {"default": default} | {f"group-{key.replace('_', '-')}": value for key, value in groups.items()}
    response = both.client.post("/settings/services/choice", data=data, follow_redirects=False)
    assert response.status_code == 303


def fields(both, **query):
    response = both.client.get("/projects/Film/model-fields", params=query)
    assert response.status_code == 200
    return response.text


def nano(**query):
    return {"provider": "google", "model": "nano-banana-3"} | query


def test_first_start_uses_reapi_everywhere(both):
    assert default_service(both.db) == "reapi" and group_services(both.db)["gpt-image"] == "reapi"
    page = both.client.get("/projects/Film/generate").text
    assert radio_values(page, "service") == ["reapi", "kie"] and checked(page, "service") == "reapi"


def test_group_setting_wins_over_the_default(both):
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
    assert re.search(r'name="service" value="kie"[^>]* disabled', text) and "no key or off" in text
    response = both.client.post("/projects/Film/generate", data=form(service="kie"))
    assert response.status_code == 409 and "This service does not take the job" in response.text
    assert both.kie.submits == [] and both.reapi.submits == []


def test_model_missing_at_the_preset_service_uses_the_other(both):
    choose(both, "kie")
    text = fields(both, provider="minimax", model="minimax-h3-image:highspeed")
    assert radio_values(text, "service") == ["reapi"] and checked(text, "service") == "reapi"
    response = both.client.post("/projects/Film/generate", data=form(
        provider="minimax", model="minimax-h3-image:highspeed", service="kie"))
    assert response.status_code == 400 and both.kie.submits == []


def test_model_without_a_usable_service_cannot_be_sent(both):
    set_active(both.db, "reapi", False)
    text = fields(both, provider="alibaba", model="z-image-pro")
    assert "Z-Image Pro is offered by reAPI only." in text
    assert re.search(r'<button type="submit"[^>]*\bdisabled\b', text)
    assert "is offered by" not in fields(both, provider="alibaba", model="z-image")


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
    assert 'id="service-price-reapi" hx-swap-oob="true">≈ $0.020<' in text
    assert 'id="service-price-kie" hx-swap-oob="true">≈ $0.060<' in text


def test_estimate_failure_of_one_service_keeps_the_other(both):
    both.accounts.reapi.error = AccountError("down")
    text = both.client.post("/projects/Film/estimate", data=form(
        provider="google", model="nano-banana-3", service="kie")).text
    assert "≈ $0.030" in text and 'id="service-price-reapi" hx-swap-oob="true">—<' in text


def test_kie_job_from_form_to_costs(both):
    job = wait_final(both.app, generate(both, provider="google", model="nano-banana-3", service="kie",
                                        estimated_cost="30000"))
    assert (job["status"], job["cost"], job["estimated_cost"]) == ("completed", 20_000, 30_000)
    page = both.client.get(f"/jobs/{job['id']}").text
    assert "kie.ai" in page and "$0.020" in page and "Channel" not in page
    assert "kie.ai" in both.client.get("/projects/Film/jobs").text
    costs = both.client.get("/projects/Film/costs").text
    assert "<td>kie.ai</td><td>nano-banana-3</td><td>—</td><td>1</td><td>$0.020</td>" in costs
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
        saved = web.post("/settings/services/kie", data={"api_key": KIE_KEY, "base_url": KIE_URL, "active": "1"}).text
        assert "••••5678" in saved and KIE_KEY not in saved and "Connected: balance $5.23" in saved
        assert web.app.state.jobs.clients["kie"] is not None and web.app.state.jobs.clients["reapi"] is None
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


def test_choice_is_shown_and_ignores_unknown_values(both):
    choose(both, "kie", seedream="kie", wan="other")
    page = both.client.get("/settings").text
    card = page[page.index('id="service-choice"'):page.index('id="account"')]
    assert re.search(r'name="default".*?value="kie" selected', card, re.S)
    assert re.search(r'name="group-seedream".*?value="kie" selected', card, re.S)
    assert group_services(both.db)["wan"] == "" and group_services(both.db)["gpt-image"] == ""
    assert card.count("<select") == 15
