import asyncio
import io
import json
import os
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote

import pytest
from PIL import Image

from visuai_atelier import __version__, main
from visuai_atelier.i18n import Translator
from visuai_atelier.jobs import JobRequest, own_message
from visuai_atelier.main import create_app
from visuai_atelier.models import get_adapter, services_with
from visuai_atelier.models.catalog import model_key_for, providers_of, resolve_choice
from visuai_atelier.projects import create_project
from visuai_atelier.reference_roles import remember_roles, roles_of
from visuai_atelier.service_choice import save_choice, set_active
from visuai_atelier.services import ServiceError, TaskState
from visuai_atelier.reapi.mcp import McpError
from visuai_atelier.web import generate as generate_module

from .conftest import make_clip, make_settings, save_key, signed_in
from .fake_models import use_no_reference_model, use_small_model
from .test_jobs import CDN, FakeClient, wait_final

TEMPLATES = Path(__file__).parent.parent / "src" / "visuai_atelier" / "web" / "templates"
CATALOG = Path(__file__).parent.parent / "src" / "visuai_atelier" / "i18n" / "en.json"


class FakeMcp:
    def __init__(self, credits=10, balance=19921, error=None):
        self.credits = credits
        self.balance = balance
        self.error = error
        self.estimates: list[tuple[str, dict]] = []
        self.balance_calls = 0

    def estimate_cost(self, model, input):
        self.estimates.append((model, input))
        if self.error:
            raise self.error
        return self.credits

    def get_balance(self):
        self.balance_calls += 1
        if self.error:
            raise self.error
        return self.balance


def png_bytes(size=(16, 16), color="red", fmt="PNG") -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, format=fmt)
    return buffer.getvalue()


@pytest.fixture
def web(tmp_path, clock):
    settings = make_settings(tmp_path)
    save_key(settings, "reapi", "sk-test")
    project = create_project(settings, "Film")
    (project / "References" / "sheet.png").write_bytes(png_bytes())
    reapi = FakeClient(states=[TaskState("completed", [f"{CDN}/0.png"], 10)])
    mcp = FakeMcp()
    app = create_app(settings, clock, connections={"reapi": (reapi, mcp)})
    with signed_in(app) as client:
        client.post("/projects/Film/select")
        yield SimpleNamespace(client=client, app=app, settings=settings, project=project, reapi=reapi, mcp=mcp,
                              clock=clock)


def form(**overrides) -> dict:
    values = {
        "client_token": "tok-1",
        "provider": "openai",
        "model": "gpt-image-2.6:sunburst",
        "service": "reapi",
        "channel": "standard",
        "aspect": "16:9",
        "tier": "Full HD",
        "quality": "max",
        "complexity": "high",
        "count": "1",
        "prompt": "F1 at the harbour",
        "estimated_cost": "10000",
    }
    values.update(overrides)
    return values


def generate(web, **overrides) -> str:
    response = web.client.post("/projects/Film/generate", data=form(**overrides), follow_redirects=False)
    assert response.status_code == 303, response.text
    return response.headers["location"].rsplit("/", 1)[-1]


RADIO = re.compile(r'<input type="radio" name="([^"]+)" value="([^"]*)"([^>]*)>')


def radio_values(page: str, name: str) -> list[str]:
    values = [value for radio, value, _ in RADIO.findall(page) if radio == name]
    assert values, f"no radios {name}"
    return values


def checked(page: str, name: str) -> str:
    """The value of the one checked radio of a group; "" when none or several are checked."""
    found = [value for radio, value, rest in RADIO.findall(page) if radio == name and re.search(r"\bchecked\b", rest)]
    return found[0] if len(found) == 1 else ""


def prompt_field(page: str) -> str:
    """The opening tag of the prompt's text field."""
    return re.search(r'<textarea[^>]*\bname="prompt"[^>]*>', page)[0]


def main_part(page: str) -> str:
    """The page from the swapped part on, without the top bar and its forms."""
    return page[page.index('id="generate-main"'):]


# --- generate page and jobs -------------------------------------------------------------


def test_generate_page_has_library_context(web):
    page = web.client.get("/projects/Film/generate").text
    assert 'data-path="References/sheet.png"' in page


def test_generate_page_has_form_and_token(web):
    response = web.client.get("/projects/Film/generate")
    assert response.status_code == 200
    assert re.search(r'name="client_token" value="[0-9a-f]{32}"', response.text)
    assert 'hx-disabled-elt=' in response.text
    assert "/static/htmx.min.js" in response.text
    assert 'value="References/sheet.png"' in response.text


def test_generate_form_attributes_not_inherited(web):
    # Without this the price request inherits the form's hx-target/hx-select and replaces the page.
    form_tag = re.search(r"<form class=\"job-card\"[^>]*>", web.client.get("/projects/Film/generate").text)[0]
    assert 'hx-disinherit="*"' in form_tag


def test_generate_page_new_token_each_time(web):
    tokens = {re.search(r'name="client_token" value="([0-9a-f]{32})"', web.client.get("/projects/Film/generate").text)[1]
              for _ in range(2)}
    assert len(tokens) == 2


def test_generate_twice_same_token_one_job(web):
    first = generate(web)
    second = generate(web)
    assert first == second
    assert wait_final(web.app, first)["status"] == "completed"
    assert len(web.reapi.submits) == 1


def test_generate_reused_token_with_changed_form_refused(web):
    first = generate(web)
    wait_final(web.app, first)
    response = web.client.post("/projects/Film/generate", data=form(prompt="F1 at the harbour, day"))
    assert response.status_code == 409
    assert "already sent" in response.text
    assert "F1 at the harbour, day</textarea>" in response.text  # the user's edit is kept
    new_token = re.search(r'name="client_token" value="([0-9a-f]{32})"', response.text)[1]
    second = generate(web, client_token=new_token, prompt="F1 at the harbour, day")
    assert second != first
    wait_final(web.app, second)
    assert len(web.reapi.submits) == 2


def htmx_submit(web, **overrides):
    return web.client.post("/projects/Film/generate", data=form(**overrides), headers={"HX-Request": "true"})


def test_htmx_submit_stays_on_the_page(web):
    r = htmx_submit(web)
    assert r.status_code == 204
    assert "HX-Redirect" not in r.headers
    event = json.loads(r.headers["HX-Trigger"])["job-started"]
    assert event["url"] == f"/jobs/{event['id']}" and event["token"] != "tok-1"
    assert re.fullmatch(r"[0-9a-f]{32}", event["token"])
    assert wait_final(web.app, event["id"])["status"] == "completed"


def test_same_token_twice_makes_one_job(web):
    first = json.loads(htmx_submit(web).headers["HX-Trigger"])["job-started"]
    second = htmx_submit(web)
    assert second.status_code == 204
    assert json.loads(second.headers["HX-Trigger"])["job-started"]["id"] == first["id"]
    wait_final(web.app, first["id"])
    with web.app.state.db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 1
    assert len(web.reapi.submits) == 1


def test_plain_submit_still_redirects(web):
    r = web.client.post("/projects/Film/generate", data=form(), follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith("/jobs/")


def test_htmx_submit_error_returns_the_page(web):
    r = htmx_submit(web, count="x")
    assert r.status_code == 400 and 'id="generate-main"' in r.text and "HX-Trigger" not in r.headers


def make_job(web, **overrides) -> str:
    values = {"project": "Film", "family": "gpt-image-2.6", "variant": "sunburst", "channel": "standard",
              "prompt": "F1 at the harbour", "references": [], "aspect": "16:9", "tier": "Full HD",
              "options": {"quality": "max", "complexity": "high"}, "count": 1}
    values.update(overrides)
    return web.app.state.jobs.create_job(JobRequest(**values), uuid.uuid4().hex)


def test_last_job_line(web):
    assert web.client.get("/projects/Film/last-job").text.strip() == ""
    job_id = make_job(web)  # stays queued: nothing runs it
    web.clock.advance(minutes=4, seconds=10)
    line = web.client.get("/projects/Film/last-job").text
    assert f'href="/jobs/{job_id}"' in line
    assert "Queued" in line and "for 4:10" in line
    assert 'hx-trigger="every 2s"' in line and 'hx-swap="outerHTML"' in line
    assert 'hx-get="/projects/Film/last-job"' in line


def test_last_job_line_finished_stops_polling_and_counts_inbox(web):
    job_id = json.loads(htmx_submit(web).headers["HX-Trigger"])["job-started"]["id"]
    wait_final(web.app, job_id)
    line = web.client.get("/projects/Film/last-job").text
    assert "Done" in line and "every 2s" not in line
    assert "1 in the inbox" in line


def test_last_job_line_links_to_the_inbox(web):
    wait_final(web.app, generate(web))
    line = web.client.get("/projects/Film/last-job").text
    assert '<a href="/projects/Film/inbox">1 in the inbox</a>' in line


def test_last_job_line_names_the_reason_of_a_failure(web):
    job_id = make_job(web)

    def line(status: str, error: str | None, message: str | None = None) -> str:
        with web.app.state.db.connect() as conn:
            conn.execute("UPDATE jobs SET status = ?, error_message = ?, message_json = ? WHERE id = ?",
                         (status, error, message, job_id))
        return web.client.get("/projects/Film/last-job").text

    shown = line("failed", "The <filter> refused it. " + "Please change the prompt. " * 5)
    [(title, text)] = re.findall(r'<span class="last-job-reason" title="([^"]*)">(.*?)</span>', shown)
    assert unescape(title) == "The <filter> refused it. " + "Please change the prompt. " * 5
    assert unescape(text).startswith("· The <filter> refused it. Please change") and text.endswith("...")
    assert len(unescape(text)) <= 82
    assert "last-job-reason" not in line("failed", None)
    some = own_message("job.partly_failed", failed=1, total=4)
    assert text_of(line("completed", "blocked", some)).endswith("just now · 1 of 4 images failed · blocked")


def test_last_job_line_shows_the_newest_job_of_the_project(web):
    make_job(web)
    web.clock.advance(minutes=1)
    newest = make_job(web, prompt="newer")
    create_project(web.settings, "Other")
    web.clock.advance(minutes=1)
    web.app.state.jobs.create_job(JobRequest(**{**make_job_kwargs(), "project": "Other"}), uuid.uuid4().hex)
    assert f'href="/jobs/{newest}"' in web.client.get("/projects/Film/last-job").text


def make_job_kwargs() -> dict:
    return {"project": "Film", "family": "gpt-image-2.6", "variant": "sunburst", "channel": "standard",
            "prompt": "x", "references": [], "aspect": "16:9", "tier": "Full HD", "count": 1}


def test_generate_page_loads_the_last_job_line(web):
    page = web.client.get("/projects/Film/generate").text
    assert 'hx-get="/projects/Film/last-job"' in page and "job-started from:body" in page


def test_from_job_prefills_the_form(web):
    job_id = make_job(web, prompt="Prefilled prompt", aspect="1:1", tier="2K", count=2,
                      references=["References/sheet.png"], options={"quality": "high", "complexity": "low"})
    page = web.client.get(f"/projects/Film/generate?from={job_id}").text
    assert f'data-from-job="{job_id}"' in page
    assert "Prefilled prompt</textarea>" in page
    assert checked(page, "model") == "gpt-image-2.6:sunburst"
    assert checked(page, "aspect") == "1:1"
    assert checked(page, "tier") == "2K"
    assert checked(page, "count") == "2"
    assert 'name="references" value="References/sheet.png"' in page


def test_from_job_drops_missing_references(web):
    (web.project / "References" / "gone.png").write_bytes(png_bytes())
    job_id = make_job(web, references=["References/sheet.png", "References/gone.png"])
    (web.project / "References" / "gone.png").unlink()
    page = web.client.get(f"/projects/Film/generate?from={job_id}").text
    assert 'name="references" value="References/sheet.png"' in page
    assert 'name="references" value="References/gone.png"' not in page
    assert "References/gone.png" in page and "Left out" in page


def test_from_job_with_a_model_that_is_gone_shows_a_valid_choice(web):
    job_id = make_job(web)
    with web.app.state.db.connect() as conn:
        conn.execute("UPDATE jobs SET family = 'gone', variant = '', aspect = '3:7', tier = 'Huge'")
    page = web.client.get(f"/projects/Film/generate?from={job_id}")
    assert page.status_code == 200
    assert checked(page.text, "model") == "gpt-image-2.6:sunburst"


def test_a_job_of_flux_3_image_repeats_with_its_successor(web):
    job_id = make_job(web)
    with web.app.state.db.connect() as conn:
        conn.execute("UPDATE jobs SET family = 'flux-3-image', variant = '', model_id = 'flux-3-image'")
    page = web.client.get(f"/projects/Film/generate?from={job_id}").text
    assert (checked(page, "provider"), checked(page, "model")) == ("bfl", "flux-3.1-image")


def test_a_draft_of_flux_3_image_opens_the_successor(web):
    page = web.client.get("/projects/Film/model-fields", params={"provider": "bfl", "model": "flux-3-image"}).text
    assert checked(page, "model") == "flux-3.1-image"


def test_from_job_of_another_project_is_404(web):
    create_project(web.settings, "Other")
    job_id = web.app.state.jobs.create_job(JobRequest(**{**make_job_kwargs(), "project": "Other"}), "tok-other")
    assert web.client.get(f"/projects/Film/generate?from={job_id}").status_code == 404


def test_from_unknown_job_is_404(web):
    assert web.client.get("/projects/Film/generate?from=nope").status_code == 404


def test_price_line_shows_size(web):
    text = web.client.post("/projects/Film/estimate", data=form(count="2")).text
    assert "≈ $0.010" in text
    assert "2 × 1920 × 1080" in text


def test_price_line_unknown_has_no_size(web):
    web.mcp.credits = None
    text = web.client.post("/projects/Film/estimate", data=form()).text
    assert "Price unknown" in text and "×" not in text


def test_model_key_for():
    assert model_key_for("gpt-image-2.6", "sunburst") == ("openai", "gpt-image-2.6:sunburst")
    assert model_key_for("nano-banana-3", "") == ("google", "nano-banana-3")
    assert model_key_for("gone", "") is None


def test_generate_stores_job_and_result(web):
    job = wait_final(web.app, generate(web))
    assert job["status"] == "completed"
    assert job["estimated_cost"] == 10_000
    assert web.reapi.submits[0]["size"] == "1920x1088"
    assert len(job["results"]) == 1


def test_generate_with_references_uses_public_urls(web):
    job = wait_final(web.app, generate(web, references=["References/sheet.png"]))
    assert job["references"] == ["References/sheet.png"]
    [url] = web.reapi.submits[0]["image_urls"]
    assert url.startswith("https://atelier.example.com/webtemp/") and url.endswith("/ref-01.png")


def test_generate_invalid_shows_error(web):
    response = web.client.post("/projects/Film/generate", data=form(prompt="   "))
    assert response.status_code == 400
    assert "prompt" in response.text.lower()
    assert web.reapi.submits == []


def test_generate_rejects_reference_outside_project(web):
    response = web.client.post("/projects/Film/generate", data=form(references=["../Film/x.png"]))
    assert response.status_code == 400
    assert web.reapi.submits == []


def test_generate_remembers_last_settings(web):
    wait_final(web.app, generate(web, model="gpt-image-2.6:flare", channel="adobe", aspect="9:16", tier="QHD",
                                 count="2"))
    page = web.client.get("/projects/Film/generate").text
    assert checked(page, "model") == "gpt-image-2.6:flare"
    assert checked(page, "channel") == "adobe"
    assert checked(page, "aspect") == "9:16"
    assert checked(page, "tier") == "QHD"
    assert checked(page, "count") == "2"


def test_generate_without_key(client, settings):
    create_project(settings, "Film")
    page = client.get("/projects/Film/generate")
    assert page.status_code == 200
    assert "Generating is not configured" in page.text
    response = client.post("/projects/Film/generate", data=form())
    assert response.status_code == 503


def job_rows(app) -> int:
    with app.state.db.connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]


def test_key_removed_while_the_form_is_read_stores_no_job(web, monkeypatch):
    build = generate_module.job_request

    def remove_key_then_build(*args):
        web.app.state.jobs.clients["reapi"] = None
        return build(*args)

    monkeypatch.setattr(generate_module, "job_request", remove_key_then_build)
    response = web.client.post("/projects/Film/generate", data=form(), follow_redirects=False)
    assert response.status_code == 409
    assert job_rows(web.app) == 0


def test_job_is_created_under_the_service_lock(web, monkeypatch):
    jobs = web.app.state.jobs
    create = jobs.create_job
    free = []

    def probe():
        acquired = web.app.state.service_lock.acquire(blocking=False)
        free.append(acquired)
        if acquired:
            web.app.state.service_lock.release()

    def create_and_probe(*args):
        other = threading.Thread(target=probe)
        other.start()
        other.join()
        return create(*args)

    monkeypatch.setattr(jobs, "create_job", create_and_probe)
    generate(web)
    assert free == [False]


def test_generate_unknown_project_404(web):
    assert web.client.get("/projects/Nope/generate").status_code == 404


# --- price --------------------------------------------------------------------------------


def test_estimate_shows_price(web):
    response = web.client.post("/projects/Film/estimate", data=form())
    assert response.status_code == 200
    assert "≈ $0.010" in response.text
    assert 'name="estimated_cost" value="10000"' in response.text
    [(model, payload)] = web.mcp.estimates
    assert model == "gpt-image-2.6-sunburst"
    assert "model" not in payload
    assert payload["size"] == "1920x1088" and payload["n"] == 1


def hang_in_get_task(web) -> tuple[threading.Event, list[str]]:
    """Every job waits in get_task until the event is set; the list names the threads that do."""
    go_on, names, answer = threading.Event(), [], web.reapi.get_task

    def get_task(task_id):
        names.append(threading.current_thread().name)
        go_on.wait(30)
        return answer(task_id)

    web.reapi.get_task = get_task
    return go_on, names


def wait_until(condition, seconds: float = 5) -> None:
    for _ in range(int(seconds / 0.02)):
        if condition():
            return
        time.sleep(0.02)
    raise AssertionError("waited in vain")


def test_the_price_comes_while_many_jobs_run(web):
    go_on, names = hang_in_get_task(web)
    count = min(32, (os.cpu_count() or 1) + 4)  # the threads of asyncio.to_thread, which the price needs
    ids = [generate(web, client_token=f"tok-{number}") for number in range(count)]
    answers = []
    asking = threading.Thread(target=lambda: answers.append(web.client.post("/projects/Film/estimate", data=form())),
                              daemon=True)
    try:
        wait_until(lambda: len(names) == count)
        asking.start()
        asking.join(5)
        assert answers and "≈ $0.010" in answers[0].text
        assert all(name.startswith("job") for name in names)
    finally:
        go_on.set()
    for job_id in ids:
        assert wait_final(web.app, job_id)["status"] == "completed"


def test_an_error_in_a_worker_is_logged(web, caplog):
    def broken(number):
        raise RuntimeError(f"broken {number}")

    generate_module.run_in_worker(web.app, broken, 7)
    wait_until(lambda: not web.app.state.workers and "broken 7" in caplog.text)


def test_a_job_without_a_free_worker_waits_for_the_next_start(tmp_path, clock, monkeypatch, caplog):
    monkeypatch.setattr(main, "JOB_THREADS", 1)
    monkeypatch.setattr(main, "WORKER_WAIT_SECONDS", 0.1)
    settings = make_settings(tmp_path)
    create_project(settings, "Film")
    reapi = FakeClient(states=[TaskState("completed", [f"{CDN}/0.png"], 10)])
    app = create_app(settings, clock, connections={"reapi": (reapi, FakeMcp())})
    with signed_in(app) as client:
        web = SimpleNamespace(client=client, app=app, reapi=reapi)
        go_on, names = hang_in_get_task(web)
        running = generate(web, client_token="tok-1")
        wait_until(lambda: names)
        waiting = generate(web, client_token="tok-2")
        stopping = time.monotonic()
    assert time.monotonic() - stopping < 5
    go_on.set()
    assert app.state.jobs.get_job(waiting)["status"] == "queued" and len(reapi.submits) == 1
    wait_until(lambda: not app.state.workers)
    assert app.state.jobs.get_job(running)["status"] == "downloading"
    assert "a job worker failed" not in caplog.text


def test_the_stop_needs_no_free_thread(tmp_path, clock, monkeypatch):
    monkeypatch.setattr(main, "WORKER_WAIT_SECONDS", 0.2)
    app = create_app(make_settings(tmp_path), clock, connections={"reapi": (FakeClient(), FakeMcp())})
    go_on = threading.Event()

    async def seconds_to_stop(jobs: int) -> float:
        async with app.router.lifespan_context(app):
            asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(1))
            asyncio.ensure_future(asyncio.to_thread(go_on.wait, 30))  # a price that does not come
            for _ in range(jobs):
                generate_module.run_in_worker(app, go_on.wait, 30)
            start = time.monotonic()
        took = time.monotonic() - start
        go_on.set()
        return took

    assert asyncio.run(seconds_to_stop(0)) < 0.2
    go_on.clear()
    assert 0.2 <= asyncio.run(seconds_to_stop(1)) < 2


def test_estimate_passes_count_and_references(web):
    web.client.post("/projects/Film/estimate", data=form(count="3", references=["References/sheet.png"]))
    [(model, payload)] = web.mcp.estimates
    assert payload["n"] == 3
    assert len(payload["image_urls"]) == 1


def test_estimate_without_prompt_still_prices(web):
    response = web.client.post("/projects/Film/estimate", data=form(prompt=""))
    assert "$0.010" in response.text


def test_estimate_failure_shows_unknown(web):
    web.mcp.error = McpError("unreachable")
    response = web.client.post("/projects/Film/estimate", data=form())
    assert response.status_code == 200
    assert "Price unknown" in response.text
    assert 'name="estimated_cost" value=""' in response.text


def test_estimate_null_price_shows_unknown(web):
    web.mcp.credits = None
    assert "Price unknown" in web.client.post("/projects/Film/estimate", data=form()).text


def test_estimate_without_key_shows_unknown(client, settings):
    create_project(settings, "Film")
    assert "Price unknown" in client.post("/projects/Film/estimate", data=form()).text


# --- reference upload ---------------------------------------------------------------------

JSON = {"Accept": "application/json"}


def test_json_upload_returns_paths(web):
    files = [("files", ("Jacke.png", png_bytes(), "image/png"))]
    response = web.client.post("/projects/Film/references", files=files, headers=JSON)
    assert response.status_code == 201
    assert response.json() == {"paths": ["References/Jacke.png"]}
    assert (web.project / "References" / "Jacke.png").is_file()


def test_json_upload_keeps_order(web):
    files = [("files", ("b.png", png_bytes(), "image/png")), ("files", ("a.png", png_bytes(), "image/png"))]
    response = web.client.post("/projects/Film/references", files=files, headers=JSON)
    assert response.json() == {"paths": ["References/b.png", "References/a.png"]}


def test_json_upload_refuses_non_image(web):
    files = [("files", ("good.png", png_bytes(), "image/png")), ("files", ("evil.png", b"<script>", "image/png"))]
    response = web.client.post("/projects/Film/references", files=files, headers=JSON)
    assert response.status_code == 400
    assert "evil.png" in response.json()["error"]
    assert sorted(p.name for p in (web.project / "References").iterdir()) == ["sheet.png"]


def test_the_library_takes_no_clips(web, tmp_path):
    clip = make_clip(tmp_path / "S01.mp4").read_bytes()
    response = web.client.post("/projects/Film/references", files=[("files", ("S01.mp4", clip, "video/mp4"))], headers=JSON)
    assert response.status_code == 400 and "S01.mp4 is not a readable image (PNG, JPEG, WebP)." in response.json()["error"]
    assert sorted(p.name for p in (web.project / "References").iterdir()) == ["sheet.png"]


def test_json_upload_error_is_translated(web):
    web.client.post("/language", data={"lang": "de"})
    files = [("files", ("evil.png", b"<script>", "image/png"))]
    error = web.client.post("/projects/Film/references", files=files, headers=JSON).json()["error"]
    assert "evil.png ist kein lesbares Bild (PNG, JPEG, WebP)." in error


def test_json_upload_too_large(tmp_path, clock):
    settings = make_settings(tmp_path, upload_max_mb=1)
    create_project(settings, "Film")
    with signed_in(create_app(settings, clock)) as client:
        big = png_bytes(size=(1500, 1500), color="white") + bytes(range(256)) * 8192
        response = client.post("/projects/Film/references", files=[("files", ("big.png", big, "image/png"))],
                               headers=JSON)
    assert response.status_code == 413
    assert "error" in response.json()


def test_form_upload_unchanged(web):
    files = [("files", ("a.png", png_bytes(), "image/png"))]
    response = web.client.post("/projects/Film/references", files=files, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/projects/Film/generate"



def test_upload_saves_into_references(web):
    files = [("files", ("F1 face.png", png_bytes(), "image/png")), ("files", ("jacket.jpg", png_bytes(fmt="JPEG"), "image/jpeg"))]
    response = web.client.post("/projects/Film/references", files=files, follow_redirects=False)
    assert response.status_code == 303
    assert (web.project / "References" / "F1 face.png").is_file()
    assert (web.project / "References" / "jacket.jpg").is_file()


def test_upload_extension_follows_content(web):
    files = [("files", ("photo.png", png_bytes(fmt="JPEG"), "image/png"))]
    web.client.post("/projects/Film/references", files=files)
    assert (web.project / "References" / "photo.jpg").is_file()


def phone_jpeg_bytes() -> bytes:
    """A JPEG with a second embedded picture (gain map, depth), read by Pillow as MPO."""
    buffer = io.BytesIO()
    Image.new("RGB", (32, 24), "green").save(buffer, format="MPO", save_all=True,
                                             append_images=[Image.new("RGB", (8, 6), "blue")])
    return buffer.getvalue()


def test_upload_takes_a_phone_jpeg(web):
    files = [("files", ("IMG_0001.JPG", phone_jpeg_bytes(), "image/jpeg"))]
    response = web.client.post("/projects/Film/references", files=files, headers=JSON)
    assert response.status_code == 201
    assert response.json() == {"paths": ["References/IMG_0001.jpg"]}
    details = web.client.get("/projects/Film/details", params={"path": "References/IMG_0001.jpg"}).text
    assert "<dd>32 × 24 · JPEG · " in details


def test_job_with_a_phone_jpeg_reference_is_sent(web):
    (web.project / "References" / "IMG_0002.jpg").write_bytes(phone_jpeg_bytes())
    job = wait_final(web.app, generate(web, references=["References/IMG_0002.jpg"]))
    assert job["status"] == "completed", job["error_message"]
    [url] = web.reapi.submits[0]["image_urls"]
    assert url.endswith("/ref-01.jpg")


def test_upload_rejects_non_image(web):
    files = [("files", ("evil.png", b"<script>alert(1)</script>", "image/png"))]
    response = web.client.post("/projects/Film/references", files=files)
    assert response.status_code == 400
    assert not (web.project / "References" / "evil.png").exists()
    assert sorted(p.name for p in (web.project / "References").iterdir()) == ["sheet.png"]


def test_upload_rejects_gif(web):
    files = [("files", ("anim.gif", png_bytes(fmt="GIF"), "image/gif"))]
    assert web.client.post("/projects/Film/references", files=files).status_code == 400


def test_upload_does_not_overwrite(web):
    original = (web.project / "References" / "sheet.png").read_bytes()
    for _ in range(2):
        web.client.post("/projects/Film/references", files=[("files", ("sheet.png", png_bytes(color="blue"), "image/png"))])
    assert (web.project / "References" / "sheet.png").read_bytes() == original
    assert (web.project / "References" / "sheet-2.png").is_file()
    assert (web.project / "References" / "sheet-3.png").is_file()


def refuse_after(monkeypatch, placed: int) -> None:
    """The file system takes `placed` uploads, then refuses the next."""
    place = generate_module.place_without_overwrite
    calls = []

    def flaky(*args):
        calls.append(args)
        if len(calls) > placed:
            raise PermissionError(13, "Permission denied")
        return place(*args)

    monkeypatch.setattr(generate_module, "place_without_overwrite", flaky)


def three_files() -> list:
    return [("files", (f"{name}.png", png_bytes(), "image/png")) for name in ("a", "b", "c")]


def test_json_upload_refused_while_placing_keeps_placed_files_and_no_temps(web, monkeypatch):
    refuse_after(monkeypatch, 1)
    response = web.client.post("/projects/Film/references", files=three_files(), headers=JSON)
    assert response.status_code == 500
    assert response.json() == {
        "error": "Files uploaded: 1 of 3. The file system refused the rest, for example because of missing "
                 "write permission.",
        "paths": ["References/a.png"],
    }
    assert sorted(p.name for p in (web.project / "References").iterdir()) == ["a.png", "sheet.png"]


def test_json_upload_refused_before_the_first_file_names_the_file_system(web, monkeypatch):
    refuse_after(monkeypatch, 0)
    response = web.client.post("/projects/Film/references", files=three_files(), headers=JSON)
    assert response.status_code == 500
    assert response.json() == {"error": json.loads(CATALOG.read_text("utf-8"))["error.file_system"], "paths": []}
    assert sorted(p.name for p in (web.project / "References").iterdir()) == ["sheet.png"]


def test_form_upload_refused_while_placing_does_not_say_nothing_was_uploaded(web, monkeypatch):
    refuse_after(monkeypatch, 2)
    response = web.client.post("/projects/Film/references", files=three_files())
    assert response.status_code == 500
    assert "Files uploaded: 2 of 3." in response.text
    assert "Nothing was uploaded" not in response.text
    assert sorted(p.name for p in (web.project / "References").iterdir()) == ["a.png", "b.png", "sheet.png"]


@pytest.mark.parametrize("name,expected", [("../../evil.png", "evil.png"), ("CON.png", "reference.png"), ("_x.png", "x.png")])
def test_upload_sanitizes_names(web, name, expected):
    web.client.post("/projects/Film/references", files=[("files", (name, png_bytes(), "image/png"))])
    assert (web.project / "References" / expected).is_file()
    assert not (web.settings.base_dir / "evil.png").exists()


# --- job status ---------------------------------------------------------------------------


def test_status_shows_error_with_request_id(web):
    web.reapi.submit_error = ServiceError(400, 20003, "Invalid parameter value: size", "req_77")
    job_id = generate(web)
    wait_final(web.app, job_id)
    response = web.client.get(f"/jobs/{job_id}/status")
    assert response.status_code == 286  # tells htmx to stop polling
    assert "20003" in response.text and "req_77" in response.text and "Invalid parameter value" in response.text


def test_status_polls_while_running(web):
    job_id = web.app.state.jobs.create_job(
        JobRequest("Film", "gpt-image-2.6", "sunburst", "standard", "p", [], "16:9", "Full HD"), "queued-only"
    )
    response = web.client.get(f"/jobs/{job_id}/status")
    assert response.status_code == 200
    assert 'hx-trigger="every 2s"' in response.text


def test_job_page_shows_result_link(web):
    job_id = generate(web)
    wait_final(web.app, job_id)
    page = web.client.get(f"/jobs/{job_id}")
    assert page.status_code == 200
    assert "/projects/Film/inbox" in page.text


def test_job_page_unknown_404(web):
    assert web.client.get("/jobs/nope").status_code == 404
    assert web.client.get("/jobs/nope/status").status_code == 404


def test_job_page_offers_again_with_these_settings(web):
    web.reapi.submit_error = ServiceError(400, 20003, "Invalid parameter value: size", "req_77")
    failed = generate(web)
    assert wait_final(web.app, failed)["status"] == "failed"
    queued = web.app.state.jobs.create_job(
        JobRequest("Film", "gpt-image-2.6", "sunburst", "standard", "p", [], "16:9", "Full HD"), "queued-only"
    )
    for job_id in (failed, queued):
        page = web.client.get(f"/jobs/{job_id}").text
        assert f'href="/projects/Film/generate?from={job_id}">Repeat with these settings</a>' in page


def lightbox_link(page: str, job_id: str) -> str:
    return re.search(rf'<a [^>]*data-lightbox="job-{job_id}"[^>]*>', page).group(0)


def test_job_results_open_the_lightbox(web):
    job_id = generate(web)
    [result] = wait_final(web.app, job_id)["results"]
    inbox = result["inbox_path"]
    for page in (web.client.get(f"/jobs/{job_id}").text, web.client.get(f"/jobs/{job_id}/status").text):
        link = lightbox_link(page, job_id)
        assert f'href="/files/Film/{inbox}"' in link and f'data-src="/files/Film/{inbox}"' in link
        assert f'data-details="/projects/Film/details?path={inbox}&amp;from=job"' in link
        assert f'data-delete="/results/{result["id"]}/discard"' in link
        assert 'data-restore="/projects/Film/trash/restore"' in link
    web.client.post(f"/results/{result['id']}/save", data={"target": "Images", "filename": "F1_v1.png"})
    link = lightbox_link(web.client.get(f"/jobs/{job_id}").text, job_id)
    assert 'data-src="/files/Film/Images/F1_v1.png"' in link
    assert 'data-delete="/projects/Film/images/delete"' in link


# --- inbox --------------------------------------------------------------------------------


def completed_result(web) -> dict:
    job = wait_final(web.app, generate(web, client_token=f"tok-{time.time_ns()}"))
    return job["results"][0]


def test_inbox_lists_results(web):
    result = completed_result(web)
    page = web.client.get("/projects/Film/inbox")
    assert page.status_code == 200
    assert result["inbox_path"] in page.text
    assert f'/results/{result["id"]}/save' in page.text


def test_save_form_prefills_suggestion(web):
    completed_result(web)
    assert 'name="filename" value="" title="" placeholder="name_v1"' in web.client.get("/projects/Film/inbox").text
    (web.project / "References" / "boat_v1.png").write_bytes(png_bytes())
    web.app.state.db.set_setting("ui.last_name.Film", "boat_v1.png")
    assert 'name="filename" value="boat_v2" title="boat_v2"' in web.client.get("/projects/Film/inbox").text


def test_suggest_endpoint(web):
    def name(**params) -> str:
        response = web.client.get("/projects/Film/suggest", params=params)
        assert response.status_code == 200 and list(response.json()) == ["name"]
        return response.json()["name"]

    assert name(target="Images") == ""
    (web.project / "Images" / "boat_v1.png").write_bytes(png_bytes())
    (web.project / "Images" / "pier_v4.png").write_bytes(png_bytes())
    web.app.state.db.set_setting("ui.last_name.Film", "boat_v1.png")
    assert name(target="Images") == "boat_v2"
    assert name(target="Shots", extension="mp4") == "boat_v1"
    assert name(target="Images", like="pier_v4") == "pier_v5"
    assert name(target="Images", extension="exe") == "boat_v2"
    assert name(target="../Other") == ""
    assert web.client.get("/projects/Nope/suggest", params={"target": "Images"}).status_code == 404


def test_save_route_moves_file(web):
    result = completed_result(web)
    response = web.client.post(f"/results/{result['id']}/save",
                               data={"target": "Images", "filename": "F1_v1.png"}, follow_redirects=False)
    assert response.status_code == 303
    assert (web.project / "Images" / "F1_v1.png").is_file()
    assert web.app.state.db.get_setting("ui.last_name.Film") == "F1_v1.png"
    assert result["inbox_path"] not in web.client.get("/projects/Film/inbox").text


def test_job_status_offers_download(web):
    result = completed_result(web)
    html = web.client.get(f"/jobs/{result['job_id']}/status").text
    assert (f'<a class="icon" href="/files/Film/{quote(result["inbox_path"])}?download=1" download title="Download" '
            f'aria-label="Download: {result["inbox_path"]}"><svg') in html
    assert '<div class="tile-tools">' in html


def test_inbox_offers_download(web):
    result = completed_result(web)
    html = web.client.get("/projects/Film/inbox").text
    image_part = html[html.index('<div class="tile-image">'):html.index('</figure>')]
    assert f'<a class="icon" href="/files/Film/{quote(result["inbox_path"])}?download=1" download title="Download"' in image_part


@pytest.mark.parametrize("lang,label", [("de", "Herunterladen"), ("tr", "İndir")])
def test_download_label_translated(web, lang, label):
    completed_result(web)
    web.client.post("/language", data={"lang": lang})
    assert f'download title="{label}" aria-label="{label}: ' in web.client.get("/projects/Film/inbox").text


def test_job_status_page_hides_moved_results(web):
    result = completed_result(web)
    web.client.post(f"/results/{result['id']}/save", data={"target": "Images", "filename": "F1_v1.png"})
    create_project(web.settings, "Other")
    assert "Images/F1_v1.png" in web.client.get(f"/jobs/{result['job_id']}/status").text
    response = web.client.post("/projects/Film/gallery/move", follow_redirects=False, data={
        "path": "Images", "names": ["F1_v1.png"], "target_project": "Other", "target_path": "Images"})
    assert response.status_code == 303
    assert "F1_v1.png" not in web.client.get(f"/jobs/{result['job_id']}/status").text
    assert (web.settings.base_dir / "Other" / "Images" / "F1_v1.png").is_file()


def test_job_status_page_hides_deleted_results(web):
    result = completed_result(web)
    web.client.post(f"/results/{result['id']}/save", data={"target": "Images", "filename": "F1_v1.png"})
    response = web.client.post("/projects/Film/gallery/delete", follow_redirects=False,
                               data={"path": "Images", "names": ["F1_v1.png"]})
    assert response.status_code == 303
    assert "F1_v1.png" not in web.client.get(f"/jobs/{result['job_id']}/status").text


def test_job_status_page_shows_result_again_after_moving_back(web):
    result = completed_result(web)
    web.client.post(f"/results/{result['id']}/save", data={"target": "Images", "filename": "F1_v1.png"})
    create_project(web.settings, "Other")
    for source, target in (("Film", "Other"), ("Other", "Film")):
        web.client.post(f"/projects/{source}/gallery/move", data={
            "path": "Images", "names": ["F1_v1.png"], "target_project": target, "target_path": "Images"})
    assert "Images/F1_v1.png" in web.client.get(f"/jobs/{result['job_id']}/status").text


def test_save_file_system_error_is_explained(web, monkeypatch):
    result = completed_result(web)

    def refused(*args, **kwargs):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr("visuai_atelier.web.inbox.save_result", refused)
    response = web.client.post(f"/results/{result['id']}/save",
                               data={"target": "Images", "filename": "F1_v1.png"})
    assert response.status_code == 500
    assert "The file system refused the change" in response.text


def test_reference_upload_without_length_has_its_own_message(web):
    def body():
        yield b"--x\r\n"

    response = web.client.post("/projects/Film/references", content=body(),
                               headers={"content-type": "multipart/form-data; boundary=x"})
    assert response.status_code == 411
    assert "did not send the size of the upload" in response.text


def test_save_route_existing_name_shows_error(web):
    result = completed_result(web)
    (web.project / "Images" / "F1_v1.png").write_bytes(b"keep")
    response = web.client.post(f"/results/{result['id']}/save", data={"target": "Images", "filename": "F1_v1.png"})
    assert response.status_code == 409
    assert (web.project / "Images" / "F1_v1.png").read_bytes() == b"keep"


def test_save_route_invalid_target(web):
    result = completed_result(web)
    response = web.client.post(f"/results/{result['id']}/save", data={"target": "../x", "filename": "F1_v1.png"})
    assert response.status_code == 400


def test_discard_route(web):
    result = completed_result(web)
    response = web.client.post(f"/results/{result['id']}/discard", follow_redirects=False)
    assert response.status_code == 303
    assert not (web.project / result["inbox_path"]).exists()
    assert (web.project / result["original_path"]).exists()


def test_result_routes_unknown_404(web):
    assert web.client.post("/results/nope/discard").status_code == 404
    assert web.client.post("/results/nope/save", data={"target": "Images", "filename": "a.png"}).status_code == 404


# --- costs and balance --------------------------------------------------------------------


def test_costs_sum_per_model(web):
    db = web.app.state.db
    rows = [
        ("j1", "gpt-image-2.6-sunburst", "standard", 10, "2026-12-01T10:00:00+00:00"),
        ("j2", "gpt-image-2.6-sunburst", "standard", 20, "2026-12-05T10:00:00+00:00"),
        ("j3", "gpt-image-2.6-flare-adobe", "adobe", 35, "2026-12-06T10:00:00+00:00"),
        ("j4", "gpt-image-2.6-sunburst", "standard", 10, "2026-11-30T10:00:00+00:00"),
    ]
    with db.connect() as conn:
        for job_id, model, channel, cost, created in rows:
            conn.execute(
                """INSERT INTO jobs (id, client_token, project, family, variant, model_id, channel, prompt, references_json,
                       options_json, aspect, tier, target_width, target_height, count, status, cost, created_at)
                   VALUES (?, ?, 'Film', 'gpt-image-2.6', 'sunburst', ?, ?, 'p', '[]', '{}', '16:9', 'Full HD', 1920, 1080, 1,
                       'completed', ?, ?)""",
                (job_id, job_id, model, channel, cost * 1000, created),
            )
    page = web.client.get("/projects/Film/costs").text
    rows_html = re.findall(r"<tr class=\"cost\">(.*?)</tr>", page, re.S)
    flat = [re.sub(r"<[^>]+>", "|", row) for row in rows_html]
    assert any("2026-12" in r and "gpt-image-2.6-sunburst" in r and "|$0.030|" in r for r in flat)
    assert any("2026-12" in r and "gpt-image-2.6-flare-adobe" in r and "|$0.035|" in r for r in flat)
    assert any("2026-11" in r and "|$0.010|" in r for r in flat)
    assert "$0.075" in page


def test_balance_shows_dollars(web):
    response = web.client.get("/balance")
    assert "reAPI <b>$19.92</b>" in response.text and "kie.ai" not in response.text


def test_balance_failure_shows_dash(web):
    web.mcp.error = McpError("down")
    assert web.client.get("/balance").text.strip().endswith("—") or "—" in web.client.get("/balance").text


def test_balance_without_key_shows_dash(client):
    assert "—" in client.get("/balance").text


def test_balance_cached_for_60_seconds(web):
    web.client.get("/balance")
    web.client.get("/balance")
    assert web.mcp.balance_calls == 1
    web.clock.advance(seconds=61)
    web.client.get("/balance")
    assert web.mcp.balance_calls == 2


def test_header_loads_balance_lazily(web):
    page = web.client.get("/").text
    assert 'hx-get="/balance"' in page
    assert web.mcp.balance_calls == 0


def test_nav_links_for_current_project(web):
    page = web.client.get("/").text
    for path in ("/projects/Film/generate", "/projects/Film/inbox", "/projects/Film/costs"):
        assert path in page


# --- language and safety ------------------------------------------------------------------


def test_ui_strings_translated(web):
    web.client.post("/language", data={"lang": "de"})
    page = web.client.get("/projects/Film/generate").text
    assert "Generieren" in page
    web.client.post("/language", data={"lang": "tr"})
    assert "Oluştur" in web.client.get("/projects/Film/generate").text


def test_all_template_keys_exist():
    catalog = json.loads(CATALOG.read_text("utf-8"))
    used = set()
    for template in TEMPLATES.glob("*.html"):
        # without the beginning of a key that the template composes with ~
        used |= set(re.findall(r"""\bt\(\s*['"]([a-z0-9_.]+)['"](?!\s*~)""", template.read_text("utf-8")))
    missing = sorted(key for key in used if key not in catalog)
    assert not missing, missing


@pytest.mark.parametrize("headers", [{"Origin": "https://evil.example"}, {"Sec-Fetch-Site": "cross-site"},
                                     {"Sec-Fetch-Site": "same-site"}])
def test_cross_site_post_rejected(web, headers):
    response = web.client.post("/projects/Film/generate", data=form(), headers=headers)
    assert response.status_code == 403
    assert web.reapi.submits == []


@pytest.mark.parametrize("headers", [{"Origin": "http://testserver"}, {"Origin": "https://atelier.example.com"},
                                     {"Sec-Fetch-Site": "same-origin"}, {}])
def test_same_origin_post_allowed(web, headers):
    response = web.client.post("/language", data={"lang": "de"}, headers=headers, follow_redirects=False)
    assert response.status_code == 303


@pytest.mark.parametrize("shown, target", [
    ("/projects/Film/gallery?path=Images", "/projects/Film/gallery?path=Images"),
    ("/settings/services/reapi", "/settings"),
    ("/projects/Film/gallery/upload", "/projects/Film/gallery"),
    ("/projects/A%20%26%20B/trash/7/restore", "/projects/A%20%26%20B/trash"),
    ("/results/r1/save", "/"),
])
def test_language_leads_back_to_a_page_that_can_be_opened(web, shown, target):
    """A refused form is answered at its own address, which takes only POST."""
    response = web.client.post("/language", data={"lang": "de"}, headers={"Referer": f"http://testserver{shown}"},
                               follow_redirects=False)
    assert response.headers["location"] == target


def test_webtemp_get_not_affected_by_origin_check(web):
    response = web.client.get("/webtemp/x/y", headers={"Sec-Fetch-Site": "cross-site"})
    assert response.status_code == 404



# --- translated errors, uploads, price, balance, check again, history --------------------


@pytest.mark.parametrize("lang,overrides,expected", [
    ("de", {"prompt": "   "}, "Der Prompt ist leer"),
    ("tr", {"prompt": "   "}, "Prompt boş"),
    ("de", {"count": "11"}, "Anzahl der Bilder muss zwischen 1 und 10 liegen"),
    ("de", {"count": "zwei"}, "Anzahl der Bilder muss eine Zahl sein"),
    ("de", {"references": ["References/fehlt.png"]}, "Referenz nicht gefunden: References/fehlt.png"),
    ("de", {"tier": "8K"}, "Unbekannte Größe"),
])
def test_generate_errors_translated(web, lang, overrides, expected):
    web.client.post("/language", data={"lang": lang})
    response = web.client.post("/projects/Film/generate", data=form(**overrides))
    assert response.status_code == 400
    assert expected in response.text
    assert web.reapi.submits == []


def test_generate_too_many_references_translated(web):
    refs = []
    for i in range(17):
        (web.project / "References" / f"r{i}.png").write_bytes(png_bytes())
        refs.append(f"References/r{i}.png")
    web.client.post("/language", data={"lang": "de"})
    response = web.client.post("/projects/Film/generate", data=form(references=refs))
    assert response.status_code == 400
    assert "Höchstens 16 Referenzen" in response.text


def test_upload_errors_translated(web):
    web.client.post("/language", data={"lang": "de"})
    files = [("files", ("evil.png", b"<script>", "image/png"))]
    assert "evil.png ist kein lesbares Bild (PNG, JPEG, WebP)." in web.client.post("/projects/Film/references", files=files).text


def test_upload_too_large_refused_before_reading(tmp_path, clock):
    settings = make_settings(tmp_path, upload_max_mb=1)
    save_key(settings, "reapi", "sk-test")
    create_project(settings, "Film")
    with signed_in(create_app(settings, clock, connections={"reapi": (FakeClient(), FakeMcp())})) as client:
        big = png_bytes() + b"x" * (1024 * 1024)
        response = client.post("/projects/Film/references", files=[("files", ("big.png", big, "image/png"))])
    assert response.status_code == 413
    assert sorted(p.name for p in (settings.base_dir / "Film" / "References").iterdir()) == []


def test_upload_never_overwrites_a_name_taken_meanwhile(web, monkeypatch):
    from visuai_atelier import fileops

    original = (web.project / "References" / "sheet.png").read_bytes()
    real_free_name = fileops.free_name
    calls = []

    def stale_free_name(folder, stem, extension):
        calls.append(stem)
        if len(calls) == 1:
            return folder / "sheet.png"  # another upload took this name after the check
        return real_free_name(folder, stem, extension)

    monkeypatch.setattr(fileops, "free_name", stale_free_name)
    web.client.post("/projects/Film/references", files=[("files", ("sheet.png", png_bytes(color="blue"), "image/png"))])
    assert (web.project / "References" / "sheet.png").read_bytes() == original
    assert (web.project / "References" / "sheet-2.png").is_file()


def test_reference_picker_includes_subfolders(web):
    nested = web.project / "Images" / "Shots" / "S01"
    nested.mkdir(parents=True)
    (nested / "frame.png").write_bytes(png_bytes())
    assert 'value="Images/Shots/S01/frame.png"' in web.client.get("/projects/Film/generate").text


def test_estimate_uses_matching_tier_while_sizes_change(web):
    # A form whose size choice belongs to another aspect ratio still gets a price.
    response = web.client.post("/projects/Film/estimate", data=form(aspect="1:1", tier="Full HD"))
    assert "$0.010" in response.text
    [(model, payload)] = web.mcp.estimates
    assert payload["size"] == "1024x1024"


def test_the_costs_page_does_not_wait_for_a_service(web):
    page = web.client.get("/projects/Film/costs").text
    assert web.mcp.balance_calls == 0 and "Balance reAPI" in page
    assert 'hx-get="/costs/balance/reapi" hx-trigger="load">…<' in page
    assert web.client.get("/costs/balance/reapi").text.strip() == "$19.92"
    web.mcp.error = McpError("down")
    web.clock.advance(seconds=61)
    assert web.client.get("/costs/balance/reapi").text.strip() == "—"


def test_a_slow_service_does_not_hold_up_another_balance(web):
    asked, answer = threading.Event(), threading.Event()

    def slow_balance():
        asked.set()
        assert answer.wait(10)
        return 19921

    web.mcp.get_balance = slow_balance
    web.app.state.accounts["kie"] = FakeMcp(balance=1000)
    waiting = threading.Thread(target=web.client.get, args=("/costs/balance/reapi",), daemon=True)
    waiting.start()
    try:
        assert asked.wait(5)
        assert web.client.get("/costs/balance/kie").text.strip() == "$5.00"
        assert waiting.is_alive()
    finally:
        answer.set()
    waiting.join(5)


def test_an_unknown_service_has_no_balance(web):
    assert web.client.get("/costs/balance/nix").status_code == 404


def test_balance_fetched_once_for_parallel_requests(web):
    import threading

    def slow_balance():
        web.mcp.balance_calls += 1
        time.sleep(0.2)
        return 19921

    web.mcp.get_balance = slow_balance
    threads = [threading.Thread(target=web.client.get, args=("/balance",), daemon=True) for _ in range(3)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5)
    assert web.mcp.balance_calls == 1



def test_job_page_offers_recheck_and_route_runs_it(web):
    web.reapi.download_error = ServiceError(0, message="reset")
    job_id = generate(web)
    assert wait_final(web.app, job_id)["status"] == "failed"
    page = web.client.get(f"/jobs/{job_id}").text
    assert f'action="/jobs/{job_id}/recheck"' in page
    web.reapi.download_error = None
    response = web.client.post(f"/jobs/{job_id}/recheck", follow_redirects=False)
    assert response.status_code == 303
    assert wait_final(web.app, job_id)["status"] == "completed"
    assert len(web.reapi.submits) == 1


def test_check_again_waits_for_the_service_lock(web):
    web.reapi.download_error = ServiceError(0, message="reset")
    job_id = generate(web)
    assert wait_final(web.app, job_id)["status"] == "failed"
    web.reapi.download_error = None
    sending = threading.Thread(target=lambda: web.client.post(f"/jobs/{job_id}/recheck", follow_redirects=False))
    with web.app.state.service_lock:
        sending.start()
        time.sleep(0.2)
        assert web.app.state.jobs.get_job(job_id)["status"] == "failed"
    sending.join(5)
    assert wait_final(web.app, job_id)["status"] == "completed"


def test_recheck_route_refuses_completed_job(web):
    job_id = generate(web)
    wait_final(web.app, job_id)
    assert web.client.post(f"/jobs/{job_id}/recheck").status_code == 409
    assert web.client.post("/jobs/nope/recheck").status_code == 404


def test_jobs_page_lists_history(web):
    job_id = generate(web, prompt="F1 at the harbour, morning")
    wait_final(web.app, job_id)
    page = web.client.get("/projects/Film/jobs")
    assert page.status_code == 200
    assert f"/jobs/{job_id}" in page.text and "F1 at the harbour, morning" in page.text
    assert "/projects/Film/jobs" in web.client.get("/").text
    assert web.client.get("/projects/Nope/jobs").status_code == 404


def test_costs_page_counts_jobs_with_unknown_cost(web):
    with web.app.state.db.connect() as conn:
        conn.execute(
            """INSERT INTO jobs (id, client_token, project, family, variant, model_id, channel, prompt, references_json,
                   options_json, aspect, tier, target_width, target_height, count, status, estimated_cost, created_at)
               VALUES ('u1', 'u1', 'Film', 'gpt-image-2.6', 'sunburst', 'gpt-image-2.6-sunburst', 'standard', 'p', '[]',
                   '{}', '16:9', 'Full HD', 1920, 1080, 1, 'unknown', 10, '2026-12-17T10:00:00+00:00')"""
        )
    page = web.client.get("/projects/Film/costs").text
    assert 'class="unknown-cost"' in page
    assert re.search(r'class="unknown-cost"[^<]*>[^<]*\b1\b', page)


# --- job list, cost cards, job page --------------------------------------------------------


NOON = "2026-12-17T10:00:00+00:00"


def test_costs_count_every_job_without_a_known_amount(web):
    insert_job(web, "known", NOON, credits=10, estimated=10)
    insert_task(web, "known", "completed", credits=10)
    insert_job(web, "running", NOON, status="processing", estimated=10)
    insert_task(web, "running", "completed")
    insert_job(web, "blocked", NOON, status="failed", estimated=10)
    insert_task(web, "blocked", "failed")
    assert unknown_cost(web) is None
    insert_job(web, "no-amount", NOON, estimated=10)
    insert_task(web, "no-amount", "completed")
    insert_job(web, "partly", NOON, status="unknown", credits=30, estimated=40)  # without tasks: 40 - 30
    assert unknown_cost(web) == "2 (estimated $0.020 missing)"  # 10 + 10
    insert_job(web, "dearer", NOON, status="unknown", credits=50, estimated=40)
    insert_job(web, "no-estimate", NOON, status="unknown")
    assert unknown_cost(web) == "4 (estimated $0.020 missing)"  # a job that cost more than estimated takes nothing off


def test_a_finished_task_without_a_file_and_amount_counts_as_unknown(web):
    insert_job(web, "no-file", NOON, status="failed", estimated=10)
    insert_task(web, "no-file", "completed")
    assert unknown_cost(web) == "1 (estimated $0.010 missing)"
    assert "~$0.010" in job_row(web.client.get("/projects/Film/jobs").text, "no-file")
    assert "Estimate ~$0.010" in text_of(web.client.get("/jobs/no-file").text)


@pytest.mark.parametrize("status, credits", [("unknown", None), ("failed", None), ("completed", 10)])
@pytest.mark.parametrize("message", ["job.unknown_hint", "job.error.interrupted", "job.error.not_stored"])
def test_an_image_without_an_answer_counts_as_unknown(web, message, status, credits):
    insert_job(web, "lost", NOON, status=status, credits=credits, estimated=20)
    insert_task(web, "lost", "completed" if credits else "failed", credits=credits)
    insert_task(web, "lost", "failed", lost=message)
    assert unknown_cost(web) == "1 (estimated $0.010 missing)"
    if credits is None:
        assert "~$0.020" in job_row(web.client.get("/projects/Film/jobs").text, "lost")


@pytest.mark.parametrize("paid", [0, 4, 10, 20, 45])
def test_the_estimate_counts_only_images_of_unknown_cost(web, paid):
    """The sums are computed by hand: 4 images estimated at 40 are 10 each, whatever the paid one cost."""
    insert_job(web, "lost", NOON, credits=paid, estimated=40)
    insert_task(web, "lost", "completed", credits=paid)
    insert_task(web, "lost", "failed", lost="job.unknown_hint")
    for _ in range(2):
        insert_task(web, "lost", "failed", lost="job.error.interrupted_before")
    assert unknown_cost(web) == "1 (estimated $0.010 missing)"  # 1 of 4 images: 10
    insert_job(web, "first-lost", NOON, status="unknown", estimated=40)
    insert_task(web, "first-lost", "failed", lost="job.error.interrupted")
    for _ in range(3):
        insert_task(web, "first-lost", "failed", lost="job.error.interrupted_before")
    assert unknown_cost(web) == "2 (estimated $0.020 missing)"  # 10 + 1 of 4 images: 10
    insert_job(web, "blocked", NOON, status="failed", estimated=20)
    insert_task(web, "blocked", "failed")
    insert_task(web, "blocked", "failed", lost="job.error.not_stored")
    assert unknown_cost(web) == "3 (estimated $0.030 missing)"  # 20 + 1 of 2 images: 10
    insert_job(web, "open", NOON, status="unknown", credits=paid, estimated=60)
    insert_task(web, "open", "completed", credits=paid)
    insert_task(web, "open", "processing")
    insert_task(web, "open", "completed")
    assert unknown_cost(web) == "4 (estimated $0.070 missing)"  # 30 + 2 of 3 images: 40


@pytest.mark.parametrize("status, credits, state", [("unknown", 0, "failed"), ("unknown", 10, "completed"),
                                                    ("completed", 10, "completed"), ("failed", 0, "failed")])
def test_a_cost_that_is_not_known_in_full_is_shown_as_the_estimate(web, status, credits, state):
    insert_job(web, "lost", NOON, status=status, credits=credits, estimated=20)
    insert_task(web, "lost", state, credits=credits)
    insert_task(web, "lost", "failed", lost="job.unknown_hint")
    insert_job(web, "no-estimate", NOON, status=status, credits=10)  # the paid part is all there is to show
    insert_task(web, "no-estimate", "completed", credits=10)
    insert_task(web, "no-estimate", "failed", lost="job.unknown_hint")
    rows = web.client.get("/projects/Film/jobs").text
    assert '<span class="job-cost muted" title="Estimate">~$0.020</span>' in job_row(rows, "lost")
    assert '<span class="job-cost">$0.010</span>' in job_row(rows, "no-estimate")
    for address in ("/jobs/lost", "/jobs/lost/status"):
        page = web.client.get(address).text
        assert '<span class="muted">Estimate ~$0.020</span>' in page and 'title="Cost"' not in page
    assert '<span title="Cost">$0.010</span>' in web.client.get("/jobs/no-estimate").text


def test_a_job_that_is_checked_again_shows_the_estimate_until_it_ends(web):
    insert_job(web, "checked", NOON, status="processing", credits=0, estimated=20)
    insert_task(web, "checked", "failed", credits=0)
    insert_task(web, "checked", "processing")
    insert_job(web, "nothing", NOON, status="unknown", credits=0)  # no estimate, and the 0 is only of the failed image
    insert_task(web, "nothing", "failed", credits=0)
    insert_task(web, "nothing", "processing")
    rows = web.client.get("/projects/Film/jobs").text
    assert "~$0.020" in job_row(rows, "checked") and "—" in job_row(rows, "nothing")
    assert "Estimate ~$0.020" in text_of(web.client.get("/jobs/checked").text)
    assert "$0.000" not in web.client.get("/jobs/nothing").text + rows


def test_a_failed_job_shows_no_estimate(web):
    insert_job(web, "refused", NOON, status="failed", estimated=10)
    insert_job(web, "blocked", NOON, status="failed", estimated=10)
    insert_task(web, "blocked", "failed")
    page = web.client.get("/projects/Film/jobs").text
    for job_id in ("refused", "blocked"):
        assert '<span class="job-cost muted">—</span>' in job_row(page, job_id)
        text = web.client.get(f"/jobs/{job_id}").text
        assert "Failed" in text and "Estimate" not in text and "$0.010" not in text
    assert unknown_cost(web) is None


def insert_job(web, job_id: str, created: str, credits: int | None = None, status: str = "completed",
               project: str = "Film", estimated: int | None = None) -> None:
    with web.app.state.db.connect() as conn:
        conn.execute(
            """INSERT INTO jobs (id, client_token, project, family, variant, model_id, channel, prompt, references_json,
                   options_json, aspect, tier, target_width, target_height, count, status, cost, estimated_cost,
                   created_at)
               VALUES (?, ?, ?, 'gpt-image-2.6', 'sunburst', 'gpt-image-2.6-sunburst', 'standard', 'p', '[]', '{}',
                   '16:9', 'Full HD', 1920, 1080, 1, ?, ?, ?, ?)""",
            (job_id, job_id, project, status, None if credits is None else credits * 1000,
             None if estimated is None else estimated * 1000, created),
        )


def insert_task(web, job_id: str, status: str, credits: int | None = None, lost: str | None = None) -> None:
    """A task of insert_job's job; `lost`: the message of one without a number."""
    with web.app.state.db.connect() as conn:
        conn.execute(
            """INSERT INTO job_tasks (job_id, service, task_id, payload_json, status, cost, message_json)
               VALUES (?, 'reapi', ?, '{}', ?, ?, ?)""",
            (job_id, None if lost else uuid.uuid4().hex, status, None if credits is None else credits * 1000,
             lost and own_message(lost, service="reAPI")),
        )


def unknown_cost(web) -> str | None:
    """"<jobs> (estimated <amount> missing)" of the line below the table of the costs page; None without the line."""
    line = re.search(r'<p class="unknown-cost">Jobs whose cost is not fully known: (.*?)\. ', web.client.get("/costs").text)
    return line and line[1]


def text_of(html: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


def cost_cards(page: str) -> list[str]:
    return [text_of(card) for card in re.findall(r'<section class="card cost-card">(.*?)</section>', page, re.S)]


def test_cost_cards(web):
    insert_job(web, "today", "2026-12-17T08:00:00+00:00", credits=10)
    insert_job(web, "ten-days", "2026-12-07T08:00:00+00:00", credits=20)
    insert_job(web, "forty-days", "2026-11-07T08:00:00+00:00", credits=40)
    insert_job(web, "no-cost", "2026-12-17T09:00:00+00:00", status="unknown", estimated=5)
    insert_job(web, "other", "2026-12-17T09:00:00+00:00", credits=100, project="Other")
    summary = generate_module.costs_summary(web.app.state.db, "Film", web.clock())
    assert summary == {"today": 10_000, "days30": 30_000, "total": 70_000}
    page = web.client.get("/projects/Film/costs").text
    assert cost_cards(page) == ["Today (UTC) $0.010", "Last 30 days $0.030", "All time $0.070", "Balance reAPI …"]
    assert page.index("cost-card") < page.index('<tr class="cost">')  # above the table


def test_cost_cards_count_whole_utc_days(web):
    insert_job(web, "midnight", "2026-12-17T00:00:00+00:00", credits=1)
    insert_job(web, "before-midnight", "2026-12-16T23:59:59.999999+00:00", credits=2)
    insert_job(web, "first-of-30", "2026-11-18T00:00:00+00:00", credits=4)
    insert_job(web, "day-31", "2026-11-17T23:59:59+00:00", credits=8)
    db = web.app.state.db
    assert generate_module.costs_summary(db, "Film", web.clock()) == {"today": 1000, "days30": 7000, "total": 15000}
    web.clock.advance(hours=11, minutes=59, seconds=59)  # 23:59:59 the same day
    assert generate_module.costs_summary(db, "Film", web.clock()) == {"today": 1000, "days30": 7000, "total": 15000}
    web.clock.advance(seconds=1)
    assert generate_module.costs_summary(db, "Film", web.clock()) == {"today": 0, "days30": 3000, "total": 15000}


def test_cost_cards_without_jobs(web):
    assert cost_cards(web.client.get("/projects/Film/costs").text) == [
        "Today (UTC) $0.000", "Last 30 days $0.000", "All time $0.000", "Balance reAPI …"]


@pytest.mark.parametrize("lang,labels", [("de", ["Heute (UTC)", "Letzte 30 Tage", "Gesamt", "Guthaben reAPI …"]),
                                         ("tr", ["Bugün (UTC)", "Son 30 gün", "Tümü", "Bakiye reAPI …"])])
def test_cost_cards_translated(web, lang, labels):
    web.client.post("/language", data={"lang": lang})
    cards = cost_cards(web.client.get("/projects/Film/costs").text)
    assert [card.split(" $")[0] for card in cards] == labels


def test_costs_of_all_projects(web):
    insert_job(web, "film", "2026-12-17T08:00:00+00:00", credits=10)
    insert_job(web, "gone", "2026-12-17T09:00:00+00:00", credits=20, project="Gone")  # its folder does not exist
    insert_job(web, "film-lost", "2026-12-17T09:00:00+00:00", status="unknown", estimated=5)
    insert_job(web, "gone-lost", "2026-12-17T09:00:00+00:00", status="unknown", estimated=7, project="Gone")
    everything, film = web.client.get("/costs").text, web.client.get("/projects/Film/costs").text
    assert cost_cards(everything)[:3] == ["Today (UTC) $0.030", "Last 30 days $0.030", "All time $0.030"]
    assert cost_cards(film)[:3] == ["Today (UTC) $0.010", "Last 30 days $0.010", "All time $0.010"]
    assert "2 (estimated $0.012 missing)" in everything and "1 (estimated $0.005 missing)" in film
    for page, total in ((everything, "$0.030"), (film, "$0.010")):
        assert text_of(re.search(r'<tr class="total">(.*?)</tr>', page, re.S)[1]) == f"Total {total}"
    assert "<h1>Costs <span class=\"muted\">· All projects</span></h1>" in everything


JOB_ROW = re.compile(r'<a class="job-row" href="/jobs/([^"]+)">')


def queued_job(web, prompt: str = "p") -> str:
    return web.app.state.jobs.create_job(
        JobRequest("Film", "gpt-image-2.6", "sunburst", "standard", prompt, [], "16:9", "Full HD"), f"tok-{prompt}")


def test_job_list_refreshes_only_while_running(web):
    page = web.client.get("/projects/Film/jobs").text
    assert "No jobs yet." in page and "every 3s" not in page
    queued = queued_job(web, "waiting job")
    web.clock.advance(minutes=5)
    done = wait_final(web.app, generate(web, prompt="finished job"))["id"]

    page = web.client.get("/projects/Film/jobs").text
    assert JOB_ROW.findall(page) == [queued, done]  # the running job first, although older
    assert ('<div id="job-list" class="job-list" hx-get="/projects/Film/jobs?part=list" hx-trigger="every 3s" '
            'hx-swap="outerHTML">') in page
    part = web.client.get("/projects/Film/jobs?part=list")
    assert part.status_code == 200
    assert part.text.lstrip().startswith('<div id="job-list"') and 'class="topbar"' not in part.text
    assert 'hx-trigger="every 3s"' in part.text and JOB_ROW.findall(part.text) == [queued, done]

    with web.app.state.db.connect() as conn:
        conn.execute("UPDATE jobs SET status = 'failed' WHERE id = ?", (queued,))
    part = web.client.get("/projects/Film/jobs?part=list").text
    assert part.lstrip().startswith('<div id="job-list" class="job-list">')
    assert "hx-trigger" not in part and "hx-get" not in part
    assert JOB_ROW.findall(part) == [done, queued]  # newest first
    assert "every 3s" not in web.client.get("/projects/Film/jobs").text
    assert web.client.get("/projects/Nope/jobs?part=list").status_code == 404


def job_row(page: str, job_id: str) -> str:
    return re.search(rf'<a class="job-row" href="/jobs/{job_id}">(.*?)</a>', page, re.S).group(1)


def test_job_rows_show_status_time_model_count_prompt_and_cost(web):
    done = wait_final(web.app, generate(web, prompt="F1 at the harbour, " + "long " * 60))["id"]
    queued = queued_job(web, "waiting job")
    insert_job(web, "lost", "2026-12-16T08:30:00+00:00", status="unknown", estimated=7)
    page = web.client.get("/projects/Film/jobs").text

    row = job_row(page, done)
    assert '<span class="status-chip status-completed">Done</span>' in row
    assert '<time class="job-time mono" datetime="2026-12-17T12:00:00+00:00">2026-12-17 12:00</time>' in row
    assert '<span class="job-model mono" title="gpt-image-2.6-sunburst">gpt-image-2.6-sunburst</span>' in row
    assert '<span class="job-count">1 image</span>' in row
    assert "F1 at the harbour, long" in row and len(text_of(row)) < 250  # only the start of the prompt
    assert '<span class="job-cost">$0.010</span>' in row

    assert '<span class="status-chip status-queued">Queued</span>' in job_row(page, queued)
    lost = job_row(page, "lost")
    assert '<span class="status-chip status-unknown">Outcome unknown</span>' in lost
    assert '<span class="job-cost muted" title="Estimate">~$0.007</span>' in lost


def test_job_rows_count_images(web):
    queued = web.app.state.jobs.create_job(
        JobRequest("Film", "gpt-image-2.6", "sunburst", "standard", "p", [], "16:9", "Full HD", count=3), "tok-3")
    assert '<span class="job-count">3 images</span>' in job_row(web.client.get("/projects/Film/jobs").text, queued)
    web.client.post("/language", data={"lang": "de"})
    assert '<span class="job-count">3 Bilder</span>' in job_row(web.client.get("/projects/Film/jobs").text, queued)


def job_chips(page: str) -> list[str]:
    chips = re.search(r'<div class="job-chips">(.*?)</div>', page, re.S).group(1)
    return [text_of(chip) for chip in re.split(r'(?=<span class="chip">)', chips) if chip.strip()]


def test_job_page_shows_settings_chips_and_references(web):
    prompt = "F1 at the harbour.\nImage 1 is the sheet & more"
    job = wait_final(web.app, generate(web, prompt=prompt, references=["References/sheet.png"]))
    page = web.client.get(f"/jobs/{job['id']}").text

    head = re.search(r'<header class="job-head">(.*?)</header>', page, re.S).group(1)
    assert '<span class="status-chip status-completed">Done</span>' in head
    assert "gpt-image-2.6-sunburst" in head and "2026-12-17 12:00 UTC" in head
    assert "$0.010" in text_of(head)

    assert '<p id="job-prompt" class="prompt">F1 at the harbour.\nImage 1 is the sheet &amp; more</p>' in page
    assert re.search(r'<button type="button" class="btn" data-copy="job-prompt" data-copied="Prompt copied\." '
                     r'data-copy-selected="[^"]+">[^<]*Copy</button>', page)
    assert f"/static/job.js?v={__version__}" in page

    assert job_chips(page) == ["Aspect ratio: 16:9", "Full HD 1920 × 1080", "Images 1", "Service reAPI", "Channel standard",
                               "Quality max", "Complexity high"]

    refs = re.search(r'<div class="job-refs">(.*?)</div>', page, re.S).group(1)
    link = re.search(r'<a [^>]*data-lightbox[^>]*>', refs).group(0)
    assert f'data-lightbox="refs-{job["id"]}"' in link
    assert 'href="/files/Film/References/sheet.png"' in link and 'data-src="/files/Film/References/sheet.png"' in link
    assert 'data-details="/projects/Film/details?path=References/sheet.png&amp;from=job"' in link
    assert "data-delete" not in refs
    assert '<span class="badge">1</span>' in refs
    assert page.index('class="job-refs"') > page.index('class="job-chips"')


def test_job_page_marks_a_missing_reference(web):
    job = wait_final(web.app, generate(web, references=["References/sheet.png"]))
    (web.project / "References" / "sheet.png").unlink()
    refs = re.search(r'<div class="job-refs">(.*?)</div>', web.client.get(f"/jobs/{job['id']}").text, re.S).group(1)
    assert "data-lightbox" not in refs and "/thumbs/" not in refs
    assert 'title="References/sheet.png"' in refs and "missing" in refs


def test_job_page_shows_progress_while_running(web):
    job_id = web.app.state.jobs.create_job(
        JobRequest("Film", "gpt-image-2.6", "sunburst", "standard", "p", [], "16:9", "Full HD", count=3,
                   estimated_cost=30_000), "tok-3")
    with web.app.state.db.connect() as conn:
        conn.execute("UPDATE jobs SET status = 'downloading' WHERE id = ?", (job_id,))
        conn.execute(
            """INSERT INTO results (id, job_id, idx, original_path, inbox_path, meta_path, width, height, status,
                   created_at)
               VALUES ('r1', ?, 1, '_original/x_1.png', 'Inbox/x_1.png', '_meta/x_1.json', 32, 18, 'inbox',
                   '2026-12-17T12:01:00+00:00')""",
            (job_id,),
        )
    status = web.client.get(f"/jobs/{job_id}/status").text
    head = re.search(r'<header class="job-head">(.*?)</header>', status, re.S).group(1)
    assert '<span class="status-chip status-downloading">Downloading</span>' in head
    assert '<span class="job-progress mono">1 / 3</span>' in head
    assert "Estimate ~$0.030" in text_of(head)
    assert f'data-status="/jobs/{job_id}/status"' in status
    with web.app.state.db.connect() as conn:
        conn.execute("UPDATE jobs SET status = 'completed', cost = 20000 WHERE id = ?", (job_id,))
    head = re.search(r'<header class="job-head">(.*?)</header>', web.client.get(f"/jobs/{job_id}/status").text,
                     re.S).group(1)
    assert "job-progress" not in head and "$0.020" in text_of(head)


def test_job_page_texts_translated(web):
    job_id = queued_job(web, "waiting job")
    web.client.post("/language", data={"lang": "de"})
    page = web.client.get(f"/jobs/{job_id}").text
    assert ">Kopieren</button>" in page and 'data-copied="Prompt kopiert."' in page
    assert "Seitenverhältnis: 16:9" in " ".join(job_chips(page))


# --- reference order --------------------------------------------------------------------

HIDDEN_REF = re.compile(r'<input type="hidden" name="references" value="([^"]*)">')
NUMBER = re.compile(r'class="ref-number"[^>]*>(\d+)<')


def test_selected_references_keep_their_order_after_an_error(web):
    (web.project / "References" / "b.png").write_bytes(png_bytes(color="blue"))
    refs = ["References/b.png", "References/sheet.png"]
    response = web.client.post("/projects/Film/generate", data=form(prompt="   ", references=refs))
    assert response.status_code == 400
    assert [value for value in HIDDEN_REF.findall(response.text) if value] == refs
    assert NUMBER.findall(response.text) == ["1", "2"]
    assert re.search(r'<span id="reference-count"[^>]*>2/16<', response.text)


def test_job_keeps_the_submitted_reference_order(web):
    (web.project / "References" / "b.png").write_bytes(png_bytes(color="blue"))
    refs = ["References/b.png", "References/sheet.png"]
    job = wait_final(web.app, generate(web, references=refs))
    assert job["references"] == refs


def test_reference_picker_has_no_named_checkboxes(web):
    page = web.client.get("/projects/Film/generate").text
    assert not re.search(r'<input type="checkbox"[^>]*name="references"', page)
    assert 'class="ref-pick" value="References/sheet.png"' in page
    assert 'id="selected-references"' in page and 'id="ref-tile-template"' in page
    assert re.search(r'<span id="reference-count"[^>]*>0/16<', page)


def test_odd_reference_paths_round_trip(web):
    odd = "References/F1 face #2 & ü.png"
    (web.project / odd).write_bytes(png_bytes())
    response = web.client.post("/projects/Film/generate", data=form(prompt="   ", references=[odd]))
    assert '<input type="hidden" name="references" value="References/F1 face #2 &amp; ü.png">' in response.text
    job = wait_final(web.app, generate(web, references=[odd]))
    assert job["references"] == [odd]


def test_generate_page_loads_its_script_outside_swapped_part(web):
    page = web.client.get("/projects/Film/generate").text
    script = page.index(f'<script src="/static/generate.js?v={__version__}" defer></script>')
    assert page.count('id="generate-main"') == 1
    # the script sits after the swapped part, so an htmx swap never loads it twice
    main = page.index('<div id="generate-main">')
    assert main < page.index("</form>", main) < script
    assert 'id="prompt"' in prompt_field(page)


def test_selected_reference_tiles_have_no_arrow_buttons(web):
    (web.project / "References" / "b.png").write_bytes(png_bytes(color="blue"))
    refs = ["References/b.png", "References/sheet.png"]
    page = web.client.post("/projects/Film/generate", data=form(prompt="   ", references=refs)).text
    tiles = re.findall(r'<div class="ref-tile"[^>]*>', page)
    assert len(tiles) == 3  # two selected and the template for new ones
    # reordering is by holding and dragging (mouse or finger) or the arrow keys on a focused tile
    assert all('tabindex="0"' in tile and "draggable" not in tile for tile in tiles)
    assert 'data-action="left"' not in page and 'data-action="right"' not in page
    assert "◀" not in page and "▶" not in page
    assert page.count('data-action="remove"') == 3 and page.count('data-action="first"') == 3


# --- job card and library ------------------------------------------------------------------


def test_card_has_two_chip_rows_and_the_button_last(web):
    page = main_part(web.client.get("/projects/Film/generate").text)
    assert page.index('id="model-row"') < page.index('name="prompt"') < page.index('id="selected-references"') \
        < page.index('id="output-row"') < page.index('type="submit"')


def test_model_fields_returns_both_rows(web):
    r = web.client.get("/projects/Film/model-fields", params={"provider": "google", "model": "nano-banana-3"})
    assert r.text.lstrip().startswith('<div id="model-row"') and 'id="output-row" hx-swap-oob="true"' in r.text
    assert 'name="thinking_level"' in r.text and 'name="quality"' not in r.text


def test_radios_carry_labels(web):
    page = model_fields(web, provider="openai", model="gpt-image-2.6:sunburst", channel="standard")
    radios = re.findall(r'<input type="radio"[^>]*>', page)
    assert radios and all('data-label="' in radio for radio in radios)
    assert radio_values(page, "aspect") == ["16:9", "9:16", "4:3", "3:4", "1:1", "21:9"]
    assert radio_values(page, "tier") == ["HD", "Full HD", "QHD", "4K UHD"]
    assert re.search(r'name="tier" value="Full HD" data-label="Full HD"', page)


def test_count_grid_stops_at_the_model_maximum(web, monkeypatch):
    assert radio_values(model_fields(web), "count") == [str(n) for n in range(1, 11)]
    use_small_model(monkeypatch)
    page = model_fields(web, provider="test", model="test-small", count="5")
    assert radio_values(page, "count") == ["1", "2"]
    assert checked(page, "count") == "2"


def library_part(web, **params) -> str:
    response = web.client.get("/projects/Film/library", params=params)
    assert response.status_code == 200
    return response.text


def library_paths(html: str) -> list[str]:
    return re.findall(r'<label class="tile pick" data-path="([^"]*)"', html)


def test_library_tabs_and_tiles(web):
    (web.project / "Images" / "Shots").mkdir()
    (web.project / "Images" / "Shots" / "frame.png").write_bytes(png_bytes())
    page = web.client.get("/projects/Film/generate").text
    library = page[page.index('<aside class="library'):page.index("</aside>")]
    seg = re.search(r'<div class="seg"[^>]*>(.*?)</div>', library, re.S).group(1)
    assert re.search(r'References\s*<span class="mono">2</span>', seg)
    assert re.search(r'Recent\s*<span class="mono">2</span>', seg)
    assert checked(library, "library-view") == "refs"
    tile = re.search(r'<label class="tile pick"[^>]*data-path="References/sheet.png"[^>]*>', library).group(0)
    assert 'data-folder="References"' in tile and 'data-name="sheet.png"' in tile
    assert ('<span class="tile-caption"><span class="tile-name">frame</span>'
            '<span class="tile-folder"><span class="visually-hidden">, </span>Images/Shots · png</span></span>') in library
    assert library_paths(library) == ["References/sheet.png", "Images/Shots/frame.png"]
    assert library.count('class="ref-badge"') == 2 and library.count("data-lightbox=") == 2
    assert re.search(r'<input type="search" id="library-search" name="q" value=""', library)
    assert 'type="file" name="files" multiple' in library
    assert radio_values(library, "library-folder") == ["", "References", "Images/Shots"]
    assert radio_values(library, "library-sort") == ["newest", "oldest", "name", "name_desc"]
    assert radio_values(library, "library-size") == ["25", "50", "100"]
    assert checked(library, "library-sort") == "newest" and checked(library, "library-size") == "50"
    recent = library_part(web, view="recent")
    assert checked(recent, "library-view") == "recent"
    assert set(library_paths(recent)) == {"References/sheet.png", "Images/Shots/frame.png"}


# --- library pages, sorting and filter ------------------------------------------------------------


def test_library_shows_a_folder_made_outside_the_atelier(web):
    (web.project / "Assets").mkdir()
    (web.project / "Assets" / "logo.png").write_bytes(png_bytes())
    library = library_part(web)
    assert "Assets/logo.png" in library_paths(library)
    assert "Assets" in radio_values(library, "library-folder")
    assert library_paths(library_part(web, folder="Assets")) == ["Assets/logo.png"]


def test_library_shows_only_the_folders_chosen_in_the_settings(web):
    (web.project / "Assets").mkdir()
    (web.project / "Assets" / "logo.png").write_bytes(png_bytes())
    web.app.state.db.set_setting("ui.library_folders", ["Assets"])
    library = library_part(web)
    assert library_paths(library) == ["Assets/logo.png"]
    assert radio_values(library, "library-folder") == ["", "Assets"]


def test_library_route_returns_only_the_library(web):
    html = library_part(web)
    assert html.lstrip().startswith('<aside class="library card"') and html.rstrip().endswith("</aside>")
    assert 'data-url="/projects/Film/library"' in html and 'data-page="1"' in html
    assert library_paths(html) == ["References/sheet.png"]
    assert "<html" not in html


def test_library_route_needs_a_known_project(web):
    assert web.client.get("/projects/Nope/library").status_code == 404


def add_references(web, count: int, start: float = 1000.0) -> None:
    for index in range(count):
        path = web.project / "References" / f"r{index:02d}.png"
        path.write_bytes(png_bytes())
        os.utime(path, (start + index, start + index))


def test_library_pages_with_the_chosen_size(web):
    add_references(web, 30)
    first = library_part(web, size="25")
    assert len(library_paths(first)) == 25 and "1–25 of 31" in first
    assert '<button type="button" data-page="2">2</button>' in first
    second = library_part(web, page="2")
    assert len(library_paths(second)) == 6 and "26–31 of 31" in second and 'data-page="2"' in second
    assert web.app.state.db.get_setting("ui.page_size") == 25
    assert checked(second, "library-size") == "25"
    assert len(library_paths(library_part(web, page="99"))) == 6


def test_library_sorts_and_keeps_the_sort(web):
    for name, mtime in (("b.png", 300), ("a.png", 100), ("c.png", 200)):
        path = web.project / "References" / name
        path.write_bytes(png_bytes())
        os.utime(path, (mtime, mtime))
    os.utime(web.project / "References" / "sheet.png", (50, 50))
    assert library_paths(library_part(web, sort="name")) == [
        "References/a.png", "References/b.png", "References/c.png", "References/sheet.png"]
    assert web.app.state.db.get_setting("ui.library_sort") == "name"
    html = library_part(web)
    assert checked(html, "library-sort") == "name" and library_paths(html)[0] == "References/a.png"
    assert library_paths(library_part(web, sort="oldest"))[0] == "References/sheet.png"


def test_library_recent_ignores_the_sort(web):
    for name, mtime in (("b.png", 300), ("a.png", 100)):
        path = web.project / "Images" / name
        path.write_bytes(png_bytes())
        os.utime(path, (mtime, mtime))
    os.utime(web.project / "References" / "sheet.png", (50, 50))
    html = library_part(web, view="recent", sort="name")
    assert library_paths(html) == ["Images/b.png", "Images/a.png", "References/sheet.png"]
    assert re.search(r'<div class="chip sort-chip" data-chip="library-sort" hidden>', html)
    assert not re.search(r'data-chip="library-sort" hidden', library_part(web, view="refs"))


def test_library_filter_folder_and_no_match(web):
    (web.project / "Images" / "Shots").mkdir()
    (web.project / "Images" / "Shots" / "frame.png").write_bytes(png_bytes())
    found = library_part(web, q="FRAME")
    assert library_paths(found) == ["Images/Shots/frame.png"]
    assert 'id="library-search" name="q" value="FRAME"' in found
    assert library_paths(library_part(web, q="shots")) == ["Images/Shots/frame.png"]
    in_folder = library_part(web, folder="Images/Shots")
    assert library_paths(in_folder) == ["Images/Shots/frame.png"] and checked(in_folder, "library-folder") == "Images/Shots"
    unknown = library_part(web, folder="Nope")
    assert checked(unknown, "library-folder") == "" and len(library_paths(unknown)) == 2
    none = library_part(web, q="zzz")
    assert library_paths(none) == [] and '<p class="library-none">' in none and "library-empty" not in none


def test_library_empty_view_says_so(web):
    (web.project / "References" / "sheet.png").unlink()
    html = library_part(web)
    assert '<p class="library-empty">' in html and "library-none" not in html


def test_library_selected_shows_the_references_sent_with_it(web):
    (web.project / "Images" / "frame.png").write_bytes(png_bytes())
    (web.project / "Inbox" / "new.png").write_bytes(png_bytes())
    chosen = ["Inbox/new.png", "References/gone.png", "Images/frame.png"]
    html = library_part(web, view="selected", ref=chosen, folder="References", sort="name", size="25", page="2")
    assert checked(html, "library-view") == "selected"
    assert library_paths(html) == ["Inbox/new.png", "Images/frame.png"]
    seg = re.search(r'<div class="seg"[^>]*>(.*?)</div>', html, re.S).group(1)
    assert [int(n) for n in re.findall(r'<span class="mono"[^>]*>(\d+)</span>', seg)] == [2, 3, 3]
    assert 'data-chip="library-folder" hidden' in html and 'data-chip="library-sort" hidden' in html
    assert checked(html, "library-folder") == "References"  # for the way back to the other tabs
    assert '<nav class="pager"' not in html
    assert library_paths(library_part(web, view="selected", ref=chosen, q="FRAME")) == ["Images/frame.png"]
    assert "No image matches." in library_part(web, view="selected", ref=chosen, q="zzz")


def test_library_selected_without_a_reference_says_so(web):
    html = library_part(web, view="selected")
    assert re.search(r'<p class="library-empty">([^<]*)</p>', html).group(1) == "No image selected."
    assert library_paths(html) == []


def test_library_selected_shows_all_references_on_one_page(web):
    paths = [f"References/r{number:02}.png" for number in range(30)]
    for path in paths:
        (web.project / path).write_bytes(png_bytes())
    assert library_paths(library_part(web, view="selected", ref=paths, size="25")) == paths


def test_the_page_opens_with_the_references_and_counts_the_selected(web):
    job_id = generate(web, references=["References/sheet.png"])
    page = web.client.get("/projects/Film/generate", params={"from": job_id}).text
    assert checked(page, "library-view") == "refs"
    assert re.search(r'value="selected"[^>]*>Selected\s*<span class="mono" id="selected-count">1</span>', page)


def test_library_ignores_nonsense_parameters(web):
    html = library_part(web, view="x", page="abc", size="7", sort="x", folder="../..")
    assert checked(html, "library-view") == "refs" and checked(html, "library-sort") == "newest"
    assert checked(html, "library-size") == "50" and checked(html, "library-folder") == ""
    assert library_paths(html) == ["References/sheet.png"]
    assert web.app.state.db.get_setting("ui.page_size") is None
    assert web.app.state.db.get_setting("ui.library_sort") is None


def test_selected_references_render_in_order(web):
    (web.project / "References" / "b.png").write_bytes(png_bytes(color="blue"))
    response = web.client.post("/projects/Film/generate",
                               data=form(prompt="   ", references=["References/b.png", "References/sheet.png"]))
    assert response.status_code == 400
    row = response.text[response.text.index('id="selected-references"'):response.text.index('id="ref-tile-template"')]
    assert re.findall(r'<div class="ref-tile"[^>]*data-path="([^"]*)"', row) == ["References/b.png",
                                                                               "References/sheet.png"]
    assert NUMBER.findall(row) == ["1", "2"]
    badges = dict(re.findall(r'data-path="([^"]*)"[^>]*>\s*<input type="checkbox"[^>]*>\s*'
                             r'<span class="ref-badge">(\d*)</span>', response.text))
    assert badges == {"References/b.png": "1", "References/sheet.png": "2"}


def test_page_loads_generate_js_not_references_js(web):
    page = web.client.get("/projects/Film/generate").text
    assert f'<script src="/static/generate.js?v={__version__}" defer></script>' in page
    assert "references.js" not in page
    assert web.client.get("/static/generate.js").status_code == 200
    assert web.client.get("/static/references.js").status_code == 404


def test_form_sends_without_javascript(web):
    page = web.client.get("/projects/Film/generate").text
    form_tag = re.search(r'<form class="job-card"[^>]*>', page).group(0)
    assert 'method="post"' in form_tag and 'action="/projects/Film/generate"' in form_tag
    card = page[page.index('<form class="job-card"'):page.index("</form>", page.index('<form class="job-card"'))]
    assert re.search(r'<button type="submit" class="btn btn-primary"', card)
    for name in ("provider", "model", "channel", "aspect", "tier", "count", "quality", "complexity"):
        assert checked(card, name), name


def test_model_fields_keep_the_button_disabled_without_key(client, settings):
    create_project(settings, "Film")
    fields = client.get("/projects/Film/model-fields").text
    assert re.search(r'<button type="submit"[^>]*\bdisabled', fields)


def test_page_has_the_texts_for_its_script(web):
    web.client.post("/language", data={"lang": "de"})
    page = web.client.get("/projects/Film/generate").text
    texts = json.loads(re.search(r'<script type="application/json" id="generate-texts">(.*?)</script>', page,
                                 re.S).group(1))
    assert texts["started"] == "Auftrag bei {service} gestartet" and texts["undo"] == "Rückgängig"
    assert "References/" in texts["drop"]


# --- model choice: provider → model → channel ---------------------------------------------


def model_fields(web, **params) -> str:
    response = web.client.get("/projects/Film/model-fields", params=params)
    assert response.status_code == 200, response.text
    return response.text


def tier_labels(page: str) -> dict[str, str]:
    """Text of each size radio's label, tags removed and spaces collapsed."""
    found = re.findall(r'<input type="radio" name="tier" value="([^"]*)"[^>]*>(.*?)</label>', page, re.S)
    return {tier: " ".join(re.sub(r"<[^>]+>", " ", label).split()) for tier, label in found}


def test_generate_page_offers_provider_model_channel(web):
    page = web.client.get("/projects/Film/generate").text
    assert radio_values(page, "provider") == ["openai", "google", "bytedance", "minimax", "alibaba", "kuaishou",
                                              "bfl", "meta"]
    assert checked(page, "provider") == "openai"
    assert ">OpenAI<" in page
    assert radio_values(page, "model") == ["gpt-image-2.6:sunburst", "gpt-image-2.6:flare", "gpt-image-2.5:sunburst",
                                             "gpt-image-2.5:flare", "gpt-image-2"]
    assert ">GPT Image 2.5 Flare<" in page
    assert radio_values(page, "channel") == ["standard", "adobe", "official"]
    assert "up to 16 references" in page
    assert 'name="variant"' not in page


def test_model_fields_follow_the_model(web):
    response = web.client.get("/projects/Film/model-fields", params={
        "provider": "openai", "model": "gpt-image-2.5:flare", "channel": "standard", "quality": "max",
        "complexity": "high"})
    assert checked(response.text, "quality") == "max"
    assert 'type="radio" name="complexity"' not in response.text
    assert '<input type="hidden" name="complexity" value="high" data-kept>' in response.text
    page = model_fields(web, provider="openai", model="gpt-image-2", channel="standard")
    assert 'name="quality"' not in page
    assert radio_values(page, "channel") == ["standard", "adobe", "official", "beta"]
    page = model_fields(web, provider="openai", model="gpt-image-2", channel="adobe", quality="max")
    assert checked(page, "quality") == "high"


def test_a_quality_survives_another_provider(web):
    page = model_fields(web, provider="google", model="nano-banana-3", quality="low", colour="red")
    assert '<input type="hidden" name="quality" value="low" data-kept>' in page and "colour" not in page
    assert checked(model_fields(web, provider="openai", model="gpt-image-2.6:flare", quality="low"), "quality") == "low"
    job_id = generate(web, provider="google", model="nano-banana-3", quality="low")
    assert "quality" not in web.app.state.jobs.get_job(job_id)["options"]
    assert "quality" not in web.app.state.db.get_setting("ui.last_generation")


def test_an_untouched_default_is_not_kept_for_another_model(web):
    openai = {"provider": "openai", "model": "gpt-image-2.6:flare"}
    page = model_fields(web, **openai, prompt_extend="on", thinking_level="low", untouched="prompt_extend")
    assert "prompt_extend" not in page and "untouched" not in page
    assert '<input type="hidden" name="thinking_level" value="low" data-kept>' in page
    # Between two models that have the setting, its value goes on as before.
    page = model_fields(web, provider="alibaba", model="z-image-pro", prompt_extend="on", untouched="prompt_extend")
    assert checked(page, "prompt_extend") == "on"


def test_model_fields_keep_size_and_count(web):
    page = model_fields(web, provider="openai", model="gpt-image-2", channel="standard", aspect="9:16",
                        tier="QHD", count="3")
    assert checked(page, "aspect") == "9:16"
    assert checked(page, "tier") == "QHD"
    assert checked(page, "count") == "3"


def test_model_fields_request_carries_no_prompt(web):
    page = web.client.get("/projects/Film/generate").text
    for name in ("provider", "model", "channel", "aspect"):
        tags = re.findall(rf'<input type="radio" name="{name}"[^>]*>', page)
        assert tags and all('hx-include="#model-row, #output-row"' in tag for tag in tags)
        assert all('hx-get="/projects/Film/model-fields"' in tag for tag in tags)
    fields = model_fields(web)
    assert fields.lstrip().startswith('<div id="model-row"')
    assert 'name="prompt"' not in fields


def test_single_channel_model_has_no_channel_choice(web, monkeypatch):
    use_small_model(monkeypatch)
    page = model_fields(web, provider="test", model="test-small", channel="adobe")
    assert 'type="radio" name="channel"' not in page
    assert '<input type="hidden" name="channel" value="standard">' in page
    assert 'data-max-references="2"' in page
    assert radio_values(page, "style") == ["plain", "fancy"]


def test_gpt2_standard_count_three_sends_three_tasks(web):
    job = wait_final(web.app, generate(web, model="gpt-image-2", channel="standard", count="3", quality="max",
                                       complexity="high"))
    assert job["status"] == "completed"
    assert job["model_id"] == "gpt-image-2"
    assert len(web.reapi.submits) == 3
    for payload in web.reapi.submits:
        assert payload["size"] == "16:9" and payload["resolution"] == "2k"
        assert not {"quality", "complexity", "n"} & set(payload)
    assert len(job["results"]) == 3


NEW_MODELS = [
    ("alibaba", "qwen-image-3.0:pro", "qwen-image-3.0-pro"),
    ("alibaba", "qwen-image-3.0", "qwen-image-3.0"),
    ("alibaba", "qwen-image-2.1", "qwen-image-2.1"),
    ("alibaba", "qwen-image-2", "qwen-image-2"),
    ("alibaba", "wan2.7-image:pro", "wan2.7-image-pro"),
    ("alibaba", "wan2.7-image", "wan2.7-image"),
    ("alibaba", "z-image-pro", "z-image-pro"),
    ("alibaba", "z-image", "z-image"),
    ("kuaishou", "kling-image-4-0", "kling-image-4-0"),
]


@pytest.mark.parametrize("provider,model,model_id", NEW_MODELS)
def test_new_models_send_their_payload(web, provider, model, model_id):
    choice = resolve_choice(provider, model, "")
    job = wait_final(web.app, generate(web, provider=provider, model=model, channel=choice.channel,
                                       aspect="16:9", tier="Full HD", quality="", complexity=""))
    assert job["status"] == "completed", job
    assert len(web.reapi.submits) == 1
    payload = web.reapi.submits[0]
    assert payload["model"] == model_id
    if model_id == "kling-image-4-0":
        assert payload["contents"][0]["text"] == "F1 at the harbour"
    else:
        assert payload["prompt"] == "F1 at the harbour"


def test_switching_to_z_image_with_references_blocks_generate(web):
    t = Translator().t
    fields = model_fields(web, provider="alibaba", model="z-image")
    row = re.search(r'<div id="model-row"[^>]*>', fields, re.S).group(0)
    assert 'data-max-references="0"' in row
    assert (re.search(r'data-over-references-text="([^"]*)"', row).group(1)
            == t("en", "generate.over_no_references", extra="{extra}"))
    response = web.client.post("/projects/Film/generate", data=form(
        provider="alibaba", model="z-image", channel=resolve_choice("alibaba", "z-image", "").channel,
        quality="", complexity="", references=["References/sheet.png"]))
    assert response.status_code == 400
    assert t("en", "error.no_references") in response.text
    assert web.reapi.submits == []


@pytest.mark.parametrize("overrides", [{"model": "midjourney"}, {"model": "gpt-image-2", "channel": "cheap"}])
def test_unknown_model_or_channel_refused(web, overrides):
    response = web.client.post("/projects/Film/generate", data=form(**overrides))
    assert response.status_code == 400
    assert "Unknown model or channel" in response.text
    assert web.reapi.submits == []


def test_setting_not_allowed_for_the_model_refused(web):
    response = web.client.post("/projects/Film/generate", data=form(model="gpt-image-2", channel="adobe", quality="max"))
    assert response.status_code == 400
    assert "This setting is not allowed: quality" in response.text
    assert web.reapi.submits == []


def test_old_remembered_settings_open_the_default_model(web):
    web.app.state.db.set_setting("ui.last_generation", {
        "variant": "flare", "channel": "adobe", "aspect": "9:16", "tier": "QHD", "quality": "max",
        "complexity": "high", "count": "2"})
    response = web.client.get("/projects/Film/generate")
    assert response.status_code == 200
    page = response.text
    assert checked(page, "model") == "gpt-image-2.6:sunburst"
    assert checked(page, "channel") == "adobe"
    assert checked(page, "aspect") == "9:16"


def test_generate_remembers_the_model_choice(web):
    wait_final(web.app, generate(web, model="gpt-image-2", channel="official", quality="medium"))
    page = web.client.get("/projects/Film/generate").text
    assert checked(page, "model") == "gpt-image-2"
    assert checked(page, "channel") == "official"
    assert checked(page, "quality") == "medium"


def test_estimate_follows_the_model(web):
    response = web.client.post("/projects/Film/estimate", data=form(model="gpt-image-2", channel="standard",
                                                                    count="2"))
    assert [model for model, _ in web.mcp.estimates] == ["gpt-image-2"]
    assert "$0.020" in response.text


def test_estimate_prices_what_the_new_model_fields_will_show(web):
    # A form that still holds the previous model's settings: quality "max" is in the form although
    # GPT Image 2 Adobe shows "high".
    response = web.client.post("/projects/Film/estimate", data=form(model="gpt-image-2", channel="adobe",
                                                                    quality="max"))
    [(model, payload)] = web.mcp.estimates
    assert model == "gpt-image-2-adobe" and payload["quality"] == "high"
    assert "Price unknown" not in response.text


def test_price_refreshes_after_model_change(web):
    # The image row with the price comes along with every model change and loads its price itself.
    fields = model_fields(web, provider="google", model="nano-banana-3")
    image_row = fields[fields.index('<div id="output-row" hx-swap-oob="true"'):]
    assert "load" in re.search(r'<div id="price"[^>]*>', image_row).group(0)


def test_every_model_setting_has_a_label_and_known_hint():
    from visuai_atelier.models import get_adapter, services_with
    from visuai_atelier.models.catalog import PROVIDERS, VIDEO_PROVIDERS

    catalog = json.loads(CATALOG.read_text("utf-8"))
    settings = set()
    for provider in (*PROVIDERS, *VIDEO_PROVIDERS):
        for model in provider.models:
            adapter = get_adapter(model.family, services_with(model.family, model.variant)[0])
            for channel in adapter.channels:
                settings |= set(adapter.capabilities(model.variant, channel).settings)
    assert settings and not sorted(s.name for s in settings if f"generate.{s.name}" not in catalog)
    assert not sorted(s.hint for s in settings if s.hint and s.hint not in catalog)


@pytest.mark.parametrize("lang,label", [("de", "Anbieter"), ("tr", "Sağlayıcı"), ("en", "Provider")])
def test_provider_label_translated(web, lang, label):
    web.client.post("/language", data={"lang": lang})
    assert label in web.client.get("/projects/Film/generate").text


# --- the model's limits in the browser ------------------------------------------------------


def test_generate_page_has_limit_notes(web):
    page = web.client.get("/projects/Film/generate").text
    assert re.search(r'<p id="reference-over"[^>]*\bhidden', page)
    assert re.search(r'<p id="prompt-over"[^>]*\bhidden', page)
    fields = re.search(r'<div id="model-row"[^>]*>', page, re.S).group(0)
    assert 'data-max-prompt="32000"' in fields and 'data-max-references="16"' in fields
    assert "{extra}" in re.search(r'data-over-references-text="([^"]*)"', fields).group(1)
    assert re.search(r'<span id="prompt-count"[^>]*>0 / 32\u202f000<', page)


def test_prompt_line_breaks_count_once(web, monkeypatch):
    # The browser counts a line break as one character; a form sends it as CR LF.
    use_small_model(monkeypatch)
    prompt = "ab\r\n" * 13 + "a"  # 40 characters with LF, 53 with CR LF; the model takes 40
    job = wait_final(web.app, generate(web, provider="test", model="test-small", channel="standard",
                                       style="plain", prompt=prompt))
    assert job["status"] == "completed"
    assert web.reapi.submits[0]["prompt"] == "ab\n" * 13 + "a"



def test_generate_button_sits_under_the_prompt(web):
    page = main_part(web.client.get("/projects/Film/generate").text)
    prompt = page.index(prompt_field(page))
    assert prompt < page.index('id="prompt-over"') < page.index('id="selected-references"')
    row = page.index('<div id="output-row"')
    assert row < page.index('<div id="price"') < page.index('<button type="submit"', row)


def test_prompt_field_has_no_maxlength(web):
    # maxlength would cut a pasted prompt silently; the note under the prompt and the server say it instead.
    page = web.client.get("/projects/Film/generate").text
    assert "maxlength" not in prompt_field(page)
    assert "maxlength" not in (Path(__file__).parents[1] / "src/visuai_atelier/web/static/generate.js").read_text()


def test_model_without_references_shows_its_own_texts(web, monkeypatch):
    use_no_reference_model(monkeypatch)
    t = Translator().t
    fields = model_fields(web, provider="test", model="test-norefs")
    row = re.search(r'<div id="model-row"[^>]*>', fields, re.S).group(0)
    assert 'data-max-references="0"' in row
    assert re.search(r'data-limit-text="([^"]*)"', row).group(1) == t("en", "generate.no_references")
    assert (re.search(r'data-over-references-text="([^"]*)"', row).group(1)
            == t("en", "generate.over_no_references", extra="{extra}"))
    limits = t("en", "generate.model_info_no_references", count=2, prompt=40)
    assert re.search(r'<div class="chip-panel is-end" id="limits-panel"[^>]*><p class="chip-note mono">([^<]*)</p>',
                     fields).group(1) == limits
    assert "up to 0 references" not in fields
    page = web.client.post("/projects/Film/generate", data=form(provider="test", model="test-norefs",
                                                                 channel="standard", prompt="   ")).text
    assert re.search(r'<p class="library-full" hidden>([^<]*)</p>', page).group(1) == t("en", "generate.no_references")


def test_the_limits_stand_once(web):
    fields = model_fields(web)
    limits = re.search(r'id="limits-panel" hidden><p class="chip-note mono">([^<]*)</p>', fields)[1]
    assert limits.startswith("up to 16 references · ") and fields.count(f">{limits}<") == 1


def test_model_with_one_reference_uses_the_singular(web):
    fields = model_fields(web, provider="alibaba", model="qwen-image-2")
    row = re.search(r'<div id="model-row"[^>]*>', fields, re.S).group(0)
    assert 'data-max-references="1"' in row
    assert (re.search(r'data-limit-text="([^"]*)"', row).group(1)
            == "At most 1 reference. Remove it to choose another.")
    assert (re.search(r'data-over-references-text="([^"]*)"', row).group(1)
            == "This model takes at most 1 reference. Remove {extra}.")
    assert "up to 1 reference · up to 10 images · prompt up to 800 characters" in fields
    (web.project / "References" / "second.png").write_bytes(png_bytes())
    response = web.client.post("/projects/Film/generate", data=form(
        provider="alibaba", model="qwen-image-2", channel="standard", quality="", complexity="",
        references=["References/sheet.png", "References/second.png"]))
    assert response.status_code == 400
    page = response.text
    assert "Choose at most 1 reference." in page
    assert (re.search(r'<p class="library-full" hidden>([^<]*)</p>', page).group(1)
            == "At most 1 reference. Remove it to choose another.")
    texts = json.loads(re.search(r'<script type="application/json" id="generate-texts">(.*?)</script>', page,
                                 re.S).group(1))
    assert texts["notSelectedOne"] == "{count} not selected: this model takes at most 1 reference."
    assert "1 references" not in page
    assert web.reapi.submits == []


@pytest.mark.parametrize("lang,info,error", [
    ("de", "bis 1 Referenz · bis 10 Bilder", "Wähle höchstens 1 Referenz aus."),
    ("tr", "en fazla 1 referans · en fazla 10 görsel", "En fazla 1 referans seçin.")])
def test_one_reference_texts_translated(web, lang, info, error):
    web.client.post("/language", data={"lang": lang})
    assert info in model_fields(web, provider="alibaba", model="qwen-image-2")
    assert Translator().t(lang, "error.too_many_references_one") == error


def test_reference_row_hint_names_a_model_without_references(web):
    def strip_classes(page: str) -> list[str]:
        return re.search(r'<div class="(ref-strip[^"]*)">', page).group(1).split()

    page = web.client.get("/projects/Film/generate").text
    assert "no-references" not in strip_classes(page)
    web.app.state.db.set_setting("ui.last_generation", {"provider": "alibaba", "model": "z-image",
                                                        "channel": "standard"})
    page = web.client.get("/projects/Film/generate").text
    assert "no-references" in strip_classes(page)
    hint = re.search(r'<p class="ref-hint">(.*?)</p>', page, re.S).group(1)
    assert '<span class="if-none">This model takes no reference images.</span>' in hint
    script = (Path(__file__).parents[1] / "src/visuai_atelier/web/static/generate.js").read_text()
    assert 'strip.classList.toggle("no-references", max === 0)' in script


def test_no_reference_model_page_has_its_not_selected_text(web, monkeypatch):
    use_no_reference_model(monkeypatch)
    page = web.client.post("/projects/Film/generate", data=form(provider="test", model="test-norefs",
                                                                 channel="standard", prompt="   ")).text
    texts = json.loads(re.search(r'<script type="application/json" id="generate-texts">(.*?)</script>', page,
                                 re.S).group(1))
    assert texts["notSelectedNoReferences"] == Translator().t("en", "generate.not_selected_no_references",
                                                              count="{count}")
    assert texts["notSelectedNoReferences"] == "{count} not selected: this model takes no reference images."


def test_no_reference_model_refuses_selected_references(web, monkeypatch):
    use_no_reference_model(monkeypatch)
    response = web.client.post("/projects/Film/generate", data=form(
        provider="test", model="test-norefs", channel="standard", references=["References/sheet.png"]))
    assert response.status_code == 400
    assert Translator().t("en", "error.no_references") in response.text
    row = response.text[response.text.index('id="selected-references"'):response.text.index('id="ref-tile-template"')]
    assert re.findall(r'<div class="ref-tile"[^>]*data-path="([^"]*)"', row) == ["References/sheet.png"]
    assert web.reapi.submits == []


def test_setting_hint_comes_from_the_setting(web, monkeypatch):
    use_no_reference_model(monkeypatch)
    fields = model_fields(web, provider="test", model="test-norefs")
    thinking = re.search(r'id="setting-thinking_mode"[^>]*>(.*?)</div>', fields, re.S).group(1)
    assert f'<p class="chip-note">{Translator().t("en", "generate.thinking_hint")}</p>' in thinking
    style = re.search(r'id="setting-style"[^>]*>(.*?)</div>', fields, re.S).group(1)
    assert "chip-note" not in style


# --- Google, upscaled sizes ---------------------------------------------------------------


def test_google_offers_three_models(web):
    page = model_fields(web, provider="google", model="", channel="")
    assert radio_values(page, "model") == ["nano-banana-3", "nano-banana-2.1", "nano-banana-2-lite"]
    assert ">Nano Banana 2 Lite<" in page
    assert radio_values(page, "channel") == ["standard", "official"]
    assert checked(page, "thinking_level") == "high"
    assert "up to 14 references" in page
    assert "upscaled" not in page


def test_lite_marks_upscaled_sizes(web):
    page = model_fields(web, provider="google", model="nano-banana-2-lite", channel="", aspect="16:9",
                        tier="Full HD")
    assert 'type="radio" name="channel"' not in page
    assert tier_labels(page) == {"HD": "HD 1280 × 720", "Full HD": "Full HD upscaled 1920 × 1080",
                                 "QHD": "QHD upscaled 2560 × 1440", "4K UHD": "4K UHD upscaled 3840 × 2160"}


def test_aspect_radios_send_the_model(web):
    page = web.client.get("/projects/Film/generate").text
    assert 'hx-include="#model-row, #output-row"' in re.search(r'<input type="radio" name="aspect"[^>]*>', page).group(0)


def test_gpt_sizes_not_marked(web):
    page = web.client.get("/projects/Film/generate").text
    assert page.count("upscaled") == 1 and tier_labels(page)["4K UHD"] == "4K UHD upscaled 3840 × 2160"
    web.app.state.db.set_setting("ui.last_generation", {
        "provider": "openai", "model": "gpt-image-2", "channel": "official", "aspect": "16:9", "tier": "4K UHD",
        "count": "1"})
    page = web.client.get("/projects/Film/generate").text
    assert checked(page, "model") == "gpt-image-2"
    assert "upscaled" not in page


def test_the_size_list_names_a_crop(with_kie):
    def labels(**values: str) -> dict[str, str]:
        return tier_labels(model_fields(with_kie, tier="Full HD", **values))

    flux = {"provider": "bfl", "model": "flux-2-pro", "service": "kie", "service_for": "flux"}
    assert labels(**flux, aspect="21:9")["Full HD"] == "Full HD cropped from 16:9 2560 × 1080"
    assert labels(**flux, aspect="16:9")["Full HD"] == "Full HD 1920 × 1080"
    qwen = labels(provider="alibaba", model="qwen-image-2", aspect="21:9")
    assert "cropped from 16:9 without a reference" in qwen["Full HD"]
    assert "cropped" not in str(labels(provider="alibaba", model="qwen-image-2", aspect="16:9"))


def test_nb3_count_two_sends_two_tasks(web):
    job = wait_final(web.app, generate(web, provider="google", model="nano-banana-3", channel="standard",
                                       thinking_level="high", count="2"))
    assert job["status"] == "completed"
    assert job["model_id"] == "nano-banana-3"
    assert len(web.reapi.submits) == 2
    for payload in web.reapi.submits:
        assert (payload["aspect_ratio"], payload["resolution"], payload["thinking_level"],
                payload["output_format"]) == ("16:9", "2k", "high", "png")
    assert len(job["results"]) == 2


def test_the_price_of_gpt25_standard_counts_the_images(web):
    values = form(model="gpt-image-2.5:flare", count="4")
    values.pop("complexity")
    page = web.client.post("/projects/Film/estimate", data=values).text
    assert "≈ $0.040" in page and 'name="estimated_cost" value="40000"' in page
    [(model, payload)] = web.mcp.estimates
    assert (model, payload["n"]) == ("gpt-image-2.5-flare", 1)


def test_estimate_asks_once_for_equal_tasks(web):
    text = web.client.post("/projects/Film/estimate", data=form(provider="google", model="nano-banana-3", count="10")).text
    assert len(web.mcp.estimates) == 1
    assert "$0.100" in text  # 10 × 10 credits


def test_estimate_covers_every_google_task(web):
    response = web.client.post("/projects/Film/estimate", data=form(provider="google", model="nano-banana-2.1",
                                                                    channel="standard", count="3"))
    assert [model for model, _ in web.mcp.estimates] == ["nano-banana-2.1"]
    assert "$0.030" in response.text


@pytest.mark.parametrize("lang,label", [("de", "hochgerechnet"), ("tr", "büyütülmüş")])
def test_upscaled_label_translated(web, lang, label):
    web.client.post("/language", data={"lang": lang})
    assert label in model_fields(web, provider="google", model="nano-banana-2-lite", aspect="16:9")


# --- ByteDance Seedream, MiniMax H3 -------------------------------------------------------

SEEDREAM_MODELS = ["doubao-seedream-5-5", "doubao-seedream-5-0-pro", "doubao-seedream-5-0-flash",
                   "doubao-seedream-5-0-lite"]


def test_bytedance_offers_four_models(web):
    page = model_fields(web, provider="bytedance", model="", channel="")
    assert radio_values(page, "model") == SEEDREAM_MODELS
    assert ">Seedream 5.0 Flash<" in page
    assert 'type="radio" name="channel"' not in page
    assert '<input type="hidden" name="channel" value="standard">' in page
    assert "up to 10 references" in page
    lite = model_fields(web, provider="bytedance", model="doubao-seedream-5-0-lite", channel="")
    assert 'data-max-references="14"' in lite and 'data-max-prompt="4000"' in lite


def test_minimax_offers_two_models(web):
    page = model_fields(web, provider="minimax", model="", channel="")
    assert radio_values(page, "model") == ["minimax-h3-image", "minimax-h3-image:highspeed"]
    assert ">MiniMax H3 Highspeed<" in page
    assert 'type="radio" name="channel"' not in page
    assert "up to 16 references" in page


@pytest.mark.parametrize("model", ["doubao-seedream-5-0-pro", "doubao-seedream-5-0-flash"])
def test_pro_and_flash_mark_4k_uhd(web, model):
    page = model_fields(web, provider="bytedance", model=model, channel="", aspect="16:9", tier="QHD")
    assert tier_labels(page)["QHD"] == "QHD 2560 × 1440"
    assert tier_labels(page)["4K UHD"] == "4K UHD upscaled 3840 × 2160"
    assert page.count("upscaled") == 1


@pytest.mark.parametrize("provider,model", [
    ("bytedance", "doubao-seedream-5-5"), ("bytedance", "doubao-seedream-5-0-lite"),
    ("minimax", "minimax-h3-image"), ("minimax", "minimax-h3-image:highspeed")])
def test_other_new_models_mark_nothing(web, provider, model):
    page = model_fields(web, provider=provider, model=model, channel="", aspect="16:9", tier="4K UHD")
    assert checked(page, "model") == model
    assert tier_labels(page)["4K UHD"] == "4K UHD 3840 × 2160"
    assert "upscaled" not in page


def test_minimax_shows_prompt_enhancement_on(web):
    page = model_fields(web, provider="minimax", model="minimax-h3-image", channel="")
    assert radio_values(page, "prompt_enhancement") == ["on", "off"]
    assert checked(page, "prompt_enhancement") == "on"
    assert "Prompt enhancement" in page
    assert 'name="prompt_enhancement"' not in model_fields(web, provider="bytedance", model="doubao-seedream-5-5")


@pytest.mark.parametrize("lang,label", [("de", "Prompt-Verbesserung"), ("tr", "Prompt iyileştirme")])
def test_prompt_enhancement_label_translated(web, lang, label):
    web.client.post("/language", data={"lang": lang})
    assert label in model_fields(web, provider="minimax", model="minimax-h3-image")


def test_minimax_three_images_one_task(web):
    web.client.post("/projects/Film/estimate", data=form(provider="minimax", model="minimax-h3-image",
                                                         channel="standard", count="3", prompt_enhancement="off"))
    [(model, payload)] = web.mcp.estimates
    assert model == "minimax-h3-image"
    assert payload["n"] == 3 and payload["disable_prompt_enhanced"] is True


def test_seedream_price_covers_three_tasks(web):
    response = web.client.post("/projects/Film/estimate", data=form(provider="bytedance",
                                                                    model="doubao-seedream-5-0-flash",
                                                                    channel="standard", count="3"))
    assert [model for model, _ in web.mcp.estimates] == ["doubao-seedream-5-0-flash"]
    assert "$0.030" in response.text


def test_foreign_setting_ignored_after_switch(web):
    response = web.client.post("/projects/Film/estimate", data=form(provider="bytedance", model="doubao-seedream-5-5",
                                                                    channel="standard", prompt_enhancement="off"))
    assert response.status_code == 200
    [(model, payload)] = web.mcp.estimates
    assert model == "doubao-seedream-5-5"
    assert "disable_prompt_enhanced" not in payload
    assert "Price unknown" not in response.text


@pytest.mark.parametrize("lang,hint", [
    ("en", "“off” keeps your prompt word for word; only without reference images."),
    ("de", "„off“ übernimmt den Prompt wörtlich; nur ohne Referenzbilder."),
    ("tr", "“off” prompt'u aynen kullanır; yalnızca referans görsel olmadan.")])
def test_prompt_enhancement_hint_shown(web, lang, hint):
    web.client.post("/language", data={"lang": lang})
    assert hint in unescape(model_fields(web, provider="minimax", model="minimax-h3-image"))
    assert hint not in model_fields(web, provider="bytedance", model="doubao-seedream-5-5")


def test_minimax_enhancement_off_with_references_refused(web):
    web.client.post("/language", data={"lang": "de"})
    response = web.client.post("/projects/Film/generate", data=form(
        provider="minimax", model="minimax-h3-image", channel="standard", prompt_enhancement="off",
        references=["References/sheet.png"]))
    assert response.status_code == 400
    assert "nur ohne Referenzbilder ausschalten" in response.text
    assert web.reapi.submits == []


def test_minimax_enhancement_off_with_references_has_no_price(web):
    response = web.client.post("/projects/Film/estimate", data=form(
        provider="minimax", model="minimax-h3-image", channel="standard", prompt_enhancement="off",
        references=["References/sheet.png"]))
    assert "Price unknown" in response.text
    assert web.mcp.estimates == []


def test_alibaba_prompt_enhancement_off_does_not_reach_minimax(web):
    # The model switch sends the old model's setting values along; MiniMax refuses "off" with references.
    qwen = model_fields(web, provider="alibaba", model="qwen-image-3.0", channel="")
    assert checked(qwen, "prompt_extend") == "off"
    assert "Prompt enhancement" in qwen
    minimax = model_fields(web, provider="minimax", model="minimax-h3-image", channel="", prompt_extend="off")
    assert checked(minimax, "prompt_enhancement") == "on"
    response = web.client.post("/projects/Film/estimate", data=form(
        provider="minimax", model="minimax-h3-image", channel="standard", prompt_extend="off",
        references=["References/sheet.png"]))
    assert "Price unknown" not in response.text
    [(_, payload)] = web.mcp.estimates
    assert payload["disable_prompt_enhanced"] is False


def test_minimax_job_sends_one_task(web):
    web.reapi.states = [TaskState("completed", [f"{CDN}/0.png", f"{CDN}/1.png"], 10)]
    job = wait_final(web.app, generate(web, provider="minimax", model="minimax-h3-image:highspeed",
                                       channel="standard", count="2", prompt_enhancement="on"))
    assert job["status"] == "completed"
    assert job["model_id"] == "minimax-h3-image-highspeed"
    [payload] = web.reapi.submits
    assert payload["n"] == 2 and payload["disable_prompt_enhanced"] is False


@pytest.mark.parametrize("lang,text", [("en", "1 of 3 images failed"), ("de", "1 von 3 Bildern fehlgeschlagen"),
                                       ("tr", "3 görselden 1 tanesi başarısız oldu")])
def test_partly_failed_job_translated(web, lang, text):
    blocked = ServiceError(200, 80006, "content blocked", "req_7")
    web.reapi.states = [TaskState("completed", [f"{CDN}/0.png"], 10), TaskState("failed", [], 0, blocked),
                        TaskState("completed", [f"{CDN}/2.png"], 10)]
    job_id = generate(web, provider="openai", model="gpt-image-2", channel="standard", count="3")
    assert wait_final(web.app, job_id)["status"] == "completed"
    web.client.post("/language", data={"lang": lang})
    page = web.client.get(f"/jobs/{job_id}").text
    assert text in page
    assert "80006" in page and "content blocked" in page and "req_7" in page
    if lang != "en":
        assert "images failed" not in page


def test_library_and_model_fields_ignore_numbers_too_long_or_not_decimal(web):
    long = "9" * 5000
    html = library_part(web, page=long, size=long)
    assert library_paths(html) == ["References/sheet.png"]
    for count in (long, "\u00b2"):
        assert web.client.get("/projects/Film/model-fields", params={"count": count}).status_code == 200


def test_library_stores_sort_and_size_only_when_they_change(web, monkeypatch):
    writes = []
    original = web.app.state.db.set_setting
    monkeypatch.setattr(web.app.state.db, "set_setting", lambda key, value: writes.append(key) or original(key, value))
    for _ in range(3):
        library_part(web, sort="name", size="25")
    assert sorted(writes) == ["ui.library_sort", "ui.page_size"]


def test_generate_page_has_a_handle_for_the_library_width(web):
    page = web.client.get("/projects/Film/generate").text
    main = page[page.index('<div id="generate-main">'):page.index('<aside class="library')]
    assert re.search(r'<div class="split-handle" role="separator" aria-orientation="vertical" tabindex="0" '
                     r'aria-label="Divider between Prompt and Library" title="Drag to change the width\. Double-click: default width\."'
                     r' aria-valuemin="0" aria-valuemax="100"></div>', main)


def test_generate_ignores_an_estimate_that_is_not_a_number(web):
    for estimate in ("\u00b2", "9" * 5000):
        job = wait_final(web.app, generate(web, estimated_cost=estimate))
        assert job["estimated_cost"] is None


# --- roles and the texts before and after the prompt ---------------------------------------


def add_images(web, *names: str) -> list[str]:
    for name in names:
        (web.project / "References" / name).write_bytes(png_bytes())
    return [f"References/{name}" for name in names]


def refusal(web, **overrides) -> str:
    """The page after a refused form; nothing is stored or sent."""
    before = job_rows(web.app)
    response = web.client.post("/projects/Film/generate", data=form(**overrides), follow_redirects=False)
    assert response.status_code == 400, response.status_code
    assert job_rows(web.app) == before and web.reapi.submits == []
    return main_part(response.text)


def texts(page: str, name: str) -> list[str]:
    """The contents of the text fields with this name, without the one in the template for new tiles."""
    shown = re.sub(r"<template.*?</template>", "", page, flags=re.S)
    found = re.findall(rf'<textarea[^>]*\bname="{name}"[^>]*>(.*?)</textarea>', shown, re.S)
    return [unescape(text.removeprefix("\n")) for text in found]  # as the browser does


def hidden(page: str, name: str) -> list[str]:
    shown = re.sub(r"<template.*?</template>", "", page, flags=re.S)
    return re.findall(rf'<input type="hidden" name="{name}" value="([^"]*)">', shown)


def remembered(web) -> dict[str, str]:
    return roles_of(web.app.state.db, "Film")


def test_form_of_015_sends_the_typed_text(web):
    typed = "  A boat\n\n\n\tat night \n"
    job = wait_final(web.app, generate(web, prompt=typed, references=["References/sheet.png"]))
    assert web.reapi.submits[0]["prompt"] == job["prompt"] == job["typed_prompt"] == typed
    assert (job["prompt_before"], job["prompt_after"], job["roles"], job["send_roles"]) == ("", "", [""], True)
    assert remembered(web) == {}


def test_roles_and_texts_are_sent_around_the_prompt(web):
    refs = add_images(web, "a.png", "b.png", "c.png")
    job = wait_final(web.app, generate(
        web, prompt=" A boat\r\nat night ", references=refs, roles=["red boat,\r\nshape", "", "light only"],
        roles_cleared=["", "", ""], prompt_before="Film still.\r\n", prompt_after=" No text."))
    assert web.reapi.submits[0]["prompt"] == job["prompt"] == (
        "Image 1: red boat, shape\nImage 3: light only\n\nFilm still.\n\n A boat\nat night \n\nNo text.")
    assert (job["typed_prompt"], job["prompt_before"], job["prompt_after"], job["roles"]) == (
        " A boat\nat night ", "Film still.", "No text.", ["red boat, shape", "", "light only"])
    last = web.app.state.db.get_setting("ui.last_generation")
    assert set(last) == set(generate_module.DEFAULTS) | set(job["options"])


def test_empty_prompt_with_a_text_before_is_refused(web):
    page = refusal(web, prompt=" \r\n", prompt_before="Film still.", references=["References/sheet.png"],
                   roles=["red boat"])
    assert "The prompt is empty" in page


def test_limit_counts_the_whole_sent_text(web):
    model = {"provider": "alibaba", "model": "qwen-image-2", "references": ["References/sheet.png"]}
    page = refusal(web, **model, prompt="a" * 790, roles=["red boat"])  # "Image 1: red boat" and a blank line: 19
    assert "has 809 characters, 19 of them from roles and preset. This model takes 800 at most." in page
    assert "The prompt is longer than 800 characters." in refusal(web, **model, prompt="a" * 801, roles=[""])
    job = wait_final(web.app, generate(web, **model, prompt="a" * 781, roles=["red boat"]))
    assert len(job["prompt"]) == 800


@pytest.mark.parametrize("overrides, error", [
    ({"roles": ["r" * 301]}, "A role may have at most 300 characters."),
    ({"roles": ["r" * 301], "send_roles": "0"}, "A role may have at most 300 characters."),
    ({"prompt_before": "t" * 4001}, "A text may have at most 4000 characters."),
    ({"prompt_after": "t" * 4001}, "A text may have at most 4000 characters."),
])
def test_role_and_text_have_a_limit(web, overrides, error):
    assert error in refusal(web, references=["References/sheet.png"], **overrides)


def test_limits_count_the_cleaned_text(web):
    job = wait_final(web.app, generate(web, references=["References/sheet.png"], roles=["🎬" * 300 + "\r\n"],
                                       prompt_after="t" * 4000 + "\r\n"))
    assert (len(job["roles"][0]), len(job["prompt_after"])) == (300, 4000)


@pytest.mark.parametrize("fields", [{"roles": ["a", "b"]}, {"roles": ["a", "b", "c", "d"]}, {"roles_cleared": ["1"]}])
def test_roles_have_to_fit_the_references(web, fields):
    refs = add_images(web, "a.png", "b.png", "c.png")
    page = refusal(web, references=refs, **fields)
    assert "The form is incomplete" in page and texts(page, "roles") == ["", "", ""]


def test_same_token_with_another_role_is_refused(web):
    fields = {"references": ["References/sheet.png"], "prompt_after": "No text."}
    first = generate(web, **fields, roles=["red boat"])
    assert generate(web, **fields, roles=[" red  boat "]) == first  # the same text
    response = web.client.post("/projects/Film/generate", data=form(**fields, roles=["blue boat"]))
    assert response.status_code == 409 and job_rows(web.app) == 1
    page = main_part(response.text)
    assert texts(page, "roles") == ["blue boat"] and texts(page, "prompt_after") == ["No text."]
    wait_final(web.app, first)


def test_switched_off_roles_are_kept_but_not_sent(web):
    job = wait_final(web.app, generate(web, references=["References/sheet.png"], roles=["red boat"], send_roles="0"))
    assert job["prompt"] == job["typed_prompt"] == "F1 at the harbour"
    assert (job["roles"], job["send_roles"]) == (["red boat"], False)
    page = web.client.get(f"/projects/Film/generate?from={job['id']}").text
    assert texts(page, "roles") == ["red boat"] and hidden(page, "send_roles") == ["0"]


def test_omitted_text_is_not_sent_and_stays_in_the_form(web):
    fields = {"prompt_before": "Film still.", "omit_before": "1", "prompt_after": "No text."}
    page = refusal(web, **fields, count="11")
    assert texts(page, "prompt_before") == ["Film still."] and hidden(page, "omit_before") == ["1"]
    assert texts(page, "prompt_after") == ["No text."] and hidden(page, "omit_after") == [""]
    job = wait_final(web.app, generate(web, **fields))
    assert (job["prompt"], job["prompt_before"]) == ("F1 at the harbour\n\nNo text.", "")


def test_refusal_shows_roles_switch_and_preset_service_again(web):
    refs = add_images(web, "a.png", "b.png")
    page = refusal(web, prompt=" ", references=refs, roles=["<b>red</b>", ""], roles_cleared=["", "1"], send_roles="0",
                   fixed_service="gpt-image:reapi")
    assert texts(page, "roles") == ["<b>red</b>", ""] and hidden(page, "roles_cleared") == ["", "1"]
    assert hidden(page, "send_roles") == ["0"] and hidden(page, "fixed_service") == ["gpt-image:reapi"]
    assert "<b>red</b>" not in page


def test_price_does_not_read_the_texts(web):
    page = web.client.post("/projects/Film/estimate", data=form(
        provider="alibaba", model="qwen-image-2", prompt="a" * 801, references=["References/sheet.png"],
        roles=["a", "b"], prompt_before="t" * 5000)).text
    assert "$0.010" in page
    [(_, payload)] = web.mcp.estimates
    assert payload["prompt"] == "-"


def test_from_job_restores_the_parts_as_sent(web):
    job_id = generate(web, prompt="A boat ", references=["References/sheet.png"], roles=["red boat"],
                      prompt_before="Film still.", prompt_after="No text.", omit_after="1")
    wait_final(web.app, job_id)
    page = web.client.get(f"/projects/Film/generate?from={job_id}").text
    assert texts(page, "prompt") == ["A boat "] and texts(page, "roles") == ["red boat"]
    assert texts(page, "prompt_before") == ["Film still."] and texts(page, "prompt_after") == [""]
    assert hidden(page, "send_roles") == ["1"] and hidden(page, "roles_cleared") == [""]
    assert (hidden(page, "service_for"), hidden(page, "service_from")) == (["gpt-image"], ["job"])


def test_from_job_of_015(web):
    job_id = make_job(web, prompt="Image 1: a boat", references=["References/sheet.png"])
    with web.app.state.db.connect() as conn:
        row = conn.execute("SELECT typed_prompt, prompt_before, prompt_after, roles_json FROM jobs").fetchone()
    assert tuple(row) == (None, None, None, None)
    page = web.client.get(f"/projects/Film/generate?from={job_id}").text
    assert texts(page, "prompt") == ["Image 1: a boat"] and texts(page, "roles") == [""]
    assert texts(page, "prompt_before") == [""] and hidden(page, "send_roles") == ["1"]


@pytest.mark.parametrize("roles, notice", [
    (["one", "two", "three"], "References/b.png. Their roles are left out too."),
    (["one", "", "three"], "References/b.png</p>")])
def test_from_job_keeps_each_role_at_its_image(web, roles, notice):
    refs = add_images(web, "a.png", "b.png", "c.png")
    job_id = generate(web, references=refs, roles=roles)
    wait_final(web.app, job_id)
    (web.project / "References" / "b.png").unlink()
    page = web.client.get(f"/projects/Film/generate?from={job_id}").text
    assert hidden(page, "references") == [refs[0], refs[2]] and texts(page, "roles") == ["one", "three"]
    assert notice in page


def test_sent_roles_are_remembered(web):
    a, b = add_images(web, "a.png", "b.png")
    first = generate(web, references=[a, b], roles=["red  boat", ""], roles_cleared=["", ""])
    assert remembered(web) == {a: "red boat"}
    generate(web, client_token="tok-2", references=[a, b], roles=["blue boat", "light"], roles_cleared=["", ""])
    assert generate(web, references=[a, b], roles=["red boat", ""], roles_cleared=["", ""]) == first  # sent again
    assert remembered(web) == {a: "blue boat", b: "light"}
    generate(web, client_token="tok-3", references=[a, b], roles=["", ""], roles_cleared=["1", ""])
    assert remembered(web) == {b: "light"}


@pytest.mark.parametrize("overrides", [{"send_roles": "0"}, {"prompt": " "}, {"roles": [], "roles_cleared": []}])
def test_roles_that_were_not_sent_change_nothing(web, overrides):
    fields = {"references": ["References/sheet.png"], "roles": [""], "roles_cleared": ["1"]}
    remember_roles(web.app.state.db, "Film", {"References/sheet.png": "red boat"}, [])
    web.client.post("/projects/Film/generate", data=form(**fields | overrides))
    assert remembered(web) == {"References/sheet.png": "red boat"}


# --- which service the form shows ------------------------------------------------------------


@pytest.fixture
def with_kie(web):
    web.app.state.jobs.clients["kie"] = FakeClient(states=[TaskState("completed", [f"{CDN}/0.png"], 4)])
    return web


def shown_service(page: str) -> tuple[str, str, str]:
    return checked(page, "service"), hidden(page, "service_for")[0], hidden(page, "service_from")[0]


@pytest.mark.parametrize("fields, shown", [
    ({}, ("reapi", "", "")),
    ({"fixed_service": "nano-banana:kie"}, ("kie", "", "")),
    ({"fixed_service": "nano-banana:kie", "service": "reapi", "service_for": "nano-banana", "service_from": "hand"},
     ("reapi", "nano-banana", "hand")),
    ({"service": "kie", "service_for": "nano-banana", "service_from": "job"}, ("kie", "nano-banana", "job")),
    ({"service": "kie", "service_for": "nano-banana"}, ("kie", "nano-banana", "hand")),  # a page without service_from
    ({"service": "kie", "service_for": "gpt-image", "service_from": "job"}, ("reapi", "", "")),
    ({"fixed_service": "gpt-image:kie"}, ("reapi", "", "")),
    ({"fixed_service": "nano-banana:gone"}, ("reapi", "", "")),
])
def test_service_by_hand_goes_before_preset_and_settings(with_kie, fields, shown):
    page = model_fields(with_kie, provider="google", model="nano-banana-3", **fields)
    assert shown_service(page) == shown
    assert hidden(page, "fixed_service") == [fields.get("fixed_service", "")]
    assert 'data-first-channel="standard"' in page


def test_fixed_service_without_a_key_is_replaced(web):
    page = model_fields(web, provider="google", model="nano-banana-3", fixed_service="nano-banana:kie")
    assert shown_service(page) == ("reapi", "", "") and hidden(page, "fixed_service") == ["nano-banana:kie"]


def test_refusal_shows_the_service_that_was_sent(with_kie):
    save_choice(with_kie.app.state.db, {"gpt-image": "kie"})
    assert shown_service(refusal(with_kie, count="11")) == ("reapi", "", "")
    set_active(with_kie.app.state.db, "reapi", False)
    response = with_kie.client.post("/projects/Film/generate", data=form())
    assert response.status_code == 409 and shown_service(response.text) == ("kie", "", "")


@pytest.mark.parametrize("kind", ["image", "video"])
def test_values_of_the_other_service_leave_the_price_alone(web, kind):
    """generate.js adds the values of a preset that the shown service lacks, for the price at the other one."""
    app = web.app
    seen = 0
    for provider in providers_of(kind):
        for model in provider.models:
            services = services_with(model.family, model.variant)
            for service, other in [(a, b) for a in services for b in services if a != b]:
                caps = resolve_choice(provider.key, model.key, "", service, kind).capabilities
                single = [name for name, choices in (("channel", get_adapter(model.family, service).channels),
                                                     ("inputs", getattr(caps, "inputs", ()))) if len(choices) == 1]
                for channel in get_adapter(model.family, other).channels:
                    away = resolve_choice(provider.key, model.key, channel, other, kind).capabilities
                    preset = {setting.name: setting.values[-1] for setting in away.settings} | {"channel": channel}
                    for inputs in getattr(away, "inputs", ("",)):
                        form = {"kind": kind, "provider": provider.key, "model": model.key, "inputs": inputs}
                        for images in range(3):
                            shown = generate_module.defaults_of(kind) | form
                            context = generate_module.model_fields_context(app, shown, images, service)
                            if images > context["max_references"]:
                                break
                            extra = {key: value for key, value in (preset | {"inputs": inputs}).items()
                                     if key not in shown or key in single}
                            references = [f"References/{number}.png" for number in range(images)]
                            sent, priced = (generate_module.estimate_payloads(app, "Film", values, references, service)
                                            for values in (shown, shown | extra))
                            assert priced == sent, (model.key, service, channel, inputs, images)
                            seen += 1
    assert seen > 20
