"""File management in the gallery: new folder, upload, move, rename, delete. Every action is a POST."""

import logging
from urllib.parse import quote, urlencode

from fastapi import APIRouter, Form, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from ..errors import UserError
from ..fileops import (
    create_folder,
    delete_images,
    managed_folder,
    move_images,
    place_without_overwrite,
    rename_image,
    target_folders,
)
from ..projects import NotFound
from .deps import render
from .pages import gallery_response, not_found, project_or_404
from .uploads import length_refusal, stage_uploads, upload_stem

router = APIRouter()
logger = logging.getLogger("visuai_atelier.files")

STATUS_BY_KEY = {
    "error.folder_exists": 409,
    "error.name_exists": 409,
    "error.folder_readonly": 403,
    "error.upload_too_large": 413,
}
UPLOAD_FALLBACK_STEM = "image"
REPORT_NAMES = 20  # names per list in the notice after moving; the rest is a count


def _status(error: UserError) -> int:
    return STATUS_BY_KEY.get(error.key, 400)


def file_system_error(exc: OSError) -> UserError:
    """The NAS refused a change (e.g. no write permission on a folder made over SMB)."""
    logger.warning("file operation failed: %s", exc)
    return UserError(str(exc), "error.file_system")


def back_to_gallery(name: str, path: str, **notice: object) -> RedirectResponse:
    """303 to the same gallery folder; the notice travels in the query."""
    query = urlencode({"path": path, **notice}, doseq=True, quote_via=quote)
    return RedirectResponse(f"/projects/{quote(name, safe='')}/gallery?{query}", status_code=303)


@router.post("/projects/{name}/gallery/folder", response_model=None)
async def new_folder(request: Request, name: str, path: str = Form(""), folder_name: str = Form("")) -> Response:
    project = project_or_404(request, name)
    rel, folder_name = path.strip("/"), folder_name.strip()
    try:
        await run_in_threadpool(create_folder, request.app.state.settings, project, rel, folder_name)
    except NotFound:
        raise not_found() from None
    except UserError as exc:
        return gallery_response(request, name, rel, _status(exc), exc)
    except OSError as exc:
        return gallery_response(request, name, rel, 500, file_system_error(exc))
    return back_to_gallery(name, rel, done="folder", item=folder_name)


@router.post("/projects/{name}/gallery/upload", response_model=None)
async def upload(request: Request, name: str, path: str = "") -> Response:
    settings = request.app.state.settings
    project = project_or_404(request, name)
    rel = path.strip("/")
    try:
        folder = await run_in_threadpool(managed_folder, settings, project, rel)
    except NotFound:
        raise not_found() from None
    except UserError as exc:
        return gallery_response(request, name, rel, _status(exc), exc)
    limit = settings.upload_max_mb * 1024 * 1024
    refusal = length_refusal(request, limit)
    if refusal is not None:
        status, error = refusal
        return gallery_response(request, name, rel, status, error)
    try:
        staged = await stage_uploads(request, folder, limit)
    except UserError as exc:
        return gallery_response(request, name, rel, _status(exc), exc)
    except OSError as exc:
        return gallery_response(request, name, rel, 500, file_system_error(exc))
    try:
        for index, (temp, filename, extension) in enumerate(staged):
            await run_in_threadpool(place_without_overwrite, temp, folder,
                                    upload_stem(filename, UPLOAD_FALLBACK_STEM), extension)
    except OSError as exc:
        for temp, _, _ in staged[index:]:
            temp.unlink(missing_ok=True)
        return gallery_response(request, name, rel, 500, file_system_error(exc))
    return back_to_gallery(name, rel, done="upload", count=len(staged))


@router.post("/projects/{name}/gallery/move", response_model=None)
async def move(request: Request, name: str) -> Response:
    project_or_404(request, name)
    form = await request.form()
    rel = str(form.get("path", "")).strip("/")
    names = [str(item) for item in form.getlist("names")]
    target_project = str(form.get("target_project", ""))
    target_rel = str(form.get("target_path", "")).strip("/")
    state = request.app.state
    try:
        report = await run_in_threadpool(move_images, state.settings, state.db, name, rel, names, target_project,
                                         target_rel)
    except NotFound:
        raise not_found() from None
    except UserError as exc:
        return gallery_response(request, name, rel, _status(exc), exc)
    except OSError as exc:
        return gallery_response(request, name, rel, 500, file_system_error(exc))
    more = max(0, len(report.skipped) - REPORT_NAMES) + max(0, len(report.missing) - REPORT_NAMES)
    notice: dict[str, object] = {"done": "move", "count": len(report.moved), "skipped": report.skipped[:REPORT_NAMES],
                                 "missing": report.missing[:REPORT_NAMES], "to_project": target_project,
                                 "to_path": target_rel}
    if more:
        notice["more"] = more
    return back_to_gallery(name, rel, **notice)


@router.post("/projects/{name}/gallery/delete", response_model=None)
async def delete(request: Request, name: str) -> Response:
    """Selected images go into the project's trash, which the housekeeping empties after TRASH_DAYS."""
    project_or_404(request, name)
    form = await request.form()
    rel = str(form.get("path", "")).strip("/")
    names = [str(item) for item in form.getlist("names")]
    state = request.app.state
    try:
        report = await run_in_threadpool(delete_images, state.settings, state.db, name, rel, names, state.clock())
    except NotFound:
        raise not_found() from None
    except UserError as exc:
        return gallery_response(request, name, rel, _status(exc), exc)
    except OSError as exc:
        return gallery_response(request, name, rel, 500, file_system_error(exc))
    notice: dict[str, object] = {"done": "delete", "count": len(report.deleted),
                                 "missing": report.missing[:REPORT_NAMES]}
    more = max(0, len(report.missing) - REPORT_NAMES)
    if more:
        notice["more"] = more
    return back_to_gallery(name, rel, **notice)


@router.post("/projects/{name}/gallery/rename", response_model=None)
async def rename(request: Request, name: str, path: str = Form(""), file_name: str = Form("", alias="name"),
                 new_name: str = Form("")) -> Response:
    project_or_404(request, name)
    rel = path.strip("/")
    state = request.app.state
    try:
        renamed = await run_in_threadpool(rename_image, state.settings, state.db, name, rel, file_name,
                                          new_name.strip())
    except NotFound:
        raise not_found() from None
    except UserError as exc:
        return gallery_response(request, name, rel, _status(exc), exc)
    except OSError as exc:
        return gallery_response(request, name, rel, 500, file_system_error(exc))
    return back_to_gallery(name, rel, done="rename", item=renamed)


@router.get("/gallery/targets", response_class=HTMLResponse)
def target_options(request: Request, target_project: str) -> HTMLResponse:
    """Folders of the chosen project for the move form; reloaded when the project changes."""
    settings = request.app.state.settings
    project = project_or_404(request, target_project)
    return render(request, "_target_options.html", folders=target_folders(settings, project))
