"""Generation jobs: history in SQLite, one safe pass through reAPI per job.

Status flow: queued → publishing → submitting → processing → downloading →
completed | failed | unknown.

Every submit is billed, so a job is submitted at most once: a client token
makes repeated clicks land on the same job, and a job is claimed atomically
before it runs. When the answer to a submit is lost, the job ends as
`unknown` and is never resubmitted. After a restart, jobs with a task id are
polled again; jobs without one are never sent again.
"""

import json
import logging
import re
import threading
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

from .clock import Clock
from .config import Settings
from .db import Database
from .errors import UserError
from .gallery import is_image_name
from .handover import ImageHandover
from .imaging import fit_exact, image_extension, save_png
from .meta import write_meta
from .models import GenerationSpec, get_adapter
from .models.sizes import SizeOption, find_size
from .projects import NotFound, ensure_structure, project_dir, resolve_inside
from .reapi.client import ReapiError, SubmitOutcomeUnknown, TaskState

logger = logging.getLogger("visuai_atelier.jobs")

ACTIVE = ("queued", "publishing", "submitting", "processing", "downloading")
FINAL = ("completed", "failed", "unknown")
# Stored in English for the log; the job page translates it (partly_failed).
PARTLY_FAILED = "{failed} of {total} images failed"
PARTLY_FAILED_RE = re.compile(r"(\d+) of (\d+) images failed(?:: (.*))?", re.S)


def partly_failed(message: str | None) -> tuple[int, int, str | None] | None:
    """(failed, total, reAPI's message) when a job's message says that some of its images failed."""
    match = PARTLY_FAILED_RE.fullmatch(message or "")
    return (int(match[1]), int(match[2]), match[3]) if match else None
PLACEHOLDER_URL = "https://placeholder.invalid/ref-{:02d}.png"


class FormAlreadySent(ValueError):
    """The client token belongs to a job with other values (e.g. a form restored by the back button)."""


class _Refused(Exception):
    """reAPI refused reading a task (401/403): polling on would only repeat it."""

    def __init__(self, error: ReapiError) -> None:
        super().__init__(str(error))
        self.error = error


class _Stopped(Exception):
    """The app is shutting down; the job stays as it is and is resumed at the next start."""


@dataclass
class JobRequest:
    project: str
    family: str
    variant: str
    channel: str
    prompt: str
    references: list[str]  # project-relative paths, in order
    aspect: str
    tier: str
    options: dict[str, Any] = field(default_factory=dict)
    count: int = 1
    estimated_credits: int | None = None


class JobService:
    def __init__(
        self,
        settings: Settings,
        db: Database,
        handover: ImageHandover,
        client,
        clock: Clock,
        poll_interval: float = 2.0,
        sleep: Callable[[float], object] | None = None,
        max_poll_seconds: float = 30 * 60,
        on_result: Callable[[str], object] = lambda project: None,
    ) -> None:
        self.settings = settings
        self.db = db
        self.handover = handover
        self.client = client
        self.clock = clock
        self.poll_interval = poll_interval
        self._stopping = threading.Event()
        self.sleep = sleep or self._stopping.wait  # wakes up at once on stop()
        self.max_poll_seconds = max_poll_seconds
        self.on_result = on_result  # called with the project name after each stored result
        self.started_at = clock()

    def stop(self) -> None:
        """Stop polling at the next wait; unfinished jobs are resumed at the next start."""
        self._stopping.set()

    # --- creating and reading jobs ------------------------------------------------

    def active_count(self) -> int:
        with self.db.connect() as conn:
            row = conn.execute(
                f"SELECT COUNT(*) AS n FROM jobs WHERE status IN ({','.join('?' * len(ACTIVE))})", ACTIVE
            ).fetchone()
        return row["n"]

    def create_job(self, req: JobRequest, client_token: str) -> str:
        """Validate and store a job; the same client token with the same values returns the same job.

        The same token with other values raises FormAlreadySent: the browser restored an old form.
        """
        existing = self._job_id_for_token(client_token)
        if existing:
            return self._same_job_or_raise(existing, req)
        adapter = get_adapter(req.family)
        target = find_size(req.aspect, req.tier)
        project = self._project(req.project)
        for ref in req.references:
            self._reference_file(project, ref)
        placeholders = tuple(PLACEHOLDER_URL.format(i) for i in range(1, len(req.references) + 1))
        adapter.build_payloads(self._spec(req.family, req.variant, req.channel, req.prompt, placeholders,
                                          target, req.options, req.count))
        with self.db.connect() as conn:
            conn.execute(
                """INSERT INTO jobs (id, client_token, project, family, variant, model_id, channel, prompt,
                       references_json, options_json, aspect, tier, target_width, target_height, count,
                       status, estimated_credits, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?)
                   ON CONFLICT (client_token) DO NOTHING""",
                (
                    uuid.uuid4().hex, client_token, req.project, req.family, req.variant,
                    adapter.model_id(req.variant, req.channel), req.channel, req.prompt,
                    json.dumps(req.references, ensure_ascii=False), json.dumps(req.options),
                    req.aspect, req.tier, target.width, target.height, req.count,
                    req.estimated_credits, self.clock().isoformat(),
                ),
            )
        return self._same_job_or_raise(self._job_id_for_token(client_token), req)

    def _same_job_or_raise(self, job_id: str, req: JobRequest) -> str:
        job = self.get_job(job_id)
        stored = (job["project"], job["family"], job["variant"], job["channel"], job["prompt"], job["references"],
                  job["aspect"], job["tier"], job["options"], job["count"])
        wanted = (req.project, req.family, req.variant, req.channel, req.prompt, list(req.references),
                  req.aspect, req.tier, dict(req.options), req.count)
        if stored != wanted:
            raise FormAlreadySent("this form was already sent with other values")
        return job_id

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if row is None:
                return None
            tasks = conn.execute("SELECT * FROM job_tasks WHERE job_id = ? ORDER BY rowid", (job_id,)).fetchall()
            results = conn.execute("SELECT * FROM results WHERE job_id = ? ORDER BY idx", (job_id,)).fetchall()
        job = dict(row)
        job["references"] = json.loads(job["references_json"])
        job["options"] = json.loads(job["options_json"])
        job["tasks"] = [dict(task) for task in tasks]
        job["results"] = [dict(result) for result in results]
        return job

    # --- running ------------------------------------------------------------------

    def run_job(self, job_id: str) -> None:
        """Publish references, submit once, poll, download. Runs in a worker thread."""
        if self._stopping.is_set() or not self._transition(job_id, "queued", "publishing"):
            return  # already running or done: never a second submit
        job = self.get_job(job_id)
        try:
            adapter = get_adapter(job["family"])
            urls: tuple[str, ...] = ()
            if job["references"]:
                project = self._project(job["project"])
                files = [self._reference_file(project, ref) for ref in job["references"]]
                publication = self.handover.publish(files, job_id=job_id, max_bytes=adapter.max_reference_bytes,
                                                    formats=adapter.reference_formats,
                                                    max_pixels=adapter.max_reference_pixels)
                self._update(job_id, handover_handle=publication.handle)
                urls = publication.urls
            target = SizeOption(job["aspect"], job["tier"], job["target_width"], job["target_height"])
            payloads = adapter.build_payloads(self._spec(job["family"], job["variant"], job["channel"], job["prompt"],
                                                         urls, target, job["options"], job["count"]))
        except Exception as exc:
            logger.exception("job %s: preparing failed", job_id)
            self._finish(job_id, "failed", message=f"preparing failed: {exc}")
            self._release(job_id)
            return
        if not self._submit(job_id, payloads):
            return
        self._continue(job_id)

    def resume_pending(self) -> None:
        """After a restart: poll jobs that have a task id again, never resubmit anything."""
        with self.db.connect() as conn:
            rows = conn.execute(
                f"""SELECT jobs.id, jobs.status, COUNT(job_tasks.reapi_task_id) AS task_count
                    FROM jobs LEFT JOIN job_tasks ON job_tasks.job_id = jobs.id
                    WHERE jobs.status IN ({",".join("?" * len(ACTIVE))}) AND jobs.created_at <= ?
                    GROUP BY jobs.id ORDER BY jobs.created_at""",
                (*ACTIVE, self.started_at.isoformat()),
            ).fetchall()
        for row in rows:
            job_id, status, task_count = row["id"], row["status"], row["task_count"]
            if status in ("queued", "publishing"):
                self._finish(job_id, "failed", message="interrupted by a restart before sending; nothing was sent")
                self._release(job_id)
            elif task_count == 0:
                self._finish(job_id, "unknown", message="interrupted by a restart while sending; check reAPI before retrying")
            else:
                logger.info("job %s: resuming after restart", job_id)
                self._update(job_id, status="processing")
                self._continue(job_id)

    def _submit(self, job_id: str, payloads: Sequence[dict[str, Any]]) -> bool:
        self._update(job_id, status="submitting")
        for sent, payload in enumerate(payloads):
            client = self.client  # the key may be removed at any time: read once
            if client is None:
                if sent == 0:
                    logger.error("job %s: no reAPI key is set; nothing was sent", job_id)
                    self._finish(job_id, "failed", message="no reAPI key is set; nothing was sent")
                    self._release(job_id)
                else:
                    self._finish(job_id, "unknown", message="reAPI key removed while sending; check reAPI before retrying")
                return False
            try:
                task_id = client.submit_image(payload)
            except SubmitOutcomeUnknown as exc:
                logger.error("job %s: submit outcome unknown: %s", job_id, exc)
                self._finish(job_id, "unknown", message=f"no answer from reAPI after sending: {exc}")
                return False  # the task may exist: keep the references, never resubmit
            except ReapiError as exc:
                logger.error("job %s: submit failed: %s (request_id %s)", job_id, exc, exc.request_id)
                self._finish(job_id, "failed", error=exc)
                self._release(job_id)
                return False
            except Exception as exc:
                logger.exception("job %s: submit outcome unknown", job_id)
                self._finish(job_id, "unknown", message=f"error while sending: {exc}")
                return False
            logger.info("job %s: submitted reAPI task %s", job_id, task_id)
            with self.db.connect() as conn:
                conn.execute(
                    "INSERT INTO job_tasks (job_id, reapi_task_id, payload_json, status) VALUES (?, ?, ?, 'processing')",
                    (job_id, task_id, json.dumps(payload, ensure_ascii=False)),
                )
        self._update(job_id, status="processing")
        return True

    # --- checking again ------------------------------------------------------------

    @staticmethod
    def can_recheck(job: dict[str, Any]) -> bool:
        """A failed or unknown job whose reAPI task may still have images to fetch."""
        return job["status"] in ("failed", "unknown") and any(task["status"] != "failed" for task in job["tasks"])

    def claim_recheck(self, job_id: str) -> bool:
        """Mark the job as processing again if it may be checked; never sends anything."""
        job = self.get_job(job_id)
        if job is None or not self.can_recheck(job):
            return False
        with self.db.connect() as conn:
            claimed = conn.execute(
                """UPDATE jobs SET status = 'processing', error_code = NULL, error_message = NULL,
                       request_id = NULL, finished_at = NULL
                   WHERE id = ? AND status IN ('failed', 'unknown')""",
                (job_id,),
            ).rowcount == 1
        if claimed:
            logger.info("job %s: checking reAPI again", job_id)
        return claimed

    def recheck(self, job_id: str) -> bool:
        """Poll the job's existing tasks again and fetch finished images. Free: nothing is resent."""
        if not self.claim_recheck(job_id):
            return False
        self.continue_job(job_id)
        return True

    def continue_job(self, job_id: str) -> None:
        self._continue(job_id)

    def _continue(self, job_id: str) -> None:
        """Poll the job's tasks to the end, then store the results."""
        job = self.get_job(job_id)
        task_ids = [task["reapi_task_id"] for task in job["tasks"]]
        try:
            states = self._poll(job_id, task_ids)
        except _Stopped:
            logger.info("job %s: shutting down, will resume polling at the next start", job_id)
            return
        except _Refused as refused:
            error = refused.error
            self._finish(
                job_id,
                "unknown",
                message=(
                    f"reAPI refused the status request (HTTP {error.http_status}, code {error.code}, "
                    f"request_id {error.request_id}): {error.message}. The task may still finish: "
                    "check the reAPI key in the settings, then use Check again."
                ),
            )
            return
        if states is None:
            minutes = round(self.max_poll_seconds / 60)
            self._finish(job_id, "unknown", message=f"no final status from reAPI after {minutes} minutes")
            return
        known = [state.credits for state in states.values() if state.credits is not None]
        credits = sum(known) if known else None
        completed = [(task_id, states[task_id]) for task_id in task_ids if states[task_id].status == "completed"]
        if not completed:
            error = next((state.error for state in states.values() if state.error), None)
            self._finish(job_id, "failed", credits=credits, error=error, message=None if error else "task failed")
            self._release(job_id)
            return
        self._update(job_id, status="downloading")
        try:
            self._store_results(job, completed)
        except _Stopped:
            logger.info("job %s: shutting down, will resume at the next start", job_id)
            return
        except Exception as exc:
            logger.exception("job %s: storing results failed", job_id)
            self._finish(job_id, "failed", credits=credits, message=f"download failed: {exc}")
            self._release(job_id)
            return
        failed = [states[task_id] for task_id in task_ids if states[task_id].status != "completed"]
        if failed:
            # Some images came, some did not (e.g. a content block): keep them and say how many are missing.
            error = next((state.error for state in failed if state.error), None)
            self._finish(job_id, "completed", credits=credits, error=error,
                         message=PARTLY_FAILED.format(failed=len(failed), total=len(task_ids)))
        else:
            self._finish(job_id, "completed", credits=credits)
        self._release(job_id)

    def _poll(self, job_id: str, task_ids: list[str]) -> dict[str, TaskState] | None:
        states: dict[str, TaskState] = {}
        deadline = self.clock() + timedelta(seconds=self.max_poll_seconds)
        while True:
            for task_id in task_ids:
                if task_id in states:
                    continue
                client = self.client
                if client is None:  # key removed: wait as if the task were still processing
                    continue
                try:
                    state = client.get_task(task_id)
                except ReapiError as exc:
                    if exc.http_status in (401, 403):
                        raise _Refused(exc) from exc
                    logger.warning("job %s: status of %s not available: %s", job_id, task_id, exc)
                    continue
                if state.status in ("completed", "failed"):
                    states[task_id] = state
                    error = state.error
                    with self.db.connect() as conn:
                        conn.execute(
                            """UPDATE job_tasks SET status = ?, credits = ?, error_code = ?, error_message = ?,
                                   request_id = ? WHERE reapi_task_id = ?""",
                            (state.status, state.credits, error.code if error else None,
                             error.message if error else None, error.request_id if error else None, task_id),
                        )
            if len(states) == len(task_ids):
                return states
            if self.clock() >= deadline:
                return None
            self.sleep(self.poll_interval)
            if self._stopping.is_set():
                raise _Stopped

    def _client_for_download(self, job_id: str):
        """The current client; while the key is removed, wait like polling does."""
        deadline = self.clock() + timedelta(seconds=self.max_poll_seconds)
        while (client := self.client) is None:
            if self.clock() >= deadline:
                raise RuntimeError("no reAPI key is set")
            self.sleep(self.poll_interval)
            if self._stopping.is_set():
                raise _Stopped
        return client

    def _store_results(self, job: dict[str, Any], completed: list[tuple[str, TaskState]]) -> None:
        project = ensure_structure(self.settings, job["project"])
        folders = {
            "original": self.settings.folder_original,
            "inbox": self.settings.folder_inbox,
            "meta": self.settings.folder_meta,
        }
        with self.db.connect() as conn:
            done = {row["idx"] for row in conn.execute("SELECT idx FROM results WHERE job_id = ?", (job["id"],))}
        index = 0
        for task_id, state in completed:
            for url in state.image_urls:
                index += 1
                if index in done:
                    continue  # stored before a restart
                base = f"{job['id'][:8]}_{index}"
                download = project / folders["original"] / f".{base}.download"
                self._client_for_download(job["id"]).download(url, download)
                try:
                    extension = image_extension(download)
                except ValueError:
                    download.unlink(missing_ok=True)
                    raise
                original = project / folders["original"] / f"{base}.{extension}"
                download.replace(original)
                with Image.open(original) as source:
                    img = ImageOps.exif_transpose(source)
                    img.load()
                render_size = img.size
                inbox = project / folders["inbox"] / f"{base}.png"
                save_png(fit_exact(img, job["target_width"], job["target_height"]), inbox)
                meta = project / folders["meta"] / f"{base}.json"
                rel = {name: path.relative_to(project).as_posix() for name, path in
                       (("original", original), ("inbox", inbox), ("meta", meta))}
                write_meta(meta, {
                    "job_id": job["id"],
                    "result_index": index,
                    "task_id": task_id,
                    "model_id": job["model_id"],
                    "family": job["family"],
                    "variant": job["variant"],
                    "channel": job["channel"],
                    "prompt": job["prompt"],
                    "options": job["options"],
                    "references": job["references"],
                    "aspect": job["aspect"],
                    "tier": job["tier"],
                    "target_size": [job["target_width"], job["target_height"]],
                    "render_size": list(render_size),
                    "estimated_credits": job["estimated_credits"],
                    "credits": state.credits,
                    "task_image_count": len(state.image_urls),
                    "original": rel["original"],
                    "created_at": job["created_at"],
                    "stored_at": self.clock().isoformat(),
                })
                with self.db.connect() as conn:
                    conn.execute(
                        """INSERT INTO results (id, job_id, idx, original_path, inbox_path, meta_path,
                               width, height, status, created_at)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'inbox', ?)""",
                        (uuid.uuid4().hex, job["id"], index, rel["original"], rel["inbox"], rel["meta"],
                         job["target_width"], job["target_height"], self.clock().isoformat()),
                    )
                self.on_result(job["project"])

    # --- helpers --------------------------------------------------------------------

    @staticmethod
    def _spec(family, variant, channel, prompt, urls, target, options, count) -> GenerationSpec:
        return GenerationSpec(family=family, variant=variant, channel=channel, prompt=prompt,
                              reference_urls=tuple(urls), target=target, options=dict(options), count=count)

    def _project(self, name: str) -> Path:
        try:
            return project_dir(self.settings, name)
        except NotFound as exc:
            raise UserError(f"unknown project: {name}", "error.project", name=name) from exc

    @staticmethod
    def _reference_file(project: Path, rel: str) -> Path:
        if not rel or Path(rel).is_absolute():
            raise UserError(f"invalid reference: {rel!r}", "error.reference_missing", path=rel)
        try:
            path = resolve_inside(project, rel)
        except NotFound as exc:
            raise UserError(f"reference outside the project: {rel}", "error.reference_missing", path=rel) from exc
        if not path.is_file() or not is_image_name(path.name):
            raise UserError(f"reference is not an image file: {rel}", "error.reference_missing", path=rel)
        return path

    def _job_id_for_token(self, client_token: str) -> str | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT id FROM jobs WHERE client_token = ?", (client_token,)).fetchone()
        return row["id"] if row else None

    def _transition(self, job_id: str, old: str, new: str) -> bool:
        with self.db.connect() as conn:
            return conn.execute("UPDATE jobs SET status = ? WHERE id = ? AND status = ?", (new, job_id, old)).rowcount == 1

    def _update(self, job_id: str, **values: Any) -> None:
        columns = ", ".join(f"{name} = ?" for name in values)
        with self.db.connect() as conn:
            conn.execute(f"UPDATE jobs SET {columns} WHERE id = ?", (*values.values(), job_id))

    def _finish(
        self,
        job_id: str,
        status: str,
        *,
        credits: int | None = None,
        error: ReapiError | None = None,
        message: str | None = None,
    ) -> None:
        if error is not None:
            logger.warning("job %s %s: code %s, request_id %s: %s", job_id, status, error.code, error.request_id, error.message)
        elif message:
            logger.warning("job %s %s: %s", job_id, status, message)
        self._update(
            job_id,
            status=status,
            credits=credits,
            error_code=error.code if error else None,
            error_message=(f"{message}: {error.message}" if message else error.message) if error else message,
            request_id=error.request_id if error else None,
            finished_at=self.clock().isoformat(),
        )

    def _release(self, job_id: str) -> None:
        if not self.settings.webtemp_delete_on_complete:
            return
        job = self.get_job(job_id)
        if job and job["handover_handle"]:
            try:
                self.handover.release(job["handover_handle"])
            except Exception:
                logger.exception("job %s: releasing reference copies failed", job_id)
