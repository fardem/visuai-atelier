import asyncio
import os
from datetime import timedelta

import pytest

from visuai_atelier import main
from visuai_atelier.db import Database
from visuai_atelier.fileops import count_trash, delete_images, list_trash
from visuai_atelier.handover.webtemp import WebtempHandover
from visuai_atelier.main import create_app
from visuai_atelier.maintenance import housekeeping, prune_access_log, prune_partials, purge_trash
from visuai_atelier.projects import ShareMissing, create_project

from .conftest import signed_in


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


def test_the_access_log_keeps_the_newest_rows(settings, clock):
    db = make_db(settings)
    for minute in range(5):
        add_access(db, (clock() - timedelta(minutes=5 - minute)).isoformat())
    assert prune_access_log(db, clock(), days=30, rows=3) == 2
    with db.connect() as conn:
        assert [row["id"] for row in conn.execute("SELECT id FROM webtemp_access ORDER BY id")] == [3, 4, 5]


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
    with signed_in(create_app(settings, clock)):
        pass
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM webtemp_access").fetchone()[0] == 0


def test_the_app_starts_although_the_share_goes_away(settings, clock, monkeypatch, caplog):
    def gone(self):
        raise OSError(112, "Host is down")

    monkeypatch.setattr(WebtempHandover, "purge_expired", gone)
    db = make_db(settings)
    add_access(db, (clock() - timedelta(days=60)).isoformat())
    with signed_in(create_app(settings, clock)) as client:
        assert client.get("/healthz").status_code == 200
    assert "Host is down" in caplog.text
    with db.connect() as conn:  # housekeeping ran all the same
        assert conn.execute("SELECT COUNT(*) FROM webtemp_access").fetchone()[0] == 0


# --- trash ---------------------------------------------------------------------------------


PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360000002000001e221bc330000000049454e44ae426082")


def trash_day(project, day, name="a.png"):
    folder = project / "_trash" / day / "Images"
    folder.mkdir(parents=True)
    (folder / name).write_bytes(b"x")
    return folder.parent


def test_purge_trash_removes_day_folders_older_than_trash_days(settings, clock):
    # clock: 2026-12-17; TRASH_DAYS 30 → folders from before 2026-11-17 go
    project = create_project(settings, "Film")
    old = trash_day(project, "2026-11-16")
    edge = trash_day(project, "2026-11-17")
    recent = trash_day(project, "2026-12-17")
    assert purge_trash(settings, make_db(settings), clock()) == 1
    assert not old.exists() and edge.is_dir() and recent.is_dir()


def test_purge_trash_covers_every_project(settings, clock):
    film, other = create_project(settings, "Film"), create_project(settings, "Other")
    trash_day(film, "2026-10-01")
    trash_day(other, "2026-10-02")
    assert purge_trash(settings, make_db(settings), clock()) == 2
    assert list((film / "_trash").iterdir()) == [] and list((other / "_trash").iterdir()) == []


def test_purge_trash_leaves_other_names_and_links_alone(settings, clock, tmp_path):
    project = create_project(settings, "Film")
    trash = project / "_trash"
    (trash / "keep me").mkdir(parents=True)
    (trash / "20261001").mkdir()
    (trash / "2026-10-01.png").write_bytes(b"x")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "precious.png").write_bytes(b"x")
    os.symlink(outside, trash / "2026-09-01")
    assert purge_trash(settings, make_db(settings), clock()) == 0
    assert sorted(entry.name for entry in trash.iterdir()) == ["2026-09-01", "2026-10-01.png", "20261001", "keep me"]
    assert (outside / "precious.png").is_file()


def test_purge_trash_ignores_a_trash_that_is_a_link(settings, clock, tmp_path):
    project = create_project(settings, "Film")
    outside = tmp_path / "outside"
    (outside / "2026-01-01").mkdir(parents=True)
    os.symlink(outside, project / "_trash")
    assert purge_trash(settings, make_db(settings), clock()) == 0
    assert (outside / "2026-01-01").is_dir()


def test_purge_trash_follows_trash_days(tmp_path, clock):
    from .conftest import make_settings

    settings = make_settings(tmp_path, trash_days=7)
    project = create_project(settings, "Film")
    old = trash_day(project, "2026-12-09")
    kept = trash_day(project, "2026-12-10")
    assert purge_trash(settings, make_db(settings), clock()) == 1
    assert not old.exists() and kept.is_dir()


def test_housekeeping_empties_the_trash(settings, clock):
    project = create_project(settings, "Film")
    old = trash_day(project, "2026-01-01")
    assert housekeeping(settings, make_db(settings), clock)["trash"] == 1
    assert not old.exists()


def test_purge_trash_removes_listed_images_after_trash_days(settings, clock):
    db = make_db(settings)
    project = create_project(settings, "Film")
    for name in ("old.png", "new.png"):
        (project / "Images" / name).write_bytes(PNG)
    delete_images(settings, db, "Film", "Images", ["old.png"], clock() - timedelta(days=30, minutes=1))
    delete_images(settings, db, "Film", "Images", ["new.png"], clock() - timedelta(days=29, hours=23))
    assert purge_trash(settings, db, clock()) >= 1
    assert [item.name for item in list_trash(settings, db, "Film", clock())] == ["new.png"]
    assert not list(project.rglob("old.png"))



def test_without_the_share_the_trash_list_stays_and_the_other_clean_ups_run(settings, clock, tmp_path, caplog):
    db = make_db(settings)
    project = create_project(settings, "Film")
    (project / "Images" / "a.png").write_bytes(PNG)
    delete_images(settings, db, "Film", "Images", ["a.png"], clock())
    add_access(db, clock().isoformat())
    clock.advance(days=60)
    settings.base_dir.rename(tmp_path / "away")
    settings.base_dir.mkdir()  # the empty mount point
    with pytest.raises(ShareMissing):
        purge_trash(settings, db, clock())
    result = housekeeping(settings, db, clock)
    assert (result["trash"], result["access_log"]) == (0, 1)
    assert "is the NAS share mounted?" in caplog.text
    assert count_trash(db, "Film") == 1

    settings.base_dir.rmdir()
    (tmp_path / "away").rename(settings.base_dir)
    assert housekeeping(settings, db, clock)["trash"] >= 1
    assert count_trash(db, "Film") == 0 and not list(project.rglob("a.png"))


def test_housekeeping_removes_deleted_presets_and_snippets(settings, clock):
    from visuai_atelier.presets import Snippets

    db = make_db(settings)
    snippets = Snippets(settings, db, clock)
    for name in ("Old", "Recent"):
        clock.advance(hours=23)
        snippets.delete(snippets.create("", {"name": name, "text": "Film still."}).id)
    clock.advance(hours=2)
    assert housekeeping(settings, db, clock)["entries"] == 1
    with db.connect() as conn:
        assert [row["name"] for row in conn.execute("SELECT name FROM snippets")] == ["Recent"]


def test_leftover_uploads_are_removed(settings, clock):
    project = create_project(settings, "Film")
    (project / "Shots" / "S01").mkdir(parents=True)
    (project / "@eaDir").mkdir()
    old, young = (clock() - timedelta(hours=25)).timestamp(), (clock() - timedelta(hours=23)).timestamp()
    gone = [project / "Images" / ".upload-1a.partial", project / "Shots" / "S01" / ".frame-2b.partial",
            project / ".upload-3c.partial", project / "Images" / "..frame-9d.partial.partial"]
    kept = [project / "Images" / ".rename-4d", project / "Images" / ".upload-5e.txt",
            project / "Images" / "upload-6f.partial", project / "@eaDir" / ".upload-7a.partial"]
    for path in (*gone, *kept):
        path.write_bytes(b"half")
        os.utime(path, (old, old))
    recent = project / "Images" / ".upload-8b.partial"
    recent.write_bytes(b"half")
    os.utime(recent, (young, young))
    with signed_in(create_app(settings, clock)):  # the start of the app does not wait for this walk over the share
        assert all(path.exists() for path in gone)
    assert prune_partials(settings, clock()) == 4
    assert not any(path.exists() for path in gone)
    assert all(path.exists() for path in (*kept, recent))


def test_leftovers_a_share_refuses_do_not_stop_the_others(settings, clock, monkeypatch):
    from visuai_atelier import maintenance

    left = create_project(settings, "Film") / "Images" / ".upload-1a.partial"
    left.write_bytes(b"half")
    os.utime(left, (0, 0))
    create_project(settings, "Dunes")
    walk = maintenance.target_folders

    def refused(settings, project, **kwargs):
        if project.name == "Dunes":
            raise PermissionError("no")
        return walk(settings, project, **kwargs)

    monkeypatch.setattr(maintenance, "target_folders", refused)
    assert prune_partials(settings, clock()) == 1 and not left.exists()


def test_leftovers_are_looked_for_once_a_day(settings, clock, monkeypatch):
    start, seen, waits = clock(), [], []

    def walk(settings, now):
        seen.append(now - start)
        raise PermissionError("no")  # does not end the loop

    async def sleep(seconds):
        waits.append(seconds)
        if len(waits) == 4:
            raise asyncio.CancelledError
        clock.advance(seconds=seconds)

    monkeypatch.setattr(main, "prune_partials", walk)
    monkeypatch.setattr(asyncio, "sleep", sleep)
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(main.leftovers_loop(settings, clock))
    assert seen == [timedelta(hours=1), timedelta(hours=25), timedelta(hours=49)]


def test_housekeeping_purges_expired_sessions(settings, clock):
    from visuai_atelier.users import UserStore

    db = make_db(settings)
    store = UserStore(db, clock)
    user = store.create_user("faruk", "correct-horse-42")
    store.create_session(user.id, None, None)
    clock.advance(days=31)
    store.create_session(user.id, None, None)
    assert housekeeping(settings, db, clock)["sessions"] == 1
