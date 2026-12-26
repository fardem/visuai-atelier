"""Settings page: key, addresses and switch of a service, connection test, account messages, server card."""

import re
import sqlite3
import threading

import pytest

from visuai_atelier import totp
from visuai_atelier.config import Settings
from visuai_atelier.db import Database
from visuai_atelier.kie.settings import load_kie_config
from visuai_atelier.main import create_app
from visuai_atelier.projects import create_project
from visuai_atelier.reapi.mcp import McpError
from visuai_atelier.reapi.settings import (
    DEFAULT_BASE_URL,
    DEFAULT_MCP_URL,
    ReapiConfig,
    load_reapi_config,
    save_reapi_config,
)
from visuai_atelier.web import settings_page

from .conftest import make_settings, signed_in
from .test_gallery import make_image
from .test_generate_web import FakeMcp
from .test_jobs import FakeClient, request

STORED_KEY = "sk-abcdefgh1234"
FORM = {"base_url": DEFAULT_BASE_URL, "mcp_url": DEFAULT_MCP_URL}
KIE_FORM = {"base_url": "https://api.kie.ai"}


class ClosableClient(FakeClient):
    closed = False

    def close(self):
        self.closed = True


class ClosableMcp(FakeMcp):
    closed = False

    def close(self):
        self.closed = True


class FakeFactory:
    """Records every config it builds from; without a key it builds nothing, like build_reapi."""

    def __init__(self):
        self.configs: list[ReapiConfig] = []
        self.built: list[tuple[ClosableClient, ClosableMcp]] = []
        self.balance = 4321
        self.error = None

    def __call__(self, config):
        self.configs.append(config)
        if not config.has_key:
            return None, None
        pair = (ClosableClient(), ClosableMcp(balance=self.balance, error=self.error))
        self.built.append(pair)
        return pair


def database(settings) -> Database:
    db = Database(settings.data_dir / "atelier.db")
    db.migrate()
    return db


@pytest.fixture
def factory():
    return FakeFactory()


@pytest.fixture
def web(tmp_path, clock, factory):
    """Signed in, with STORED_KEY in the database."""
    settings = make_settings(tmp_path)
    save_reapi_config(database(settings), STORED_KEY, DEFAULT_BASE_URL, DEFAULT_MCP_URL)
    with signed_in(create_app(settings, clock, factories={"reapi": factory})) as client:
        yield client


def stored(client) -> ReapiConfig:
    return load_reapi_config(client.app.state.db)


def service_block(page: str, service: str) -> str:
    """What the card Services shows of a service."""
    block = page[page.index(f'id="service-{service}"'):page.index('id="choice-hint"')]
    return block.split('<div class="service-block"')[0]


def setup_dialog(page: str, service: str) -> str:
    dialog = page[page.index(f'<dialog id="setup-{service}"'):]
    return dialog[:dialog.index("</dialog>")]


def open_dialogs(page: str) -> list[str]:
    return re.findall(r'<dialog id="setup-(\w+)"[^>]* open>', page)


def tick(page: str, service: str) -> str:
    """The attributes of the tick "Active" that decide how it looks."""
    box = re.search(r'<input type="checkbox" name="active"[^>]*>', service_block(page, service)).group(0)
    return " ".join(re.findall(r" (checked|disabled)\b", box))


def running_jobs(client, count: int) -> None:
    create_project(client.app.state.settings, "Film")
    jobs = client.app.state.jobs
    for number in range(count):
        job_id = jobs.create_job(request(), f"tok-{number}")
        with client.app.state.db.connect() as conn:
            conn.execute("UPDATE jobs SET status = 'processing' WHERE id = ?", (job_id,))


def test_only_the_masked_key_is_shown(web):
    page = web.get("/settings").text
    assert "••••1234" in page
    assert "sk-abcdefgh" not in page
    assert '<input type="password" name="api_key" autocomplete="new-password"' in page


def test_new_key_applies_without_restart(tmp_path, clock, factory):
    with signed_in(create_app(make_settings(tmp_path), clock, factories={"reapi": factory})) as client:
        assert client.app.state.jobs.clients["reapi"] is None
        response = client.post("/settings/services/reapi", data={"api_key": " sk-new-key-5678 ", **FORM})
        assert response.status_code == 200
        new_client, new_mcp = factory.built[-1]
        assert client.app.state.jobs.clients["reapi"] is new_client and client.app.state.accounts["reapi"] is new_mcp
        assert stored(client).api_key == "sk-new-key-5678"
        dialog = setup_dialog(response.text, "reapi")
        assert open_dialogs(response.text) == ["reapi"]
        assert "Saved" in dialog and "Connected: balance $4.32" in dialog and "••••5678" in dialog
        assert "sk-new-key" not in response.text


def test_failed_check_after_saving_keeps_the_new_key(web, factory):
    factory.error = McpError("MCP HTTP 401")
    response = web.post("/settings/services/reapi", data={"api_key": "sk-new-key-5678", **FORM})
    assert response.status_code == 200
    dialog = setup_dialog(response.text, "reapi")
    assert open_dialogs(response.text) == ["reapi"]
    assert "Saved" in dialog and "No connection: MCP HTTP 401" in dialog and "sk-new-key" not in response.text
    assert stored(web).api_key == "sk-new-key-5678"
    assert web.app.state.jobs.clients["reapi"] is factory.built[-1][0]


def test_first_key_resumes_pending_jobs(tmp_path, clock, factory):
    resumed = threading.Event()
    with signed_in(create_app(make_settings(tmp_path), clock, factories={"reapi": factory})) as client:
        def resume_pending(service):
            assert service == "reapi"
            resumed.set()
            return []

        client.app.state.jobs.resume_pending = resume_pending
        assert client.post("/settings/services/reapi", data={"api_key": "sk-new-key-5678", **FORM}).status_code == 200
        assert resumed.wait(timeout=5)


@pytest.mark.parametrize("before", [None, True, False])
def test_the_first_key_switches_the_service_on(tmp_path, clock, factory, before):
    with signed_in(create_app(make_settings(tmp_path), clock, factories={"reapi": factory})) as client:
        if before is not None:
            client.app.state.db.set_setting("reapi.active", before)
        response = client.post("/settings/services/reapi", data={"api_key": "sk-new-key-5678", **FORM})
        assert client.app.state.db.get_setting("reapi.active") is True and tick(response.text, "reapi") == "checked"


@pytest.mark.parametrize("data", [{"api_key": "sk-new-key-5678", **FORM}, FORM, {"remove_key": "1"}],
                         ids=["new key", "same values", "key removed"])
@pytest.mark.parametrize("active", [None, True, False])
def test_saving_leaves_the_switch(web, data, active):
    db = web.app.state.db
    if active is not None:
        db.set_setting("reapi.active", active)
    assert web.post("/settings/services/reapi", data=data | {"active": "1"}).status_code == 200
    assert db.get_setting("reapi.active") is active


def test_empty_key_field_keeps_the_key(web, factory):
    response = web.post("/settings/services/reapi", follow_redirects=False,
                        data={"api_key": "", **FORM, "mcp_url": "https://proxy.example.com/mcp"})
    assert (response.status_code, response.headers["location"]) == (303, "/settings?reapi=saved#service-reapi")
    assert stored(web) == ReapiConfig(STORED_KEY, DEFAULT_BASE_URL, "https://proxy.example.com/mcp")
    assert factory.configs[-1] == stored(web)
    assert factory.built[-1][1].balance_calls == 0  # no new key, no automatic test
    page = web.get(response.headers["location"]).text
    assert "Saved" in service_block(page, "reapi") and "Saved" not in service_block(page, "kie")
    assert open_dialogs(page) == []


def test_a_form_without_changes_counts_as_saved(web):
    page = web.post("/settings/services/reapi", data={"api_key": "", **FORM}).text
    assert "Saved" in service_block(page, "reapi") and open_dialogs(page) == []
    assert stored(web) == ReapiConfig(STORED_KEY, DEFAULT_BASE_URL, DEFAULT_MCP_URL)


KEY_MISSING = "Enter the key."


@pytest.mark.parametrize("data", [KIE_FORM, {"base_url": " https://api.kie.ai/ "}, {}, KIE_FORM | {"api_key": "  "}],
                         ids=["same address", "same address with a slash", "no field", "spaces as a key"])
def test_saving_without_a_key_asks_for_it(client, data):
    response = client.post("/settings/services/kie", data=data, follow_redirects=False)
    assert response.status_code == 400 and open_dialogs(response.text) == ["kie"]
    dialog = setup_dialog(response.text, "kie")
    assert f'id="kie-api_key-error" role="alert">{KEY_MISSING}</p>' in dialog and response.text.count(KEY_MISSING) == 1
    assert re.search(r'name="api_key" [^>]* aria-invalid="true" aria-describedby="kie-api_key-error" autofocus', dialog)
    assert "Saved" not in response.text
    assert client.app.state.db.get_setting("kie.base_url") is None


def test_a_changed_address_is_saved_without_a_key(client):
    response = client.post("/settings/services/kie", data={"base_url": "https://proxy.example.com"}, follow_redirects=False)
    assert (response.status_code, response.headers["location"]) == (303, "/settings?kie=saved#service-kie")
    assert load_kie_config(client.app.state.db).base_url == "https://proxy.example.com"
    again = client.post("/settings/services/kie", data={"base_url": "https://proxy.example.com"})
    assert again.status_code == 400 and KEY_MISSING in again.text  # nothing left to save


def test_a_bad_address_is_named_before_the_missing_key(client):
    response = client.post("/settings/services/kie", data={"base_url": "http://10.0.0.1"})
    assert response.status_code == 400 and KEY_MISSING not in response.text
    assert "The address must start with https://" in setup_dialog(response.text, "kie")


def test_a_key_that_is_already_gone_can_be_removed(client):  # e.g. removed in another tab
    response = client.post("/settings/services/kie", data={"remove_key": "1"}, follow_redirects=False)
    assert (response.status_code, response.headers["location"]) == (303, "/settings?kie=key_removed#service-kie")


def test_unknown_values_in_the_address_show_nothing(web):
    plain = web.get("/settings").text
    assert web.get("/settings?reapi=<b>&kie=settings.service.error.key&other=saved").text == plain


def test_remove_key_refused_while_a_job_runs(web):
    running_jobs(web, 1)
    before = web.app.state.jobs.clients["reapi"]
    response = web.post("/settings/services/reapi", data={"remove_key": "1"})
    assert response.status_code == 409 and open_dialogs(response.text) == ["reapi"]
    assert "The key cannot be removed while jobs are running." in setup_dialog(response.text, "reapi")
    assert stored(web).api_key == STORED_KEY
    assert web.app.state.jobs.clients["reapi"] is before


def test_remove_key(web):
    create_project(web.app.state.settings, "Film")
    response = web.post("/settings/services/reapi", data={"remove_key": "1"}, follow_redirects=False)
    assert (response.status_code, response.headers["location"]) == (303, "/settings?reapi=key_removed#service-reapi")
    assert stored(web) == ReapiConfig("", DEFAULT_BASE_URL, DEFAULT_MCP_URL)
    assert web.app.state.jobs.clients["reapi"] is None and web.app.state.accounts["reapi"] is None
    page = web.get(response.headers["location"]).text
    block = service_block(page, "reapi")
    assert "Key removed" in block and "No key" in block and tick(page, "reapi") == "disabled"
    assert open_dialogs(page) == []
    assert "Generating is not configured" in web.get("/projects/Film/generate").text


def test_remove_form_asks_first(web):
    page = web.get("/settings").text
    assert 'name="remove_key" value="1"' in setup_dialog(page, "reapi")
    assert 'data-confirm="Remove the reAPI key?' in setup_dialog(page, "reapi")
    assert "Remove key</button>" not in setup_dialog(page, "kie")  # no key stored


def test_bad_address_is_not_saved(web, factory):
    built = len(factory.configs)
    data = {"api_key": "sk-other-9999", "base_url": "http://api.reapi.ai/v1", "mcp_url": DEFAULT_MCP_URL}
    response = web.post("/settings/services/reapi", data=data)
    assert response.status_code == 400
    assert stored(web) == ReapiConfig(STORED_KEY, DEFAULT_BASE_URL, DEFAULT_MCP_URL)
    assert len(factory.configs) == built
    dialog = setup_dialog(response.text, "reapi")
    assert open_dialogs(response.text) == ["reapi"]
    assert "The address must start with https://" in dialog
    assert re.search(r'name="base_url" [^>]*value="http://api.reapi.ai/v1"[^>]* aria-invalid="true"[^>]* autofocus', dialog)
    assert "sk-other" not in response.text


@pytest.mark.parametrize("setting, before", [
    ("reapi.api_key", STORED_KEY), ("reapi.base_url", STORED_KEY), ("reapi.mcp_url", STORED_KEY),
    ("reapi.api_key", ""), ("reapi.active", ""),  # only the first key writes the switch
])
def test_a_failure_while_saving_changes_nothing(web, setting, before):
    db, running = web.app.state.db, web.app.state.jobs.clients["reapi"]
    db.set_setting("reapi.api_key", before)
    with db.connect() as conn:
        for event in ("INSERT", "UPDATE"):
            conn.execute(f"CREATE TRIGGER fail_{event} BEFORE {event} ON settings WHEN NEW.key = '{setting}' "
                         "BEGIN SELECT RAISE(ABORT, 'disk full'); END")
    data = {"api_key": "sk-new-key-5678", "base_url": "https://proxy.example.com/v1",
            "mcp_url": "https://proxy.example.com/mcp"}
    with pytest.raises(sqlite3.IntegrityError, match="disk full"):
        web.post("/settings/services/reapi", data=data)
    assert stored(web) == ReapiConfig(before, DEFAULT_BASE_URL, DEFAULT_MCP_URL)
    assert db.get_setting("reapi.active") is None
    assert web.app.state.jobs.clients["reapi"] is running


KEY_REFUSED = "The key contains characters that a key cannot have."


@pytest.mark.parametrize("key", ["••••1234", "sk-abc\u200bdef12345", "sk-abc\ndef12345"])
def test_a_key_that_cannot_be_sent_is_refused(web, factory, key):
    built = len(factory.configs)
    data = {"api_key": key, **FORM, "mcp_url": "https://proxy.example.com/mcp"}
    response = web.post("/settings/services/reapi", data=data)
    assert response.status_code == 400 and open_dialogs(response.text) == ["reapi"]
    dialog = setup_dialog(response.text, "reapi")
    assert KEY_REFUSED in dialog and 'value="https://proxy.example.com/mcp"' in dialog
    assert re.search(r'name="api_key" [^>]* aria-invalid="true"[^>]* autofocus', dialog)
    assert "def12345" not in response.text
    assert stored(web) == ReapiConfig(STORED_KEY, DEFAULT_BASE_URL, DEFAULT_MCP_URL)
    test = web.post("/settings/services/reapi/test", data=data)
    assert test.status_code == 200 and KEY_REFUSED in test.text
    assert len(factory.configs) == built


@pytest.mark.parametrize("url", ["https://api.kie.ai\u200b", "https://api.kie.ai/v1\u200b", "https://“api.kie.ai”"])
def test_an_address_with_a_character_that_cannot_be_seen_or_opened_is_refused(client, url):
    data = {"api_key": "good-key-1234", "base_url": url}
    response = client.post("/settings/services/kie", data=data)
    assert response.status_code == 400 and "The address must start with https://" in response.text
    assert client.app.state.db.get_setting("kie.api_key") is None
    assert client.app.state.db.get_setting("kie.base_url") is None
    test = client.post("/settings/services/kie/test", data=data)
    assert test.status_code == 200 and "The address must start with https://" in test.text


@pytest.mark.parametrize("setting, value", [("kie.api_key", "sk-abc\u200bdef12345"),
                                            ("kie.base_url", "https://api.kie.ai\u200b")])
def test_an_unusable_stored_value_switches_off_only_its_service(settings, clock, caplog, monkeypatch, setting, value):
    monkeypatch.setattr(settings_page, "_balance_check", lambda *args: {"state": "ok", "balance": 1_000_000})
    db = database(settings)
    save_reapi_config(db, STORED_KEY, DEFAULT_BASE_URL, DEFAULT_MCP_URL)
    db.set_settings({"kie.api_key": "good-key-1234", setting: value})
    app = create_app(settings, clock)
    assert "kie is off: its key or address cannot be used" in caplog.text and "abc" not in caplog.text
    with signed_in(app) as client:
        assert app.state.jobs.clients["kie"] is None and app.state.jobs.clients["reapi"] is not None
        page = client.get("/settings").text
        block = service_block(page, "kie")
        assert "Key or address not valid" in block and "Change" in block and "/balance" not in block
        assert "not valid" not in service_block(page, "reapi")
        assert re.findall(r'id="kie-(\w+)-error"', setup_dialog(page, "kie")) == [setting.removeprefix("kie.")]
        assert "-error" not in setup_dialog(page, "reapi") and open_dialogs(page) == []
        response = client.post("/settings/services/kie", data={"api_key": "good-key-1234", **KIE_FORM})
        assert response.status_code == 200 and "Saved" in response.text
        assert "not valid" not in service_block(response.text, "kie")
        assert app.state.jobs.clients["kie"] is not None


def test_an_unusable_stored_mcp_address_switches_reapi_off(settings, clock):
    db = database(settings)
    save_reapi_config(db, STORED_KEY, DEFAULT_BASE_URL, DEFAULT_MCP_URL)
    db.set_setting("reapi.mcp_url", "https://api\u200b.reapi.ai/api/mcp")
    with signed_in(create_app(settings, clock)) as client:
        assert client.app.state.jobs.clients["reapi"] is None
        page = client.get("/settings").text
        assert "Key or address not valid" in service_block(page, "reapi")
        assert re.search(r'name="mcp_url" [^>]* aria-invalid="true"[^>]* autofocus', setup_dialog(page, "reapi"))


def test_an_unusable_stored_key_is_named_until_it_is_replaced_or_removed(settings, clock):
    db = database(settings)
    db.set_setting("kie.api_key", "sk-abc\u200bdef12345")
    with signed_in(create_app(settings, clock)) as client:
        test = client.post("/settings/services/kie/test", data=KIE_FORM)
        assert test.status_code == 200 and KEY_REFUSED in test.text
        saved = client.post("/settings/services/kie", data=KIE_FORM)
        assert saved.status_code == 400 and KEY_REFUSED in saved.text
        assert client.post("/settings/services/kie", data={"remove_key": "1"}).status_code == 200
        assert load_kie_config(db).api_key == ""


def test_connection_test_uses_unsaved_values(web, factory):
    before = web.app.state.jobs.clients["reapi"]
    data = {"api_key": "sk-trial-0000", "base_url": "https://proxy.example.com/v1",
            "mcp_url": "https://proxy.example.com/mcp"}
    response = web.post("/settings/services/reapi/test", data=data)
    assert response.status_code == 200
    assert factory.configs[-1] == ReapiConfig("sk-trial-0000", "https://proxy.example.com/v1",
                                              "https://proxy.example.com/mcp")
    assert "Connected: balance $4.32" in response.text
    assert factory.built[-1][1].closed
    assert stored(web) == ReapiConfig(STORED_KEY, DEFAULT_BASE_URL, DEFAULT_MCP_URL)
    assert web.app.state.jobs.clients["reapi"] is before
    web.post("/settings/services/reapi/test", data={"api_key": "", **FORM})
    assert factory.configs[-1].api_key == STORED_KEY


def test_connection_test_failure(web, factory):
    factory.error = McpError("MCP HTTP 401")
    response = web.post("/settings/services/reapi/test", data={"api_key": "sk-wrong-4444", **FORM})
    assert response.status_code == 200
    assert "No connection: MCP HTTP 401" in response.text
    assert "sk-wrong" not in response.text
    client, mcp = factory.built[-1]
    assert client.closed and mcp.closed


def test_connection_test_hides_a_quoted_key(web, factory):
    factory.error = McpError("MCP error 401: invalid key sk-wrong-4444")
    response = web.post("/settings/services/reapi/test", data={"api_key": "sk-wrong-4444", **FORM})
    assert "invalid key" in response.text and "sk-wrong" not in response.text


def test_connection_test_checks_the_addresses(web, factory):
    built = len(factory.configs)
    response = web.post("/settings/services/reapi/test", data={**FORM, "mcp_url": "https://192.168.1.5/mcp"})
    assert response.status_code == 200
    assert "MCP address: The address must start with https://" in response.text
    assert len(factory.configs) == built


def test_connection_test_without_key(tmp_path, clock, factory):
    with signed_in(create_app(make_settings(tmp_path), clock, factories={"reapi": factory})) as client:
        response = client.post("/settings/services/reapi/test", data={"api_key": "", **FORM})
    assert response.status_code == 200
    assert "No key" in response.text
    assert all(not config.has_key for config in factory.configs)


def test_running_jobs_notice(web):
    assert "still running" not in web.get("/settings").text
    running_jobs(web, 2)
    page = web.get("/settings").text
    dialog = setup_dialog(page, "reapi")
    assert dialog.index("2 jobs are still running.") < dialog.index("New key</label>")
    assert "still running" not in service_block(page, "reapi") + setup_dialog(page, "kie")


# ---- The tick "Active" ----

def switch(client, active: str, service="reapi"):
    return client.post(f"/settings/services/{service}/active", data={"active": active} if active else {})


def test_the_switch_changes_only_its_service(web):
    db = web.app.state.db
    db.set_setting("kie.api_key", "kie-abcdefgh5678")

    def settings_rows() -> dict:
        with db.connect() as conn:
            return dict(conn.execute("SELECT key, value FROM settings").fetchall())

    before, running = settings_rows(), web.app.state.jobs.clients["reapi"]
    for sent, value in (("", False), ("1", True), ("0", False)):  # an unticked box sends no field
        assert switch(web, sent).status_code == 200
        assert db.get_setting("reapi.active") is value
        assert {key: old for key, old in settings_rows().items() if key != "reapi.active"} == before
    page = web.get("/settings").text
    assert tick(page, "reapi") == "" and tick(page, "kie") == "checked"
    assert web.app.state.jobs.clients["reapi"] is running


def test_a_service_without_a_key_cannot_be_switched_on(client):
    assert tick(client.get("/settings").text, "kie") == "disabled"  # though no stored value counts as active
    assert switch(client, "1", "kie").status_code == 409
    assert client.app.state.db.get_setting("kie.active") is None
    assert switch(client, "1", "other").status_code == 404


def test_the_answer_to_the_switch_holds_what_changes_around_it(web):
    answer = switch(web, "").text
    parts = re.findall(r'<(\w+)[^>]* hx-swap-oob="([^"]+)"', answer)
    assert parts == [("div", "true"), ("div", "true"), ("a", "true"), ("span", "outerHTML:.tabbar .dot"),
                     ("span", "outerHTML:.topbar .balance")]
    assert 'id="notices-reapi"' in answer and 'hx-get="/balance"' in answer
    link = r'<a class="icon-btn" id="settings-link"[^>]* aria-current="page"'
    assert re.search(link, answer) and re.search(link, web.get("/settings").text)
    assert not re.search(link, web.get("/projects").text)
    assert "Daily check</h3>" not in answer and "Not checked yet" in switch(web, "1").text


def test_no_answer_holds_the_key(web, factory):
    factory.error = McpError(f"MCP HTTP 401: {STORED_KEY}")
    typed = "sk-typed-key-9999"
    answers = [web.get("/settings"), switch(web, ""), switch(web, "1"),
               web.get("/settings/services/reapi/balance"), web.get("/settings/services/reapi/check"),
               web.post("/settings/services/reapi/test", data=FORM),
               web.post("/settings/services/reapi", data={"api_key": typed, "base_url": "http://x", "mcp_url": "y"}),
               web.post("/settings/services/reapi", data={"api_key": typed + "\u200b", **FORM}),
               web.post("/settings/services/reapi", data=FORM)]
    factory.error = McpError(f"MCP HTTP 401: {typed}")
    answers += [web.post("/settings/services/reapi/test", data={"api_key": typed, **FORM}),
                web.post("/settings/services/reapi", data={"api_key": typed, **FORM})]
    for answer in answers:
        assert STORED_KEY[:-4] not in answer.text and typed[:-4] not in answer.text, answer.url


def test_server_card_has_no_reapi_rows(client):
    page = client.get("/settings").text
    assert "REAPI_BASE_URL" not in page and "REAPI_MCP_URL" not in page
    assert "VERSION" not in page  # stands in the footer
    assert "These values are in .env and apply after a restart." in page


def test_cards_in_order(client):
    page = client.get("/settings").text
    titles = ["Services", "Account", "Folder template", "Server", "Test public link", "Recent public access"]
    positions = [page.index(f"<h3>{title}</h3>") for title in titles]
    assert positions == sorted(positions)


def server_card(page: str) -> str:
    card = page[page.index('<section class="card wide" id="server">'):]
    return card[:card.index("</section>")]


def test_the_server_card_lists_every_setting(tmp_path):
    rows = settings_page.server_rows(make_settings(tmp_path, folder_trash="_bin", trash_days=7))
    names = [name for name, _ in rows]
    assert sorted(names) == sorted(field.upper() for field in Settings.model_fields)
    assert names[names.index("FOLDER_META") + 1] == "FOLDER_TRASH"
    assert names[names.index("THUMB_CACHE_DAYS") + 1] == "TRASH_DAYS"
    values = dict(rows)
    assert (values["FOLDER_TRASH"], values["TRASH_DAYS"]) == ("_bin", "7")


@pytest.mark.parametrize("umask, shown", [(None, "—"), ("", "—"), ("0", "000"), ("002", "002"), ("0027", "027")])
def test_the_umask_is_shown_as_an_octal_mask(tmp_path, umask, shown):
    assert dict(settings_page.server_rows(make_settings(tmp_path, umask=umask)))["UMASK"] == shown


def test_the_server_card_says_whom_the_references_folder_concerns(client):
    card = server_card(client.get("/settings").text)
    assert '<th>FOLDER_REFERENCES</th><td class="mono">References <span class="muted">older projects</span></td>' in card
    assert card.count("older projects") == 1


def test_server_values_stand_in_two_tables(client):
    card = server_card(client.get("/settings").text)
    tables = re.findall(r'<table class="values">(.*?)</table>', card, re.S)
    names = [re.findall(r"<th>([A-Z_]+)</th>", table) for table in tables]
    assert len(names) == 2 and len(names[0]) - len(names[1]) in (0, 1)
    assert names[0][0] == "BASE_DIR" and names[1][-1] == "UMASK"


def add_access(client, count):
    with client.app.state.db.connect() as conn:
        for number in range(count):
            conn.execute("INSERT INTO webtemp_access (ts, ip, status) VALUES (?, '203.0.113.9', 200)",
                         (f"2026-12-19T10:{number:02d}:00",))


def access_rows(page: str) -> int:
    card = page[page.index('id="access-log"'):]
    return card[:card.index("</section>")].count("<td>2026-12-19 10:")


def test_access_log_shows_the_newest_ten(client):
    add_access(client, 12)
    page = client.get("/settings").text
    assert access_rows(page) == 10 and "<td>2026-12-19 10:11:00</td>" in page
    assert '<a class="btn" href="/settings?access=all#access-log">Show all 12</a>' in page
    every = client.get("/settings?access=all").text
    assert access_rows(every) == 12
    assert '<a class="btn" href="/settings#access-log">Show the newest 10</a>' in every


def test_access_log_without_more_rows_has_no_button(client):
    add_access(client, 10)
    page = client.get("/settings").text
    assert access_rows(page) == 10 and "Show all" not in page


def marks(page: str) -> dict[str, tuple[str, str]]:
    """Address of each form or button in a card → the mark in the address and the id of the card."""
    cards = re.findall(r'<section class="card[^"]*" id="([^"]+)">(.*?)</section>', page, re.S)
    return {address: (mark, card) for card, content in cards
            for address, mark in re.findall(r'action="([^"#]+)#?([^"]*)"', content)}


def test_forms_lead_back_to_their_card(client, settings):
    """These four can answer with the page itself, so the mark must stand in the address of the form."""
    make_image(create_project(settings, "Film") / "References" / "a.png")
    client.post("/projects/Film/select")
    client.post("/account/two-factor/start")
    page = client.get("/settings")
    found = marks(page.text)
    users, user_id = client.app.state.users, page.context["user"].id
    users.enable_two_factor(user_id, totp.code_at(users.two_factor(user_id).pending, totp.step_of(users.clock())))
    found |= marks(client.get("/settings").text)
    for address, card in (("/settings/webtemp-test", "handover-test"),
                          ("/settings/folder-template", "folder-template"),
                          ("/account/two-factor/enable", "two-factor"),
                          ("/account/two-factor/recovery-codes", "two-factor")):
        assert found[address] == (card, card), address


def test_account_messages(client):
    page = client.get("/settings").text
    assert '<form method="post" action="/account/password"' in page
    assert 'action="/account/logout-all"' in page
    assert "Password changed; other devices are signed out." in client.get("/settings?account=saved").text
    wrong = client.get("/settings?account_error=account.error.password_wrong").text
    assert "The current password is wrong." in wrong
    short = client.get("/settings?account_error=account.error.password_short").text
    assert "The password needs at least 10 characters." in short


def test_unknown_account_error_is_ignored(client):
    page = client.get("/settings?account_error=login.error.invalid").text
    assert "Wrong username or password." not in page and "login.error.invalid" not in page


def template_field(page: str) -> str:
    return re.search(r'<textarea name="folders"[^>]*>(.*?)</textarea>', page, re.S).group(1)


def test_folder_template_card_shows_the_default(client):
    page = client.get("/settings").text
    assert template_field(page) == "Referenzen\nShots\nAssets\nImages"
    assert 'action="/settings/folder-template#folder-template"' in page


def test_save_folder_template(client):
    response = client.post("/settings/folder-template", data={"references": "Refs", "folders": "Images/A\r\n\r\nimages/a\r\nrefs/B\r\n"},
                           follow_redirects=False)
    assert response.status_code == 303
    assert client.app.state.db.get_setting("ui.folder_template") == ["Images/A", "Refs/B"]
    assert client.app.state.db.get_setting("ui.references_folder") == "Refs"
    page = client.get(response.headers["location"]).text
    assert "Folder template saved." in page
    assert template_field(page) == "Images/A\nRefs/B" and 'name="references" id="references" value="Refs"' in page


def test_invalid_folder_template_names_the_line(client):
    response = client.post("/settings/folder-template", data={"folders": "Images/A\nInbox/x\n"})
    assert response.status_code == 400
    assert "Line 2: “Inbox/x” is not allowed." in response.text
    assert template_field(response.text) == "Images/A\nInbox/x\n"
    assert 'aria-invalid="true"' in response.text
    assert client.app.state.db.get_setting("ui.folder_template") is None


@pytest.mark.parametrize("name", ["Inbox", "images", "_x", "a/b"])
def test_unusable_references_folder_is_refused(client, name):
    response = client.post("/settings/folder-template", data={"references": name, "folders": "Shots"})
    assert response.status_code == 400 and "This name cannot be used as a folder for references." in response.text
    assert client.app.state.db.get_setting("ui.references_folder") is None
    assert client.app.state.db.get_setting("ui.folder_template") is None


def order_card(page: str) -> str:
    card = page[page.index('<section class="card" id="folder-order">'):]
    return card[:card.index("</section>")]


def order_rows(page: str) -> list[tuple[str, str]]:
    rows = re.findall(r'<input type="hidden" name="order" value="([^"]+)"><label class="check">'
                      r'<input type="checkbox" name="folders" value="([^"]+)"( checked)?>', order_card(page))
    assert all(name == ticked for name, ticked, _ in rows)
    return [(name, checked) for name, _, checked in rows]


def test_folder_order_card_starts_with_the_template(client, settings):
    project = create_project(settings, "Film")  # with References, which shares the row of Referenzen
    (project / "Props").mkdir()
    page = client.get("/settings").text
    assert order_rows(page) == [("Referenzen", ""), ("Shots", ""), ("Assets", ""), ("Images", ""), ("Props", "")]
    assert 'action="/settings/folder-order"' in order_card(page)


def test_folder_order_arrows_stop_at_the_ends(client):
    card = order_card(client.get("/settings").text)
    assert 'data-move="-1" aria-label="Move up: Referenzen" title="Move up" disabled>' in card
    assert 'data-move="1" aria-label="Move down: Referenzen" title="Move down">' in card
    assert 'data-move="-1" aria-label="Move up: Images" title="Move up">' in card
    assert 'data-move="1" aria-label="Move down: Images" title="Move down" disabled>' in card


def test_save_folder_order(client):
    data = {"order": ["Images", "Assets", "assets", "Inbox", "_x", "Referenzen", "Shots"], "folders": ["Assets", "Referenzen"]}
    response = client.post("/settings/folder-order", data=data, follow_redirects=False)
    assert response.status_code == 303
    assert client.app.state.db.get_setting("ui.folder_order") == ["Images", "Assets", "Referenzen", "Shots"]
    assert client.app.state.db.get_setting("ui.library_folders") == ["Assets", "Referenzen"]
    page = client.get(response.headers["location"]).text
    assert "Folders saved." in page
    assert order_rows(page) == [("Images", ""), ("Assets", " checked"), ("Referenzen", " checked"), ("Shots", "")]


def test_unticking_every_folder_shows_all(client):
    client.app.state.db.set_setting("ui.library_folders", ["Images"])
    client.post("/settings/folder-order", data={"order": ["Images"]})
    assert client.app.state.db.get_setting("ui.library_folders") == []


def test_folder_template_card_follows_the_configured_folders(tmp_path, clock):
    with signed_in(create_app(make_settings(tmp_path, folder_images="Bilder"), clock)) as client:
        shown = template_field(client.get("/settings").text)
        assert shown.splitlines()[3] == "Bilder" and "Images" not in shown
        response = client.post("/settings/folder-template", data={"folders": shown}, follow_redirects=False)
        assert response.status_code == 303
        assert client.app.state.db.get_setting("ui.folder_template") == shown.splitlines()
