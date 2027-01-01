"""Generation jobs: every submit is billed, so a job is claimed atomically, sent once and never sent again.

Status flow: queued → publishing → submitting → processing → downloading → completed | failed | unknown.
"""

import json
import logging
import math
import re
import sqlite3
import threading
import uuid
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, NoReturn

from PIL import Image, ImageOps

from .clips import ClipCache, clip_extension
from .clock import Clock
from .config import Settings
from .db import Database
from .errors import UserError
from .gallery import is_image_name, is_video_name
from .handover import ImageHandover
from .imaging import fit_exact, image_extension, save_png
from .meta import write_meta
from .models import GenerationSpec, get_adapter
from .models.sizes import SizeOption, closest_ratio, find_size
from .models.video import EXTEND, FRAMES, VideoSpec
from .projects import NotFound, ShareMissing, check_share, ensure_structure, project_dir, resolve_inside
from .services import (MICROS_PER_USD, NETWORK_ERRORS, SERVICES, ServiceError, SubmitOutcomeUnknown, TaskState,
                       service_label, stop_waiting)

logger = logging.getLogger("visuai_atelier.jobs")

# original file, file in the inbox, its size, fields for the meta file
Stored = tuple[Path, Path, tuple[int, int], dict[str, Any]]

ACTIVE = ("queued", "publishing", "submitting", "processing", "downloading")
FINAL = ("completed", "failed", "unknown")
MAX_VIDEO_BYTES = 2 * 1024**3
MIB = 1024**2
MAX_VIDEO_POLL_SECONDS = 2 * 60 * 60
MIN_VIDEO_POLL_INTERVAL = 5.0  # a clip takes minutes
PLACEHOLDER_URL = "https://placeholder.invalid/ref-{:02d}.png"
PICTURE_SLOTS = 2  # pictures converted at the same time: one in 4K takes about 190 MB
# Own messages of an image without a task number that the service may have made and charged all the same
MAYBE_SENT = ("job.unknown_hint", "job.error.interrupted", "job.error.not_stored")
# How a service says that a model is gone: the code of BeatAPI, the wording of both
MODEL_GONE_CODE = "model_retired"
MODEL_GONE_RE = re.compile(
    r"\bmodel\b.*\b(no longer (available|offered|supported)|not catalogued|retired|discontinued)\b", re.I | re.S)


def job_seconds(job: Mapping[str, Any], now: datetime) -> float | None:
    """From sending until the result was stored or the job ended; until now while it runs. None if the end is unknown."""
    end = now if job["status"] in ACTIVE else job["finished_at"] and datetime.fromisoformat(job["finished_at"])
    return (end - datetime.fromisoformat(job["created_at"])).total_seconds() if end else None


def own_message(key: str, cause: str | None = None, **values: Any) -> str:
    """What the app says about a job, for message_json: translation key, its values and the own_message behind it."""
    reason = {"cause": json.loads(cause)} if cause else {}
    return json.dumps({"key": key, **values, **reason}, ensure_ascii=False, default=str)


def _own_reason(exc: Exception, cause: str | None = None) -> str | None:
    """The own_message for an exception, with `cause` behind it; only `cause` for one that has just its text."""
    if isinstance(exc, UserError):
        return own_message(exc.key, cause, **exc.params)
    if isinstance(exc, OSError):
        return own_message("error_page.share" if isinstance(exc, ShareMissing) else "error.file_system", cause)
    return cause


def _page_text(exc: Exception) -> str:
    """The text of an exception for the page, without paths of the server and the words of httpx; the log has it all."""
    if isinstance(exc, OSError):
        return exc.strerror or ""
    if isinstance(exc, (UserError, *NETWORK_ERRORS)) or isinstance(exc.__cause__, NETWORK_ERRORS):
        return ""  # the own message says it
    return exc.message if isinstance(exc, ServiceError) else str(exc)


def _missing_file(label: str, exc: Exception, cause: str | None) -> tuple[str | None, str]:
    """Own message, with `cause` behind it, and text for a result that could not be downloaded or stored."""
    status = exc.http_status if isinstance(exc, ServiceError) else None
    if status == 0 or isinstance(exc, NETWORK_ERRORS):
        return own_message("job.error.download_connection", cause, service=label), ""
    if status not in (None, 200):  # 200: the downloader itself refused the file and says why
        return own_message("job.error.download_status", cause, service=label, status=status), ""
    return _own_reason(exc, cause), _page_text(exc)


def _maybe_sent(job: Mapping[str, Any]) -> str | None:
    """The message of the job's first image that may have been charged although its task number is not known."""
    messages = [task["message_json"] for task in job["tasks"] if not task["task_id"] and task["message_json"]]
    return next((message for message in messages if json.loads(message)["key"] in MAYBE_SENT), None)


def takes_roles(job: Mapping[str, Any]) -> bool:
    """Whether the references are sent with their roles: not as frames, as a clip to extend, nor with the switch off.

    `job` comes from get_job or is vars() of a JobRequest.
    """
    without = job["kind"] == "video" and job["options"].get("inputs", FRAMES) in (FRAMES, EXTEND)
    return job["send_roles"] and not without


def extends_clip(job: Mapping[str, Any]) -> bool:
    """Whether the one reference is a clip that the new one goes on from; `job` as in takes_roles."""
    return job["kind"] == "video" and job["options"].get("inputs") == EXTEND


def sent_roles(job: Mapping[str, Any]) -> list[str]:
    """The role sent with each reference, in order; empty where none was."""
    return list(job["roles"]) if takes_roles(job) else [""] * len(job["references"])


def _prompt_parts(job: Mapping[str, Any]) -> dict[str, Any]:
    """The typed prompt and what was added to it, for the meta file; nothing when the prompt was sent as typed."""
    roles = sent_roles(job)
    added = {"prompt_before": job["prompt_before"], "prompt_after": job["prompt_after"],
             "reference_roles": roles if any(roles) else None}
    used = {name: value for name, value in added.items() if value}
    return {"typed_prompt": job["typed_prompt"], **used} if used else {}


def _usd(micros: int | None) -> float | None:
    return None if micros is None else micros / MICROS_PER_USD


class FormAlreadySent(ValueError):
    """The client token belongs to a job with other values (e.g. a form restored by the back button)."""


class _Stopped(Exception):
    """The app is shutting down; the job stays as it is and is resumed at the next start."""


@dataclass
class JobRequest:
    project: str
    family: str
    variant: str
    channel: str
    prompt: str  # the text that is sent
    references: list[str]  # project-relative paths, in order; as frames: start, end
    aspect: str  # empty for a clip that has the shape of its image
    tier: str  # for video the resolution
    options: dict[str, Any] = field(default_factory=dict)  # for video also "inputs": frames, references or extend
    count: int = 1
    estimated_cost: int | None = None  # micro-USD
    service: str = "reapi"
    kind: str = "image"
    duration: int | None = None  # seconds of a clip
    typed_prompt: str | None = None  # None: the prompt has no parts, and none are stored
    prompt_before: str = ""
    prompt_after: str = ""
    roles: list[str] = field(default_factory=list)  # one per reference, also empty ones
    send_roles: bool = True


def share_of(sizes: Sequence[int], total: int) -> int:
    """Bytes a file may have so that all fit into `total`; what the small files leave goes to the large ones."""
    left = total
    for count, size in zip(range(len(sizes), 0, -1), sorted(sizes), strict=True):
        if size * count > left:
            return left // count
        left -= size
    return total


class JobService:
    def __init__(
        self,
        settings: Settings,
        db: Database,
        handover: ImageHandover,
        clients: Mapping[str, Any],
        clock: Clock,
        poll_interval: float = 2.0,
        sleep: Callable[[float], object] | None = None,
        max_poll_seconds: float = 30 * 60,
        on_result: Callable[[str], object] = lambda project: None,
    ) -> None:
        self.settings = settings
        self.db = db
        self.clips = ClipCache(db)
        self.handover = handover
        self.clients = dict(clients)  # service key → client; None or missing without a key
        self.clock = clock
        self.poll_interval = poll_interval  # for clients without a poll_interval of their own
        self._picture_slots = threading.BoundedSemaphore(PICTURE_SLOTS)
        self._stopping = threading.Event()
        self._running: set[str] = set()  # the jobs that have a worker
        self._running_lock = threading.Lock()
        self.sleep = sleep or self._stopping.wait  # wakes up at once on stop()
        self.max_poll_seconds = max_poll_seconds
        self.on_result = on_result  # called with the project name after each stored result
        self.started_at = clock()

    def stop(self) -> None:
        """Stop polling at the next wait; unfinished jobs are resumed at the next start."""
        self._stopping.set()
        for client in self.clients.values():
            stop_waiting(client)

    # --- creating and reading jobs ------------------------------------------------

    def active_count(self, service: str) -> int:
        with self.db.connect() as conn:
            row = conn.execute(
                f"SELECT COUNT(*) AS n FROM jobs WHERE service = ? AND status IN ({','.join('?' * len(ACTIVE))})",
                (service, *ACTIVE),
            ).fetchone()
        return row["n"]

    def running_ids(self) -> list[str]:
        """The active jobs of all projects."""
        with self.db.connect() as conn:
            rows = conn.execute(f"SELECT id FROM jobs WHERE status IN ({','.join('?' * len(ACTIVE))})", ACTIVE)
            return [row["id"] for row in rows]

    def create_job(self, req: JobRequest, client_token: str) -> str:
        """Validate and store a job; the same client token with the same values returns the same job.

        The same token with other values raises FormAlreadySent: the browser restored an old form.
        """
        existing = self.job_id_for_token(client_token)
        if existing:
            return self._same_job_or_raise(existing, req)
        adapter = get_adapter(req.family, req.service)
        target = SizeOption(req.aspect, req.tier, 0, 0) if req.kind == "video" else find_size(req.aspect, req.tier)
        project = self._project(req.project)
        if extends_clip(vars(req)):
            req = replace(req, aspect=self._aspect_of_source(project, req))
            target = replace(target, aspect=req.aspect)
        else:
            for ref in req.references:
                self._reference_file(project, ref)
        placeholders = tuple(PLACEHOLDER_URL.format(i) for i in range(1, len(req.references) + 1))
        payloads = adapter.build_payloads(self._spec(req.kind, req.family, req.variant, req.channel, req.prompt,
                                                     placeholders, target, req.duration, req.options, req.count))
        parts = (None, None, None, None) if req.typed_prompt is None else (
            req.typed_prompt, req.prompt_before, req.prompt_after,
            json.dumps({"send": req.send_roles, "roles": req.roles}, ensure_ascii=False))
        with self.db.connect() as conn:
            conn.execute(
                """INSERT INTO jobs (id, client_token, project, kind, duration, service, family, variant, model_id, channel, prompt,
                       typed_prompt, prompt_before, prompt_after, roles_json,
                       references_json, options_json, aspect, tier, target_width, target_height, count,
                       status, estimated_cost, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?)
                   ON CONFLICT (client_token) DO NOTHING""",
                (
                    uuid.uuid4().hex, client_token, req.project, req.kind, req.duration, req.service, req.family,
                    req.variant, payloads[0]["model"], req.channel, req.prompt, *parts,
                    json.dumps(req.references, ensure_ascii=False), json.dumps(req.options),
                    req.aspect, req.tier, target.width, target.height, req.count,
                    req.estimated_cost, self.clock().isoformat(),
                ),
            )
        return self._same_job_or_raise(self.job_id_for_token(client_token), req)

    def _same_job_or_raise(self, job_id: str, req: JobRequest) -> str:
        job = self.get_job(job_id)
        stored = (job["project"], job["service"], job["family"], job["variant"], job["channel"], job["prompt"], job["references"],
                  job["aspect"], job["tier"], job["options"], job["count"], job["kind"], job["duration"])
        wanted = (req.project, req.service, req.family, req.variant, req.channel, req.prompt, list(req.references),
                  job["aspect"] if extends_clip(vars(req)) else req.aspect,  # the form does not have it
                  req.tier, dict(req.options), req.count, req.kind, req.duration)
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
        if job["typed_prompt"] is None:  # the prompt was sent as typed
            job.update(typed_prompt=job["prompt"], prompt_before="", prompt_after="")
        roles = json.loads(job["roles_json"]) if job["roles_json"] else {"send": True, "roles": []}
        job["roles"] = roles["roles"] or [""] * len(job["references"])
        job["send_roles"] = roles["send"]
        job["tasks"] = [dict(task) for task in tasks]
        job["results"] = [dict(result) for result in results]
        return job

    def model_refused(self, service: str, family: str, variant: str, channel: str) -> bool:
        """Whether the last job of the model failed because the service no longer offers it."""
        with self.db.connect() as conn:
            row = conn.execute(
                """SELECT status, error_code, error_message FROM jobs
                   WHERE service = ? AND family = ? AND variant = ? AND channel = ? AND status IN ('completed', 'failed')
                   ORDER BY created_at DESC LIMIT 1""",
                (service, family, variant, channel),
            ).fetchone()
        return row is not None and row["status"] == "failed" and (
            row["error_code"] == MODEL_GONE_CODE or bool(MODEL_GONE_RE.search(row["error_message"] or "")))

    # --- running ------------------------------------------------------------------

    def run_job(self, job_id: str) -> None:
        """Publish references, submit once, poll, download. Runs in a worker thread."""
        with self._only_worker(job_id) as alone:
            try:
                claimed = (alone and not self._stopping.is_set()
                           and self._transition(job_id, "queued", "publishing"))
            except _Stopped:
                return
            if not claimed:  # already running or done: never a second submit
                return
            with self._ending(job_id):
                job = self.get_job(job_id)
                payloads = self._prepare(job)
                if payloads is not None and self._submit(job, payloads):
                    self._fetch(job_id)

    @contextmanager
    def _only_worker(self, job_id: str) -> Iterator[bool]:
        """False while another worker has the job: two would write the same files."""
        with self._running_lock:
            alone = job_id not in self._running
            self._running.add(job_id)
        try:
            yield alone
        finally:
            if alone:
                with self._running_lock:
                    self._running.remove(job_id)

    @contextmanager
    def _picture_slot(self) -> Iterator[None]:
        with self._picture_slots:
            if self._stopping.is_set():  # many pictures may be waiting, and each takes seconds
                raise _Stopped
            yield

    @contextmanager
    def _ending(self, job_id: str) -> Iterator[None]:
        """End the job after any error, as an active one cannot be checked again; a shutdown leaves it as it is."""
        try:
            yield
        except Exception as exc:
            if self._stopping.is_set():  # _Stopped, or an error because the clients are closed
                logger.info("job %s: left to the next start: %r", job_id, exc)
                return
            logger.exception("job %s: unexpected error", job_id)
            try:
                self._finish(job_id, "unknown", message=own_message("job.error.unexpected", _own_reason(exc)),
                             detail=_page_text(exc))
            except (_Stopped, sqlite3.Error) as failed:
                logger.error("job %s stays open until the next start: %r", job_id, failed)

    def _prepare(self, job: dict[str, Any]) -> list[dict[str, Any]] | None:
        """Publish the references and build the payloads; None after ending the job because that failed."""
        job_id = job["id"]
        try:
            adapter = get_adapter(job["family"], job["service"])
            project = self._project(job["project"])  # without it the paid result could not be stored
            urls: tuple[str, ...] = ()
            if extends_clip(job):
                clip = self._reference_file(project, job["references"][0], clip=True)
                publication = self.handover.publish_clip(clip, job_id=job_id)
                self._update(job_id, handover_handle=publication.handle)
                urls = publication.urls
            elif job["references"]:
                files = [self._reference_file(project, ref) for ref in job["references"]]
                together = getattr(adapter, "max_total_reference_bytes", None)
                max_bytes = adapter.max_reference_bytes
                if together is not None:
                    max_bytes = min(max_bytes, share_of([path.stat().st_size for path in files], together))
                with self._picture_slot():
                    publication = self.handover.publish(files, job_id=job_id, max_bytes=max_bytes,
                                                        formats=adapter.reference_formats,
                                                        max_pixels=adapter.max_reference_pixels)
                self._update(job_id, handover_handle=publication.handle)
                urls = publication.urls
            target = SizeOption(job["aspect"], job["tier"], job["target_width"], job["target_height"])
            return adapter.build_payloads(self._spec(job["kind"], job["family"], job["variant"], job["channel"],
                                                     job["prompt"], urls, target, job["duration"], job["options"],
                                                     job["count"]))
        except _Stopped:
            raise
        except Exception as exc:
            logger.exception("job %s: preparing failed", job_id)
            self._finish(job_id, "failed", message=own_message("job.error.prepare", _own_reason(exc)),
                         detail=_page_text(exc))
            self._release(job_id)
            return None

    def resume_pending(self, service: str) -> list[str]:
        """After a restart: end the service's open jobs without a task, and return the ids of those to poll again."""
        with self.db.connect() as conn:
            rows = conn.execute(
                f"""SELECT jobs.id, jobs.status, COUNT(job_tasks.task_id) AS task_count
                    FROM jobs LEFT JOIN job_tasks ON job_tasks.job_id = jobs.id
                    WHERE jobs.service = ? AND jobs.status IN ({",".join("?" * len(ACTIVE))}) AND jobs.created_at <= ?
                    GROUP BY jobs.id ORDER BY jobs.created_at""",
                (service, *ACTIVE, self.started_at.isoformat()),
            ).fetchall()
        label = service_label(service)
        resumed: list[str] = []
        for row in rows:
            job_id, status, task_count = row["id"], row["status"], row["task_count"]
            with self._ending(job_id):
                if status in ("queued", "publishing"):
                    self._finish(job_id, "failed", message=own_message("job.error.interrupted_before"))
                    self._release(job_id)
                elif task_count == 0:
                    self._store_unsent(job_id)
                    self._finish(job_id, "unknown", message=own_message("job.error.interrupted", service=label))
                else:
                    logger.info("job %s: resuming after restart", job_id)
                    if status == "submitting":
                        self._store_unsent(job_id)
                    if self._transition(job_id, status, "processing"):  # False: ended since, after "Check again"
                        resumed.append(job_id)
        return resumed

    def _store_unsent(self, job_id: str) -> None:
        """Images that the restart left without a task end as failed."""
        job = self.get_job(job_id)
        target = SizeOption(job["aspect"], job["tier"], job["target_width"], job["target_height"])
        urls = tuple(PLACEHOLDER_URL.format(number) for number in range(1, len(job["references"]) + 1))
        try:
            payloads = get_adapter(job["family"], job["service"]).build_payloads(self._spec(
                job["kind"], job["family"], job["variant"], job["channel"], job["prompt"], urls, target, job["duration"],
                job["options"], job["count"]))
        except ValueError:  # the model is no longer offered
            payloads = [{}] * job["count"]
        self._store_refused(job, payloads[len(job["tasks"]):],
                            own_message("job.error.interrupted", service=service_label(job["service"])))

    def _submit(self, job: dict[str, Any], payloads: Sequence[dict[str, Any]]) -> bool:
        job_id, service, label = job["id"], job["service"], service_label(job["service"])
        self._update(job_id, status="submitting")
        lost = own_message("job.unknown_hint", service=label)
        for sent, payload in enumerate(payloads):
            if self._stopping.is_set():
                self._stop_sending(job, payloads, sent)
            client = self.clients.get(service)  # the key may be removed at any time: read once
            if client is None:
                message = own_message("job.error.no_key", service=label)
                if sent == 0:
                    self._finish(job_id, "failed", message=message)
                    self._release(job_id)
                else:
                    self._lose(job, payloads[sent:], message)
                return False
            try:
                task_id = client.submit_video(payload) if job["kind"] == "video" else client.submit_image(payload)
            except SubmitOutcomeUnknown as exc:
                logger.warning("job %s: submit outcome unknown: %s", job_id, exc)
                self._lose(job, payloads[sent:], lost, _page_text(exc))
                return False  # the task may exist: keep the references, never resubmit
            except ServiceError as exc:
                if exc.http_status == 0 and self._stopping.is_set():  # it waited for a slot, or had no connection
                    self._stop_sending(job, payloads, sent)
                message = self._message_of(label, exc, rest=sent > 0)
                if sent:
                    logger.warning("job %s: submit failed: %s (request_id %s)", job_id, exc, exc.request_id)
                    # The images sent before are paid: fetch them and report the rest as failed.
                    self._store_refused(job, payloads[sent:], message, exc)
                    break
                self._finish(job_id, "failed", message=message, error=exc)
                self._release(job_id)
                return False
            except Exception as exc:
                logger.exception("job %s: submit outcome unknown", job_id)
                self._lose(job, payloads[sent:], lost, _page_text(exc))
                return False
            logger.info("job %s: submitted %s task %s", job_id, label, task_id)
            try:
                self._save(
                    """INSERT INTO job_tasks (job_id, service, task_id, payload_json, status)
                       VALUES (?, ?, ?, ?, 'processing')""",
                    (job_id, service, task_id, json.dumps(payload, ensure_ascii=False)),
                    note=f"job {job_id}: {label} task {task_id}",
                )
            except sqlite3.Error as exc:
                self._lose(job, payloads[sent:],
                           own_message("job.error.not_stored", service=label, task=task_id), str(exc))
                return False
        self._update(job_id, status="processing")
        return True

    def _stop_sending(self, job: dict[str, Any], payloads: Sequence[dict[str, Any]], sent: int) -> NoReturn:
        """Leave the job so that the next start sees that the images after the first `sent` were not sent."""
        if sent:
            self._store_refused(job, payloads[sent:], own_message("job.error.interrupted_rest"))
        self._update(job["id"], status="processing" if sent else "publishing")
        raise _Stopped

    @staticmethod
    def _message_of(label: str, error: ServiceError | None, rest: bool = False) -> str | None:
        """What the app says about an error of the service; None where the service gives the reason itself.

        `rest`: images of the job were sent before the error.
        """
        if error is not None and error.http_status == 0 and rest:
            return own_message("job.error.not_sent_rest", service=label)
        if error is not None and error.http_status == 0:
            return own_message("job.error.not_sent", service=label)
        return None if error is not None and error.message else own_message("job.error.no_reason", service=label)

    def _lose(self, job: dict[str, Any], payloads: Sequence[dict[str, Any]], message: str, detail: str = "") -> None:
        """End the job as unknown; the images without a task are kept, so that Check again names them."""
        with suppress(sqlite3.Error):  # the end below names the message too
            self._store_refused(job, payloads, message, ServiceError(0, message=detail))
        self._finish(job["id"], "unknown", message=message, detail=detail)

    def _store_refused(self, job: dict[str, Any], payloads: Sequence[dict[str, Any]], message: str | None,
                       error: ServiceError | None = None) -> None:
        """Store images without a task number as failed; `message` is one of MAYBE_SENT only for the first of them."""
        error = error or ServiceError(0)
        first = rest = (message, error.code, _page_text(error) or None, error.request_id)
        if message and json.loads(message)["key"] in MAYBE_SENT:  # the images are sent one after the other
            rest = (own_message("job.error.interrupted_before"), None, None, None)
        self._save(
            """INSERT INTO job_tasks (job_id, service, payload_json, status, message_json, error_code, error_message,
                   request_id)
               VALUES (?, ?, ?, 'failed', ?, ?, ?, ?)""",
            *((job["id"], job["service"], json.dumps(payload, ensure_ascii=False), *(rest if number else first))
              for number, payload in enumerate(payloads)),
            note=f"job {job['id']}",
        )

    # --- checking again ------------------------------------------------------------

    @staticmethod
    def can_recheck(job: dict[str, Any]) -> bool:
        """A failed or unknown job whose tasks may have images to fetch."""
        return job["status"] in ("failed", "unknown") and any(task["status"] != "failed" for task in job["tasks"])

    def claim_recheck(self, job_id: str) -> bool:
        """Mark the job as processing again if it may be checked; never sends anything."""
        job = self.get_job(job_id)
        with self._running_lock:
            running = job_id in self._running  # the worker that ended the job is still releasing the references
        if job is None or running or not self.can_recheck(job):
            return False
        with self.db.connect() as conn:
            claimed = conn.execute(
                """UPDATE jobs SET status = 'processing', message_json = NULL, error_code = NULL, error_message = NULL,
                       request_id = NULL, finished_at = NULL
                   WHERE id = ? AND status IN ('failed', 'unknown')""",
                (job_id,),
            ).rowcount == 1
        if claimed:
            logger.info("job %s: checking the service again", job_id)
        return claimed

    def recheck(self, job_id: str) -> bool:
        """Poll the job's existing tasks again and fetch finished images. Free: nothing is resent."""
        if not self.claim_recheck(job_id):
            return False
        self.continue_job(job_id)
        return True

    def continue_job(self, job_id: str) -> None:
        with self._only_worker(job_id) as alone, self._ending(job_id):
            if alone and self.get_job(job_id)["status"] in ACTIVE:
                self._fetch(job_id)

    def _fetch(self, job_id: str) -> None:
        """Poll the job's tasks to the end, then store the results; the finished ones also when a task stays open."""
        job = self.get_job(job_id)
        states: dict[str, TaskState] = {}
        still_open = self._poll(job, states)
        finished = [(number, task["task_id"], states[task["task_id"]]) for number, task in enumerate(job["tasks"], 1)
                    if task["task_id"] in states and states[task["task_id"]].status == "completed"]
        delivered = sum(len(state.result_urls) for _, _, state in finished)
        maybe_sent = _maybe_sent(job)
        lost: list[Exception] = []
        if delivered:
            self._update(job_id, status="downloading")
            lost = self._store_results(job, finished)
        if still_open:
            message, error = still_open
            self._finish(job_id, "unknown", message=message, error=error)
            return  # the open task may still read the references
        if lost:
            reason, detail = _missing_file(service_label(job["service"]), lost[0], maybe_sent)
            self._finish(job_id, "failed", detail=detail,
                         message=own_message("job.error.download", reason, failed=len(lost), total=delivered))
        elif not delivered:
            message, error = self._reason(job, states)
            self._finish(job_id, "unknown" if maybe_sent else "failed", message=message, error=error)
        elif delivered < job["count"]:
            # Some images came, some did not (e.g. a content block): keep them and say how many are missing.
            message, error = self._reason(job, states)
            self._finish(job_id, "completed", error=error, message=own_message(
                "job.partly_failed", message, failed=job["count"] - delivered, total=job["count"]))
        else:
            self._finish(job_id, "completed")
        if not maybe_sent:  # a task without a number may still read the references
            self._release(job_id)

    def _reason(self, job: dict[str, Any], states: Mapping[str, TaskState]) -> tuple[str | None, ServiceError | None]:
        """Message and error for the missing images; one that may have been charged is named first."""
        message, error = self._first_failure(job, states)
        maybe_sent = _maybe_sent(job)
        if maybe_sent and message != maybe_sent:
            message = own_message(cause=message, **json.loads(maybe_sent))
        return message, error

    def _first_failure(self, job: dict[str, Any],
                       states: Mapping[str, TaskState]) -> tuple[str | None, ServiceError | None]:
        """Message and error of the first task without a file; every task has ended."""
        label = service_label(job["service"])
        for task in job["tasks"]:
            state = states.get(task["task_id"])
            if state is None:  # never sent, or sent without an answer
                return task["message_json"], ServiceError(200, task["error_code"], task["error_message"] or "",
                                                          task["request_id"])
            if state.status == "failed":
                return self._message_of(label, state.error), state.error
            if not state.result_urls:
                return own_message("job.error.no_file", service=label), None
        return own_message("job.error.fewer", service=label), None

    def _poll(self, job: dict[str, Any], states: dict[str, TaskState]) -> tuple[str, ServiceError | None] | None:
        """Fill `states` with the tasks that ended; message and error if one stays open, else None."""
        job_id, service, label = job["id"], job["service"], service_label(job["service"])
        task_ids = [task["task_id"] for task in job["tasks"] if task["task_id"]]
        seconds = self._max_poll_seconds(job["kind"])
        deadline = self.clock() + timedelta(seconds=seconds)
        interval = MIN_VIDEO_POLL_INTERVAL if job["kind"] == "video" else 0.0
        while True:
            refused: ServiceError | None = None
            for task_id in task_ids:
                if task_id in states:
                    continue
                client = self.clients.get(service)
                if client is None:  # key removed: wait as if the task were processing
                    continue
                try:
                    state = client.get_task(task_id)
                except ServiceError as exc:
                    if exc.http_status in (401, 403):
                        refused = ServiceError(exc.http_status, exc.code or exc.http_status, exc.message, exc.request_id)
                    else:
                        logger.warning("job %s: status of %s not available: %s", job_id, task_id, exc)
                    continue
                if state.status in ("completed", "failed"):
                    states[task_id] = state
                    error = state.error
                    self._save(
                        """UPDATE job_tasks SET status = ?, cost = ?, error_code = ?, error_message = ?,
                               request_id = ? WHERE service = ? AND task_id = ?""",
                        (state.status, SERVICES[service].micros(state.credits), error.code if error else None,
                         error.message if error else None, error.request_id if error else None, service, task_id),
                        note=f"job {job_id}",
                    )
            if len(states) == len(task_ids):
                return None
            if refused is not None:  # polling on would only repeat it
                return own_message("job.error.status_refused", service=label), refused
            if self.clock() >= deadline:
                return own_message("job.error.timeout", service=label, minutes=round(seconds / 60)), None
            self.sleep(max(self._interval(service), interval))
            if self._stopping.is_set():
                raise _Stopped

    def _max_poll_seconds(self, kind: str) -> float:
        return max(self.max_poll_seconds, MAX_VIDEO_POLL_SECONDS) if kind == "video" else self.max_poll_seconds

    def _interval(self, service: str) -> float:
        return getattr(self.clients.get(service), "poll_interval", self.poll_interval)

    def _client_for_download(self, service: str):
        """The current client; while the key is removed, wait like polling does."""
        deadline = self.clock() + timedelta(seconds=self.max_poll_seconds)
        while (client := self.clients.get(service)) is None:
            if self.clock() >= deadline:
                raise RuntimeError(f"no {service_label(service)} key is set")
            self.sleep(self._interval(service))
            if self._stopping.is_set():
                raise _Stopped
        return client

    def _store_results(self, job: dict[str, Any], finished: Sequence[tuple[int, str, TaskState]]) -> list[Exception]:
        """Store the files of the tasks, each given with its place in the job; the errors of the files that are missing."""
        with self.db.connect() as conn:
            stored = {row["idx"] for row in conn.execute("SELECT idx FROM results WHERE job_id = ?", (job["id"],))}
        lost: list[Exception] = []
        for number, task_id, state in finished:
            for place, url in enumerate(state.result_urls):
                # Depends on nothing but the place of the task: one that ends later must not shift the numbers.
                index = number + place * len(job["tasks"])
                if index in stored:
                    continue
                try:
                    self._store_result(job, index, task_id, state, url)
                except Exception as exc:
                    if self._stopping.is_set():
                        raise
                    logger.exception("job %s: storing result %s failed", job["id"], index)
                    lost.append(exc)
        return lost

    def _store_result(self, job: dict[str, Any], index: int, task_id: str, state: TaskState, url: str) -> None:
        project = ensure_structure(self.settings, self._project(job["project"]).name)
        base = f"{job['id'][:8]}_{index}"
        store = self._store_clip if job["kind"] == "video" else self._store_image
        original, inbox, size, facts = store(job, project, base, url)
        meta = project / self.settings.folder_meta / f"{base}.json"
        rel = {name: path.relative_to(project).as_posix() for name, path in
               (("original", original), ("inbox", inbox), ("meta", meta))}
        write_meta(meta, {
            "job_id": job["id"],
            "result_index": index,
            "task_id": task_id,
            "service": job["service"],
            "model_id": job["model_id"],
            "family": job["family"],
            "variant": job["variant"],
            "channel": job["channel"],
            "prompt": job["prompt"],
            **_prompt_parts(job),
            "options": job["options"],
            "references": job["references"],
            "aspect": job["aspect"],
            "tier": job["tier"],
            **facts,
            "estimated_cost_usd": _usd(job["estimated_cost"]),
            "cost_usd": _usd(SERVICES[job["service"]].micros(state.credits)),
            "credits": state.credits,
            "task_image_count": len(state.result_urls),
            "original": rel["original"],
            "created_at": job["created_at"],
            "stored_at": self.clock().isoformat(),
        })
        self._save(
            """INSERT INTO results (id, job_id, idx, original_path, inbox_path, meta_path,
                   width, height, status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'inbox', ?)""",
            (uuid.uuid4().hex, job["id"], index, rel["original"], rel["inbox"], rel["meta"],
             *size, self.clock().isoformat()),
            note=f"job {job['id']}",
        )
        self.on_result(job["project"])

    def _store_image(self, job: dict[str, Any], project: Path, base: str, url: str) -> Stored:
        """The original as downloaded, and a PNG in exactly the wanted size in the inbox."""
        folder = project / self.settings.folder_original
        download = folder / f".{base}.download"
        self._client_for_download(job["service"]).download(url, download)
        with self._picture_slot():
            try:
                extension = image_extension(download)
            except ValueError as exc:
                download.unlink(missing_ok=True)
                raise UserError(str(exc), "error.upload_not_media", name=base) from exc
            original = folder / f"{base}.{extension}"
            download.replace(original)
            with Image.open(original) as source:
                img = ImageOps.exif_transpose(source)
                img.load()
            size = (job["target_width"], job["target_height"])
            inbox = project / self.settings.folder_inbox / f"{base}.png"
            save_png(fit_exact(img, *size), inbox)
        return original, inbox, size, {"target_size": list(size), "render_size": list(img.size)}

    def _store_clip(self, job: dict[str, Any], project: Path, base: str, url: str) -> Stored:
        """The clip as downloaded goes into the inbox; a second copy as original would only take space."""
        download = project / self.settings.folder_original / f".{base}.download"
        self._client_for_download(job["service"]).download(url, download, max_bytes=MAX_VIDEO_BYTES)
        facts = self.clips.facts(download)
        if facts is None:
            download.unlink(missing_ok=True)
            raise UserError("the downloaded file is not a readable video", "error.upload_not_media", name=base)
        inbox = project / self.settings.folder_inbox / f"{base}.{clip_extension(download)}"
        download.replace(inbox)
        size = (facts.width, facts.height)
        return inbox, inbox, size, {"kind": "video", "duration": job["duration"], "render_size": list(size),
                                    "clip_seconds": round(facts.duration, 3), "fps": round(facts.fps, 3),
                                    "codec": facts.codec, "has_audio": facts.has_audio}

    # --- helpers --------------------------------------------------------------------

    @staticmethod
    def _spec(kind, family, variant, channel, prompt, urls, target, duration, options, count,
              ) -> GenerationSpec | VideoSpec:
        if kind == "video":
            options = dict(options)
            inputs = options.pop("inputs", FRAMES)
            return VideoSpec(family=family, variant=variant, channel=channel, prompt=prompt, inputs=inputs,
                             image_urls=tuple(urls), resolution=target.tier, duration=duration or 0,
                             aspect=target.aspect, options=options)
        return GenerationSpec(family=family, variant=variant, channel=channel, prompt=prompt,
                              reference_urls=tuple(urls), target=target, options=dict(options), count=count)

    def _project(self, name: str) -> Path:
        check_share(self.settings)
        try:
            return project_dir(self.settings, name)
        except NotFound as exc:
            raise UserError(f"unknown project: {name}", "error.project", name=name) from exc

    def _aspect_of_source(self, project: Path, req: JobRequest) -> str:
        """The ratio of the model nearest to the clip to extend, after checking the clip."""
        adapter = get_adapter(req.family, req.service)
        caps = adapter.capabilities(req.variant, req.channel)
        if not caps.extends or len(req.references) != 1:
            return ""  # checked_video says what is wrong
        path = self._reference_file(project, req.references[0], clip=True)
        facts = self.clips.facts(path)
        if facts is None:
            raise UserError(f"no readable clip: {req.references[0]}", "error.clip_unreadable", path=req.references[0])
        size, most = path.stat().st_size, adapter.max_clip_bytes
        if most is not None and size > most:
            raise UserError(f"{size} bytes are too many for the clip to extend", "error.clip_too_large",
                            size=math.ceil(size / MIB), max=most // MIB, service=service_label(req.service))
        return closest_ratio(f"{facts.width}:{facts.height}", caps.aspects)

    @staticmethod
    def _reference_file(project: Path, rel: str, clip: bool = False) -> Path:
        if not rel or Path(rel).is_absolute():
            raise UserError(f"invalid reference: {rel!r}", "error.reference_missing", path=rel)
        try:
            path = resolve_inside(project, rel)
        except NotFound as exc:
            raise UserError(f"reference outside the project: {rel}", "error.reference_missing", path=rel) from exc
        if not path.is_file() or not (is_video_name if clip else is_image_name)(path.name):
            raise UserError(f"reference is not {'a clip' if clip else 'an image file'}: {rel}", "error.reference_missing", path=rel)
        return path

    def job_id_for_token(self, client_token: str) -> str | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT id FROM jobs WHERE client_token = ?", (client_token,)).fetchone()
        return row["id"] if row else None

    def _transition(self, job_id: str, old: str, new: str) -> bool:
        return self._save("UPDATE jobs SET status = ? WHERE id = ? AND status = ?", (new, job_id, old),
                          note=f"job {job_id}") == 1

    def _save(self, sql: str, *rows: Sequence[Any], note: str = "") -> int:
        """Write `rows` and return how many changed; repeated while the database refuses it (full disk, lock), because
        what a running job stores is paid already."""
        deadline = self.clock() + timedelta(seconds=self.max_poll_seconds)
        refused = False
        while True:
            try:
                with self.db.connect() as conn:
                    return conn.executemany(sql, rows).rowcount
            except sqlite3.OperationalError as exc:
                if not refused:
                    logger.warning("%s: the database refuses a write, trying again: %s", note, exc)
                refused = True
                if self._stopping.is_set():
                    raise _Stopped from exc
                if self.clock() >= deadline:
                    raise
            self.sleep(self.poll_interval)

    def _update(self, job_id: str, **values: Any) -> None:
        columns = ", ".join(f"{name} = ?" for name in values)
        self._save(f"UPDATE jobs SET {columns} WHERE id = ?", (*values.values(), job_id), note=f"job {job_id}")

    def _finish(self, job_id: str, status: str, *, message: str | None = None, error: ServiceError | None = None,
                detail: str = "") -> None:
        """End the job: `message` from own_message, `error` in the words of the service or `detail` of an exception."""
        error = error or ServiceError(0, message=detail)
        if message or error.message:
            logger.warning("job %s %s: %s %s (HTTP %s, code %s, request_id %s)", job_id, status, message or "",
                           error.message, error.http_status, error.code, error.request_id)
        self._save(
            """UPDATE jobs SET status = ?, message_json = ?, error_code = ?, error_message = ?, request_id = ?,
                   finished_at = ?, cost = (SELECT SUM(cost) FROM job_tasks WHERE job_id = jobs.id)
               WHERE id = ?""",
            (status, message, error.code, _page_text(error) or None, error.request_id, self.clock().isoformat(),
             job_id),
            note=f"job {job_id}",
        )

    def _release(self, job_id: str) -> None:
        if not self.settings.webtemp_delete_on_complete:
            return
        try:  # the job has ended already: an error here must not reach _ending
            job = self.get_job(job_id)
            if job and job["handover_handle"]:
                self.handover.release(job["handover_handle"])
        except Exception:
            logger.exception("job %s: releasing reference copies failed", job_id)
