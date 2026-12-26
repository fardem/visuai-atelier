import json
import shutil
import sqlite3
import threading
import time as real_time
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from PIL import Image

from visuai_atelier import jobs as jobs_module
from visuai_atelier.db import Database
from visuai_atelier.handover import Publication
from visuai_atelier.jobs import FINAL, FormAlreadySent, JobRequest, JobService, sent_roles, share_of
from visuai_atelier.main import create_app
from visuai_atelier.meta import write_meta
from visuai_atelier.project_rename import rename_project
from visuai_atelier.projects import create_project
from visuai_atelier.services import ServiceError, SubmitOutcomeUnknown, TaskState

from .conftest import make_settings, save_key, signed_in

CDN = "https://cdn.reapi.test/media"
LOST = {"key": "job.unknown_hint", "service": "reAPI"}
INTERRUPTED = {"key": "job.error.interrupted", "service": "reAPI"}
NOT_SENT = {"key": "job.error.interrupted_before"}
NO_CONNECTION = {"key": "job.error.download_connection", "service": "reAPI"}
BLOCKED = TaskState("failed", [], 0, ServiceError(200, 80006, "content blocked", "req_1"))


class FakeClient:
    def __init__(self, states=None, submit_error=None, render=(1920, 1088), download_error=None):
        self.submits: list[dict] = []
        self.polls: list[str] = []
        self.downloads: list[str] = []
        self.states = list(states or [TaskState("processing", [], 0), TaskState("completed", [f"{CDN}/0.png"], 10)])
        self.submit_error = submit_error
        self.download_error = download_error
        self.render = render

    def submit_image(self, payload):
        self.submits.append(payload)
        if self.submit_error:
            raise self.submit_error
        return f"task_{len(self.submits)}"

    def get_task(self, task_id):
        self.polls.append(task_id)
        state = self.states.pop(0) if len(self.states) > 1 else self.states[0]
        if isinstance(state, Exception):
            raise state
        return state

    def download(self, url, dest: Path):
        self.downloads.append(url)
        if self.download_error:
            raise self.download_error
        Image.new("RGB", self.render, "navy").save(dest, format="PNG")
        return dest


class FakeHandover:
    name = "fake"

    def __init__(self, clock):
        self.clock = clock
        self.published: list[tuple[list[Path], str | None, int | None]] = []
        self.formats: list[tuple[str, ...] | None] = []
        self.max_pixels: list[int | None] = []
        self.released: list[str] = []

    def publish(self, files, *, job_id=None, max_bytes=None, formats=None, max_pixels=None):
        self.published.append((list(files), job_id, max_bytes))
        self.formats.append(formats)
        self.max_pixels.append(max_pixels)
        urls = tuple(f"https://atelier.example.com/webtemp/h1/ref-{i:02d}.png" for i in range(1, len(files) + 1))
        return Publication(handle="h1", urls=urls, expires_at=self.clock() + timedelta(minutes=60))

    def release(self, handle):
        self.released.append(handle)

    def purge_expired(self):
        return 0


@pytest.fixture
def db(settings) -> Database:
    database = Database(settings.data_dir / "atelier.db")
    database.migrate()
    return database


@pytest.fixture
def project(settings) -> Path:
    path = create_project(settings, "Film")
    Image.new("RGB", (64, 64), "red").save(path / "References" / "F1 sheet.png")
    Image.new("RGB", (64, 64), "blue").save(path / "References" / "jacket.png")
    return path


@pytest.fixture
def handover(clock) -> FakeHandover:
    return FakeHandover(clock)


def make_service(settings, db, handover, client, clock, **kwargs) -> JobService:
    return JobService(settings, db, handover, {"reapi": client}, clock, sleep=lambda s: clock.advance(seconds=s), **kwargs)


def request(**overrides) -> JobRequest:
    values = {
        "project": "Film",
        "family": "gpt-image-2.6",
        "variant": "sunburst",
        "channel": "standard",
        "prompt": "F1 at the harbour, night",
        "references": [],
        "aspect": "16:9",
        "tier": "Full HD",
        "options": {},
        "count": 1,
        "estimated_cost": 10_000,
    }
    values.update(overrides)
    return JobRequest(**values)


def run(service: JobService, req: JobRequest | None = None, token: str = "tok-1") -> dict:
    job_id = service.create_job(req or request(), token)
    service.run_job(job_id)
    return service.get_job(job_id)


def restart(service: JobService) -> None:
    """What the app does for the open jobs when it starts, one after the other."""
    for job_id in service.resume_pending("reapi"):
        service.continue_job(job_id)


def cut_off(db: Database, job_id: str) -> None:
    """The app was killed after the first task number was stored."""
    with db.connect() as conn:
        conn.execute("UPDATE jobs SET status = 'submitting' WHERE id = ?", (job_id,))
        conn.execute("INSERT INTO job_tasks (job_id, service, task_id, payload_json, status) "
                     "VALUES (?, 'reapi', 'task_1', '{}', 'processing')", (job_id,))


def wait_final(app, job_id: str) -> dict:
    for _ in range(250):
        job = app.state.jobs.get_job(job_id)
        if job["status"] in FINAL:
            return job
        real_time.sleep(0.02)
    raise AssertionError(f"job {job_id} did not finish")


def said(job: dict) -> dict | None:
    """What the app itself says about the end of the job."""
    return json.loads(job["message_json"]) if job["message_json"] else None


def unsent(job: dict) -> list[tuple[dict | None, str | None]]:
    """The app's message and the words of every image without a task number."""
    return [(said(task), task["error_message"]) for task in job["tasks"] if not task["task_id"]]


def test_happy_path_creates_inbox_original_meta(settings, db, project, handover, clock):
    client = FakeClient()
    job = run(make_service(settings, db, handover, client, clock))

    assert job["status"] == "completed"
    assert job["cost"] == 10_000
    [result] = job["results"]
    with Image.open(project / result["inbox_path"]) as inbox:
        assert (inbox.format, inbox.size) == ("PNG", (1920, 1080))
    with Image.open(project / result["original_path"]) as original:
        assert original.size == (1920, 1088)
    assert result["inbox_path"].startswith("Inbox/") and result["original_path"].startswith("_original/")
    meta = json.loads((project / result["meta_path"]).read_text("utf-8"))
    assert meta["credits"] == 10
    assert (meta["service"], meta["cost_usd"], meta["estimated_cost_usd"]) == ("reapi", 0.01, 0.01)
    assert meta["task_id"] == "task_1"
    assert meta["model_id"] == "gpt-image-2.6-sunburst"
    assert meta["channel"] == "standard"
    assert meta["prompt"] == "F1 at the harbour, night"
    assert meta["target_size"] == [1920, 1080]
    assert meta["render_size"] == [1920, 1088]
    assert "estimated_credits" not in meta
    assert client.submits[0]["size"] == "1920x1088"


def test_status_history_reaches_completed(settings, db, project, handover, clock):
    service = make_service(settings, db, handover, FakeClient(), clock)
    job_id = service.create_job(request(), "tok")
    assert service.get_job(job_id)["status"] == "queued"
    service.run_job(job_id)
    job = service.get_job(job_id)
    assert job["status"] == "completed"
    assert job["finished_at"] is not None
    assert [t["task_id"] for t in job["tasks"]] == ["task_1"]


def test_same_client_token_submits_once(settings, db, project, handover, clock):
    client = FakeClient()
    service = make_service(settings, db, handover, client, clock)
    first = service.create_job(request(), "same")
    second = service.create_job(request(), "same")
    assert first == second
    service.run_job(first)
    service.run_job(second)
    assert len(client.submits) == 1


def test_same_token_same_request_ignores_estimate(settings, db, project, handover, clock):
    service = make_service(settings, db, handover, FakeClient(), clock)
    first = service.create_job(request(estimated_cost=10), "same")
    assert service.create_job(request(estimated_cost=None), "same") == first


@pytest.mark.parametrize("change", [{"prompt": "F1 at the harbour, day"}, {"count": 2}, {"variant": "flare"},
                                    {"options": {"quality": "high"}}, {"references": ["References/a.png"]}])
def test_same_token_other_request_refused(settings, db, project, handover, clock, change):
    # Back button: the browser restores the old token, the user edits the form and sends it again.
    Image.new("RGB", (8, 8)).save(project / "References" / "a.png")
    client = FakeClient()
    service = make_service(settings, db, handover, client, clock)
    service.create_job(request(), "same")
    with pytest.raises(FormAlreadySent):
        service.create_job(request(**change), "same")
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 1


def test_run_job_twice_submits_once(settings, db, project, handover, clock):
    client = FakeClient()
    service = make_service(settings, db, handover, client, clock)
    job_id = service.create_job(request(), "tok")
    service.run_job(job_id)
    service.run_job(job_id)
    assert len(client.submits) == 1


def test_failed_task_records_error(settings, db, project, handover, clock):
    error = ServiceError(200, 80006, "Request violates content policy", "req_9")
    client = FakeClient(states=[TaskState("failed", [], 0, error)])
    job = run(make_service(settings, db, handover, client, clock))
    assert job["status"] == "failed"
    assert (job["error_code"], job["request_id"]) == (80006, "req_9")
    assert "content policy" in job["error_message"]
    assert job["cost"] == 0
    assert job["results"] == []
    assert list((project / "Inbox").iterdir()) == []


def test_submit_error_records_request_id(settings, db, project, handover, clock):
    client = FakeClient(submit_error=ServiceError(400, 20003, "Invalid parameter value: size", "req_4"))
    job = run(make_service(settings, db, handover, client, clock))
    assert job["status"] == "failed"
    assert (job["error_code"], job["request_id"]) == (20003, "req_4")


def test_a_missing_reference_names_its_own_reason(settings, db, project, handover, clock):
    client = FakeClient()
    service = make_service(settings, db, handover, client, clock)
    job_id = service.create_job(request(references=["References/jacket.png"]), "tok")
    (project / "References" / "jacket.png").unlink()
    service.run_job(job_id)
    job = service.get_job(job_id)
    assert (job["status"], job["error_message"], client.submits) == ("failed", None, [])
    assert said(job) == {"key": "job.error.prepare",
                         "cause": {"key": "error.reference_missing", "path": "References/jacket.png"}}


def test_a_job_whose_project_is_gone_is_not_sent(settings, db, project, handover, clock):
    client = FakeClient()
    service = make_service(settings, db, handover, client, clock)
    job_id = service.create_job(request(references=[]), "tok-1")
    shutil.rmtree(project)
    service.run_job(job_id)
    job = service.get_job(job_id)
    assert client.submits == [] and job["status"] == "failed" and not project.exists()
    assert said(job) == {"key": "job.error.prepare", "cause": {"key": "error.project", "name": "Film"}}


def test_a_failure_while_preparing_keeps_its_text(settings, db, project, handover, clock):
    def full(*args, **kwargs):
        raise OSError(28, "No space left on device", "/data/webtemp/x/ref-01.png")

    handover.publish = full
    job = run(make_service(settings, db, handover, FakeClient(), clock), request(references=["References/jacket.png"]))
    assert (job["status"], said(job)) == ("failed", {"key": "job.error.prepare", "cause": {"key": "error.file_system"}})
    assert job["error_message"] == "No space left on device"


def test_a_service_out_of_reach_got_nothing(settings, db, project, handover, clock):
    client = FakeClient(submit_error=ServiceError(0, message="connection failed: refused"))
    job = run(make_service(settings, db, handover, client, clock))
    assert (job["status"], said(job)) == ("failed", {"key": "job.error.not_sent", "service": "reAPI"})
    assert job["error_message"] == "connection failed: refused"


@pytest.mark.parametrize("error, reason, status, key", [
    (ServiceError(0, message="connection failed: [Errno 111] refused"), httpx.ConnectError("[Errno 111] refused"),
     "failed", "job.error.not_sent"),
    (SubmitOutcomeUnknown("no answer from reAPI: [Errno 104] reset"), httpx.ReadError("[Errno 104] reset"),
     "unknown", "job.unknown_hint"),
    (httpx.DecodingError("[Errno 0] odd bytes"), None, "unknown", "job.unknown_hint")])
def test_the_words_of_the_network_library_stay_in_the_log(settings, db, project, handover, clock, caplog, error, reason,
                                                          status, key):
    error.__cause__ = reason
    job = run(make_service(settings, db, handover, FakeClient(submit_error=error), clock))
    assert (job["status"], said(job)) == (status, {"key": key, "service": "reAPI"})
    assert [job["error_message"], *(task["error_message"] for task in job["tasks"])] == [None] * (1 + len(job["tasks"]))
    assert "[Errno" in caplog.text


def test_a_failure_without_a_reason_says_so(settings, db, project, handover, clock):
    client = FakeClient(states=[TaskState("failed", [], 0)])
    job = run(make_service(settings, db, handover, client, clock))
    assert (job["status"], said(job)) == ("failed", {"key": "job.error.no_reason", "service": "reAPI"})
    client.states = [TaskState("failed", [], 0, ServiceError(200, 80006, "", "req_9"))]
    job = run(make_service(settings, db, handover, client, clock), token="tok-2")
    assert said(job)["key"] == "job.error.no_reason" and (job["error_code"], job["request_id"]) == (80006, "req_9")


def test_the_log_names_the_message_the_code_and_the_request(settings, db, project, handover, clock, caplog):
    client = FakeClient(states=[ServiceError(401, None, "invalid api key", "req_9")])
    job = run(make_service(settings, db, handover, client, clock))
    [line] = [text for text in caplog.messages if "job.error.status_refused" in text]
    assert job["error_code"] == 401  # the service gave no code of its own
    assert all(text in line for text in (job["id"], "invalid api key", "401", "req_9"))


def test_unknown_submit_outcome_not_retried(settings, db, project, handover, clock):
    client = FakeClient(submit_error=SubmitOutcomeUnknown("read timeout"))
    job = run(make_service(settings, db, handover, client, clock))
    assert job["status"] == "unknown"
    assert len(client.submits) == 1
    assert client.polls == []


def test_no_auto_retry_on_429(settings, db, project, handover, clock):
    client = FakeClient(submit_error=ServiceError(429, 50001, "Rate limit exceeded", retry_after=5))
    job = run(make_service(settings, db, handover, client, clock))
    assert job["status"] == "failed"
    assert job["error_code"] == 50001
    assert len(client.submits) == 1


def test_resume_polls_without_resubmit(settings, db, project, handover, clock):
    service = make_service(settings, db, handover, FakeClient(), clock)
    job_id = service.create_job(request(), "tok")
    # State left behind by a restart while the task was processing: submitted, not yet polled to the end.
    with db.connect() as conn:
        conn.execute("UPDATE jobs SET status = 'processing' WHERE id = ?", (job_id,))
        conn.execute(
            "INSERT INTO job_tasks (job_id, service, task_id, payload_json, status) VALUES (?, 'reapi', 'task_1', '{}', 'processing')",
            (job_id,),
        )

    after_restart = FakeClient(states=[TaskState("completed", [f"{CDN}/0.png"], 10)])
    restart(make_service(settings, db, handover, after_restart, clock))

    job = service.get_job(job_id)
    assert job["status"] == "completed"
    assert after_restart.submits == []
    assert after_restart.polls == ["task_1"]
    assert len(job["results"]) == 1


def test_submitting_without_task_id_becomes_unknown(settings, db, project, handover, clock):
    service = make_service(settings, db, handover, FakeClient(), clock)
    job_id = service.create_job(request(), "tok")
    with db.connect() as conn:
        conn.execute("UPDATE jobs SET status = 'submitting' WHERE id = ?", (job_id,))
    assert service.resume_pending("reapi") == []
    job = service.get_job(job_id)
    assert (job["status"], said(job)) == ("unknown", {"key": "job.error.interrupted", "service": "reAPI"})


def test_images_without_a_task_after_a_restart_end_as_failed(settings, db, project, handover, clock):
    service = make_service(settings, db, handover, FakeClient(), clock)
    job_id = service.create_job(request(family="nano-banana-3", variant="", count=3,
                                        references=["References/jacket.png"]), "tok")
    with db.connect() as conn:
        conn.execute("UPDATE jobs SET status = 'submitting' WHERE id = ?", (job_id,))
        conn.execute("INSERT INTO job_tasks (job_id, service, task_id, payload_json, status) "
                     "VALUES (?, 'reapi', 'task_1', '{}', 'processing')", (job_id,))
    after_restart = FakeClient(states=[TaskState("completed", [f"{CDN}/0.png"], 10)])
    restart(make_service(settings, db, handover, after_restart, clock))
    job = service.get_job(job_id)
    assert after_restart.submits == [] and after_restart.polls == ["task_1"]
    assert [task["status"] for task in job["tasks"]] == ["completed", "failed", "failed"]
    assert unsent(job) == [(INTERRUPTED, None), (NOT_SENT, None)]
    assert len(job["results"]) == 1 and job["error_message"] is None
    assert said(job) == {"key": "job.partly_failed", "failed": 2, "total": 3,
                         "cause": {"key": "job.error.interrupted", "service": "reAPI"}}


def test_images_of_a_removed_model_are_named_after_a_restart(settings, db, project, handover, clock, monkeypatch):
    service = make_service(settings, db, handover, FakeClient(), clock)
    job_id = service.create_job(request(**FOUR), "tok")
    cut_off(db, job_id)
    monkeypatch.setattr(jobs_module, "get_adapter", lambda *args: (_ for _ in ()).throw(ValueError("unknown model")))
    restart(make_service(settings, db, handover, ByTask(task_1=done(1)), clock))
    job = service.get_job(job_id)
    assert [(task["task_id"], task["payload_json"]) for task in job["tasks"][1:]] == [(None, "{}")] * 3
    assert (job["status"], numbers(job)) == ("completed", [1])
    assert said(job) == {"key": "job.partly_failed", "failed": 3, "total": 4, "cause": INTERRUPTED}


@pytest.mark.parametrize("error,refused", [
    (ServiceError(410, "model_retired", "This model is retired."), True),
    (ServiceError(200, 80007, "The model `veo3.1-fast` is no longer available. Please choose another model."), True),
    (ServiceError(400, "bad_request", '"model" gpt-image-2.6-sunburst-beta is not catalogued'), True),
    (ServiceError(400, "bad_request", "Reference image 1 is no longer available"), False),
    (ServiceError(200, 80007, "Invalid parameter: size"), False),
    (ServiceError(402, "insufficient_credits", "Not enough credits"), False),
])
def test_a_model_that_the_service_no_longer_offers(settings, db, project, handover, clock, error, refused):
    client = FakeClient(submit_error=error)
    service = make_service(settings, db, handover, client, clock)
    model = ("reapi", "gpt-image-2.6", "sunburst", "standard")
    assert not service.model_refused(*model)
    assert run(service)["error_code"] == error.code
    assert service.model_refused(*model) is refused
    assert not service.model_refused("reapi", "gpt-image-2.6", "sunburst", "official")
    assert not service.model_refused("kie", "gpt-image-2.6", "sunburst", "standard")
    client.submit_error = None
    clock.advance(seconds=1)
    assert run(service, token="tok-2")["status"] == "completed" and not service.model_refused(*model)


@pytest.mark.parametrize("error", [SubmitOutcomeUnknown("no answer"), RuntimeError("closed")])
def test_check_again_names_the_images_after_a_lost_answer(settings, db, project, handover, clock, error):
    client = FakeClient(states=[TaskState("completed", [f"{CDN}/0.png"], 10)])
    submit = client.submit_image

    def second_is_lost(payload):
        if client.submits:
            raise error
        return submit(payload)

    client.submit_image = second_is_lost
    service = make_service(settings, db, handover, client, clock)
    job = run(service, request(family="nano-banana-3", variant="", count=4))
    lost = {"key": "job.unknown_hint", "service": "reAPI"}
    assert (job["status"], said(job), job["error_message"]) == ("unknown", lost, str(error))
    assert unsent(job) == [(lost, str(error)), (NOT_SENT, None), (NOT_SENT, None)]
    assert service.recheck(job["id"])
    job = service.get_job(job["id"])
    assert (job["status"], len(job["results"])) == ("completed", 1)
    assert said(job) == {"key": "job.partly_failed", "failed": 3, "total": 4, "cause": lost}
    assert job["error_message"] == str(error)


def test_only_the_first_image_of_a_lost_first_answer_may_have_been_sent(settings, db, project, handover, clock):
    client = FakeClient(submit_error=SubmitOutcomeUnknown("no answer"))
    service = make_service(settings, db, handover, client, clock)
    job = run(service, request(**FOUR))
    assert (job["status"], unsent(job)) == ("unknown", [(LOST, "no answer")] + [(NOT_SENT, None)] * 3)
    assert not service.can_recheck(job)
    job_id = service.create_job(request(**FOUR), "tok-2")
    with db.connect() as conn:
        conn.execute("UPDATE jobs SET status = 'submitting' WHERE id = ?", (job_id,))
    assert make_service(settings, db, handover, client, clock).resume_pending("reapi") == []
    job = service.get_job(job_id)
    assert (job["status"], said(job)) == ("unknown", INTERRUPTED)
    assert unsent(job) == [(INTERRUPTED, None)] + [(NOT_SENT, None)] * 3


def test_interrupted_before_submit_becomes_failed(settings, db, project, handover, clock):
    client = FakeClient()
    service = make_service(settings, db, handover, client, clock)
    job_id = service.create_job(request(), "tok")
    with db.connect() as conn:
        conn.execute("UPDATE jobs SET status = 'publishing' WHERE id = ?", (job_id,))
    service.resume_pending("reapi")
    job = service.get_job(job_id)
    assert (job["status"], said(job)) == ("failed", {"key": "job.error.interrupted_before"})
    assert client.submits == []


def test_n2_creates_two_results(settings, db, project, handover, clock):
    client = FakeClient(states=[TaskState("completed", [f"{CDN}/0.png", f"{CDN}/1.png"], 20)])
    job = run(make_service(settings, db, handover, client, clock), request(count=2))
    assert job["status"] == "completed"
    assert client.submits[0]["n"] == 2
    assert len(job["results"]) == 2
    names = {Path(r["inbox_path"]).name for r in job["results"]}
    assert len(names) == 2


def test_references_published_and_released(settings, db, project, handover, clock):
    client = FakeClient()
    refs = ["References/F1 sheet.png", "References/jacket.png"]
    job = run(make_service(settings, db, handover, client, clock), request(references=refs))
    assert job["status"] == "completed"
    [(files, job_id, max_bytes)] = handover.published
    assert [f.name for f in files] == ["F1 sheet.png", "jacket.png"]
    assert job_id == job["id"]
    assert max_bytes == 50 * 1024 * 1024
    assert client.submits[0]["image_urls"] == [
        "https://atelier.example.com/webtemp/h1/ref-01.png",
        "https://atelier.example.com/webtemp/h1/ref-02.png",
    ]
    assert handover.released == ["h1"]
    meta = json.loads((project / job["results"][0]["meta_path"]).read_text("utf-8"))
    assert meta["references"] == refs


@pytest.mark.parametrize("family,variant,formats,max_pixels", [
    ("doubao-seedream-5-0-lite", "", ("png", "jpg"), 36_000_000),
    ("gpt-image-2.6", "sunburst", None, None),
    ("kling-image-4-0", "", ("png", "jpg"), None),
])
def test_job_passes_reference_formats(settings, db, project, handover, clock, family, variant, formats, max_pixels):
    job = run(make_service(settings, db, handover, FakeClient(), clock),
              request(family=family, variant=variant, references=["References/F1 sheet.png"]))
    assert job["status"] == "completed"
    assert handover.formats == [formats]
    assert handover.max_pixels == [max_pixels]


@pytest.mark.parametrize("sizes,share", [([7], 11), ([12], 11), ([7, 1, 1], 11), ([9, 1, 9], 5), ([6, 6], 5), ([1, 20], 10)])
def test_large_references_get_what_the_small_ones_leave(sizes, share):
    assert share_of(sizes, 11) == share
    assert sum(min(size, share) for size in sizes) <= 11


def test_references_share_the_limit_for_all_together(settings, db, project, handover, clock):
    refs = ["References/F1 sheet.png", "References/jacket.png"]
    for name in refs:
        with (project / name).open("ab") as file:
            file.write(b"0" * 7 * 1024 * 1024)
    run(make_service(settings, db, handover, FakeClient(), clock), request(family="muse-image-2", variant="", references=refs))
    assert [max_bytes for _, _, max_bytes in handover.published] == [11 * 1024 * 1024 // 2]


def test_references_kept_when_delete_on_complete_off(tmp_path, clock, handover):
    settings = make_settings(tmp_path, webtemp_delete_on_complete=False)
    db = Database(settings.data_dir / "atelier.db")
    db.migrate()
    project = create_project(settings, "Film")
    Image.new("RGB", (8, 8)).save(project / "References" / "a.png")
    run(make_service(settings, db, handover, FakeClient(), clock), request(references=["References/a.png"]))
    assert handover.released == []


def test_references_kept_when_outcome_unknown(settings, db, project, handover, clock):
    client = FakeClient(submit_error=SubmitOutcomeUnknown("timeout"))
    run(make_service(settings, db, handover, client, clock), request(references=["References/jacket.png"]))
    assert handover.released == []  # the task may exist and still fetch them


@pytest.mark.parametrize("ref", ["../outside.png", "/etc/passwd", "References/missing.png", "References"])
def test_create_job_rejects_bad_references(settings, db, project, handover, clock, ref):
    service = make_service(settings, db, handover, FakeClient(), clock)
    with pytest.raises(ValueError):
        service.create_job(request(references=[ref]), "tok")


def test_create_job_rejects_unknown_project(settings, db, project, handover, clock):
    with pytest.raises(ValueError):
        make_service(settings, db, handover, FakeClient(), clock).create_job(request(project="Nope"), "tok")


def test_create_job_validates_spec_before_anything_runs(settings, db, project, handover, clock):
    service = make_service(settings, db, handover, FakeClient(), clock)
    with pytest.raises(ValueError):
        service.create_job(request(prompt=""), "tok")
    with pytest.raises(ValueError):
        service.create_job(request(tier="8K"), "tok2")
    assert handover.published == []


def test_poll_errors_are_tolerated(settings, db, project, handover, clock):
    states = [ServiceError(503, None, "unavailable"), TaskState("completed", [f"{CDN}/0.png"], 10)]
    job = run(make_service(settings, db, handover, FakeClient(states=states), clock))
    assert job["status"] == "completed"


def test_poll_gives_up_as_unknown(settings, db, project, handover, clock):
    client = FakeClient(states=[TaskState("processing", [], 0)])
    job = run(make_service(settings, db, handover, client, clock, max_poll_seconds=30))
    assert (job["status"], said(job)) == ("unknown", {"key": "job.error.timeout", "service": "reAPI", "minutes": 0})
    assert len(client.submits) == 1


def test_download_failure_marks_failed_with_task_id(settings, db, project, handover, clock, caplog):
    client = FakeClient(states=[TaskState("completed", [f"{CDN}/0.png"], 10)], download_error=ServiceError(0, None, "reset"))
    job = run(make_service(settings, db, handover, client, clock))
    assert job["status"] == "failed"
    assert job["cost"] == 10_000
    assert said(job) == {"key": "job.error.download", "failed": 1, "total": 1, "cause": NO_CONNECTION}
    assert job["error_message"] is None and "reset" in caplog.text
    assert job["tasks"][0]["task_id"] == "task_1"


@pytest.mark.parametrize("error, reason, text", [
    (httpx.TooManyRedirects("Exceeded maximum allowed redirects."), NO_CONNECTION, None),
    (httpx.InvalidURL("Invalid port: 'x'"), NO_CONNECTION, None),
    (ServiceError(200, message="download larger than 5 bytes"), None, "download larger than 5 bytes"),
    (PermissionError(13, "Permission denied", "/data/Film/_original/.a.download.partial"),
     {"key": "error.file_system"}, "Permission denied")])
def test_the_reason_for_a_missing_file(settings, db, project, handover, clock, caplog, error, reason, text):
    client = FakeClient(states=[done(1)], download_error=error)
    job = run(make_service(settings, db, handover, client, clock))
    assert (job["status"], said(job).get("cause"), job["error_message"]) == ("failed", reason, text)
    assert str(error) in caplog.text


def test_a_folder_that_refuses_the_image_is_named_as_the_reason(settings, db, project, handover, clock, monkeypatch):
    def refuse(img, path):
        raise PermissionError(13, "Permission denied", str(path))

    client = FakeClient(states=[done(1)])
    service = make_service(settings, db, handover, client, clock)
    with monkeypatch.context() as patch:
        patch.setattr(jobs_module, "save_png", refuse)
        job = run(service)
    assert (job["status"], job["error_message"]) == ("failed", "Permission denied")
    assert said(job) == {"key": "job.error.download", "failed": 1, "total": 1, "cause": {"key": "error.file_system"}}
    assert service.recheck(job["id"])
    job = service.get_job(job["id"])
    assert (job["status"], numbers(job), job["error_message"]) == ("completed", [1], None)


def test_a_result_that_is_no_image_is_named(settings, db, project, handover, clock):
    client = FakeClient(states=[done(1)])
    client.download = lambda url, dest: dest.write_bytes(b"<html>")
    job = run(make_service(settings, db, handover, client, clock))
    assert (job["status"], job["error_message"]) == ("failed", None)
    assert said(job)["cause"] == {"key": "error.upload_not_media", "name": f"{job['id'][:8]}_1"}
    assert not list((project / "_original").iterdir())


def test_poll_interval_is_two_seconds(settings, db, project, handover, clock):
    waits: list[float] = []
    client = FakeClient()
    service = JobService(settings, db, handover, {"reapi": client}, clock, sleep=waits.append)
    run(service)
    assert waits and all(wait == 2.0 for wait in waits)


def test_write_meta_is_utf8_json(tmp_path):
    path = tmp_path / "m.json"
    write_meta(path, {"prompt": "Gölge über İstanbul"})
    assert json.loads(path.read_text("utf-8")) == {"prompt": "Gölge über İstanbul"}
    assert [p.name for p in tmp_path.iterdir()] == ["m.json"]


def test_stop_leaves_job_processing_for_resume(settings, db, project, handover, clock):
    client = FakeClient(states=[TaskState("processing", [], 0)])
    service = JobService(settings, db, handover, {"reapi": client}, clock)
    service.sleep = lambda seconds: service.stop()  # shutdown arrives during the first wait
    job = run(service)
    assert job["status"] == "processing"
    assert job["finished_at"] is None
    assert len(client.submits) == 1


def test_stop_ends_the_waits_of_a_client(settings, db, handover, clock):
    stopped = []
    client = FakeClient()
    client.stop = lambda: stopped.append(True)
    JobService(settings, db, handover, {"reapi": client, "kie": FakeClient(), "beatapi": None}, clock).stop()
    assert stopped == [True]


class FullDisk:
    """Lets the next `left` connections to the database fail."""

    def __init__(self, db: Database, monkeypatch) -> None:
        self.left, connect = 0, db.connect

        @contextmanager
        def refusing():
            if self.left:
                self.left -= 1
                raise sqlite3.OperationalError("database or disk is full")
            with connect() as conn:
                yield conn

        monkeypatch.setattr(db, "connect", refusing)

    def after(self, call, refused: float = float("inf")):
        """`call`, after which the next `refused` connections fail."""
        def called(*args):
            answer = call(*args)
            self.left = refused
            return answer
        return called


@pytest.fixture
def disk(db, monkeypatch) -> FullDisk:
    return FullDisk(db, monkeypatch)


def test_an_error_of_the_file_system_names_no_folder_of_the_server(settings, db, project, handover, clock):
    client = FakeClient(states=[PermissionError(13, "Permission denied", "/data/state")])
    job = run(make_service(settings, db, handover, client, clock))
    assert (job["status"], job["error_message"]) == ("unknown", "Permission denied")
    assert said(job) == {"key": "job.error.unexpected", "cause": {"key": "error.file_system"}}


def test_a_write_the_database_refuses_is_repeated(settings, db, project, handover, clock, disk, caplog):
    client = FakeClient()
    client.submit_image = disk.after(client.submit_image, 3)
    job = run(make_service(settings, db, handover, client, clock))
    assert (job["status"], len(job["results"]), len(client.submits)) == ("completed", 1, 1)
    [line] = [record for record in caplog.records if "disk is full" in record.getMessage()]
    assert line.levelname == "WARNING" and f"job {job['id']}: reAPI task task_1" in line.getMessage()


@pytest.mark.parametrize("stored", [0, 1])
def test_a_task_number_that_cannot_be_stored_is_named(settings, db, project, handover, clock, stored):
    with db.connect() as conn:
        conn.execute(f"""CREATE TRIGGER refuse BEFORE INSERT ON job_tasks
                         WHEN (SELECT COUNT(*) FROM job_tasks) >= {stored} BEGIN SELECT RAISE(ABORT, 'no'); END""")
    client = FakeClient(states=[TaskState("completed", [f"{CDN}/0.png"], 10)])
    service = make_service(settings, db, handover, client, clock)
    job = run(service, request(family="nano-banana-3", variant="", count=3, references=["References/jacket.png"]))
    assert job["status"] == "unknown" and len(client.submits) == stored + 1
    assert said(job) == {"key": "job.error.not_stored", "service": "reAPI", "task": f"task_{stored + 1}"}
    assert service.can_recheck(job) == bool(stored) and handover.released == []


def test_an_unexpected_error_while_polling_can_be_checked_again(settings, db, project, handover, clock):
    client = FakeClient(states=[RuntimeError("odd answer")])
    service = make_service(settings, db, handover, client, clock)
    job = run(service)
    assert (job["status"], said(job)) == ("unknown", {"key": "job.error.unexpected"})
    assert job["error_message"] == "odd answer"
    client.states = [TaskState("completed", [f"{CDN}/0.png"], 10)]
    assert service.recheck(job["id"])
    job = service.get_job(job["id"])
    assert (job["status"], said(job), len(job["results"]), len(client.submits)) == ("completed", None, 1, 1)


def test_an_error_while_releasing_keeps_the_job_done(settings, db, project, handover, clock, monkeypatch):
    service = make_service(settings, db, handover, FakeClient(), clock)
    job_id = service.create_job(request(), "tok")
    read, release = service.get_job, service._release

    def unreadable(job_id):
        raise sqlite3.OperationalError("unable to open database file")

    def release_unread(job_id):
        monkeypatch.setattr(service, "get_job", unreadable)
        release(job_id)

    monkeypatch.setattr(service, "_release", release_unread)
    service.run_job(job_id)
    assert read(job_id)["status"] == "completed"


def test_stop_while_the_database_refuses_leaves_the_job(settings, db, project, handover, clock, disk):
    client = FakeClient()
    client.submit_image = disk.after(client.submit_image)
    service = JobService(settings, db, handover, {"reapi": client}, clock, poll_interval=60)
    job_id = service.create_job(request(), "tok")
    worker = threading.Thread(target=service.run_job, args=(job_id,), daemon=True)
    worker.start()
    while not client.submits or disk.left != float("inf"):
        worker.join(0.01)
    service.stop()
    worker.join(timeout=5)
    assert not worker.is_alive()
    disk.left = 0
    assert service.get_job(job_id)["status"] == "submitting"


def test_the_last_try_at_stop_still_stores_the_task_number(settings, db, project, handover, clock, disk):
    client = FakeClient()
    client.submit_image = disk.after(client.submit_image, 1)
    service = JobService(settings, db, handover, {"reapi": client}, clock)
    service.sleep = lambda seconds: service.stop()
    assert [task["task_id"] for task in run(service)["tasks"]] == ["task_1"]


def test_a_database_that_stays_full_leaves_the_job_for_the_next_start(settings, db, project, handover, clock, disk, caplog):
    client = FakeClient(states=[TaskState("completed", [f"{CDN}/0.png"], 10)])
    client.get_task = disk.after(client.get_task)
    service = make_service(settings, db, handover, client, clock, max_poll_seconds=30)
    job_id = service.create_job(request(), "tok")
    service.run_job(job_id)
    disk.left = 0
    assert service.get_job(job_id)["status"] == "processing"
    assert f"job {job_id} stays open until the next start" in caplog.text
    after_restart = FakeClient(states=[TaskState("completed", [f"{CDN}/0.png"], 10)])
    restart(make_service(settings, db, handover, after_restart, clock))
    job = service.get_job(job_id)
    assert (job["status"], len(job["results"]), after_restart.submits) == ("completed", 1, [])


def test_a_job_starts_once_the_database_writes_again(settings, db, project, handover, clock, disk):
    client = FakeClient()
    service = make_service(settings, db, handover, client, clock)
    job_id = service.create_job(request(), "tok")
    disk.left = 3
    service.run_job(job_id)
    assert service.get_job(job_id)["status"] == "completed" and len(client.submits) == 1


def test_a_second_start_never_ends_a_running_job(settings, db, project, handover, clock, disk):
    client = FakeClient()
    service = make_service(settings, db, handover, client, clock, max_poll_seconds=10)
    job_id = service.create_job(request(), "tok")

    def second_start(payload):
        disk.left = 20
        service.run_job(job_id)
        disk.left = 0
        return "task_1"

    client.submit_image = second_start
    service.run_job(job_id)
    assert service.get_job(job_id)["status"] == "completed"


def paused(client, name: str) -> tuple[threading.Event, threading.Event]:
    """`name` of the client waits: the first event says that it was called, the second lets it go on."""
    called, go_on, answer = threading.Event(), threading.Event(), getattr(client, name)

    def wait(*args):
        called.set()
        go_on.wait(10)
        return answer(*args)

    setattr(client, name, wait)
    return called, go_on


@pytest.mark.parametrize("step", ["get_task", "download"])
def test_two_workers_never_have_the_same_job(settings, db, project, handover, clock, step):
    client = FakeClient(states=[done(1)])
    service = make_service(settings, db, handover, client, clock)
    job_id = service.create_job(request(), "tok")
    cut_off(db, job_id)
    called, go_on = paused(client, step)
    first = threading.Thread(target=service.continue_job, args=(job_id,), daemon=True)
    first.start()
    assert called.wait(5)
    second = threading.Thread(target=service.continue_job, args=(job_id,), daemon=True)
    second.start()
    second.join(1)
    waits = second.is_alive()
    go_on.set()
    first.join(10)
    second.join(10)
    job = service.get_job(job_id)
    assert not waits and (client.polls, client.downloads) == (["task_1"], [f"{CDN}/1.png"])
    assert (job["status"], said(job), numbers(job)) == ("completed", None, [1])


def test_a_worker_that_comes_late_leaves_the_ended_job(settings, db, project, handover, clock):
    client = FakeClient(states=[done(1)])
    service = make_service(settings, db, handover, client, clock)
    job = run(service)
    client.states = [ServiceError(401, None, "invalid api key")]
    service.continue_job(job["id"])
    assert service.get_job(job["id"]) == job and client.polls == ["task_1"]


def test_a_job_ended_while_the_app_starts_stays_ended(settings, db, project, handover, clock, monkeypatch):
    service = make_service(settings, db, handover, FakeClient(states=[done(1)]), clock)
    job_id = service.create_job(request(), "tok")
    cut_off(db, job_id)
    with db.connect() as conn:
        conn.execute("UPDATE jobs SET status = 'processing' WHERE id = ?", (job_id,))
    transition = service._transition
    monkeypatch.setattr(service, "_transition", lambda *args: (service.continue_job(job_id), transition(*args))[1])
    assert service.resume_pending("reapi") == [] and service.get_job(job_id)["status"] == "completed"


def test_check_again_waits_for_the_end_of_the_worker(settings, db, project, handover, clock):
    client = ByTask(task_1=done(1))
    client.gone = {f"{CDN}/1.png"}
    service = make_service(settings, db, handover, client, clock)
    release, claims = handover.release, []
    handover.release = lambda handle: (claims.append(service.claim_recheck(job_id)), release(handle))
    job_id = service.create_job(request(references=["References/jacket.png"]), "tok")
    service.run_job(job_id)
    assert claims == [False] and service.get_job(job_id)["status"] == "failed"
    client.gone.clear()
    assert service.recheck(job_id) and numbers(service.get_job(job_id)) == [1]


def test_a_picture_that_waited_for_a_slot_is_left_to_the_next_start(settings, db, project, handover, clock):
    client = FakeClient(states=[done(1)])
    service = make_service(settings, db, handover, client, clock)
    fetched, go_on = paused(client, "download")
    job_id = service.create_job(request(), "tok")
    worker = threading.Thread(target=service.run_job, args=(job_id,), daemon=True)
    with service._picture_slots, service._picture_slots:
        worker.start()
        assert fetched.wait(5)
        go_on.set()
        real_time.sleep(0.1)
        service.stop()
    worker.join(5)
    job = service.get_job(job_id)
    assert not worker.is_alive() and (job["status"], job["results"]) == ("downloading", [])
    assert list((project / "Inbox").iterdir()) == []
    restart(make_service(settings, db, handover, client, clock))
    assert numbers(service.get_job(job_id)) == [1] and len(client.submits) == 1


def test_references_that_waited_for_a_slot_are_not_published(settings, db, project, handover, clock):
    client = FakeClient()
    service = make_service(settings, db, handover, client, clock)
    job_id = service.create_job(request(references=["References/jacket.png"]), "tok")
    worker = threading.Thread(target=service.run_job, args=(job_id,), daemon=True)
    with service._picture_slots, service._picture_slots:
        worker.start()
        real_time.sleep(0.1)
        service.stop()
    worker.join(5)
    assert not worker.is_alive() and (handover.published, client.submits) == ([], [])
    assert service.get_job(job_id)["status"] == "publishing"


def test_an_error_during_the_shutdown_leaves_the_job(settings, db, project, handover, clock):
    client = FakeClient()
    service = make_service(settings, db, handover, client, clock)

    def closed(task_id):
        service.stop()
        raise RuntimeError("Cannot send a request, as the client has been closed.")

    client.get_task = closed
    job = run(service)
    assert (job["status"], job["message_json"], job["finished_at"]) == ("processing", None, None)


def test_a_download_cut_off_by_the_shutdown_leaves_the_job(settings, db, project, handover, clock):
    client = FakeClient(states=[TaskState("completed", [f"{CDN}/0.png"], 10)])
    service = make_service(settings, db, handover, client, clock)

    def closed(url, dest):
        service.stop()
        raise RuntimeError("Cannot send a request, as the client has been closed.")

    client.download = closed
    job = run(service)
    assert (job["status"], job["message_json"], job["finished_at"]) == ("downloading", None, None)


def test_nothing_is_sent_once_the_app_stops(settings, db, project, handover, clock):
    client = FakeClient()
    service = make_service(settings, db, handover, client, clock)
    publish = handover.publish
    handover.publish = lambda *args, **kwargs: (publish(*args, **kwargs), service.stop())[0]
    job = run(service, request(references=["References/jacket.png"]))
    assert (job["status"], client.submits) == ("publishing", [])
    make_service(settings, db, handover, client, clock).resume_pending("reapi")
    assert said(service.get_job(job["id"])) == {"key": "job.error.interrupted_before"}


def test_stop_between_two_images_sends_no_more(settings, db, project, handover, clock):
    client = ByTask(task_1=done(1))
    service = make_service(settings, db, handover, client, clock)
    submit = client.submit_image
    client.submit_image = lambda payload: (service.stop(), submit(payload))[1]
    job = run(service, request(**FOUR))
    assert (job["status"], job["message_json"], len(client.submits)) == ("processing", None, 1)
    restart(make_service(settings, db, handover, client, clock))
    job = service.get_job(job["id"])
    assert (job["status"], numbers(job), len(client.submits)) == ("completed", [1], 1)
    assert said(job) == {"key": "job.partly_failed", "failed": 3, "total": 4,
                         "cause": {"key": "job.error.interrupted_rest"}}


@pytest.mark.parametrize("sent", [0, 2])
def test_a_client_that_stops_before_sending_leaves_the_job_to_the_next_start(settings, db, project, handover, clock, sent):
    client = ByTask(task_1=done(1), task_2=done(2))
    service = make_service(settings, db, handover, client, clock)
    submit = client.submit_image

    def wait_for_a_slot(payload):
        if len(client.submits) == sent:
            service.stop()
            raise ServiceError(0, message="the app stopped before sending")
        return submit(payload)

    client.submit_image = wait_for_a_slot
    job = run(service, request(**FOUR))
    assert (job["status"], job["message_json"]) == ("processing" if sent else "publishing", None)
    restart(make_service(settings, db, handover, client, clock))
    job = service.get_job(job["id"])
    assert (len(client.submits), numbers(job), job["error_message"]) == (sent, [1, 2][:sent], None)
    rest = {"key": "job.partly_failed", "failed": 2, "total": 4, "cause": {"key": "job.error.interrupted_rest"}}
    assert (job["status"], said(job)) == (("completed", rest) if sent else ("failed", NOT_SENT))


def test_stop_right_before_the_first_image_sends_nothing(settings, db, project, handover, clock, monkeypatch):
    client = FakeClient()
    service = make_service(settings, db, handover, client, clock)
    update = service._update

    def stop_after(job_id, **values):
        update(job_id, **values)
        if values == {"status": "submitting"}:
            service.stop()

    monkeypatch.setattr(service, "_update", stop_after)
    job = run(service, request(**FOUR))
    assert (job["status"], client.submits, job["tasks"]) == ("publishing", [], [])
    restart(make_service(settings, db, handover, client, clock))
    job = service.get_job(job["id"])
    assert (job["status"], said(job)) == ("failed", {"key": "job.error.interrupted_before"})


def test_stop_wakes_default_sleep(settings, db, project, handover, clock):
    service = JobService(settings, db, handover, {"reapi": FakeClient(states=[TaskState("processing", [], 0)])}, clock,
                         poll_interval=60)
    job_id = service.create_job(request(), "tok")
    worker = threading.Thread(target=service.run_job, args=(job_id,), daemon=True)
    worker.start()
    service.stop()
    worker.join(timeout=5)
    assert not worker.is_alive()


def test_app_resumes_pending_jobs_at_startup(settings, clock):
    save_key(settings, "reapi", "sk-test")
    db = Database(settings.data_dir / "atelier.db")
    db.migrate()
    create_project(settings, "Film")
    seed = JobService(settings, db, FakeHandover(clock), {"reapi": FakeClient()}, clock)
    job_id = seed.create_job(request(), "tok")
    with db.connect() as conn:
        conn.execute("UPDATE jobs SET status = 'processing' WHERE id = ?", (job_id,))
        conn.execute(
            "INSERT INTO job_tasks (job_id, service, task_id, payload_json, status) VALUES (?, 'reapi', 'task_1', '{}', 'processing')",
            (job_id,),
        )
    client = FakeClient(states=[TaskState("completed", [f"{CDN}/0.png"], 10)])
    with signed_in(create_app(settings, clock, connections={"reapi": (client, None)})) as test_client:
        jobs = test_client.app.state.jobs
        for _ in range(100):
            if jobs.get_job(job_id)["status"] == "completed":
                break
            real_time.sleep(0.05)
    assert jobs.get_job(job_id)["status"] == "completed"
    assert client.submits == []


@pytest.mark.parametrize("fails", [False, True])
def test_after_a_restart_no_job_waits_for_another(settings, clock, fails):
    db = Database(settings.data_dir / "atelier.db")
    db.migrate()
    create_project(settings, "Film")
    seed = JobService(settings, db, FakeHandover(clock), {"reapi": FakeClient()}, clock)
    first, *others = ids = [seed.create_job(request(), f"tok-{number}") for number in range(3)]
    with db.connect() as conn:
        conn.execute("UPDATE jobs SET status = 'processing'")
        conn.executemany("INSERT INTO job_tasks (job_id, service, task_id, payload_json, status) "
                         "VALUES (?, 'reapi', ?, '{}', 'processing')", [(job_id, job_id) for job_id in ids])
    asked, go_on = threading.Event(), threading.Event()
    client = FakeClient(states=[done(1)])
    answer = client.get_task

    def get_task(task_id):
        if task_id == first:
            asked.set()
            if fails:
                raise RuntimeError("odd answer")
            go_on.wait(20)
        return answer(task_id)

    client.get_task = get_task
    with signed_in(create_app(settings, clock, connections={"reapi": (client, None)})) as test_client:
        jobs = test_client.app.state.jobs
        try:
            assert asked.wait(5)
            for job_id in others:
                assert wait_final(test_client.app, job_id)["status"] == "completed"
            assert fails or jobs.get_job(first)["status"] == "processing"
        finally:
            go_on.set()
        assert wait_final(test_client.app, first)["status"] == ("unknown" if fails else "completed")
    assert client.submits == []


def test_two_pictures_are_converted_at_a_time(settings, db, project, handover, clock, monkeypatch):
    lock, busy, most = threading.Lock(), [0], [0]

    def counted(call):
        def wrapped(*args, **kwargs):
            with lock:
                busy[0] += 1
                most[0] = max(most[0], busy[0])
            real_time.sleep(0.02)
            try:
                return call(*args, **kwargs)
            finally:
                with lock:
                    busy[0] -= 1
        return wrapped

    monkeypatch.setattr(jobs_module, "image_extension", counted(jobs_module.image_extension))
    monkeypatch.setattr(jobs_module, "save_png", counted(jobs_module.save_png))
    handover.publish = counted(handover.publish)
    client = FakeClient(states=[done(1)])
    task_ids = iter(range(6))
    client.submit_image = lambda payload: f"task_{next(task_ids)}"
    service = JobService(settings, db, handover, {"reapi": client}, clock)
    ids = [service.create_job(request(references=["References/jacket.png"]), f"tok-{number}") for number in range(6)]
    workers = [threading.Thread(target=service.run_job, args=(job_id,)) for job_id in ids]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(20)
    assert [service.get_job(job_id)["status"] for job_id in ids] == ["completed"] * 6
    assert most[0] == 2


def test_active_count(settings, db, project, handover, clock):
    service = make_service(settings, db, handover, FakeClient(), clock)
    assert service.active_count("reapi") == 0
    first = service.create_job(request(), "tok-a")
    service.create_job(request(), "tok-b")
    assert service.active_count("reapi") == 2
    service.run_job(first)
    assert service.active_count("reapi") == 1


def test_rejected_key_while_polling_stops_at_once(settings, db, project, handover, clock):
    client = FakeClient(states=[ServiceError(401, 10001, "invalid api key", "req_9")])
    service = make_service(settings, db, handover, client, clock)
    job = run(service)
    assert job["status"] == "unknown"
    assert said(job) == {"key": "job.error.status_refused", "service": "reAPI"}
    assert (job["error_code"], job["error_message"], job["request_id"]) == (10001, "invalid api key", "req_9")
    assert len(client.polls) == 1
    assert len(client.submits) == 1


def test_recheck_downloads_after_failed_download(settings, db, project, handover, clock):
    client = FakeClient(states=[TaskState("completed", [f"{CDN}/0.png"], 10)], download_error=ServiceError(0, message="reset"))
    service = make_service(settings, db, handover, client, clock)
    job = run(service)
    assert job["status"] == "failed"
    client.download_error = None
    assert service.recheck(job["id"]) is True
    job = service.get_job(job["id"])
    assert job["status"] == "completed"
    assert len(job["results"]) == 1
    assert len(client.submits) == 1  # never sent again


def test_recheck_polls_unknown_job_again(settings, db, project, handover, clock):
    client = FakeClient(states=[ServiceError(403, 10002, "forbidden")])
    service = make_service(settings, db, handover, client, clock)
    job = run(service)
    assert job["status"] == "unknown"
    client.states = [TaskState("completed", [f"{CDN}/0.png"], 10)]
    assert service.recheck(job["id"]) is True
    assert service.get_job(job["id"])["status"] == "completed"
    assert len(client.submits) == 1


def test_recheck_after_the_project_was_renamed(settings, db, project, handover, clock):
    client = FakeClient(states=[ServiceError(403, 10002, "forbidden")])
    service = make_service(settings, db, handover, client, clock)
    job = run(service)
    rename_project(settings, db, "Film", "Kino")
    client.states = [TaskState("completed", [f"{CDN}/0.png"], 10)]
    assert service.recheck(job["id"]) is True
    [result] = service.get_job(job["id"])["results"]
    assert (settings.base_dir / "Kino" / result["inbox_path"]).is_file() and not project.exists()


def test_recheck_refused_without_task_or_when_done(settings, db, project, handover, clock):
    client = FakeClient(submit_error=SubmitOutcomeUnknown("lost"))
    service = make_service(settings, db, handover, client, clock)
    unknown_without_task = run(service)
    assert unknown_without_task["status"] == "unknown"
    assert service.recheck(unknown_without_task["id"]) is False
    done = run(make_service(settings, db, handover, FakeClient(), clock), token="tok-2")
    assert done["status"] == "completed"
    assert service.recheck(done["id"]) is False
    assert service.can_recheck(done) is False


class JpegClient(FakeClient):
    """reAPI delivering a JPEG, as Nano Banana 2.1 does."""

    def download(self, url, dest: Path):
        self.downloads.append(url)
        Image.new("RGB", (2752, 1536), "navy").save(dest, format="JPEG")
        return dest


def test_jpeg_result_keeps_original_and_inbox_is_png(settings, db, project, handover, clock):
    job = run(make_service(settings, db, handover, JpegClient(), clock))
    assert job["status"] == "completed"
    [result] = job["results"]
    assert result["original_path"].endswith(".jpg")
    with Image.open(project / result["original_path"]) as original:
        assert (original.format, original.size) == ("JPEG", (2752, 1536))
    with Image.open(project / result["inbox_path"]) as inbox:
        assert (inbox.format, inbox.size) == ("PNG", (1920, 1080))


def test_partly_failed_tasks_keep_delivered_images(settings, db, project, handover, clock):
    # GPT Image 2 standard sends one task per image; the second one is blocked.
    blocked = ServiceError(200, 80006, "content blocked", "req_7")
    client = FakeClient(states=[TaskState("completed", [f"{CDN}/0.png"], 10), TaskState("failed", [], 0, blocked),
                                TaskState("completed", [f"{CDN}/2.png"], 10)])
    job = run(make_service(settings, db, handover, client, clock),
              request(family="gpt-image-2", variant="", count=3))
    assert len(client.submits) == 3
    assert job["status"] == "completed"
    assert len(job["results"]) == 2
    assert (job["error_code"], job["request_id"]) == (80006, "req_7")
    assert said(job) == {"key": "job.partly_failed", "failed": 1, "total": 3}
    assert job["error_message"] == "content blocked"
    assert job["cost"] == 20_000


class ByTask(FakeClient):
    """Answers per task; `gone` names files that the service no longer has."""

    def __init__(self, **states):
        super().__init__()
        self.by_task, self.gone = states, set()

    def get_task(self, task_id):
        self.polls.append(task_id)
        state = self.by_task[task_id]
        if isinstance(state, Exception):
            raise state
        return state

    def download(self, url, dest: Path):
        if url in self.gone:
            raise ServiceError(404, message=f"download failed: {url}")
        return super().download(url, dest)


def done(number: int, *more: str) -> TaskState:
    return TaskState("completed", [f"{CDN}/{number}.png", *more], 10)


FOUR = {"family": "gpt-image-2", "variant": "", "count": 4}  # one task per image


def numbers(job: dict) -> list[int]:
    return [result["idx"] for result in job["results"]]


def test_finished_images_come_although_one_task_hangs(settings, db, project, handover, clock):
    client = ByTask(task_1=done(1), task_2=TaskState("processing"), task_3=done(3), task_4=done(4))
    service = make_service(settings, db, handover, client, clock)
    job = run(service, request(**FOUR, references=["References/jacket.png"]))
    assert (job["status"], numbers(job), job["cost"]) == ("unknown", [1, 3, 4], 30_000)
    assert said(job) == {"key": "job.error.timeout", "service": "reAPI", "minutes": 30}
    assert handover.released == []  # the open task may still read them
    client.by_task["task_2"] = done(2)
    client.downloads.clear()
    assert service.recheck(job["id"])
    job = service.get_job(job["id"])
    assert (job["status"], numbers(job), job["cost"]) == ("completed", [1, 2, 3, 4], 40_000)
    assert client.downloads == [f"{CDN}/2.png"] and len(client.submits) == 4
    assert [Path(result["inbox_path"]).name for result in job["results"]] == [f"{job['id'][:8]}_{n}.png" for n in range(1, 5)]


def test_one_missing_file_does_not_hold_up_the_others(settings, db, project, handover, clock, caplog):
    client = ByTask(task_1=done(1), task_2=done(2), task_3=done(3), task_4=done(4))
    client.gone = {f"{CDN}/2.png"}
    service = make_service(settings, db, handover, client, clock)
    job = run(service, request(**FOUR))
    assert (job["status"], numbers(job), job["cost"]) == ("failed", [1, 3, 4], 40_000)
    assert said(job) == {"key": "job.error.download", "failed": 1, "total": 4,
                         "cause": {"key": "job.error.download_status", "service": "reAPI", "status": 404}}
    assert job["error_message"] is None and "2.png" in caplog.text
    client.gone.clear()
    client.downloads.clear()
    assert service.recheck(job["id"])
    job = service.get_job(job["id"])
    assert (job["status"], numbers(job), said(job)) == ("completed", [1, 2, 3, 4], None)
    assert client.downloads == [f"{CDN}/2.png"]


@pytest.mark.parametrize("refused,finished", [(2, 1), (1, 2)])
def test_a_rejected_key_keeps_what_was_finished(settings, db, project, handover, clock, refused, finished):
    client = ByTask(**{f"task_{refused}": ServiceError(401, None, "invalid api key"), f"task_{finished}": done(finished)})
    service = make_service(settings, db, handover, client, clock)
    job = run(service, request(**FOUR | {"count": 2}))
    assert (job["status"], numbers(job), job["cost"]) == ("unknown", [finished], 10_000)
    assert said(job)["key"] == "job.error.status_refused" and job["error_code"] == 401
    assert (project / job["results"][0]["inbox_path"]).is_file() and len(client.polls) == 2


def test_fewer_images_than_ordered_are_named(settings, db, project, handover, clock):
    client = FakeClient(states=[done(1)])
    job = run(make_service(settings, db, handover, client, clock), request(count=4))
    assert client.submits[0]["n"] == 4 and (job["status"], numbers(job)) == ("completed", [1])
    assert said(job) == {"key": "job.partly_failed", "failed": 3, "total": 4,
                         "cause": {"key": "job.error.fewer", "service": "reAPI"}}


def test_success_without_a_file_is_a_failure(settings, db, project, handover, clock):
    client = FakeClient(states=[TaskState("completed", [], 10)])
    service = make_service(settings, db, handover, client, clock)
    job = run(service)
    assert (job["status"], job["cost"], job["results"]) == ("failed", 10_000, [])
    assert said(job) == {"key": "job.error.no_file", "service": "reAPI"}
    client.states = [done(1)]
    assert service.recheck(job["id"]) and numbers(service.get_job(job["id"])) == [1]


def test_a_task_without_a_file_among_others_is_named(settings, db, project, handover, clock):
    client = ByTask(task_1=done(1), task_2=TaskState("completed", [], 10))
    job = run(make_service(settings, db, handover, client, clock), request(**FOUR | {"count": 2}))
    assert (job["status"], numbers(job), job["cost"]) == ("completed", [1], 20_000)
    assert said(job)["cause"] == {"key": "job.error.no_file", "service": "reAPI"}


class Loses(ByTask):
    """The answer to one submit is lost."""

    def __init__(self, number: int, **states):
        super().__init__(**states)
        self.number = number

    def submit_image(self, payload):
        task_id = super().submit_image(payload)
        if len(self.submits) == self.number:
            raise SubmitOutcomeUnknown("read timeout")
        return task_id


@pytest.mark.parametrize("blocked,behind", [
    (BLOCKED, {}),
    (TaskState("failed", [], 0, ServiceError(200)), {"cause": {"key": "job.error.no_reason", "service": "reAPI"}})])
@pytest.mark.parametrize("killed", [False, True])
def test_a_lost_image_is_never_a_failure(settings, db, project, handover, clock, killed, blocked, behind):
    client = Loses(2, task_1=blocked)
    service = make_service(settings, db, handover, client, clock)
    req = request(**FOUR | {"count": 2}, references=["References/jacket.png"])
    if killed:
        job_id = service.create_job(req, "tok")
        cut_off(db, job_id)
        restart(make_service(settings, db, handover, client, clock))
    else:
        job_id = run(service, req)["id"]
        assert service.recheck(job_id)
    job = service.get_job(job_id)
    assert (job["status"], said(job)) == ("unknown", (INTERRUPTED if killed else LOST) | behind)
    assert (job["error_code"], job["error_message"]) == (blocked.error.code, blocked.error.message or None)
    assert handover.released == [] and not service.can_recheck(job)  # the lost task may still read them


def test_a_lost_image_is_named_beside_a_blocked_one(settings, db, project, handover, clock):
    client = Loses(3, task_1=BLOCKED, task_2=done(2))
    service = make_service(settings, db, handover, client, clock)
    job = run(service, request(**FOUR | {"count": 3}))
    assert service.recheck(job["id"])
    job = service.get_job(job["id"])
    assert (job["status"], numbers(job), job["error_code"]) == ("completed", [2], 80006)
    assert said(job) == {"key": "job.partly_failed", "failed": 2, "total": 3, "cause": LOST}


def test_a_lost_image_is_named_beside_a_missing_file(settings, db, project, handover, clock):
    client = Loses(2, task_1=done(1))
    client.gone = {f"{CDN}/1.png"}
    service = make_service(settings, db, handover, client, clock)
    job = run(service, request(**FOUR | {"count": 2}))
    assert service.recheck(job["id"])
    job = service.get_job(job["id"])
    assert (job["status"], said(job)) == (
        "failed", {"key": "job.error.download", "failed": 1, "total": 1,
                   "cause": {"key": "job.error.download_status", "service": "reAPI", "status": 404, "cause": LOST}})


def test_a_task_number_that_was_not_stored_is_named_again(settings, db, project, handover, clock):
    with db.connect() as conn:
        conn.execute("""CREATE TRIGGER refuse BEFORE INSERT ON job_tasks WHEN NEW.task_id = 'task_2'
                        BEGIN SELECT RAISE(ABORT, 'no'); END""")
    service = make_service(settings, db, handover, ByTask(task_1=BLOCKED), clock)
    job = run(service, request(**FOUR | {"count": 2}))
    assert service.recheck(job["id"])
    job = service.get_job(job["id"])
    assert (job["status"], said(job)) == (
        "unknown", {"key": "job.error.not_stored", "service": "reAPI", "task": "task_2"})


def test_a_second_check_keeps_the_known_cost(settings, db, project, handover, clock):
    client = ByTask(task_1=done(1), task_2=TaskState("processing"))
    service = make_service(settings, db, handover, client, clock)
    job = run(service, request(**FOUR | {"count": 2}))
    client.by_task = dict.fromkeys(client.by_task, ServiceError(503, message="unavailable"))
    assert service.recheck(job["id"])
    job = service.get_job(job["id"])
    assert (job["status"], job["cost"], numbers(job)) == ("unknown", 10_000, [1])


def test_the_files_of_several_tasks_never_share_a_number(settings, db, project, handover, clock):
    client = ByTask(task_1=done(1, f"{CDN}/1b.png"), task_2=done(2, f"{CDN}/2b.png"))
    job = run(make_service(settings, db, handover, client, clock), request(**FOUR | {"count": 2}))
    assert (job["status"], numbers(job)) == ("completed", [1, 2, 3, 4])


def test_a_project_that_is_gone_can_be_checked_again(settings, db, project, handover, clock):
    client = FakeClient(states=[done(1)])
    submit = client.submit_image
    away = settings.base_dir / "_away"
    client.submit_image = lambda payload: (submit(payload), project.rename(away))[0]
    service = make_service(settings, db, handover, client, clock)
    job = run(service)
    assert (job["status"], said(job)["key"]) == ("failed", "job.error.download")
    assert (said(job)["cause"], job["error_message"]) == ({"key": "error.project", "name": "Film"}, None)
    away.rename(project)
    assert service.recheck(job["id"]) and numbers(service.get_job(job["id"])) == [1]


def test_a_missing_share_is_not_an_unknown_project(settings, db, project, handover, clock):
    client = FakeClient(states=[done(1)])
    submit = client.submit_image
    away = settings.base_dir.with_name("away")

    def unmounted(payload):  # an empty mount point stays
        settings.base_dir.rename(away)
        settings.base_dir.mkdir()
        return submit(payload)

    client.submit_image = unmounted
    service = make_service(settings, db, handover, client, clock)
    job = run(service)
    assert (job["status"], said(job)["key"], said(job)["cause"]) == ("failed", "job.error.download", {"key": "error_page.share"})
    settings.base_dir.rmdir()
    away.rename(settings.base_dir)
    assert service.recheck(job["id"]) and numbers(service.get_job(job["id"])) == [1] and len(client.submits) == 1


def test_each_job_uses_the_client_of_its_service(settings, db, project, handover, clock):
    reapi = FakeClient()
    kie = FakeClient(states=[TaskState("completed", [f"{CDN}/0.png"], 4.5)])
    service = JobService(settings, db, handover, {"reapi": reapi, "kie": kie}, clock,
                         sleep=lambda s: clock.advance(seconds=s))
    first = run(service, token="a")
    second = run(service, request(service="kie", family="nano-banana-3", variant=""), token="b")
    assert [task["task_id"] for job in (first, second) for task in job["tasks"]] == ["task_1", "task_1"]
    assert (first["cost"], second["cost"]) == (10_000, 22_500)
    assert (first["status"], second["status"]) == ("completed", "completed")
    assert len(reapi.submits) == len(kie.submits) == 1
    assert second["model_id"] == "nano-banana-3" and kie.submits[0]["input"]["aspect_ratio"] == "16:9"


def test_job_without_a_key_for_its_service_is_not_sent_elsewhere(settings, db, project, handover, clock):
    reapi = FakeClient()
    job = run(make_service(settings, db, handover, reapi, clock), request(service="kie"))
    assert (job["status"], job["error_message"]) == ("failed", None)
    assert said(job) == {"key": "job.error.no_key", "service": "kie.ai"}
    assert reapi.submits == []


class RefusesSecond(FakeClient):
    refusal = ServiceError(402, 402, "insufficient credits")

    def submit_image(self, payload):
        if self.submits:
            self.submits.append(payload)
            raise self.refusal
        return super().submit_image(payload)


def test_refusal_after_the_first_image_keeps_the_first(settings, db, project, handover, clock):
    client = RefusesSecond(states=[TaskState("completed", [f"{CDN}/0.png"], 6)])
    service = JobService(settings, db, handover, {"kie": client}, clock, sleep=lambda s: clock.advance(seconds=s))
    job = run(service, request(service="kie", family="nano-banana-3", variant="", count=3))
    assert len(client.submits) == 2  # nothing is sent after the refusal
    assert job["status"] == "completed" and len(job["results"]) == 1
    assert said(job) == {"key": "job.partly_failed", "failed": 2, "total": 3}
    assert (job["error_code"], job["error_message"]) == (402, "insufficient credits")
    assert job["cost"] == 30_000
    assert client.polls == ["task_1"]


def test_a_service_out_of_reach_after_the_first_image_got_that_one(settings, db, project, handover, clock):
    client = RefusesSecond(states=[TaskState("completed", [f"{CDN}/0.png"], 6)])
    client.refusal = ServiceError(0, message="connection failed: refused")
    job = run(make_service(settings, db, handover, client, clock), request(**FOUR))
    assert (job["status"], len(client.submits), len(job["results"])) == ("completed", 2, 1)
    assert said(job) == {"key": "job.partly_failed", "failed": 3, "total": 4,
                         "cause": {"key": "job.error.not_sent_rest", "service": "reAPI"}}


def test_poll_interval_of_the_client_counts(settings, db, project, handover, clock):
    client = FakeClient()
    client.poll_interval = 5.0
    waits = []
    service = JobService(settings, db, handover, {"kie": client}, clock, sleep=waits.append)
    run(service, request(service="kie"))
    assert waits == [5.0]


REFS = ["References/F1 sheet.png", "References/jacket.png"]
PARTS = {"references": REFS, "typed_prompt": "A boat", "prompt_before": "Film still.", "prompt_after": "",
         "roles": ["", "Gölge <b>"], "prompt": "Image 2: Gölge <b>\n\nFilm still.\n\nA boat"}


def stored_meta(project, job) -> dict:
    return json.loads((project / job["results"][0]["meta_path"]).read_text("utf-8"))


def test_parts_of_the_prompt_are_stored(settings, db, project, handover, clock):
    client = FakeClient()
    job = run(make_service(settings, db, handover, client, clock), request(**PARTS))
    assert {name: job[name] for name in PARTS} == PARTS and job["send_roles"] is True
    assert client.submits[0]["prompt"] == PARTS["prompt"]
    meta = stored_meta(project, job)
    assert (meta["prompt"], meta["typed_prompt"], meta["prompt_before"]) == (PARTS["prompt"], "A boat", "Film still.")
    assert meta["reference_roles"] == PARTS["roles"] and "prompt_after" not in meta


@pytest.mark.parametrize("parts", [
    {}, {"typed_prompt": "A boat", "prompt": "A boat"},
    {"typed_prompt": "A boat", "prompt": "A boat", "roles": ["x", ""], "send_roles": False}])
def test_meta_names_only_parts_that_were_sent(settings, db, project, handover, clock, parts):
    job = run(make_service(settings, db, handover, FakeClient(), clock), request(references=REFS, **parts))
    assert not {"typed_prompt", "prompt_before", "prompt_after", "reference_roles"} & set(stored_meta(project, job))


def test_job_without_parts_reads_as_typed(settings, db, project, handover, clock):
    service = make_service(settings, db, handover, FakeClient(), clock)
    job = service.get_job(service.create_job(request(references=REFS), "tok"))
    assert (job["typed_prompt"], job["prompt_before"], job["prompt_after"]) == (job["prompt"], "", "")
    assert (job["roles"], job["send_roles"]) == (["", ""], True)
    with db.connect() as conn:
        row = conn.execute("SELECT typed_prompt, prompt_before, prompt_after, roles_json FROM jobs").fetchone()
    assert tuple(row) == (None, None, None, None)


@pytest.mark.parametrize("job, sent", [
    ({}, ["a", ""]), ({"send_roles": False}, ["", ""]), ({"kind": "video"}, ["", ""]),
    ({"kind": "video", "options": {"inputs": "frames"}}, ["", ""]),
    ({"kind": "video", "options": {"inputs": "references"}}, ["a", ""]),
])
def test_sent_roles(job, sent):
    assert sent_roles(vars(request(references=REFS, roles=["a", ""], **job))) == sent
