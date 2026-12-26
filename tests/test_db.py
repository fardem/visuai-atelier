import json
import os
import re
import sqlite3
from pathlib import Path

import pytest

from visuai_atelier.db import MIGRATIONS, Database
from visuai_atelier.main import create_app

from .conftest import signed_in


def table_names(db: Database) -> set[str]:
    with db.connect() as conn:
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {row["name"] for row in rows}


def test_migrate_creates_tables(tmp_path):
    db = Database(tmp_path / "atelier.db")
    db.migrate()
    assert {"settings", "webtemp_tokens", "webtemp_access"} <= table_names(db)


def test_migrate_is_idempotent(tmp_path):
    db = Database(tmp_path / "atelier.db")
    db.migrate()
    assert db.migrate() == len(MIGRATIONS)
    with db.connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)


def test_setting_roundtrip(tmp_path):
    db = Database(tmp_path / "atelier.db")
    db.migrate()
    db.set_setting("ui.test", {"a": 1})
    assert db.get_setting("ui.test") == {"a": 1}
    db.set_setting("ui.test", "de")
    assert db.get_setting("ui.test") == "de"


def test_settings_are_stored_together_or_not_at_all(tmp_path):
    db = Database(tmp_path / "atelier.db")
    db.migrate()
    db.set_setting("a", 1)
    with db.connect() as conn:
        conn.execute("CREATE TRIGGER fail BEFORE INSERT ON settings WHEN NEW.key = 'b' "
                     "BEGIN SELECT RAISE(ABORT, 'disk full'); END")
    with pytest.raises(sqlite3.IntegrityError):
        db.set_settings({"a": 2, "b": 3})
    assert (db.get_setting("a"), db.get_setting("b")) == (1, None)
    db.set_settings({"a": 2, "c": 3})
    assert (db.get_setting("a"), db.get_setting("c")) == (2, 3)


def test_missing_setting_returns_default(tmp_path):
    db = Database(tmp_path / "atelier.db")
    db.migrate()
    assert db.get_setting("ui.unknown") is None
    assert db.get_setting("ui.unknown", "en") == "en"


def test_foreign_keys_enabled(tmp_path):
    db = Database(tmp_path / "atelier.db")
    with db.connect() as conn:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_app_startup_migrates(client, settings):
    db = client.app.state.db
    assert db.path == settings.data_dir / "atelier.db"
    assert "webtemp_tokens" in table_names(db)


def test_trash_ids_are_never_used_twice(tmp_path):
    db = Database(tmp_path / "atelier.db")
    db.migrate()
    row = ("Film", "Images/a.png", "_trash/2026-12-17/Images/a.png", "2026-12-17T12:00:00+00:00")
    insert = "INSERT INTO trash (project, original_path, trash_path, deleted_at) VALUES (?, ?, ?, ?)"
    with db.connect() as conn:
        first = conn.execute(insert, row).lastrowid
        conn.execute("DELETE FROM trash WHERE id = ?", (first,))
        assert conn.execute(insert, row).lastrowid == first + 1


def test_trash_rows_survive_the_switch_to_unique_ids(tmp_path):
    db = Database(tmp_path / "atelier.db")
    with db.connect() as conn:
        conn.executescript("".join(MIGRATIONS[:4]))
        conn.execute("""INSERT INTO trash (id, project, original_path, trash_path, deleted_at)
                        VALUES (7, 'Film', 'Images/a.png', '_trash/x/Images/a.png', '2026-12-17T12:00:00+00:00')""")
        conn.execute("PRAGMA user_version = 4")
    db.migrate()
    with db.connect() as conn:
        assert [tuple(row) for row in conn.execute("SELECT id, original_path FROM trash")] == [(7, "Images/a.png")]
        assert conn.execute("INSERT INTO trash (project, original_path, trash_path, deleted_at) "
                            "VALUES ('Film', 'b.png', '_trash/x/b.png', 'now')").lastrowid == 8


def test_old_jobs_become_reapi_jobs_with_costs_in_micro_dollars(tmp_path):
    db = Database(tmp_path / "atelier.db")
    with db.connect() as conn:
        conn.executescript("".join(MIGRATIONS[:6]))
        for job_id, credits in (("done", 40), ("running", None)):
            conn.execute(
                """INSERT INTO jobs (id, client_token, project, family, variant, model_id, channel, prompt,
                       references_json, options_json, aspect, tier, target_width, target_height, count, status,
                       estimated_credits, credits, created_at)
                   VALUES (?, ?, 'Film', 'gpt-image-2', '', 'gpt-image-2', 'standard', 'p', '[]', '{}', '16:9',
                       'Full HD', 1920, 1080, 1, 'processing', 42, ?, '2026-12-17T12:00:00+00:00')""",
                (job_id, job_id, credits))
            conn.execute("INSERT INTO job_tasks (job_id, reapi_task_id, payload_json, status, credits) "
                         "VALUES (?, ?, '{}', 'processing', ?)", (job_id, f"task_{job_id}", credits))
        conn.execute("PRAGMA user_version = 6")
    db.migrate()
    with db.connect() as conn:
        jobs = [tuple(row) for row in conn.execute("SELECT id, service, estimated_cost, cost FROM jobs ORDER BY id")]
        tasks = [tuple(row) for row in conn.execute("SELECT job_id, service, task_id, cost FROM job_tasks ORDER BY rowid")]
    assert jobs == [("done", "reapi", 42_000, 40_000), ("running", "reapi", 42_000, None)]
    assert tasks == [("done", "reapi", "task_done", 40_000), ("running", "reapi", "task_running", None)]


def test_jobs_and_trash_from_before_roles_keep_their_values(tmp_path):
    db = Database(tmp_path / "atelier.db")
    with db.connect() as conn:
        conn.executescript("".join(MIGRATIONS[:8]))
        conn.execute("""INSERT INTO jobs (id, client_token, project, family, variant, service, model_id, channel, prompt,
                            references_json, options_json, aspect, tier, target_width, target_height, count, status,
                            created_at)
                        VALUES ('a', 'a', 'Film', 'gpt-image-2', '', 'kie', 'gpt-image-2', 'standard', ' sunset\n',
                            '["b.png"]', '{}', '16:9', 'Full HD', 1920, 1080, 1, 'completed', 'then')""")
        conn.execute("""INSERT INTO results (id, job_id, idx, original_path, meta_path, width, height, status, created_at)
                        VALUES ('r', 'a', 0, 'o.png', 'm.json', 1920, 1080, 'inbox', 'then')""")
        conn.execute("""INSERT INTO trash (project, original_path, trash_path, deleted_at)
                        VALUES ('Film', 'a.png', '_trash/x/a.png', 'then')""")
        before = [dict(row) for table in ("jobs", "results", "trash") for row in conn.execute(f"SELECT * FROM {table}")]
        conn.execute("PRAGMA user_version = 8")
    db.migrate()
    with db.connect() as conn:
        after = [dict(row) for table in ("jobs", "results", "trash") for row in conn.execute(f"SELECT * FROM {table}")]
    unused = {"typed_prompt": None, "prompt_before": None, "prompt_after": None, "roles_json": None, "message_json": None}
    assert after == [before[0] | unused, before[1], before[2] | {"role": None}]


@pytest.mark.parametrize("table", ["presets", "snippets"])
def test_entry_ids_are_never_used_twice(tmp_path, table):
    db = Database(tmp_path / "atelier.db")
    db.migrate()
    columns, values = ("kind, name, position, values_json", "'image', 'a', 0, '{}'") if table == "presets" else (
        "name, text, position", "'a', 'b', 0")
    with db.connect() as conn:
        first = conn.execute(f"INSERT INTO {table} ({columns}) VALUES ({values})").lastrowid
        conn.execute(f"DELETE FROM {table}")
        assert conn.execute(f"INSERT INTO {table} ({columns}) VALUES ({values})").lastrowid == first + 1


def old_database(path, version: int) -> Database:
    """A database as an earlier release left it, with one setting."""
    db = Database(path)
    with db.connect() as conn:
        for script in MIGRATIONS[:version]:
            conn.executescript(script)
        conn.execute(f"PRAGMA user_version = {version}")
    db.set_setting("ui.test", "before")
    return db


def test_old_job_messages_become_keys(tmp_path):
    db = old_database(tmp_path / "atelier.db", 10)
    lost = "no answer from the service after sending: timed out"
    jobs = [("some", "reapi", "completed", "1 of 4 images failed: blocked: 2 of 3 rules"),
            ("many", "reapi", "completed", "12 of 14 images failed"),
            ("lost-reapi", "reapi", "unknown", lost), ("lost-kie", "kie", "unknown", lost),
            ("lost-beatapi", "beatapi", "unknown", lost),
            ("late", "kie", "unknown", "no final status from kie.ai after 30 minutes"),
            ("failed", "reapi", "failed", "insufficient credits"), ("fine", "reapi", "completed", None)]
    with db.connect() as conn:
        for job_id, service, status, message in jobs:
            conn.execute(
                """INSERT INTO jobs (id, client_token, project, family, variant, service, model_id, channel, prompt,
                       references_json, options_json, aspect, tier, target_width, target_height, count, status,
                       error_message, created_at)
                   VALUES (?, ?, 'Film', 'gpt-image-2', '', ?, 'gpt-image-2', 'standard', 'p', '[]', '{}', '16:9',
                       'Full HD', 1920, 1080, 4, ?, ?, 'then')""",
                (job_id, job_id, service, status, message))
        conn.executemany("INSERT INTO job_tasks (job_id, service, task_id, payload_json, status) VALUES (?, 'kie', ?, '{}', ?)",
                         [("late", "task_1", "processing"), ("lost-kie", None, "failed")])
    db.migrate()
    with db.connect() as conn:
        after = {row["id"]: (row["message_json"] and json.loads(row["message_json"]), row["error_message"])
                 for row in conn.execute("SELECT id, message_json, error_message FROM jobs")}
        assert conn.execute("SELECT COUNT(*) FROM job_tasks WHERE message_json IS NULL").fetchone()[0] == 2
    hint = {"key": "job.unknown_hint"}
    assert after == {
        "some": ({"key": "job.partly_failed", "failed": 1, "total": 4}, "blocked: 2 of 3 rules"),
        "many": ({"key": "job.partly_failed", "failed": 12, "total": 14}, None),
        "lost-reapi": (hint | {"service": "reAPI"}, lost), "lost-kie": (hint | {"service": "kie.ai"}, lost),
        "lost-beatapi": (hint | {"service": "BeatAPI"}, lost),
        "late": (None, "no final status from kie.ai after 30 minutes"),
        "failed": (None, "insufficient credits"), "fine": (None, None)}


INTERRUPTED = "interrupted by a restart while sending; check reAPI before retrying"
NO_ANSWER = "no answer from kie.ai after sending: timed out; check kie.ai before retrying"
FAILED_SENDING = "error while sending: closed; check BeatAPI before retrying"
NO_KEY = "reAPI key removed while sending; check reAPI before retrying"
# Job, service, status and message as earlier releases left them, then the messages of its images without a task number;
# None: the first image was lost, and the job has no row at all
LOST_JOBS = [("first", "kie", "unknown", NO_ANSWER, None),
             ("interrupted", "reapi", "completed", "3 of 4 images failed: " + INTERRUPTED, [INTERRUPTED] * 3),
             ("no-answer", "kie", "unknown", NO_ANSWER, [NO_ANSWER] * 2),
             ("error", "beatapi", "failed", "blocked", [FAILED_SENDING]),
             ("no-key", "reapi", "unknown", NO_KEY, [NO_KEY] * 2),
             ("refused", "reapi", "completed", "1 of 2 images failed: blocked", ["blocked"]),
             ("no-row", "kie", "unknown", "no answer from kie.ai after sending: timed out", []),
             ("hangs", "kie", "unknown", "no final status from kie.ai after 30 minutes", [])]


def with_lost_images(path) -> Database:
    db = old_database(path, 10)
    with db.connect() as conn:
        for job_id, service, status, message, lost in LOST_JOBS:
            conn.execute(
                """INSERT INTO jobs (id, client_token, project, family, variant, service, model_id, channel, prompt,
                       references_json, options_json, aspect, tier, target_width, target_height, count, status,
                       error_message, created_at)
                   VALUES (?, ?, 'Film', 'nano-banana-3', '', ?, 'nano-banana-3', 'standard', 'p', '[]', '{}', '16:9',
                       'Full HD', 1920, 1080, 4, ?, ?, 'then')""", (job_id, job_id, service, status, message))
            if lost is None:
                continue
            conn.execute("INSERT INTO job_tasks (job_id, service, task_id, payload_json, status, cost) "
                         "VALUES (?, ?, ?, '{}', 'completed', 10000)", (job_id, service, job_id))
            conn.executemany("INSERT INTO job_tasks (job_id, service, payload_json, status, error_message) "
                             "VALUES (?, ?, '{}', 'failed', ?)", [(job_id, service, text) for text in lost])
    return db


def lost_images(db: Database) -> dict[str, list]:
    """Per job of LOST_JOBS the message and the words of every image without a task number."""
    found = {job[0]: [] for job in LOST_JOBS}
    with db.connect() as conn:
        for row in conn.execute("SELECT * FROM job_tasks WHERE task_id IS NULL ORDER BY rowid"):
            found[row["job_id"]].append((json.loads(row["message_json"] or "null"), row["error_message"]))
    return found


def test_the_lost_images_of_earlier_releases_get_their_message(tmp_path):
    unsent = {"key": "job.error.interrupted_before"}
    hint = {"key": "job.unknown_hint"}
    after = {
        "first": [(hint | {"service": "kie.ai"}, NO_ANSWER)],
        "interrupted": [({"key": "job.error.interrupted", "service": "reAPI"}, None), (unsent, None), (unsent, None)],
        "no-answer": [(hint | {"service": "kie.ai"}, NO_ANSWER), (unsent, None)],
        "error": [(hint | {"service": "BeatAPI"}, FAILED_SENDING)],
        "no-key": [(None, NO_KEY)] * 2, "refused": [(None, "blocked")],
        "no-row": [(hint | {"service": "kie.ai"}, "no answer from kie.ai after sending: timed out")], "hangs": []}
    db = with_lost_images(tmp_path / "atelier.db")
    db.migrate()
    assert lost_images(db) == after
    db.migrate()
    assert lost_images(db) == after


def test_a_migration_of_the_lost_images_that_breaks_changes_nothing(tmp_path, monkeypatch):
    db = with_lost_images(tmp_path / "atelier.db")
    with monkeypatch.context() as patched:
        patched.setattr("visuai_atelier.db.MIGRATIONS", [*MIGRATIONS[:10], MIGRATIONS[10] + "SELECT no_such_function();"])
        with pytest.raises(sqlite3.OperationalError):
            db.migrate()
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM job_tasks").fetchone()[0] == 16  # 7 with a number, 9 without
        assert "message_json" not in conn.execute("SELECT * FROM job_tasks").fetchone().keys()
    assert version_of(db) == 10
    db.migrate()
    assert [len(images) for images in lost_images(db).values()] == [1, 3, 2, 1, 2, 1, 1, 0]


def test_the_paid_images_of_an_old_unknown_job_stand_on_the_costs_page(settings, clock):
    """0.19.0 stored what an unknown job had cost only per task. The sums are computed by hand, in $0.001."""
    timeout, denied = "no final status from reAPI after 30 minutes", "reAPI refused the status request (HTTP 401)"
    # Job, status, cost, estimate and message, then status, cost and message of its tasks
    jobs = [("late", "unknown", None, 40, timeout, [("completed", 10, None)] * 3 + [("processing", None, None)]),
            ("denied", "unknown", None, 20, denied, [("completed", 5, None), ("processing", None, None)]),
            ("lost", "unknown", None, 40, NO_ANSWER, [("processing", None, None)] + [("failed", None, NO_ANSWER)] * 3),
            ("first-lost", "unknown", None, 40, NO_ANSWER, []),
            ("done", "completed", 10, 20, "1 of 2 images failed: x", [("completed", 10, None), ("failed", 0, "x")]),
            ("no-amount", "failed", None, 10, "blocked", [("failed", None, "blocked")])]
    db = old_database(settings.data_dir / "atelier.db", 10)
    micros = {None: None} | {amount: amount * 1000 for amount in (0, 5, 10, 20, 40)}
    with db.connect() as conn:
        for job_id, status, cost, estimate, message, tasks in jobs:
            conn.execute(
                """INSERT INTO jobs (id, client_token, project, family, variant, service, model_id, channel, prompt,
                       references_json, options_json, aspect, tier, target_width, target_height, count, status, cost,
                       estimated_cost, error_message, created_at)
                   VALUES (?, ?, 'Film', 'gpt-image-2', '', 'reapi', 'gpt-image-2', 'standard', 'p', '[]', '{}', '16:9',
                       'Full HD', 1920, 1080, 4, ?, ?, ?, ?, '2026-12-17T08:00:00+00:00')""",
                (job_id, job_id, status, micros[cost], micros[estimate], message))
            conn.executemany(
                """INSERT INTO job_tasks (job_id, service, task_id, payload_json, status, cost, error_message)
                   VALUES (?, 'reapi', ?, '{}', ?, ?, ?)""",
                [(job_id, None if text == NO_ANSWER else f"{job_id}-{number}", state, micros[amount], text)
                 for number, (state, amount, text) in enumerate(tasks)])
    with signed_in(create_app(settings, clock)) as client:
        page = client.get("/costs").text
    with db.connect() as conn:
        assert dict(tuple(row) for row in conn.execute("SELECT id, cost FROM jobs")) == {
            "late": 30_000, "denied": 5_000, "lost": None, "first-lost": None, "done": 10_000, "no-amount": None}
    text = " ".join(re.sub(r"<[^>]+>", " ", page).split())
    for card in ("Today (UTC)", "Last 30 days", "All time"):
        assert f"{card} $0.045" in text  # 30 + 5 + 10
    # Missing: 1 of 4 images at 40, 1 of 2 at 20, 2 of 4 at 40, and all of 40 where no number of images is known
    assert "not fully known: 4 (estimated $0.080 missing)" in text


def test_presets_of_flux_3_image_name_the_successor(tmp_path):
    db = old_database(tmp_path / "atelier.db", 10)
    values = [("image", {"model": "flux-3-image", "channel": "", "aspect": "16:9", "tier": "Full HD", "count": "2"}),
              ("image", {"model": "gpt-image-2.6:flare", "aspect": "", "quality": "low"}),
              ("video", {"model": "flux-3-video", "inputs": "frames", "tier": "720p"})]
    with db.connect() as conn:
        conn.executemany("INSERT INTO presets (kind, name, position, values_json) VALUES (?, 'a', 0, ?)",
                         [(kind, json.dumps(preset)) for kind, preset in values])
    db.migrate()
    with db.connect() as conn:
        rows = [(json.loads(row["values_json"]), row["version"]) for row in conn.execute("SELECT * FROM presets ORDER BY id")]
    assert rows == [(values[0][1] | {"model": "flux-3.1-image"}, 1), (values[1][1], 1), (values[2][1], 1)]


def version_of(db: Database) -> int:
    with db.connect() as conn:
        return conn.execute("PRAGMA user_version").fetchone()[0]


def test_migrate_keeps_a_copy_of_the_old_database(tmp_path):
    db = old_database(tmp_path / "atelier.db", 6)
    db.migrate()
    copy = Database(tmp_path / "atelier.db.v6")
    assert (version_of(db), version_of(copy)) == (len(MIGRATIONS), 6)
    assert copy.get_setting("ui.test") == "before"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["atelier.db", "atelier.db.v6"]


def test_migrate_replaces_an_older_copy_of_the_same_version(tmp_path):
    (tmp_path / "atelier.db.v7").write_bytes(b"older copy")
    old_database(tmp_path / "atelier.db", 7).migrate()
    assert Database(tmp_path / "atelier.db.v7").get_setting("ui.test") == "before"


def test_migrate_replaces_a_copy_that_was_cut_off(tmp_path):
    partial = tmp_path / "atelier.db.v7.partial"
    partial.write_bytes(b"SQLite format 3\0" + b"x" * 5000)
    old_database(tmp_path / "atelier.db", 7).migrate()
    assert Database(tmp_path / "atelier.db.v7").get_setting("ui.test") == "before"
    assert not partial.exists()


OPEN_FILES = ("atelier.db", "atelier.db-shm", "atelier.db-wal")  # while a connection is open


def modes(folder: Path) -> dict[str, int]:
    return {path.name: path.stat().st_mode & 0o777 for path in folder.iterdir()}


@pytest.mark.parametrize("mask", [0o022, 0o002])
def test_a_new_database_is_for_the_owner_only(tmp_path, mask):
    before = os.umask(mask)
    try:
        db = Database(tmp_path / "atelier.db")
        db.migrate()
        with db.connect() as conn:
            conn.execute("INSERT INTO settings VALUES ('ui.test', '1')")
            assert modes(tmp_path) == dict.fromkeys(OPEN_FILES, 0o600)
    finally:
        os.umask(before)


def test_an_older_database_and_every_copy_are_for_the_owner_only(tmp_path):
    db = old_database(tmp_path / "atelier.db", 7)
    for name in ("atelier.db.v5", "atelier.db.bak", "notes.txt"):
        (tmp_path / name).write_bytes(b"x")
    for path in tmp_path.iterdir():
        path.chmod(0o644)
    db.migrate()
    assert modes(tmp_path) == {"atelier.db": 0o600, "atelier.db.v5": 0o600, "atelier.db.v7": 0o600,
                               "atelier.db.bak": 0o600, "notes.txt": 0o644}


def test_a_wal_file_left_by_a_killed_app_is_for_the_owner_only(tmp_path):
    db = Database(tmp_path / "atelier.db")
    db.migrate()
    with db.connect() as conn:  # keeps -wal and -shm, as a killed app does
        conn.execute("INSERT INTO settings VALUES ('ui.test', '1')")
        conn.commit()
        for name in OPEN_FILES:
            (tmp_path / name).chmod(0o644)
        db.migrate()
        assert modes(tmp_path) == dict.fromkeys(OPEN_FILES, 0o600)
    assert db.get_setting("ui.test") == 1


def test_a_database_whose_mode_cannot_be_changed_is_used_all_the_same(tmp_path, monkeypatch, caplog):
    db = old_database(tmp_path / "atelier.db", 7)
    db.path.chmod(0o644)

    def refused(path, mode):
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(Path, "chmod", refused)
    assert db.migrate() == len(MIGRATIONS)
    assert f"{db.path} stays readable by others: " in caplog.text


def test_a_newer_database_is_refused(tmp_path):
    db = Database(tmp_path / "atelier.db")
    db.migrate()
    with db.connect() as conn:
        conn.execute("PRAGMA user_version = 99")
    with pytest.raises(SystemExit) as stop:
        db.migrate()
    text = str(stop.value)
    assert "version 99" in text and f"version {len(MIGRATIONS)}" in text and f"atelier.db.v{len(MIGRATIONS)}" in text
    assert "README" in text and len(text.splitlines()) == 1
    assert version_of(db) == 99
    assert [path.name for path in tmp_path.iterdir()] == ["atelier.db"]


def test_no_copy_without_a_migration(tmp_path):
    db = Database(tmp_path / "atelier.db")
    db.migrate()
    db.migrate()
    assert [path.name for path in tmp_path.iterdir()] == ["atelier.db"]


def test_without_a_copy_nothing_is_migrated(tmp_path):
    db = old_database(tmp_path / "atelier.db", 7)
    (tmp_path / "atelier.db.v7").mkdir()  # the copy cannot be put in place
    with pytest.raises(OSError):
        db.migrate()
    assert version_of(db) == 7 and db.get_setting("ui.test") == "before"
    assert not (tmp_path / "atelier.db.v7.partial").exists()
