"""Housekeeping: keep the access log, old token rows and the thumbnail cache small."""

import logging
from datetime import datetime, timedelta

from .clock import Clock
from .config import Settings
from .db import Database
from .gallery import prune_thumbnails

logger = logging.getLogger("visuail_atelier")


def prune_access_log(db: Database, now: datetime, days: int) -> int:
    """Delete public access log rows older than `days` days; return how many."""
    cutoff = (now - timedelta(days=days)).isoformat()
    with db.connect() as conn:
        return conn.execute("DELETE FROM webtemp_access WHERE ts < ?", (cutoff,)).rowcount


def prune_deleted_tokens(db: Database, now: datetime, days: int) -> int:
    """Delete rows of hand-over tokens whose files were removed more than `days` days ago."""
    cutoff = (now - timedelta(days=days)).isoformat()
    with db.connect() as conn:
        return conn.execute(
            "DELETE FROM webtemp_tokens WHERE deleted_at IS NOT NULL AND deleted_at < ?", (cutoff,)
        ).rowcount


def housekeeping(settings: Settings, db: Database, clock: Clock) -> dict[str, int]:
    """Run all clean-ups once; return how much each removed."""
    now = clock()
    result = {
        "access_log": prune_access_log(db, now, settings.access_log_days),
        "tokens": prune_deleted_tokens(db, now, settings.access_log_days),
        "thumbnails": prune_thumbnails(settings.data_dir, now, settings.thumb_cache_days),
    }
    if any(result.values()):
        logger.info("housekeeping removed %s", result)
    return result
