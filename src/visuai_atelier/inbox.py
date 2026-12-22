"""Inbox: name, save or discard new results. Saved files are never overwritten."""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Any

from .config import Settings
from .db import Database
from .fileops import is_inbox, move_to_reserved, put_back, trash_inbox_result, undo_steps, update_result
from .folders import folder_order
from .gallery import is_video_name, natural_key
from .meta import free_meta_path, write_meta
from .projects import (
    RESERVED_PREFIXES,
    InvalidName,
    NotFound,
    create_subfolder,
    existing_spelling,
    folder_names,
    project_dir,
    read_existing,
    read_folder,
    references_folder,
    resolve_inside,
    validate_name,
)
from .reference_roles import move_role

DEFAULT_NAME_PATTERN = "{id}_v{n}"
ASSET_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
APPROVED_SUFFIX = "_APPROVED"
FOLDER_DEPTH = 2
FOLDER_CLIPS = "Shots"  # as in projects.DEFAULT_FOLDER_TEMPLATE


def validate_asset_id(asset_id: str) -> str:
    """IDs from the screenplay template, e.g. F1, F1-K1, R2-A, G2, S01."""
    if not ASSET_ID_RE.fullmatch(asset_id):
        raise ValueError("asset ID: letters, digits, - and _ only, starting with a letter or digit")
    return asset_id


def suggest_name(target_dir: Path, asset_id: str, pattern: str = DEFAULT_NAME_PATTERN, extension: str = "png") -> str:
    """Next free version for asset_id in target_dir; approved files count as taken."""
    validate_asset_id(asset_id)
    if "{id}" not in pattern or "{n}" not in pattern:
        raise ValueError("name pattern needs {id} and {n}")
    parts = re.split(r"(\{id\}|\{n\})", pattern)
    body = "".join(
        re.escape(asset_id) if part == "{id}" else r"(\d+)" if part == "{n}" else re.escape(part) for part in parts
    )
    matcher = re.compile(f"^{body}(?:{APPROVED_SUFFIX})?\\.[A-Za-z0-9]+$", re.IGNORECASE)
    taken = [0]
    if target_dir.is_dir():
        for entry in target_dir.iterdir():
            match = matcher.match(entry.name)
            if match:
                taken.append(int(match.group(1)))
    return pattern.format(id=asset_id, n=max(taken) + 1) + f".{extension}"


def save_folders(settings: Settings, project: Path, top_key: Callable[[str], Any] = natural_key) -> list[str]:
    """Visible project folders (two levels deep) that saved images may go to."""
    hidden = {settings.folder_original, settings.folder_meta}
    found: list[str] = []

    def walk(folder: Path, rel: str, depth: int) -> None:
        for entry in sorted(read_existing(folder), key=lambda e: (natural_key if rel else top_key)(e.name)):
            if not entry.is_dir(follow_symlinks=False) or entry.name.startswith(RESERVED_PREFIXES):
                continue
            path = f"{rel}/{entry.name}" if rel else entry.name
            if path in hidden or is_inbox(settings, path):
                continue
            found.append(path)
            if depth < FOLDER_DEPTH:
                walk(Path(entry.path), path, depth + 1)

    walk(project, "", 1)
    return found


def keep_folder(settings: Settings, db: Database, project: Path, extension: str) -> str:
    """The folder that Keep suggests: FOLDER_CLIPS for a clip, the references folder for an image."""
    if not is_video_name(f"clip.{extension}"):
        return references_folder(db, settings, project)
    present = {folder.casefold(): folder for folder in folder_names(read_folder(project))}
    return present.get(FOLDER_CLIPS.casefold(), FOLDER_CLIPS)


def suggestion(project: Path, asset_id: str, target: str, extension: str = "png") -> str:
    """Next free file name, or "" when the ID or the folder is not usable."""
    try:
        validate_asset_id(asset_id)
        return suggest_name(resolve_inside(project, target.strip().strip("/")), asset_id, extension=extension)
    except (ValueError, NotFound):
        return ""


@dataclass(frozen=True)
class SaveForm:
    """What the Keep form shows before anything is typed."""

    asset_id: str  # the last one saved with
    target: str
    filename: str
    folders: list[str]
    extension: str  # of the inbox file: png, mp4, mov


def save_form(settings: Settings, db: Database, project: Path, extension: str = "png") -> SaveForm:
    asset_id = db.get_setting("ui.last_asset_id") or ""
    target = keep_folder(settings, db, project, extension)
    filename = suggestion(project, asset_id, target, extension) if asset_id else ""
    return SaveForm(asset_id, target, filename, save_folders(settings, project, folder_order(db, settings).key),
                    extension)


def count_inbox(db: Database, project: str) -> int:
    """Results of the project waiting in the inbox."""
    with db.connect() as conn:
        row = conn.execute(
            """SELECT COUNT(*) FROM results JOIN jobs ON jobs.id = results.job_id
               WHERE jobs.project = ? AND results.status = 'inbox'""",
            (project,),
        ).fetchone()
    return row[0]


def get_result(db: Database, result_id: str) -> dict[str, Any] | None:
    with db.connect() as conn:
        row = conn.execute(
            "SELECT results.*, jobs.project FROM results JOIN jobs ON jobs.id = results.job_id WHERE results.id = ?",
            (result_id,),
        ).fetchone()
    return dict(row) if row else None


def _inbox_result(settings: Settings, db: Database, result_id: str) -> tuple[dict[str, Any], Path]:
    result = get_result(db, result_id)
    if result is None:
        raise LookupError(f"unknown result: {result_id}")
    if result["status"] != "inbox":
        raise ValueError(f"result is already {result['status']}")
    try:
        return result, project_dir(settings, result["project"])
    except NotFound as exc:
        raise LookupError(f"project folder is missing: {result['project']}") from exc


def file_extension(path: str) -> str:
    return PurePosixPath(path).suffix.lstrip(".").lower()


def _checked_filename(filename: str, extension: str) -> str:
    filename = filename.strip()
    if not filename.lower().endswith(f".{extension}"):
        filename += f".{extension}"
    try:
        return validate_name(filename)
    except InvalidName as exc:
        raise ValueError(f"invalid file name: {exc}") from exc


def _description(meta: Path) -> dict[str, Any] | None:
    """Content of a meta file, empty if there is none. None if it is not a JSON object: it then stays as it is."""
    if not meta.is_file():
        return {}
    try:
        data = json.loads(meta.read_text("utf-8"))
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


def save_result(settings: Settings, db: Database, result_id: str, target_rel: str, filename: str) -> Path:
    """Move the inbox file to target_rel/filename; meta file and role follow. Never overwrites.

    On any failure every step done so far is undone before the error goes on.
    """
    result, project = _inbox_result(settings, db, result_id)
    filename = _checked_filename(filename, file_extension(result["inbox_path"]))
    target_rel = target_rel.strip()
    if Path(target_rel).is_absolute() or "\\" in target_rel:
        raise ValueError(f"invalid target folder: {target_rel}")
    target_rel = target_rel.strip("/")
    try:
        target_rel = existing_spelling(project, target_rel)  # the paths of roles and results tell case apart
        create_subfolder(project, target_rel)
        folder = resolve_inside(project, target_rel)  # also catches symlinks leading out
    except (InvalidName, NotFound) as exc:
        raise ValueError(f"invalid target folder: {target_rel}") from exc
    if any(entry.name.casefold() == filename.casefold() for entry in folder.iterdir()):
        raise FileExistsError(f"{target_rel}/{filename} exists")
    dest = folder / filename
    with open(dest, "xb"):
        pass  # reserved: fails if someone took the name since the check
    source = project / result["inbox_path"]
    move_to_reserved(source, dest)
    undo: list[Callable[[], object]] = [lambda: put_back(dest, source)]
    try:
        saved_rel = dest.relative_to(project.resolve()).as_posix()
        old_meta = new_meta = project / result["meta_path"]
        meta = _description(old_meta)
        if meta is not None:
            meta["saved_path"] = saved_rel
            new_meta = free_meta_path(old_meta.parent, dest.stem, old_meta.stem)
            write_meta(new_meta, meta)
            undo.append(lambda: new_meta.unlink(missing_ok=True))
        update_result(db, result_id, status="saved", saved_path=saved_rel, inbox_path=None,
                      meta_path=new_meta.relative_to(project).as_posix())
        undo.append(lambda: update_result(db, result_id, status="inbox", saved_path=None,
                                          inbox_path=result["inbox_path"], meta_path=result["meta_path"]))
        undo.append(move_role(db, result["project"], result["inbox_path"], result["project"], saved_rel))
        if old_meta != new_meta:
            old_meta.unlink(missing_ok=True)  # last: up to here it describes the image
    except BaseException:
        undo_steps(undo)
        raise
    return dest


def discard_result(settings: Settings, db: Database, result_id: str, now: datetime) -> int | None:
    """Move the inbox file into the project's trash; returns the trash id (None if the file was already gone).

    The original and the meta file stay. Restoring it from the trash puts the result back into the inbox.
    """
    result, _ = _inbox_result(settings, db, result_id)
    return trash_inbox_result(settings, db, result["project"], result_id, result["inbox_path"], now)
