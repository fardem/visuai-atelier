"""File management in the gallery: new folder, upload, move, rename, delete. Every action is a POST."""

import logging
from collections.abc import Callable
from functools import cache, partial
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlencode, urlsplit
from zlib import crc32

from fastapi import APIRouter, Depends, Form, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from ..clips import ClipCache
from ..errors import UserError
from ..fileops import (
    DeleteReport,
    MoveReport,
    create_folder,
    delete_images,
    managed_folder,
    move_images,
    place_without_overwrite,
    rename_image,
    target_folders,
)
from ..folders import folder_order
from ..gallery import KINDS, file_kind, split_name
from ..project_use import changes_project, name_today, refuse_former_name
from ..projects import NotFound, is_hidden_file, own_path, project_dir
from ..storage import FileFolders, file_folders
from .deps import current_language, json_error, render, wants_json
from .pages import ProjectMoved, gallery_response, not_found, project_or_404
from .uploads import length_refusal, media_extension, remove_staged, sent_name, stage_uploads, upload_stem

router = APIRouter()
logger = logging.getLogger("visuai_atelier.files")

STATUS_BY_KEY = {
    "error.folder_exists": 409,
    "error.name_exists": 409,
    "error.folder_readonly": 403,
    "error.upload_too_large": 413,
}
REPORT_NAMES = 20  # names per list in a notice; the rest is a count
NAMES_LENGTH = 2000  # characters of all names of a notice in the address of the redirect
LISTS_LENGTH = 3000  # characters of all its lists there: nginx takes 4 KB of response header by default
UNDO_IDS = 200  # more trash ids would make the redirect too long for a reverse proxy (nginx: 8 KB request line)
SELECTION_FIELDS = 100_000  # ticked files a form may send; Starlette takes 1,000 by itself


def _status(error: UserError) -> int:
    return STATUS_BY_KEY.get(error.key, 400)


def file_system_error(exc: OSError) -> UserError:
    """The NAS refused a change (e.g. no write permission on a folder made over SMB)."""
    logger.warning("file operation failed: %s", exc)
    return UserError(str(exc), "error.file_system")


def _length(key: str, values: list) -> int:
    """Characters of a list in the address."""
    return sum(len(f"&{key}={quote(str(value), safe='')}") for value in values)


def short_lists(taken: int = 0, **lists: list[str]) -> dict[str, object]:
    """The names for a notice within REPORT_NAMES and NAMES_LENGTH, by the parameter they are sent in; `more` counts
    the rest. `taken` is the length of its other lists."""
    left, more = min(NAMES_LENGTH, LISTS_LENGTH - taken), 0
    shown: dict[str, object] = {}
    for key, names in lists.items():
        kept = []
        for name in names[:REPORT_NAMES]:
            left -= _length(key, [name])
            if left < 0:
                break
            kept.append(name)
        shown[key] = kept
        more += len(names) - len(kept)
    return shown | ({"more": more} if more else {})


def split_selection(rel: str, names: list[str]) -> tuple[dict[str, list[str]], list[str]]:
    """Group ticked images by folder: each name is a path relative to the viewed folder (`rel`).

    Returns {project-relative folder: [file names]} in the order ticked, and the names that are no clean path
    (empty parts, "." or ".."); those are reported as not found. Each folder is checked by the file operation.
    """
    groups: dict[str, list[str]] = {}
    bad: list[str] = []
    for item in names:
        sub, _, file_name = item.rpartition("/")
        parts = sub.split("/") if sub else []
        if not file_name or any(part in ("", ".", "..") for part in parts):
            bad.append(item)
            continue
        groups.setdefault("/".join(part for part in (rel, sub) if part), []).append(file_name)
    return groups, bad


def _shown(rel: str, folder: str, name: str) -> str:
    """A name as ticked: relative to the viewed folder."""
    sub = folder[len(rel) + 1:] if rel else folder
    return f"{sub}/{name}" if sub and folder != rel else name


@changes_project
def move_selection(settings, db, project: str, rel: str, names: list[str], target_project: str,
                   target_rel: str) -> MoveReport:
    """move_images for a selection across folders; files already in the target folder count as skipped."""
    groups, bad = split_selection(rel, names)
    if len(groups) <= 1 and not bad:
        folder, files = next(iter(groups.items()), (rel, []))
        report = move_images(settings, db, project, folder, files, target_project, target_rel)
        return MoveReport(moved=[_shown(rel, folder, n) for n in report.moved],
                          skipped=[_shown(rel, folder, n) for n in report.skipped],
                          refused=[_shown(rel, folder, n) for n in report.refused],
                          missing=[_shown(rel, folder, n) for n in report.missing])
    total = MoveReport(missing=list(bad))
    for folder, files in groups.items():
        if target_project == project and folder == target_rel.strip("/"):
            total.skipped.extend(_shown(rel, folder, n) for n in files)
            continue
        report = move_images(settings, db, project, folder, files, target_project, target_rel)
        total.moved.extend(_shown(rel, folder, n) for n in report.moved)
        total.skipped.extend(_shown(rel, folder, n) for n in report.skipped)
        total.refused.extend(_shown(rel, folder, n) for n in report.refused)
        total.missing.extend(_shown(rel, folder, n) for n in report.missing)
    return total


def file_mark(file: Path) -> str:
    """Eight characters that change when another file takes the place of `file`; "" without a file."""
    try:
        stat = file.lstat()
    except (OSError, ValueError):  # gone, or a name no file can have
        return ""
    return f"{crc32(f'{stat.st_size} {stat.st_mtime_ns}'.encode()):08x}"


def undo_list(rel: str, moved: list[str], target: Path) -> list[str]:
    """What Undo sends to bring back files moved from `rel` into `target`: a folder with a slash at the end, then the
    mark and name of each of its files. Empty if one is gone or the address cannot take all of them."""
    if len(moved) > REPORT_NAMES:
        return []
    groups, _ = split_selection(rel, moved)
    found = []
    for folder, files in groups.items():
        marks = [file_mark(target / file) for file in files]
        if "" in marks:
            return []
        found.append(f"{folder}/")
        found.extend(mark + file for mark, file in zip(marks, files))
    return found if _length("moved", found) <= LISTS_LENGTH else []


def read_undo_list(values: list[str]) -> dict[str, str]:
    """The former path of each file → its mark, from what undo_list returned."""
    marks, folder = {}, ""
    for value in values:
        if value.endswith("/"):
            folder = value.lstrip("/")
        else:
            marks[folder + value[8:]] = value[:8]
    return marks


@changes_project
def move_back_selection(settings, db, project: str, marks: dict[str, str], from_project: str,
                        from_rel: str) -> MoveReport:
    """Undo of a move: the files at `from_rel` go back to their former paths, the keys of `marks`, which the report
    names. A file that no longer has its mark is another one and counts as missing.

    NotFound before anything moves if one of the folders is gone.
    """
    if not marks:
        raise UserError("no images selected", "error.nothing_selected")
    refuse_former_name(settings, db, from_project)
    groups, bad = split_selection("", list(marks))
    root = project_dir(settings, project)
    for folder in groups:
        managed_folder(settings, root, folder)
    source = managed_folder(settings, project_dir(settings, from_project), from_rel)
    total = MoveReport(missing=list(bad))
    for folder, names in groups.items():
        files = [name for name in names if file_mark(source / name) == marks[_shown("", folder, name)]]
        total.missing.extend(_shown("", folder, n) for n in names if n not in files)
        if not files:
            continue
        report = move_images(settings, db, from_project, from_rel, files, project, folder, any_kind=True)
        total.moved.extend(_shown("", folder, n) for n in report.moved)
        total.skipped.extend(_shown("", folder, n) for n in report.skipped)
        total.missing.extend(_shown("", folder, n) for n in report.missing)
    return total


@changes_project
def delete_selection(settings, db, project: str, rel: str, names: list[str], now) -> DeleteReport:
    """delete_images for a selection across folders."""
    groups, bad = split_selection(rel, names)
    if not groups:
        if not bad:
            return delete_images(settings, db, project, rel, [], now)  # "nothing selected"
        return DeleteReport(missing=list(bad))
    total = DeleteReport(missing=list(bad))
    for folder, files in groups.items():
        report = delete_images(settings, db, project, folder, files, now)
        total.deleted.extend(_shown(rel, folder, n) for n in report.deleted)
        total.missing.extend(_shown(rel, folder, n) for n in report.missing)
        total.trash_ids.extend(report.trash_ids)
    return total


def gallery_view(request: Request, name: str, path: str) -> dict[str, str]:
    """Folder, filter and page of the gallery page the form was sent from, if that page shows `path`: the
    folder itself or one above it, whose page lists the images of its subfolders too."""
    parts = urlsplit(request.headers.get("referer", ""))
    if parts.netloc != request.url.netloc or unquote(parts.path) != f"/projects/{name}/gallery":
        return {}
    params = parse_qs(parts.query)
    shown = params.get("path", [""])[0].strip("/")
    if shown and path != shown and not path.startswith(shown + "/"):
        return {}
    return {"path": shown} | {key: params[key][0] for key in ("q", "page") if params.get(key, [""])[0]}


def back_to_gallery(name: str, path: str, view: dict[str, str] | None = None, **notice: object) -> RedirectResponse:
    """303 to the gallery folder `path`, or to folder, filter and page of `view`; the notice travels in the query."""
    query = urlencode({"path": path, **(view or {}), **notice}, doseq=True, quote_via=quote)
    return RedirectResponse(f"/projects/{quote(name, safe='')}/gallery?{query}", status_code=303)


@router.post("/projects/{name}/gallery/folder", response_model=None)
async def new_folder(request: Request, name: str, path: str = Form(""), folder_name: str = Form(""),
                     project: Path = Depends(project_or_404)) -> Response:
    rel, folder_name = path.strip("/"), folder_name.strip()
    try:
        created = await run_in_threadpool(create_folder, request.app.state.settings, project, rel, folder_name)
    except NotFound:
        raise not_found() from None
    except UserError as exc:
        return await _refusal(request, name, rel, _status(exc), exc)
    except OSError as exc:
        return await _refusal(request, name, rel, 500, file_system_error(exc))
    if wants_json(request):
        return JSONResponse({"path": created}, status_code=201)
    return back_to_gallery(name, rel, done="folder", item=folder_name)


FALLBACK_STEMS = {"image": "image", "video": "clip", "audio": "audio", "text": "text", "other": "file"}


def storage_extension(clips: ClipCache, folders: FileFolders, rel: str, kind_names: str, temp: Path,
                      filename: str) -> str:
    """Extension of a file uploaded into the storage folder `rel`; UserError if the folder does not take its kind.

    An image or clip gets the one of its content. If that is unreadable, ValueError, unless the folder takes any file.
    """
    name = sent_name(filename)
    extension = split_name(name)[1]
    if is_hidden_file(f"{upload_stem(filename, 'file')}.{extension}"):
        raise UserError(f"system file: {name}", "error.upload_system", name=name)
    refused = UserError(f"kind of file not taken: {name}", "error.upload_kind", name=name, kinds=kind_names)
    if not folders.accepts(rel, name):
        raise refused
    if file_kind(name) not in ("image", "video"):
        return extension
    try:
        found = media_extension(clips, temp)
    except ValueError:
        if "other" in (folders.kinds_of(rel) or ()):
            return extension
        raise
    if not folders.accepts(rel, f"{name}.{found}"):
        raise refused
    return found


def _extension_rule(request: Request, rel: str) -> Callable[[Path, str], str]:
    """How an upload into the folder `rel` finds the extension of a file, by the kinds the folder takes now."""
    state = request.app.state
    storage = file_folders(state.db, state.settings)
    kinds = storage.kinds_of(rel)
    if kinds is None:
        return partial(media_extension, state.jobs.clips)
    t = partial(state.translator.t, current_language(request))
    kind_names = ", ".join(t(f"storage.kind_{kind}") for kind in KINDS if kind in kinds)
    return partial(storage_extension, state.jobs.clips, storage, rel, kind_names)


@router.post("/projects/{name}/gallery/upload", response_model=None)
async def upload(request: Request, name: str, path: str = "", project: Path = Depends(project_or_404)) -> Response:
    settings = request.app.state.settings
    rel = path.strip("/")
    refused = partial(_refused, request, name, rel, nothing_uploaded=True)
    try:
        folder = await run_in_threadpool(managed_folder, settings, project, rel)
        own_rel = await run_in_threadpool(own_path, project, rel)
    except NotFound:
        raise not_found() from None
    except UserError as exc:
        return await refused(_status(exc), exc)
    limit = settings.upload_max_mb * 1024 * 1024
    refusal = length_refusal(request, limit)
    if refusal is not None:
        status, error = refusal
        return await refused(status, error)
    rule = cache(partial(_extension_rule, request, own_rel))  # asked with the first file: the body can take minutes
    try:
        staged = await stage_uploads(request, folder, limit, lambda temp, filename: rule()(temp, filename),
                                     "error.upload_not_media")
    except UserError as exc:
        return await refused(_status(exc), exc)
    except OSError as exc:
        return await refused(500, file_system_error(exc))
    renamed: list[str] = []
    try:
        for index, (temp, filename, extension) in enumerate(staged):
            stem = upload_stem(filename, FALLBACK_STEMS[file_kind(f"x.{extension}")])
            placed = await run_in_threadpool(place_without_overwrite, temp, folder, stem, extension)
            sent = sent_name(filename)
            if split_name(placed.name)[0] != split_name(sent)[0]:
                renamed.append(f"{sent} → {placed.name}")
    except OSError as exc:
        await remove_staged([temp for temp, _, _ in staged[index:]])
        error = file_system_error(exc)
        if index == 0:
            return await refused(500, error)
        error = UserError(str(error), "error.upload_partly", count=index, total=len(staged))
        try:
            return await _refused(request, name, rel, 500, error)
        except ProjectMoved as moved:  # sent again, the files placed before would be placed twice
            return await _refused(request, moved.name, rel, 500, error)
    finally:
        request.app.state.overview.forget(name)
    return back_to_gallery(name, rel, done="upload", count=len(staged), **short_lists(renamed=renamed))


@router.post("/projects/{name}/gallery/move", response_model=None, dependencies=[Depends(project_or_404)])
async def move(request: Request, name: str) -> Response:
    form = await request.form()
    rel = str(form.get("path", "")).strip("/")
    names = [str(item) for item in form.getlist("names")]
    target_rel = str(form.get("target_path", "")).strip("/")
    state = request.app.state
    target_project = await run_in_threadpool(name_today, state.settings, state.db, str(form.get("target_project", "")))
    try:
        report = await run_in_threadpool(move_selection, state.settings, state.db, name, rel, names, target_project,
                                         target_rel)
        target = state.settings.base_dir / target_project / target_rel
        undo = await run_in_threadpool(undo_list, rel, report.moved, target)
    except NotFound:
        raise not_found() from None
    except UserError as exc:
        return await _refused(request, name, rel, _status(exc), exc)
    except OSError as exc:
        return await _refused(request, name, rel, 500, file_system_error(exc))
    finally:
        state.overview.forget(name)
        state.overview.forget(target_project)
    notice = {"done": "move", "count": len(report.moved), "to_project": target_project, "to_path": target_rel,
              "moved": undo,
              **short_lists(_length("moved", undo), refused=report.refused, skipped=report.skipped,
                            missing=report.missing)}
    return back_to_gallery(name, rel, gallery_view(request, name, rel), **notice)


@router.post("/projects/{name}/gallery/move/undo", response_model=None, dependencies=[Depends(project_or_404)])
async def move_back(request: Request, name: str) -> Response:
    """Undo in the notice of `move`."""
    form = await request.form()
    marks = read_undo_list([str(item) for item in form.getlist("moved")])
    rel = next(iter(marks), "").rpartition("/")[0]
    from_rel = str(form.get("from_path", "")).strip("/")
    state = request.app.state
    from_project = await run_in_threadpool(name_today, state.settings, state.db, str(form.get("from_project", "")))
    try:
        report = await run_in_threadpool(move_back_selection, state.settings, state.db, name, marks, from_project,
                                         from_rel)
    except NotFound:
        raise not_found() from None
    except UserError as exc:
        return await _refused(request, name, rel, _status(exc), exc)
    except OSError as exc:
        return await _refused(request, name, rel, 500, file_system_error(exc))
    finally:
        state.overview.forget(name)
        state.overview.forget(from_project)
    return back_to_gallery(name, rel, gallery_view(request, name, rel), done="move_back", count=len(report.moved),
                           **short_lists(skipped=report.skipped, missing=report.missing))


@router.post("/projects/{name}/gallery/delete", response_model=None, dependencies=[Depends(project_or_404)])
async def delete(request: Request, name: str) -> Response:
    """Selected images go into the project's trash, which the housekeeping empties after TRASH_DAYS."""
    form = await request.form()
    rel = str(form.get("path", "")).strip("/")
    names = [str(item) for item in form.getlist("names")]
    state = request.app.state
    try:
        report = await run_in_threadpool(delete_selection, state.settings, state.db, name, rel, names, state.clock())
    except NotFound:
        raise not_found() from None
    except UserError as exc:
        return await _refused(request, name, rel, _status(exc), exc)
    except OSError as exc:
        return await _refused(request, name, rel, 500, file_system_error(exc))
    finally:
        state.overview.forget(name)
    undo = report.trash_ids if len(report.trash_ids) <= UNDO_IDS else []
    notice = {"done": "delete", "count": len(report.deleted), "undo": undo,
              **short_lists(_length("undo", undo), missing=report.missing)}
    return back_to_gallery(name, rel, gallery_view(request, name, rel), **notice)


@router.post("/projects/{name}/images/delete", response_model=None, dependencies=[Depends(project_or_404)])
async def delete_image(request: Request, name: str, path: str = Form("")) -> Response:
    """One image into the project's trash, from the lightbox; the answer names its trash id for Undo."""
    folder, _, file_name = path.strip("/").rpartition("/")
    state = request.app.state
    try:
        report = await run_in_threadpool(delete_images, state.settings, state.db, name, folder, [file_name],
                                         state.clock())
    except NotFound:
        return _image_gone(request)
    except UserError as exc:
        return await _refusal(request, name, folder, _status(exc), exc)
    except OSError as exc:
        return await _refusal(request, name, folder, 500, file_system_error(exc))
    finally:
        state.overview.forget(name)
    if not report.deleted:
        return _image_gone(request)
    if wants_json(request):
        return JSONResponse({"undo": report.trash_ids})
    return back_to_gallery(name, folder, gallery_view(request, name, folder), done="delete", count=len(report.deleted),
                           undo=report.trash_ids)


def _image_gone(request: Request) -> JSONResponse:
    if wants_json(request):
        return json_error(request, 404, "error.image_gone")
    raise not_found()


async def _refusal(request: Request, name: str, folder: str, status: int, error: UserError) -> Response:
    if wants_json(request):
        return json_error(request, status, error.key, **error.params)
    return await _refused(request, name, folder, status, error)


async def _refused(request: Request, name: str, folder: str, status: int, error: UserError,
                   nothing_uploaded: bool = False) -> HTMLResponse:
    """The gallery page with the error, in the folder, filter and page the form was sent from; it reads the share."""
    view = gallery_view(request, name, folder)
    return await run_in_threadpool(gallery_response, request, name, view.get("path", folder), status, error,
                                   query=view.get("q", ""), number=view.get("page", 1),
                                   nothing_uploaded=nothing_uploaded)


@router.post("/projects/{name}/gallery/rename", response_model=None, dependencies=[Depends(project_or_404)])
async def rename(request: Request, name: str, path: str = Form(""), file_name: str = Form("", alias="name"),
                 new_name: str = Form("")) -> Response:
    rel = path.strip("/")
    state = request.app.state
    try:
        renamed = await run_in_threadpool(rename_image, state.settings, state.db, name, rel, file_name,
                                          new_name.strip())
    except NotFound:
        return _image_gone(request)
    except UserError as exc:
        return await _refusal(request, name, rel, _status(exc), exc)
    except OSError as exc:
        return await _refusal(request, name, rel, 500, file_system_error(exc))
    finally:
        state.overview.forget(name)
    if wants_json(request):
        return JSONResponse({"name": renamed, "path": f"{rel}/{renamed}" if rel else renamed})
    if renamed == file_name:
        return back_to_gallery(name, rel, gallery_view(request, name, rel))
    return back_to_gallery(name, rel, gallery_view(request, name, rel), done="rename", item=renamed)


@router.get("/gallery/targets", response_class=HTMLResponse)
def target_options(request: Request, target_project: str) -> HTMLResponse:
    """Folders of the chosen project for the move form; reloaded when the project changes."""
    settings = request.app.state.settings
    project = project_or_404(request, target_project)
    return render(request, "_target_options.html", 
                  folders=target_folders(settings, project, folder_order(request.app.state.db, settings).key))
