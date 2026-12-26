"""How long a job took and which service it went to, wherever a job is named."""

import json
import re

import pytest

from visuai_atelier.jobs import job_seconds, own_message
from visuai_atelier.models.catalog import model_label
from visuai_atelier.web.deps import duration_text, service_and_channel

from .test_generate_web import htmx_submit, job_row, make_job, text_of, wait_final, web  # noqa: F401
from .test_inbox import add_result
from .test_services_web import both  # noqa: F401

START, END = "2026-12-17T12:00:00+00:00", "2026-12-17T12:02:53.400000+00:00"


@pytest.mark.parametrize("seconds,text", [(0, "0:00"), (0.9, "0:00"), (42.9, "0:42"), (173, "2:53"), (3599, "59:59"),
                                          (3600, "1:00:00"), (93784, "26:03:04"), (-5, "0:00")])
def test_duration_text(seconds, text):
    assert duration_text(seconds) == text


def test_job_seconds(clock):
    job = {"status": "completed", "created_at": START, "finished_at": END}
    assert job_seconds(job, clock()) == pytest.approx(173.4)
    clock.advance(seconds=42)
    assert job_seconds(job | {"status": "processing", "finished_at": None}, clock()) == 42
    assert job_seconds(job | {"status": "failed", "finished_at": None}, clock()) is None


def test_service_and_channel():
    assert service_and_channel("kie", "standard") == "kie.ai"
    assert service_and_channel("reapi", "adobe") == "reAPI (adobe)"


def test_model_label():
    assert model_label("doubao-seedream-5-5", "", "image") == "Seedream 5.5"
    assert model_label("kling-4.5-preview", "", "video") == "Kling 4.5 Preview"
    assert model_label("gone", "", "image") is None


def end_job(web, job_id: str, status: str, error: str | None = None, message: str | None = None) -> None:
    """`error` in the words of the service, `message` from own_message."""
    with web.app.state.db.connect() as conn:
        conn.execute("""UPDATE jobs SET status = ?, error_message = ?, message_json = ?, created_at = ?, finished_at = ?
                        WHERE id = ?""", (status, error, message, START, END, job_id))


@pytest.mark.parametrize("status,text", [("completed", "took 2:53"), ("failed", "failed after 2:53"),
                                         ("unknown", "no result after 2:53")])
def test_job_page_and_list_show_the_time_of_a_finished_job(web, status, text):
    job_id = make_job(web)
    end_job(web, job_id, status, None if status == "completed" else "blocked by the <filter>")
    assert text in text_of(web.client.get(f"/jobs/{job_id}").text)
    row = job_row(web.client.get("/projects/Film/jobs").text, job_id)
    assert f'<span class="job-took mono" title="{text}">2:53</span>' in row
    assert ('title="blocked by the &lt;filter&gt;"' in row) == (status != "completed")


SOME_FAILED = own_message("job.partly_failed", failed=1, total=4)


@pytest.mark.parametrize("message,error,title", [
    (SOME_FAILED, "blocked", "1 von 4 Bildern fehlgeschlagen · blocked"),
    (SOME_FAILED, None, "1 von 4 Bildern fehlgeschlagen"), (None, "blocked", "blocked")])
def test_job_list_translates_the_message_of_a_partly_failed_job(web, message, error, title):
    job_id = make_job(web)
    end_job(web, job_id, "completed", error, message)
    web.client.post("/language", data={"lang": "de"})
    assert f'title="{title}"' in job_row(web.client.get("/projects/Film/jobs").text, job_id)


def test_the_row_names_the_whole_model(web):
    job_id = make_job(web)
    row = job_row(web.client.get("/projects/Film/jobs").text, job_id)
    assert '<span class="job-model mono" title="gpt-image-2.6-sunburst">gpt-image-2.6-sunburst</span>' in row


def test_a_running_job_shows_the_time_so_far(web):
    job_id = make_job(web)
    web.clock.advance(seconds=42)
    assert "running for 0:42" in text_of(web.client.get(f"/jobs/{job_id}/status").text)
    assert '>0:42</span>' in job_row(web.client.get("/projects/Film/jobs").text, job_id)
    web.clock.advance(seconds=2)
    assert "running for 0:44" in text_of(web.client.get(f"/jobs/{job_id}/status").text)


def test_a_finished_job_without_an_end_shows_no_time(web):
    job_id = make_job(web)
    with web.app.state.db.connect() as conn:
        conn.execute("UPDATE jobs SET status = 'failed' WHERE id = ?", (job_id,))
    assert "after" not in text_of(web.client.get(f"/jobs/{job_id}/status").text)
    assert '<span class="job-took mono"></span>' in job_row(web.client.get("/projects/Film/jobs").text, job_id)


def test_last_job_line_names_model_service_and_time(web):
    make_job(web, channel="adobe")
    web.clock.advance(seconds=42)
    line = text_of(web.client.get("/projects/Film/last-job").text)
    assert line == "Last job: Queued · GPT Image 2.6 Sunburst · reAPI (adobe) · for 0:42"


def test_last_job_line_of_a_finished_job_shows_its_age(both):
    [_, trigger] = [None, json.loads(htmx_submit(both, provider="google", model="nano-banana-3", service="kie")
                                     .headers["HX-Trigger"])["job-started"]]
    assert trigger["service"] == "kie.ai"
    wait_final(both.app, trigger["id"])
    line = text_of(both.client.get("/projects/Film/last-job").text)
    assert line == "Last job: Done · Nano Banana 3 · kie.ai · just now · 1 in the inbox"


def test_last_job_line_of_a_model_that_is_gone_names_its_id(web):
    make_job(web)
    with web.app.state.db.connect() as conn:
        conn.execute("UPDATE jobs SET family = 'gone', variant = ''")
    assert "gpt-image-2.6-sunburst · reAPI (standard)" in text_of(web.client.get("/projects/Film/last-job").text)


def test_message_after_the_start_names_the_service(web):
    event = json.loads(htmx_submit(web, channel="official").headers["HX-Trigger"])["job-started"]
    assert event["service"] == "reAPI (official)"
    texts = re.search(r'<script type="application/json" id="generate-texts">(.*?)</script>',
                      web.client.get("/projects/Film/generate").text, re.S).group(1)
    assert json.loads(texts)["started"] == "Job started at {service}"


def test_inbox_head_names_the_service(web):
    add_result(web.app.state.db, web.project)
    page = web.client.get("/projects/Film/inbox").text
    head = re.search(r'<header class="inbox-group-head">(.*?)</header>', page, re.S).group(1)
    assert text_of(head).startswith("Folder gpt-image-2.6-sunburst reAPI (standard) ")


def details(web, path: str) -> dict[str, str]:
    text = web.client.get("/projects/Film/details", params={"path": path}).text
    return {text_of(name): text_of(value) for name, value in re.findall(r"<dt>(.*?)</dt>\s*<dd[^>]*>(.*?)</dd>", text, re.S)}


def described(web, name: str = "old", **meta) -> str:
    """An image with a description but no job in the database."""
    from PIL import Image
    Image.new("RGB", (32, 18), "teal").save(web.project / "Images" / f"{name}.png")
    (web.project / "_meta" / f"{name}.json").write_text(json.dumps(
        {"job_id": "gone", "result_index": 1, "prompt": "p", "model_id": "m", "channel": "standard",
         "saved_path": f"Images/{name}.png"} | meta), "utf-8")
    return f"Images/{name}.png"


def test_large_view_shows_the_time_of_the_job(web):
    job_id = json.loads(htmx_submit(web).headers["HX-Trigger"])["job-started"]["id"]
    job = wait_final(web.app, job_id)
    end_job(web, job_id, "completed")
    assert details(web, job["results"][0]["inbox_path"])["Processing time"] == "2:53"


def test_large_view_without_the_job_takes_the_time_from_the_description(web):
    assert details(web, described(web, created_at=START, stored_at=END))["Processing time"] == "2:53"


@pytest.mark.parametrize("meta", [{}, {"created_at": START}, {"created_at": "x", "stored_at": END},
                                  {"created_at": START, "stored_at": "2026-12-17T12:00:09"}, {"created_at": 1, "stored_at": 2}])
def test_large_view_without_usable_times_shows_none(web, meta):
    assert "Processing time" not in details(web, described(web, **meta))


def test_descriptions_without_a_service_are_from_reapi(web):
    shown = details(web, described(web))
    assert (shown["Service"], shown["Channel"]) == ("reAPI", "standard")
    shown = details(web, described(web, "new", service="kie"))
    assert shown["Service"] == "kie.ai" and "Channel" not in shown
