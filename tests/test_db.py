from visuail_atelier.db import MIGRATIONS, Database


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
