"""User interface pages (behind the login, see web/auth.py)."""

from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from PIL import Image, UnidentifiedImageError

from ..errors import UserError
from ..fileops import count_trash, managed_folder, target_folders
from ..gallery import SORTS, is_image_name, list_folder, list_tree, thumbnail
from ..i18n import SUPPORTED_LANGUAGES
from ..projects import (
    InvalidName,
    NotFound,
    create_project,
    create_subfolder,
    ensure_structure,
    list_projects,
    list_unusable_folders,
    project_dir,
    resolve_inside,
)
from .deps import current_project, render

router = APIRouter()
SUBFOLDER_DEPTH = 3


def not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="not found")


def project_or_404(request: Request, name: str) -> Path:
    try:
        return project_dir(request.app.state.settings, name)
    except NotFound:
        raise not_found() from None


def image_or_404(request: Request, name: str, path: str) -> Path:
    project = project_or_404(request, name)
    if not is_image_name(path):
        raise not_found()
    try:
        file = resolve_inside(project, path)
    except NotFound:
        raise not_found() from None
    if not file.is_file():
        raise not_found()
    return file


def safe_back_url(request: Request) -> str:
    """Path of the same-origin Referer, else '/'. Never an absolute or protocol-relative URL."""
    referer = request.headers.get("referer")
    if referer:
        parts = urlsplit(referer)
        if parts.netloc == request.url.netloc and parts.path.startswith("/") and not parts.path.startswith("//"):
            return parts.path + (f"?{parts.query}" if parts.query else "")
    return "/"


def _projects_page(request: Request, status_code: int = 200, error: str | None = None) -> HTMLResponse:
    settings = request.app.state.settings
    return render(
        request,
        "projects.html",
        status_code=status_code,
        all_projects=list_projects(settings),
        unusable=list_unusable_folders(settings),
        error=error,
    )


@router.get("/", response_model=None)
def start_page(request: Request) -> HTMLResponse | RedirectResponse:
    """The Generate page of the last chosen project; the project list if there is none (or its folder is gone)."""
    name = current_project(request)
    if name is None:
        return _projects_page(request)
    return RedirectResponse(f"/projects/{quote(name)}/generate", status_code=303)


@router.get("/projects", response_class=HTMLResponse)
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
    return RedirectResponse(f"/projects/{quote(name)}/generate", status_code=303)


def _select(request: Request, name: str) -> RedirectResponse:
    try:
        ensure_structure(request.app.state.settings, name)
    except NotFound:
        raise not_found() from None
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
    project = project_or_404(request, name)
    try:
        create_subfolder(project, path.strip().strip("/"))
    except InvalidName:
        return _projects_page(request, 400, "folders.error.invalid_name")
    return RedirectResponse(safe_back_url(request), status_code=303)


NOTICES = frozenset({"folder", "upload", "move", "rename", "delete"})


def _int(value: str | None) -> int:
    return int(value) if value and value.isdigit() else 0


def _notice(request: Request) -> dict[str, Any] | None:
    """What the last action did, from the query of the redirect after it."""
    query = request.query_params
    done = query.get("done")
    if done not in NOTICES:
        return None
    return {
        "done": done,
        "count": _int(query.get("count")),
        "item": query.get("item", ""),
        "skipped": query.getlist("skipped"),
        "missing": query.getlist("missing"),
        "more": _int(query.get("more")),
        "to_project": query.get("to_project", ""),
        "to_path": query.get("to_path", ""),
    }


def gallery_response(request: Request, name: str, path: str, status_code: int = 200,
                     error: UserError | None = None) -> HTMLResponse:
    settings = request.app.state.settings
    db = request.app.state.db
    project = project_or_404(request, name)
    sort = db.get_setting("ui.gallery_sort")
    sort = sort if sort in SORTS else SORTS[0]
    rel = path.strip("/")
    skip = frozenset() if rel.split("/")[0] == settings.folder_inbox else frozenset({settings.folder_inbox})
    try:
        view = list_tree(project, rel, sort, skip=skip)
    except NotFound:
        raise not_found() from None
    crumbs: list[tuple[str, str]] = []
    parts: list[str] = []
    for segment in view.rel.split("/") if view.rel else []:
        parts.append(segment)
        crumbs.append((segment, "/".join(parts)))
    can_manage, in_inbox = True, False
    try:
        managed_folder(settings, project, view.rel)
    except NotFound:
        can_manage = False
    except UserError:
        can_manage, in_inbox = False, True
    return render(
        request,
        "gallery.html",
        status_code=status_code,
        project=name,
        view=view,
        crumbs=crumbs,
        can_manage=can_manage,
        targets=target_folders(settings, project) if can_manage and view.sections else [],
        sort=sort,
        sorts=SORTS,
        in_inbox=in_inbox,
        inbox_folder=settings.folder_inbox,
        trash_folder=settings.folder_trash,
        trash_count=count_trash(request.app.state.db, name),
        trash_days=settings.trash_days,
        notice=_notice(request) if error is None else None,
        error=error,
    )


@router.get("/projects/{name}/gallery", response_class=HTMLResponse)
def gallery_page(request: Request, name: str, path: str = "", sort: str = "") -> HTMLResponse:
    if sort in SORTS:  # the choice is kept like other settings
        request.app.state.db.set_setting("ui.gallery_sort", sort)
    return gallery_response(request, name, path)


@router.get("/files/{name}/{path:path}")
def project_file(request: Request, name: str, path: str, download: bool = False) -> FileResponse:
    """The image itself; with ?download=1 as an attachment under its own name (also in the installed app)."""
    file = image_or_404(request, name, path)
    return FileResponse(file, filename=file.name if download else None)


@router.get("/thumbs/{name}/{path:path}")
def project_thumbnail(request: Request, name: str, path: str) -> FileResponse:
    file = image_or_404(request, name, path)
    try:
        thumb = thumbnail(request.app.state.settings.data_dir, file, slots=request.app.state.thumb_slots)
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise not_found() from None
    return FileResponse(thumb, media_type="image/webp")


def project_images(request: Request, project: Path, include_inbox: bool = True, recursive: bool = False) -> list[str]:
    """Project-relative paths of images in the references, images and (optionally) inbox folders.

    With recursive, subfolders are searched too (up to SUBFOLDER_DEPTH levels).
    """
    settings = request.app.state.settings
    folders = [settings.folder_references, settings.folder_images] + ([settings.folder_inbox] if include_inbox else [])
    paths: list[str] = []

    def collect(rel: str, depth: int) -> None:
        try:
            view = list_folder(project, rel)
        except NotFound:
            return
        paths.extend(entry.rel_path for entry in view.images)
        if recursive and depth < SUBFOLDER_DEPTH:
            for sub in view.subfolders:
                collect(f"{view.rel}/{sub}", depth + 1)

    for folder in folders:
        collect(folder, 0)
    return paths


def settings_page_response(request: Request, status_code: int = 200, **extra) -> HTMLResponse:
    settings = request.app.state.settings
    project = current_project(request)
    images = project_images(request, settings.base_dir / project) if project else []
    with request.app.state.db.connect() as conn:
        access = [dict(row) for row in conn.execute("SELECT * FROM webtemp_access ORDER BY id DESC LIMIT 50")]
    config_rows = [
        ("BASE_DIR", str(settings.base_dir)),
        ("DATA_DIR", str(settings.data_dir)),
        ("PUBLIC_BASE_URL", settings.public_base_url),
        ("REAPI_BASE_URL", settings.reapi_base_url),
        ("REAPI_MCP_URL", settings.reapi_mcp_url),
        ("WEBTEMP_TTL_MINUTES", str(settings.webtemp_ttl_minutes)),
        ("WEBTEMP_DIRNAME", settings.webtemp_dirname),
        ("WEBTEMP_DELETE_ON_COMPLETE", str(settings.webtemp_delete_on_complete).lower()),
        ("HANDOVER_BACKEND", settings.handover_backend),
        ("FOLDER_INBOX", settings.folder_inbox),
        ("FOLDER_REFERENCES", settings.folder_references),
        ("FOLDER_IMAGES", settings.folder_images),
        ("FOLDER_ORIGINAL", settings.folder_original),
        ("FOLDER_META", settings.folder_meta),
        ("DEFAULT_LANGUAGE", settings.default_language),
        ("BASE_DIR_MARKER", settings.base_dir_marker or "—"),
        ("ACCESS_LOG_DAYS", str(settings.access_log_days)),
        ("THUMB_CACHE_DAYS", str(settings.thumb_cache_days)),
        ("THUMBNAIL_WORKERS", str(settings.thumbnail_workers)),
        ("UPLOAD_MAX_MB", str(settings.upload_max_mb)),
    ]
    return render(
        request,
        "settings.html",
        status_code=status_code,
        config_rows=config_rows,
        key_configured=bool(settings.reapi_api_key and settings.reapi_api_key.get_secret_value()),
        ttl_minutes=settings.webtemp_ttl_minutes,
        images=images,
        access=access,
        **extra,
    )


@router.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request) -> HTMLResponse:
    return settings_page_response(request)


@router.post("/settings/webtemp-test", response_class=HTMLResponse)
def webtemp_test_link(request: Request, path: str = Form(...)) -> HTMLResponse:
    project = current_project(request)
    if project is None:
        raise not_found()
    file = image_or_404(request, project, path)
    try:
        publication = request.app.state.handover.publish([file])
    except ValueError:
        return settings_page_response(request, 400, test_error=True, selected_path=path)
    return settings_page_response(
        request,
        selected_path=path,
        test_link=publication.urls[0],
        test_expires=publication.expires_at.strftime("%Y-%m-%d %H:%M UTC"),
    )
