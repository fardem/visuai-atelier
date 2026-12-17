"""File management in the gallery: new folder, upload, move, rename. Every action is a POST."""

from urllib.parse import quote, urlencode

from fastapi import APIRouter, Form, Request, Response
from fastapi.responses import RedirectResponse
from starlette.concurrency import run_in_threadpool

from ..errors import UserError
from ..fileops import create_folder, managed_folder, place_without_overwrite
from ..projects import NotFound
from .pages import gallery_response, not_found, project_or_404
from .uploads import length_refusal, stage_uploads, upload_stem

router = APIRouter()

STATUS_BY_KEY = {
    "error.folder_exists": 409,
    "error.name_exists": 409,
    "error.folder_readonly": 403,
    "error.upload_too_large": 413,
}
UPLOAD_FALLBACK_STEM = "image"


def _status(error: UserError) -> int:
    return STATUS_BY_KEY.get(error.key, 400)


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
    for temp, filename, extension in staged:
        await run_in_threadpool(place_without_overwrite, temp, folder, upload_stem(filename, UPLOAD_FALLBACK_STEM),
                                extension)
    return back_to_gallery(name, rel, done="upload", count=len(staged))
