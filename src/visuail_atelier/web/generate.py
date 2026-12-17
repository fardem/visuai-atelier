"""Generate page, price, reference upload, job status, costs and balance."""

import asyncio
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from ..errors import UserError
from ..imaging import image_extension
from ..jobs import FINAL, FormAlreadySent, JobRequest
from ..models import GenerationSpec, get_adapter
from ..models.gpt_image import OPTION_VALUES, GptImageAdapter
from ..models.sizes import aspects, find_size, pick_tier, tiers
from ..projects import InvalidName, validate_name
from ..reapi.mcp import McpError
from .deps import render
from .pages import not_found, project_images, project_or_404

router = APIRouter()

FAMILY = GptImageAdapter.family
DEFAULTS = {
    "variant": "sunburst",
    "channel": "standard",
    "aspect": "16:9",
    "tier": "Full HD",
    "quality": "max",
    "complexity": "high",
    "count": "1",
}
FIELDS = (*DEFAULTS, "prompt", "client_token", "estimated_credits")
BALANCE_CACHE = timedelta(seconds=60)
UPLOAD_CHUNK = 1024 * 1024
JOB_HISTORY_LIMIT = 200
NAME_ATTEMPTS = 100


def run_in_worker(app, func, *args) -> None:
    """Run job work in a worker thread; the app waits for these briefly on shutdown."""
    future = asyncio.ensure_future(asyncio.to_thread(func, *args))
    app.state.workers.add(future)
    future.add_done_callback(app.state.workers.discard)


def start_job(app, job_id: str) -> None:
    run_in_worker(app, app.state.jobs.run_job, job_id)


async def read_generation_form(request: Request) -> tuple[dict[str, str], list[str]]:
    data = await request.form()
    values = {name: str(data.get(name, "")).strip() for name in FIELDS}
    values["prompt"] = str(data.get("prompt", ""))
    return values, [str(ref) for ref in data.getlist("references")]


def job_request(project: str, values: dict[str, str], references: list[str]) -> JobRequest:
    try:
        count = int(values["count"] or 1)
    except ValueError as exc:
        raise UserError("count must be a number", "error.count_number") from exc
    estimate = values.get("estimated_credits", "")
    return JobRequest(
        project=project,
        family=FAMILY,
        variant=values["variant"],
        channel=values["channel"],
        prompt=values["prompt"],
        references=references,
        aspect=values["aspect"],
        tier=values["tier"],
        options={"quality": values["quality"], "complexity": values["complexity"]},
        count=count,
        estimated_credits=int(estimate) if estimate.isdigit() else None,
    )


def generate_page(
    request: Request,
    name: str,
    status_code: int = 200,
    values: dict[str, str] | None = None,
    references: list[str] | None = None,
    error: str | None = None,
    error_key: str | None = None,
    error_params: dict[str, object] | None = None,
) -> HTMLResponse:
    project = project_or_404(request, name)
    if values is None:
        last = request.app.state.db.get_setting("ui.last_generation") or {}
        values = DEFAULTS | {key: str(value) for key, value in last.items() if key in DEFAULTS}
        values["prompt"] = ""
    if not any(option.tier == values["tier"] for option in tiers(values["aspect"])):
        values["aspect"], values["tier"] = DEFAULTS["aspect"], DEFAULTS["tier"]
    adapter = GptImageAdapter()
    return render(
        request,
        "generate.html",
        status_code=status_code,
        project=name,
        values=values,
        client_token=uuid.uuid4().hex,
        selected_references=references or [],
        reference_images=project_images(request, project, include_inbox=False, recursive=True),
        variants=adapter.variants,
        channels=adapter.channels,
        aspects=aspects(),
        tiers=tiers(values["aspect"]),
        qualities=OPTION_VALUES["quality"],
        complexities=OPTION_VALUES["complexity"],
        max_references=adapter.max_references,
        can_generate=request.app.state.jobs is not None,
        error=error,
        error_key=error_key,
        error_params=error_params or {},
    )


@router.get("/projects/{name}/generate", response_class=HTMLResponse)
def generate_form(request: Request, name: str) -> HTMLResponse:
    return generate_page(request, name)


@router.get("/sizes", response_class=HTMLResponse)
def size_options(request: Request, aspect: str, tier: str = "") -> HTMLResponse:
    try:
        selected = pick_tier(aspect, tier)
    except UserError:
        raise HTTPException(status_code=400, detail="unknown aspect ratio") from None
    response = render(request, "_tiers.html", tiers=tiers(aspect), selected=selected)
    response.headers["HX-Trigger"] = "sizes-updated"
    return response


@router.post("/projects/{name}/estimate", response_class=HTMLResponse)
async def estimate(request: Request, name: str) -> HTMLResponse:
    project_or_404(request, name)
    values, references = await read_generation_form(request)
    credits = None
    mcp = request.app.state.mcp
    if mcp is not None:
        values["prompt"] = values["prompt"].strip() or "-"  # the price does not depend on the text
        try:
            # The aspect select fires before /sizes has swapped the size options in.
            values["tier"] = pick_tier(values["aspect"], values["tier"])
        except UserError:
            pass
        base = request.app.state.settings.public_base_url
        urls = tuple(f"{base}/webtemp/estimate/ref-{i:02d}.png" for i in range(1, len(references) + 1))
        try:
            req = job_request(name, values, references)
            adapter = get_adapter(req.family)
            spec = GenerationSpec(family=req.family, variant=req.variant, channel=req.channel, prompt=req.prompt,
                                  reference_urls=urls, target=find_size(req.aspect, req.tier), options=req.options,
                                  count=req.count)
            prices = []
            for payload in adapter.build_payloads(spec):
                model = payload.pop("model")
                prices.append(await run_in_threadpool(mcp.estimate_cost, model, payload))
            credits = None if any(price is None for price in prices) else sum(prices)
        except (ValueError, McpError):
            credits = None
    return render(request, "_price.html", credits=credits)


@router.post("/projects/{name}/generate", response_model=None)
async def submit_generation(request: Request, name: str) -> Response:
    project_or_404(request, name)
    jobs = request.app.state.jobs
    if jobs is None:
        raise HTTPException(status_code=503, detail="REAPI_API_KEY is not set")
    values, references = await read_generation_form(request)
    try:
        if not values["client_token"]:
            raise UserError("the form is incomplete; reload the page", "error.form_incomplete")
        job_id = await run_in_threadpool(jobs.create_job, job_request(name, values, references), values["client_token"])
    except FormAlreadySent:
        return generate_page(request, name, 409, values=values, references=references, error_key="generate.already_sent")
    except UserError as exc:
        return generate_page(request, name, 400, values=values, references=references, error_key=exc.key,
                             error_params=exc.params)
    except ValueError as exc:
        return generate_page(request, name, 400, values=values, references=references, error=str(exc))
    start_job(request.app, job_id)  # a second start of the same job is a no-op
    request.app.state.db.set_setting("ui.last_generation", {key: values[key] for key in DEFAULTS})
    target = f"/jobs/{job_id}"
    if request.headers.get("hx-request"):
        return Response(status_code=200, headers={"HX-Redirect": target})
    return RedirectResponse(target, status_code=303)


# --- reference upload -------------------------------------------------------------------


def _upload_stem(filename: str) -> str:
    stem = Path(filename.replace("\\", "/")).name.rsplit(".", 1)[0].strip()[:60].strip()
    try:
        return validate_name(stem)
    except InvalidName:
        return "reference"


def _free_name(folder: Path, stem: str, extension: str) -> Path:
    taken = {entry.name.casefold() for entry in folder.iterdir()}
    candidate, number = f"{stem}.{extension}", 1
    while candidate.casefold() in taken:
        number += 1
        candidate = f"{stem}-{number}.{extension}"
    return folder / candidate


def _move_without_overwrite(temp: Path, folder: Path, stem: str, extension: str) -> Path:
    """Move temp to the next free name; the name is reserved atomically, so nothing is overwritten."""
    for _ in range(NAME_ATTEMPTS):
        target = _free_name(folder, stem, extension)
        try:
            with open(target, "xb"):
                pass  # reserved: fails if another upload took the name since the check
        except FileExistsError:
            continue
        temp.replace(target)
        return target
    raise OSError(f"no free name for {stem}.{extension}")


async def _stage_uploads(request: Request, folder: Path, limit: int) -> list[tuple[Path, str, str]]:
    """Write all uploaded files to hidden temp files and check them; UserError leaves nothing behind."""
    staged: list[tuple[Path, str, str]] = []
    try:
        uploads = [item for item in (await request.form()).getlist("files") if isinstance(item, UploadFile)]
        total = 0
        for upload in uploads:
            filename = upload.filename or ""
            temp = folder / f".upload-{uuid.uuid4().hex}.partial"
            staged.append((temp, filename, ""))
            with temp.open("wb") as out:
                while chunk := await upload.read(UPLOAD_CHUNK):
                    total += len(chunk)
                    if total > limit:
                        raise UserError("upload too large", "error.upload_too_large", mb=limit // (1024 * 1024))
                    out.write(chunk)
            try:
                extension = await run_in_threadpool(image_extension, temp)
            except ValueError as exc:
                raise UserError(str(exc), "error.upload_not_image", name=filename) from exc
            staged[-1] = (temp, filename, extension)
        if not staged:
            raise UserError("no files", "error.upload_none")
    except BaseException:
        for temp, _, _ in staged:
            temp.unlink(missing_ok=True)
        raise
    return staged


@router.post("/projects/{name}/references", response_model=None)
async def upload_references(request: Request, name: str) -> Response:
    project = project_or_404(request, name)
    limit = request.app.state.settings.upload_max_mb * 1024 * 1024
    length = request.headers.get("content-length")
    if length is None or not length.isdigit() or int(length) > limit:
        # Refuse before Starlette spools the body to disk.
        error = UserError("upload too large", "error.upload_too_large", mb=limit // (1024 * 1024))
        status = 411 if length is None else 413
        return render(request, "upload_error.html", status_code=status, project=name, error=error)
    folder = project / request.app.state.settings.folder_references
    folder.mkdir(exist_ok=True)
    try:
        staged = await _stage_uploads(request, folder, limit)
    except UserError as exc:
        status = 413 if exc.key == "error.upload_too_large" else 400
        return render(request, "upload_error.html", status_code=status, project=name, error=exc)
    for temp, filename, extension in staged:
        await run_in_threadpool(_move_without_overwrite, temp, folder, _upload_stem(filename), extension)
    return RedirectResponse(f"/projects/{quote(name)}/generate", status_code=303)


# --- job status -------------------------------------------------------------------------


def _job_or_404(request: Request, job_id: str) -> dict[str, Any]:
    jobs = request.app.state.jobs
    job = jobs.get_job(job_id) if jobs is not None else None
    if job is None:
        raise not_found()
    return job


def _status_context(request: Request, job: dict[str, Any]) -> dict[str, Any]:
    return {"job": job, "final": job["status"] in FINAL, "can_recheck": request.app.state.jobs.can_recheck(job)}


@router.get("/jobs/{job_id}", response_class=HTMLResponse)
def job_page(request: Request, job_id: str) -> HTMLResponse:
    job = _job_or_404(request, job_id)
    return render(request, "job_status.html", **_status_context(request, job))


@router.get("/jobs/{job_id}/status", response_class=HTMLResponse)
def job_status(request: Request, job_id: str) -> HTMLResponse:
    job = _job_or_404(request, job_id)
    context = _status_context(request, job)
    # 286 tells htmx to stop polling.
    return render(request, "_job_status.html", status_code=286 if context["final"] else 200, **context)


@router.post("/jobs/{job_id}/recheck", response_model=None)
async def recheck_job(request: Request, job_id: str) -> Response:
    """Ask reAPI again for a failed or unknown job and fetch its images. Never resends."""
    _job_or_404(request, job_id)
    jobs = request.app.state.jobs
    if not await run_in_threadpool(jobs.claim_recheck, job_id):
        raise HTTPException(status_code=409, detail="this job cannot be checked again")
    run_in_worker(request.app, jobs.continue_job, job_id)
    return RedirectResponse(f"/jobs/{job_id}", status_code=303)


@router.get("/projects/{name}/jobs", response_class=HTMLResponse)
def jobs_page(request: Request, name: str) -> HTMLResponse:
    project_or_404(request, name)
    with request.app.state.db.connect() as conn:
        rows = [
            dict(row)
            for row in conn.execute(
                """SELECT id, status, model_id, aspect, tier, count, prompt, credits, estimated_credits, created_at
                   FROM jobs WHERE project = ? ORDER BY created_at DESC LIMIT ?""",
                (name, JOB_HISTORY_LIMIT),
            )
        ]
    return render(request, "jobs.html", project=name, jobs=rows, limit=JOB_HISTORY_LIMIT)


# --- costs and balance ------------------------------------------------------------------


@router.get("/projects/{name}/costs", response_class=HTMLResponse)
def costs_page(request: Request, name: str) -> HTMLResponse:
    project_or_404(request, name)
    with request.app.state.db.connect() as conn:
        rows = [
            dict(row)
            for row in conn.execute(
                """SELECT substr(created_at, 1, 7) AS month, model_id, channel, COUNT(*) AS jobs,
                          SUM(credits) AS credits
                   FROM jobs WHERE project = ? AND credits IS NOT NULL
                   GROUP BY month, model_id, channel ORDER BY month DESC, model_id, channel""",
                (name,),
            )
        ]
        unknown = conn.execute(
            """SELECT COUNT(*) AS jobs, COALESCE(SUM(estimated_credits), 0) AS estimate
               FROM jobs WHERE project = ? AND status = 'unknown' AND credits IS NULL""",
            (name,),
        ).fetchone()
    total = sum(row["credits"] for row in rows)
    return render(request, "costs.html", project=name, rows=rows, total=total, unknown=dict(unknown))


@router.get("/balance", response_class=HTMLResponse)
def balance(request: Request) -> HTMLResponse:
    """Credit balance for the header, cached for 60 seconds; "—" when unknown."""
    state = request.app.state
    cache = state.balance_cache
    with state.balance_lock:  # parallel page loads ask reAPI once
        now = state.clock()
        if cache["at"] is None or now - cache["at"] >= BALANCE_CACHE:
            value = None
            if state.mcp is not None:
                try:
                    value = state.mcp.get_balance()
                except McpError:
                    value = None
            cache.update(at=state.clock(), value=value)
        value = cache["value"]
    return render(request, "_balance.html", balance=value)
