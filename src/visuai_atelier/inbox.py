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
from .errors import UserError
from .fileops import (check_file_name, is_inbox, move_to_reserved, put_back, rename_limit, target_folders,
                      trash_inbox_result, typed_stem, undo_steps, update_result)
from .gallery import is_video_name, natural_key
from .meta import free_meta_path, write_meta
from .moved_files import follow_file
from .project_use import project_in_use
from .projects import (
    InvalidName,
    NotFound,
    create_subfolder,
    existing_spelling,
    folder_names,
    name_key,
    own_path,
    project_dir,
    read_existing,
    read_folder,
    references_folder,
    resolve_inside,
    validate_name,
)
from .reference_roles import move_role
from .storage import file_folders

VERSION_RE = re.compile(r"(.+)_v(\d+)", re.IGNORECASE)
FOLDER_CLIPS = "Shots"  # as in projects.DEFAULT_FOLDER_TEMPLATE


class NotInInbox(ValueError):
    """The result was saved or discarded before."""


class FileGone(NotInInbox):
    """The file of the result was deleted on the share; the result counts as discarded now."""


def save_folders(settings: Settings, project: Path, top_key: Callable[[str], Any] = natural_key) -> list[str]:
    """Folders that saved images may go to: target_folders without the top level, originals and descriptions."""
    hidden = {settings.folder_original, settings.folder_meta}  # may have names without a leading _ or .
    return [rel for rel in target_folders(settings, project, top_key) if rel and rel.split("/", 1)[0] not in hidden]


def keep_folder(settings: Settings, db: Database, project: Path, extension: str) -> str:
    """The folder shown first for a result: FOLDER_CLIPS for a clip, the references folder for an image."""
    if not is_video_name(f"clip.{extension}"):
        return references_folder(db, settings, project)
    present = {folder.casefold(): folder for folder in folder_names(read_folder(project))}
    return present.get(FOLDER_CLIPS.casefold(), FOLDER_CLIPS)


def _name_and_number(filename: str) -> tuple[str, int]:
    """`boat_v2_C3.png` is number 2 of `boat`, `boat.png` is number 1."""
    stem = PurePosixPath(filename).stem
    match = VERSION_RE.match(stem)
    return (match[1], int(match[2])) if match else (stem, 1)


def last_name_key(project: str) -> str:
    """The setting with the file name saved last in the project."""
    return f"ui.last_name.{project}"


def _last_name(db: Database, project: str) -> str:
    """The file name saved last in the project, "" if nothing was saved."""
    if name := db.get_setting(last_name_key(project)):
        return name
    with db.connect() as conn:  # results do not hold when they were saved, only when they came
        row = conn.execute(
            """SELECT saved_path FROM results JOIN jobs ON jobs.id = results.job_id
               WHERE jobs.project = ? AND results.status = 'saved' ORDER BY results.created_at DESC, idx DESC LIMIT 1""",
            (project,)).fetchone()
    return PurePosixPath(row["saved_path"]).name if row else ""


def suggest_name(db: Database, project: Path, target: str, extension: str, like: str = "") -> str:
    """The name saved last in the project, or `like`, with the next free number in the folder `target`, without
    extension. "" if nothing was saved yet or no file can have such a name."""
    last = f"{typed_stem(like, extension)}.{extension}" if like else _last_name(db, project.name)
    if not last:
        return ""
    target = target.strip().strip("/")
    try:
        for part in (last, *target.split("/")):
            validate_name(part)
        folder = resolve_inside(project, existing_spelling(project, target))
    except (InvalidName, NotFound):
        return ""
    present = [_name_and_number(entry.name) for entry in read_existing(folder)
               if not entry.is_dir(follow_symlinks=False)]

    def numbered(name: str) -> str:
        taken = [number for other, number in present if name_key(other) == name_key(name)]
        return f"{name}_v{max(taken, default=0) + 1}"

    limit = rename_limit(f"x.{extension}")
    name, _ = _name_and_number(last)
    suggestion = numbered(name)
    if len(suggestion) > limit:  # shortened once for all numbers up to 999
        suggestion = numbered(name[:limit - len("_v999")].rstrip())
    return suggestion if len(suggestion) <= limit else ""


@dataclass(frozen=True)
class SaveForm:
    """What the fields for saving show before anything is typed."""

    target: str
    filename: str  # without extension
    extension: str  # of the inbox file: png, mp4, mov
    max_length: int  # of the file name without extension


def save_form(settings: Settings, db: Database, project: Path, extension: str = "png") -> SaveForm:
    target = keep_folder(settings, db, project, extension)
    return SaveForm(target, suggest_name(db, project, target, extension), extension, rename_limit(f"x.{extension}"))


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
        raise NotInInbox(f"result is already {result['status']}")
    try:
        return result, project_dir(settings, result["project"])
    except NotFound as exc:
        raise LookupError(f"project folder is missing: {result['project']}") from exc


def _discard_missing(db: Database, result_id: str) -> None:
    """The file of an inbox result is gone: the result is discarded, or NotInInbox if another request saved or
    discarded it meanwhile."""
    with db.connect() as conn:
        changed = conn.execute("UPDATE results SET status = 'discarded', inbox_path = NULL "
                               "WHERE id = ? AND status = 'inbox'", (result_id,)).rowcount
    if not changed:
        raise NotInInbox("result left the inbox meanwhile")


def file_extension(path: str) -> str:
    return PurePosixPath(path).suffix.lstrip(".").lower()


def _description(meta: Path) -> dict[str, Any] | None:
    """Content of a meta file, empty if there is none. None if it is not a JSON object: it then stays as it is."""
    if not meta.is_file():
        return {}
    try:
        data = json.loads(meta.read_text("utf-8"))
    except ValueError:
        return None
    return data if isinstance(data, dict) else None


@project_in_use()
def save_result(settings: Settings, db: Database, result_id: str, target_rel: str, filename: str) -> Path:
    """Move the inbox file to target_rel/filename (see typed_stem); meta file and role follow. Never overwrites.

    UserError names what is wrong with name or folder, FileGone discards a result without its file. On any other
    failure every step done so far is undone before the error goes on.
    """
    result, project = _inbox_result(settings, db, result_id)
    source = project / result["inbox_path"]
    if not source.is_file():
        _discard_missing(db, result_id)
        raise FileGone(f"{result['inbox_path']} is gone")
    extension = file_extension(result["inbox_path"])
    filename = check_file_name(f"{typed_stem(filename, extension)}.{extension}")
    target_rel = target_rel.strip()
    bad_folder = UserError(f"invalid target folder: {target_rel}", "folders.error.invalid_name")
    if Path(target_rel).is_absolute() or "\\" in target_rel or "\0" in target_rel:
        raise bad_folder
    target_rel = target_rel.strip("/")
    if is_inbox(settings, target_rel):  # neither the Inbox page nor the gallery would show the image
        raise UserError("the target folder is the Inbox", "inbox.error.folder")
    try:
        target_rel = existing_spelling(project, target_rel)  # the paths of roles and results tell case apart
        if not file_folders(db, settings).accepts(own_path(project, target_rel), filename):
            raise UserError("the folder does not take this kind of file", "inbox.error.folder_kind")
        create_subfolder(project, target_rel)
        folder = resolve_inside(project, target_rel)  # also catches symlinks leading out
    except (InvalidName, NotFound) as exc:
        raise bad_folder from exc
    if any(name_key(entry.name) == name_key(filename) for entry in folder.iterdir()):
        raise FileExistsError(f"{target_rel}/{filename} exists")
    dest = folder / filename
    with open(dest, "xb"):
        pass  # reserved: fails if someone took the name since the check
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
        undo.append(follow_file(db, result["project"], result["inbox_path"], saved_rel))
        if old_meta != new_meta:
            old_meta.unlink(missing_ok=True)  # last: up to here it describes the image
    except BaseException:
        undo_steps(undo)
        raise
    db.keep_setting(last_name_key(result["project"]), filename)
    return dest


@project_in_use()
def discard_result(settings: Settings, db: Database, result_id: str, now: datetime) -> int | None:
    """Move the inbox file into the project's trash; returns the trash id (None if the file was already gone).

    The original and the meta file stay. Restoring it from the trash puts the result back into the inbox.
    """
    result, _ = _inbox_result(settings, db, result_id)
    trash_id = trash_inbox_result(settings, db, result["project"], result_id, result["inbox_path"], now)
    if trash_id is None:
        _discard_missing(db, result_id)
    return trash_id
