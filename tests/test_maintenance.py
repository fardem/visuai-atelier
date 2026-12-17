from datetime import timedelta

from fastapi.testclient import TestClient

from visuail_atelier.db import Database
from visuail_atelier.main import create_app
from visuail_atelier.maintenance import housekeeping, prune_access_log


def add_access(db: Database, ts: str) -> None:
    with db.connect() as conn:
        conn.execute("INSERT INTO webtemp_access (ts, ip, status) VALUES (?, '203.0.113.9', 200)", (ts,))


def add_token(db: Database, token: str, deleted_at: str | None) -> None:
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO webtemp_tokens (token, file_count, created_at, expires_at, deleted_at) VALUES (?, 1, ?, ?, ?)",
            (token, deleted_at or "2026-12-17T12:00:00+00:00", "2026-12-17T13:00:00+00:00", deleted_at),
        )


def make_db(settings) -> Database:
    db = Database(settings.data_dir / "atelier.db")
    db.migrate()
    return db


def test_prune_access_log_keeps_recent_rows(settings, clock):
    db = make_db(settings)
    add_access(db, (clock() - timedelta(days=31)).isoformat())
    add_access(db, (clock() - timedelta(days=29)).isoformat())
    assert prune_access_log(db, clock(), days=30) == 1
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM webtemp_access").fetchone()[0] == 1


def test_housekeeping_drops_old_deleted_tokens(settings, clock):
    db = make_db(settings)
    add_token(db, "old", (clock() - timedelta(days=40)).isoformat())
    add_token(db, "recent", (clock() - timedelta(days=1)).isoformat())
    add_token(db, "live", None)
    result = housekeeping(settings, db, clock)
    assert result["tokens"] == 1
    with db.connect() as conn:
        assert {row[0] for row in conn.execute("SELECT token FROM webtemp_tokens")} == {"recent", "live"}


def test_app_start_runs_housekeeping(settings, clock):
    db = make_db(settings)
    add_access(db, (clock() - timedelta(days=60)).isoformat())
    with TestClient(create_app(settings, clock)):
        pass
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM webtemp_access").fetchone()[0] == 0
