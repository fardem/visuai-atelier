"""Inbox page: name new results, save them into the project or discard them."""

import logging
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, Form, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse

from ..inbox import discard_result, get_result, save_result, suggest_name, validate_asset_id
from ..projects import RESERVED_PREFIXES, NotFound, resolve_inside
from .deps import json_error, render, wants_json
from .pages import not_found, project_or_404

logger = logging.getLogger("visuai_atelier.inbox")

router = APIRouter()
FOLDER_DEPTH = 2


def target_folders(request: Request, project: Path) -> list[str]:
    """Visible project folders (two levels deep) that saved images may go to."""
    settings = request.app.state.settings
    hidden = {settings.folder_inbox, settings.folder_original, settings.folder_meta}
    found: list[str] = []

    def walk(folder: Path, rel: str, depth: int) -> None:
        for entry in sorted(folder.iterdir(), key=lambda e: e.name.casefold()):
            if not entry.is_dir() or entry.is_symlink() or entry.name.startswith(RESERVED_PREFIXES):
                continue
            path = f"{rel}/{entry.name}" if rel else entry.name
            if path in hidden:
                continue
            found.append(path)
            if depth < FOLDER_DEPTH:
                walk(entry, path, depth + 1)

    walk(project, "", 1)
    return found


def suggestion(project: Path, asset_id: str, target: str) -> str:
    """Next free file name, or "" when the ID or the folder is not usable."""
    try:
        validate_asset_id(asset_id)
        return suggest_name(resolve_inside(project, target.strip().strip("/")), asset_id)
    except (ValueError, NotFound):
        return ""


def inbox_page(request: Request, name: str, status_code: int = 200, error: str | None = None,
               failed_id: str | None = None) -> HTMLResponse:
    project = project_or_404(request, name)
    db = request.app.state.db
    settings = request.app.state.settings
    with db.connect() as conn:
        rows = [
            dict(row)
            for row in conn.execute(
                """SELECT results.*, jobs.prompt, jobs.model_id, jobs.aspect, jobs.tier
                   FROM results JOIN jobs ON jobs.id = results.job_id
                   WHERE jobs.project = ? AND results.status = 'inbox'
                   ORDER BY results.created_at DESC, results.idx""",
                (name,),
            )
        ]
    asset_id = db.get_setting("ui.last_asset_id") or ""
    target = settings.folder_images
    filename = suggestion(project, asset_id, target) if asset_id else ""
    return render(
        request,
        "inbox.html",
        status_code=status_code,
        project=name,
        results=rows,
        asset_id=asset_id,
        target=target,
        filename=filename,
        folders=target_folders(request, project),
        error=error,
        failed_id=failed_id,
    )


@router.get("/projects/{name}/inbox", response_class=HTMLResponse)
def inbox(request: Request, name: str) -> HTMLResponse:
    return inbox_page(request, name)


@router.get("/projects/{name}/suggest", response_class=HTMLResponse)
def suggest(request: Request, name: str, asset_id: str = "", target: str = "") -> HTMLResponse:
    project = project_or_404(request, name)
    target = target or request.app.state.settings.folder_images
    return render(request, "_filename.html", filename=suggestion(project, asset_id.strip(), target))


def _result_or_404(request: Request, result_id: str) -> dict:
    result = get_result(request.app.state.db, result_id)
    if result is None:
        raise not_found()
    return result


@router.post("/results/{result_id}/save", response_model=None)
def save(
    request: Request,
    result_id: str,
    target: str = Form(...),
    filename: str = Form(...),
    asset_id: str = Form(""),
) -> HTMLResponse | RedirectResponse:
    result = _result_or_404(request, result_id)
    project = result["project"]
    try:
        save_result(request.app.state.settings, request.app.state.db, result_id, target, filename)
    except LookupError:
        raise not_found() from None
    except FileExistsError:
        return inbox_page(request, project, 409, error="inbox.error.exists", failed_id=result_id)
    except ValueError:
        return inbox_page(request, project, 400, error="inbox.error.invalid", failed_id=result_id)
    except OSError as exc:
        logger.warning("saving result %s failed: %s", result_id, exc)
        return inbox_page(request, project, 500, error="error.file_system", failed_id=result_id)
    finally:
        request.app.state.overview.forget(project)
    try:
        request.app.state.db.set_setting("ui.last_asset_id", validate_asset_id(asset_id.strip()))
    except ValueError:
        pass  # a name typed without an ID is fine
    return RedirectResponse(f"/projects/{quote(project)}/inbox", status_code=303)


@router.post("/results/{result_id}/discard", response_model=None)
def discard(request: Request, result_id: str) -> Response:
    result = _result_or_404(request, result_id)
    try:
        discard_result(request.app.state.settings, request.app.state.db, result_id)
    except LookupError:
        raise not_found() from None
    except ValueError:
        if wants_json(request):
            return json_error(request, 400, "inbox.error.invalid")
        return inbox_page(request, result["project"], 400, error="inbox.error.invalid", failed_id=result_id)
    finally:
        request.app.state.overview.forget(result["project"])
    if wants_json(request):
        return Response(status_code=204)
    return RedirectResponse(f"/projects/{quote(result['project'])}/inbox", status_code=303)
