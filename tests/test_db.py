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
