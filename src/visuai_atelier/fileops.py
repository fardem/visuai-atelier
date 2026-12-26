"""File operations in project folders: never overwrite, compare names by projects.name_key.

The NAS is also used from Windows over SMB, where `a.png` and `A.PNG` are the same file.
"""

import json
import logging
import os
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path, PurePath, PurePosixPath
from typing import Any

from .config import Settings
from .db import Database
from .errors import UserError
from .gallery import IMAGE_EXTS, VIDEO_EXTS, is_media_name, natural_key, split_name
from .meta import free_meta_path, meta_names, write_meta, write_new_meta
from .moved_files import follow_file, forget_path
from .project_use import ProjectRenamed, changes_project, project_in_use, refuse_former_name
from .projects import (MAX_NAME_LENGTH, RESERVED_PREFIXES, InvalidName, NotFound, is_hidden_file, name_key,
                       project_dir, read_existing, resolve_inside, validate_name)
from .reference_roles import move_role, set_role
from .storage import FileFolders, file_folders

NAME_ATTEMPTS = 100
logger = logging.getLogger("visuai_atelier.files")


def free_name(folder: Path, stem: str, extension: str) -> Path:
    """First of `stem.ext`, `stem-2.ext`, `stem-3.ext` … not taken in folder in any spelling; no dot without `ext`."""
    ending = f".{extension}" if extension else ""
    taken = {name_key(entry.name) for entry in folder.iterdir()}
    candidate, number = f"{stem}{ending}", 1
    while name_key(candidate) in taken:
        number += 1
        candidate = f"{stem}-{number}{ending}"
    return folder / candidate


def _is_there(path: Path) -> bool:
    """Whether the file exists. Opening asks the share; stat may answer from its cache."""
    try:
        with open(path, "rb"):
            return True
    except FileNotFoundError:
        return False
    except PermissionError:
        return True


def move_to_reserved(source: Path, target: Path) -> None:
    """Move source onto the empty file that reserves target's name; the empty file goes if the move fails.

    A share can report an error for a rename it did. The target is therefore removed only if it is empty and source is
    still there or, by the error, was gone before.
    """
    try:
        source.replace(target)
    except OSError as error:
        try:
            with open(target, "rb") as file:
                filled = bool(file.read(1))
            moved = not _is_there(source) and (filled or not isinstance(error, FileNotFoundError))
            if not moved and not filled:
                target.unlink()
        except OSError:
            logger.exception("could not check or remove %s", target)
            moved = False
        if not moved:
            raise


@project_in_use()
def place_without_overwrite(temp: Path, folder: Path, stem: str, extension: str) -> Path:
    """Move temp to the next free name; the name is reserved atomically, so nothing is overwritten."""
    for _ in range(NAME_ATTEMPTS):
        target = free_name(folder, stem, extension)
        try:
            with open(target, "xb"):
                pass  # reserved: fails if someone took the name since the check
        except FileExistsError:
            continue
        move_to_reserved(temp, target)
        return target
    raise OSError(f"no free name for {stem}.{extension}")


# --- folders the gallery may change -----------------------------------------------------

MAX_TARGET_FOLDERS = 500


def _hidden(part: str) -> bool:
    return part.startswith(RESERVED_PREFIXES)


def is_inbox(settings: Settings, rel: str) -> bool:
    """Whether the project-relative path is the Inbox or lies in it; any letter case, as on SMB."""
    return rel.split("/", 1)[0].casefold() == settings.folder_inbox.casefold()


def managed_folder(settings: Settings, project: Path, rel: str) -> Path:
    """Resolved folder `rel` in project ("" is the top level) that the gallery may change.

    NotFound if it is missing, outside the project or hidden; UserError if it is the Inbox.
    """
    if "\\" in rel or Path(rel).is_absolute():
        raise NotFound(rel)
    parts = tuple(rel.split("/")) if rel else ()
    if any(not part or _hidden(part) for part in parts):
        raise NotFound(rel)
    readonly = UserError("the Inbox is changed on the Inbox page", "error.folder_readonly")
    if is_inbox(settings, rel):
        raise readonly
    root = project.resolve()
    folder = resolve_inside(root, rel)
    resolved_parts = folder.relative_to(root).parts
    if any(_hidden(part) for part in resolved_parts) or not folder.is_dir():
        raise NotFound(rel)
    if is_inbox(settings, "/".join(resolved_parts)):  # reached through a link
        raise readonly
    return folder


@project_in_use()
def create_folder(settings: Settings, project: Path, rel: str, name: str) -> str:
    """Create folder `name` in `rel`; returns the new folder's path relative to the project."""
    folder = managed_folder(settings, project, rel)
    try:
        validate_name(name)
    except InvalidName as exc:
        raise UserError(str(exc), "folders.error.invalid_name") from exc
    exists = UserError("a folder or file with this name exists", "error.folder_exists", name=name)
    if any(name_key(entry.name) == name_key(name) for entry in folder.iterdir()):
        raise exists
    try:
        (folder / name).mkdir()
    except FileExistsError:
        raise exists from None
    return f"{rel}/{name}" if rel else name


def target_folders(settings: Settings, project: Path, top_key: Callable[[str], Any] = natural_key,
                   read: Callable[[str], list[os.DirEntry[str]]] = read_existing) -> list[str]:
    """"" for the top level, then every visible folder depth-first in the order of folder_tree; no Inbox."""
    found = [""]

    def walk(folder: str, rel: str) -> None:
        entries = sorted(
            (entry for entry in read(folder) if entry.is_dir(follow_symlinks=False)),
            key=lambda entry: (natural_key if rel else top_key)(entry.name),
        )
        for entry in entries:
            if len(found) >= MAX_TARGET_FOLDERS:
                return
            child = f"{rel}/{entry.name}" if rel else entry.name
            if _hidden(entry.name) or (not rel and is_inbox(settings, entry.name)):
                continue
            found.append(child)
            walk(entry.path, child)

    walk(str(project.resolve()), "")
    return found[:MAX_TARGET_FOLDERS]


# --- move and rename files -------------------------------------------------------------


@dataclass
class MoveReport:
    moved: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)  # name taken in the target folder
    refused: list[str] = field(default_factory=list)  # a kind of file the target folder does not take
    missing: list[str] = field(default_factory=list)  # gone, not shown there, or not a plain name


@dataclass(frozen=True)
class TrashItem:
    id: int
    name: str  # the name it had in the gallery
    folder: str  # where it was, relative to the project ("" = top level)
    trash_path: str  # its place in the trash, relative to the project
    deleted_at: datetime
    days_left: int


@dataclass
class DeleteReport:
    deleted: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)  # gone, not shown there, or not a plain name
    trash_ids: list[int] = field(default_factory=list)  # rows of the trash list, one per deleted file


@dataclass
class _Companion:
    """What the app knows about an image it generated: result row and/or meta file."""

    result_id: str | None
    meta: Path | None
    db_meta_path: str | None = None  # meta_path stored in the result row


def _is_shown_file(files: FileFolders, project: Path, folder: Path, name: str) -> bool:
    """Whether the gallery lists a file `name` in the folder; False for a path, a hidden file and a link."""
    if not name or "/" in name or "\\" in name or is_hidden_file(name):
        return False
    if not files.shows(folder.relative_to(project).as_posix(), name):
        return False
    path = folder / name
    return path.is_file() and not path.is_symlink()


def _meta_candidates(meta_dir: Path, stem: str) -> list[Path]:
    """Meta files named after an image stem in any letter case: `stem.json` and the fallbacks `stem__….json`."""
    key = name_key(stem)
    found = [
        entry.name
        for entry in read_existing(meta_dir)
        if (name_key(entry.name) == f"{key}.json"
            or (name_key(entry.name).startswith(f"{key}__") and entry.name.endswith(".json")))
        and entry.is_file()
    ]
    return [meta_dir / name for name in sorted(found, key=lambda name: (name != f"{stem}.json", name))]


def _read_meta(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _find_companion(settings: Settings, db: Database, project_name: str, project: Path, rel: str) -> _Companion:
    """The result row (saved at rel in this project) and the meta file whose saved_path is rel; only images and clips
    have them.

    A meta file that cannot be read is left alone.
    """
    if not is_media_name(rel):
        return _Companion(None, None)
    with db.connect() as conn:
        found = conn.execute(
            """SELECT results.id, results.meta_path FROM results JOIN jobs ON jobs.id = results.job_id
               WHERE results.status = 'saved' AND results.saved_path = ? AND jobs.project = ?""",
            (rel, project_name),
        ).fetchone()
    if found is not None:
        meta = project / found["meta_path"]
        readable = meta.is_file() and _read_meta(meta) is not None
        return _Companion(found["id"], meta if readable else None, found["meta_path"])
    meta_dir = project / settings.folder_meta
    for candidate in _meta_candidates(meta_dir, PurePosixPath(rel).stem):
        data = _read_meta(candidate)
        if data is not None and data.get("saved_path") == rel:
            return _Companion(None, candidate)
    return _Companion(None, None)


@dataclass(frozen=True)
class ImageRecord:
    result_id: str | None
    result_status: str | None
    meta: dict[str, Any] | None


def image_record(settings: Settings, db: Database, project_name: str, project: Path, rel: str) -> ImageRecord:
    """Result row and description of a generated image, in the inbox or saved. All None for other images."""
    companion = _find_companion(settings, db, project_name, project, rel)
    if companion.result_id is not None:
        meta = _read_meta(companion.meta) if companion.meta is not None else None
        return ImageRecord(companion.result_id, "saved", meta)
    if companion.meta is not None:
        return ImageRecord(None, None, _read_meta(companion.meta))
    with db.connect() as conn:
        found = conn.execute(
            """SELECT results.id, results.status, results.meta_path FROM results
               JOIN jobs ON jobs.id = results.job_id
               WHERE results.status = 'inbox' AND results.inbox_path = ? AND jobs.project = ?""",
            (rel, project_name),
        ).fetchone()
    if found is None:
        return ImageRecord(None, None, None)
    return ImageRecord(found["id"], found["status"], _read_meta(project / found["meta_path"]))


def update_result(db: Database, result_id: str, **columns: object) -> None:
    """Set columns of one result row (column names come from the code only)."""
    assignments = ", ".join(f"{column} = ?" for column in columns)
    with db.connect() as conn:
        conn.execute(f"UPDATE results SET {assignments} WHERE id = ?", (*columns.values(), result_id))


def _write_bytes(path: Path, content: bytes) -> None:
    """Put a file's earlier content back, atomically like write_meta."""
    partial = path.with_name(f".{path.name}.partial")
    try:
        partial.write_bytes(content)
        partial.replace(path)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise


def undo_steps(steps: list[Callable[[], object]]) -> None:
    """Run undo steps newest first; a failing step is logged and does not stop the others."""
    for step in reversed(steps):
        try:
            step()
        except Exception:
            logger.exception("could not undo a step of a file operation")


def _rename_case_safe(source: Path, target: Path) -> None:
    """Rename, also when only the letter case changes (needs a step on case-insensitive SMB).

    FileExistsError, with source back in place, if target is another file.
    """
    step = source.with_name(f".rename-{uuid.uuid4().hex}")
    try:
        source.replace(step)
    except OSError:
        if not _is_there(step):  # else the share did it all the same
            raise
    try:
        with open(target, "xb"):
            pass  # source sits at step, so only another file fails here
    except BaseException:
        step.replace(source)
        raise
    try:
        move_to_reserved(step, target)
    except BaseException:
        step.replace(source)
        raise


def _same_name(a: Path, b: Path) -> bool:
    return a.parent == b.parent and a.name.casefold() == b.name.casefold()


def put_back(current: Path, original: Path) -> None:
    """Move an image back after its meta file or result row could not follow. Never overwrites."""
    try:
        if _same_name(current, original):
            _rename_case_safe(current, original)
            return
        with open(original, "xb"):
            pass  # a file at the old name fails here; the image then stays where it is
        move_to_reserved(current, original)
    except Exception:
        logger.exception("could not move %s back to %s", current, original)


def _follow_within(settings: Settings, db: Database, project_name: str, project: Path, companion: _Companion,
                   old_rel: str, new_rel: str) -> None:
    """Same project: saved_path, role and references follow; the meta file is named after the new image name, but keeps
    its name if only the letter case changes.

    On any failure every step done so far is undone before the error goes on.
    """
    undo: list[Callable[[], object]] = []
    meta, meta_rel = companion.meta, companion.db_meta_path
    try:
        target = meta
        if meta is not None:
            original = meta.read_bytes()
            data = _read_meta(meta) or {}
            data["saved_path"] = new_rel
            new_stem = PurePosixPath(new_rel).stem
            if name_key(new_stem) == name_key(PurePosixPath(old_rel).stem):
                write_meta(meta, data)
                undo.append(lambda: _write_bytes(meta, original))
            else:
                target = write_new_meta(meta.parent, new_stem, meta.stem, data)
                undo.append(lambda: target.unlink(missing_ok=True))
            meta_rel = target.relative_to(project).as_posix()
        if companion.result_id is not None:
            update_result(db, companion.result_id, saved_path=new_rel, meta_path=meta_rel)
            undo.append(lambda: update_result(db, companion.result_id, saved_path=old_rel,
                                               meta_path=companion.db_meta_path))
        undo.append(move_role(db, project_name, old_rel, project_name, new_rel))
        undo.append(follow_file(db, project_name, old_rel, new_rel))
        if meta is not None and target != meta:
            meta.unlink()  # last: up to here the old meta file describes the image
    except BaseException:
        undo_steps(undo)
        raise


def _return_home(db: Database, meta_data: dict[str, Any], project_name: str, saved_rel: str, meta_rel: str,
                 undo: list[Callable[[], object]]) -> None:
    """An image back in the project where it was made is a saved result there again."""
    job_id, index = meta_data.get("job_id"), meta_data.get("result_index")
    if not isinstance(job_id, str) or not isinstance(index, int):
        return
    with db.connect() as conn:
        found = conn.execute(
            """SELECT results.id, results.meta_path FROM results JOIN jobs ON jobs.id = results.job_id
               WHERE results.job_id = ? AND results.idx = ? AND results.status = 'moved' AND jobs.project = ?""",
            (job_id, index, project_name),
        ).fetchone()
    if found is None:
        return
    update_result(db, found["id"], status="saved", saved_path=saved_rel, meta_path=meta_rel)
    undo.append(lambda: update_result(db, found["id"], status="moved", saved_path=None,
                                       meta_path=found["meta_path"]))


def _follow_across(settings: Settings, db: Database, companion: _Companion, source_name: str, old_rel: str,
                   target_name: str, target_project: Path, new_rel: str) -> None:
    """Other project: the meta file is copied there, the role goes along; history and costs stay in the source project.

    On any failure every step done so far is undone before the error goes on.
    """
    undo: list[Callable[[], object]] = []
    meta = companion.meta
    try:
        copied: tuple[dict[str, Any], str] | None = None
        if meta is not None:
            original = meta.read_bytes()
            data = _read_meta(meta) or {}
            copy = {key: value for key, value in data.items() if key != "moved_to"}
            copy["saved_path"] = new_rel
            copy["moved_from"] = f"{source_name}/{old_rel}"
            meta_dir = target_project / settings.folder_meta
            meta_dir.mkdir(exist_ok=True)
            copy_path = write_new_meta(meta_dir, PurePosixPath(new_rel).stem, meta.stem, copy)
            undo.append(lambda: copy_path.unlink(missing_ok=True))
            data.pop("saved_path", None)
            data["moved_to"] = f"{target_name}/{new_rel}"
            write_meta(meta, data)
            undo.append(lambda: _write_bytes(meta, original))
            copied = (copy, copy_path.relative_to(target_project).as_posix())
        if companion.result_id is not None:
            update_result(db, companion.result_id, status="moved", saved_path=None)
            undo.append(lambda: update_result(db, companion.result_id, status="saved", saved_path=old_rel))
        undo.append(move_role(db, source_name, old_rel, target_name, new_rel))
        if copied is not None:
            _return_home(db, copied[0], target_name, new_rel, copied[1], undo)
        with db.connect() as conn:
            forget_path(conn, source_name, old_rel)  # last: nothing undoes it
    except BaseException:
        undo_steps(undo)
        raise


@changes_project
def move_images(settings: Settings, db: Database, project_name: str, rel: str, names: list[str],
                target_project: str, target_rel: str, any_kind: bool = False) -> MoveReport:
    """Move files from one gallery folder to another, also into another project. Never overwrites.

    `any_kind` also moves a kind of file that the target folder does not take.
    """
    refuse_former_name(settings, db, target_project)
    project = project_dir(settings, project_name).resolve()
    source = managed_folder(settings, project, rel)
    target_root = project_dir(settings, target_project).resolve()
    target = managed_folder(settings, target_root, target_rel)
    if not names:
        raise UserError("no images selected", "error.nothing_selected")
    if source == target:
        raise UserError("source and target are the same folder", "error.same_folder")
    report = MoveReport()
    files = file_folders(db, settings)
    own_rel = target.relative_to(target_root).as_posix()
    taken = {name_key(entry.name) for entry in target.iterdir()}
    for name in dict.fromkeys(names):
        if not _is_shown_file(files, project, source, name):
            report.missing.append(name)
            continue
        if not any_kind and not files.accepts(own_rel, name):
            report.refused.append(name)
            continue
        if name_key(name) in taken:
            report.skipped.append(name)
            continue
        dest = target / name
        old_rel = (source / name).relative_to(project).as_posix()
        new_rel = dest.relative_to(target_root).as_posix()
        companion = _find_companion(settings, db, project_name, project, old_rel)
        try:
            with open(dest, "xb"):
                pass  # reserved: fails if someone took the name since the check
        except FileExistsError:
            report.skipped.append(name)
            continue
        try:
            move_to_reserved(source / name, dest)
        except FileNotFoundError:
            report.missing.append(name)
            continue
        taken.add(name_key(name))
        try:
            if target_root == project:
                _follow_within(settings, db, project_name, project, companion, old_rel, new_rel)
            else:
                _follow_across(settings, db, companion, project_name, old_rel, target_project, target_root, new_rel)
        except BaseException:
            put_back(dest, source / name)
            raise
        report.moved.append(name)
    return report


def rename_limit(name: str) -> int:
    """Characters left for the new name of `name`, whose extension stays."""
    extension = split_name(name)[1]
    return MAX_NAME_LENGTH - len(f".{extension}" if extension else "")


def typed_stem(typed: str, extension: str) -> str:
    """A typed file name without the extension `extension` or that of any image or clip: the file keeps its own."""
    typed = typed.strip()
    stem, dot, ending = typed.rpartition(".")
    known = ending.casefold() == extension.casefold() or f".{ending.lower()}" in IMAGE_EXTS | VIDEO_EXTS
    return stem if dot and known else typed


def check_file_name(name: str) -> str:
    """Return name if a file can have it and the app shows it, else UserError with the reason."""
    if len(name) > MAX_NAME_LENGTH:
        raise UserError("name too long", "error.file_name_length", max=rename_limit(name))
    try:
        validate_name(split_name(name)[0])
        validate_name(name)
    except InvalidName as exc:
        raise UserError(str(exc), "error.file_name") from exc
    if is_hidden_file(name):
        raise UserError("a system file of Windows has this name", "error.file_name")
    return name


@changes_project
def rename_image(settings: Settings, db: Database, project_name: str, rel: str, name: str, new_stem: str) -> str:
    """Rename a file in a gallery folder, keeping its extension (see typed_stem); returns the new file name."""
    project = project_dir(settings, project_name).resolve()
    folder = managed_folder(settings, project, rel)
    if not _is_shown_file(file_folders(db, settings), project, folder, name):
        raise NotFound(name)
    stem, extension = split_name(name)
    new_name = typed_stem(new_stem, extension) + name[len(stem):]
    if new_stem == stem or new_name == name:  # typed_stem would shorten the stem of a.jpg.png
        return name
    check_file_name(new_name)
    if any(name_key(entry.name) == name_key(new_name) and entry.name != name for entry in folder.iterdir()):
        raise UserError("a file with this name exists", "error.name_exists", name=new_name)
    source, dest = folder / name, folder / new_name
    old_rel = source.relative_to(project).as_posix()
    new_rel = dest.relative_to(project).as_posix()
    companion = _find_companion(settings, db, project_name, project, old_rel)
    if _same_name(source, dest):
        try:
            _rename_case_safe(source, dest)
        except FileExistsError:
            raise UserError("a file with this name exists", "error.name_exists", name=new_name) from None
    else:
        try:
            with open(dest, "xb"):
                pass  # reserved: fails if someone took the name since the check
        except FileExistsError:
            raise UserError("a file with this name exists", "error.name_exists", name=new_name) from None
        try:
            move_to_reserved(source, dest)
        except FileNotFoundError:
            raise NotFound(name) from None
    try:
        _follow_within(settings, db, project_name, project, companion, old_rel, new_rel)
    except BaseException:
        put_back(dest, source)
        raise
    return new_name


# --- delete into the trash -------------------------------------------------------------------


def _trash_folder(day: Path, rel: PurePath) -> Path:
    """The folder `rel` below the day's trash, made if missing; a part named like a deleted file gets the next name
    that no file has."""
    folder = day
    folder.mkdir(parents=True, exist_ok=True)
    for part in rel.parts:
        candidate, number = folder / part, 1
        while True:
            try:
                candidate.mkdir(exist_ok=True)
                break
            except FileExistsError:
                number += 1
                candidate = folder / f"{part}-{number}"
        folder = candidate
    return folder


def _record_trash(db: Database, project_name: str, original_path: str, trash_path: str, meta_original: str | None,
                  meta_trash: str | None, result_id: str | None, now: datetime) -> int:
    """The role is copied: the original path keeps it for a new file of that name. Former paths of the image end, else
    they would lead to that new file."""
    with db.connect() as conn:
        forget_path(conn, project_name, original_path)
        # An image that someone took out of the trash on the share left its row; it would claim the new file.
        conn.execute("DELETE FROM trash WHERE project = ? AND trash_path = ?", (project_name, trash_path))
        cursor = conn.execute(
            """INSERT INTO trash (project, original_path, trash_path, meta_original, meta_trash, result_id, deleted_at,
                                  role)
               VALUES (?, ?, ?, ?, ?, ?, ?, (SELECT role FROM reference_roles WHERE project = ? AND path = ?))""",
            (project_name, original_path, trash_path, meta_original, meta_trash, result_id, now.isoformat(),
             project_name, original_path),
        )
        return cursor.lastrowid


def _put_meta_back(db: Database, project: Path, companion: _Companion, moved: Path) -> None:
    """Undo step: the meta file goes back to its name, or to a free one if another image took it meanwhile."""
    with meta_names:
        place = free_meta_path(companion.meta.parent, companion.meta.stem, "restored")
        moved.replace(place)
    if companion.result_id is not None and place != companion.meta:
        update_result(db, companion.result_id, meta_path=place.relative_to(project).as_posix())


def _trash_follow(settings: Settings, db: Database, project_name: str, project: Path, companion: _Companion,
                  day: Path, trashed: Path, old_rel: str, now: datetime) -> int:
    """The meta file goes into the day's trash, named after the trashed image; the result row is marked deleted;
    the trash list gets a row, whose id is returned.

    The meta file keeps its content, so its saved_path says where the image belongs.
    On any failure every step done so far is undone before the error goes on.
    """
    undo: list[Callable[[], object]] = []
    try:
        meta_rel = companion.db_meta_path
        meta = companion.meta
        meta_original = meta_trash = None
        if meta is not None:
            meta_dir = day / settings.folder_meta
            meta_dir.mkdir(parents=True, exist_ok=True)
            moved = place_without_overwrite(meta, meta_dir, trashed.stem, "json")
            undo.append(lambda: _put_meta_back(db, project, companion, moved))
            meta_original = meta.relative_to(project).as_posix()
            meta_rel = meta_trash = moved.relative_to(project).as_posix()
        if companion.result_id is not None:
            update_result(db, companion.result_id, status="deleted", saved_path=None, meta_path=meta_rel)
            undo.append(lambda: update_result(db, companion.result_id, status="saved", saved_path=old_rel,
                                               meta_path=companion.db_meta_path))
        return _record_trash(db, project_name, old_rel, trashed.relative_to(project).as_posix(), meta_original,
                             meta_trash, companion.result_id, now)
    except BaseException:
        undo_steps(undo)
        raise


@changes_project
def delete_images(settings: Settings, db: Database, project_name: str, rel: str, names: list[str],
                  now: datetime) -> DeleteReport:
    """Move files from a gallery folder into the project's trash. Never overwrites.

    They go to `<trash>/<YYYY-MM-DD>/<folder path>/` (UTC day), so the housekeeping can remove a whole day
    after trash_days and a person on the share can see where each file belongs.
    """
    project = project_dir(settings, project_name).resolve()
    source = managed_folder(settings, project, rel)
    if not names:
        raise UserError("no images selected", "error.nothing_selected")
    day = project / settings.folder_trash / now.date().isoformat()
    folder = None
    report = DeleteReport()
    files = file_folders(db, settings)
    for name in dict.fromkeys(names):
        if not _is_shown_file(files, project, source, name):
            report.missing.append(name)
            continue
        old_rel = (source / name).relative_to(project).as_posix()
        companion = _find_companion(settings, db, project_name, project, old_rel)
        folder = folder or _trash_folder(day, source.relative_to(project))
        stem, extension = split_name(name)
        try:
            trashed = place_without_overwrite(source / name, folder, stem, extension)
        except FileNotFoundError:
            report.missing.append(name)
            continue
        try:
            trash_id = _trash_follow(settings, db, project_name, project, companion, day, trashed, old_rel, now)
        except BaseException:
            put_back(trashed, source / name)
            raise
        report.deleted.append(name)
        report.trash_ids.append(trash_id)
    return report


def trash_inbox_result(settings: Settings, db: Database, project_name: str, result_id: str, inbox_rel: str,
                       now: datetime) -> int | None:
    """Move an inbox image into the trash like delete_images and mark its result discarded; returns the trash id.

    The meta file stays in the meta folder. None, and nothing changed, if the image is already gone.
    """
    project = project_dir(settings, project_name).resolve()
    rel = PurePosixPath(inbox_rel)
    source = resolve_inside(project, inbox_rel)
    folder = _trash_folder(project / settings.folder_trash / now.date().isoformat(), rel.parent)
    stem, extension = split_name(rel.name)
    try:
        trashed = place_without_overwrite(source, folder, stem, extension)
    except FileNotFoundError:
        return None
    undo: list[Callable[[], object]] = [lambda: put_back(trashed, source)]
    try:
        update_result(db, result_id, status="discarded", inbox_path=None)
        undo.append(lambda: update_result(db, result_id, status="inbox", inbox_path=inbox_rel))
        return _record_trash(db, project_name, inbox_rel, trashed.relative_to(project).as_posix(), None, None,
                             result_id, now)
    except BaseException:
        undo_steps(undo)
        raise


def _in_folder(project: Path, folder: str, rel: str | None) -> Path | None:
    """A path from the database, only if it lies in this top folder of the project (rows are never trusted blindly)."""
    if not rel:
        return None
    parts = PurePosixPath(rel).parts
    if len(parts) < 2 or parts[0] != folder or ".." in parts:
        return None
    try:
        path = resolve_inside(project, rel)
    except NotFound:
        return None
    top = (project / folder).resolve()
    return path if path.is_relative_to(top) and path != top else None


def _in_trash(settings: Settings, project: Path, rel: str | None) -> Path | None:
    return _in_folder(project, settings.folder_trash, rel)


def _original(settings: Settings, db: Database, project: Path, result_id: str | None) -> Path | None:
    """The original of a deleted or discarded result. None for a clip, whose original_path is its inbox file."""
    with db.connect() as conn:
        found = conn.execute("SELECT original_path FROM results WHERE id = ? AND status IN ('deleted', 'discarded')",
                             (result_id,)).fetchone()
    return _in_folder(project, settings.folder_original, found["original_path"]) if found else None


def _trash_row(db: Database, project_name: str, trash_id: int) -> Any:
    with db.connect() as conn:
        return conn.execute("SELECT * FROM trash WHERE id = ? AND project = ?", (trash_id, project_name)).fetchone()


def _drop_trash_row(db: Database, trash_id: int) -> None:
    with db.connect() as conn:
        conn.execute("DELETE FROM trash WHERE id = ?", (trash_id,))


def _leave_trash(db: Database, found: Any, new_rel: str) -> None:
    """The image of the trash row is at new_rel: the role it was deleted with, or none, goes there, the row goes."""
    with db.connect() as conn:
        set_role(conn, found["project"], new_rel, found["role"])
        conn.execute("DELETE FROM trash WHERE id = ?", (found["id"],))


@changes_project
def list_trash(settings: Settings, db: Database, project_name: str, now: datetime) -> list[TrashItem]:
    """Deleted images of a project, newest first. Rows whose file is gone (removed over the share) are dropped."""
    project = project_dir(settings, project_name).resolve()
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM trash WHERE project = ? ORDER BY deleted_at DESC, id DESC",
                            (project_name,)).fetchall()
    items: list[TrashItem] = []
    for found in rows:
        path = _in_trash(settings, project, found["trash_path"])
        if path is None or not path.is_file():
            _drop_trash_row(db, found["id"])
            continue
        deleted_at = datetime.fromisoformat(found["deleted_at"])
        original = PurePosixPath(found["original_path"])
        folder = original.parent.as_posix()
        items.append(TrashItem(found["id"], original.name, "" if folder == "." else folder, found["trash_path"],
                               deleted_at, max(0, settings.trash_days - (now - deleted_at).days)))
    return items


def trash_record(settings: Settings, db: Database, project_name: str, project: Path,
                 trash_rel: str) -> tuple[str, ImageRecord]:
    """Where an image in the trash list was before, with its result row and description. NotFound if not listed."""
    with db.connect() as conn:
        found = conn.execute("SELECT * FROM trash WHERE project = ? AND trash_path = ?",
                             (project_name, trash_rel)).fetchone()
        result = None if found is None or found["result_id"] is None else conn.execute(
            "SELECT status, meta_path FROM results WHERE id = ?", (found["result_id"],)).fetchone()
    if found is None:
        raise NotFound(trash_rel)
    meta = _in_trash(settings, project, found["meta_trash"])
    if meta is None and result is not None and result["meta_path"]:
        meta = project / result["meta_path"]  # a discarded inbox result keeps its meta file in the meta folder
    return found["original_path"], ImageRecord(found["result_id"], result["status"] if result else None,
                                               _read_meta(meta) if meta is not None else None)


def count_trash(db: Database, project_name: str) -> int:
    with db.connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM trash WHERE project = ?", (project_name,)).fetchone()[0]


def _restore_into_inbox(settings: Settings, db: Database, project: Path, found: Any, source: Path) -> str:
    """Put a discarded result back into the inbox folder (made again if missing); returns its path.

    Never overwrites: a taken name gets -2, -3 ... NotFound unless the result is discarded.
    """
    result_id = found["result_id"]
    with db.connect() as conn:
        result = conn.execute("SELECT status FROM results WHERE id = ?", (result_id,)).fetchone()
    if result is None or result["status"] != "discarded":
        raise NotFound(str(found["id"]))
    folder = resolve_inside(project, settings.folder_inbox)
    folder.mkdir(exist_ok=True)
    stem, extension = split_name(PurePosixPath(found["original_path"]).name)
    restored = place_without_overwrite(source, folder, stem, extension)
    new_rel = restored.relative_to(project).as_posix()
    undo: list[Callable[[], object]] = [lambda: put_back(restored, source)]
    try:
        update_result(db, result_id, status="inbox", inbox_path=new_rel, saved_path=None)
        undo.append(lambda: update_result(db, result_id, status="discarded", inbox_path=None))
        _leave_trash(db, found, new_rel)
    except BaseException:
        undo_steps(undo)
        raise
    return new_rel


@changes_project
def restore_trashed(settings: Settings, db: Database, project_name: str, trash_id: int) -> str:
    """Put a deleted file back where it was, whatever kinds the folder takes now (it is made again if missing);
    returns its path.

    Never overwrites: a taken name gets -2, -3 ... Its meta file goes back to the meta folder with
    saved_path set, and its result counts as saved again if its status is "deleted". The role it was deleted with
    goes to the new path. A discarded inbox result goes back into the inbox (_restore_into_inbox).
    On any failure every step done so far is undone before the error goes on.
    """
    project = project_dir(settings, project_name).resolve()
    found = _trash_row(db, project_name, trash_id)
    source = _in_trash(settings, project, found["trash_path"]) if found is not None else None
    if found is None or source is None:
        raise NotFound(str(trash_id))
    if not source.is_file():
        _drop_trash_row(db, trash_id)
        raise UserError("the image is no longer in the trash", "error.trash_gone")
    original = PurePosixPath(found["original_path"])
    folder_rel = "" if original.parent.as_posix() == "." else original.parent.as_posix()
    if found["result_id"] is not None and "/" not in folder_rel and is_inbox(settings, folder_rel):
        return _restore_into_inbox(settings, db, project, found, source)
    if folder_rel:
        parts = tuple(folder_rel.split("/"))
        if any(not part or _hidden(part) for part in parts) or is_inbox(settings, folder_rel):
            raise NotFound(folder_rel)  # checked before a missing folder is made again
        folder = resolve_inside(project, folder_rel)
        file = next((path for path in (folder, *folder.parents) if path.is_file()), None)
        if file is not None:
            raise UserError("a file has the name of the folder", "error.restore_blocked",
                            name=file.relative_to(project).as_posix())
        if not folder.exists():
            folder.mkdir(parents=True)
    folder = managed_folder(settings, project, folder_rel)  # the gallery's checks, also for a folder made above
    stem, extension = split_name(original.name)
    restored = place_without_overwrite(source, folder, stem, extension)
    new_rel = restored.relative_to(project).as_posix()
    undo: list[Callable[[], object]] = [lambda: put_back(restored, source)]
    try:
        meta_trash = _in_trash(settings, project, found["meta_trash"])
        data = _read_meta(meta_trash) if meta_trash is not None and meta_trash.is_file() else None
        meta_rel = None
        if data is not None:
            data["saved_path"] = new_rel
            meta_dir = project / settings.folder_meta
            meta_dir.mkdir(exist_ok=True)
            target = write_new_meta(meta_dir, restored.stem, "restored", data)
            undo.append(lambda: target.unlink(missing_ok=True))
            meta_rel = target.relative_to(project).as_posix()
        result_id = found["result_id"]
        if result_id is not None:
            with db.connect() as conn:
                result = conn.execute("SELECT status, meta_path FROM results WHERE id = ?", (result_id,)).fetchone()
            if result is not None and result["status"] == "deleted":
                update_result(db, result_id, status="saved", saved_path=new_rel,
                               meta_path=meta_rel or result["meta_path"])
                undo.append(lambda: update_result(db, result_id, status="deleted", saved_path=None,
                                                   meta_path=result["meta_path"]))
        _leave_trash(db, found, new_rel)
    except BaseException:
        undo_steps(undo)
        raise
    if meta_rel is not None and meta_trash is not None:
        meta_trash.unlink(missing_ok=True)  # last: up to here it describes the image
    return new_rel


@changes_project
def restore_several(settings: Settings, db: Database, project_name: str, trash_ids: list[int]) -> list[str]:
    """restore_trashed for each id; returns the paths. NotFound before anything moves if one id names no image in
    this project's trash.
    """
    project = project_dir(settings, project_name).resolve()
    for trash_id in trash_ids:
        found = _trash_row(db, project_name, trash_id)
        source = _in_trash(settings, project, found["trash_path"]) if found is not None else None
        if source is None or not source.is_file():
            raise NotFound(str(trash_id))
    return [restore_trashed(settings, db, project_name, trash_id) for trash_id in dict.fromkeys(trash_ids)]


@changes_project
def discard_trashed(settings: Settings, db: Database, project_name: str, trash_id: int) -> str:
    """Delete an image in the trash for good, with its meta file and its original; returns the name it had.

    The original stays if the image is not in the trash any more: someone may have taken it back on the share.
    The result stays marked deleted.
    """
    project = project_dir(settings, project_name).resolve()
    found = _trash_row(db, project_name, trash_id)
    source = _in_trash(settings, project, found["trash_path"]) if found is not None else None
    if found is None or source is None:
        raise NotFound(str(trash_id))
    original = _original(settings, db, project, found["result_id"]) if source.is_file() else None
    if original is not None:
        original.unlink(missing_ok=True)  # first: after an abort the image is still listed, and the next run ends the work
    source.unlink(missing_ok=True)
    meta = _in_trash(settings, project, found["meta_trash"])
    if meta is not None:
        meta.unlink(missing_ok=True)
    _drop_trash_row(db, trash_id)
    return PurePosixPath(found["original_path"]).name


@changes_project
def discard_several(settings: Settings, db: Database, project_name: str, trash_ids: list[int]) -> int:
    """discard_trashed for each id; returns how many were deleted. Entries that left the trash before are skipped."""
    count = 0
    for trash_id in dict.fromkeys(trash_ids):
        try:
            discard_trashed(settings, db, project_name, trash_id)
        except NotFound:
            continue
        count += 1
    return count


@project_in_use()
def purge_trash_rows(settings: Settings, db: Database, now: datetime) -> int:
    """Delete images listed in the trash for longer than trash_days, with their meta files; return how many."""
    cutoff = (now - timedelta(days=settings.trash_days)).isoformat()
    with db.connect() as conn:
        rows = conn.execute("SELECT id, project FROM trash WHERE deleted_at < ?", (cutoff,)).fetchall()
    removed = 0
    for found in rows:
        try:
            discard_trashed(settings, db, found["project"], found["id"])
        except (NotFound, InvalidName, ProjectRenamed):
            _drop_trash_row(db, found["id"])  # project or path gone: nothing on disk to remove
        except OSError as exc:
            logger.warning("could not empty trash entry %s: %s", found["id"], exc)
            continue
        removed += 1
    return removed

