"""Generate page, price, reference upload, job status, costs and balance."""

import asyncio
import json
import logging
import uuid
from collections import Counter
from collections.abc import Callable, Collection, Mapping
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any, NamedTuple
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from ..db import Database
from ..errors import UserError
from ..fileops import place_without_overwrite
from ..gallery import SORTS
from ..imaging import image_extension
from ..inbox import count_inbox
from ..jobs import (ACTIVE, FINAL, MAYBE_SENT, FormAlreadySent, JobRequest, JobService, extends_clip,
                    sent_roles, takes_roles)
from ..folders import chosen_folders, folder_order
from ..library import chosen_images, filter_library, library_folders, library_lists
from ..models import Capabilities, GenerationSpec, get_adapter, services_with
from ..models.catalog import (DEFAULT_MODEL, REPLACED, Choice, channels_at, extends_clips, model_by_key, model_key_for,
                              model_label, providers_of, providers_that_extend, resolve_choice, resolve_model, setting_names)
from ..models.sizes import aspects, closest_ratio, find_size, pick_tier, tiers
from ..models.video import EXTEND, FRAMES, VideoSpec
from ..moved_files import current_paths
from ..paging import PAGE_SIZES, chosen_size, page_of, page_size
from ..project_rename import former_names
from ..project_use import name_today, refuse_former_name
from ..projects import NotFound, project_dir, references_folder
from ..prompt_text import MAX_ROLE_CHARS, MAX_TEXT_CHARS, clean_role, clean_text, compose_prompt
from ..reference_roles import remember_roles
from ..service_choice import pick_service
from ..services import SERVICES, AccountError, service_label
from .deps import (TEMPLATES, age_parts, current_language, decimal, json_error, own_texts, render, service_and_channel,
                   usable_services, wants_json)
from .entry_view import page_entries
from .gallery_actions import file_system_error
from .generate_video import VIDEO_DEFAULTS, fit_video_values, video_context, video_job_request
from .pages import not_found, project_or_404
from .uploads import length_refusal, remove_staged, stage_uploads, upload_stem

router = APIRouter()
logger = logging.getLogger("visuai_atelier.jobs")

DEFAULTS = {
    "provider": "openai",
    "model": DEFAULT_MODEL,
    "channel": "standard",
    "aspect": "16:9",
    "tier": "Full HD",
    "count": "1",
}
# Fields of the card that no model or setting decides; never part of the last used values
CARD_FIELDS = {
    "prompt": "",
    "prompt_before": "",
    "prompt_after": "",
    "omit_before": "",  # "1": the text stands in the form and is not sent
    "omit_after": "",
    "send_roles": "1",  # "0": the roles stand in the form and are not sent
    "length_by_hand": "",  # "1": the times in the text do not decide the length of the clip
    "service_for": "",  # the model group for which `service` was chosen; empty while it is preselected
    "service_from": "",  # who chose it: "hand", or "job" for the values of an earlier job
    "fixed_service": "",  # "<model group>:<service>" of the chosen preset
}
FIELDS = ("kind", *DEFAULTS, "service", "client_token", "estimated_cost")
TEXTS = ("prompt", "prompt_before", "prompt_after")
PER_REFERENCE = ("references", "roles", "roles_cleared")
OTHER_ESTIMATE_SECONDS = 2.0  # longest wait for the price at the service that is not chosen
REFERENCE_LIMITS = ("error.video_images", "error.too_many_references", "error.too_many_references_one",
                    "error.no_references")
BALANCE_CACHE = timedelta(seconds=60)
JOB_HISTORY_LIMIT = 200
MAX_STATE_IDS = 50  # as MAX_IDS in finished.js
MESSAGE_PROMPT_CHARS = 100
MODES = ("image", "video")  # first = default
LAST_VALUES = {"image": "ui.last_generation", "video": "ui.last_video"}  # settings with the values sent last
COST_DAYS = 30
# SQL on job_tasks AS task: an image without a task number that may have been charged
IMAGE_LOST = f"""(task.task_id IS NULL
    AND json_extract(task.message_json, '$.key') IN ({", ".join(f"'{key}'" for key in MAYBE_SENT)}))"""
# SQL on jobs: ended, and the service may have charged for an image without naming the amount
COST_UNKNOWN = f"""(status = 'unknown' OR status IN ('completed', 'failed') AND EXISTS (
    SELECT 1 FROM job_tasks AS task WHERE task.job_id = jobs.id
        AND (task.status = 'completed' AND task.cost IS NULL OR {IMAGE_LOST})))"""
# SQL on jobs: the estimate to show while the cost is not known; none when a failed job was not charged
ESTIMATE = f"CASE WHEN status != 'failed' OR {COST_UNKNOWN} THEN estimated_cost END"
# SQL on jobs: the cost to show; a part of it only where there is no estimate to show instead
KNOWN_COST = f"""CASE WHEN status IN ('completed', 'failed') AND NOT {COST_UNKNOWN} THEN cost
    WHEN estimated_cost IS NULL THEN NULLIF(cost, 0) END"""


def run_in_worker(app, func, *args) -> None:
    """Run job work in a thread of the job pool; the app waits for these briefly on shutdown."""
    def ended(future: Future) -> None:
        app.state.workers.discard(future)
        if not future.cancelled() and (error := future.exception()):
            logger.error("a job worker failed", exc_info=error)

    future = app.state.job_pool.submit(func, *args)
    app.state.workers.add(future)
    future.add_done_callback(ended)


def resume_jobs(app, service: str) -> None:
    """After a restart: a worker for each open job of the service, so that none waits for another."""
    for job_id in app.state.jobs.resume_pending(service):
        run_in_worker(app, app.state.jobs.continue_job, job_id)


def start_job(app, job_id: str) -> None:
    run_in_worker(app, app.state.jobs.run_job, job_id)


def create_job_with_key(app, req: JobRequest, client_token: str) -> tuple[str, bool] | None:
    """The job id and whether the job is new; None, and no job stored, when the job's service takes no jobs.

    ProjectRenamed if the project was renamed since the page asked for the job."""
    # The lock that web/settings_page.py _save_and_apply holds: removing the key either sees this job as
    # running or happens before it, never in between.
    with app.state.service_lock:
        refuse_former_name(app.state.settings, app.state.db, req.project)
        if req.service not in usable_services(app):
            return None
        known = app.state.jobs.job_id_for_token(client_token)
        return app.state.jobs.create_job(req, client_token), known is None


def claim_recheck(app, job: dict[str, Any]) -> bool | None:
    """JobService.claim_recheck under the lock of create_job_with_key; None when the job's service has no key."""
    jobs = app.state.jobs
    with app.state.service_lock:
        return None if jobs.clients.get(job["service"]) is None else jobs.claim_recheck(job["id"])


@dataclass
class GenerationForm:
    values: dict[str, str]  # the single fields
    references: list[str] = field(default_factory=list)  # in order
    roles: list[str] = field(default_factory=list)  # one per reference, or none at all
    cleared: list[bool] = field(default_factory=list)  # per reference: the user emptied its role


async def read_generation_form(request: Request) -> GenerationForm:
    """All fields of the card (the model's settings vary), the texts unstripped."""
    data = await request.form()

    def text(value: object) -> str:
        # A form sends line breaks as CR LF; the browser counts them as one character, and so does the limit.
        return str(value).replace("\r\n", "\n")

    values = dict.fromkeys(FIELDS, "") | CARD_FIELDS
    for name, value in data.items():
        if name not in PER_REFERENCE:
            values[name] = text(value) if name in TEXTS else str(value).strip()
    values["send_roles"] = "0" if values["send_roles"] == "0" else "1"
    return GenerationForm(values, [str(ref) for ref in data.getlist("references")],
                          [text(role) for role in data.getlist("roles")],
                          [value == "1" for value in data.getlist("roles_cleared")])


def is_video(values: dict[str, str]) -> bool:
    return values.get("kind") == "video"


def defaults_of(kind: str) -> dict[str, str]:
    return {"kind": kind, **(VIDEO_DEFAULTS if kind == "video" else DEFAULTS)}


def shown_choice(values: dict[str, str], service: str) -> Choice:
    """The valid choice closest to the form values; puts it and valid setting values back into values.

    Used to show the form and to price a draft with stale values; never when sending.
    """
    choice = resolve_choice(values.get("provider", ""), values.get("model", ""), values.get("channel", ""), service,
                            "video" if is_video(values) else "image")
    values.update(provider=choice.provider.key, model=choice.model.key, channel=choice.channel)
    for setting in choice.capabilities.settings:
        if values.get(setting.name) not in setting.values:
            values[setting.name] = setting.default
    return choice


def with_text(req: JobRequest, form: GenerationForm) -> JobRequest:
    """`req` with the parts of its text as typed, and as prompt the text composed of them."""
    typed, images = form.values["prompt"], len(form.references)
    if not typed.strip():
        raise UserError("prompt must not be empty", "error.prompt_empty")
    if len(form.roles) not in (0, images) or len(form.cleared) not in (0, images):
        raise UserError("the roles do not fit the references", "error.form_incomplete")
    roles = [clean_role(role) for role in form.roles] or [""] * images
    before, after = ("" if form.values[f"omit_{part}"] == "1" else clean_text(form.values[f"prompt_{part}"])
                     for part in ("before", "after"))
    if any(len(role) > MAX_ROLE_CHARS for role in roles):
        raise UserError(f"a role must not exceed {MAX_ROLE_CHARS} characters", "error.role_too_long",
                        max=MAX_ROLE_CHARS)
    if max(len(before), len(after)) > MAX_TEXT_CHARS:
        raise UserError(f"a text must not exceed {MAX_TEXT_CHARS} characters", "error.text_too_long",
                        max=MAX_TEXT_CHARS)
    req = replace(req, typed_prompt=typed, prompt_before=before, prompt_after=after, roles=roles,
                  send_roles=form.values["send_roles"] == "1")
    caps = get_adapter(req.family, req.service).capabilities(req.variant, req.channel)
    prompt = compose_prompt(typed, sent_roles(vars(req)), before, after, caps.mention, caps.role_separator,
                            (caps.extend_lead or "") if extends_clip(vars(req)) else "")
    added = len(prompt) - len(typed)
    if added and len(prompt) > caps.max_prompt_chars:
        raise UserError(f"the text must not exceed {caps.max_prompt_chars} characters", "error.sent_too_long",
                        length=len(prompt), added=added, max=caps.max_prompt_chars)
    return replace(req, prompt=prompt)


def job_request(project: str, form: GenerationForm) -> JobRequest:
    """The job exactly as the form names it; an unknown model, service or channel is refused, not replaced."""
    build = video_job_request if is_video(form.values) else image_job_request
    return with_text(build(project, form.values, form.references), form)


def image_job_request(project: str, values: dict[str, str], references: list[str]) -> JobRequest:
    try:
        count = int(values["count"] or 1)
    except ValueError as exc:
        raise UserError("count must be a number", "error.count_number") from exc
    model = model_by_key(values["model"])
    service = values["service"]
    if service not in services_with(model.family, model.variant):
        raise UserError(f"{model.key} is not offered by {service!r}", "error.service")
    adapter = get_adapter(model.family, service)
    try:
        adapter.model_id(model.variant, values["channel"])
    except ValueError as exc:
        raise UserError(f"unknown channel: {values['channel']}", "error.model") from exc
    settings = adapter.capabilities(model.variant, values["channel"]).settings
    estimate = values.get("estimated_cost", "")
    return JobRequest(
        project=project,
        family=model.family,
        variant=model.variant,
        channel=values["channel"],
        prompt=values["prompt"],
        references=references,
        aspect=values["aspect"],
        tier=values["tier"],
        # Only this model's settings; fields of other models in the form are ignored.
        options={setting.name: values[setting.name] for setting in settings if values.get(setting.name)},
        count=count,
        estimated_cost=decimal(estimate, 12),
        service=service,
    )


def model_warning(app, choice: Choice, service: str) -> str:
    """Why jobs of the choice may fail: "refused", "gone", "changed" or ""."""
    model = choice.model
    if app.state.jobs.model_refused(service, model.family, model.variant, choice.channel):
        return "refused"
    return app.state.service_check.warning(
        service, get_adapter(model.family, service).model_id(model.variant, choice.channel))


def model_fields_context(app, values: dict[str, str], images: int = 0, service: str = "",
                         untouched: Collection[str] = ()) -> dict[str, Any]:
    """What _model_row.html and _image_row.html or _video_row.html need; corrects `values` in place.

    `service`, if given, is shown as long as it takes jobs, whatever `values` and the settings name.
    `untouched` are the settings that stand at the default of the model shown before.
    """
    values.update(CARD_FIELDS | values)
    kind = "video" if is_video(values) else "image"
    _, model = resolve_model(values.get("provider", ""), values.get("model", ""), kind)
    providers = providers_of(kind)
    if kind == "video" and values.get("inputs") == EXTEND and images:
        providers = providers_that_extend()
        if not extends_clips(model):
            model = providers[0].models[0]
            values.update(provider=providers[0].key, model=model.key)
    usable = usable_services(app)
    chosen = values.get("service", "") if values["service_for"] == model.group else ""
    group, _, fixed = values["fixed_service"].partition(":")
    offered = services_with(model.family, model.variant)
    if service not in usable or service not in offered:
        service = pick_service(app.state.db, model, usable, chosen or (fixed if group == model.group else ""))
    kept = service == chosen
    values.update(service=service, service_for=model.group if kept else "",
                  service_from=(values["service_from"] or "hand") if kept else "")
    choice = shown_choice(values, service)
    not_kept = {*untouched, *(setting.name for setting in choice.capabilities.settings)}
    context = {
        "kind": kind,
        "choice": choice,
        "providers": providers,
        "values": values,
        "max_references": choice.capabilities.max_references,
        "service": service,
        "offered_services": offered,
        "usable_services": usable,
        "can_generate": service in usable,
        "model_warning": model_warning(app, choice, service),
        "first_channel": choice.channels[0],
        "service_channels": {key: channels_at(model, key) for key in offered},
        # Chosen values of settings that only other models or services have; they come back with these.
        "kept_settings": {name: values[name] for name in setting_names(kind)
                          if name not in not_kept and values.get(name)},
    }
    if kind == "video":
        return context | video_context(values, choice, images)
    try:
        values["tier"] = pick_tier(values["aspect"], values["tier"])
    except UserError:
        values["aspect"], values["tier"] = DEFAULTS["aspect"], DEFAULTS["tier"]
    count = decimal(values["count"], 3) or 1
    values["count"] = str(min(max(count, 1), choice.capabilities.max_count))
    return context | {"aspects": aspects(), "tiers": tiers(values["aspect"]),
                      "cropped": crop_note(choice.capabilities, values["aspect"])}


def crop_note(caps: Capabilities, aspect: str) -> tuple[str, str] | None:
    """The key of the note on a ratio that the model does not take, and the ratio it is cropped from."""
    if not caps.ratios or aspect in caps.ratios:
        return None
    with_reference = aspect in (caps.reference_ratios or caps.ratios)
    key = "generate.cropped_without_reference" if with_reference else "generate.cropped"
    return key, closest_ratio(aspect, caps.ratios)


LIBRARY_VIEWS = ("refs", "recent", "selected")  # first = default


def library_context(request: Request, name: str, project: Path, view: str, folder: str, query: str,
                    number: object, references: list[str]) -> dict[str, Any]:
    """What _library.html needs for one page of one view; unknown values fall back to the first.

    `references` are the images of the view selected, which has no pages.
    """
    settings = request.app.state.settings
    db = request.app.state.db
    sort = db.get_setting("ui.library_sort")
    sort = sort if sort in SORTS else SORTS[0]
    view = view if view in LIBRARY_VIEWS else LIBRARY_VIEWS[0]
    refs, recent = library_lists(settings, project, sort, order=folder_order(db, settings), folders=chosen_folders(db))
    folders = library_folders(refs)
    folder = folder if folder in dict(folders) else ""
    if view == "selected":
        found = filter_library(chosen_images(settings, project, references), "", query)
    else:
        found = filter_library(refs if view == "refs" else recent, folder, query)
    page = page_of(len(found), number, page_size(db.get_setting("ui.page_size")))
    return {
        "library_view": view,
        "library_images": found if view == "selected" else found[page.start:page.end],
        "library_counts": {"refs": len(refs), "recent": len(recent), "selected": len(references)},
        "library_folders": folders,
        "library_folder": folder,
        "library_query": query,
        "library_sort": sort,
        "sorts": SORTS,
        "library_page": page,
        "page_sizes": PAGE_SIZES,
        "upload_max_mb": settings.upload_max_mb,
    }


def generate_page(
    request: Request,
    name: str,
    status_code: int = 200,
    form: GenerationForm | None = None,
    service: str = "",
    error: str | None = None,
    error_key: str | None = None,
    error_params: dict[str, object] | None = None,
    from_job: str | None = None,
    missing_from_job: list[str] | None = None,
    missing_roles: bool = False,
    end_frame: str = "",
    job_inputs: str = "",
    mode: str = "",
) -> HTMLResponse:
    project = project_or_404(request, name)
    if form is None:
        kind = mode if mode in MODES else request.app.state.db.get_setting("ui.generate_mode")
        kind = kind if kind in MODES else MODES[0]
        last = request.app.state.db.get_setting(LAST_VALUES[kind]) or {}
        # Keys the form does not know (e.g. "variant") are ignored; without "model" the default opens.
        form = GenerationForm(defaults_of(kind) | {str(key): str(value) for key, value in last.items()})
    images = len(form.references)
    fields = model_fields_context(request.app, dict(form.values), images, service)
    request.app.state.db.keep_setting("ui.generate_mode", fields["kind"])
    draft = request.app.state.drafts.get(request.state.user.id, name, fields["kind"])
    response = render(
        request,
        "generate.html",
        status_code=status_code,
        project=name,
        client_token=uuid.uuid4().hex,
        selected_references=form.references,
        # Another number of roles is refused; shown by position, they would stand at the wrong images.
        selected_roles=form.roles if len(form.roles) == images else [""] * images,
        selected_cleared=form.cleared if len(form.cleared) == images else [False] * images,
        **library_context(request, name, project, "refs", "", "", 1, form.references),
        references_folder=references_folder(request.app.state.db, request.app.state.settings, project),
        **fields,
        error=error,
        error_key=error_key,
        error_params=error_params or {},
        from_job=from_job,
        missing_from_job=missing_from_job or [],
        missing_roles=missing_roles,
        end_frame=end_frame,
        job_inputs=job_inputs,
        entry_data=page_entries(request, name, fields["kind"]),
        draft_data={"user": request.state.user.id, "stored": draft and draft.as_json(),
                    "former": former_names(request.app.state.settings, request.app.state.db, name)},
    )
    response.headers["Cache-Control"] = "no-store"  # Back would show the presets and roles of the first visit
    return response


def values_from_job(job: dict[str, Any]) -> dict[str, str]:
    """Form values of a stored job; a model the catalog does not have is left empty and resolves to the default."""
    family, variant = REPLACED.get((job["family"], job["variant"]), (job["family"], job["variant"]))
    provider, model = model_key_for(family, variant, job["kind"]) or ("", "")
    values = defaults_of(job["kind"]) | {"provider": provider, "model": model, "service": job["service"],
                         "service_for": model_by_key(model, job["kind"]).group if model else "",
                         "service_from": "job",
                         "channel": job["channel"], "tier": job["tier"]}
    if job["aspect"]:
        values["aspect"] = job["aspect"]
    if job["kind"] == "video":
        values["duration"] = str(job["duration"])
    else:
        values["count"] = str(job["count"])
    values.update({str(key): str(value) for key, value in job["options"].items()})
    values.update(prompt=job["typed_prompt"], prompt_before=job["prompt_before"], prompt_after=job["prompt_after"],
                  send_roles="1" if job["send_roles"] else "0")
    return values


@router.get("/projects/{name}/generate", response_class=HTMLResponse)
def generate_form(request: Request, name: str, from_job: str | None = Query(None, alias="from"),
                  mode: str = "", tier: str = "") -> HTMLResponse:
    """`mode` is image or video; with `from` the values come from that job, `tier` replaces its size or resolution."""
    if from_job is None:
        return generate_page(request, name, mode=mode)
    project = project_or_404(request, name)
    job = request.app.state.jobs.get_job(from_job)
    if job is None or job["project"] != name:
        raise not_found()
    form, missing = GenerationForm(values_from_job(job)), {}
    for path, role in zip(job["references"], job["roles"], strict=True):
        try:
            JobService._reference_file(project, path, clip=extends_clip(job))
            form.references.append(path)
            form.roles.append(role)
        except UserError:
            missing[path] = role
    end_frame = ""
    if job["kind"] == "video" and job["options"].get("inputs", FRAMES) == FRAMES and job["references"][:1] == list(missing)[:1]:
        end_frame = "".join(form.references)  # alone it would become the start frame
        form.references, form.roles = [], []
    if tier:
        form.values["tier"] = tier
    return generate_page(request, name, form=form, from_job=from_job, missing_from_job=list(missing),
                         missing_roles=takes_roles(job) and any(missing.values()), end_frame=end_frame,
                         job_inputs=form.values.get("inputs", ""))


@router.get("/projects/{name}/library", response_class=HTMLResponse)
def library_part(request: Request, name: str, view: str = "", folder: str = "", q: str = "", sort: str = "",
                 page: str = "1", size: str = "", ref: list[str] = Query([])) -> HTMLResponse:
    """The library alone, for generate.js, which also writes the limit note; a valid sort or size is kept."""
    project = project_or_404(request, name)
    db = request.app.state.db
    if sort in SORTS:
        db.keep_setting("ui.library_sort", sort)
    if (chosen := chosen_size(size)) is not None:
        db.keep_setting("ui.page_size", chosen)
    return render(request, "_library.html", project=name, selected_references=[],
                  references_folder=references_folder(db, request.app.state.settings, project),
                  **library_context(request, name, project, view, folder, q, page, ref))


@router.get("/projects/{name}/last-job", response_class=HTMLResponse)
def last_job(request: Request, name: str) -> HTMLResponse:
    """Status line of the project's newest job; empty without one."""
    project_or_404(request, name)
    with request.app.state.db.connect() as conn:
        job = conn.execute(
            """SELECT id, status, service, channel, family, variant, kind, model_id, created_at, finished_at,
                      message_json, error_message,
                      (SELECT COUNT(*) FROM results WHERE job_id = jobs.id AND status = 'inbox') AS inbox
               FROM jobs WHERE project = ? ORDER BY created_at DESC LIMIT 1""",
            (name,),
        ).fetchone()
    if job is None:
        return HTMLResponse("")
    age_key, age_number = age_parts(request.app.state.clock(), datetime.fromisoformat(job["created_at"]))
    return render(request, "_last_job.html", project=name, job=dict(job), running=job["status"] in ACTIVE,
                  model=model_label(job["family"], job["variant"], job["kind"]) or job["model_id"],
                  model_key=(model_key_for(job["family"], job["variant"], job["kind"]) or ("", ""))[1],
                  refused=request.app.state.jobs.model_refused(job["service"], job["family"], job["variant"],
                                                               job["channel"]),
                  age_key=age_key, age_number=age_number)


@router.get("/projects/{name}/model-fields", response_class=HTMLResponse)
def model_fields(request: Request, name: str) -> HTMLResponse:
    """Both chip rows for another provider, model, channel or aspect ratio; the output row replaces its own by id.

    `images` is the number of chosen images, `untouched` as in model_fields_context with spaces between the names.
    """
    project_or_404(request, name)
    query = dict(request.query_params)
    untouched = query.pop("untouched", "").split()
    values = defaults_of("video" if is_video(query) else "image") | query
    values.pop("prompt", None)
    images = decimal(values.pop("images", ""), 3) or 0
    context = model_fields_context(request.app, values, images, untouched=untouched)
    row = render(request, "_model_row.html", project=name, **context)
    template = "_video_row.html" if is_video(values) else "_image_row.html"
    output_row = TEMPLATES.get_template(template).render(row.context | {"oob": True})
    return HTMLResponse(row.body.decode() + output_row)


def estimate_payloads(app, name: str, values: dict[str, str], references: list[str], service: str,
                      exact: bool = False) -> tuple[list[dict[str, Any]], tuple[int, int, int] | None]:
    """The tasks that the form would send to `service`, and image count, width and height (None for a clip).

    `exact`: UserError if a clip would get another resolution or length there.
    """
    values = values | CARD_FIELDS | {"prompt": "-"}  # the price does not depend on the text
    choice = shown_choice(values, service)  # a draft can carry a model or setting values the catalog does not offer
    values["service"] = service
    if is_video(values):
        # The price is shown before the image is chosen.
        references = references or [""] * choice.capabilities.min_images
        tier, duration = values.get("tier"), values.get("duration")
        fit_video_values(values, choice.capabilities, len(references))
        if exact and values["tier"] != tier:
            raise UserError(f"{service} has no {tier}", "generate.price_no_resolution", resolution=tier)
        if exact and values["duration"] != duration:
            raise UserError(f"{service} makes no clip of {duration} s", "generate.price_no_length", seconds=duration)
    else:
        try:
            # A draft can carry a size tier that the chosen aspect ratio does not offer.
            values["tier"] = pick_tier(values["aspect"], values["tier"])
        except UserError:
            pass
    req = job_request(name, GenerationForm(values, references))
    base = app.state.settings.public_base_url
    urls = tuple(f"{base}/webtemp/estimate/ref-{i:02d}.png" for i in range(1, len(references) + 1))
    if req.kind == "video":
        options = {key: value for key, value in req.options.items() if key != "inputs"}
        clip = VideoSpec(family=req.family, variant=req.variant, channel=req.channel, prompt=req.prompt,
                         inputs=req.options.get("inputs", FRAMES), image_urls=urls, resolution=req.tier,
                         duration=req.duration or 0, aspect=req.aspect, options=options)
        return get_adapter(req.family, service).build_payloads(clip), None
    spec = GenerationSpec(family=req.family, variant=req.variant, channel=req.channel, prompt=req.prompt,
                          reference_urls=urls, target=find_size(req.aspect, req.tier), options=req.options,
                          count=req.count)
    size = (req.count, spec.target.width, spec.target.height)
    return get_adapter(req.family, service).build_payloads(spec), size


def no_price_reason(error: UserError) -> tuple[str, dict[str, Any]] | None:
    """Text key and values for what the service does not have; None for any other error."""
    if error.key in ("generate.price_no_resolution", "generate.price_no_length"):
        return error.key, error.params
    if error.key == "error.enhancement_with_references":
        return "generate.price_needs_enhancement", {}
    limit = error.params.get("max", 0)  # error.no_references has none
    if error.key == "error.count" or error.params.get("inputs") == FRAMES:
        return ("generate.price_max_images", {"max": limit}) if limit else ("generate.price_no_images", {})
    if error.key in REFERENCE_LIMITS:
        return ("generate.price_max_references", {"max": limit}) if limit else ("generate.price_no_references", {})
    return None


async def estimate_at(app, name: str, values: dict[str, str], references: list[str], service: str,
                      exact: bool = False) -> tuple[int | None, tuple[int, int, int] | None,
                                                    tuple[str, dict[str, Any]] | None]:
    """The price in micro-USD, the size and no_price_reason; all None without a key or an answer."""
    account = app.state.accounts.get(service)
    if account is None:
        return None, None, None
    try:
        payloads, size = estimate_payloads(app, name, values, references, service, exact)
        equal = Counter(json.dumps(payload, sort_keys=True) for payload in payloads)  # one task per image
        total = 0
        for text, count in equal.items():
            payload = json.loads(text)
            price = await asyncio.get_running_loop().run_in_executor(
                app.state.price_pools[service], account.estimate_cost, payload.pop("model"), payload)
            if price is None:
                return None, size, None
            total += price * count
    except UserError as exc:
        return None, None, no_price_reason(exc)
    except (ValueError, AccountError):
        return None, None, None
    return SERVICES[service].micros(total), size, None


@router.post("/projects/{name}/estimate", response_class=HTMLResponse, dependencies=[Depends(project_or_404)])
async def estimate(request: Request, name: str) -> HTMLResponse:
    """The price at the chosen service, and at each usable one for the service chip."""
    app = request.app
    form = await read_generation_form(request)
    values, references = form.values, form.references
    _, model = resolve_model(values["provider"], values["model"], "video" if is_video(values) else "image")
    offered = services_with(model.family, model.variant)
    chosen = values["service"] if values["service"] in offered else offered[0]
    usable = [service for service in offered if service in usable_services(app)]
    if is_video(values):  # the other services are asked for what the chosen one would make
        caps = shown_choice(values, chosen).capabilities
        fit_video_values(values, caps, len(references) or caps.min_images)
    asked = list(dict.fromkeys([chosen, *usable]))

    async def at_other(service: str):
        try:
            return await asyncio.wait_for(estimate_at(app, name, values, references, service, exact=True),
                                          OTHER_ESTIMATE_SECONDS)
        except TimeoutError:
            return None, None, None

    results = await asyncio.gather(*(estimate_at(app, name, values, references, service) if service == chosen
                                     else at_other(service) for service in asked))
    prices = dict(zip(asked, results, strict=True))
    cost, size, _ = prices[chosen]
    return render(request, "_price.html", cost=cost, size=size,
                  service_costs={service: (prices[service][0], prices[service][2]) for service in usable})


@router.post("/projects/{name}/generate", response_model=None)
async def submit_generation(request: Request, name: str, project: Path = Depends(project_or_404)) -> Response:
    if not usable_services(request.app):
        raise HTTPException(status_code=503, detail="no service with a key is switched on")
    form = await read_generation_form(request)
    moved = await run_in_threadpool(current_paths, request.app.state.db, project, form.references)
    form.references = [moved.get(path, path) for path in form.references]  # the page may be older than a rename
    values = form.values
    refuse = partial(run_in_threadpool, generate_page, request, name, form=form, service=values["service"])
    try:
        if not values["client_token"] or not values["service"]:
            raise UserError("the form is incomplete; reload the page", "error.form_incomplete")
        req = job_request(name, form)
        created = await run_in_threadpool(create_job_with_key, request.app, req, values["client_token"])
    except FormAlreadySent:
        return await refuse(409, error_key="generate.already_sent")
    except UserError as exc:
        return await refuse(400, error_key=exc.key, error_params=exc.params)
    except ValueError as exc:
        return await refuse(400, error=str(exc))
    if created is None:
        return await refuse(409, error_key="error.service")
    job_id, is_new = created
    request.app.state.overview.forget(name)  # the project card shows the newest job as the last activity
    start_job(request.app, job_id)  # a second start of the same job is a no-op
    if is_new and takes_roles(vars(req)):  # an old form sent again must not bring back an older role
        cleared = [path for path, emptied in zip(req.references, form.cleared) if emptied]
        remember_roles(request.app.state.db, name, dict(zip(req.references, req.roles)), cleared)
    remembered = VIDEO_DEFAULTS if req.kind == "video" else DEFAULTS
    request.app.state.db.set_setting(LAST_VALUES[req.kind],
                                     {key: values.get(key, "") for key in remembered} | req.options)
    target = f"/jobs/{job_id}"
    if request.headers.get("hx-request"):
        event = {"job-started": {"id": job_id, "url": target, "token": uuid.uuid4().hex,
                                 "service": service_and_channel(req.service, req.channel)}}
        return Response(status_code=204, headers={"HX-Trigger": json.dumps(event)})
    return RedirectResponse(target, status_code=303)


# --- reference upload -------------------------------------------------------------------


def _upload_refusal(request: Request, name: str, status: int, error: UserError) -> Response:
    if wants_json(request):
        return json_error(request, status, error.key, **error.params)
    return render(request, "upload_error.html", status_code=status, project=name, error=error)


def _placing_refused(request: Request, name: str, exc: OSError, paths: list[str], total: int) -> Response:
    """The NAS refused a file after `paths` were placed; those stay, and the message says how many."""
    error = file_system_error(exc)
    if paths:
        error = UserError(str(error), "error.upload_partly", count=len(paths), total=total)
    if wants_json(request):
        text = request.app.state.translator.t(current_language(request), error.key, **error.params)
        return JSONResponse({"error": text, "paths": paths}, status_code=500)
    return render(request, "upload_error.html", status_code=500, project=name, error=error, placed=bool(paths))


def _upload_folder(request: Request, project: Path) -> Path:
    """The references folder, created if it is missing."""
    folder = project / references_folder(request.app.state.db, request.app.state.settings, project)
    folder.mkdir(exist_ok=True)
    return folder


@router.post("/projects/{name}/references", response_model=None)
async def upload_references(request: Request, name: str, project: Path = Depends(project_or_404)) -> Response:
    limit = request.app.state.settings.upload_max_mb * 1024 * 1024
    refusal = length_refusal(request, limit)
    if refusal is not None:
        return await run_in_threadpool(_upload_refusal, request, name, *refusal)
    try:
        folder = await run_in_threadpool(_upload_folder, request, project)
        staged = await stage_uploads(request, folder, limit, lambda temp, _: image_extension(temp),
                                     "error.upload_not_image")
    except UserError as exc:
        status = 413 if exc.key == "error.upload_too_large" else 400
        return await run_in_threadpool(_upload_refusal, request, name, status, exc)
    except OSError as exc:
        await run_in_threadpool(project_or_404, request, name)  # renamed meanwhile: the browser sends the files again
        return await run_in_threadpool(_upload_refusal, request, name, 500, file_system_error(exc))
    paths: list[str] = []
    try:
        for temp, filename, extension in staged:
            placed = await run_in_threadpool(place_without_overwrite, temp, folder,
                                             upload_stem(filename, "reference"), extension)
            paths.append(placed.relative_to(project).as_posix())
    except OSError as exc:
        await remove_staged([temp for temp, _, _ in staged[len(paths):]])
        if not paths:
            await run_in_threadpool(project_or_404, request, name)
        return await run_in_threadpool(_placing_refused, request, name, exc, paths, len(staged))
    finally:
        request.app.state.overview.forget(name)
    if wants_json(request):
        return JSONResponse({"paths": paths}, status_code=201)
    return RedirectResponse(f"/projects/{quote(name)}/generate", status_code=303)


# --- job status -------------------------------------------------------------------------


def _job_or_404(request: Request, job_id: str) -> dict[str, Any]:
    job = request.app.state.jobs.get_job(job_id)
    if job is None:
        raise not_found()
    return job


def _status_context(request: Request, job: dict[str, Any]) -> dict[str, Any]:
    with request.app.state.db.connect() as conn:
        cost, estimate = conn.execute(f"SELECT {KNOWN_COST}, {ESTIMATE} FROM jobs WHERE id = ?",
                                      (job["id"],)).fetchone()
    return {"job": job | {"cost": cost}, "final": job["status"] in FINAL,
            "can_recheck": request.app.state.jobs.can_recheck(job),
            "has_key": request.app.state.jobs.clients.get(job["service"]) is not None, "estimate": estimate}


def reference_states(request: Request, job: dict[str, Any]) -> list[tuple[str, bool]]:
    """Each reference of the job in order, and whether its file is in the project."""
    try:
        project = project_dir(request.app.state.settings, job["project"])
    except NotFound:
        return [(path, False) for path in job["references"]]
    states = []
    for path in job["references"]:
        try:
            JobService._reference_file(project, path, clip=extends_clip(job))
            states.append((path, True))
        except UserError:
            states.append((path, False))
    return states


def _job_state(row: Mapping[str, Any], t: Callable[..., str]) -> dict[str, Any]:
    """What finished.js needs of a job: nothing more while it runs, then the message about its end."""
    if row["status"] in ACTIVE:
        return {"running": True}
    count = row["results"] or row["count"]
    if row["kind"] == "video":
        kind = t("jobs.clip", seconds=row["duration"])
    else:
        kind = t("jobs.image") if count == 1 else t("jobs.images", count=count)
    missing = "".join(own_texts(t, row["message_json"])[:1]) if row["status"] == "completed" else ""
    prompt = " ".join(row["prompt"].split())
    if len(prompt) > MESSAGE_PROMPT_CHARS:
        prompt = prompt[:MESSAGE_PROMPT_CHARS - 1].rstrip() + "…"
    return {"running": False, "failed": row["status"] != "completed", "finished_at": row["finished_at"],
            "title": f"{t(f'status.{row['status']}')} · {row['project']}",
            "text": " · ".join(filter(None, (kind, missing, prompt))), "url": f"/jobs/{row['id']}",
            "project": row["project"], "inbox": json.loads(row["waiting"])}


# Stands before /jobs/{job_id}, which matches this address too.
@router.get("/jobs/state")
def job_states(request: Request, ids: list[str] = Query([], alias="id", max_length=MAX_STATE_IDS),
               project: str = "") -> dict[str, Any]:
    """The state of each job asked for, None for an unknown one, and the inbox count of the project the page shows."""
    with request.app.state.db.connect() as conn:
        rows = conn.execute(
            f"""SELECT id, project, kind, status, count, duration, COALESCE(typed_prompt, prompt) AS prompt,
                       message_json, finished_at,
                       (SELECT COUNT(*) FROM results WHERE job_id = jobs.id) AS results,
                       (SELECT json_group_array(id) FROM results WHERE job_id = jobs.id AND status = 'inbox') AS waiting
                FROM jobs WHERE id IN ({",".join("?" * len(ids))})""",
            ids,
        ).fetchall()
    t = partial(request.app.state.translator.t, current_language(request))
    shown = name_today(request.app.state.settings, request.app.state.db, project)
    return {"inbox": count_inbox(request.app.state.db, shown),
            "jobs": dict.fromkeys(ids) | {row["id"]: _job_state(row, t) for row in rows}}


@router.get("/jobs/{job_id}", response_class=HTMLResponse)
def job_page(request: Request, job_id: str) -> HTMLResponse:
    job = _job_or_404(request, job_id)
    return render(request, "job_status.html", references=reference_states(request, job), roles=sent_roles(job),
                  **_status_context(request, job))


@router.get("/jobs/{job_id}/status", response_class=HTMLResponse)
def job_status(request: Request, job_id: str) -> HTMLResponse:
    job = _job_or_404(request, job_id)
    context = _status_context(request, job)
    # 286 tells htmx to stop polling.
    return render(request, "_job_status.html", status_code=286 if context["final"] else 200, **context)


@router.post("/jobs/{job_id}/recheck", response_model=None)
async def recheck_job(request: Request, job_id: str) -> Response:
    """Ask the job's service again for a failed or unknown job and fetch its images. Never resends."""
    job = _job_or_404(request, job_id)
    claimed = await run_in_threadpool(claim_recheck, request.app, job)
    if claimed is None:
        raise HTTPException(status_code=503, detail=f"no {service_label(job['service'])} key is set")
    if not claimed:
        raise HTTPException(status_code=409, detail="this job cannot be checked again")
    run_in_worker(request.app, request.app.state.jobs.continue_job, job_id)
    return RedirectResponse(f"/jobs/{job_id}", status_code=303)


@router.get("/projects/{name}/jobs", response_class=HTMLResponse)
def jobs_page(request: Request, name: str, part: str = "") -> HTMLResponse:
    """Running jobs first, then the newest; `part=list` answers only the list, which reloads itself while one runs."""
    project_or_404(request, name)
    with request.app.state.db.connect() as conn:
        rows = [
            dict(row)
            for row in conn.execute(
                f"""SELECT id, status, service, channel, model_id, kind, count, duration,
                           COALESCE(typed_prompt, prompt) AS prompt, {KNOWN_COST} AS cost, {ESTIMATE} AS estimate,
                           message_json, error_message, created_at, finished_at
                    FROM jobs WHERE project = ?
                    ORDER BY status IN ({",".join("?" * len(ACTIVE))}) DESC, created_at DESC LIMIT ?""",
                (name, *ACTIVE, JOB_HISTORY_LIMIT),
            )
        ]
    context = {"project": name, "jobs": rows, "running": any(row["status"] in ACTIVE for row in rows)}
    if part == "list":
        return render(request, "_job_list.html", **context)
    return render(request, "jobs.html", **context)


# --- costs and balance ------------------------------------------------------------------


def costs_summary(db: Database, project: str | None, now: datetime) -> dict[str, int]:
    """Micro-USD charged for the jobs of the project, or of all with None: today, the last 30 days (today included)
    and in all; UTC days."""
    today = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    with db.connect() as conn:
        # created_at is UTC ISO text (JobService.create_job), so comparing the text compares the times.
        row = conn.execute(
            """SELECT COALESCE(SUM(CASE WHEN created_at >= :today THEN cost END), 0) AS today,
                      COALESCE(SUM(CASE WHEN created_at >= :days30 THEN cost END), 0) AS days30,
                      COALESCE(SUM(cost), 0) AS total
               FROM jobs WHERE (:project IS NULL OR project = :project) AND cost IS NOT NULL""",
            {"today": today.isoformat(), "days30": (today - timedelta(days=COST_DAYS - 1)).isoformat(),
             "project": project},
        ).fetchone()
    return dict(row)


def costs_rows(db: Database, project: str | None) -> list[dict[str, Any]]:
    """Micro-USD and number of jobs per month, service, model and channel, the newest month first."""
    with db.connect() as conn:
        rows = conn.execute(
            """SELECT substr(created_at, 1, 7) AS month, service, model_id, channel, COUNT(*) AS jobs, SUM(cost) AS cost
               FROM jobs WHERE (:project IS NULL OR project = :project) AND cost IS NOT NULL
               GROUP BY month, service, model_id, channel ORDER BY month DESC, service, model_id, channel""",
            {"project": project},
        ).fetchall()
    return [dict(row) for row in rows]


def unknown_costs(db: Database, project: str | None) -> dict[str, int]:
    """The jobs whose cost is not known in full, and the estimate in micro-USD for what is missing.

    Each task is an equal share of the estimate; what was paid for the others does not change the share.
    """
    with db.connect() as conn:
        row = conn.execute(
            f"""SELECT COUNT(*) AS jobs,
                       COALESCE(SUM(COALESCE(
                           (SELECT jobs.estimated_cost * COUNT(*) FILTER (WHERE task.cost IS NULL
                                AND (task.status != 'failed' OR {IMAGE_LOST})) / COUNT(*)
                            FROM job_tasks AS task WHERE task.job_id = jobs.id),
                           MAX(estimated_cost - COALESCE(cost, 0), 0))), 0) AS estimate
                FROM jobs WHERE (:project IS NULL OR project = :project) AND {COST_UNKNOWN}""",
            {"project": project},
        ).fetchone()
    return dict(row)


class Balance(NamedTuple):
    label: str
    amount: int | None  # micro-USD; None when unknown, as the credits
    credits: float | None
    in_dollars: bool = False


def service_balance(app, service: str) -> Balance:
    """What is left at a service, cached for 60 seconds."""
    state = app.state
    with state.balance_locks[service]:  # parallel page loads ask each service once
        now = state.clock()
        read_at, credits = state.balance_cache.get(service, (None, None))
        account = state.accounts.get(service)
        if account is not None and (read_at is None or now - read_at >= BALANCE_CACHE):
            try:
                credits = account.get_balance()
            except AccountError:
                credits = None
            state.balance_cache[service] = (state.clock(), credits)
    return Balance(SERVICES[service].label, SERVICES[service].micros(credits), credits, SERVICES[service].in_dollars)


def service_balances(app) -> list[Balance]:
    """The usable services, all asked at the same time."""
    services = usable_services(app)
    with ThreadPoolExecutor(max(len(services), 1)) as pool:
        return list(pool.map(partial(service_balance, app), services))


def _costs_response(request: Request, project: str | None) -> HTMLResponse:
    state = request.app.state
    rows = costs_rows(state.db, project)
    return render(request, "costs.html", project=project, summary=costs_summary(state.db, project, state.clock()),
                  rows=rows, total=sum(row["cost"] for row in rows), unknown=unknown_costs(state.db, project),
                  balance_services=usable_services(request.app))


@router.get("/projects/{name}/costs", response_class=HTMLResponse)
def costs_page(request: Request, name: str) -> HTMLResponse:
    project_or_404(request, name)
    return _costs_response(request, name)


@router.get("/costs", response_class=HTMLResponse)
def all_costs_page(request: Request) -> HTMLResponse:
    """All jobs, also those of projects whose folder no longer exists."""
    return _costs_response(request, None)


@router.get("/costs/balance/{service}", response_class=HTMLResponse)
def cost_balance(request: Request, service: str) -> HTMLResponse:
    """The amount in the card of a service, loaded after the costs page."""
    if service not in SERVICES:
        raise not_found()
    return render(request, "_cost_balance.html", balance=service_balance(request.app, service))


@router.get("/balance", response_class=HTMLResponse)
def balance(request: Request) -> HTMLResponse:
    """Balance per service for the header."""
    return render(request, "_balance.html", balances=service_balances(request.app))
