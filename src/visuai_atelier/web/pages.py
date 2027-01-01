"""User interface pages (behind the login, see web/auth.py)."""

import logging
import sqlite3
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urlencode, urlsplit, urlunsplit

import anyio
from fastapi import APIRouter, Form, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from PIL import Image, UnidentifiedImageError
from starlette.concurrency import run_in_threadpool
from starlette.routing import Match
from starlette.staticfiles import NotModifiedResponse

from ..clips import ClipError
from ..db import Database
from ..errors import UserError
from ..fileops import count_trash, is_inbox, managed_folder, rename_limit, target_folders
from ..folders import folder_order
from ..gallery import (AUDIO_EXTS, KINDS, POSTER_MAX_EDGE, SORTS, TEXT_EXTS, THUMB_MAX_EDGE, cached_thumbnail,
                       filter_sections, folder_tree, is_image_name, is_media_name, list_tree, page_sections,
                       shows_media, sorted_images, split_name, thumbnail)
from ..i18n import SUPPORTED_LANGUAGES
from ..inbox import count_inbox, file_extension, save_folders, save_form
from ..jobs import job_seconds
from ..library import ImageDetails, image_details
from ..models import offers_resolution, services_with
from ..models.catalog import model_by_key, model_key_for, providers_that_extend
from ..moved_files import current_paths
from ..paging import PAGE_SIZES, chosen_size, page_of, page_size
from ..project_rename import finish_rename, rename_project, reuse_name
from ..project_use import ProjectRenamed, name_today, project_in_use, renamed_to
from ..projects import (
    RESERVED_PREFIXES,
    InvalidName,
    NotFound,
    check_share,
    create_project,
    ensure_structure,
    folder_template,
    is_hidden_file,
    references_folder,
    references_name,
    list_projects,
    list_unusable_folders,
    own_path,
    project_dir,
    read_existing,
    resolve_inside,
)
from ..service_choice import pick_service
from ..storage import FILE_SORTS, FILE_VIEWS, file_folders, sorted_files
from ..textfile import READABLE, read_text
from .auth import open_page, safe_next
from .deps import age_parts, current_project, decimal, duration_text, file_date, render, usable_services

router = APIRouter()
logger = logging.getLogger("visuai_atelier")


def not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="not found")


class ProjectMoved(Exception):
    """The address names a project by a former name; `url` is the same address with `name`, the one of today."""

    def __init__(self, name: str, url: str) -> None:
        super().__init__(url)
        self.name = name
        self.url = url


async def same_page_today(request: Request, exc: ProjectMoved) -> RedirectResponse:
    """307 keeps method and body, so that open pages, htmx and fetch go on."""
    return RedirectResponse(exc.url, status_code=307)


def _same_address(request: Request, name: str) -> str:
    """The address of the request with `name` as its project."""
    _, area, _, *rest = request.scope["path"].split("/", 3)  # /projects, /files or /thumbs, then the name
    url = "/".join(["", area, quote(name, safe=""), *map(quote, rest)])
    return url + (f"?{request.url.query}" if request.url.query else "")


def repeat_change(request: Request, exc: ProjectRenamed) -> RedirectResponse:
    """The browser sends the change again: to the name of today, and a route replaces a former name in the form."""
    now = name_today(request.app.state.settings, request.app.state.db, request.path_params["name"])
    return RedirectResponse(_same_address(request, now), status_code=307)


def follow_rename(request: Request, name: str) -> None:
    """ProjectMoved for a former name in the address, 404 for one that a form or the query names."""
    now = renamed_to(request.app.state.settings, request.app.state.db, name)
    if now is None:
        return
    if request.path_params.get("name") != name:
        raise not_found()
    raise ProjectMoved(now, _same_address(request, now))


def project_or_404(request: Request, name: str) -> Path:
    """Async routes take it with Depends, which calls it in a thread: a hanging share would stop the event loop."""
    finish_rename(request.app.state.settings, request.app.state.db)
    follow_rename(request, name)
    try:
        return project_dir(request.app.state.settings, name)
    except NotFound:
        raise not_found() from None


def media_or_404(request: Request, name: str, path: str) -> Path:
    project = project_or_404(request, name)
    if not is_media_name(path):
        raise not_found()
    try:
        file = resolve_inside(project, path)
    except NotFound:
        raise not_found() from None
    if not file.is_file():
        raise not_found()
    return file


def image_or_404(request: Request, name: str, path: str) -> Path:
    if not is_image_name(path):
        raise not_found()
    return media_or_404(request, name, path)


def file_or_404(request: Request, name: str, path: str) -> Path:
    """An image or clip of any folder, or any other file of a storage folder or the trash.

    Of the other files, none is given out that is hidden, lies in a hidden folder or is reached over a link or "..".
    """
    if is_media_name(path):
        return media_or_404(request, name, path)
    project = project_or_404(request, name)
    settings = request.app.state.settings
    *folders, file_name = path.split("/")
    if folders[:1] == [settings.folder_trash]:
        # below the day of the deletion lie the folders of the project and the descriptions of deleted images
        given_out = "/".join(folders[2:3]).casefold() != settings.folder_meta.casefold()
        folders = folders[1:]
    else:
        given_out = file_folders(request.app.state.db, settings).kinds_of(path) is not None
    if not given_out or is_hidden_file(file_name) or any(folder.startswith(RESERVED_PREFIXES) for folder in folders):
        raise not_found()
    try:
        file = resolve_inside(project, path)
    except NotFound:
        raise not_found() from None
    if not file.is_file() or file.relative_to(project.resolve()).as_posix() != path:
        raise not_found()
    return file


def _can_be_opened(request: Request, path: str) -> bool:
    scope = {"type": "http", "method": "GET", "path": unquote(path), "root_path": "", "headers": []}
    return any(route.matches(scope)[0] is Match.FULL for route in request.app.routes)


def safe_back_url(request: Request) -> str:
    """Path of the same-origin Referer, else '/'. Never an absolute or protocol-relative URL.

    A refused form is answered at an address that takes only POST; the page above it is returned then.
    """
    referer = request.headers.get("referer")
    if referer:
        parts = urlsplit(referer)
        if parts.netloc == request.url.netloc and parts.path.startswith("/") and not parts.path.startswith("//"):
            path = parts.path
            while path and not _can_be_opened(request, path):
                path = path.rpartition("/")[0]
            return (path or "/") + (f"?{parts.query}" if parts.query and path == parts.path else "")
    return "/"


def with_query(url: str, **values: object) -> str:
    """The address of a page on this site with more values in its query."""
    parts = urlsplit(url)
    query = "&".join(part for part in (parts.query, urlencode(values, quote_via=quote)) if part)
    return urlunsplit(("", "", parts.path, query, parts.fragment))


def _projects_page(request: Request, status_code: int = 200, new_error: str | None = None,
                   new_name: str = "", use_template: bool = True, **renaming: str) -> HTMLResponse:
    """The project cards; with `new_error`, the "New project" dialog opens again with what was sent, and with
    `rename_error`, `rename_of` and `rename_to` the one for renaming."""
    state = request.app.state
    finish_rename(state.settings, state.db)
    now = state.clock()
    cards = []
    for name in list_projects(state.settings):
        try:
            summary = state.overview.summary(state.settings, state.db, name)
        except NotFound:  # folder removed after the listing
            continue
        last = summary.last_activity
        cards.append((summary, None if last is None else age_parts(now, datetime.fromtimestamp(last, UTC))))
    return render(
        request,
        "projects.html",
        status_code=status_code,
        cards=cards,
        unusable=list_unusable_folders(state.settings),
        template_folders=folder_template(state.db, state.settings),
        new_error=new_error,
        new_name=new_name,
        use_template=use_template,
        renamed=request.query_params.get("renamed"),
        **renaming,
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
def new_project(request: Request, name: str = Form(...), template: str = Form("")) -> HTMLResponse | RedirectResponse:
    """`template=1` also creates the folders of the folder template."""
    name = name.strip()
    use_template = template == "1"
    settings, db = request.app.state.settings, request.app.state.db
    folders = folder_template(db, settings) if use_template else ()
    finish_rename(settings, db)
    try:
        with project_in_use():
            create_project(settings, name, folders, references_name(db))
            reuse_name(db, name)
            db.set_setting("ui.current_project", name)
    except InvalidName:
        return _projects_page(request, 400, new_error="projects.error.invalid_name", new_name=name,
                              use_template=use_template)
    except FileExistsError:
        return _projects_page(request, 409, new_error="projects.error.exists", new_name=name, use_template=use_template)
    except OSError as exc:
        check_share(settings)
        logger.warning("creating project %s failed: %s", name, exc)
        return _projects_page(request, 500, new_error="error.file_system", new_name=name, use_template=use_template)
    request.app.state.overview.forget(name)  # the cache may hold a removed project of the same name
    return RedirectResponse(f"/projects/{quote(name)}/generate", status_code=303)


@router.post("/projects/{name}/rename", response_model=None)
def rename_project_route(request: Request, name: str, new_name: str = Form("")) -> HTMLResponse | RedirectResponse:
    state = request.app.state
    new_name = new_name.strip()
    error = ""
    try:
        with state.service_lock:
            project_or_404(request, name)
            rename_project(state.settings, state.db, name, new_name)
    except ProjectMoved as moved:
        if moved.name != new_name:  # else a second click, which waited for the first
            raise
    except NotFound:
        raise not_found() from None
    except InvalidName:
        status, error = 400, "projects.error.invalid_name"
    except FileExistsError:
        status, error = 409, "projects.error.exists"
    except UserError as exc:
        status, error = 409, exc.key
    except (TimeoutError, sqlite3.OperationalError) as exc:
        logger.warning("renaming project %s failed: %s", name, exc)
        status, error = 503, "projects.error.rename_later"
    except OSError as exc:
        check_share(state.settings)
        logger.warning("renaming project %s failed: %s", name, exc)
        status, error = 500, "projects.error.rename_refused"
    if error:
        return _projects_page(request, status, rename_error=error, rename_of=name, rename_to=new_name,
                              active_nav="projects")
    state.overview.forget(name)
    state.overview.forget(new_name)
    done = "" if new_name == name else f"?renamed={quote(new_name)}"
    return RedirectResponse(f"/projects{done}", status_code=303)


@router.post("/projects/{name}/select")
def select_project(request: Request, name: str, next_url: str | None = Form(None, alias="next")) -> RedirectResponse:
    """To `next_url` if it is a path on this site, else back to the page the form was on; `folders=<name>` there tells
    base.html that a standard folder of this project is missing and cannot be created."""
    refused = False
    settings, db = request.app.state.settings, request.app.state.db
    finish_rename(settings, db)
    with project_in_use():
        follow_rename(request, name)
        try:
            ensure_structure(settings, name)
        except NotFound:
            raise not_found() from None
        except OSError as exc:
            check_share(settings)
            logger.warning("creating the folders of project %s failed: %s", name, exc)
            refused = True
        db.set_setting("ui.current_project", name)
    target = safe_next(next_url)
    if target != next_url:
        target = safe_back_url(request)
    return RedirectResponse(with_query(target, folders=name) if refused else target, status_code=303)


NOTICES = frozenset({"folder", "upload", "move", "move_back", "rename", "delete", "restore"})
DENSITIES = ("large", "small")  # first = default
# The setting that keeps the choice, and what can be chosen: for images and clips, and (True) in a storage folder
SORT_CHOICES = {False: ("ui.gallery_sort", SORTS), True: ("ui.files_sort", FILE_SORTS)}
LAYOUT_CHOICES = {False: ("ui.gallery_density", DENSITIES), True: ("ui.files_view", FILE_VIEWS)}
# What the file field offers per kind; a folder that also takes other files offers every file.
ACCEPT = {"image": "image/png,image/jpeg,image/webp", "video": "video/mp4,video/quicktime,.mp4,.mov",
          "audio": ",".join(sorted(AUDIO_EXTS)), "text": ",".join(sorted(TEXT_EXTS))}


def _int(value: str | None) -> int:
    return decimal(value, 9) or 0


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
        "refused": query.getlist("refused"),
        "skipped": query.getlist("skipped"),
        "missing": query.getlist("missing"),
        "renamed": query.getlist("renamed"),
        "more": _int(query.get("more")),
        "to_project": query.get("to_project", ""),
        "to_path": query.get("to_path", ""),
        "moved": query.getlist("moved"),
        "undo": [value for value in query.getlist("undo") if value.isdecimal()],
    }


def upload_accept(kinds: frozenset[str] | None) -> str | None:
    """The accept attribute for a folder with these kinds, None for a gallery folder; None if it takes every file."""
    offered = ("image", "video") if kinds is None else kinds
    return None if "other" in offered else ",".join(ACCEPT[kind] for kind in KINDS if kind in offered)


def _kept_choice(db: Database, key: str, offered: tuple[str, ...]) -> str:
    value = db.get_setting(key)
    return value if value in offered else offered[0]


def _folder_state(request: Request, project: Path, rel: str) -> tuple[bool, bool, bool]:
    """Whether the gallery may change the folder `rel`, whether it is the Inbox, and whether it is a storage folder."""
    state = request.app.state
    try:
        managed_folder(state.settings, project, rel)
    except NotFound:  # also a hidden folder, whose files stay unnamed
        return False, False, False
    except UserError:
        return False, True, False
    return True, False, file_folders(state.db, state.settings).kinds_of(own_path(project, rel)) is not None


def gallery_response(request: Request, name: str, path: str, status_code: int = 200,
                     error: UserError | None = None, query: str = "", number: object = 1,
                     nothing_uploaded: bool = False) -> HTMLResponse:
    settings = request.app.state.settings
    db = request.app.state.db
    project = project_or_404(request, name)
    rel = path.strip("/")
    storage = file_folders(db, settings)
    can_manage, in_inbox, lists_files = _folder_state(request, project, rel)
    sort = _kept_choice(db, *SORT_CHOICES[lists_files])
    inbox = frozenset({settings.folder_inbox})
    read = cache(read_existing)  # three views of the same folders, one listing each
    top_key = folder_order(db, settings).key
    skip = frozenset() if is_inbox(settings, rel) else inbox
    try:
        view = list_tree(project, rel, sort, skip=skip, top_key=top_key, read=read,
                         shows=storage.shows if lists_files else shows_media,
                         order=sorted_files if lists_files else sorted_images)
    except NotFound:
        raise not_found() from None
    found = filter_sections(view.sections, query)
    page = page_of(sum(len(section.images) for section in found), number,
                   page_size(db.get_setting("ui.page_size")))
    segments = view.rel.split("/") if view.rel else []
    crumbs = [(segment, "/".join(segments[:index + 1])) for index, segment in enumerate(segments)]
    subfolders = [sub for sub in view.subfolders if view.rel or not is_inbox(settings, sub)]
    return render(
        request,
        "gallery.html",
        status_code=status_code,
        project=name,
        view=view,
        crumbs=crumbs,
        subfolders=subfolders,
        tree=folder_tree(project, inbox, top_key, read, storage.shows),
        open_folders={""} | {crumb_rel for _, crumb_rel in crumbs},  # the tree opens the way to the shown folder
        can_manage=can_manage,
        targets=target_folders(settings, project, top_key, read) if can_manage and view.sections else [],
        lists_files=lists_files,
        sort=sort,
        sorts=SORT_CHOICES[lists_files][1],
        layout=_kept_choice(db, *LAYOUT_CHOICES[lists_files]),
        layouts=LAYOUT_CHOICES[lists_files][1],
        sections=page_sections(found, page),
        query=query,
        page=page,
        page_sizes=PAGE_SIZES,
        in_inbox=in_inbox,
        project_inbox_count=count_inbox(db, name),
        trash_count=count_trash(db, name),
        upload_max_mb=settings.upload_max_mb,
        accept=upload_accept(storage.kinds_of(view.rel)),
        notice=_notice(request) if error is None else None,
        error=error,
        nothing_uploaded=nothing_uploaded,
    )


@router.get("/projects/{name}/gallery", response_class=HTMLResponse)
def gallery_page(request: Request, name: str, path: str = "", sort: str = "", density: str = "", view: str = "",
                 size: str = "", q: str = "", page: str = "1") -> HTMLResponse:
    db = request.app.state.db
    _, _, lists_files = _folder_state(request, project_or_404(request, name), path.strip("/"))
    for (key, offered), value in ((SORT_CHOICES[lists_files], sort),
                                  (LAYOUT_CHOICES[lists_files], view if lists_files else density)):
        if value in offered:
            db.keep_setting(key, value)
    if (chosen := chosen_size(size)) is not None:
        db.keep_setting("ui.page_size", chosen)
    return gallery_response(request, name, path, query=q, number=page)


def _asked_again(request: Request, file: Path, etag: str | None = None, **options: Any) -> Response:
    """The file for a browser that asks at every use whether its copy still counts: another file can get the same
    name. `etag` stands in for date and size."""
    headers = {"Cache-Control": "no-cache"}
    if etag is not None:
        headers["ETag"] = f'"{etag}"'
    response = FileResponse(file, headers=headers, stat_result=file.stat(), **options)
    known = request.headers.get("if-none-match", "").split(",")
    if response.headers["etag"] in [tag.strip().removeprefix("W/") for tag in known]:
        return NotModifiedResponse(response.headers)
    return response


# Extension → type of the files that open in the browser. SVG and HTML can hold scripts and stay downloads.
INLINE_TYPES = {
    "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp",
    "mp4": "video/mp4", "mov": "video/quicktime",
    "wav": "audio/wav", "mp3": "audio/mpeg", "flac": "audio/flac", "m4a": "audio/mp4",
    "aiff": "audio/aiff", "aif": "audio/aiff",
    "pdf": "application/pdf",
}
PDF_POLICY = "default-src 'none'; sandbox allow-scripts"  # Chrome and Edge show no PDF without allow-scripts


def file_response(request: Request, file: Path, download: bool = False) -> Response:
    """The file, as an attachment under its own name if `download` is set or its type is not in INLINE_TYPES."""
    extension = split_name(file.name)[1].lower()
    media_type = INLINE_TYPES.get(extension)
    response = _asked_again(request, file, filename=file.name if download or media_type is None else None,
                            media_type=media_type or "application/octet-stream")
    if extension == "pdf":
        response.headers["Content-Security-Policy"] = PDF_POLICY
    return response


@router.get("/files/{name}/{path:path}")
def project_file(request: Request, name: str, path: str, download: bool = False) -> Response:
    """The file itself; with ?download=1 as an attachment (also in the installed app)."""
    return file_response(request, file_or_404(request, name, path), download)


@router.get("/projects/{name}/text")
def file_text(request: Request, name: str, path: str = "") -> JSONResponse:
    """The start of a text file for the lightbox, which shows it as plain text."""
    file = file_or_404(request, name, path)
    if split_name(file.name)[1].lower() not in READABLE:
        raise not_found()
    text, shortened = read_text(file)
    return JSONResponse({"text": text, "shortened": shortened})


def _thumbnail_source(request: Request, name: str, path: str, edge: int) -> tuple[Path, Path | None]:
    """The file a thumbnail is asked for, also by a former path, and the thumbnail if it was rendered before."""
    state = request.app.state
    try:
        file = media_or_404(request, name, path)
    except HTTPException:
        moved = current_paths(state.db, project_or_404(request, name), [path])
        if path not in moved:
            raise
        file = media_or_404(request, name, moved[path])
    return file, cached_thumbnail(state.settings.data_dir, file, edge)


@router.get("/thumbs/{name}/{path:path}", response_model=None)
async def project_thumbnail(request: Request, name: str, path: str, size: str = "") -> Response:
    """The tile's thumbnail; with ?size=large the start picture of the player."""
    state = request.app.state
    edge = POSTER_MAX_EDGE if size == "large" else THUMB_MAX_EDGE
    try:
        file, thumb = await run_in_threadpool(_thumbnail_source, request, name, path, edge)
        if thumb is None:  # waits here and not in a thread, else a page of new images takes the threads of all requests
            thumb = await anyio.to_thread.run_sync(thumbnail, state.settings.data_dir, file, edge,
                                                   limiter=state.thumb_limiter)
        # The name of the thumbnail stands for the source; its own date changes when _cached marks it as used.
        return await run_in_threadpool(_asked_again, request, thumb, thumb.stem, media_type="image/webp")
    except (UnidentifiedImageError, ClipError, OSError, Image.DecompressionBombError):
        raise not_found() from None


def processing_time(state, info: ImageDetails, job: dict[str, Any] | None) -> str | None:
    """How long the job of an image or clip took; without its row in the database from the times in its description."""
    if job is not None and job["finished_at"]:
        return duration_text(job_seconds(job, state.clock()))
    try:
        stored, created = (datetime.fromisoformat(info.meta[key]) for key in ("stored_at", "created_at"))
        return duration_text((stored - created).total_seconds())
    except (KeyError, TypeError, ValueError):  # no description, no or broken times
        return None


FROM_1080P = ("1080p", "2K", "4K")


def repeats_in_1080p(app, job: dict[str, Any]) -> bool:
    """Whether Generate, filled from the job, can offer 1080p at the service it opens with."""
    key = model_key_for(job["family"], job["variant"], job["kind"])
    if key is None or job["tier"] in FROM_1080P:
        return False
    service = pick_service(app.state.db, model_by_key(key[1], job["kind"]), usable_services(app), job["service"])
    return offers_resolution(job, "1080p", service)


def clip_frames(app, project: Path, info: ImageDetails, job: dict[str, Any] | None) -> dict[str, Any]:
    """What the lightbox offers for a clip: its frames, and `job` in 1080p unless it was ordered in that or more."""
    state = app.state
    return {
        "start_folder": references_folder(state.db, state.settings, project),
        "keep_folder": state.settings.folder_images,
        "larger": job is not None and repeats_in_1080p(app, job),
        "extend": any(service in usable_services(app) for provider in providers_that_extend()
                      for model in provider.models for service in services_with(model.family, model.variant)),
    }


@router.get("/projects/{name}/details", response_class=HTMLResponse)
def details(request: Request, name: str, path: str = "", origin: str = Query("", alias="from")) -> HTMLResponse:
    """Fragment with the facts about one file, for the lightbox. `from` names the page it was opened on (gallery, inbox,
    job, trash; none is the gallery) and decides the actions; files in the trash need from=trash."""
    project = project_or_404(request, name)
    state = request.app.state
    in_trash = origin == "trash"
    try:
        info = image_details(state.settings, state.db, name, path, in_trash=in_trash)
    except NotFound:
        raise not_found() from None
    keep = save_form(state.settings, state.db, project, file_extension(path)) if origin == "inbox" and info.result_status == "inbox" else None
    can_rename = not in_trash
    if can_rename:
        try:
            managed_folder(state.settings, project, info.folder)
        except (NotFound, UserError):  # the inbox and hidden folders
            can_rename = False
    job = state.jobs.get_job(info.job_id) if info.job_id else None
    on_job_page = job is not None and open_page(request).partition("?")[0] == f"/jobs/{job['id']}"
    own_job = job if job is not None and job["project"] == name else None  # an image can come from another project
    # A project folder renamed on the share keeps its references, but the job still has the old name.
    of_job = job is not None and (state.settings.base_dir / job["project"]).is_dir()
    folders = save_folders(state.settings, project, folder_order(state.db, state.settings).key) if keep else []
    return render(request, "_details.html", project=name, info=info, keep=keep, folders=folders, can_rename=can_rename,
                  rename_max=rename_limit(info.name),
                  use_reference=not in_trash and info.kind == "image" and info.width is not None,
                  frames=clip_frames(request.app, project, info, own_job) if info.clip and not in_trash else None,
                  repeat=not in_trash and own_job is not None, has_job=job is not None and not on_job_page,
                  to_inbox=on_job_page and info.result_status == "inbox",
                  references_project=job["project"] if of_job else name,
                  processing_time=processing_time(state, info, job),
                  date=file_date(info.mtime))
