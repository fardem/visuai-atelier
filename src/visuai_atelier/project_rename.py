"""Rename a project: its folder on the share and all rows that name it."""

import json
import logging
import os
import sqlite3
import uuid

from .config import Settings
from .db import Database
from .errors import UserError
from .inbox import last_name_key
from .jobs import ACTIVE
from .project_use import all_projects_idle
from .projects import (MAX_NAME_LENGTH, NotFound, ShareMissing, check_share, list_projects, name_key, read_existing,
                       read_folder, validate_name)

logger = logging.getLogger("visuai_atelier")

PROJECT_TABLES = ("jobs", "trash", "presets", "snippets", "reference_roles", "drafts", "moved_files")
# Setting: old name, new name and name in between of a rename under way, so that _settle can end it after a crash
PENDING = "project_rename.pending"


def rename_project(settings: Settings, db: Database, old: str, new: str) -> None:
    """Folder and rows, or nothing; the caller holds app.state.service_lock, so that no job starts meanwhile.

    NotFound, InvalidName, FileExistsError for a taken name, UserError while a job runs, OSError if the share refuses.
    """
    with all_projects_idle():
        _settle(settings, db)
        if old not in list_projects(settings):
            raise NotFound(old)
        validate_name(new)
        if new == old:
            return
        # os.rename would replace an empty folder.
        if any(name_key(name) == name_key(new) and name != old for name in _names(settings)):
            raise FileExistsError(new)
        between = f"{new[:MAX_NAME_LENGTH - 9]}-{uuid.uuid4().hex[:8]}"
        db.set_setting(PENDING, [old, new, between])
        try:
            _rename(settings, db, old, new, between)
        except BaseException:
            _settle_quietly(settings, db)
            raise


def finish_rename(settings: Settings, db: Database) -> bool:
    """End a rename that a crash cut off; False if that is left to the next call, as while the share is missing."""
    if db.get_setting(PENDING) is None:
        return True
    _settle_quietly(settings, db)
    return db.get_setting(PENDING) is None


def renamed_to(settings: Settings, db: Database, name: str) -> str | None:
    """The project of today that had this name; None if there is none or `name` is a project itself.

    The share is only read if a project had this name.
    """
    with db.connect() as conn:
        found = conn.execute("SELECT new_name FROM project_renames WHERE old_name = ?", (name,)).fetchone()
    if found is None:
        return None
    projects = list_projects(settings)
    return found["new_name"] if name not in projects and found["new_name"] in projects else None


def former_names(settings: Settings, db: Database, name: str) -> list[str]:
    """The names that renamed_to leads to the project `name`; the share is only read if there are any."""
    with db.connect() as conn:
        rows = conn.execute("SELECT old_name FROM project_renames WHERE new_name = ? ORDER BY old_name", (name,))
        names = [row["old_name"] for row in rows]
    projects = list_projects(settings) if names else []
    return [old for old in names if old not in projects]


def reuse_name(db: Database, name: str) -> None:
    """`name` belongs to a new project: it no longer leads to the one that had it before."""
    with db.connect() as conn:
        conn.execute("DELETE FROM project_renames WHERE old_name = ?", (name,))


def _rename(settings: Settings, db: Database, old: str, new: str, between: str) -> None:
    moved = False
    try:
        with db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            _refuse_running(conn, old)
            _rename_rows(conn, old, new)
            _rename_folder(settings, old, new, between)  # last: up to here the database takes everything back
            moved = True
    except BaseException:
        if moved:  # the commit failed
            try:
                _rename_folder(settings, new, old, between)
            except OSError:
                logger.exception("could not rename %s back to %s", new, old)
        raise


def _refuse_running(conn: sqlite3.Connection, project: str) -> None:
    rows = conn.execute(f"SELECT DISTINCT project FROM jobs WHERE status IN ({','.join('?' * len(ACTIVE))})", ACTIVE)
    if name_key(project) in {name_key(row["project"]) for row in rows}:
        raise UserError("a job is running in the project", "projects.error.running")


def _rename_rows(conn: sqlite3.Connection, old: str, new: str) -> None:
    """Rows of a former project named `new` stay unless one of `old` has the same key."""
    for table in PROJECT_TABLES:
        conn.execute(f"UPDATE OR REPLACE {table} SET project = ? WHERE project = ?", (new, old))
    conn.execute("UPDATE settings SET value = ? WHERE key = 'ui.current_project' AND value = ?",
                 (json.dumps(new), json.dumps(old)))
    conn.execute("UPDATE OR REPLACE settings SET key = ? WHERE key = ?", (last_name_key(new), last_name_key(old)))
    conn.execute("DELETE FROM project_renames WHERE old_name = ?", (new,))
    conn.execute("UPDATE project_renames SET new_name = ? WHERE new_name = ?", (new, old))
    conn.execute("INSERT OR REPLACE INTO project_renames (old_name, new_name) VALUES (?, ?)", (old, new))
    conn.execute("DELETE FROM settings WHERE key = ?", (PENDING,))


def _names(settings: Settings) -> set[str]:
    return {entry.name for entry in read_folder(settings.base_dir)}


def _move(settings: Settings, source: str, target: str) -> None:
    try:
        os.rename(settings.base_dir / source, settings.base_dir / target)
    except OSError:
        names = _names(settings)  # a share can report an error for a rename it did
        if source in names or target not in names:
            raise


def _rename_folder(settings: Settings, old: str, new: str, between: str) -> None:
    """In two steps if only the letter case changes: on a share without case Linux skips that rename without an
    error."""
    if name_key(old) != name_key(new):
        _move(settings, old, new)
        return
    _move(settings, old, between)
    try:
        _move(settings, between, new)
    except OSError:
        _move(settings, between, old)
        raise


def _folder_now(settings: Settings, db: Database, old: str, new: str, between: str) -> str:
    """The name that the folder of `old` has now, `old` if it is gone; its originals tell it from a new project."""
    projects = list_projects(settings)
    if not projects:  # check_share knows an empty mount point only by the marker file
        raise ShareMissing(f"{settings.base_dir} holds no project: is the NAS share mounted?")

    def names_in(project: str, folder: str = "") -> set[str]:
        return {entry.name for entry in read_existing(settings.base_dir / project / folder)}

    with db.connect() as conn:
        rows = conn.execute("SELECT original_path FROM results JOIN jobs ON jobs.id = job_id WHERE project = ?", (old,))
        originals = {path.rpartition("/")[2] for (path,) in rows}
    noted = [name for name in (old, between, new) if name in projects]
    if originals:
        for name in dict.fromkeys(noted + projects):  # also under a name given on the share since then
            if originals & names_in(name, settings.folder_original):
                return name
    return next((name for name in noted if settings.folder_meta in names_in(name)), noted[0] if noted else old)


def _settle(settings: Settings, db: Database) -> None:
    """End the rename noted in PENDING: the rows follow the folder to the name it has now."""
    pending = db.get_setting(PENDING)
    if pending is None:
        return
    check_share(settings)
    old, now = pending[0], _folder_now(settings, db, *pending)
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if now != old:
            _rename_rows(conn, old, now)
        conn.execute("DELETE FROM settings WHERE key = ?", (PENDING,))


def _settle_quietly(settings: Settings, db: Database) -> None:
    try:
        with all_projects_idle():
            _settle(settings, db)
    except (OSError, sqlite3.Error) as exc:
        logger.warning("a rename of a project is not finished yet: %s", exc)
