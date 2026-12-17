"""SQLite storage for settings, history and the webtemp access log.

The database lives in DATA_DIR on the host's local disk, not on the NAS:
SQLite file locking over SMB/NFS is unreliable.
"""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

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

    def migrate(self) -> int:
        """Apply pending migrations and return the resulting schema version."""
        with self.connect() as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            for number, script in enumerate(MIGRATIONS[version:], start=version + 1):
                conn.executescript(f"BEGIN;\n{script}\nPRAGMA user_version = {number};\nCOMMIT;")
            return conn.execute("PRAGMA user_version").fetchone()[0]

    def get_setting(self, key: str, default: Any = None) -> Any:
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default

    def set_setting(self, key: str, value: Any) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?) "
                "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                (key, json.dumps(value)),
            )
