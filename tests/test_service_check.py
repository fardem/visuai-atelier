"""service_check.py: findings per service, the stored result, reading it and stopping."""

import copy
import json
import logging
import re
import threading
import time
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from visuai_atelier import __version__, main, service_check
from visuai_atelier.beatapi import price_check as beatapi_price_check
from visuai_atelier.beatapi.prices import LISTED
from visuai_atelier.db import Database
from visuai_atelier.kie.account import KieAccount
from visuai_atelier.kie.price_check import Difference, differences, expected_rows
from visuai_atelier.projects import create_project
from visuai_atelier.reapi.mcp import McpError, McpToolError
from visuai_atelier.reapi.settings import DEFAULT_BASE_URL, DEFAULT_MCP_URL, save_reapi_config
from visuai_atelier.service_check import FINDINGS, ServiceCheck, built_in_ids, field_states
from visuai_atelier.service_choice import set_active
from visuai_atelier.services import SERVICES, AccountError

from .conftest import signed_in
from .test_jobs import FakeClient
from .test_settings_web import service_block, setup_dialog

KEY = "sk-abcdefgh1234"
SCHEMA = {
    "type": "object",
    "properties": {
        "prompt": {"type": "string", "maxLength": 32000},
        "quality": {"type": "string", "enum": ["low", "medium", "high"], "default": "low"},
        "resolution": {"description": "Output size: 720p, 1080p, or 4k; default 720p"},
        "output": {"type": "object", "properties": {"format": {"enum": ["png", "jpeg"]}}},
        "image_urls": {"type": "array", "items": {"type": "string", "format": "uri"}},
    },
    "required": ["prompt"],
    "additionalProperties": {},
}
MODEL = "gpt-image-2.6-sunburst"


class Reapi:
    """Offers every built-in model with SCHEMA, one other video model and one audio model."""

    def __init__(self):
        self.schemas = {name: copy.deepcopy(SCHEMA) for name in built_in_ids()}
        self.others = [{"id": "muse-video", "endpoint": "videos"}, {"id": "suno", "endpoint": "audio"}]
        self.error = None
        self.refused: set[str] = set()
        self.asked: list[str] = []

    def list_models(self):
        self.asked.append("list_models")
        if self.error:
            raise self.error
        return [{"id": name, "endpoint": "images"} for name in self.schemas] + self.others

    def get_model_schema(self, model):
        self.asked.append(model)
        if model in self.refused:
            raise McpToolError("Model not found")
        return self.schemas[model]


class Kie:
    def __init__(self, *found: Difference):
        self.found = list(found)
        self.asked = 0

    def price_differences(self):
        self.asked += 1
        return self.found


@pytest.fixture
def db(settings):
    database = Database(settings.data_dir / "atelier.db")
    database.migrate()
    save_reapi_config(database, KEY, DEFAULT_BASE_URL, DEFAULT_MCP_URL)
    return database


@pytest.fixture
def reapi():
    return Reapi()


@pytest.fixture
def kie():
    return Kie()


class Beatapi(Kie):
    """Offers every built-in model with SCHEMA and one other."""

    def __init__(self, *found: Difference):
        super().__init__(*found)
        self.schemas = {name: copy.deepcopy(SCHEMA) for name in built_in_ids("beatapi")} | {"other": SCHEMA}

    def model_schemas(self):
        return self.schemas


@pytest.fixture
def beatapi():
    return Beatapi()


@pytest.fixture
def usable():
    return ["reapi", "kie"]


@pytest.fixture
def check(db, clock, reapi, kie, beatapi, usable):
    return ServiceCheck(db, clock, {"reapi": reapi, "kie": kie, "beatapi": beatapi}, lambda: usable)


def price(theirs=9.5, name="nano-banana-2-lite, 1k", used=8.0, key=""):
    return Difference(name, 8.0, theirs, True, used, key)


def unlisted(name="qwen2", credits=4.0):
    return Difference(name, credits, None, False, credits)


def everything_stored(db) -> str:
    with db.connect() as conn:
        return json.dumps([tuple(row) for row in conn.execute("SELECT key, value FROM settings WHERE key LIKE 'service_check%'")])


# ---- What is compared ----

def test_every_service_has_a_check():
    assert FINDINGS.keys() == SERVICES.keys()


def test_built_in_ids_hold_every_channel_at_reapi_only():
    assert {"gpt-image-2.6-flare", "gpt-image-2.6-flare-beta", "pixverse-v7"} <= built_in_ids("beatapi")
    ids = built_in_ids()
    assert {MODEL, f"{MODEL}-adobe", f"{MODEL}-official", "kling-4-5-preview"} <= ids
    assert "kling-4.5-preview" not in ids  # its name at kie.ai


def test_first_run_reports_nothing_and_keeps_what_it_saw(check, db):
    check.run("reapi")
    view = check.view("reapi")
    assert view["checked_at"] and view["error"] is None and not view["unread"]
    baseline = db.get_setting("service_check.baseline.reapi")
    assert "muse-video" in baseline["models"] and "suno" not in baseline["models"]
    assert baseline["schemas"].keys() == built_in_ids()


def test_a_built_in_model_missing_at_the_first_run_is_reported(check, reapi):
    del reapi.schemas[MODEL]
    check.run("reapi")
    assert check.view("reapi")["gone"] == [MODEL]


def test_new_models_for_images_and_videos_are_reported(check, reapi):
    check.run("reapi")
    reapi.others += [{"id": "muse-video-3", "endpoint": "videos"}, {"id": "suno-2", "endpoint": "audio"}]
    check.run("reapi")
    view = check.view("reapi")
    assert view["new"] == ["muse-video-3"] and view["gone"] == [] and view["fields"] == {}


def changes(edit) -> list[str]:
    schema = copy.deepcopy(SCHEMA)
    edit(schema, schema["properties"])
    before, now = field_states(SCHEMA), field_states(schema)
    return sorted(name for name in before.keys() | now.keys() if before.get(name) != now.get(name))


@pytest.mark.parametrize("field, edit", [
    ("quality", lambda schema, fields: fields["quality"]["enum"].append("max")),
    ("resolution", lambda schema, fields: fields["resolution"].update(description="720p, 1080p, 2k or 4k; default 720p")),
    ("seed", lambda schema, fields: fields.update(seed={"type": "integer"})),
    ("quality", lambda schema, fields: fields.pop("quality")),
    ("quality", lambda schema, fields: schema["required"].append("quality")),
    ("additionalProperties", lambda schema, fields: schema.update(additionalProperties=False)),
    ("output", lambda schema, fields: fields["output"]["properties"]["format"]["enum"].append("webp")),
], ids=["value", "number in the text", "new", "removed", "required", "closed", "nested field named format"])
def test_a_changed_rule_is_seen(field, edit):
    assert changes(edit) == [field]


@pytest.mark.parametrize("edit", [
    lambda schema, fields: fields["resolution"].update(description="One of 4k, 1080p and 720p (default)"),
    lambda schema, fields: fields["prompt"].update(description="What the image shows", title="Prompt"),
    lambda schema, fields: fields["quality"]["enum"].reverse(),
    lambda schema, fields: schema.update(properties=dict(reversed(fields.items()))),
    lambda schema, fields: fields["quality"].update(default="high"),
    lambda schema, fields: fields["image_urls"]["items"].pop("format"),
    lambda schema, fields: schema.update(additionalProperties=True),
], ids=["wording", "first description", "order of values", "order of fields", "default", "format", "still open"])
def test_what_changes_no_request_is_not_seen(edit):
    assert changes(edit) == []


def test_changed_fields_are_reported_per_model(check, reapi):
    check.run("reapi")
    reapi.schemas[MODEL]["properties"]["quality"]["enum"].append("max")
    del reapi.schemas[MODEL]["properties"]["output"]
    check.run("reapi")
    assert check.view("reapi")["fields"] == {"output, quality": [MODEL]}


def test_a_new_optional_field_is_no_reason_for_a_warning(check, reapi):
    check.run("reapi")
    reapi.schemas[MODEL]["properties"]["seed"] = {"type": "integer"}
    check.run("reapi")
    view = check.view("reapi")
    assert view["added"] == {"seed": [MODEL]} and view["fields"] == {} and view["unread"]
    assert check.warning("reapi", MODEL) == ""
    reapi.schemas[MODEL]["required"].append("seed")
    check.run("reapi")
    view = check.view("reapi")
    assert view["fields"] == {"seed": [MODEL]} and view["added"] == {}
    assert check.warning("reapi", MODEL) == "changed"


def test_a_model_that_is_gone_is_warned_of_until_it_is_back(check, reapi):
    assert check.warning("reapi", MODEL) == ""  # before the first run
    check.run("reapi")
    schema = reapi.schemas.pop(MODEL)
    check.run("reapi")
    assert check.view("reapi")["gone"] == check.view("reapi")["not_offered"] == [MODEL]
    read(check, "reapi")
    assert check.view("reapi")["gone"] == [] and check.view("reapi")["not_offered"] == [MODEL]
    assert check.warning("reapi", MODEL) == "gone" and check.warning("reapi", f"{MODEL}-adobe") == ""
    assert check.warning("kie", MODEL) == ""
    reapi.schemas[MODEL] = schema
    check.run("reapi")
    assert check.warning("reapi", MODEL) == ""


def test_a_changed_field_at_beatapi_warns_on_generate(settings, clock, beatapi):
    create_project(settings, "Film")
    app = main.create_app(settings, clock, connections={"beatapi": (FakeClient(), beatapi)})
    check = app.state.service_check
    beatapi.schemas["gpt-image-2"]["properties"]["size"] = {"type": "string"}
    check.run("beatapi")
    assert not check.view("beatapi")["unread"] and check.warning("beatapi", "gpt-image-2") == ""
    del beatapi.schemas["gpt-image-2"]["properties"]["size"]
    beatapi.schemas["new"] = SCHEMA
    beatapi.found = [price(0.009, "muse-image-2-image")]
    check.run("beatapi")
    view = check.view("beatapi")
    assert view["fields"] == {"size": ["gpt-image-2"]} and view["new"] == [] and len(view["prices"]) == 1
    assert check.warning("beatapi", "gpt-image-2") == "changed" and check.warning("beatapi", "gpt-image-2.6-flare") == ""
    with signed_in(app) as client:
        page = client.get("/projects/Film/model-fields", params={
            "provider": "openai", "model": "gpt-image-2", "service": "beatapi", "service_for": "gpt-image"}).text
    assert "BeatAPI has changed the fields for GPT Image 2." in page


def test_a_model_that_left_beatapi_is_gone(check, beatapi):
    check.run("beatapi")
    del beatapi.schemas["pixverse-v7"]
    check.run("beatapi")
    assert check.view("beatapi")["gone"] == ["pixverse-v7"] and check.warning("beatapi", "pixverse-v7") == "gone"


def test_the_prices_of_a_model_that_left_beatapi_are_no_news(check, beatapi):
    rows = {key: (usd, beatapi_price_check.UNITS.get(key, "")) for key, usd in LISTED.items()
            if not key.startswith(("seedream-5.5-beta-", "seedream-5-lite")) and key != "happywan-480p"}
    beatapi.found = beatapi_price_check.differences(rows)
    for model in ("seedream-5.5-beta", "seedream-5-lite"):
        del beatapi.schemas[model]
    check.run("beatapi")
    view = check.view("beatapi")
    assert view["gone"] == ["seedream-5-lite", "seedream-5.5-beta"] and view["unlisted"] == ["happywan-480p"]


def test_a_check_of_beatapi_needs_both_lists(check, beatapi, db):
    del beatapi.schemas["pixverse-v7"]
    check.run("beatapi")
    baseline = db.get_setting("service_check.baseline.beatapi")
    beatapi.schemas["pixverse-v7"] = SCHEMA
    beatapi.price_differences = lambda: 1 / 0
    check.run("beatapi")
    assert check.view("beatapi")["error"] and check.view("beatapi")["gone"] == ["pixverse-v7"]
    del beatapi.price_differences
    beatapi.schemas = {"other": SCHEMA}
    check.run("beatapi")
    assert "only 0 of" in check.view("beatapi")["error"] and check.view("beatapi")["gone"] == ["pixverse-v7"]
    assert db.get_setting("service_check.baseline.beatapi") == baseline


def kie_list(*without: str) -> list[Difference]:
    """The differences of a price list that lacks the rows with these patterns."""
    return differences([{"modelDescription": row.pattern.replace("*", "x"), "creditPrice": row.credits}
                        for row in expected_rows() if row.pattern not in without])


def test_a_kie_model_without_any_price_row_is_gone(check, kie):
    kie.found = kie_list("Qwen Image 2, *-to-image", "gpt-image-2-6-flare, text-to-image / image-to-image, Text Input")
    check.run("kie")
    view = check.view("kie")
    assert view["gone"] == view["not_offered"] == ["qwen2/text-to-image"]
    assert view["unlisted"] == ["gpt-image-2-6-flare, text-to-image / image-to-image, Text Input"]
    assert check.warning("kie", "qwen2/text-to-image") == "gone"


def test_one_of_several_missing_rows_is_only_unlisted(check, kie):
    kie.found = kie_list("nano-banana-3, 4K")
    check.run("kie")
    assert check.view("kie")["unlisted"] == ["nano-banana-3, 4K"] and check.view("kie")["gone"] == []
    assert check.warning("kie", "nano-banana-3") == ""


def test_a_kie_list_with_other_names_marks_no_model_as_gone(check, kie):
    kie.found = kie_list(*(row.pattern for row in expected_rows()))
    check.run("kie")
    view = check.view("kie")
    assert "only 0 of 92 known prices" in view["error"] and view["gone"] == [] and not view["unread"]


def test_prices_are_reported_in_the_unit_of_the_database(check, kie):
    kie.found = [price(), price(None, "z-image"), unlisted(), price(9.0, "qwen3", used=9.0, key="qwen3 1K")]
    check.run("kie")
    view = check.view("kie")
    assert view["prices"] == [("nano-banana-2-lite, 1k", 40_000, 47_500, False), ("z-image", 40_000, None, False)]
    assert view["taken"] == [("qwen3", 40_000, 45_000, False)]
    assert view["unlisted"] == ["qwen2"]


def test_prices_to_take_over_are_stored_and_replace_the_earlier_ones(check, kie, db):
    kie.found = [price(9.0, used=9.0, key="nano-banana-2-lite"), price(90.0, "z-image", used=8.5, key="z-image"),
                 price(90.0, "qwen2", key="qwen2")]
    check.run("kie")
    assert db.get_setting("kie.prices") == {"nano-banana-2-lite": 9.0, "z-image": 8.5}
    assert check.view("kie")["prices"][0] == ("z-image", 42_500, 450_000, False)  # against the price in use
    kie.price_differences = lambda: 1 / 0
    check.run("kie")
    assert len(db.get_setting("kie.prices")) == 2
    del kie.price_differences
    kie.found = []
    check.run("kie")
    assert db.get_setting("kie.prices") == {}


@pytest.mark.parametrize("service", ["reapi", "kie"])
def test_less_than_half_of_the_known_entries_is_an_error(check, reapi, kie, service):
    kie.found = [price()]
    check.run(service)
    before = check.view(service)
    reapi.schemas = {MODEL: SCHEMA}
    kie.found = [unlisted(row.pattern, row.credits) for row in expected_rows()[1:]]
    check.run(service)
    view = check.view(service)
    assert re.search(r"only 1 of \d+ known", view["error"])
    assert view | {"error": None} == before


def test_a_model_without_a_readable_schema_does_not_end_the_run(check, reapi):
    check.run("reapi")
    reapi.refused = {"kling-4-5-preview"}
    reapi.schemas[MODEL]["required"] = []
    check.run("reapi")
    view = check.view("reapi")
    assert view["fields"] == {"prompt": [MODEL]} and view["error"] is None
    reapi.refused = built_in_ids()
    check.run("reapi")
    assert "only 0 of" in check.view("reapi")["error"] and check.view("reapi")["fields"] == {"prompt": [MODEL]}


def test_a_list_without_any_price_is_an_error(check, kie):
    kie.found = [price(None, row.pattern) for row in expected_rows() for _ in range(2)]
    check.run("kie")
    view = check.view("kie")
    assert "only 0 of 92 known prices" in view["error"] and not view["unread"]


# ---- When it runs ----

def test_a_check_is_due_once_a_day(check, db, clock):
    assert "kie" in check.due()
    clock.now = datetime(2026, 12, 17, 10, 0, tzinfo=UTC)
    check.run("kie")
    assert "kie" not in check.due()
    again = ServiceCheck(db, clock, check.accounts, lambda: ["kie"])  # after a restart
    clock.now = datetime(2026, 12, 17, 23, 59, tzinfo=UTC)
    assert "kie" not in again.due()
    clock.now = datetime(2026, 12, 18, 0, 0, tzinfo=UTC)  # the first page of the day, though less than 24 hours later
    assert "kie" in again.due()


def test_a_new_version_checks_at_once_and_a_failure_an_hour_later(check, reapi, clock, monkeypatch):
    check.run("reapi")
    monkeypatch.setattr(service_check, "__version__", __version__ + ".1")
    assert "reapi" in check.due()
    reapi.error = McpError("MCP HTTP 503")
    check.run("reapi")
    clock.advance(minutes=59)
    assert "reapi" not in check.due()
    clock.advance(minutes=1)
    assert "reapi" in check.due()


def test_only_due_services_that_take_jobs_are_asked(check, reapi, kie, usable):
    usable.remove("reapi")
    check.run_due()
    check.run_due()
    assert reapi.asked == [] and kie.asked == 1


def test_a_service_without_an_account_is_skipped(db, clock):
    check = ServiceCheck(db, clock, {"reapi": None}, lambda: ["reapi", "kie"])
    check.run_due()
    assert check.due() == [] and check.view("reapi")["tried_at"] is None


def test_a_service_whose_key_is_removed_during_the_run_is_skipped(check, reapi, monkeypatch):
    monkeypatch.setattr(reapi, "list_models", lambda: check.accounts.update(kie=None) or [])
    check.run_due()
    assert check.view("kie")["error"] is None and not check.view("kie")["running"]


# ---- Failures ----

def test_a_failed_run_keeps_the_last_result(check, kie, clock, db):
    kie.found = [price()]
    check.run("kie")
    before = check.view("kie")
    clock.advance(days=1)
    kie.price_differences = lambda: 1 / 0
    check.run("kie")
    view = check.view("kie")
    assert view["error"] == "unexpected answer" and view["tried_at"] > view["checked_at"]
    assert view | {"error": None, "tried_at": before["tried_at"]} == before


def test_the_key_is_in_no_text(check, reapi, db, caplog):
    caplog.set_level(logging.DEBUG)
    reapi.error = McpError(f"MCP error 401: invalid key {KEY}")
    check.run("reapi")
    assert check.view("reapi")["error"] == "MCP error 401: invalid key ••••"
    assert KEY not in everything_stored(db) and KEY not in caplog.text and "invalid key" in caplog.text


def test_only_what_is_new_is_logged(check, kie, caplog):
    caplog.set_level(logging.INFO)
    kie.found = [price()]
    check.run("kie")
    assert "nano-banana-2-lite" in caplog.text
    caplog.clear()
    check.run("kie")
    assert caplog.text == ""


# ---- Mark as read ----

def read(check, service="kie"):
    check.mark_read(service, check.view(service)["checked_at"])


def test_a_read_finding_stays_hidden_until_it_changes(check, kie, clock):
    kie.found = [price()]
    check.run("kie")
    assert check.unread()
    read(check)
    assert not check.unread() and check.view("kie")["prices"] == []
    clock.advance(days=1)
    check.run("kie")
    assert not check.unread()
    kie.found = [price(9.75)]
    check.run("kie")
    assert check.unread()


def test_a_finding_that_comes_back_is_shown_again(check, kie):
    for found in ([price()], [], [price()]):
        kie.found = found
        check.run("kie")
        if found:
            assert check.unread()
            read(check)
        assert not check.unread()


def test_an_older_page_marks_nothing(check, kie, clock):
    kie.found = [price()]
    check.run("kie")
    older = check.view("kie")["checked_at"]
    clock.advance(days=1)
    kie.found.append(price(name="z-image"))
    check.run("kie")
    check.mark_read("kie", older)
    assert len(check.view("kie")["prices"]) == 2


def test_nothing_is_marked_before_the_first_run(check, db):
    check.mark_read("kie", "")
    assert everything_stored(db) == "[]"


def test_a_service_that_is_off_sets_no_mark(check, kie, usable):
    kie.found = [price()]
    check.run("kie")
    usable.remove("kie")
    assert not check.unread()


def test_many_read_findings_do_not_slow_a_page_down(check, reapi):
    check.run("reapi")
    for number, schema in enumerate(reapi.schemas.values()):
        schema["properties"] = {f"field_{number}_{n}": {} for n in range(80)}
    check.run("reapi")
    read(check, "reapi")
    start = time.perf_counter()
    assert not check.unread()
    assert time.perf_counter() - start < 0.1  # seconds; 4400 findings


def test_a_page_reads_one_setting_while_nothing_is_unread(check, kie, db, usable, monkeypatch):
    check.run("kie")
    asked = []
    monkeypatch.setattr(db, "get_setting", lambda key, default=None: asked.append(key) or default)
    monkeypatch.setattr(check, "_usable", lambda: asked.append("usable"))
    assert not check.unread() and asked == ["service_check"]


# ---- Stop ----

@pytest.mark.parametrize("then", [None, RuntimeError("Cannot send a request, as the client has been closed"),
                                  AccountError("not reachable")])
def test_a_stopped_run_stores_nothing(check, reapi, db, clock, caplog, then):
    check.run("reapi")
    before = everything_stored(db)
    clock.advance(days=1)
    reapi.asked.clear()

    def closing(model):
        reapi.asked.append(model)
        check.stop()
        if then:
            raise then
        return SCHEMA

    reapi.get_model_schema = closing
    check.run_due()
    assert len(reapi.asked) == 2 and everything_stored(db) == before
    assert caplog.text == "" and "reapi" in check.due()


# ---- Settings page and the mark in the header ----

DOT_OFF = 'class="dot" hidden'


@pytest.fixture
def web(settings, clock, reapi, kie):
    """Signed in, both services with a key."""
    app = main.create_app(settings, clock, connections={"reapi": (FakeClient(), reapi), "kie": (FakeClient(), kie)})
    with signed_in(app) as client:
        yield client


def card(client, service="kie") -> str:
    return service_block(client.get("/settings").text, service)


def dialog(client, service="kie") -> str:
    return setup_dialog(client.get("/settings").text, service)


def test_the_app_checks_with_its_own_accounts(web, reapi, kie):
    web.app.state.service_check.run_due()
    assert len(reapi.asked) == 1 + len(built_in_ids()) and kie.asked == 1


def test_the_dialog_shows_the_state_of_the_check(web, kie, clock):
    assert "Not checked yet" in dialog(web)
    check = web.app.state.service_check
    check.run("kie")
    assert "Checked on 2026-12-17: nothing new" in dialog(web)
    assert "Checked on" not in card(web) and "Mark as read" not in card(web)
    clock.advance(days=1)
    kie.price_differences = lambda: 1 / 0
    check.run("kie")
    text = dialog(web)
    assert text.index("Last try on 2026-12-18 failed: unexpected answer") < text.index("Checked on 2026-12-17: nothing new")
    assert "Not checked yet" in dialog(web, "reapi")


def test_a_first_failure_stands_alone(web, reapi):
    reapi.error = McpError("MCP HTTP 503")
    web.app.state.service_check.run("reapi")
    text = dialog(web, "reapi")
    assert "failed: MCP HTTP 503" in text and "Not checked yet" not in text and "Checked on" not in text


def test_a_service_that_is_off_shows_no_check(web, kie):
    kie.found = [price()]
    web.app.state.service_check.run("kie")
    assert "nano-banana-2-lite" in card(web) and "Checked on" in dialog(web)
    set_active(web.app.state.db, "kie", False)
    assert "nano-banana-2-lite" not in card(web) and "Checked on" not in dialog(web)
    assert "Daily check" not in dialog(web) and "Daily check" in dialog(web, "reapi")


def test_the_switch_answers_with_the_check_of_its_service(web, kie):
    web.app.state.db.set_setting("kie.api_key", "key-kie")
    kie.found = [price()]
    web.app.state.service_check.run("kie")
    label = 'aria-label="Settings – Daily check found changes"'
    off = web.post("/settings/services/kie/active").text
    assert "nano-banana-2-lite" not in off and "Checked on" not in off and label not in off
    assert off.count('class="dot"') == off.count(DOT_OFF) == 2  # gear, tab bar
    on = web.post("/settings/services/kie/active", data={"active": "1"}).text
    assert "nano-banana-2-lite" in on and "Checked on 2026-12-17: kie.ai has changed." in on and label in on
    assert on.count('class="dot"') == 2 and DOT_OFF not in on


def test_a_model_that_is_gone_stays_in_the_dialog_after_reading(web, reapi):
    check = web.app.state.service_check
    del reapi.schemas["veo3.1-lite"]
    check.run("reapi")
    assert "No longer offered: veo3.1-lite" in card(web, "reapi")
    read(check, "reapi")
    assert "No longer offered" not in card(web, "reapi") and "No longer offered: veo3.1-lite" in dialog(web, "reapi")


def test_every_kind_of_finding_has_a_line(web, reapi, kie):
    check = web.app.state.service_check
    check.run("reapi")
    reapi.others.append({"id": "<b>muse-9</b>", "endpoint": "images"})
    reapi.schemas[MODEL]["properties"]["quality"]["enum"].append("max")
    reapi.schemas[MODEL]["properties"]["seed"] = {"type": "integer"}
    del reapi.schemas["veo3.1-lite"]
    check.run("reapi")
    kie.found = [price(), price(None, "z-image"), unlisted(), price(9.0, "qwen3", used=9.0, key="qwen3 1K")]
    check.run("kie")
    text = card(web, "reapi")
    assert "New models, not in this version: &lt;b&gt;muse-9&lt;/b&gt;" in text
    assert "No longer offered: veo3.1-lite" in text
    assert f"Changed fields quality: {MODEL}<" in text and f"New optional fields seed: {MODEL}<" in text
    text = card(web)
    assert "qwen3: $0.0450 instead of $0.0400, taken over" in text
    assert "nano-banana-2-lite, 1k: $0.0400 in the app, $0.0475 at kie.ai, not taken over" in text
    assert "z-image: $0.0400 in the app, – at kie.ai" in text and "No longer in the price list: qwen2" in text


def test_a_field_changed_at_many_models_is_one_line(web, reapi):
    check = web.app.state.service_check
    check.run("reapi")
    for schema in reapi.schemas.values():
        schema["properties"]["quality"]["enum"].append("max")
    check.run("reapi")
    [line] = [line for line in re.findall(r"<li>.*?</li>", card(web, "reapi")) if "Changed fields" in line]
    assert line == f"<li>Changed fields quality: {', '.join(sorted(built_in_ids()))}</li>"
    del reapi.schemas[MODEL]["properties"]["output"]
    check.run("reapi")
    assert check.view("reapi")["fields"]["output, quality"] == [MODEL]


def test_token_prices_name_their_unit(web, kie, beatapi):
    kie.found = [price(6000.0, "gpt-image-2-6-sunburst, text-to-image / image-to-image, Image Output"), price()]
    beatapi.found = [price(5.0, "gpt-image-2.6-flare-input"), price(0.009, "muse-image-2-image")]
    check = web.app.state.service_check
    check.accounts["beatapi"] = beatapi
    for service in ("kie", "beatapi"):
        check.run(service)
    assert "gpt-image-2-6-sunburst, text-to-image / image-to-image, Image Output, per 1M tokens: $" in card(web)
    assert "nano-banana-2-lite, 1k: $" in card(web)
    assert [(name, per_tokens) for name, *_, per_tokens in check.view("beatapi")["prices"]] == [
        ("gpt-image-2.6-flare-input", True), ("muse-image-2-image", False)]


def test_prices_that_differ_by_a_hundredth_of_a_credit_look_different(web, kie):
    kie.found = [Difference("seedream 5 Flash, text to image, 1K", 3.24, 3.23, True, 3.23, "seedream/5-flash")]
    web.app.state.service_check.run("kie")
    assert "1K: $0.016150 instead of $0.016200" in card(web)


def test_generate_warns_of_a_model_that_changed_or_is_gone(web, settings, reapi):
    create_project(settings, "Film")
    check = web.app.state.service_check

    def note(**choice) -> str:
        params = {"provider": "openai", "model": "gpt-image-2.6:sunburst", "service": "reapi",
                  "service_for": "gpt-image"} | choice
        text = web.get("/projects/Film/model-fields", params=params).text
        return " ".join(re.sub("<[^>]+>", "", part) for part in re.findall(r'<p class="job-note".*?</p>', text))

    check.run("reapi")
    assert note() == ""
    reapi.schemas[MODEL]["properties"]["quality"]["enum"].append("max")
    check.run("reapi")
    changed = "reAPI has changed the fields for GPT Image 2.6 Sunburst. The job may fail until the app has an update for it."
    assert note() == f"{changed} Settings"
    assert note(channel="adobe") == note(service="kie") == ""
    assert changed in web.get("/projects/Film/generate").text
    read(check, "reapi")
    assert note() == ""
    del reapi.schemas[MODEL]
    check.run("reapi")
    read(check, "reapi")
    assert note() == "reAPI no longer offers GPT Image 2.6 Sunburst. The job will probably fail. Settings"


def test_a_price_taken_over_counts_for_the_next_estimate(settings, clock):
    create_project(settings, "Film")
    rows = [{"modelDescription": row.pattern.replace("*", "x"),
             "creditPrice": 5 if row.key == "nano-banana-2-lite" else row.credits} for row in expected_rows()]
    listing = httpx.MockTransport(lambda request: httpx.Response(
        200, json={"code": 200, "data": {"records": rows, "total": len(rows)}}))

    def build(config):
        return FakeClient(), KieAccount(config.base_url, config.secret(), listing, prices=config.prices)

    def estimate() -> str:
        return client.post("/projects/Film/estimate", data={
            "provider": "google", "model": "nano-banana-2-lite", "service": "kie", "channel": "standard",
            "aspect": "16:9", "tier": "Full HD", "count": "2", "prompt": "a boat"}).text

    app = main.create_app(settings, clock, factories={"kie": build})
    with signed_in(app) as client:
        client.post("/settings/services/kie", data={"api_key": "kie-secret", "base_url": "https://api.kie.ai"})
        assert "≈ $0.040" in estimate()
        app.state.service_check.run("kie")
        assert "≈ $0.050" in estimate()
        assert "nano-banana-2-lite, 1k: $0.0250 instead of $0.0200, taken over" in card(client)


def test_mark_as_read_removes_the_notice_and_the_mark(web, kie):
    kie.found = [price()]
    check = web.app.state.service_check
    check.run("kie")
    page = web.get("/projects").text
    assert page.count('class="dot"') == 3 and DOT_OFF not in page  # gear, More and Settings in it
    [checked_at] = re.findall(r'name="checked_at" value="([^"]+)"', card(web))
    response = web.post("/settings/services/kie/check/read", data={"checked_at": checked_at}, follow_redirects=False)
    assert (response.status_code, response.headers["location"]) == (303, "/settings#service-kie")
    assert web.get("/projects").text.count(DOT_OFF) == 3
    assert "Mark as read" not in card(web) and "nothing new" in dialog(web)


def test_the_mark_has_a_text(web, kie):
    kie.found = [price()]
    web.app.state.service_check.run("kie")
    page = web.get("/projects").text
    label = "Settings – Daily check found changes"
    assert f'href="/settings" title="{label}" aria-label="{label}"' in page
    bar = page[page.index('<nav class="tabbar"'):]
    assert bar.count("Daily check found changes") == 2


def test_unknown_service_is_not_found(web):
    assert web.post("/settings/services/other/check/read", data={"checked_at": "x"}).status_code == 404


def until(condition, seconds=5):
    end = time.monotonic() + seconds
    while not condition() and time.monotonic() < end:
        time.sleep(0.01)
    assert condition()


@pytest.mark.service_check
def test_the_first_page_of_the_day_starts_the_check(web, kie, clock):
    gate = threading.Event()
    kie.price_differences = lambda: gate.wait(5) and Kie.price_differences(kie)
    assert "Checking now" in dialog(web)  # the page is there while the service has not answered yet
    assert web.get("/projects").status_code == 200
    fragment = web.get("/settings/services/kie/check").text
    assert "Checking now" in fragment and "<html" not in fragment
    kie.found = [price()]
    gate.set()
    until(lambda: "hx-get" not in web.get("/settings/services/kie/check").text)  # no more questions
    fragment = web.get("/settings/services/kie/check").text
    assert {'id="notices-kie" hx-swap-oob="true"', 'id="check-kie" hx-swap-oob="true"'} == set(
        re.findall(r'id="(?:notices|check)-\w+" hx-swap-oob="true"', fragment))
    assert "Checked on" in fragment and "nano-banana-2-lite" in fragment and DOT_OFF not in fragment
    page = web.get("/settings").text
    ids = re.findall(r' id="([^"]+)"', page)
    assert len(set(ids)) == len(ids)
    assert kie.asked == 1
    clock.advance(days=1)
    web.get("/projects")
    until(lambda: kie.asked == 2)


@pytest.mark.service_check
def test_only_a_page_after_the_sign_in_starts_the_check(settings, clock, kie):
    app = main.create_app(settings, clock, connections={"kie": (FakeClient(), kie)})
    with signed_in(app) as client:
        started = []
        app.state.service_check.start_due = lambda: started.append(1)
        client.get("/settings/services/kie/check")
        TestClient(app).get("/login")
        assert started == []
        client.get("/projects")
        assert started == [1]


@pytest.mark.service_check
def test_a_failure_in_the_thread_does_not_block_the_next_check(check, kie, usable, monkeypatch, caplog):
    monkeypatch.setattr(check, "run", lambda service: 1 / 0)
    check.start_due()
    until(lambda: "service check failed" in caplog.text and not check.view("kie")["running"])
    monkeypatch.undo()
    check.start_due()
    until(lambda: kie.asked == 1)


def test_shutdown_stops_the_check(settings, clock, reapi, kie):
    app = main.create_app(settings, clock, connections={"reapi": (FakeClient(), reapi), "kie": (FakeClient(), kie)})
    with signed_in(app):
        pass
    app.state.service_check.run_due()
    assert reapi.asked == [] and kie.asked == 0
