"""Housekeeping: trim the access log, token rows, thumbnails, deleted presets and snippets and login sessions, and empty
the trash; once a day also remove leftover uploads."""

import logging
import os
import re
import shutil
from datetime import date, datetime, timedelta
from functools import cache

from .clock import Clock
from .config import Settings
from .db import Database
from .fileops import purge_trash_rows, target_folders
from .gallery import prune_thumbnails
from .presets import purge_deleted
from .project_rename import finish_rename
from .projects import NotFound, check_share, list_projects, project_dir, read_existing
from .users import UserStore

logger = logging.getLogger("visuai_atelier")
DAY_FOLDER = re.compile(r"\d{4}-\d{2}-\d{2}")
ACCESS_LOG_ROWS = 10_000
# Temp files of web/uploads.py stage_uploads and frames.py save_frame; imaging.py save_png adds a dot and a .partial.
PARTIAL = re.compile(r"\.+(upload|frame)-[0-9a-f]+(\.partial)+")
PARTIAL_AGE = timedelta(days=1)


def prune_access_log(db: Database, now: datetime, days: int, rows: int = ACCESS_LOG_ROWS) -> int:
    """Delete public access log rows older than `days` days and all but the newest `rows`; return how many."""
    cutoff = (now - timedelta(days=days)).isoformat()
    with db.connect() as conn:
        old = conn.execute("DELETE FROM webtemp_access WHERE ts < ?", (cutoff,)).rowcount
        return old + conn.execute("DELETE FROM webtemp_access WHERE id <= (SELECT id FROM webtemp_access "
                                  "ORDER BY id DESC LIMIT 1 OFFSET ?)", (rows,)).rowcount


def prune_deleted_tokens(db: Database, now: datetime, days: int) -> int:
    """Delete rows of hand-over tokens whose files were removed more than `days` days ago."""
    cutoff = (now - timedelta(days=days)).isoformat()
    with db.connect() as conn:
        return conn.execute(
            "DELETE FROM webtemp_tokens WHERE deleted_at IS NOT NULL AND deleted_at < ?", (cutoff,)
        ).rowcount


def purge_trash(settings: Settings, db: Database, now: datetime) -> int:
    """Empty the trash: listed images older than trash_days, then day folders (YYYY-MM-DD) from before then in
    every project, which also catches files missing from the list. Returns images plus folders removed.

    Only such folders directly in the trash go; other names stay, and links are never followed. ShareMissing before
    anything is removed.
    """
    check_share(settings)  # on an empty mount point no project is found, and the rows of all images would go
    removed = purge_trash_rows(settings, db, now)
    cutoff = (now - timedelta(days=settings.trash_days)).date()
    for name in list_projects(settings):
        trash = settings.base_dir / name / settings.folder_trash
        if trash.is_symlink() or not trash.is_dir():
            continue
        for entry in trash.iterdir():
            if entry.is_symlink() or not entry.is_dir() or not DAY_FOLDER.fullmatch(entry.name):
                continue
            try:
                day = date.fromisoformat(entry.name)
            except ValueError:
                continue
            if day >= cutoff:
                continue
            try:
                shutil.rmtree(entry)
            except OSError as exc:
                logger.warning("could not empty trash folder %s: %s", entry, exc)
                continue
            removed += 1
    return removed


def prune_partials(settings: Settings, now: datetime) -> int:
    """Delete the temp files of uploads and saved frames that broke off, once older than PARTIAL_AGE, in all visible
    folders of every project; return how many."""
    before = (now - PARTIAL_AGE).timestamp()
    removed = 0
    for name in list_projects(settings):
        read = cache(read_existing)  # one listing per folder for the walk and the search
        try:
            project = project_dir(settings, name).resolve()
            for rel in target_folders(settings, project, read=read):
                for entry in read(str(project / rel)):
                    if (PARTIAL.fullmatch(entry.name) and entry.is_file(follow_symlinks=False)
                            and entry.stat(follow_symlinks=False).st_mtime < before):
                        os.unlink(entry.path)
                        removed += 1
        except (NotFound, OSError) as exc:
            logger.warning("could not remove leftover uploads in %s: %s", name, exc)
    if removed:
        logger.info("removed %s leftover uploads", removed)
    return removed


def housekeeping(settings: Settings, db: Database, clock: Clock) -> dict[str, int]:
    """Run all clean-ups once; return how much each removed."""
    now = clock()
    trash = 0
    try:
        # During an unfinished rename it would drop rows of the former name and leave their originals.
        if finish_rename(settings, db):
            trash = purge_trash(settings, db, now)
    except OSError as exc:
        logger.warning("could not empty the trash: %s", exc)
    result = {
        "access_log": prune_access_log(db, now, settings.access_log_days),
        "tokens": prune_deleted_tokens(db, now, settings.access_log_days),
        "thumbnails": prune_thumbnails(settings.data_dir, now, settings.thumb_cache_days),
        "trash": trash,
        "entries": purge_deleted(db, now),
        "sessions": UserStore(db, clock).purge_expired_sessions(now),
    }
    if any(result.values()):
        logger.info("housekeeping removed %s", result)
    return result
