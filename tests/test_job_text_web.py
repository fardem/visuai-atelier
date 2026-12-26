"""Typed prompt, added texts and roles on the job page, in the lists and in the large view."""

import re

import pytest

from visuai_atelier.fileops import move_images
from visuai_atelier.inbox import save_result
from visuai_atelier.jobs import own_message
from visuai_atelier.projects import create_project
from visuai_atelier.services import ServiceError

from .test_generate_web import generate, job_row, make_job, png_bytes, text_of, wait_final, web  # noqa: F401
from .test_video_web import clip_file, run  # noqa: F401
from .test_video_web import web as video  # noqa: F401

REFERENCES = ["References/sheet.png", "References/gone.png", "References/b.png"]
PARTS = {"typed_prompt": "F1 at the harbour", "prompt_before": "Film still,\n<b>35 mm</b>", "prompt_after": "No text.",
         "references": REFERENCES, "roles": ["red boat, <i>shape</i>", "", "light only"]}
SENT = ("Image 1: red boat, <i>shape</i>\nImage 3: light only\n\nFilm still,\n<b>35 mm</b>\n\nF1 at the harbour\n\n"
        "No text.")


def escaped(text: str) -> str:
    return text.replace("<", "&lt;").replace(">", "&gt;")


@pytest.fixture
def composed(web):
    """A job with a text before and after the prompt and two roles; its second reference is missing by now."""
    for path in REFERENCES:
        (web.project / path).write_bytes(png_bytes())
    job_id = make_job(web, prompt=SENT, **PARTS)
    (web.project / "References" / "gone.png").unlink()
    return job_id


def finished(web, **overrides) -> dict:
    job_id = make_job(web, **overrides)
    web.app.state.jobs.run_job(job_id)
    job = web.app.state.jobs.get_job(job_id)
    assert job["status"] == "completed", job["error_message"]
    return job


def job_page(web, job_id: str) -> str:
    return web.client.get(f"/jobs/{job_id}").text


def references_part(page: str) -> str:
    return re.search(r'<div class="job-refs[^"]*">.*?</div>', page, re.S).group(0)


def copy_buttons(page: str) -> list[tuple[str, str]]:
    """Source and message of each Copy button."""
    return re.findall(r'data-copy="([^"]+)" data-copied="([^"]+)"', page)


def test_job_page_shows_the_typed_prompt_and_the_texts_around_it(web, composed):
    page = job_page(web, composed)
    assert '<p id="job-prompt" class="prompt">F1 at the harbour</p>' in page
    assert f'<h3>Before the prompt</h3>\n    <p class="prompt">{escaped(PARTS["prompt_before"])}</p>' in page
    assert '<h3>After the prompt</h3>\n    <p class="prompt">No text.</p>' in page
    assert "<b>35" not in page and "<i>shape" not in page


def test_job_page_copies_the_typed_and_the_sent_text(web, composed):
    page = job_page(web, composed)
    assert copy_buttons(page) == [("job-prompt", "Prompt copied."), ("job-sent", "Text sent copied.")]
    assert f'<p id="job-sent" class="prompt" hidden>{escaped(SENT)}</p>' in page


def test_job_page_names_the_role_next_to_each_reference(web, composed):
    refs = references_part(job_page(web, composed))
    cells = re.findall(r'<span class="badge">(\d)</span>.*?</figure>\s*<p class="job-ref-role">(.*?)</p>', refs, re.S)
    assert cells == [("1", "red boat, &lt;i&gt;shape&lt;/i&gt;"), ("2", ""), ("3", "light only")]


@pytest.mark.parametrize("parts", [
    {},  # stored without the parts, as before they existed
    {"typed_prompt": "F1 at the harbour", "roles": ["", ""]},
    {"typed_prompt": "F1 at the harbour", "roles": ["red boat", "light only"], "send_roles": False},
])
def test_job_page_of_a_prompt_sent_as_typed(web, parts):
    (web.project / "References" / "gone.png").write_bytes(png_bytes())
    page = job_page(web, make_job(web, references=REFERENCES[:2], **parts))
    assert '<p id="job-prompt" class="prompt">F1 at the harbour</p>' in page
    assert copy_buttons(page) == [("job-prompt", "Prompt copied.")] and "job-sent" not in page
    assert "Before the prompt" not in page and "After the prompt" not in page
    assert '<div class="job-refs">' in page and "job-ref-role" not in page


def test_lists_show_the_typed_prompt(web, composed):
    old = make_job(web, prompt="Sent as typed")
    page = web.client.get("/projects/Film/jobs").text
    assert '<span class="job-prompt">F1 at the harbour</span>' in job_row(page, composed)
    assert '<span class="job-prompt">Sent as typed</span>' in job_row(page, old)
    finished(web, prompt=SENT, **PARTS | {"references": [], "roles": []})
    head = re.search(r'<header class="inbox-group-head">(.*?)</header>', web.client.get("/projects/Film/inbox").text,
                     re.S).group(1)
    assert '<span class="inbox-prompt">F1 at the harbour</span>' in head


REFUSED = {
    "en": "reAPI refused the status request. Check the key under “Settings”, then use “Check again”.",
    "de": "reAPI hat die Statusabfrage abgelehnt. Prüfe den Schlüssel in den „Einstellungen“ und klicke "
          "dann auf „Erneut prüfen“.",
    "tr": "reAPI durum sorgusunu reddetti. “Ayarlar” içindeki anahtarı kontrol edin, sonra “Tekrar kontrol et” "
          "düğmesine tıklayın."}


@pytest.mark.parametrize("lang,error", [("en", "Error"), ("de", "Fehler"), ("tr", "Hata")])
def test_own_messages_follow_the_language(web, lang, error):
    web.reapi.states = [ServiceError(401, None, "invalid api key", "req_9")]
    job_id = generate(web)
    assert wait_final(web.app, job_id)["status"] == "unknown"
    web.client.post("/language", data={"lang": lang})
    page = text_of(web.client.get(f"/jobs/{job_id}/status").text)
    assert f"{REFUSED[lang]} {error} 401: invalid api key request_id: req_9" in page
    lost = web.app.state.translator.t(lang, "job.unknown_hint", service="reAPI")
    assert lost not in page and (lang == "en" or "refused" not in page)
    row = job_row(web.client.get("/projects/Film/jobs").text, job_id)
    assert f'title="{REFUSED[lang]} · invalid api key"' in row


def test_a_lost_answer_is_named_only_where_one_was_lost(web):
    lost, asked = make_job(web), make_job(web)
    with web.app.state.db.connect() as conn:
        for job_id, message in ((lost, own_message("job.unknown_hint", service="reAPI")),
                                (asked, own_message("job.error.timeout", service="reAPI", minutes=30))):
            conn.execute("UPDATE jobs SET status = 'unknown', message_json = ? WHERE id = ?", (message, job_id))
    assert "The answer from reAPI was lost." in job_page(web, lost)
    page = job_page(web, asked)
    assert "was lost" not in page and "No final status from reAPI after 30 minutes." in page


def test_the_reason_behind_a_message_has_its_own_line(web):
    job_id = make_job(web)
    message = own_message("job.error.prepare", own_message("error.reference_missing", path="References/<b>.png"))
    with web.app.state.db.connect() as conn:
        conn.execute("UPDATE jobs SET status = 'failed', message_json = ? WHERE id = ?", (message, job_id))
    [text] = re.findall(r'<p class="error" role="alert">(.*?)</p>', job_page(web, job_id), re.S)
    first, reason = text.split("<br>")
    assert text_of(first) == "Preparing failed. Nothing was sent."
    assert "References/&lt;b&gt;.png" in reason


@pytest.mark.parametrize("lang", ["en", "de", "tr"])
@pytest.mark.parametrize("error, key, values, more", [
    (ServiceError(404, message="download failed: https://cdn.test/0.png?sig=1"), "job.error.download_status",
     {"service": "reAPI", "status": 404}, ""),
    (PermissionError(13, "Permission denied", "/data/projects/Film/Inbox"), "error.file_system", {},
     " Permission denied")])
def test_a_result_that_could_not_be_stored_is_told_without_technical_text(web, lang, error, key, values, more):
    web.reapi.download_error = error
    job_id = generate(web)
    assert wait_final(web.app, job_id)["status"] == "failed"
    web.client.post("/language", data={"lang": lang})
    t = web.app.state.translator.t
    said = [t(lang, "job.error.download", failed=1, total=1), t(lang, key, **values) + more]
    [text] = re.findall(r'<p class="error" role="alert">(.*?)</p>', job_page(web, job_id), re.S)
    assert text_of(text) == " ".join(said)
    row = job_row(web.client.get("/projects/Film/jobs").text, job_id)
    assert not re.search("code None|Errno|/data/|cdn.test", job_page(web, job_id) + row)


def details(client, project: str, path: str) -> str:
    response = client.get(f"/projects/{project}/details", params={"path": path})
    assert response.status_code == 200
    return response.text


def test_large_view_shows_the_sent_text_and_the_roles_at_the_references(web, composed):
    job = finished(web, prompt=SENT, **PARTS | {"references": [REFERENCES[0], REFERENCES[2]],
                                               "roles": ["red boat, <i>shape</i>", ""]})
    panel = details(web.client, "Film", job["results"][0]["inbox_path"])
    assert f'<dd class="details-prompt">{escaped(SENT)}</dd>' in panel
    first, second = re.findall(r"<figure.*?</figure>", panel, re.S)
    assert 'title="References/sheet.png&#10;red boat, &lt;i&gt;shape&lt;/i&gt;"' in first
    assert "<figcaption>red boat, &lt;i&gt;shape&lt;/i&gt;</figcaption>" in first
    assert 'title="References/b.png"' in second and "figcaption" not in second


def test_large_view_without_roles_shows_the_references(web):
    job = finished(web, references=[REFERENCES[0]])
    panel = details(web.client, "Film", job["results"][0]["inbox_path"])
    assert panel.count("<figure") == 1 and "figcaption" not in panel and 'title="References/sheet.png"' in panel


def test_an_image_from_another_project_offers_the_job_but_no_repeat(web):
    settings, db = web.settings, web.app.state.db
    create_project(settings, "Other")
    job = finished(web, references=[REFERENCES[0]])
    save_result(settings, db, job["results"][0]["id"], "Images", "F1_v1.png")
    assert f"/projects/Film/generate?from={job['id']}" in details(web.client, "Film", "Images/F1_v1.png")
    move_images(settings, db, "Film", "Images", ["F1_v1.png"], "Other", "Images")
    panel = details(web.client, "Other", "Images/F1_v1.png")
    assert "generate?from=" not in panel and f'href="/jobs/{job["id"]}"' in panel
    assert "Processing time" in text_of(panel)
    assert f'src="/thumbs/Film/{REFERENCES[0]}"' in panel  # Other may have a file of the same name


def test_the_large_view_links_no_job_that_is_not_in_the_database(web):
    job = finished(web)
    save_result(web.settings, web.app.state.db, job["results"][0]["id"], "Images", "F1_v1.png")
    with web.app.state.db.connect() as conn:
        for table in ("results", "job_tasks", "jobs"):
            conn.execute(f"DELETE FROM {table}")
    panel = details(web.client, "Film", "Images/F1_v1.png")
    assert "/jobs/" not in panel and "generate?from=" not in panel and "Prompt" in text_of(panel)


def test_the_references_of_a_renamed_project_are_still_shown(web):
    job = finished(web, references=[REFERENCES[0]])
    save_result(web.settings, web.app.state.db, job["results"][0]["id"], "Images", "F1_v1.png")
    web.project.rename(web.project.with_name("Film 2"))
    panel = details(web.client, "Film 2", "Images/F1_v1.png")
    assert f'src="/thumbs/Film%202/{REFERENCES[0]}"' in panel


@pytest.mark.parametrize("model,tier,offered", [
    ({}, "480p", True), ({}, "1080p", False),
    ({"provider": "pixverse", "model": "pixverse-v7"}, "720p", True),
    ({"provider": "pixverse", "model": "pixverse-v7"}, "2K", False)])
def test_a_clip_ordered_in_1080p_or_more_is_not_offered_in_1080p(video, model, tier, offered):
    job = run(video, tier=tier, **model)
    assert job["tier"] == tier
    panel = details(video.client, "Film", job["results"][0]["inbox_path"])
    assert "Frames can be saved from 1080p on." in panel
    assert ("tier=1080p" in panel, "Generate again in 1080p" in panel) == (offered, offered)


def test_a_clip_from_another_project_offers_no_1080p(video):
    settings, db = video.app.state.settings, video.app.state.db
    create_project(settings, "Other")
    job = run(video)
    save_result(settings, db, job["results"][0]["id"], "Shots", "S01_v1.mp4")
    assert "tier=1080p" in details(video.client, "Film", "Shots/S01_v1.mp4")
    move_images(settings, db, "Film", "Shots", ["S01_v1.mp4"], "Other", "Images")
    panel = details(video.client, "Other", "Images/S01_v1.mp4")
    assert "generate?from=" not in panel and f'href="/jobs/{job["id"]}"' in panel
