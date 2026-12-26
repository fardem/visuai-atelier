import json
import re
import threading
import time

import httpx
import pytest
from pydantic import SecretStr

from visuai_atelier.beatapi.client import BeatClient
from visuai_atelier.db import Database
from visuai_atelier.jobs import JobService
from visuai_atelier.kie.client import KieClient
from visuai_atelier.main import create_app
from visuai_atelier.projects import create_project
from visuai_atelier.services import ServiceError, TaskState
from visuai_atelier.connections import apply_config, build_reapi
from visuai_atelier.reapi.client import ReapiClient
from visuai_atelier.reapi.settings import DEFAULT_BASE_URL, DEFAULT_MCP_URL, ReapiConfig

from .conftest import make_settings, save_key, signed_in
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
    assert client.app.state.jobs.clients["reapi"] is None and client.app.state.accounts["reapi"] is None


def test_build_reapi_without_key():
    assert build_reapi(config("")) == (None, None)


def test_key_in_database_reaches_the_factory(tmp_path, clock):
    settings = make_settings(tmp_path)
    save_key(settings, "reapi", "sk-stored-1234")
    seen = []
    factory = lambda cfg: (seen.append(cfg), (FakeClient(), FakeMcp()))[1]  # noqa: E731
    with signed_in(create_app(settings, clock, factories={"reapi": factory})) as client:
        assert seen[0].api_key == "sk-stored-1234"
        assert isinstance(client.app.state.jobs.clients["reapi"], FakeClient)


def test_apply_swaps_clients_and_resets_balance(tmp_path, clock):
    old_client, old_mcp = Closable(), FakeMcp()
    new_client, new_mcp = Closable(), FakeMcp()
    app = create_app(make_settings(tmp_path), clock, connections={"reapi": (old_client, old_mcp)},
                     factories={"reapi": lambda cfg: (new_client, new_mcp)})
    app.state.balance_cache.update(reapi=(clock(), 5), kie=(clock(), 7))
    assert apply_config(app, "reapi", config()) is False
    assert app.state.jobs.clients["reapi"] is new_client and app.state.accounts["reapi"] is new_mcp
    assert set(app.state.balance_cache) == {"kie"}
    assert old_client in app.state.retired_clients and old_mcp in app.state.retired_clients
    assert not old_client.closed  # a worker may still use it


def test_apply_reports_first_key(tmp_path, clock):
    new_client = Closable()
    app = create_app(make_settings(tmp_path), clock, factories={"reapi": lambda cfg: (new_client, FakeMcp()) if cfg.has_key else (None, None)})
    assert app.state.jobs.clients["reapi"] is None
    assert apply_config(app, "reapi", config()) is True
    assert app.state.jobs.clients["reapi"] is new_client


def test_apply_removing_key_clears_client(tmp_path, clock):
    app = create_app(make_settings(tmp_path), clock, connections={"reapi": (FakeClient(), FakeMcp())},
                     factories={"reapi": lambda cfg: (None, None)})
    assert apply_config(app, "reapi", config("")) is False
    assert app.state.jobs.clients["reapi"] is None and app.state.accounts["reapi"] is None


def test_retired_clients_closed_on_shutdown(tmp_path, clock):
    old, new = Closable(), Closable()
    app = create_app(make_settings(tmp_path), clock, connections={"reapi": (old, FakeMcp())},
                     factories={"reapi": lambda cfg: (new, FakeMcp())})
    with signed_in(app):
        apply_config(app, "reapi", config())
        assert not old.closed
    assert old.closed


def test_the_app_stops_the_waits_of_current_and_replaced_clients(tmp_path, clock):
    def make():
        return ReapiClient("https://api.test", SecretStr("sk-test"), transport=httpx.MockTransport(answer))

    answer = lambda request: httpx.Response(429, headers={"retry-after": "30"})  # noqa: E731
    old, new = make(), make()
    app = create_app(make_settings(tmp_path), clock, connections={"reapi": (old, FakeMcp())},
                     factories={"reapi": lambda cfg: (new, FakeMcp())})
    with signed_in(app):
        apply_config(app, "reapi", config())
        waiting = [threading.Thread(target=lambda client=client: pytest.raises(ServiceError, client.get_task, "t"), daemon=True)
                   for client in (old, new)]
        for thread in waiting:
            thread.start()
        time.sleep(0.1)
    for thread in waiting:
        thread.join(2)
    assert not any(thread.is_alive() for thread in waiting)


@pytest.mark.parametrize("client_class", [ReapiClient, KieClient, BeatClient])
def test_stop_ends_the_wait_for_a_status_and_a_download(tmp_path, client_class):
    requests, asked, caught = [], threading.Semaphore(0), []

    def answer(request):
        requests.append(request)
        asked.release()
        return httpx.Response(429, headers={"retry-after": "30"})

    client = client_class("https://api.test", SecretStr("sk-test"), transport=httpx.MockTransport(answer))
    calls = (lambda: client.get_task("t"), lambda: client.download("https://files.test/1.png", tmp_path / "1.png"))

    def run(call):
        with pytest.raises(ServiceError) as error:
            call()
        caught.append(error.value.http_status)

    threads = [threading.Thread(target=run, args=(call,), daemon=True) for call in calls]
    for thread in threads:
        thread.start()
        assert asked.acquire(timeout=5)
    time.sleep(0.05)
    client.stop()
    for thread in threads:
        thread.join(2)
    assert caught == [429, 429] and len(requests) == 2  # no further try


def test_running_job_polls_with_the_new_client(settings, db, project, clock):
    a = FakeClient(states=[TaskState("processing", [], 0)])
    b = FakeClient(states=[TaskState("completed", [f"{CDN}/0.png"], 10)])
    service = JobService(settings, db, FakeHandover(clock), {"reapi": a}, clock,
                         sleep=lambda _: service.clients.update(reapi=b))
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


def test_the_job_page_says_why_check_again_is_off(client, db, project):
    jobs = client.app.state.jobs
    job_id = jobs.create_job(request(), "tok")
    with db.connect() as conn:
        conn.execute("UPDATE jobs SET status = 'failed' WHERE id = ?", (job_id,))
        conn.execute("""INSERT INTO job_tasks (job_id, service, task_id, payload_json, status)
                        VALUES (?, 'reapi', 'task_1', '{}', 'completed')""", (job_id,))

    def button_and_note() -> tuple[bool, str]:
        page = client.get(f"/jobs/{job_id}").text
        found = re.search(r'/recheck">\s*<button type="submit" class="btn"( disabled)?>Check again</button>(.*?)</form>',
                          page, re.S)
        return bool(found[1]), found[2]

    off, note = button_and_note()
    assert off and "No key is entered for reAPI." in note and 'href="/settings#service-reapi"' in note
    jobs.clients["reapi"] = FakeClient()
    off, note = button_and_note()
    assert not off and "Asks reAPI for the status again" in note and "No key" not in note


def test_job_pages_work_without_key(client, project):
    job_id = client.app.state.jobs.create_job(request(), "tok")
    assert client.get(f"/jobs/{job_id}").status_code == 200
    assert client.get(f"/jobs/{job_id}/status").status_code == 200
    assert client.get("/projects/Film/jobs").status_code == 200
    assert client.get("/balance").status_code == 200


def test_factory_built_objects_closed_on_shutdown_but_injected_not(tmp_path, clock):
    built, built_mcp = Closable(), Closable()
    app = create_app(make_settings(tmp_path), clock, factories={"reapi": lambda cfg: (built, built_mcp)})
    with signed_in(app):
        pass
    assert built.closed and built_mcp.closed
    injected, injected_mcp = Closable(), Closable()
    (tmp_path / "b").mkdir()
    app = create_app(make_settings((tmp_path / "b").resolve()), clock, connections={"reapi": (injected, injected_mcp)})
    with signed_in(app):
        pass
    assert not injected.closed and not injected_mcp.closed


def test_key_removed_before_sending_fails_the_job_unsent(settings, db, project, handover, clock):
    service = JobService(settings, db, handover, {}, clock, sleep=lambda s: clock.advance(seconds=s))
    job_id = service.create_job(request(), "tok")
    service.run_job(job_id)
    job = service.get_job(job_id)
    assert (job["status"], job["error_message"]) == ("failed", None)
    assert json.loads(job["message_json"]) == {"key": "job.error.no_key", "service": "reAPI"}


def test_key_removed_while_polling_waits_for_a_client(settings, db, project, handover, clock):
    first = FakeClient(states=[TaskState("processing", [], 0)])
    second = FakeClient(states=[TaskState("completed", [f"{CDN}/0.png"], 10)])
    calls = []

    def sleep(seconds):
        clock.advance(seconds=seconds)
        calls.append(seconds)
        service.clients["reapi"] = None if len(calls) == 1 else second

    service = JobService(settings, db, handover, {"reapi": first}, clock, sleep=sleep)
    job_id = service.create_job(request(), "tok")
    service.run_job(job_id)
    assert service.get_job(job_id)["status"] == "completed"
    assert len(calls) >= 2 and second.polls
