import pytest

from visuai_atelier.db import MIGRATIONS, Database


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
    unused = {"typed_prompt": None, "prompt_before": None, "prompt_after": None, "roles_json": None}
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


def test_the_database_and_its_copy_are_for_the_owner_only(tmp_path):
    db = old_database(tmp_path / "atelier.db", 7)
    db.path.chmod(0o640)
    db.migrate()
    assert {path.name: path.stat().st_mode & 0o777 for path in tmp_path.iterdir()} == {
        "atelier.db": 0o600, "atelier.db.v7": 0o600}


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
