"""User interface pages (behind Authelia)."""

from urllib.parse import urlsplit

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ..i18n import SUPPORTED_LANGUAGES
from ..projects import (
    InvalidName,
    NotFound,
    create_project,
    create_subfolder,
    ensure_structure,
    list_projects,
    project_dir,
)
from .deps import render

router = APIRouter()


def safe_back_url(request: Request) -> str:
    """Path of the same-origin Referer, else '/'. Never an absolute or protocol-relative URL."""
    referer = request.headers.get("referer")
    if referer:
        parts = urlsplit(referer)
        if parts.netloc == request.url.netloc and parts.path.startswith("/") and not parts.path.startswith("//"):
            return parts.path + (f"?{parts.query}" if parts.query else "")
    return "/"


def _projects_page(request: Request, status_code: int = 200, error: str | None = None) -> HTMLResponse:
    projects = list_projects(request.app.state.settings)
    return render(request, "projects.html", status_code=status_code, all_projects=projects, error=error)


@router.get("/", response_class=HTMLResponse)
def projects_page(request: Request) -> HTMLResponse:
    return _projects_page(request)


@router.post("/language")
def set_language(request: Request, lang: str = Form(...)) -> RedirectResponse:
    if lang not in SUPPORTED_LANGUAGES:
        raise HTTPException(status_code=400, detail="unsupported language")
    request.app.state.db.set_setting("ui.language", lang)
    return RedirectResponse(safe_back_url(request), status_code=303)


@router.post("/projects", response_model=None)
def new_project(request: Request, name: str = Form(...)) -> HTMLResponse | RedirectResponse:
    name = name.strip()
    try:
        create_project(request.app.state.settings, name)
    except InvalidName:
        return _projects_page(request, 400, "projects.error.invalid_name")
    except FileExistsError:
        return _projects_page(request, 409, "projects.error.exists")
    request.app.state.db.set_setting("ui.current_project", name)
    return RedirectResponse("/", status_code=303)


def _select(request: Request, name: str) -> RedirectResponse:
    try:
        ensure_structure(request.app.state.settings, name)
    except NotFound:
        raise HTTPException(status_code=404, detail="project not found") from None
    request.app.state.db.set_setting("ui.current_project", name)
    return RedirectResponse(safe_back_url(request), status_code=303)


@router.post("/projects/select")
def select_project_from_form(request: Request, name: str = Form(...)) -> RedirectResponse:
    return _select(request, name)


@router.post("/projects/{name}/select")
def select_project(request: Request, name: str) -> RedirectResponse:
    return _select(request, name)


@router.post("/projects/{name}/folders", response_model=None)
def new_folder(request: Request, name: str, path: str = Form(...)) -> HTMLResponse | RedirectResponse:
    try:
        project = project_dir(request.app.state.settings, name)
    except NotFound:
        raise HTTPException(status_code=404, detail="project not found") from None
    try:
        create_subfolder(project, path.strip().strip("/"))
    except InvalidName:
        return _projects_page(request, 400, "folders.error.invalid_name")
    return RedirectResponse(safe_back_url(request), status_code=303)
