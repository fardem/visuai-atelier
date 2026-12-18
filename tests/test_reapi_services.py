import re

import pytest
from fastapi.testclient import TestClient

from visuai_atelier.db import Database
from visuai_atelier.jobs import JobService
from visuai_atelier.main import create_app
from visuai_atelier.projects import create_project
from visuai_atelier.reapi import mcp as mcp_module
from visuai_atelier.reapi.client import TaskState
from visuai_atelier.reapi.services import apply_reapi_config, build_reapi
from visuai_atelier.reapi.settings import DEFAULT_BASE_URL, DEFAULT_MCP_URL, ReapiConfig, save_reapi_config

from .conftest import make_settings
from .test_generate_web import FakeMcp
from .test_jobs import CDN, FakeClient, FakeHandover, request


class Closable(FakeClient):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.closed = False

    def close(self):
        self.closed = True


def config(key="sk-new-0000"):
    return ReapiConfig(key, DEFAULT_BASE_URL, DEFAULT_MCP_URL)


@pytest.fixture
def db(settings) -> Database:
    database = Database(settings.data_dir / "atelier.db")
    database.migrate()
    return database


@pytest.fixture
def handover(clock) -> FakeHandover:
    return FakeHandover(clock)


@pytest.fixture
def project(settings):
    return create_project(settings, "Film")


def test_app_without_key_has_job_service_without_client(client):
    assert client.app.state.jobs.client is None and client.app.state.mcp is None


def test_build_reapi_without_key():
    assert build_reapi(config("")) == (None, None)


def test_key_from_env_reaches_the_factory(tmp_path, clock):
    seen = []
    factory = lambda cfg: (seen.append(cfg), (FakeClient(), FakeMcp()))[1]  # noqa: E731
    settings = make_settings(tmp_path, reapi_api_key="sk-test12345")
    with TestClient(create_app(settings, clock, reapi_factory=factory)) as client:
        assert seen[0].api_key == "sk-test12345"
        assert isinstance(client.app.state.jobs.client, FakeClient)


def test_key_in_database_reaches_the_factory(tmp_path, clock):
    settings = make_settings(tmp_path)
    database = Database(settings.data_dir / "atelier.db")
    database.migrate()
    save_reapi_config(database, "sk-stored-1234", DEFAULT_BASE_URL, DEFAULT_MCP_URL)
    seen = []
    factory = lambda cfg: (seen.append(cfg), (FakeClient(), FakeMcp()))[1]  # noqa: E731
    with TestClient(create_app(settings, clock, reapi_factory=factory)):
        assert seen[0].api_key == "sk-stored-1234"


def test_apply_swaps_clients_and_resets_balance(tmp_path, clock):
    old_client, old_mcp = Closable(), FakeMcp()
    new_client, new_mcp = Closable(), FakeMcp()
    app = create_app(make_settings(tmp_path), clock, reapi_client=old_client, mcp=old_mcp,
                     reapi_factory=lambda cfg: (new_client, new_mcp))
    app.state.balance_cache.update(at=clock(), value=5)
    assert apply_reapi_config(app, config()) is False
    assert app.state.jobs.client is new_client and app.state.mcp is new_mcp
    assert app.state.balance_cache == {"at": None, "value": None}
    assert old_client in app.state.retired_reapi and old_mcp in app.state.retired_reapi
    assert not old_client.closed  # a worker may still use it


def test_apply_reports_first_key(tmp_path, clock):
    new_client = Closable()
    app = create_app(make_settings(tmp_path), clock, reapi_factory=lambda cfg: (new_client, FakeMcp()) if cfg.has_key else (None, None))
    assert app.state.jobs.client is None
    assert apply_reapi_config(app, config()) is True
    assert app.state.jobs.client is new_client


def test_apply_removing_key_clears_client(tmp_path, clock):
    app = create_app(make_settings(tmp_path), clock, reapi_client=FakeClient(), mcp=FakeMcp(),
                     reapi_factory=lambda cfg: (None, None))
    assert apply_reapi_config(app, config("")) is False
    assert app.state.jobs.client is None and app.state.mcp is None


def test_retired_clients_closed_on_shutdown(tmp_path, clock):
    old, new = Closable(), Closable()
    app = create_app(make_settings(tmp_path), clock, reapi_client=old, mcp=FakeMcp(),
                     reapi_factory=lambda cfg: (new, FakeMcp()))
    with TestClient(app):
        apply_reapi_config(app, config())
        assert not old.closed
    assert old.closed


def test_running_job_polls_with_the_new_client(settings, db, project, clock):
    a = FakeClient(states=[TaskState("processing", [], 0)])
    b = FakeClient(states=[TaskState("completed", [f"{CDN}/0.png"], 10)])
    service = JobService(settings, db, FakeHandover(clock), a, clock,
                         sleep=lambda _: setattr(service, "client", b))
    job_id = service.create_job(request(), "tok")
    service.run_job(job_id)
    assert service.get_job(job_id)["status"] == "completed" and b.polls


def test_generate_page_disabled_without_key(client, project):
    page = client.get("/projects/Film/generate")
    assert page.status_code == 200
    assert re.search(r'<button type="submit"[^>]*\bdisabled\b', page.text) and "Generating is not configured" in page.text
    assert client.post("/projects/Film/generate", data={"client_token": "x", "prompt": "p"}).status_code == 503


def test_recheck_without_key_is_503(client, db, project):
    job_id = client.app.state.jobs.create_job(request(), "tok")
    with db.connect() as conn:
        conn.execute("UPDATE jobs SET status = 'unknown' WHERE id = ?", (job_id,))
    assert client.post(f"/jobs/{job_id}/recheck").status_code == 503


def test_job_pages_work_without_key(client, project):
    job_id = client.app.state.jobs.create_job(request(), "tok")
    assert client.get(f"/jobs/{job_id}").status_code == 200
    assert client.get(f"/jobs/{job_id}/status").status_code == 200
    assert client.get("/projects/Film/jobs").status_code == 200
    assert client.get("/balance").status_code == 200


def test_mcp_command_reads_key_from_database(monkeypatch, tmp_path, capsys):
    settings = make_settings(tmp_path)
    database = Database(settings.data_dir / "atelier.db")
    database.migrate()
    save_reapi_config(database, "sk-cli-1234", DEFAULT_BASE_URL, "https://mcp.example.com/mcp")
    seen = {}

    class Fake(FakeMcp):
        last_format = "json"
        initialized = True

        def __init__(self, url, key):
            super().__init__()
            seen.update(url=url, key=key.get_secret_value())

    monkeypatch.setattr(mcp_module, "load_settings", lambda: settings)
    monkeypatch.setattr(mcp_module, "ReapiMcp", Fake)
    mcp_module.main()
    assert seen == {"url": "https://mcp.example.com/mcp", "key": "sk-cli-1234"}
    assert "balance" in capsys.readouterr().out


def test_mcp_command_without_key(monkeypatch, tmp_path):
    monkeypatch.setattr(mcp_module, "load_settings", lambda: make_settings(tmp_path))
    with pytest.raises(SystemExit, match="no reAPI key: set it in the Atelier settings"):
        mcp_module.main()


def test_factory_built_objects_closed_on_shutdown_but_injected_not(tmp_path, clock):
    built, built_mcp = Closable(), Closable()
    app = create_app(make_settings(tmp_path), clock, reapi_factory=lambda cfg: (built, built_mcp))
    with TestClient(app):
        pass
    assert built.closed and built_mcp.closed
    injected, injected_mcp = Closable(), Closable()
    (tmp_path / "b").mkdir()
    app = create_app(make_settings((tmp_path / "b").resolve()), clock, reapi_client=injected, mcp=injected_mcp)
    with TestClient(app):
        pass
    assert not injected.closed and not injected_mcp.closed


def test_partial_injection_closes_the_discarded_factory_object(tmp_path, clock):
    built, built_mcp = Closable(), Closable()
    injected = Closable()
    create_app(make_settings(tmp_path), clock, reapi_client=injected, reapi_factory=lambda cfg: (built, built_mcp))
    assert built.closed and not built_mcp.closed


def test_key_removed_before_sending_fails_the_job_unsent(settings, db, project, handover, clock):
    service = JobService(settings, db, handover, None, clock, sleep=lambda s: clock.advance(seconds=s))
    job_id = service.create_job(request(), "tok")
    service.run_job(job_id)
    job = service.get_job(job_id)
    assert job["status"] == "failed" and "no reAPI key" in job["error_message"] and "nothing was sent" in job["error_message"]


def test_key_removed_while_polling_waits_for_a_client(settings, db, project, handover, clock):
    first = FakeClient(states=[TaskState("processing", [], 0)])
    second = FakeClient(states=[TaskState("completed", [f"{CDN}/0.png"], 10)])
    calls = []

    def sleep(seconds):
        clock.advance(seconds=seconds)
        calls.append(seconds)
        service.client = None if len(calls) == 1 else second

    service = JobService(settings, db, handover, first, clock, sleep=sleep)
    job_id = service.create_job(request(), "tok")
    service.run_job(job_id)
    assert service.get_job(job_id)["status"] == "completed"
    assert len(calls) >= 2 and second.polls
