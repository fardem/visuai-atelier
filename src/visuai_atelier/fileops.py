"""File operations in project folders: never overwrite, compare names case-insensitively.

The NAS is also used from Windows over SMB, where `a.png` and `A.PNG` are the same file.
"""

import json
import logging
import os
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any

from .config import Settings
from .db import Database
from .errors import UserError
from .gallery import is_image_name
from .inbox import free_meta_path
from .meta import write_meta
from .projects import RESERVED_PREFIXES, InvalidName, NotFound, project_dir, resolve_inside, validate_name

NAME_ATTEMPTS = 100
logger = logging.getLogger("visuai_atelier.files")


def free_name(folder: Path, stem: str, extension: str) -> Path:
    """First of `stem.ext`, `stem-2.ext`, `stem-3.ext` … not taken in folder in any letter case."""
    taken = {entry.name.casefold() for entry in folder.iterdir()}
    candidate, number = f"{stem}.{extension}", 1
    while candidate.casefold() in taken:
        number += 1
        candidate = f"{stem}-{number}.{extension}"
    return folder / candidate


def place_without_overwrite(temp: Path, folder: Path, stem: str, extension: str) -> Path:
    """Move temp to the next free name; the name is reserved atomically, so nothing is overwritten."""
    for _ in range(NAME_ATTEMPTS):
        target = free_name(folder, stem, extension)
        try:
            with open(target, "xb"):
                pass  # reserved: fails if someone took the name since the check
        except FileExistsError:
            continue
        try:
            temp.replace(target)
        except BaseException:
            target.unlink(missing_ok=True)  # drop the empty placeholder, keep temp for the caller
            raise
        return target
    raise OSError(f"no free name for {stem}.{extension}")


# --- folders the gallery may change -----------------------------------------------------

MAX_TARGET_FOLDERS = 500


def _hidden(part: str) -> bool:
    return part.startswith(RESERVED_PREFIXES)


def _is_inbox(settings: Settings, parts: tuple[str, ...]) -> bool:
    return bool(parts) and parts[0].casefold() == settings.folder_inbox.casefold()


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
    if _is_inbox(settings, parts):  # any spelling: on SMB `inbox` is the Inbox
        raise readonly
    root = project.resolve()
    folder = resolve_inside(root, rel)
    resolved_parts = folder.relative_to(root).parts
    if any(_hidden(part) for part in resolved_parts) or not folder.is_dir():
        raise NotFound(rel)
    if _is_inbox(settings, resolved_parts):  # reached through a link
        raise readonly
    return folder


def create_folder(settings: Settings, project: Path, rel: str, name: str) -> str:
    """Create folder `name` in `rel`; returns the new folder's path relative to the project."""
    folder = managed_folder(settings, project, rel)
    try:
        validate_name(name)
    except InvalidName as exc:
        raise UserError(str(exc), "folders.error.invalid_name") from exc
    exists = UserError("a folder or file with this name exists", "error.folder_exists", name=name)
    if any(entry.name.casefold() == name.casefold() for entry in folder.iterdir()):
        raise exists
    try:
        (folder / name).mkdir()
    except FileExistsError:
        raise exists from None
    return f"{rel}/{name}" if rel else name


def target_folders(settings: Settings, project: Path) -> list[str]:
    """"" for the top level, then every visible folder depth-first, sorted per level; no Inbox."""
    found = [""]

    def walk(folder: str, rel: str) -> None:
        # scandir knows the entry type from the directory listing: no extra stat per image file
        with os.scandir(folder) as listing:
            entries = sorted(
                (entry for entry in listing if entry.is_dir(follow_symlinks=False)),
                key=lambda entry: entry.name.casefold(),
            )
        for entry in entries:
            if len(found) >= MAX_TARGET_FOLDERS:
                return
            child = f"{rel}/{entry.name}" if rel else entry.name
            if _hidden(entry.name) or (not rel and _is_inbox(settings, (entry.name,))):
                continue
            found.append(child)
            walk(entry.path, child)

    walk(str(project), "")
    return found[:MAX_TARGET_FOLDERS]


# --- move and rename images -------------------------------------------------------------


@dataclass
class MoveReport:
    moved: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)  # name taken in the target folder
    missing: list[str] = field(default_factory=list)  # gone, not an image, or not a plain name


@dataclass
class DeleteReport:
    deleted: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)  # gone, not an image, or not a plain name


@dataclass
class _Companion:
    """What the app knows about an image it generated: result row and/or meta file."""

    result_id: str | None
    meta: Path | None
    db_meta_path: str | None = None  # meta_path stored in the result row


def _is_plain_image(folder: Path, name: str) -> bool:
    if not name or "/" in name or "\\" in name or name.startswith(RESERVED_PREFIXES) or not is_image_name(name):
        return False
    path = folder / name
    return path.is_file() and not path.is_symlink()


def _meta_candidates(meta_dir: Path, stem: str) -> list[Path]:
    """Meta files named after an image stem: `stem.json` and the fallbacks `stem__….json`."""
    if not meta_dir.is_dir():
        return []
    found = [
        entry
        for entry in meta_dir.iterdir()
        if entry.is_file() and (entry.name == f"{stem}.json" or (entry.name.startswith(f"{stem}__")
                                                                   and entry.name.endswith(".json")))
    ]
    return sorted(found, key=lambda entry: (entry.name != f"{stem}.json", entry.name))


def _read_meta(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _find_companion(settings: Settings, db: Database, project_name: str, project: Path, rel: str) -> _Companion:
    """The result row (saved at rel in this project) and the meta file whose saved_path is rel.

    A meta file that cannot be read is left alone.
    """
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


def _update_result(db: Database, result_id: str, **columns: object) -> None:
    """Set columns of one result row (column names come from this module only)."""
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


def _undo(steps: list[Callable[[], object]]) -> None:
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
    source.replace(step)
    try:
        with open(target, "xb"):
            pass  # reserved: on SMB the old name is free now, so only another file blocks it
    except BaseException:
        step.replace(source)
        raise
    try:
        step.replace(target)
    except BaseException:
        target.unlink(missing_ok=True)
        step.replace(source)
        raise


def _same_name(a: Path, b: Path) -> bool:
    return a.parent == b.parent and a.name.casefold() == b.name.casefold()


def _put_back(current: Path, original: Path) -> None:
    """Move an image back after its meta file or result row could not follow. Never overwrites."""
    try:
        if _same_name(current, original):
            _rename_case_safe(current, original)
            return
        with open(original, "xb"):
            pass  # reserved: if someone took the old name meanwhile, the image stays where it is
        try:
            current.replace(original)
        except BaseException:
            original.unlink(missing_ok=True)
            raise
    except Exception:
        logger.exception("could not move %s back to %s", current, original)


def _meta_target(meta: Path, old_rel: str, new_rel: str) -> Path:
    """Where the meta file goes: same name if the image name stays, else named after the image."""
    old_stem, new_stem = PurePosixPath(old_rel).stem, PurePosixPath(new_rel).stem
    if new_stem == old_stem:
        return meta
    plain = meta.with_name(f"{new_stem}.json")
    if _same_name(plain, meta):
        return plain
    return free_meta_path(meta.parent, new_stem, meta.stem)


def _follow_within(settings: Settings, db: Database, project: Path, companion: _Companion,
                   old_rel: str, new_rel: str) -> None:
    """Same project: saved_path follows; the meta file is named after the new image name.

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
            target = _meta_target(meta, old_rel, new_rel)
            if _same_name(target, meta):
                write_meta(meta, data)
                undo.append(lambda: _write_bytes(meta, original))
                if target != meta:
                    _rename_case_safe(meta, target)
                    undo.append(lambda: _rename_case_safe(target, meta))
            else:
                write_meta(target, data)
                undo.append(lambda: target.unlink(missing_ok=True))
            meta_rel = target.relative_to(project).as_posix()
        if companion.result_id is not None:
            _update_result(db, companion.result_id, saved_path=new_rel, meta_path=meta_rel)
            undo.append(lambda: _update_result(db, companion.result_id, saved_path=old_rel,
                                               meta_path=companion.db_meta_path))
        if meta is not None and target is not None and not _same_name(target, meta):
            meta.unlink()  # last: until here the old meta file still describes the image
    except BaseException:
        _undo(undo)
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
    _update_result(db, found["id"], status="saved", saved_path=saved_rel, meta_path=meta_rel)
    undo.append(lambda: _update_result(db, found["id"], status="moved", saved_path=None,
                                       meta_path=found["meta_path"]))


def _follow_across(settings: Settings, db: Database, companion: _Companion, source_name: str, old_rel: str,
                   target_name: str, target_project: Path, new_rel: str) -> None:
    """Other project: the meta file is copied there; history and costs stay in the source project.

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
            copy_path = free_meta_path(meta_dir, PurePosixPath(new_rel).stem, meta.stem)
            write_meta(copy_path, copy)
            undo.append(lambda: copy_path.unlink(missing_ok=True))
            data.pop("saved_path", None)
            data["moved_to"] = f"{target_name}/{new_rel}"
            write_meta(meta, data)
            undo.append(lambda: _write_bytes(meta, original))
            copied = (copy, copy_path.relative_to(target_project).as_posix())
        if companion.result_id is not None:
            _update_result(db, companion.result_id, status="moved", saved_path=None)
            undo.append(lambda: _update_result(db, companion.result_id, status="saved", saved_path=old_rel))
        if copied is not None:
            _return_home(db, copied[0], target_name, new_rel, copied[1], undo)
    except BaseException:
        _undo(undo)
        raise


def move_images(settings: Settings, db: Database, project_name: str, rel: str, names: list[str],
                target_project: str, target_rel: str) -> MoveReport:
    """Move images from one gallery folder to another, also into another project. Never overwrites."""
    project = project_dir(settings, project_name).resolve()
    source = managed_folder(settings, project, rel)
    target_root = project_dir(settings, target_project).resolve()
    target = managed_folder(settings, target_root, target_rel)
    if not names:
        raise UserError("no images selected", "error.nothing_selected")
    if source == target:
        raise UserError("source and target are the same folder", "error.same_folder")
    report = MoveReport()
    taken = {entry.name.casefold() for entry in target.iterdir()}
    for name in dict.fromkeys(names):
        if not _is_plain_image(source, name):
            report.missing.append(name)
            continue
        if name.casefold() in taken:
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
            (source / name).replace(dest)
        except FileNotFoundError:
            dest.unlink(missing_ok=True)
            report.missing.append(name)
            continue
        except BaseException:
            dest.unlink(missing_ok=True)  # drop the empty placeholder
            raise
        taken.add(name.casefold())
        try:
            if target_root == project:
                _follow_within(settings, db, project, companion, old_rel, new_rel)
            else:
                _follow_across(settings, db, companion, project_name, old_rel, target_project, target_root, new_rel)
        except BaseException:
            _put_back(dest, source / name)
            raise
        report.moved.append(name)
    return report


def rename_image(settings: Settings, db: Database, project_name: str, rel: str, name: str, new_stem: str) -> str:
    """Rename an image in a gallery folder, keeping its extension; returns the new file name.

    A typed extension equal to the file's own (`F1.png` for a PNG) is ignored.
    """
    project = project_dir(settings, project_name).resolve()
    folder = managed_folder(settings, project, rel)
    if not _is_plain_image(folder, name):
        raise NotFound(name)
    extension = name.rsplit(".", 1)[1]
    if new_stem.casefold().endswith(f".{extension.casefold()}"):
        new_stem = new_stem[: -len(extension) - 1]
    new_name = f"{new_stem}.{extension}"
    try:
        validate_name(new_stem)
        validate_name(new_name)
    except InvalidName as exc:
        raise UserError(str(exc), "error.file_name") from exc
    if new_name == name:
        return name
    if any(entry.name.casefold() == new_name.casefold() and entry.name != name for entry in folder.iterdir()):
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
            source.replace(dest)
        except FileNotFoundError:
            dest.unlink(missing_ok=True)
            raise NotFound(name) from None
        except BaseException:
            dest.unlink(missing_ok=True)  # drop the empty placeholder
            raise
    try:
        _follow_within(settings, db, project, companion, old_rel, new_rel)
    except BaseException:
        _put_back(dest, source)
        raise
    return new_name


# --- delete into the trash -------------------------------------------------------------------


def _trash_follow(settings: Settings, db: Database, project: Path, companion: _Companion, day: Path,
                  trashed: Path) -> None:
    """The meta file goes into the day's trash, named after the trashed image; the result row is marked deleted.

    The meta file keeps its content, so its saved_path still says where the image belongs.
    On any failure every step done so far is undone before the error goes on.
    """
    undo: list[Callable[[], object]] = []
    try:
        meta_rel = companion.db_meta_path
        meta = companion.meta
        if meta is not None:
            meta_dir = day / settings.folder_meta
            meta_dir.mkdir(parents=True, exist_ok=True)
            moved = place_without_overwrite(meta, meta_dir, trashed.stem, "json")
            undo.append(lambda: _put_back(moved, meta))
            meta_rel = moved.relative_to(project).as_posix()
        if companion.result_id is not None:
            _update_result(db, companion.result_id, status="deleted", saved_path=None, meta_path=meta_rel)
    except BaseException:
        _undo(undo)
        raise


def delete_images(settings: Settings, db: Database, project_name: str, rel: str, names: list[str],
                  now: datetime) -> DeleteReport:
    """Move images from a gallery folder into the project's trash. Never overwrites.

    They go to `<trash>/<YYYY-MM-DD>/<folder path>/` (UTC day), so the housekeeping can remove a whole day
    after trash_days and a person on the share can see where each image belongs.
    """
    project = project_dir(settings, project_name).resolve()
    source = managed_folder(settings, project, rel)
    if not names:
        raise UserError("no images selected", "error.nothing_selected")
    day = project / settings.folder_trash / now.date().isoformat()
    folder = day / source.relative_to(project)
    report = DeleteReport()
    for name in dict.fromkeys(names):
        if not _is_plain_image(source, name):
            report.missing.append(name)
            continue
        old_rel = (source / name).relative_to(project).as_posix()
        companion = _find_companion(settings, db, project_name, project, old_rel)
        folder.mkdir(parents=True, exist_ok=True)
        stem, extension = name.rsplit(".", 1)
        try:
            trashed = place_without_overwrite(source / name, folder, stem, extension)
        except FileNotFoundError:
            report.missing.append(name)
            continue
        try:
            _trash_follow(settings, db, project, companion, day, trashed)
        except BaseException:
            _put_back(trashed, source / name)
            raise
        report.deleted.append(name)
    return report

