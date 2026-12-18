import io
import json
import re
import threading
import time
import uuid
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote

import pytest
from PIL import Image
from pydantic import SecretStr

from visuai_atelier import __version__
from visuai_atelier.jobs import FINAL, JobRequest
from visuai_atelier.main import create_app
from visuai_atelier.models.catalog import model_key_for
from visuai_atelier.projects import create_project
from visuai_atelier.reapi.client import ReapiError, TaskState
from visuai_atelier.reapi.mcp import McpError
from visuai_atelier.web import generate as generate_module

from .conftest import make_settings, signed_in
from .fake_models import use_small_model
from .test_jobs import CDN, FakeClient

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
    settings = make_settings(tmp_path, reapi_api_key=SecretStr("sk-test"))
    project = create_project(settings, "Film")
    (project / "References" / "sheet.png").write_bytes(png_bytes())
    reapi = FakeClient(states=[TaskState("completed", [f"{CDN}/0.png"], 10)])
    mcp = FakeMcp()
    app = create_app(settings, clock, reapi_client=reapi, mcp=mcp)
    with signed_in(app) as client:
        client.post("/projects/Film/select")
        yield SimpleNamespace(client=client, app=app, settings=settings, project=project, reapi=reapi, mcp=mcp,
                              clock=clock)


def form(**overrides) -> dict:
    values = {
        "client_token": "tok-1",
        "provider": "openai",
        "model": "gpt-image-2.6:sunburst",
        "channel": "standard",
        "aspect": "16:9",
        "tier": "Full HD",
        "quality": "max",
        "complexity": "high",
        "count": "1",
        "prompt": "F1 at the harbour",
        "estimated_credits": "10",
    }
    values.update(overrides)
    return values


def wait_final(app, job_id: str) -> dict:
    for _ in range(200):
        job = app.state.jobs.get_job(job_id)
        if job["status"] in FINAL:
            return job
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} did not finish")


def generate(web, **overrides) -> str:
    response = web.client.post("/projects/Film/generate", data=form(**overrides), follow_redirects=False)
    assert response.status_code == 303, response.text
    return response.headers["location"].rsplit("/", 1)[-1]


# --- generate page and jobs -------------------------------------------------------------


def test_generate_page_has_library_context(web):
    page = web.client.get("/projects/Film/generate").text
    assert 'data-library-path="References/sheet.png"' in page


def test_generate_page_has_form_and_token(web):
    response = web.client.get("/projects/Film/generate")
    assert response.status_code == 200
    assert re.search(r'name="client_token" value="[0-9a-f]{32}"', response.text)
    assert 'hx-disabled-elt=' in response.text
    assert "/static/htmx.min.js" in response.text
    assert 'value="References/sheet.png"' in response.text


def test_generate_form_attributes_not_inherited(web):
    # Without this the price request inherits the form's hx-target/hx-select and replaces the page.
    form_tag = re.search(r"<form class=\"generate\"[^>]*>", web.client.get("/projects/Film/generate").text)[0]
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
    assert "Queued" in line and "4 min ago" in line
    assert 'hx-trigger="every 2s"' in line and 'hx-swap="outerHTML"' in line
    assert 'hx-get="/projects/Film/last-job"' in line


def test_last_job_line_finished_stops_polling_and_counts_inbox(web):
    job_id = json.loads(htmx_submit(web).headers["HX-Trigger"])["job-started"]["id"]
    wait_final(web.app, job_id)
    line = web.client.get("/projects/Film/last-job").text
    assert "Done" in line and "every 2s" not in line
    assert "1 in the inbox" in line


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
    assert re.search(r'<option value="gpt-image-2.6:sunburst" selected', page)
    assert re.search(r'<option value="1:1" selected', page)
    assert re.search(r'<option value="2K"[^>]* selected', page)
    assert 'name="count" value="2"' in page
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
    assert re.search(r'<option value="gpt-image-2.6:sunburst" selected', page.text)


def test_from_job_of_another_project_is_404(web):
    create_project(web.settings, "Other")
    job_id = web.app.state.jobs.create_job(JobRequest(**{**make_job_kwargs(), "project": "Other"}), "tok-other")
    assert web.client.get(f"/projects/Film/generate?from={job_id}").status_code == 404


def test_from_unknown_job_is_404(web):
    assert web.client.get("/projects/Film/generate?from=nope").status_code == 404


def test_price_line_shows_size(web):
    text = web.client.post("/projects/Film/estimate", data=form(count="2")).text
    assert "≈ 10 credits" in text and "$0.010" in text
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
    assert job["estimated_credits"] == 10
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
    assert re.search(r'<option value="gpt-image-2.6:flare" selected', page)
    assert re.search(r'<option value="adobe" selected', page)
    assert re.search(r'<option value="9:16" selected', page)
    assert re.search(r'<option value="QHD" selected', page)
    assert 'name="count" value="2"' in page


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
        web.app.state.jobs.client = None
        return build(*args)

    monkeypatch.setattr(generate_module, "job_request", remove_key_then_build)
    response = web.client.post("/projects/Film/generate", data=form(), follow_redirects=False)
    assert response.status_code == 503
    assert job_rows(web.app) == 0


def test_job_is_created_under_the_reapi_lock(web, monkeypatch):
    jobs = web.app.state.jobs
    create = jobs.create_job
    free = []

    def probe():
        acquired = web.app.state.reapi_lock.acquire(blocking=False)
        free.append(acquired)
        if acquired:
            web.app.state.reapi_lock.release()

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


def test_sizes_endpoint(web):
    response = web.client.get("/sizes", params={"aspect": "9:16"})
    assert response.status_code == 200
    assert re.findall(r'<option value="([^"]+)"', response.text) == ["HD", "Full HD", "QHD"]
    assert "1080×1920" in response.text
    assert web.client.get("/sizes", params={"aspect": "7:5"}).status_code == 400


# --- price --------------------------------------------------------------------------------


def test_estimate_shows_price(web):
    response = web.client.post("/projects/Film/estimate", data=form())
    assert response.status_code == 200
    assert "10" in response.text and "$0.010" in response.text
    assert 'name="estimated_credits" value="10"' in response.text
    [(model, payload)] = web.mcp.estimates
    assert model == "gpt-image-2.6-sunburst"
    assert "model" not in payload
    assert payload["size"] == "1920x1088" and payload["n"] == 1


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
    assert 'name="estimated_credits" value=""' in response.text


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


def test_json_upload_error_is_translated(web):
    web.client.post("/language", data={"lang": "de"})
    files = [("files", ("evil.png", b"<script>", "image/png"))]
    error = web.client.post("/projects/Film/references", files=files, headers=JSON).json()["error"]
    assert "evil.png ist kein PNG-, JPEG- oder WebP-Bild" in error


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


@pytest.mark.parametrize("name,expected", [("../../evil.png", "evil.png"), ("CON.png", "reference.png"), ("_x.png", "reference.png")])
def test_upload_sanitizes_names(web, name, expected):
    web.client.post("/projects/Film/references", files=[("files", (name, png_bytes(), "image/png"))])
    assert (web.project / "References" / expected).is_file()
    assert not (web.settings.base_dir / "evil.png").exists()


# --- job status ---------------------------------------------------------------------------


def test_status_shows_error_with_request_id(web):
    web.reapi.submit_error = ReapiError(400, 20003, "Invalid parameter value: size", "req_77")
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
    (web.project / "Images" / "F1_v1.png").write_bytes(png_bytes())
    web.app.state.db.set_setting("ui.last_asset_id", "F1")
    page = web.client.get("/projects/Film/inbox").text
    assert 'name="asset_id" value="F1"' in page
    assert 'name="filename" value="F1_v2.png"' in page


def test_suggest_endpoint(web):
    (web.project / "Images" / "F1-K1_v1.png").write_bytes(png_bytes())
    response = web.client.get("/projects/Film/suggest", params={"asset_id": "F1-K1", "target": "Images"})
    assert 'value="F1-K1_v2.png"' in response.text
    bad = web.client.get("/projects/Film/suggest", params={"asset_id": "a/b", "target": "Images"})
    assert bad.status_code == 200 and 'value=""' in bad.text


def test_save_route_moves_file(web):
    result = completed_result(web)
    response = web.client.post(f"/results/{result['id']}/save",
                               data={"asset_id": "F1", "target": "Images", "filename": "F1_v1.png"}, follow_redirects=False)
    assert response.status_code == 303
    assert (web.project / "Images" / "F1_v1.png").is_file()
    assert web.app.state.db.get_setting("ui.last_asset_id") == "F1"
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
    image_part = html[html.index('<div class="tile-image">'):html.index('<div class="details">')]
    assert f'<a class="icon" href="/files/Film/{quote(result["inbox_path"])}?download=1" download title="Download"' in image_part


@pytest.mark.parametrize("lang,label", [("de", "Herunterladen"), ("tr", "İndir")])
def test_download_label_translated(web, lang, label):
    completed_result(web)
    web.client.post("/language", data={"lang": lang})
    assert f'download title="{label}" aria-label="{label}: ' in web.client.get("/projects/Film/inbox").text


def test_job_status_page_hides_moved_results(web):
    result = completed_result(web)
    web.client.post(f"/results/{result['id']}/save", data={"asset_id": "F1", "target": "Images", "filename": "F1_v1.png"})
    create_project(web.settings, "Other")
    assert "Images/F1_v1.png" in web.client.get(f"/jobs/{result['job_id']}/status").text
    response = web.client.post("/projects/Film/gallery/move", follow_redirects=False, data={
        "path": "Images", "names": ["F1_v1.png"], "target_project": "Other", "target_path": "Images"})
    assert response.status_code == 303
    assert "F1_v1.png" not in web.client.get(f"/jobs/{result['job_id']}/status").text
    assert (web.settings.base_dir / "Other" / "Images" / "F1_v1.png").is_file()


def test_job_status_page_hides_deleted_results(web):
    result = completed_result(web)
    web.client.post(f"/results/{result['id']}/save", data={"asset_id": "F1", "target": "Images", "filename": "F1_v1.png"})
    response = web.client.post("/projects/Film/gallery/delete", follow_redirects=False,
                               data={"path": "Images", "names": ["F1_v1.png"]})
    assert response.status_code == 303
    assert "F1_v1.png" not in web.client.get(f"/jobs/{result['job_id']}/status").text


def test_job_status_page_shows_result_again_after_moving_back(web):
    result = completed_result(web)
    web.client.post(f"/results/{result['id']}/save", data={"asset_id": "F1", "target": "Images", "filename": "F1_v1.png"})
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
                               data={"asset_id": "F1", "target": "Images", "filename": "F1_v1.png"})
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
    response = web.client.post(f"/results/{result['id']}/save", data={"asset_id": "F1", "target": "Images", "filename": "F1_v1.png"})
    assert response.status_code == 409
    assert (web.project / "Images" / "F1_v1.png").read_bytes() == b"keep"


def test_save_route_invalid_target(web):
    result = completed_result(web)
    response = web.client.post(f"/results/{result['id']}/save", data={"asset_id": "F1", "target": "../x", "filename": "F1_v1.png"})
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
        for job_id, model, channel, credits, created in rows:
            conn.execute(
                """INSERT INTO jobs (id, client_token, project, family, variant, model_id, channel, prompt, references_json,
                       options_json, aspect, tier, target_width, target_height, count, status, credits, created_at)
                   VALUES (?, ?, 'Film', 'gpt-image-2.6', 'sunburst', ?, ?, 'p', '[]', '{}', '16:9', 'Full HD', 1920, 1080, 1,
                       'completed', ?, ?)""",
                (job_id, job_id, model, channel, credits, created),
            )
    page = web.client.get("/projects/Film/costs").text
    rows_html = re.findall(r"<tr class=\"cost\">(.*?)</tr>", page, re.S)
    flat = [re.sub(r"<[^>]+>", "|", row) for row in rows_html]
    assert any("2026-12" in r and "gpt-image-2.6-sunburst" in r and "|30|" in r for r in flat)
    assert any("2026-12" in r and "gpt-image-2.6-flare-adobe" in r and "|35|" in r for r in flat)
    assert any("2026-11" in r and "|10|" in r for r in flat)
    assert "75" in page and "$0.075" in page


def test_balance_shows_credits(web):
    response = web.client.get("/balance")
    assert "19921" in response.text and "$19.92" in response.text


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
        used |= set(re.findall(r"""\bt\(\s*['"]([a-z0-9_.]+)['"]""", template.read_text("utf-8")))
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


def test_webtemp_get_not_affected_by_origin_check(web):
    response = web.client.get("/webtemp/x/y", headers={"Sec-Fetch-Site": "cross-site"})
    assert response.status_code == 404



# --- follow-ups from the review ---------------------------------------------------------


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
    assert "evil.png ist kein PNG-, JPEG- oder WebP-Bild" in web.client.post("/projects/Film/references", files=files).text


def test_upload_too_large_refused_before_reading(tmp_path, clock):
    settings = make_settings(tmp_path, reapi_api_key=SecretStr("sk-test"), upload_max_mb=1)
    create_project(settings, "Film")
    with signed_in(create_app(settings, clock, reapi_client=FakeClient(), mcp=FakeMcp())) as client:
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
    # The aspect select fires the estimate before /sizes has replaced the tier options.
    response = web.client.post("/projects/Film/estimate", data=form(aspect="1:1", tier="Full HD"))
    assert "$0.010" in response.text
    [(model, payload)] = web.mcp.estimates
    assert payload["size"] == "1024x1024"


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
    web.reapi.download_error = ReapiError(0, message="reset")
    job_id = generate(web)
    assert wait_final(web.app, job_id)["status"] == "failed"
    page = web.client.get(f"/jobs/{job_id}").text
    assert f'action="/jobs/{job_id}/recheck"' in page
    web.reapi.download_error = None
    response = web.client.post(f"/jobs/{job_id}/recheck", follow_redirects=False)
    assert response.status_code == 303
    assert wait_final(web.app, job_id)["status"] == "completed"
    assert len(web.reapi.submits) == 1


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
                   options_json, aspect, tier, target_width, target_height, count, status, estimated_credits, created_at)
               VALUES ('u1', 'u1', 'Film', 'gpt-image-2.6', 'sunburst', 'gpt-image-2.6-sunburst', 'standard', 'p', '[]',
                   '{}', '16:9', 'Full HD', 1920, 1080, 1, 'unknown', 10, '2026-12-17T10:00:00+00:00')"""
        )
    page = web.client.get("/projects/Film/costs").text
    assert 'class="unknown-cost"' in page
    assert re.search(r'class="unknown-cost"[^<]*>[^<]*\b1\b', page)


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
    assert "2 of 16" in response.text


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
    assert "0 of 16" in page


def test_odd_reference_paths_round_trip(web):
    odd = "References/F1 face #2 & ü.png"
    (web.project / odd).write_bytes(png_bytes())
    response = web.client.post("/projects/Film/generate", data=form(prompt="   ", references=[odd]))
    assert '<input type="hidden" name="references" value="References/F1 face #2 &amp; ü.png">' in response.text
    job = wait_final(web.app, generate(web, references=[odd]))
    assert job["references"] == [odd]


@pytest.mark.parametrize("lang,expected", [("de", "Bild 1, Bild 2"), ("tr", "görsel 1, görsel 2"),
                                           ("en", "image 1, image 2")])
def test_reference_order_hint_translated(web, lang, expected):
    web.client.post("/language", data={"lang": lang})
    assert expected in web.client.get("/projects/Film/generate").text


def test_generate_page_loads_reference_script_outside_swapped_part(web):
    page = web.client.get("/projects/Film/generate").text
    script = page.index(f'<script src="/static/references.js?v={__version__}" defer></script>')
    main_start = page.index('<div id="generate-main">')
    assert script > main_start and page.count('id="generate-main"') == 1
    # the script sits after the swapped part, so an htmx swap never loads it twice
    assert page.rindex("</form>", 0, page.index("</main>")) < script
    assert re.search(r'<textarea name="prompt"[^>]*data-autogrow', page)
    assert web.client.get("/static/references.js").status_code == 200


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


# --- model choice: provider → model → channel ---------------------------------------------


def model_fields(web, **params) -> str:
    response = web.client.get("/projects/Film/model-fields", params=params)
    assert response.status_code == 200, response.text
    return response.text


def select_options(page: str, name: str) -> list[str]:
    block = re.search(rf'<select name="{name}"[^>]*>(.*?)</select>', page, re.S)
    assert block, f"no select {name}"
    return re.findall(r'<option value="([^"]*)"', block.group(1))


def selected(page: str, name: str) -> str:
    block = re.search(rf'<select name="{name}"[^>]*>(.*?)</select>', page, re.S)
    match = re.search(r'<option value="([^"]*)" selected', block.group(1))
    return match.group(1) if match else ""


def test_generate_page_offers_provider_model_channel(web):
    page = web.client.get("/projects/Film/generate").text
    assert select_options(page, "provider") == ["openai", "google", "bytedance", "minimax"]
    assert selected(page, "provider") == "openai"
    assert ">OpenAI<" in page
    assert select_options(page, "model") == ["gpt-image-2.6:sunburst", "gpt-image-2.6:flare", "gpt-image-2.5:sunburst",
                                             "gpt-image-2.5:flare", "gpt-image-2"]
    assert ">GPT Image 2.5 Flare<" in page
    assert select_options(page, "channel") == ["standard", "adobe", "official"]
    assert "up to 16 references" in page
    assert 'name="variant"' not in page


def test_model_fields_follow_the_model(web):
    response = web.client.get("/projects/Film/model-fields", params={
        "provider": "openai", "model": "gpt-image-2.5:flare", "channel": "standard", "quality": "max",
        "complexity": "high"})
    assert response.headers["HX-Trigger"] == "model-updated"
    assert selected(response.text, "quality") == "max"
    assert 'name="complexity"' not in response.text
    page = model_fields(web, provider="openai", model="gpt-image-2", channel="standard")
    assert 'name="quality"' not in page
    assert select_options(page, "channel") == ["standard", "adobe", "official", "beta"]
    page = model_fields(web, provider="openai", model="gpt-image-2", channel="adobe", quality="max")
    assert selected(page, "quality") == "high"


def test_model_fields_keep_size_and_count(web):
    page = model_fields(web, provider="openai", model="gpt-image-2", channel="standard", aspect="9:16",
                        tier="QHD", count="3")
    assert selected(page, "aspect") == "9:16"
    assert selected(page, "tier") == "QHD"
    assert 'name="count" value="3"' in page


def test_model_fields_request_carries_no_prompt(web):
    page = web.client.get("/projects/Film/generate").text
    for name in ("provider", "model", "channel"):
        tag = re.search(rf'<select name="{name}"[^>]*>', page).group(0)
        assert 'hx-include="#model-fields"' in tag
        assert 'hx-get="/projects/Film/model-fields"' in tag
    fields = model_fields(web)
    assert fields.lstrip().startswith('<div id="model-fields"')
    assert 'name="prompt"' not in fields


def test_single_channel_model_has_no_channel_select(web, monkeypatch):
    use_small_model(monkeypatch)
    page = model_fields(web, provider="test", model="test-small", channel="adobe")
    assert '<select name="channel"' not in page
    assert '<input type="hidden" name="channel" value="standard">' in page
    assert 'data-max-references="2"' in page
    assert select_options(page, "style") == ["plain", "fancy"]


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
    assert selected(page, "model") == "gpt-image-2.6:sunburst"
    assert selected(page, "channel") == "adobe"
    assert selected(page, "aspect") == "9:16"


def test_generate_remembers_the_model_choice(web):
    wait_final(web.app, generate(web, model="gpt-image-2", channel="official", quality="medium"))
    page = web.client.get("/projects/Film/generate").text
    assert selected(page, "model") == "gpt-image-2"
    assert selected(page, "channel") == "official"
    assert selected(page, "quality") == "medium"


def test_estimate_follows_the_model(web):
    response = web.client.post("/projects/Film/estimate", data=form(model="gpt-image-2", channel="standard",
                                                                    count="2"))
    assert [model for model, _ in web.mcp.estimates] == ["gpt-image-2", "gpt-image-2"]
    assert "20" in response.text


def test_estimate_prices_what_the_new_model_fields_will_show(web):
    # The model select fires the estimate before the model fields are swapped in: quality "max" is
    # still in the form although GPT Image 2 Adobe shows "high".
    response = web.client.post("/projects/Film/estimate", data=form(model="gpt-image-2", channel="adobe",
                                                                    quality="max"))
    [(model, payload)] = web.mcp.estimates
    assert model == "gpt-image-2-adobe" and payload["quality"] == "high"
    assert "Price unknown" not in response.text


def test_price_refreshes_after_model_change(web):
    page = web.client.get("/projects/Film/generate").text
    assert "model-updated from:body" in re.search(r'<div id="price"[^>]*>', page).group(0)


def test_every_model_setting_has_a_label():
    from visuai_atelier.models import get_adapter
    from visuai_atelier.models.catalog import PROVIDERS

    catalog = json.loads(CATALOG.read_text("utf-8"))
    names = set()
    for provider in PROVIDERS:
        for model in provider.models:
            adapter = get_adapter(model.family)
            for channel in adapter.channels:
                names |= {setting.name for setting in adapter.capabilities(model.variant, channel).settings}
    assert names and not sorted(name for name in names if f"generate.{name}" not in catalog)


@pytest.mark.parametrize("lang,label", [("de", "Anbieter"), ("tr", "Sağlayıcı"), ("en", "Provider")])
def test_provider_label_translated(web, lang, label):
    web.client.post("/language", data={"lang": lang})
    assert label in web.client.get("/projects/Film/generate").text


# --- the model's limits in the browser ------------------------------------------------------


def test_generate_page_has_limit_notes(web):
    page = web.client.get("/projects/Film/generate").text
    assert re.search(r'<p id="reference-over"[^>]*\bhidden', page)
    assert re.search(r'<p id="prompt-over"[^>]*\bhidden', page)
    fields = re.search(r'<div id="model-fields"[^>]*>', page, re.S).group(0)
    assert 'data-max-prompt="32000"' in fields
    assert "{extra}" in re.search(r'data-over-references-text="([^"]*)"', fields).group(1)
    hint = re.search(r'<span id="reference-hint"[^>]*>', page).group(0)
    assert 'data-text="' in hint and "{max}" in hint


def test_prompt_line_breaks_count_once(web, monkeypatch):
    # The browser counts a line break as one character; a form sends it as CR LF.
    use_small_model(monkeypatch)
    prompt = "ab\r\n" * 13 + "a"  # 40 characters with LF, 53 with CR LF; the model takes 40
    job = wait_final(web.app, generate(web, provider="test", model="test-small", channel="standard",
                                       style="plain", prompt=prompt))
    assert job["status"] == "completed"
    assert web.reapi.submits[0]["prompt"] == "ab\n" * 13 + "a"



def test_generate_button_sits_under_the_prompt(web):
    page = web.client.get("/projects/Film/generate").text
    prompt = page.index('<textarea name="prompt"')
    row = page.index('<div class="submit-row">')
    assert prompt < row < page.index('class="selected-references"')
    assert row < page.index('id="prompt-over"') < page.index('<div id="price"')
    assert page.index('<button type="submit"', row) < page.index('class="selected-references"')


def test_prompt_field_has_no_maxlength(web):
    # maxlength would cut a pasted prompt silently; the note under the prompt and the server say it instead.
    page = web.client.get("/projects/Film/generate").text
    assert "maxlength" not in re.search(r'<textarea name="prompt"[^>]*>', page).group(0)
    assert "maxlength" not in (Path(__file__).parents[1] / "src/visuai_atelier/web/static/references.js").read_text()


# --- stage 2: Google, upscaled sizes ------------------------------------------------------


def test_google_offers_three_models(web):
    page = model_fields(web, provider="google", model="", channel="")
    assert select_options(page, "model") == ["nano-banana-3", "nano-banana-2.1", "nano-banana-2-lite"]
    assert ">Nano Banana 2 Lite<" in page
    assert select_options(page, "channel") == ["standard", "official"]
    assert selected(page, "thinking_level") == "high"
    assert "up to 14 references" in page
    assert "upscaled" not in page


def test_lite_marks_upscaled_sizes(web):
    page = model_fields(web, provider="google", model="nano-banana-2-lite", channel="", aspect="16:9",
                        tier="Full HD")
    assert '<select name="channel"' not in page
    assert ">HD · 1280×720</option>" in page
    assert ">Full HD · 1920×1080 · upscaled</option>" in page
    assert ">QHD · 2560×1440 · upscaled</option>" in page
    assert ">4K UHD · 3840×2160 · upscaled</option>" in page


def test_sizes_endpoint_marks_for_the_model(web):
    text = web.client.get("/sizes", params={"aspect": "1:1", "provider": "google", "model": "nano-banana-2-lite",
                                            "channel": "standard"}).text
    assert ">1K · 1024×1024</option>" in text
    assert ">2K · 2048×2048 · upscaled</option>" in text
    assert "upscaled" not in web.client.get("/sizes", params={"aspect": "1:1"}).text


def test_aspect_select_sends_the_model(web):
    page = web.client.get("/projects/Film/generate").text
    assert 'hx-include="#model-fields"' in re.search(r'<select name="aspect"[^>]*>', page).group(0)


def test_gpt_sizes_not_marked(web):
    assert "upscaled" not in web.client.get("/projects/Film/generate").text
    web.app.state.db.set_setting("ui.last_generation", {
        "provider": "openai", "model": "gpt-image-2", "channel": "standard", "aspect": "16:9", "tier": "4K UHD",
        "count": "1"})
    page = web.client.get("/projects/Film/generate").text
    assert selected(page, "model") == "gpt-image-2"
    assert "upscaled" not in page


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


def test_estimate_sums_google_tasks(web):
    response = web.client.post("/projects/Film/estimate", data=form(provider="google", model="nano-banana-2.1",
                                                                    channel="standard", count="3"))
    assert [model for model, _ in web.mcp.estimates] == ["nano-banana-2.1"] * 3
    assert "30" in response.text


@pytest.mark.parametrize("lang,label", [("de", "hochgerechnet"), ("tr", "büyütülmüş")])
def test_upscaled_label_translated(web, lang, label):
    web.client.post("/language", data={"lang": lang})
    assert label in model_fields(web, provider="google", model="nano-banana-2-lite", aspect="16:9")


# --- stage 3: ByteDance Seedream, MiniMax H3 ----------------------------------------------

SEEDREAM_MODELS = ["doubao-seedream-5-5", "doubao-seedream-5-0-pro", "doubao-seedream-5-0-flash",
                   "doubao-seedream-5-0-lite"]


def test_bytedance_offers_four_models(web):
    page = model_fields(web, provider="bytedance", model="", channel="")
    assert select_options(page, "model") == SEEDREAM_MODELS
    assert ">Seedream 5.0 Flash<" in page
    assert '<select name="channel"' not in page
    assert '<input type="hidden" name="channel" value="standard">' in page
    assert "up to 10 references" in page
    lite = model_fields(web, provider="bytedance", model="doubao-seedream-5-0-lite", channel="")
    assert 'data-max-references="14"' in lite and 'data-max-prompt="4000"' in lite


def test_minimax_offers_two_models(web):
    page = model_fields(web, provider="minimax", model="", channel="")
    assert select_options(page, "model") == ["minimax-h3-image", "minimax-h3-image:highspeed"]
    assert ">MiniMax H3 Highspeed<" in page
    assert '<select name="channel"' not in page
    assert "up to 16 references" in page


@pytest.mark.parametrize("model", ["doubao-seedream-5-0-pro", "doubao-seedream-5-0-flash"])
def test_pro_and_flash_mark_4k_uhd(web, model):
    page = model_fields(web, provider="bytedance", model=model, channel="", aspect="16:9", tier="QHD")
    assert ">QHD · 2560×1440</option>" in page
    assert ">4K UHD · 3840×2160 · upscaled</option>" in page
    assert page.count("upscaled") == 1


@pytest.mark.parametrize("provider,model", [
    ("bytedance", "doubao-seedream-5-5"), ("bytedance", "doubao-seedream-5-0-lite"),
    ("minimax", "minimax-h3-image"), ("minimax", "minimax-h3-image:highspeed")])
def test_other_new_models_mark_nothing(web, provider, model):
    page = model_fields(web, provider=provider, model=model, channel="", aspect="16:9", tier="4K UHD")
    assert selected(page, "model") == model
    assert ">4K UHD · 3840×2160</option>" in page
    assert "upscaled" not in page


def test_minimax_shows_prompt_enhancement_on(web):
    page = model_fields(web, provider="minimax", model="minimax-h3-image", channel="")
    assert select_options(page, "prompt_enhancement") == ["on", "off"]
    assert selected(page, "prompt_enhancement") == "on"
    assert "Prompt enhancement" in page
    assert 'name="prompt_enhancement"' not in model_fields(web, provider="bytedance", model="doubao-seedream-5-5")


@pytest.mark.parametrize("lang,label", [("de", "Prompt-Verbesserung"), ("tr", "İstem iyileştirme")])
def test_prompt_enhancement_label_translated(web, lang, label):
    web.client.post("/language", data={"lang": lang})
    assert label in model_fields(web, provider="minimax", model="minimax-h3-image")


def test_minimax_three_images_one_task(web):
    web.client.post("/projects/Film/estimate", data=form(provider="minimax", model="minimax-h3-image",
                                                         channel="standard", count="3", prompt_enhancement="off"))
    [(model, payload)] = web.mcp.estimates
    assert model == "minimax-h3-image"
    assert payload["n"] == 3 and payload["disable_prompt_enhanced"] is True


def test_seedream_three_images_three_tasks(web):
    response = web.client.post("/projects/Film/estimate", data=form(provider="bytedance",
                                                                    model="doubao-seedream-5-0-flash",
                                                                    channel="standard", count="3"))
    assert [model for model, _ in web.mcp.estimates] == ["doubao-seedream-5-0-flash"] * 3
    assert "30" in response.text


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
    ("tr", "“off” istemi aynen kullanır; yalnızca referans görsel olmadan.")])
def test_prompt_enhancement_hint_shown(web, lang, hint):
    web.client.post("/language", data={"lang": lang})
    assert hint in model_fields(web, provider="minimax", model="minimax-h3-image")
    assert hint not in model_fields(web, provider="bytedance", model="doubao-seedream-5-5")


def test_minimax_enhancement_off_with_references_refused(web):
    web.client.post("/language", data={"lang": "de"})
    response = web.client.post("/projects/Film/generate", data=form(
        provider="minimax", model="minimax-h3-image", channel="standard", prompt_enhancement="off",
        references=["References/sheet.png"]))
    assert response.status_code == 400
    assert "nur ohne Referenzbilder abschalten" in response.text
    assert web.reapi.submits == []


def test_minimax_enhancement_off_with_references_has_no_price(web):
    response = web.client.post("/projects/Film/estimate", data=form(
        provider="minimax", model="minimax-h3-image", channel="standard", prompt_enhancement="off",
        references=["References/sheet.png"]))
    assert "Price unknown" in response.text
    assert web.mcp.estimates == []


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
    blocked = ReapiError(200, 80006, "content blocked", "req_7")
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
