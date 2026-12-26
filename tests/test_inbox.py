import html
import json
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from PIL import Image

from visuai_atelier import inbox
from visuai_atelier.db import Database
from visuai_atelier.fileops import list_trash, restore_trashed
from visuai_atelier.inbox import (FileGone, NotInInbox, discard_result, get_result, save_folders, save_result,
                                  suggest_name)
from visuai_atelier.projects import create_project
from visuai_atelier.storage import STORAGE_SETTING

from .conftest import make_settings

JOB = "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6"
OTHER_JOB = "f0e1d2c3b4a5968778695a4b3c2d1e0f"
NOW = datetime(2026, 12, 18, 9, 30, tzinfo=UTC)


@pytest.fixture
def db(settings) -> Database:
    database = Database(settings.data_dir / "atelier.db")
    database.migrate()
    return database


@pytest.fixture
def project(settings) -> Path:
    return create_project(settings, "Film")


def add_result(db, project: Path, idx: int = 1, job: str = JOB, prompt: str = "p",
               model: str = "gpt-image-2.6-sunburst", created: str = "2026-12-17T12:00:00+00:00") -> str:
    """A result as the job service leaves it: PNG in Inbox, original and meta kept."""
    base = f"{job[:8]}_{idx}"
    Image.new("RGB", (32, 18), "teal").save(project / "Inbox" / f"{base}.png")
    Image.new("RGB", (32, 20), "teal").save(project / "_original" / f"{base}.png")
    (project / "_meta" / f"{base}.json").write_text(json.dumps({"job_id": job, "result_index": idx}), "utf-8")
    result_id = f"r{idx}" if job == JOB else f"{job[:4]}-r{idx}"
    with db.connect() as conn:
        conn.execute(
            """INSERT OR IGNORE INTO jobs (id, client_token, project, family, variant, model_id, channel, prompt,
                   references_json, options_json, aspect, tier, target_width, target_height, count, status, created_at)
               VALUES (?, ?, 'Film', 'gpt-image-2.6', 'sunburst', ?, 'standard', ?,
                   '[]', '{}', '16:9', 'Full HD', 32, 18, 1, 'completed', ?)""",
            (job, f"tok-{job}", model, prompt, created),
        )
        conn.execute(
            """INSERT INTO results (id, job_id, idx, original_path, inbox_path, meta_path, width, height, status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, 32, 18, 'inbox', '2026-12-17T12:01:00+00:00')""",
            (result_id, job, idx, f"_original/{base}.png", f"Inbox/{base}.png", f"_meta/{base}.json"),
        )
    return result_id


def suggested(db, project: Path, last: str = "", target: str = "Images", extension: str = "png",
              like: str = "") -> str:
    """suggest_name after `last` was saved in the project."""
    if last:
        db.set_setting("ui.last_name.Film", last)
    return suggest_name(db, project, target, extension, like)


def test_without_a_saved_name_nothing_is_suggested(db, project):
    db.set_setting("ui.last_name.Other", "boat_v1.png")
    assert suggested(db, project) == ""


def test_images_saved_before_the_app_kept_the_last_name_count(settings, db, project):
    for number, job in ((1, JOB), (2, OTHER_JOB)):
        save_result(settings, db, add_result(db, project, number, job=job), "Images", f"boat_v{number}.png")
    with db.connect() as conn:
        conn.execute("DELETE FROM settings WHERE key LIKE 'ui.last_name%'")
        conn.execute("UPDATE results SET created_at = '2026-12-18' WHERE job_id = ?", (JOB,))
        conn.execute("UPDATE results SET saved_path = 'Images/Day/pier_v4.png' WHERE job_id = ?", (JOB,))
    assert suggest_name(db, project, "Images", "png") == "pier_v1"


@pytest.mark.parametrize("last,present,expected", [
    ("boat_night_v2.png", ["boat_night_v1.png", "boat_night_v2.png"], "boat_night_v3"),
    ("boat.png", ["boat.png"], "boat_v2"),
    ("boat_v2_C3.png", ["boat_v2_C3.png"], "boat_v3"),
    ("boat_v1.png", ["boat_v1.png", "boat_v2_C3.png", "boat_v3_APPROVED.png"], "boat_v4"),
    ("boat_v1.png", ["boat_v1.png", "BOAT_V2.png"], "boat_v3"),  # one name on SMB
    ("boat_v1.png", ["boat_v1.png", "boat_v2.mp4"], "boat_v3"),
    ("boat_v9.png", ["boat_v9.png", "boat_v10.png"], "boat_v11"),
    ("boat_v1.png", ["boat_v1.png", "boat_night_v7.png", "red_boat_v8.png", "boathouse_v9.png"], "boat_v2"),
    ("take_v2_boat_v1.png", ["take_v2_boat_v1.png", "take_v5.png"], "take_v2_boat_v2"),
    ("boat (1)+_v1.png", ["boat (1)+_v1.png"], "boat (1)+_v2"),
    ("boat_night_v2.png", [], "boat_night_v1"),  # another folder counts for itself
])
def test_the_next_free_number_after_the_last_saved_name(db, project, last, present, expected):
    for name in present:
        (project / "Images" / name).touch()
    assert suggested(db, project, last) == expected


def test_the_extension_comes_from_the_result(db, project):
    assert suggested(db, project, "boat_v1.png", "Shots", "mp4") == "boat_v1"


def test_a_taken_name_leads_to_its_own_next_number(db, project):
    for name in ("harbour_v1.png", "harbour_v2.png", "pier.png"):
        (project / "Images" / name).touch()
    assert suggested(db, project, "boat_v1.png", like="harbour_v1.png") == "harbour_v3"
    assert suggested(db, project, like="harbour_v1") == "harbour_v3"
    assert suggested(db, project, like="pier") == "pier_v2"


def test_a_new_folder_starts_at_1_and_letter_case_does_not_make_one(db, project):
    (project / "Images" / "boat_v1.png").touch()
    assert suggested(db, project, "boat_v1.png", "Images/Night") == "boat_v1"
    assert suggested(db, project, target=" images/ ") == "boat_v2"


@pytest.mark.parametrize("target", ["", "..", "../Other", "Images/../../Other", "a\0b", "a" * 300, "_original"])
def test_a_folder_that_takes_no_image_gets_no_name(db, project, target):
    assert suggested(db, project, "boat_v1.png", target) == ""


def test_the_number_counts_in_both_spellings_of_an_umlaut(db, project):
    (project / "Images" / "u\u0308ber_v1.png").touch()  # as macOS writes it
    assert suggested(db, project, "\u00fcber_v1.png") == "\u00fcber_v2"


def test_a_name_that_no_file_can_have_leads_to_no_suggestion(db, project):
    for like in ("../boat_v1", "a\0b", "boat_v" + "9" * 5000):  # int() refuses more than 4300 digits
        assert suggested(db, project, "boat_v1.png", like=like) == ""


@pytest.mark.parametrize("last", ["x" * 60 + ".png", "y" * 57 + "_v9.png"])
def test_a_suggested_name_is_never_too_long(settings, db, project, last):
    (project / "Images" / last).touch()
    db.set_setting("ui.last_name.Film", last)
    for number in (1, 2):
        name = suggest_name(db, project, "Images", "png")
        assert name == f"{last[0] * 55}_v{number}"
        save_result(settings, db, add_result(db, project, number), "Images", name)


def test_save_folders_leave_out_the_inbox_in_any_letter_case(settings, project):
    (project / "Inbox").rename(project / "inbox")
    folders = save_folders(settings, project)
    assert "inbox" not in folders
    assert "Images" in folders


def test_save_folders_go_as_deep_as_the_gallery(settings, project):
    (project / "Shots" / "S01" / "T03" / "x").mkdir(parents=True)
    folders = save_folders(settings, project)
    assert folders == ["Images", "References", "Shots", "Shots/S01", "Shots/S01/T03", "Shots/S01/T03/x"]


def test_save_folders_leave_out_visible_originals(tmp_path):
    settings = make_settings(tmp_path, folder_original="Raw", folder_meta="Notes")
    project = create_project(settings, "Film")
    (project / "Raw" / "2026").mkdir()
    (project / "Images" / "Raw").mkdir()
    assert save_folders(settings, project) == ["Images", "Images/Raw", "References"]


def test_get_result(settings, db, project):
    result_id = add_result(db, project)
    result = get_result(db, result_id)
    assert result["project"] == "Film"
    assert result["status"] == "inbox"
    assert get_result(db, "missing") is None


def test_save_moves_png_and_meta(settings, db, project):
    result_id = add_result(db, project)
    dest = save_result(settings, db, result_id, "Images", "F1_v1.png")

    assert dest == project / "Images" / "F1_v1.png"
    with Image.open(dest) as img:
        assert img.size == (32, 18)
    assert not (project / "Inbox" / f"{JOB[:8]}_1.png").exists()
    assert (project / "_original" / f"{JOB[:8]}_1.png").exists()
    meta_path = project / "_meta" / "F1_v1.json"
    meta = json.loads(meta_path.read_text("utf-8"))
    assert meta["saved_path"] == "Images/F1_v1.png"
    assert not (project / "_meta" / f"{JOB[:8]}_1.json").exists()

    result = get_result(db, result_id)
    assert (result["status"], result["saved_path"], result["inbox_path"]) == ("saved", "Images/F1_v1.png", None)
    assert result["meta_path"] == "_meta/F1_v1.json"


def test_save_appends_png_extension(settings, db, project):
    dest = save_result(settings, db, add_result(db, project), "Images", "F1_v1")
    assert dest.name == "F1_v1.png"


@pytest.mark.parametrize("typed,saved", [
    ("name_v1.jpg", "name_v1.png"), ("name_v1.PNG", "name_v1.png"), (" name_v1 ", "name_v1.png"),
    ("name_v1.mov", "name_v1.png"), ("name.v2", "name.v2.png"),
])
def test_a_typed_extension_is_dropped(settings, db, project, typed, saved):
    assert save_result(settings, db, add_result(db, project), "Images", typed).name == saved
    assert db.get_setting("ui.last_name.Film") == saved


def test_save_into_a_folder_typed_in_another_letter_case(settings, db, project):
    (project / "Shots" / "Take 1").mkdir(parents=True)
    dest = save_result(settings, db, add_result(db, project), "shots/TAKE 1/new", "S01_v1.png")
    assert dest == project / "Shots" / "Take 1" / "new" / "S01_v1.png"
    (project / "shots").mkdir()  # only where the disk tells case apart
    assert save_result(settings, db, add_result(db, project, 2), "shots", "S02_v1.png").parent == project / "shots"


def test_save_creates_missing_subfolder(settings, db, project):
    dest = save_result(settings, db, add_result(db, project), "Shots/S01", "S01_v1.png")
    assert dest == project / "Shots" / "S01" / "S01_v1.png"


def test_save_refuses_overwrite(settings, db, project):
    existing = project / "Images" / "F1_v1.png"
    existing.write_bytes(b"keep me")
    result_id = add_result(db, project)
    with pytest.raises(FileExistsError):
        save_result(settings, db, result_id, "Images", "F1_v1.png")
    assert existing.read_bytes() == b"keep me"
    assert get_result(db, result_id)["status"] == "inbox"


def test_save_refuses_overwrite_case_insensitive(settings, db, project):
    (project / "Images" / "f1_v1.png").write_bytes(b"keep me")
    with pytest.raises(FileExistsError):
        save_result(settings, db, add_result(db, project), "Images", "F1_v1.png")


@pytest.mark.parametrize("target", ["../Other", "/tmp", "_original", "Images/../../x", "Images/_meta", "Inbox",
                                    "inbox/Night"])
def test_save_rejects_traversal_target(settings, db, project, target):
    result_id = add_result(db, project)
    with pytest.raises(ValueError):
        save_result(settings, db, result_id, target, "F1_v1.png")
    assert get_result(db, result_id)["status"] == "inbox"


@pytest.mark.parametrize("filename", ["", "../F1.png", "a/b.png", "CON.png", "x:y.png", "_hidden.png"])
def test_save_rejects_bad_filenames(settings, db, project, filename):
    with pytest.raises(ValueError):
        save_result(settings, db, add_result(db, project), "Images", filename)


def test_save_twice_is_rejected(settings, db, project):
    result_id = add_result(db, project)
    save_result(settings, db, result_id, "Images", "F1_v1.png")
    with pytest.raises(ValueError):
        save_result(settings, db, result_id, "Images", "F1_v2.png")


def assert_untouched(db, project: Path, result_id: str, image: bytes, meta: bytes) -> None:
    """The result is in the inbox as before Save, and the target folder has nothing of it."""
    assert (project / "Inbox" / "a1b2c3d4_1.png").read_bytes() == image
    assert [path.name for path in (project / "_meta").iterdir()] == ["a1b2c3d4_1.json"]
    assert (project / "_meta" / "a1b2c3d4_1.json").read_bytes() == meta
    assert list((project / "Images").iterdir()) == []
    row = get_result(db, result_id)
    assert (row["status"], row["inbox_path"], row["saved_path"], row["meta_path"]) == (
        "inbox", "Inbox/a1b2c3d4_1.png", None, "_meta/a1b2c3d4_1.json")


@pytest.mark.parametrize("step", ["write_new_meta", "update_result"])
def test_save_is_undone_when_a_later_step_fails(settings, db, project, monkeypatch, step):
    result_id = add_result(db, project)
    image = (project / "Inbox" / "a1b2c3d4_1.png").read_bytes()
    meta = (project / "_meta" / "a1b2c3d4_1.json").read_bytes()

    def fail(*args, **kwargs):
        raise OSError("share gone")

    with monkeypatch.context() as patch:
        patch.setattr(inbox, step, fail)
        with pytest.raises(OSError, match="share gone"):
            save_result(settings, db, result_id, "Images", "F1_v1.png")
    assert_untouched(db, project, result_id, image, meta)
    save_result(settings, db, result_id, "Images", "F1_v1.png")
    assert (project / "Images" / "F1_v1.png").read_bytes() == image
    assert get_result(db, result_id)["status"] == "saved"


def test_save_is_undone_when_the_old_meta_file_cannot_go(settings, db, project, monkeypatch):
    result_id = add_result(db, project)
    image = (project / "Inbox" / "a1b2c3d4_1.png").read_bytes()
    old_meta = project / "_meta" / "a1b2c3d4_1.json"
    meta = old_meta.read_bytes()
    unlink = Path.unlink

    def refuse(path, missing_ok=False):
        if path.name == old_meta.name:
            raise PermissionError("locked")
        unlink(path, missing_ok=missing_ok)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", refuse)
        with pytest.raises(PermissionError):
            save_result(settings, db, result_id, "Images", "F1_v1.png")
    assert_untouched(db, project, result_id, image, meta)


def test_save_never_overwrites_a_file_made_after_the_check(settings, db, project, monkeypatch):
    result_id = add_result(db, project)
    image = (project / "Inbox" / "a1b2c3d4_1.png").read_bytes()
    meta = (project / "_meta" / "a1b2c3d4_1.json").read_bytes()
    other = project / "Images" / "F1_v1.png"
    iterdir = Path.iterdir

    def then_someone_saves(folder):
        entries = list(iterdir(folder))
        if folder.name == "Images":
            other.write_bytes(b"someone else")
        return iter(entries)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "iterdir", then_someone_saves)
        with pytest.raises(FileExistsError):
            save_result(settings, db, result_id, "Images", "F1_v1.png")
    assert other.read_bytes() == b"someone else"
    other.unlink()
    assert_untouched(db, project, result_id, image, meta)


def test_save_of_a_missing_image_leaves_no_empty_file(settings, db, project):
    result_id = add_result(db, project)
    (project / "Inbox" / "a1b2c3d4_1.png").unlink()
    with pytest.raises(FileGone):
        save_result(settings, db, result_id, "Images/New", "F1_v1.png")
    assert list((project / "Images").iterdir()) == []
    row = get_result(db, result_id)
    assert (row["status"], row["inbox_path"]) == ("discarded", None)
    with pytest.raises(NotInInbox) as again:
        save_result(settings, db, result_id, "Images", "F1_v1.png")
    assert not isinstance(again.value, FileGone)


@pytest.mark.parametrize("action", ["save", "discard"])
def test_a_result_saved_in_another_tab_meanwhile_stays_saved(settings, db, project, monkeypatch, action):
    result_id = add_result(db, project)
    find_project, waiting = inbox.project_dir, [True]

    def slow(*args):  # the other tab saves while this one waits for the share
        if waiting:
            waiting.clear()
            save_result(settings, db, result_id, "Images", "boat_v1")
        return find_project(*args)

    monkeypatch.setattr(inbox, "project_dir", slow)
    with pytest.raises(NotInInbox) as refused:
        if action == "save":
            save_result(settings, db, result_id, "Images", "boat_v2")
        else:
            discard_result(settings, db, result_id, NOW)
    assert not isinstance(refused.value, FileGone)
    row = get_result(db, result_id)
    assert (row["status"], row["saved_path"]) == ("saved", "Images/boat_v1.png")
    assert [path.name for path in (project / "Images").iterdir()] == ["boat_v1.png"]


def test_save_into_a_folder_that_went_is_no_missing_image(settings, db, project, monkeypatch):
    result_id = add_result(db, project)
    iterdir = Path.iterdir

    def deleted_meanwhile(folder):
        if folder.name == "Images":
            raise FileNotFoundError(folder)
        return iterdir(folder)

    monkeypatch.setattr(Path, "iterdir", deleted_meanwhile)
    with pytest.raises(FileNotFoundError):
        save_result(settings, db, result_id, "Images", "F1_v1.png")
    assert get_result(db, result_id)["status"] == "inbox"
    assert (project / "Inbox" / "a1b2c3d4_1.png").is_file()


@pytest.mark.parametrize("error", [OSError(5, "share gone"), FileNotFoundError("Inbox/a1b2c3d4_1.png")])
def test_save_when_the_share_reports_an_error_for_a_rename_it_did(settings, db, project, monkeypatch, error):
    result_id = add_result(db, project)
    image = (project / "Inbox" / "a1b2c3d4_1.png").read_bytes()
    replace = Path.replace

    def renamed_but_failed(path, target):
        moved = replace(path, target)
        if path.parent.name == "Inbox":
            raise error
        return moved

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", renamed_but_failed)
        save_result(settings, db, result_id, "Images", "F1_v1.png")
    assert (project / "Images" / "F1_v1.png").read_bytes() == image
    row = get_result(db, result_id)
    assert (row["status"], row["saved_path"], row["inbox_path"]) == ("saved", "Images/F1_v1.png", None)


@pytest.mark.parametrize("broken", [b'{"prompt": ', b"\xff\xfe", b"[]"])
def test_save_leaves_an_unreadable_meta_file_as_it_is(settings, db, project, broken):
    result_id = add_result(db, project)
    meta = project / "_meta" / "a1b2c3d4_1.json"
    meta.write_bytes(broken)
    save_result(settings, db, result_id, "Images", "F1_v1.png")
    assert [path.name for path in (project / "Images").iterdir()] == ["F1_v1.png"]
    assert [path.name for path in (project / "_meta").iterdir()] == [meta.name] and meta.read_bytes() == broken
    row = get_result(db, result_id)
    assert (row["status"], row["meta_path"]) == ("saved", "_meta/a1b2c3d4_1.json")


def test_meta_name_collision_keeps_both(settings, db, project):
    first = add_result(db, project, 1)
    second = add_result(db, project, 2)
    save_result(settings, db, first, "Images", "F1_v1.png")
    save_result(settings, db, second, "Shots", "F1_v1.png")
    metas = sorted(p.name for p in (project / "_meta").iterdir())
    assert "F1_v1.json" in metas
    assert len(metas) == 2
    second_meta = project / get_result(db, second)["meta_path"]
    assert json.loads(second_meta.read_text("utf-8"))["saved_path"] == "Shots/F1_v1.png"


def test_discard_moves_into_trash(settings, db, project):
    result_id = add_result(db, project)
    name = f"{JOB[:8]}_1.png"
    trash_id = discard_result(settings, db, result_id, NOW)

    assert not (project / "Inbox" / name).exists()
    assert (project / "_trash" / "2026-12-18" / "Inbox" / name).is_file()
    assert (project / "_original" / name).exists()
    assert (project / "_meta" / f"{JOB[:8]}_1.json").exists()
    result = get_result(db, result_id)
    assert (result["status"], result["inbox_path"]) == ("discarded", None)
    [item] = list_trash(settings, db, "Film", NOW)
    assert (item.id, item.folder, item.name) == (trash_id, "Inbox", name)


def test_discard_of_an_image_gone_from_the_inbox_only_marks_the_result(settings, db, project):
    result_id = add_result(db, project)
    (project / "Inbox" / f"{JOB[:8]}_1.png").unlink()  # removed over the share
    assert discard_result(settings, db, result_id, NOW) is None
    assert get_result(db, result_id)["status"] == "discarded"
    assert list_trash(settings, db, "Film", NOW) == []


def test_discard_saved_result_is_rejected(settings, db, project):
    result_id = add_result(db, project)
    save_result(settings, db, result_id, "Images", "F1_v1.png")
    with pytest.raises(ValueError):
        discard_result(settings, db, result_id, NOW)
    assert (project / "Images" / "F1_v1.png").exists()


def test_undo_discard_puts_it_back_in_the_inbox(settings, db, project):
    result_id = add_result(db, project)
    trash_id = discard_result(settings, db, result_id, NOW)

    assert restore_trashed(settings, db, "Film", trash_id) == f"Inbox/{JOB[:8]}_1.png"
    assert (project / "Inbox" / f"{JOB[:8]}_1.png").is_file()
    result = get_result(db, result_id)
    assert (result["status"], result["inbox_path"], result["saved_path"]) == ("inbox", f"Inbox/{JOB[:8]}_1.png", None)
    assert result["meta_path"] == f"_meta/{JOB[:8]}_1.json"
    assert sorted(path.name for path in (project / "_meta").iterdir()) == [f"{JOB[:8]}_1.json"]
    assert list_trash(settings, db, "Film", NOW) == []


def test_undo_discard_with_taken_name(settings, db, project):
    result_id = add_result(db, project)
    trash_id = discard_result(settings, db, result_id, NOW)
    taken = project / "Inbox" / f"{JOB[:8]}_1.PNG"  # the same name on SMB
    taken.write_bytes(b"keep me")

    restored = restore_trashed(settings, db, "Film", trash_id)
    assert restored == f"Inbox/{JOB[:8]}_1-2.png"
    assert taken.read_bytes() == b"keep me"
    assert (project / restored).is_file()
    assert get_result(db, result_id)["inbox_path"] == restored


# --- inbox page ------------------------------------------------------------------------------


def groups(page: str) -> list[str]:
    return re.findall(r'<section class="inbox-group".*?</section>', page, re.S)


def test_inbox_groups_by_job(client, db, project):
    add_result(db, project, 1)
    add_result(db, project, 2)
    prompt = "A night drive through a city in neon light, rain on the windscreen, seen from the passenger seat. " * 2
    add_result(db, project, 1, job=OTHER_JOB, model="seedream-4.0", created="2026-12-17T10:00:00+00:00",
               prompt=prompt)
    newest, older = groups(client.get("/projects/Film/inbox").text)

    assert newest.count('<figure class="tile') == 2 and older.count('<figure class="tile') == 1
    head = newest[:newest.index("<figure")]
    for part in ("gpt-image-2.6-sunburst", "16:9", "Full HD", "just now", f'href="/jobs/{JOB}"'):
        assert part in head, part
    head = older[:older.index("<figure")]
    assert "seedream-4.0" in head and "2 h ago" in head and "A night drive through a city" in head
    assert prompt.strip() not in older  # only the start of the prompt


def test_the_folder_stands_in_the_head_of_a_job_and_the_name_at_each_image(client, db, project):
    for idx in (1, 2):
        add_result(db, project, idx)
    db.set_setting("ui.last_name.Film", "boat_v4.png")
    [group] = groups(client.get("/projects/Film/inbox").text)
    head, *tiles = group.split("<figure")
    assert re.search(rf'<label for="folder-{JOB}">Folder</label>\s*<span class="combo"><input id="folder-{JOB}" value="References"',
                     head)
    assert "name=" not in re.search(r"<input[^>]*>", head).group(0)  # the hidden field of each tile carries it
    for idx, tile in enumerate(tiles, 1):
        form = tile[tile.index('<form class="tile-save"'):tile.index("</form>")]
        assert f'hx-post="/results/r{idx}/save"' in form and 'data-extension="png"' in form
        assert 'name="target" value="References"' in form
        assert re.search(rf'name="filename" value="boat_v1"[^>]* aria-label="File name: {JOB[:8]}_{idx}.png" required maxlength="60"', form)
        assert tile.index("</form>") < tile.index('<div class="tile-image">')
        assert f'title="{JOB[:8]}_{idx}.png" data-lightbox="inbox"' in tile
    assert "asset_id" not in group and "<details" not in group


def test_the_field_shows_the_name_without_its_extension(client, db, project):
    add_result(db, project)
    db.set_setting("ui.last_name.Film", "boat_v1.png")
    path = f"Inbox/{JOB[:8]}_1.png"
    for page in (client.get("/projects/Film/inbox").text,
                 client.get("/projects/Film/details", params={"path": path, "from": "inbox"}).text):
        field = re.search(r'<input name="filename"[^>]*>', page).group(0)
        assert 'value="boat_v1"' in field and 'maxlength="60"' in field and 'placeholder="name_v1"' in field
    assert client.get("/projects/Film/suggest", params={"target": "Images"}).json() == {"name": "boat_v1"}


@pytest.mark.parametrize("target,filename,text", [
    ("Images", "szene 3: hafen", "This file name is not allowed: no < > : "),
    ("Images", "x" * 80, "The name may have at most 60 characters."),
    ("Images/_x", "F1_v1", "This folder name is not allowed: at most 64 characters"),
    ("Images/a\0b/c", "F1_v1", "This folder name is not allowed: at most 64 characters"),
    ("Images", "a\0b", "This file name is not allowed: no < > : "),
    ("Inbox", "F1_v1", "Choose a folder other than the Inbox."),
])
def test_save_names_what_is_wrong(client, db, project, target, filename, text):
    result_id = add_result(db, project)
    for headers in ({}, {"HX-Request": "true"}):
        answer = client.post(f"/results/{result_id}/save", data={"target": target, "filename": filename}, headers=headers)
        assert answer.status_code == 400 and text in html.unescape(answer.text)
    assert get_result(db, result_id)["status"] == "inbox"


@pytest.mark.parametrize("headers", [{}, {"HX-Request": "true"}])
def test_save_into_a_storage_folder_that_takes_no_images_is_refused(client, db, project, headers):
    db.set_setting(STORAGE_SETTING, {"Extras": ["audio"], "Mixed": ["audio", "image"]})
    result_id = add_result(db, project)
    (project / "Shelf").symlink_to(project / "Extras")
    for target in ("Extras/Night", "extras", "Shelf"):
        answer = client.post(f"/results/{result_id}/save", data={"target": target, "filename": "F1_v1"}, headers=headers)
        assert answer.status_code == 400
        assert "This folder is a storage folder and does not take this kind of file." in answer.text
    assert not (project / "Extras").exists() and get_result(db, result_id)["status"] == "inbox"
    assert client.post(f"/results/{result_id}/save", data={"target": "Mixed", "filename": "F1_v1"}).status_code == 200
    assert (project / "Mixed" / "F1_v1.png").is_file()


@pytest.mark.parametrize("headers", [{}, {"HX-Request": "true"}])
def test_saving_an_image_gone_from_the_share_removes_its_entry(client, db, project, headers):
    result_id = add_result(db, project)
    (project / "Inbox" / f"{JOB[:8]}_1.png").unlink()
    answer = client.post(f"/results/{result_id}/save", data={"target": "Images", "filename": "F1_v1"}, headers=headers)
    assert answer.status_code == 410
    assert "This file is no longer in the inbox. The entry has been removed." in answer.text
    assert f'data-result="{result_id}"' not in answer.text
    assert get_result(db, result_id)["status"] == "discarded"


def test_inbox_tiles_open_the_lightbox_with_save_and_discard(client, db, project):
    result_id = add_result(db, project)
    page = client.get("/projects/Film/inbox").text
    link = re.search(r'<a [^>]*data-lightbox="inbox"[^>]*>', page).group(0)
    path = f"Inbox/{JOB[:8]}_1.png"
    assert f'data-src="/files/Film/{path}"' in link
    assert f'data-details="/projects/Film/details?path={path}&amp;from=inbox"' in link
    assert "data-delete" not in link and "data-restore" not in link  # Discard is in the details only
    assert f'<input type="checkbox" name="ids" value="{result_id}" form="discard-form"' in page
    assert 'action="/projects/Film/inbox/discard"' in page
    assert client.get("/static/inbox.js").status_code == 200


def test_the_selection_bar_offers_save_and_discard(client, db, project):
    add_result(db, project)
    page = client.get("/projects/Film/inbox").text
    bar = page[page.index('<form id="discard-form"'):page.index("</form>", page.index('<form id="discard-form"'))]
    assert re.findall(r"<button type=\"(\w+)\"[^>]*>([^<]+)</button>", bar) == [("button", "Save"), ("submit", "Discard")]
    assert "data-save-selected" in bar and 'data-names-missing="Name the selected files first."' in bar


def test_details_in_the_inbox_offer_save_and_discard(client, db, project):
    result_id = add_result(db, project)
    db.set_setting("ui.last_name.Film", "F1_v1.png")
    (project / "References" / "F1_v1.png").write_bytes(b"x")
    path = f"Inbox/{JOB[:8]}_1.png"

    panel = client.get("/projects/Film/details", params={"path": path, "from": "inbox"}).text
    assert f'hx-post="/results/{result_id}/save"' in panel
    assert "asset_id" not in panel
    assert 'name="target" value="References"' in panel
    assert 'name="filename" value="F1_v2"' in panel
    assert '<datalist id="details-folders">' in panel and '<option value="References">' in panel
    assert f'hx-post="/results/{result_id}/discard"' in panel
    for other in ({"path": path}, {"path": path, "from": "gallery"}):
        plain = client.get("/projects/Film/details", params=other).text
        assert "/save" not in plain and "/discard" not in plain


def test_save_still_works(client, db, project):
    result_id = add_result(db, project)
    response = client.post(f"/results/{result_id}/save",
                           data={"target": "Images", "filename": "F1_v1.png"}, follow_redirects=False)
    assert response.status_code == 303
    assert (project / "Images" / "F1_v1.png").is_file()
    page = client.get(response.headers["location"]).text
    assert "Saved as Images/F1_v1.png." in page
    assert f"/results/{result_id}/" not in page
    assert db.get_setting("ui.last_name.Film") == "F1_v1.png"


def test_save_and_discard_by_htmx_answer_with_a_message(client, db, project):
    first, second, third = (add_result(db, project, idx) for idx in (1, 2, 3))
    htmx = {"HX-Request": "true"}
    kept = client.post(f"/results/{first}/save", headers=htmx,
                       data={"target": "Images", "filename": "F1_v1.png"})
    assert kept.status_code == 200
    assert '<div class="toast">' in kept.text and "Saved as Images/F1_v1.png." in kept.text

    taken = client.post(f"/results/{second}/save", headers=htmx,
                        data={"target": "Images", "filename": "F1_v1.png"})
    assert taken.status_code == 409
    assert '<div class="toast is-error">' in taken.text and "already exists" in taken.text and "next free" in taken.text

    discarded = client.post(f"/results/{third}/discard", headers=htmx)
    assert discarded.status_code == 200
    assert f"Discarded: {JOB[:8]}_3.png." in discarded.text
    undo = re.search(r'<form method="post" action="/projects/Film/trash/restore">.*?</form>', discarded.text, re.S)
    assert 'name="ids" value="1"' in undo.group(0)
    assert 'name="next" value="/projects/Film/inbox"' in undo.group(0)


def test_discard_without_javascript_offers_undo_on_the_inbox_page(client, db, project):
    result_id = add_result(db, project)
    response = client.post(f"/results/{result_id}/discard", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/projects/Film/inbox?done=discard&count=1&undo=1"
    page = client.get(response.headers["location"]).text
    assert "Moved to the trash: 1." in page
    undo = re.search(r'<form class="undo".*?</form>', page, re.S).group(0)
    assert 'action="/projects/Film/trash/restore"' in undo
    assert 'name="ids" value="1"' in undo and 'name="next" value="/projects/Film/inbox"' in undo


def test_discard_several(client, settings, db, project):
    ids = [add_result(db, project, idx) for idx in (1, 2, 3)]
    response = client.post("/projects/Film/inbox/discard", data={"ids": ids[:2]}, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/projects/Film/inbox?done=discard&count=2&undo=1&undo=2"
    assert [get_result(db, result_id)["status"] for result_id in ids] == ["discarded", "discarded", "inbox"]
    assert sorted(item.name for item in list_trash(settings, db, "Film", NOW)) == [f"{JOB[:8]}_1.png",
                                                                                   f"{JOB[:8]}_2.png"]
    undo = re.search(r'<form class="undo".*?</form>', client.get(response.headers["location"]).text, re.S).group(0)
    assert re.findall(r'name="ids" value="(\d+)"', undo) == ["1", "2"]


def test_discard_takes_more_than_a_thousand_ids(client, db, project):
    result_id = add_result(db, project)
    response = client.post("/projects/Film/inbox/discard", data={"ids": [result_id] * 1001}, follow_redirects=False)
    assert response.headers["location"] == "/projects/Film/inbox?done=discard&count=1&undo=1"


def test_a_result_that_left_the_inbox_is_named_as_such(client, db, project):
    result_id = add_result(db, project)
    data = {"target": "Images", "filename": "boat_v1.png"}
    assert client.post(f"/results/{result_id}/save", data=data).status_code == 200
    gone = "This result has already been saved or discarded."
    for action in ("save", "discard"):
        for headers in ({}, {"HX-Request": "true"}):
            answer = client.post(f"/results/{result_id}/{action}", data=data, headers=headers)
            assert answer.status_code == 400 and gone in answer.text and "not allowed" not in answer.text


def test_discard_several_with_an_unknown_id_discards_nothing(client, db, project):
    first = add_result(db, project, 1)
    for ids in ([first, "nope"], []):
        assert client.post("/projects/Film/inbox/discard", data={"ids": ids}).status_code in (400, 404)
    assert client.post("/projects/Nope/inbox/discard", data={"ids": [first]}).status_code == 404
    assert get_result(db, first)["status"] == "inbox"


def test_folder_field_opens_its_own_list(client, db, project):
    add_result(db, project)
    path = f"Inbox/{JOB[:8]}_1.png"
    for page, folders in ((client.get("/projects/Film/inbox").text, "folders"),
                          (client.get("/projects/Film/details", params={"path": path, "from": "inbox"}).text,
                           "details-folders")):
        # a label around the field would take the list's entries into the field's name
        field = re.search(r'<label for="([\w-]+)">Folder</label>\s*<span class="combo">(<input id="\1"[^>]*>)</span>',
                          page).group(2)
        assert f'data-combobox="{folders}"' in field and " list=" not in field
        assert f'<datalist id="{folders}">' in page and '<option value="References">' in page
        assert 'role="combobox" aria-autocomplete="list" aria-expanded="false"' in field


def test_inbox_notice_ignores_a_count_too_long(client, project):
    response = client.get("/projects/Film/inbox", params={"done": "save", "count": "9" * 5000})
    assert response.status_code == 200
