"""SQLite storage for settings, history and the webtemp access log.

The database lives in DATA_DIR on the host's local disk, not on the NAS:
SQLite file locking over SMB/NFS is unreliable.
"""

import json
import logging
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

logger = logging.getLogger("visuai_atelier.db")

MIGRATIONS: list[str] = [
    # 1: settings, webtemp tokens and access log
    """
    CREATE TABLE settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    CREATE TABLE webtemp_tokens (
        token TEXT PRIMARY KEY,
        job_id TEXT,
        file_count INTEGER NOT NULL,
        created_at TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        deleted_at TEXT
    );
    CREATE INDEX webtemp_tokens_expires ON webtemp_tokens (expires_at) WHERE deleted_at IS NULL;
    CREATE TABLE webtemp_access (
        id INTEGER PRIMARY KEY,
        ts TEXT NOT NULL,
        ip TEXT,
        token_prefix TEXT,
        filename TEXT,
        status INTEGER NOT NULL,
        user_agent TEXT
    );
    """,
    # 2: generation history (jobs, their reAPI tasks, result files)
    """
    CREATE TABLE jobs (
        id TEXT PRIMARY KEY,
        client_token TEXT NOT NULL UNIQUE,
        project TEXT NOT NULL,
        family TEXT NOT NULL,
        variant TEXT NOT NULL,
        model_id TEXT NOT NULL,
        channel TEXT NOT NULL,
        prompt TEXT NOT NULL,
        references_json TEXT NOT NULL,
        options_json TEXT NOT NULL,
        aspect TEXT NOT NULL,
        tier TEXT NOT NULL,
        target_width INTEGER NOT NULL,
        target_height INTEGER NOT NULL,
        count INTEGER NOT NULL,
        status TEXT NOT NULL,
        estimated_credits INTEGER,
        credits INTEGER,
        error_code INTEGER,
        error_message TEXT,
        request_id TEXT,
        handover_handle TEXT,
        created_at TEXT NOT NULL,
        finished_at TEXT
    );
    CREATE INDEX jobs_status ON jobs (status);
    CREATE INDEX jobs_project ON jobs (project, created_at);
    CREATE TABLE job_tasks (
        job_id TEXT NOT NULL REFERENCES jobs (id),
        reapi_task_id TEXT NOT NULL UNIQUE,
        payload_json TEXT NOT NULL,
        status TEXT NOT NULL,
        credits INTEGER,
        error_code INTEGER,
        error_message TEXT,
        request_id TEXT
    );
    CREATE INDEX job_tasks_job ON job_tasks (job_id);
    CREATE TABLE results (
        id TEXT PRIMARY KEY,
        job_id TEXT NOT NULL REFERENCES jobs (id),
        idx INTEGER NOT NULL,
        original_path TEXT NOT NULL,
        inbox_path TEXT,
        saved_path TEXT,
        meta_path TEXT NOT NULL,
        width INTEGER NOT NULL,
        height INTEGER NOT NULL,
        status TEXT NOT NULL,
        created_at TEXT NOT NULL,
        UNIQUE (job_id, idx)
    );
    """,
    # 3: images deleted in the gallery; the files stay in <project>/<FOLDER_TRASH>/<day>/ until purged
    """
    CREATE TABLE trash (
        id INTEGER PRIMARY KEY,
        project TEXT NOT NULL,
        original_path TEXT NOT NULL,
        trash_path TEXT NOT NULL,
        meta_original TEXT,
        meta_trash TEXT,
        result_id TEXT,
        deleted_at TEXT NOT NULL
    );
    CREATE INDEX trash_project ON trash (project, deleted_at);
    """,
    # 4: app users and login sessions (only the SHA-256 of a session token is stored)
    """
    CREATE TABLE users (
        id INTEGER PRIMARY KEY,
        username TEXT NOT NULL UNIQUE COLLATE NOCASE,
        password_hash TEXT NOT NULL,
        created_at TEXT NOT NULL,
        password_changed_at TEXT NOT NULL
    );
    CREATE TABLE sessions (
        token_hash TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
        created_at TEXT NOT NULL,
        last_seen_at TEXT NOT NULL,
        expires_at TEXT NOT NULL,
        user_agent TEXT,
        ip TEXT
    );
    CREATE INDEX sessions_user ON sessions (user_id);
    CREATE INDEX sessions_expires ON sessions (expires_at);
    """,
    # 5: trash ids are never used twice, so an old "Undo" cannot restore an image deleted later
    """
    CREATE TABLE trash_new (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        project TEXT NOT NULL,
        original_path TEXT NOT NULL,
        trash_path TEXT NOT NULL,
        meta_original TEXT,
        meta_trash TEXT,
        result_id TEXT,
        deleted_at TEXT NOT NULL
    );
    INSERT INTO trash_new SELECT id, project, original_path, trash_path, meta_original, meta_trash, result_id,
        deleted_at FROM trash;
    DROP TABLE trash;
    ALTER TABLE trash_new RENAME TO trash;
    CREATE INDEX trash_project ON trash (project, deleted_at);
    """,
    # 6: two-factor sign-in; of a recovery code only its SHA-256 is stored
    """
    ALTER TABLE users ADD COLUMN totp_secret TEXT;
    ALTER TABLE users ADD COLUMN totp_pending TEXT;
    ALTER TABLE users ADD COLUMN totp_last_step INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE users ADD COLUMN totp_enabled_at TEXT;
    CREATE TABLE recovery_codes (
        id INTEGER PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
        code_hash TEXT NOT NULL
    );
    CREATE INDEX recovery_codes_user ON recovery_codes (user_id);
    """,
    # 7: the service of a job; costs in micro-USD (one reAPI credit is 1000), task ids unique per service,
    # NULL for an image that the service refused
    """
    ALTER TABLE jobs ADD COLUMN service TEXT NOT NULL DEFAULT 'reapi';
    ALTER TABLE jobs RENAME COLUMN estimated_credits TO estimated_cost;
    ALTER TABLE jobs RENAME COLUMN credits TO cost;
    UPDATE jobs SET estimated_cost = estimated_cost * 1000, cost = cost * 1000;
    CREATE TABLE job_tasks_new (
        job_id TEXT NOT NULL REFERENCES jobs (id),
        service TEXT NOT NULL,
        task_id TEXT,
        payload_json TEXT NOT NULL,
        status TEXT NOT NULL,
        cost INTEGER,
        error_code INTEGER,
        error_message TEXT,
        request_id TEXT,
        UNIQUE (service, task_id)
    );
    INSERT INTO job_tasks_new SELECT job_id, 'reapi', reapi_task_id, payload_json, status, credits * 1000,
        error_code, error_message, request_id FROM job_tasks ORDER BY rowid;
    DROP TABLE job_tasks;
    ALTER TABLE job_tasks_new RENAME TO job_tasks;
    CREATE INDEX job_tasks_job ON job_tasks (job_id);
    """,
    # 8: video jobs (kind image or video, duration in seconds) and what clips.ClipCache read from video files
    """
    ALTER TABLE jobs ADD COLUMN kind TEXT NOT NULL DEFAULT 'image';
    ALTER TABLE jobs ADD COLUMN duration INTEGER;
    CREATE TABLE clips (
        key TEXT PRIMARY KEY,
        width INTEGER NOT NULL,
        height INTEGER NOT NULL,
        duration REAL NOT NULL,
        fps REAL NOT NULL,
        codec TEXT NOT NULL,
        has_audio INTEGER NOT NULL
    );
    """,
    # 9: presets and snippets of the Generate page, the role last sent with each image, and the parts of a job's text;
    # NULL in the new columns of jobs: a job from before, whose prompt was sent as typed
    """
    CREATE TABLE presets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kind TEXT NOT NULL,
        name TEXT NOT NULL,
        project TEXT NOT NULL DEFAULT '',
        position INTEGER NOT NULL,
        values_json TEXT NOT NULL,
        service TEXT NOT NULL DEFAULT '',
        prompt_before TEXT NOT NULL DEFAULT '',
        prompt_after TEXT NOT NULL DEFAULT '',
        version INTEGER NOT NULL DEFAULT 1,
        deleted_at TEXT
    );
    CREATE TABLE snippets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        text TEXT NOT NULL,
        project TEXT NOT NULL DEFAULT '',
        position INTEGER NOT NULL,
        version INTEGER NOT NULL DEFAULT 1,
        deleted_at TEXT
    );
    CREATE TABLE reference_roles (
        project TEXT NOT NULL,
        path TEXT NOT NULL,
        role TEXT NOT NULL,
        PRIMARY KEY (project, path)
    );
    ALTER TABLE trash ADD COLUMN role TEXT;
    ALTER TABLE jobs ADD COLUMN typed_prompt TEXT;
    ALTER TABLE jobs ADD COLUMN prompt_before TEXT;
    ALTER TABLE jobs ADD COLUMN prompt_after TEXT;
    ALTER TABLE jobs ADD COLUMN roles_json TEXT;
    """,
    # 10: drafts of the Generate page, see drafts.Draft
    """
    CREATE TABLE drafts (
        user_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
        project TEXT NOT NULL,
        kind TEXT NOT NULL,
        version INTEGER NOT NULL,
        draft_json TEXT NOT NULL,
        page TEXT NOT NULL,
        pages_json TEXT NOT NULL,
        PRIMARY KEY (user_id, project, kind)
    );
    """,
    # 11: the app's own messages as keys with values, error_message keeps the words of the service; what the finished
    # images of an unknown job cost; where renamed files and projects are now, for pages opened before; FLUX 3.1 Image
    # in the presets of its predecessor
    """
    ALTER TABLE jobs ADD COLUMN message_json TEXT;
    ALTER TABLE job_tasks ADD COLUMN message_json TEXT;
    UPDATE jobs SET
        message_json = json_object('key', 'job.partly_failed', 'failed', CAST(error_message AS INTEGER),
            'total', CAST(substr(error_message, instr(error_message, ' of ') + 4) AS INTEGER)),
        error_message = NULLIF(substr(error_message, instr(error_message, ' images failed') + 16), '')
        WHERE error_message GLOB '[0-9]* of [0-9]* images failed*';
    UPDATE jobs SET message_json = json_object('key', 'job.unknown_hint', 'service',
            CASE service WHEN 'reapi' THEN 'reAPI' WHEN 'kie' THEN 'kie.ai' WHEN 'beatapi' THEN 'BeatAPI' ELSE service END)
        WHERE status = 'unknown'
            AND NOT EXISTS (SELECT 1 FROM job_tasks WHERE job_id = jobs.id AND task_id IS NOT NULL);
    UPDATE jobs SET cost = (SELECT SUM(cost) FROM job_tasks WHERE job_id = jobs.id)
        WHERE status = 'unknown' AND cost IS NULL;
    INSERT INTO job_tasks (job_id, service, payload_json, status, error_message)
        SELECT id, service, '{}', 'failed', error_message FROM jobs
        WHERE status = 'unknown' AND (error_message GLOB 'no answer from * after sending*'
                OR error_message GLOB 'error while sending*' OR error_message GLOB 'interrupted by a restart while sending*')
            AND NOT EXISTS (SELECT 1 FROM job_tasks WHERE job_id = jobs.id AND task_id IS NULL);
    UPDATE job_tasks SET message_json = json_object(
            'key', CASE WHEN error_message GLOB 'interrupted*' THEN 'job.error.interrupted' ELSE 'job.unknown_hint' END,
            'service', CASE service WHEN 'reapi' THEN 'reAPI' WHEN 'kie' THEN 'kie.ai' WHEN 'beatapi' THEN 'BeatAPI'
                ELSE service END)
        WHERE task_id IS NULL AND (error_message GLOB 'no answer from * after sending*'
            OR error_message GLOB 'error while sending*' OR error_message GLOB 'interrupted by a restart while sending*');
    -- As JobService._store_refused: only the first image without a task number may have been sent.
    UPDATE job_tasks SET message_json = json_object('key', 'job.error.interrupted_before'), error_message = NULL
        WHERE message_json IS NOT NULL AND EXISTS (SELECT 1 FROM job_tasks AS earlier
            WHERE earlier.job_id = job_tasks.job_id AND earlier.task_id IS NULL AND earlier.rowid < job_tasks.rowid);
    UPDATE job_tasks SET error_message = NULL WHERE error_message GLOB 'interrupted by a restart while sending*';
    CREATE TABLE moved_files (
        project TEXT NOT NULL,
        path TEXT NOT NULL,
        new_path TEXT NOT NULL,
        PRIMARY KEY (project, path)
    );
    CREATE TABLE project_renames (
        old_name TEXT PRIMARY KEY,
        new_name TEXT NOT NULL
    );
    UPDATE presets SET values_json = json_set(values_json, '$.model', 'flux-3.1-image')
        WHERE kind = 'image' AND json_extract(values_json, '$.model') = 'flux-3-image';
    """,
]


class Database:
    """Opens a fresh connection per use; safe to share between threads."""

    def __init__(self, path: Path) -> None:
        self.path = path

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def backup_path(self, version: int) -> Path:
        """Where migrate() keeps the copy of a database of this schema version."""
        return self.path.with_name(f"{self.path.name}.v{version}")

    def _back_up(self, conn: sqlite3.Connection, version: int) -> None:
        target = self.backup_path(version)
        partial = target.with_name(f"{target.name}.partial")
        try:
            partial.unlink(missing_ok=True)  # cut off by a power loss
            partial.touch(mode=0o600)  # the copy holds the keys of the services too
            copy = sqlite3.connect(partial)
            try:
                conn.backup(copy)  # includes what is still in the WAL file, unlike a copy of the file
            finally:
                copy.close()
            partial.replace(target)
        except BaseException:
            partial.unlink(missing_ok=True)
            raise
        logger.info("database version %s copied to %s", version, target)

    def _restrict_to_owner(self) -> None:
        """Mode 600 for the database and its copies: they hold the keys of the services in plain text.

        SQLite gives a new -wal and -shm the mode of the database.
        """
        if not self.path.exists():
            self.path.touch(mode=0o600)
        for path in self.path.parent.glob(f"{self.path.name}*"):
            try:
                if path.is_file() and path.stat().st_mode & 0o077:
                    path.chmod(0o600)
            except FileNotFoundError:
                continue  # -wal and -shm go with the last connection
            except OSError as exc:
                logger.warning("%s stays readable by others: %s", path, exc)

    def migrate(self) -> int:
        """Apply pending migrations and return the resulting schema version.

        A database with data is copied to backup_path() first; without the copy nothing is migrated. A database of a
        newer app ends this one with SystemExit.
        """
        self._restrict_to_owner()
        with self.connect() as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version > len(MIGRATIONS):
                raise SystemExit(f"{self.path} has version {version}, this app knows up to version {len(MIGRATIONS)}: start "
                                 f"the newer app again or put back the copy {self.backup_path(len(MIGRATIONS)).name}, "
                                 "see README, Updating")
            if 0 < version < len(MIGRATIONS):
                self._back_up(conn, version)
            for number, script in enumerate(MIGRATIONS[version:], start=version + 1):
                conn.executescript(f"BEGIN;\n{script}\nPRAGMA user_version = {number};\nCOMMIT;")
            return conn.execute("PRAGMA user_version").fetchone()[0]

    def get_setting(self, key: str, default: Any = None) -> Any:
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default

    def keep_setting(self, key: str, value: Any) -> None:
        """set_setting, skipped when the setting holds `value` already."""
        if self.get_setting(key) != value:
            self.set_setting(key, value)

    def set_setting(self, key: str, value: Any) -> None:
        self.set_settings({key: value})

    def set_settings(self, values: Mapping[str, Any]) -> None:
        """Store all of them, or none if one fails."""
        with self.connect() as conn:
            conn.executemany(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                [(key, json.dumps(value)) for key, value in values.items()],
            )
