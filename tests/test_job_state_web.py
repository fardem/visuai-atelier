"""GET /jobs/state and the ids of the running jobs in every page, for the message when a job ends."""

import re

import pytest

from visuai_atelier.jobs import own_message
from visuai_atelier.projects import create_project

from .test_generate_web import make_job, web  # noqa: F401
from .test_video_web import clip_file  # noqa: F401
from .test_video_web import web as video  # noqa: F401
from .test_video_web import run as run_clip

END = "2026-12-17T12:02:53+00:00"


def running_in_page(web, path: str = "/projects") -> list[str]:
    return re.search(r'<body data-running-jobs="([^"]*)"', web.client.get(path).text)[1].split()


def state_of(web, *ids: str) -> dict:
    response = web.client.get("/jobs/state", params={"id": ids})
    assert response.status_code == 200, response.text
    return response.json()["jobs"]


def finished(web, status: str = "completed", message: str | None = None, results: int = 1, **job) -> dict:
    """The state of a job that ended with this status, own_message and number of results."""
    job_id = make_job(web, **job)
    with web.app.state.db.connect() as conn:
        conn.execute("UPDATE jobs SET status = ?, message_json = ?, finished_at = ? WHERE id = ?",
                     (status, message, END, job_id))
        conn.executemany(
            """INSERT INTO results (id, job_id, idx, original_path, meta_path, width, height, status, created_at)
               VALUES (?, ?, ?, 'o', 'm', 1, 1, 'inbox', ?)""",
            [(f"{job_id}-{idx}", job_id, idx, END) for idx in range(1, results + 1)])
    state = state_of(web, job_id)[job_id]
    assert state["url"] == f"/jobs/{job_id}"
    return state


def test_every_page_names_the_running_jobs_of_all_projects(web):
    assert running_in_page(web) == []
    create_project(web.settings, "Other")
    first, second = make_job(web), make_job(web, project="Other")
    for path in ("/projects", "/projects/Film/inbox", "/settings", f"/jobs/{first}"):
        assert sorted(running_in_page(web, path)) == sorted([first, second])
    web.app.state.jobs.run_job(first)
    assert running_in_page(web) == [second]
    assert web.app.state.jobs.running_ids() == [second]


def test_the_sign_in_page_names_no_jobs(web):
    make_job(web)
    web.client.post("/logout")
    assert "data-running-jobs" not in web.client.get("/login").text


def test_a_running_an_ended_and_an_unknown_job(web):
    running, ended = make_job(web), make_job(web, prompt="Boat at the harbour")
    web.app.state.jobs.run_job(ended)
    finished_at = web.app.state.jobs.get_job(ended)["finished_at"]
    with web.app.state.db.connect() as conn:
        result = conn.execute("SELECT id FROM results WHERE job_id = ?", (ended,)).fetchone()[0]
    assert state_of(web, running, ended, "nothing") == {
        running: {"running": True},
        ended: {"running": False, "failed": False, "finished_at": finished_at, "title": "Done · Film",
                "text": "1 image · Boat at the harbour", "url": f"/jobs/{ended}", "project": "Film", "inbox": [result]},
        "nothing": None}
    assert state_of(web) == {}


@pytest.mark.parametrize("status,title", [("failed", "Failed · Film"), ("unknown", "Outcome unknown · Film")])
def test_a_job_without_a_result(web, status, title):
    state = finished(web, status, own_message("job.error.no_reason", service="reAPI"), results=0, count=4)
    assert (state["title"], state["text"], state["failed"]) == (title, "4 images · F1 at the harbour", True)


def test_a_partly_failed_job_counts_what_came(web):
    message = own_message("job.partly_failed", own_message("job.error.no_reason", service="reAPI"), failed=1, total=4)
    state = finished(web, message=message, results=3, count=4)
    assert (state["title"], state["failed"]) == ("Done · Film", False)
    assert state["text"] == "3 images · 1 of 4 images failed · F1 at the harbour"


def test_a_clip(video):
    job = run_clip(video)
    state = state_of(video, job["id"])[job["id"]]
    assert state["title"] == "Done · Film"
    assert state["text"].startswith(f"Video, {job['duration']} s · ")


def test_the_prompt_is_the_typed_one_in_one_line_and_cut(web):
    typed = "Boat at\n\nthe   harbour, " + "night " * 40
    state = finished(web, prompt="Image 1: red boat\n\n" + typed, typed_prompt=typed)
    prompt = state["text"].removeprefix("1 image · ")
    assert prompt.startswith("Boat at the harbour, night night") and prompt.endswith("night…") and len(prompt) <= 100


def test_only_texts_around_the_prompt(web):
    assert finished(web, prompt="Film still.", typed_prompt="", prompt_before="Film still.")["text"] == "1 image"


def test_the_message_is_in_the_language_of_the_app(web):
    web.client.post("/language", data={"lang": "de"})
    state = finished(web, "failed", results=0, count=2)
    assert (state["title"], state["text"]) == ("Fehlgeschlagen · Film", "2 Bilder · F1 at the harbour")


def test_the_answer_counts_the_inbox_of_the_page(web):
    create_project(web.settings, "Other")
    finished(web, results=2)
    finished(web, results=1, project="Other")
    counts = [web.client.get("/jobs/state", params=params).json()["inbox"]
              for params in ({"project": "Film"}, {"project": "Other"}, {"project": "Gone"}, {})]
    assert counts == [2, 1, 0, 0]
    assert '<body data-running-jobs="" data-project="Film"' in web.client.get("/projects").text


def test_an_ended_job_names_its_results_in_the_inbox(web):
    create_project(web.settings, "Other")
    state = finished(web, results=2, project="Other")
    job_id = state["url"].rpartition("/")[2]
    assert state["project"] == "Other" and sorted(state["inbox"]) == [f"{job_id}-1", f"{job_id}-2"]
    with web.app.state.db.connect() as conn:
        conn.execute("UPDATE results SET status = 'saved' WHERE id = ?", (f"{job_id}-1",))
    assert state_of(web, job_id)[job_id]["inbox"] == [f"{job_id}-2"]
    assert finished(web, "failed", results=0)["inbox"] == []


def test_at_most_fifty_ids(web):
    assert len(state_of(web, *map(str, range(50)))) == 50
    assert web.client.get("/jobs/state", params={"id": [str(n) for n in range(51)]}).status_code == 422


def test_without_a_session(web):
    job_id = make_job(web)
    web.client.post("/logout")
    response = web.client.get("/jobs/state", params={"id": job_id}, headers={"accept": "application/json"})
    assert response.status_code == 401 and "jobs" not in response.json()
