import json
import os
import shutil
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from PIL import Image

from visuai_atelier import fileops, meta
from visuai_atelier.db import Database
from visuai_atelier.errors import UserError
from visuai_atelier.fileops import (
    create_folder,
    delete_images,
    discard_several,
    discard_trashed,
    list_trash,
    free_name,
    is_inbox,
    managed_folder,
    move_images,
    move_to_reserved,
    place_without_overwrite,
    purge_trash_rows,
    rename_image,
    restore_trashed,
    target_folders,
)
from visuai_atelier.inbox import discard_result, save_result
from visuai_atelier.maintenance import housekeeping
from visuai_atelier.projects import NotFound, create_project
from visuai_atelier.storage import STORAGE_SETTING
from visuai_atelier.web.uploads import upload_stem

from .test_inbox import add_result


@pytest.fixture
def project(settings):
    return create_project(settings, "Film")


@pytest.fixture
def other(settings):
    return create_project(settings, "Other")


@pytest.fixture
def db(settings):
    database = Database(settings.data_dir / "atelier.db")
    database.migrate()
    return database


def image(path, color="teal"):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (8, 8), color).save(path, format="PNG")
    return path


def saved_result(settings, db, project, rel, idx=1):
    """A generated image as inbox.save_result leaves it: file at rel, result 'saved', _meta/<stem>.json."""
    result_id = add_result(db, project, idx)
    folder, filename = rel.rsplit("/", 1)
    save_result(settings, db, result_id, folder, filename)
    return result_id


def row(db, result_id):
    with db.connect() as conn:
        return dict(conn.execute("SELECT * FROM results WHERE id = ?", (result_id,)).fetchone())


def read_json(path):
    return json.loads(path.read_text("utf-8"))


@pytest.fixture
def failing_rename(monkeypatch):
    """After the call, moving a file named so reports an error although the share did it, once."""
    replace = Path.replace

    def arm(name, error):
        errors = [error]

        def renamed_but_failed(path, target):
            moved = replace(path, target)
            if path.name == name and errors:
                raise errors.pop()
            return moved

        monkeypatch.setattr(Path, "replace", renamed_but_failed)

    return arm


def listing(folder):
    return sorted(entry.name for entry in folder.iterdir())


def test_free_name_skips_names_in_any_case(tmp_path):
    (tmp_path / "Sheet.PNG").write_bytes(b"x")
    assert free_name(tmp_path, "sheet", "png").name == "sheet-2.png"


def test_place_without_overwrite_takes_next_name_when_reserved_meanwhile(tmp_path, monkeypatch):
    (tmp_path / "a.png").write_bytes(b"old")
    temp = tmp_path / ".t.partial"
    temp.write_bytes(b"new")
    real, calls = fileops.free_name, []

    def stale(folder, stem, extension):  # first answer is a name taken meanwhile
        calls.append(stem)
        return folder / "a.png" if len(calls) == 1 else real(folder, stem, extension)

    monkeypatch.setattr(fileops, "free_name", stale)
    assert place_without_overwrite(temp, tmp_path, "a", "png").name == "a-2.png"
    assert (tmp_path / "a.png").read_bytes() == b"old"
    assert (tmp_path / "a-2.png").read_bytes() == b"new"
    assert not temp.exists()


def test_free_name_knows_both_spellings_of_an_umlaut(tmp_path):
    (tmp_path / "u\u0308ber.png").write_bytes(b"x")  # as macOS writes it
    assert free_name(tmp_path, "\u00fcber", "png").name == "\u00fcber-2.png"


def test_a_name_without_an_extension_gets_no_dot(tmp_path):
    for expected in ("README", "README-2", "README-3"):
        temp = tmp_path / ".temp"
        temp.write_bytes(b"x")
        assert place_without_overwrite(temp, tmp_path, "README", "").name == expected


@pytest.mark.parametrize("filename,stem", [
    ("C:\\x\\F1 face.png", "F1 face"),
    ("_MG_1234.jpg", "MG_1234"),
    ("#1 Boot.png", "1 Boot"),
    ("Szene 3: Hafen.png", "Szene 3 Hafen"),
    ("a <?> b\t.png", "a b"),
    ("u\u0308ber.png", "\u00fcber"),
    ("name. .png", "name"),
    ("x" * 54 + " y.png", "x" * 54),
    ("x" * 80 + ".png", "x" * 55),
    ("x" * 80 + ".drpextra12", "x" * 49),
    ("README", "README"),
    ("Notiz vom 3. Mai", "Notiz vom 3. Mai"),
    ("archiv.tar.gz", "archiv.tar"),
    (".gitignore", "gitignore"),
    (".env", "env"),
    (".env.local", "env"),
    ("...", "reference"),
    ("Foto\u202egnp.exe", "Foto gnp"),
    ("\u200eIMG\u2066_1\u2069.jpg", "IMG _1"),
    ("CON.png", "reference"),
    ("___.png", "reference"),
    (".png", "reference"),
    ("", "reference"),
])
def test_upload_stem_falls_back_for_invalid_names(filename, stem):
    assert upload_stem(filename, "reference") == stem


def test_managed_folder_allows_root_and_visible_folders(settings, project):
    assert managed_folder(settings, project, "") == project.resolve()
    assert managed_folder(settings, project, "References") == (project / "References").resolve()


@pytest.mark.parametrize("rel", ["../Other", "_meta", "References/_x", "/etc", "References\\a", "missing", ".", "References//"])
def test_managed_folder_refuses_outside_hidden_and_missing(settings, project, rel):
    (project / "References" / "_x").mkdir()
    (settings.base_dir / "Other").mkdir()
    with pytest.raises(NotFound):
        managed_folder(settings, project, rel)


def test_managed_folder_refuses_link_into_hidden_folder(settings, project):
    (project / "Images" / "meta-link").symlink_to(project / "_meta")
    with pytest.raises(NotFound):
        managed_folder(settings, project, "Images/meta-link")


@pytest.mark.parametrize("rel, expected", [
    ("Inbox", True), ("inbox", True), ("INBOX/sub/a.png", True), ("Inbox/a.png", True),
    ("", False), ("Images", False), ("InboxOld", False), ("Images/Inbox", False),
])
def test_is_inbox_ignores_letter_case(settings, rel, expected):
    assert is_inbox(settings, rel) is expected


@pytest.mark.parametrize("rel", ["Inbox", "inbox", "Inbox/sub"])
def test_inbox_is_read_only(settings, project, rel):
    (project / "Inbox" / "sub").mkdir()
    with pytest.raises(UserError) as exc:
        managed_folder(settings, project, rel)
    assert exc.value.key == "error.folder_readonly"


def test_create_folder_one_level(settings, project):
    assert create_folder(settings, project, "References", "Faces") == "References/Faces"
    assert (project / "References" / "Faces").is_dir()
    assert create_folder(settings, project, "", "Extras") == "Extras"


def test_create_folder_refuses_existing_in_any_case(settings, project):
    (project / "References" / "Faces").mkdir()
    with pytest.raises(UserError) as exc:
        create_folder(settings, project, "References", "faces")
    assert (exc.value.key, exc.value.params) == ("error.folder_exists", {"name": "faces"})


@pytest.mark.parametrize("name", ["_x", "a/b", "CON", " lead", ""])
def test_create_folder_refuses_invalid_names(settings, project, name):
    with pytest.raises(UserError) as exc:
        create_folder(settings, project, "References", name)
    assert exc.value.key == "folders.error.invalid_name"
    assert sorted(entry.name for entry in (project / "References").iterdir()) == []


def test_create_folder_in_inbox_is_refused(settings, project):
    with pytest.raises(UserError) as exc:
        create_folder(settings, project, "Inbox", "x")
    assert exc.value.key == "error.folder_readonly"
    assert not (project / "Inbox" / "x").exists()


def test_target_folders_lists_root_first_without_inbox_and_hidden(settings, project):
    (project / "Images" / "Shots" / "S01").mkdir(parents=True)
    (project / "Inbox" / "x").mkdir()
    (project / "Images" / "@eaDir").mkdir()
    assert target_folders(settings, project) == ["", "Images", "Images/Shots", "Images/Shots/S01", "References"]


def test_target_folders_sorts_case_insensitively_and_is_capped(settings, project, monkeypatch):
    for name in ("b", "A", "c"):
        (project / "Images" / name).mkdir()
    assert target_folders(settings, project) == ["", "Images", "Images/A", "Images/b", "Images/c", "References"]
    monkeypatch.setattr(fileops, "MAX_TARGET_FOLDERS", 3)
    assert target_folders(settings, project) == ["", "Images", "Images/A"]


# --- move and rename --------------------------------------------------------------------


def test_move_plain_images_within_project(settings, db, project):
    image(project / "References" / "a.png")
    image(project / "References" / "b.jpg")
    report = move_images(settings, db, "Film", "References", ["a.png", "b.jpg"], "Film", "Images")
    assert (report.moved, report.skipped, report.missing) == (["a.png", "b.jpg"], [], [])
    assert listing(project / "Images") == ["a.png", "b.jpg"]
    assert listing(project / "References") == []


def test_move_into_subfolder_and_top_level(settings, db, project):
    (project / "Images" / "Shots").mkdir()
    image(project / "References" / "a.png")
    move_images(settings, db, "Film", "References", ["a.png"], "Film", "Images/Shots")
    move_images(settings, db, "Film", "Images/Shots", ["a.png"], "Film", "")
    assert (project / "a.png").is_file()


def test_move_skips_name_taken_in_any_case(settings, db, project):
    image(project / "References" / "a.png", "red")
    image(project / "Images" / "A.PNG", "blue")
    report = move_images(settings, db, "Film", "References", ["a.png"], "Film", "Images")
    assert (report.moved, report.skipped, report.missing) == ([], ["a.png"], [])
    assert listing(project / "References") == ["a.png"]
    assert listing(project / "Images") == ["A.PNG"]


def test_move_reports_vanished_and_bad_names(settings, db, project):
    image(project / "References" / "a.png")
    (project / "References" / "notes.txt").write_text("x")
    image(project / "x.png")
    names = ["gone.png", "../x.png", "notes.txt", "a.png"]
    report = move_images(settings, db, "Film", "References", names, "Film", "Images")
    assert report.moved == ["a.png"]
    assert report.missing == ["gone.png", "../x.png", "notes.txt"]
    assert (project / "x.png").is_file()
    assert (project / "References" / "notes.txt").is_file()


def test_move_refuses_same_folder_and_empty_selection(settings, db, project):
    image(project / "References" / "a.png")
    with pytest.raises(UserError) as exc:
        move_images(settings, db, "Film", "References", ["a.png"], "Film", "References")
    assert exc.value.key == "error.same_folder"
    with pytest.raises(UserError) as exc:
        move_images(settings, db, "Film", "References", [], "Film", "Images")
    assert exc.value.key == "error.nothing_selected"


@pytest.mark.parametrize("target", ["../Other", "_meta", "Inbox", "/tmp", "Images/../../Other"])
def test_move_refuses_bad_targets(settings, db, project, other, target):
    image(project / "References" / "a.png")
    with pytest.raises((NotFound, UserError)):
        move_images(settings, db, "Film", "References", ["a.png"], "Film", target)
    assert listing(project / "References") == ["a.png"]


@pytest.mark.parametrize("source", ["Inbox", "_meta", "../Other"])
def test_move_refuses_bad_sources(settings, db, project, other, source):
    image(project / "Inbox" / "a.png")
    with pytest.raises((NotFound, UserError)):
        move_images(settings, db, "Film", source, ["a.png"], "Film", "Images")
    assert listing(project / "Inbox") == ["a.png"]


def test_move_to_unknown_project_is_not_found(settings, db, project):
    image(project / "References" / "a.png")
    for target_project in ("Missing", "../Film", "_x"):
        with pytest.raises(NotFound):
            move_images(settings, db, "Film", "References", ["a.png"], target_project, "Images")
    assert listing(project / "References") == ["a.png"]


def test_move_saved_result_within_project_follows_json_and_db(settings, db, project):
    rid = saved_result(settings, db, project, "Images/F1_v1.png")
    move_images(settings, db, "Film", "Images", ["F1_v1.png"], "Film", "References")
    meta = read_json(project / "_meta" / "F1_v1.json")
    assert meta["saved_path"] == "References/F1_v1.png"
    assert (row(db, rid)["status"], row(db, rid)["saved_path"]) == ("saved", "References/F1_v1.png")
    assert row(db, rid)["meta_path"] == "_meta/F1_v1.json"


def test_move_saved_result_to_other_project_copies_json(settings, db, project, other):
    rid = saved_result(settings, db, project, "Images/F1_v1.png")
    move_images(settings, db, "Film", "Images", ["F1_v1.png"], "Other", "Images")
    assert (other / "Images" / "F1_v1.png").is_file()
    new = read_json(other / "_meta" / "F1_v1.json")
    old = read_json(project / "_meta" / "F1_v1.json")
    assert new["saved_path"] == "Images/F1_v1.png" and new["moved_from"] == "Film/Images/F1_v1.png"
    assert new["job_id"] == old["job_id"]
    assert "saved_path" not in old and old["moved_to"] == "Other/Images/F1_v1.png"
    assert (row(db, rid)["status"], row(db, rid)["saved_path"]) == ("moved", None)
    assert listing(project / "_original") == ["a1b2c3d4_1.png"]


def test_move_saved_result_without_json_updates_db(settings, db, project):
    rid = saved_result(settings, db, project, "Images/F1_v1.png")
    (project / "_meta" / "F1_v1.json").unlink()
    move_images(settings, db, "Film", "Images", ["F1_v1.png"], "Film", "References")
    assert row(db, rid)["saved_path"] == "References/F1_v1.png"
    assert listing(project / "_meta") == []


def test_json_follows_back_and_forth_and_old_json_does_not_match_new_file(settings, db, project, other):
    rid = saved_result(settings, db, project, "Images/F1_v1.png")
    move_images(settings, db, "Film", "Images", ["F1_v1.png"], "Other", "Images")
    move_images(settings, db, "Other", "Images", ["F1_v1.png"], "Film", "References")
    assert "saved_path" not in read_json(other / "_meta" / "F1_v1.json")
    back = [name for name in listing(project / "_meta") if name != "F1_v1.json"]
    assert len(back) == 1
    returned = read_json(project / "_meta" / back[0])
    assert returned["saved_path"] == "References/F1_v1.png"
    assert returned["moved_from"] == "Other/Images/F1_v1.png"
    assert (row(db, rid)["status"], row(db, rid)["saved_path"]) == ("saved", "References/F1_v1.png")

    # A new, unrelated file at the old path: no JSON belongs to it.
    image(project / "Images" / "F1_v1.png", "red")
    before = {name: (project / "_meta" / name).read_text("utf-8") for name in listing(project / "_meta")}
    rename_image(settings, db, "Film", "Images", "F1_v1.png", "Unrelated")
    after = {name: (project / "_meta" / name).read_text("utf-8") for name in listing(project / "_meta")}
    assert after == before

    # The returned image still finds its JSON.
    rename_image(settings, db, "Film", "References", "F1_v1.png", "F1_final")
    assert read_json(project / "_meta" / "F1_final.json")["saved_path"] == "References/F1_final.png"
    assert back[0] not in listing(project / "_meta")


def test_rename_keeps_extension_and_follows_json(settings, db, project):
    rid = saved_result(settings, db, project, "Images/F1_v1.png")
    assert rename_image(settings, db, "Film", "Images", "F1_v1.png", "F1_final") == "F1_final.png"
    assert listing(project / "Images") == ["F1_final.png"]
    assert listing(project / "_meta") == ["F1_final.json"]
    assert read_json(project / "_meta" / "F1_final.json")["saved_path"] == "Images/F1_final.png"
    assert (row(db, rid)["saved_path"], row(db, rid)["meta_path"]) == ("Images/F1_final.png", "_meta/F1_final.json")


def test_rename_plain_image(settings, db, project):
    image(project / "References" / "a.WEBP")
    assert rename_image(settings, db, "Film", "References", "a.WEBP", "Face") == "Face.WEBP"
    assert listing(project / "References") == ["Face.WEBP"]


def test_rename_refuses_existing_name_in_any_case(settings, db, project):
    image(project / "Images" / "a.png", "red")
    image(project / "Images" / "B.PNG", "blue")
    with pytest.raises(UserError) as exc:
        rename_image(settings, db, "Film", "Images", "a.png", "b")
    assert (exc.value.key, exc.value.params) == ("error.name_exists", {"name": "b.png"})
    assert listing(project / "Images") == ["B.PNG", "a.png"]


def test_rename_only_case_works(settings, db, project):
    original = image(project / "Images" / "f1.png").read_bytes()
    assert rename_image(settings, db, "Film", "Images", "f1.png", "F1") == "F1.png"
    assert listing(project / "Images") == ["F1.png"]
    assert (project / "Images" / "F1.png").read_bytes() == original


def test_rename_to_same_name_changes_nothing(settings, db, project):
    image(project / "Images" / "f1.png")
    image(project / "Images" / "_MG_1.jpg.png")
    assert rename_image(settings, db, "Film", "Images", "f1.png", "f1") == "f1.png"
    assert rename_image(settings, db, "Film", "Images", "_MG_1.jpg.png", "_MG_1.jpg") == "_MG_1.jpg.png"
    assert listing(project / "Images") == ["_MG_1.jpg.png", "f1.png"]


def test_dotless_i_is_another_name(settings, db, project):
    image(project / "Images" / "\u0131l\u0131k.png")
    image(project / "Images" / "a.png")
    assert rename_image(settings, db, "Film", "Images", "a.png", "ilik") == "ilik.png"
    assert listing(project / "Images") == ["ilik.png", "\u0131l\u0131k.png"]


@pytest.mark.parametrize("stem", ["_x", "a/b", "CON", ""])
def test_rename_refuses_invalid_names(settings, db, project, stem):
    image(project / "Images" / "a.png")
    with pytest.raises(UserError) as exc:
        rename_image(settings, db, "Film", "Images", "a.png", stem)
    assert exc.value.key == "error.file_name"
    assert listing(project / "Images") == ["a.png"]


def test_rename_names_the_length_left_for_the_name(settings, db, project):
    image(project / "Images" / "a.png")
    assert rename_image(settings, db, "Film", "Images", "a.png", "x" * 60) == "x" * 60 + ".png"
    with pytest.raises(UserError) as exc:
        rename_image(settings, db, "Film", "Images", "x" * 60 + ".png", "y" * 61)
    assert exc.value.key == "error.file_name_length" and exc.value.params == {"max": 60}


@pytest.mark.parametrize("name", ["gone.png", "../a.png", "notes.txt"])
def test_rename_missing_or_bad_file_is_not_found(settings, db, project, name):
    image(project / "a.png")
    (project / "Images" / "notes.txt").write_text("x")
    with pytest.raises(NotFound):
        rename_image(settings, db, "Film", "Images", name, "new")
    assert (project / "a.png").is_file()


def test_rename_in_inbox_is_refused(settings, db, project):
    image(project / "Inbox" / "a.png")
    with pytest.raises(UserError) as exc:
        rename_image(settings, db, "Film", "Inbox", "a.png", "b")
    assert exc.value.key == "error.folder_readonly"


def test_case_safe_rename_never_overwrites(tmp_path):
    source = tmp_path / "f1.png"
    source.write_bytes(b"mine")
    (tmp_path / "F1.png").write_bytes(b"theirs")  # appeared meanwhile (case-sensitive file system)
    with pytest.raises(FileExistsError):
        fileops._rename_case_safe(source, tmp_path / "F1.png")
    assert (source.read_bytes(), (tmp_path / "F1.png").read_bytes()) == (b"mine", b"theirs")
    assert listing(tmp_path) == ["F1.png", "f1.png"]


# --- failures leave no placeholder ------------------------------------------------------


def refuse_replace(monkeypatch, name):
    """Path.replace fails with PermissionError for a source called name (e.g. a read-only SMB folder)."""
    real = Path.replace

    def replace(self, target):
        if self.name == name:
            raise PermissionError(13, "Permission denied", str(self))
        return real(self, target)

    monkeypatch.setattr(Path, "replace", replace)


def test_failed_move_leaves_no_placeholder(settings, db, project, monkeypatch):
    image(project / "References" / "a.png")
    refuse_replace(monkeypatch, "a.png")
    with pytest.raises(PermissionError):
        move_images(settings, db, "Film", "References", ["a.png"], "Film", "Images")
    assert listing(project / "Images") == []
    assert listing(project / "References") == ["a.png"]


def test_failed_rename_leaves_no_placeholder(settings, db, project, monkeypatch):
    image(project / "Images" / "a.png")
    refuse_replace(monkeypatch, "a.png")
    with pytest.raises(PermissionError):
        rename_image(settings, db, "Film", "Images", "a.png", "b")
    assert listing(project / "Images") == ["a.png"]


def test_failed_case_rename_restores_the_file(settings, db, project, monkeypatch):
    image(project / "Images" / "f1.png")
    real = Path.replace

    def replace(self, target):
        if self.name.startswith(".rename-") and Path(target).name == "F1.png":
            raise PermissionError(13, "Permission denied", str(self))
        return real(self, target)

    monkeypatch.setattr(Path, "replace", replace)
    with pytest.raises(PermissionError):
        rename_image(settings, db, "Film", "Images", "f1.png", "F1")
    monkeypatch.undo()
    assert sorted(entry.name for entry in (project / "Images").iterdir()) == ["f1.png"]


def test_failed_upload_placement_leaves_no_placeholder(tmp_path, monkeypatch):
    temp = tmp_path / ".t.partial"
    temp.write_bytes(b"new")
    refuse_replace(monkeypatch, ".t.partial")
    with pytest.raises(PermissionError):
        place_without_overwrite(temp, tmp_path, "a", "png")
    assert sorted(entry.name for entry in tmp_path.iterdir()) == [".t.partial"]


# --- typed extension, rollback, moving back ---------------------------------------------


@pytest.mark.parametrize("typed", ["F1.png", "F1.PNG", " F1.png"])
def test_rename_ignores_a_typed_extension(settings, db, project, typed):
    image(project / "Images" / "a.png")
    assert rename_image(settings, db, "Film", "Images", "a.png", typed.strip()) == "F1.png"
    assert listing(project / "Images") == ["F1.png"]


def test_rename_keeps_other_dots(settings, db, project):
    image(project / "Images" / "a.png")
    assert rename_image(settings, db, "Film", "Images", "a.png", "F1.2") == "F1.2.png"
    assert rename_image(settings, db, "Film", "Images", "F1.2.png", "F1.jpg") == "F1.png"


def snapshot(folder):
    return {path.relative_to(folder).as_posix(): path.read_bytes() for path in folder.rglob("*") if path.is_file()}


def fail_write_meta(monkeypatch, on_call=1):
    real, calls = fileops.write_meta, []

    def write_meta(path, data):
        calls.append(path)
        if len(calls) == on_call:
            raise PermissionError(13, "Permission denied", str(path))
        return real(path, data)

    for module in (fileops, meta):  # meta.write_new_meta calls it too
        monkeypatch.setattr(module, "write_meta", write_meta)


@pytest.mark.parametrize("target", ["References", "Images/Shots"])
def test_move_within_project_is_undone_when_meta_cannot_be_written(settings, db, project, monkeypatch, target):
    (project / "Images" / "Shots").mkdir()
    rid = saved_result(settings, db, project, "Images/F1_v1.png")
    before, row_before = snapshot(project), row(db, rid)
    fail_write_meta(monkeypatch)
    with pytest.raises(PermissionError):
        move_images(settings, db, "Film", "Images", ["F1_v1.png"], "Film", target)
    assert snapshot(project) == before
    assert row(db, rid) == row_before


@pytest.mark.parametrize("on_call", [1, 2])
def test_move_to_other_project_is_undone_when_meta_cannot_be_written(settings, db, project, other, monkeypatch,
                                                                      on_call):
    rid = saved_result(settings, db, project, "Images/F1_v1.png")
    before, before_other, row_before = snapshot(project), snapshot(other), row(db, rid)
    fail_write_meta(monkeypatch, on_call)
    with pytest.raises(PermissionError):
        move_images(settings, db, "Film", "Images", ["F1_v1.png"], "Other", "Images")
    assert snapshot(project) == before
    assert snapshot(other) == before_other
    assert row(db, rid) == row_before


def test_move_to_other_project_is_undone_when_the_database_fails(settings, db, project, other, monkeypatch):
    rid = saved_result(settings, db, project, "Images/F1_v1.png")
    before, before_other, row_before = snapshot(project), snapshot(other), row(db, rid)

    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(fileops, "update_result", broken)
    with pytest.raises(sqlite3.OperationalError):
        move_images(settings, db, "Film", "Images", ["F1_v1.png"], "Other", "Images")
    assert (snapshot(project), snapshot(other), row(db, rid)) == (before, before_other, row_before)


@pytest.mark.parametrize("new_stem", ["F1_final", "f1_v1"])
def test_rename_is_undone_when_meta_cannot_be_written(settings, db, project, monkeypatch, new_stem):
    rid = saved_result(settings, db, project, "Images/F1_v1.png")
    before, row_before = snapshot(project), row(db, rid)
    fail_write_meta(monkeypatch)
    with pytest.raises(PermissionError):
        rename_image(settings, db, "Film", "Images", "F1_v1.png", new_stem)
    assert snapshot(project) == before
    assert row(db, rid) == row_before


def test_rename_is_undone_when_the_database_fails(settings, db, project, monkeypatch):
    rid = saved_result(settings, db, project, "Images/F1_v1.png")
    before, row_before = snapshot(project), row(db, rid)

    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(fileops, "update_result", broken)
    with pytest.raises(sqlite3.OperationalError):
        rename_image(settings, db, "Film", "Images", "F1_v1.png", "F1_final")
    assert (snapshot(project), row(db, rid)) == (before, row_before)


def test_moving_back_to_the_home_project_restores_the_result(settings, db, project, other):
    rid = saved_result(settings, db, project, "Images/F1_v1.png")
    move_images(settings, db, "Film", "Images", ["F1_v1.png"], "Other", "Images")
    move_images(settings, db, "Other", "Images", ["F1_v1.png"], "Film", "References")
    result = row(db, rid)
    assert (result["status"], result["saved_path"]) == ("saved", "References/F1_v1.png")
    assert read_json(project / result["meta_path"])["saved_path"] == "References/F1_v1.png"
    # a third trip finds the result through the database again
    move_images(settings, db, "Film", "References", ["F1_v1.png"], "Other", "Images")
    assert (row(db, rid)["status"], row(db, rid)["saved_path"]) == ("moved", None)


# --- delete into the trash -------------------------------------------------------------------

NOW = datetime(2026, 12, 18, 9, 30, tzinfo=UTC)
DAY = "_trash/2026-12-18"


def test_delete_moves_plain_image_into_the_day_folder(settings, db, project):
    image(project / "References" / "sheet.png")
    report = delete_images(settings, db, "Film", "References", ["sheet.png"], NOW)
    assert (report.deleted, report.missing) == (["sheet.png"], [])
    assert listing(project / "References") == []
    assert (project / DAY / "References" / "sheet.png").is_file()


def test_delete_saved_result_takes_json_and_marks_the_result(settings, db, project):
    rid = saved_result(settings, db, project, "Images/F1_v1.png")
    meta_before = read_json(project / "_meta" / "F1_v1.json")
    delete_images(settings, db, "Film", "Images", ["F1_v1.png"], NOW)
    assert (project / DAY / "Images" / "F1_v1.png").is_file()
    assert listing(project / "_meta") == []
    assert read_json(project / DAY / "_meta" / "F1_v1.json") == meta_before  # still names the old place
    assert (row(db, rid)["status"], row(db, rid)["saved_path"]) == ("deleted", None)
    assert row(db, rid)["meta_path"] == f"{DAY}/_meta/F1_v1.json"
    assert listing(project / "_original") == ["a1b2c3d4_1.png"]  # the original stays


def test_delete_keeps_the_subfolder_path(settings, db, project):
    image(project / "Images" / "Scene 1" / "F1.png")
    delete_images(settings, db, "Film", "Images/Scene 1", ["F1.png"], NOW)
    assert (project / DAY / "Images" / "Scene 1" / "F1.png").is_file()
    assert listing(project / "Images" / "Scene 1") == []


def test_delete_from_the_top_level(settings, db, project):
    image(project / "loose.png")
    delete_images(settings, db, "Film", "", ["loose.png"], NOW)
    assert (project / DAY / "loose.png").is_file()


def test_delete_same_name_twice_a_day_never_overwrites(settings, db, project):
    image(project / "Images" / "F1.png", "red")
    delete_images(settings, db, "Film", "Images", ["F1.png"], NOW)
    image(project / "Images" / "f1.PNG", "blue")
    delete_images(settings, db, "Film", "Images", ["f1.PNG"], NOW)
    assert listing(project / DAY / "Images") == ["F1.png", "f1-2.PNG"]
    assert Image.open(project / DAY / "Images" / "F1.png").getpixel((0, 0)) == (255, 0, 0)


def test_delete_names_the_json_after_the_image_in_the_trash(settings, db, project):
    image(project / DAY / "Images" / "F1_v1.png")  # deleted earlier the same day
    (project / DAY / "_meta").mkdir(parents=True)
    (project / DAY / "_meta" / "F1_v1.json").write_text("{}", "utf-8")
    rid = saved_result(settings, db, project, "Images/F1_v1.png")
    delete_images(settings, db, "Film", "Images", ["F1_v1.png"], NOW)
    assert listing(project / DAY / "Images") == ["F1_v1-2.png", "F1_v1.png"]
    assert read_json(project / DAY / "_meta" / "F1_v1-2.json")["saved_path"] == "Images/F1_v1.png"
    assert row(db, rid)["meta_path"] == f"{DAY}/_meta/F1_v1-2.json"


def test_delete_without_json_still_marks_the_result(settings, db, project):
    rid = saved_result(settings, db, project, "Images/F1_v1.png")
    (project / "_meta" / "F1_v1.json").unlink()
    delete_images(settings, db, "Film", "Images", ["F1_v1.png"], NOW)
    assert (project / DAY / "Images" / "F1_v1.png").is_file()
    assert row(db, rid)["status"] == "deleted"
    assert not (project / DAY / "_meta").exists()


def test_delete_with_unreadable_json_leaves_it_alone(settings, db, project):
    rid = saved_result(settings, db, project, "Images/F1_v1.png")
    (project / "_meta" / "F1_v1.json").write_text("{broken", "utf-8")
    delete_images(settings, db, "Film", "Images", ["F1_v1.png"], NOW)
    assert (project / DAY / "Images" / "F1_v1.png").is_file()
    assert listing(project / "_meta") == ["F1_v1.json"]
    assert row(db, rid)["status"] == "deleted"


def test_delete_reports_vanished_and_bad_names(settings, db, project):
    image(project / "Images" / "a.png")
    (project / "Images" / "notes.txt").write_text("x")
    report = delete_images(settings, db, "Film", "Images", ["a.png", "gone.png", "notes.txt", "../x.png", "a.png"],
                           NOW)
    assert (report.deleted, report.missing) == (["a.png"], ["gone.png", "notes.txt", "../x.png"])
    assert listing(project / "Images") == ["notes.txt"]


def test_delete_refuses_empty_selection(settings, db, project):
    with pytest.raises(UserError) as error:
        delete_images(settings, db, "Film", "Images", [], NOW)
    assert error.value.key == "error.nothing_selected"


@pytest.mark.parametrize("source,error", [("Inbox", UserError), ("_meta", NotFound), ("_trash", NotFound),
                                          ("../Other", NotFound)])
def test_delete_refuses_inbox_and_hidden_folders(settings, db, project, other, source, error):
    image(project / "_trash" / "x.png")
    image(project / "Inbox" / "x.png")
    with pytest.raises(error):
        delete_images(settings, db, "Film", source, ["x.png"], NOW)
    assert (project / "Inbox" / "x.png").is_file() and (project / "_trash" / "x.png").is_file()


def test_failed_delete_leaves_no_placeholder(settings, db, project, monkeypatch):
    image(project / "References" / "a.png")
    refuse_replace(monkeypatch, "a.png")
    with pytest.raises(PermissionError):
        delete_images(settings, db, "Film", "References", ["a.png"], NOW)
    assert listing(project / "References") == ["a.png"]
    assert not list((project / "_trash").rglob("*.png"))


def test_delete_is_undone_when_the_json_cannot_follow(settings, db, project, monkeypatch):
    rid = saved_result(settings, db, project, "Images/F1_v1.png")
    before, row_before = snapshot(project), row(db, rid)
    refuse_replace(monkeypatch, "F1_v1.json")
    with pytest.raises(PermissionError):
        delete_images(settings, db, "Film", "Images", ["F1_v1.png"], NOW)
    assert snapshot(project) == before
    assert row(db, rid) == row_before


def test_delete_is_undone_when_the_database_fails(settings, db, project, monkeypatch):
    rid = saved_result(settings, db, project, "Images/F1_v1.png")
    before, row_before = snapshot(project), row(db, rid)

    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(fileops, "update_result", broken)
    with pytest.raises(sqlite3.OperationalError):
        delete_images(settings, db, "Film", "Images", ["F1_v1.png"], NOW)
    assert snapshot(project) == before
    assert row(db, rid) == row_before


def test_custom_trash_folder_name(tmp_path):
    from .conftest import make_settings

    settings = make_settings(tmp_path, folder_trash=".papierkorb")
    project = create_project(settings, "Film")
    database = Database(settings.data_dir / "atelier.db")
    database.migrate()
    image(project / "Images" / "a.png")
    delete_images(settings, database, "Film", "Images", ["a.png"], NOW)
    assert (project / ".papierkorb" / "2026-12-18" / "Images" / "a.png").is_file()


# --- the list of deleted images: restore, delete for good ---------------------------------


def trash_rows(db):
    with db.connect() as conn:
        return [dict(r) for r in conn.execute("SELECT * FROM trash ORDER BY id")]


def test_delete_records_each_image(settings, db, project):
    rid = saved_result(settings, db, project, "Images/F1_v1.png")
    image(project / "References" / "sheet.png")
    delete_images(settings, db, "Film", "Images", ["F1_v1.png"], NOW)
    delete_images(settings, db, "Film", "References", ["sheet.png"], NOW)
    first, second = trash_rows(db)
    assert {k: first[k] for k in ("project", "original_path", "trash_path", "meta_original", "meta_trash",
                                  "result_id", "deleted_at")} == {
        "project": "Film", "original_path": "Images/F1_v1.png", "trash_path": f"{DAY}/Images/F1_v1.png",
        "meta_original": "_meta/F1_v1.json", "meta_trash": f"{DAY}/_meta/F1_v1.json", "result_id": rid,
        "deleted_at": NOW.isoformat()}
    assert (second["original_path"], second["meta_original"], second["result_id"]) == ("References/sheet.png", None,
                                                                                      None)


def test_delete_is_undone_when_the_list_cannot_be_written(settings, db, project, monkeypatch):
    rid = saved_result(settings, db, project, "Images/F1_v1.png")
    before, row_before = snapshot(project), row(db, rid)

    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(fileops, "_record_trash", broken)
    with pytest.raises(sqlite3.OperationalError):
        delete_images(settings, db, "Film", "Images", ["F1_v1.png"], NOW)
    assert snapshot(project) == before
    assert row(db, rid) == row_before
    assert trash_rows(db) == []


def test_list_trash_newest_first_with_days_left(settings, db, project):
    image(project / "Images" / "a.png")
    image(project / "Images" / "b.png")
    delete_images(settings, db, "Film", "Images", ["a.png"], NOW - timedelta(days=10, hours=1))
    delete_images(settings, db, "Film", "Images", ["b.png"], NOW)
    items = list_trash(settings, db, "Film", NOW)
    assert [(i.name, i.folder, i.days_left) for i in items] == [("b.png", "Images", 30), ("a.png", "Images", 20)]
    assert items[0].trash_path == f"{DAY}/Images/b.png"
    assert items[0].deleted_at == NOW


def test_list_trash_drops_images_removed_over_the_share(settings, db, project, other):
    image(project / "Images" / "a.png")
    image(project / "Images" / "b.png")
    delete_images(settings, db, "Film", "Images", ["a.png", "b.png"], NOW)
    (project / DAY / "Images" / "a.png").unlink()
    assert [i.name for i in list_trash(settings, db, "Film", NOW)] == ["b.png"]
    assert [r["original_path"] for r in trash_rows(db)] == ["Images/b.png"]
    assert list_trash(settings, db, "Other", NOW) == []


def test_list_trash_shows_the_name_it_had(settings, db, project):
    image(project / DAY / "Images" / "F1.png")
    image(project / "Images" / "F1.png")
    delete_images(settings, db, "Film", "Images", ["F1.png"], NOW)
    [item] = list_trash(settings, db, "Film", NOW)
    assert (item.name, item.trash_path) == ("F1.png", f"{DAY}/Images/F1-2.png")


def test_restore_puts_the_image_and_json_back(settings, db, project):
    rid = saved_result(settings, db, project, "Images/F1_v1.png")
    meta_before = read_json(project / "_meta" / "F1_v1.json")
    delete_images(settings, db, "Film", "Images", ["F1_v1.png"], NOW)
    [item] = list_trash(settings, db, "Film", NOW)
    assert restore_trashed(settings, db, "Film", item.id) == "Images/F1_v1.png"
    assert (project / "Images" / "F1_v1.png").is_file()
    assert read_json(project / "_meta" / "F1_v1.json") == meta_before
    assert (row(db, rid)["status"], row(db, rid)["saved_path"], row(db, rid)["meta_path"]) == (
        "saved", "Images/F1_v1.png", "_meta/F1_v1.json")
    assert trash_rows(db) == []
    assert not list((project / "_trash").rglob("*.*"))


def test_restore_recreates_a_missing_folder(settings, db, project):
    image(project / "Images" / "Scene 1" / "S1.png")
    delete_images(settings, db, "Film", "Images/Scene 1", ["S1.png"], NOW)
    (project / "Images" / "Scene 1").rmdir()
    [item] = list_trash(settings, db, "Film", NOW)
    assert restore_trashed(settings, db, "Film", item.id) == "Images/Scene 1/S1.png"
    assert (project / "Images" / "Scene 1" / "S1.png").is_file()


def test_restore_never_overwrites(settings, db, project):
    rid = saved_result(settings, db, project, "Images/F1_v1.png")
    delete_images(settings, db, "Film", "Images", ["F1_v1.png"], NOW)
    image(project / "Images" / "f1_V1.png", "red")  # the name was taken meanwhile, other case
    (project / "_meta" / "F1_v1.json").write_text("{}", "utf-8")
    [item] = list_trash(settings, db, "Film", NOW)
    assert restore_trashed(settings, db, "Film", item.id) == "Images/F1_v1-2.png"
    assert listing(project / "Images") == ["F1_v1-2.png", "f1_V1.png"]
    assert read_json(project / "_meta" / "F1_v1-2.json")["saved_path"] == "Images/F1_v1-2.png"
    assert read_json(project / "_meta" / "F1_v1.json") == {}
    assert (row(db, rid)["saved_path"], row(db, rid)["meta_path"]) == ("Images/F1_v1-2.png", "_meta/F1_v1-2.json")


def test_restore_plain_image_without_json(settings, db, project):
    image(project / "References" / "sheet.png")
    delete_images(settings, db, "Film", "References", ["sheet.png"], NOW)
    [item] = list_trash(settings, db, "Film", NOW)
    assert restore_trashed(settings, db, "Film", item.id) == "References/sheet.png"
    assert listing(project / "_meta") == []


def test_restore_does_not_revive_a_result_saved_elsewhere(settings, db, project):
    rid = saved_result(settings, db, project, "Images/F1_v1.png")
    delete_images(settings, db, "Film", "Images", ["F1_v1.png"], NOW)
    fileops.update_result(db, rid, status="saved", saved_path="Images/other.png")  # changed meanwhile
    [item] = list_trash(settings, db, "Film", NOW)
    restore_trashed(settings, db, "Film", item.id)
    assert row(db, rid)["saved_path"] == "Images/other.png"


def test_restore_is_undone_when_the_database_fails(settings, db, project, monkeypatch):
    rid = saved_result(settings, db, project, "Images/F1_v1.png")
    delete_images(settings, db, "Film", "Images", ["F1_v1.png"], NOW)
    [item] = list_trash(settings, db, "Film", NOW)
    before, row_before, trash_before = snapshot(project), row(db, rid), trash_rows(db)

    def broken(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(fileops, "update_result", broken)
    with pytest.raises(sqlite3.OperationalError):
        restore_trashed(settings, db, "Film", item.id)
    assert snapshot(project) == before
    assert (row(db, rid), trash_rows(db)) == (row_before, trash_before)


def test_restore_of_an_image_gone_from_the_trash(settings, db, project):
    image(project / "Images" / "a.png")
    delete_images(settings, db, "Film", "Images", ["a.png"], NOW)
    [item] = list_trash(settings, db, "Film", NOW)
    (project / item.trash_path).unlink()
    with pytest.raises(UserError) as error:
        restore_trashed(settings, db, "Film", item.id)
    assert error.value.key == "error.trash_gone"
    assert trash_rows(db) == []


@pytest.mark.parametrize("project_name,trash_id", [("Other", None), ("Film", 999)])
def test_restore_and_discard_unknown_entries_are_not_found(settings, db, project, other, project_name, trash_id):
    image(project / "Images" / "a.png")
    delete_images(settings, db, "Film", "Images", ["a.png"], NOW)
    [item] = list_trash(settings, db, "Film", NOW)
    with pytest.raises(NotFound):
        restore_trashed(settings, db, project_name, trash_id or item.id)
    with pytest.raises(NotFound):
        discard_trashed(settings, db, project_name, trash_id or item.id)
    assert len(trash_rows(db)) == 1


def test_restore_refuses_a_row_pointing_outside_the_trash(settings, db, project):
    image(project / "Images" / "keep.png")
    with db.connect() as conn:
        conn.execute("""INSERT INTO trash (project, original_path, trash_path, deleted_at)
                        VALUES ('Film', 'References/keep.png', 'Images/keep.png', ?)""", (NOW.isoformat(),))
    with pytest.raises(NotFound):
        restore_trashed(settings, db, "Film", 1)
    with pytest.raises(NotFound):
        discard_trashed(settings, db, "Film", 1)
    assert (project / "Images" / "keep.png").is_file()


def test_discard_deletes_for_good(settings, db, project):
    rid = saved_result(settings, db, project, "Images/F1_v1.png")
    delete_images(settings, db, "Film", "Images", ["F1_v1.png"], NOW)
    [item] = list_trash(settings, db, "Film", NOW)
    discard_trashed(settings, db, "Film", item.id)
    assert not list((project / "_trash").rglob("*.*"))
    assert trash_rows(db) == []
    assert row(db, rid)["status"] == "deleted"
    assert listing(project / "_original") == []


def test_discard_several_skips_entries_already_gone(settings, db, project):
    for idx in (1, 2, 3):
        saved_result(settings, db, project, f"Images/F{idx}.png", idx)
    ids = delete_images(settings, db, "Film", "Images", ["F1.png", "F2.png", "F3.png"], NOW).trash_ids
    discard_trashed(settings, db, "Film", ids[0])
    assert discard_several(settings, db, "Film", [*ids, ids[2]]) == 2
    assert trash_rows(db) == [] and listing(project / "_original") == []


# --- originals of images deleted for good ---------------------------------------------------


def housekeeping_after(settings, db, clock, **time):
    clock.advance(**time)
    housekeeping(settings, db, clock)


def test_originals_go_with_their_images_after_trash_days(settings, db, project, clock):
    discard_result(settings, db, add_result(db, project, 1), clock())
    saved_result(settings, db, project, "Images/F2.png", 2)
    delete_images(settings, db, "Film", "Images", ["F2.png"], clock())
    saved_result(settings, db, project, "Images/kept.png", 3)
    add_result(db, project, 4)
    image(project / "_original" / "of_no_result.png")
    before = listing(project / "_original")
    housekeeping_after(settings, db, clock, days=30)
    assert listing(project / "_original") == before and len(trash_rows(db)) == 2
    housekeeping_after(settings, db, clock, minutes=1)
    assert listing(project / "_original") == ["a1b2c3d4_3.png", "a1b2c3d4_4.png", "of_no_result.png"]
    assert trash_rows(db) == []


def test_restored_images_keep_their_originals(settings, db, project, clock):
    discarded = discard_result(settings, db, add_result(db, project, 1), clock())
    saved_result(settings, db, project, "Images/F2.png", 2)
    deleted = delete_images(settings, db, "Film", "Images", ["F2.png"], clock()).trash_ids
    for trash_id in (discarded, *deleted):
        restore_trashed(settings, db, "Film", trash_id)
    housekeeping_after(settings, db, clock, days=31)
    assert listing(project / "_original") == ["a1b2c3d4_1.png", "a1b2c3d4_2.png"]


def test_an_image_taken_out_of_the_trash_on_the_share_keeps_its_original(settings, db, project, clock):
    saved_result(settings, db, project, "Images/F1.png")
    delete_images(settings, db, "Film", "Images", ["F1.png"], clock())
    [trashed] = (project / "_trash").rglob("F1.png")
    trashed.rename(project / "Images" / "F1.png")
    housekeeping_after(settings, db, clock, days=31)
    assert listing(project / "_original") == ["a1b2c3d4_1.png"]
    assert trash_rows(db) == []


def test_a_second_image_under_the_same_name_in_the_trash_leaves_the_first_original(settings, db, project, clock):
    for number in (1, 2):
        saved_result(settings, db, project, "Images/F1.png", number)
        delete_images(settings, db, "Film", "Images", ["F1.png"], clock())
        if number == 1:
            [trashed] = (project / "_trash").rglob("F1.png")
            trashed.rename(project / "Images" / "back.png")
    assert len(trash_rows(db)) == 1
    housekeeping_after(settings, db, clock, days=31)
    assert listing(project / "_original") == ["a1b2c3d4_1.png"]


def test_an_image_deleted_in_another_project_keeps_its_original(settings, db, project, other, clock):
    for number, name in ((1, "stays_there.png"), (2, "comes_back.png")):
        saved_result(settings, db, project, f"Images/{name}", number)
        move_images(settings, db, "Film", "Images", [name], "Other", "Images")
    move_images(settings, db, "Other", "Images", ["comes_back.png"], "Film", "Images")
    delete_images(settings, db, "Other", "Images", ["stays_there.png"], clock())
    delete_images(settings, db, "Film", "Images", ["comes_back.png"], clock())
    housekeeping_after(settings, db, clock, days=31)
    assert not list(settings.base_dir.rglob("stays_there.png")) and not list(settings.base_dir.rglob("comes_back.png"))
    assert listing(project / "_original") == ["a1b2c3d4_1.png"]


def test_the_original_of_a_result_saved_elsewhere_stays(settings, db, project):
    rid = saved_result(settings, db, project, "Images/F1.png")
    [trash_id] = delete_images(settings, db, "Film", "Images", ["F1.png"], NOW).trash_ids
    fileops.update_result(db, rid, status="saved", saved_path="Images/F2.png")
    discard_trashed(settings, db, "Film", trash_id)
    assert listing(project / "_original") == ["a1b2c3d4_1.png"]


@pytest.mark.parametrize("stored", ["Inbox/x.mp4", "Images/x.png", "_meta/x.json", "_original", "_original/../Images/x.png",
                                    "_original/link.png", "../Other/_original/x.png", ""])
def test_only_a_file_in_the_folder_of_the_originals_is_deleted(settings, db, project, other, stored):
    rid = saved_result(settings, db, project, "Images/F1.png")
    for path in (project / "Inbox" / "x.mp4", project / "Images" / "x.png", project / "_meta" / "x.json",
                 other / "_original" / "x.png"):
        path.write_bytes(b"keep")
    (project / "_original" / "link.png").symlink_to(project / "Images" / "x.png")
    with db.connect() as conn:
        conn.execute("UPDATE results SET original_path = ? WHERE id = ?", (stored, rid))
    [trash_id] = delete_images(settings, db, "Film", "Images", ["F1.png"], NOW).trash_ids
    before = {path for path in settings.base_dir.rglob("*") if "_trash" not in path.parts}
    discard_trashed(settings, db, "Film", trash_id)
    assert {path for path in settings.base_dir.rglob("*") if "_trash" not in path.parts} == before
    assert trash_rows(db) == []


def refuse_unlink(monkeypatch, name):
    unlink = Path.unlink

    def refused(path, missing_ok=False):
        if path.name == name:
            raise PermissionError(13, "Permission denied")
        unlink(path, missing_ok)

    monkeypatch.setattr(Path, "unlink", refused)


def test_the_next_run_deletes_an_image_left_without_its_original(settings, db, project, clock, monkeypatch):
    saved_result(settings, db, project, "Images/F1.png")
    delete_images(settings, db, "Film", "Images", ["F1.png"], clock())
    clock.advance(days=settings.trash_days, minutes=1)
    with monkeypatch.context() as patch:
        refuse_unlink(patch, "F1.png")
        assert purge_trash_rows(settings, db, clock()) == 0
    assert listing(project / "_original") == []
    assert [item.name for item in list_trash(settings, db, "Film", clock())] == ["F1.png"]
    assert purge_trash_rows(settings, db, clock()) == 1
    assert trash_rows(db) == [] and not list(project.rglob("F1.png"))


def test_an_original_that_cannot_be_deleted_keeps_its_image(settings, db, project, monkeypatch):
    saved_result(settings, db, project, "Images/F1.png")
    [trash_id] = delete_images(settings, db, "Film", "Images", ["F1.png"], NOW).trash_ids
    refuse_unlink(monkeypatch, "a1b2c3d4_1.png")
    with pytest.raises(PermissionError):
        discard_trashed(settings, db, "Film", trash_id)
    assert len(trash_rows(db)) == 1 and list((project / "_trash").rglob("F1.png"))


@pytest.mark.parametrize("original", ["_evil/a.png", "Inbox/new/a.png", "inbox/a.png", "../Other/a.png"])
def test_restore_never_makes_a_folder_the_gallery_may_not_change(settings, db, project, other, original):
    image(project / DAY / "Images" / "a.png")
    with db.connect() as conn:
        conn.execute("""INSERT INTO trash (project, original_path, trash_path, deleted_at)
                        VALUES ('Film', ?, ?, ?)""", (original, f"{DAY}/Images/a.png", NOW.isoformat()))
    with pytest.raises((NotFound, UserError)):
        restore_trashed(settings, db, "Film", 1)
    assert not (project / "_evil").exists() and not (project / "Inbox" / "new").exists()
    assert listing(other) == sorted(entry.name for entry in other.iterdir()) and not (other / "a.png").exists()
    assert (project / DAY / "Images" / "a.png").is_file()


# --- files of storage folders -------------------------------------------------------------


def storage(db, **kinds):
    db.set_setting(STORAGE_SETTING, kinds)


def put(path, content=b"content"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


FILES = ["boat.srt", "Take 1.WAV", "README", "Notes of 3. May", "_MG_1.jpg", "archive.tar.gz"]


@pytest.mark.parametrize("target_project, target_rel", [("Film", "Extras/Old"), ("Other", "Extras")])
def test_any_file_of_a_storage_folder_moves_and_keeps_its_name(settings, db, project, other, target_project, target_rel):
    storage(db, Extras=["other"])
    for name in FILES:
        put(project / "Extras" / name, name.encode())
    target = settings.base_dir / target_project / target_rel
    target.mkdir(parents=True)
    report = move_images(settings, db, "Film", "Extras", FILES, target_project, target_rel)
    assert report.moved == FILES and report.refused == report.skipped == report.missing == []
    assert {name: (target / name).read_bytes() for name in listing(target)} == {name: name.encode() for name in FILES}


def test_a_file_beside_a_clip_stays_when_the_clip_goes(settings, db, project):
    storage(db, Extras=["other"])
    for name in ("boat.mp4", "boat.srt"):
        put(project / "Extras" / name)
    (project / "Extras" / "Old").mkdir()
    assert move_images(settings, db, "Film", "Extras", ["boat.mp4"], "Film", "Extras/Old").moved == ["boat.mp4"]
    assert listing(project / "Extras") == ["Old", "boat.srt"]


@pytest.mark.parametrize("name", ["README", "F1_v1.srt"])
def test_other_files_leave_the_description_of_an_image_alone(settings, db, project, name):
    storage(db, Extras=["other"])
    saved_result(settings, db, project, "Images/F1_v1.png")
    put(project / "Extras" / name)
    meta = snapshot(project / "_meta")
    renamed = rename_image(settings, db, "Film", "Extras", name, "F1_v2")
    delete_images(settings, db, "Film", "Extras", [renamed], NOW)
    assert snapshot(project / "_meta") == meta
    assert not (project / DAY / "_meta").exists()


@pytest.mark.parametrize("target_project, target_rel, moved", [
    ("Film", "Shots", ["c.png"]), ("Film", "", ["c.png"]), ("Film", "Extras", ["b.txt"]), ("Other", "Extras", ["b.txt"]),
    ("Other", "Sounds/Old", ["a.wav"])])
def test_a_kind_the_target_does_not_take_stays(settings, db, project, other, target_project, target_rel, moved):
    storage(db, Sounds=["audio"], Extras=["text"])
    names = ["a.wav", "b.txt", "c.png"]
    for name in names:
        put(project / "Sounds" / name)
    (settings.base_dir / target_project / target_rel).mkdir(parents=True, exist_ok=True)
    report = move_images(settings, db, "Film", "Sounds", names, target_project, target_rel)
    refused = [name for name in names if name not in moved]
    assert (report.moved, report.refused, report.skipped, report.missing) == (moved, refused, [], [])
    assert listing(project / "Sounds") == refused


def test_files_without_an_extension_are_renamed_deleted_and_restored(settings, db, project):
    storage(db, Extras=["other"])
    put(project / "Extras" / "README", b"one")
    assert rename_image(settings, db, "Film", "Extras", "README", "Notes of 3. May") == "Notes of 3. May"
    assert rename_image(settings, db, "Film", "Extras", "Notes of 3. May", "Notes of 4. May") == "Notes of 4. May"
    report = delete_images(settings, db, "Film", "Extras", ["Notes of 4. May"], NOW)
    assert report.deleted == ["Notes of 4. May"]
    assert listing(project / DAY / "Extras") == ["Notes of 4. May"]
    put(project / "Extras" / "Notes of 4. May", b"two")
    assert restore_trashed(settings, db, "Film", report.trash_ids[0]) == "Extras/Notes of 4. May-2"
    assert (project / "Extras" / "Notes of 4. May-2").read_bytes() == b"one"


@pytest.mark.parametrize("name, typed, renamed", [
    ("a.WAV", "b", "b.WAV"), ("a.WAV", "b.wav", "b.WAV"), ("a.tar.gz", "b.tar", "b.tar.gz"),
    ("a.md", "b.txt", "b.txt.md"), ("a.db", "Thumbs", None), ("README", "Read me.", "Read me"),
    ("README", "x" * 64, "x" * 64), ("README", "x" * 65, None),
    ("a.docx", "x" * 59, "x" * 59 + ".docx"), ("a.docx", "x" * 60, None)])
def test_a_rename_keeps_the_extension_of_any_file(settings, db, project, name, typed, renamed):
    storage(db, Extras=["other"])
    put(project / "Extras" / name)
    if renamed is None:
        with pytest.raises(UserError):
            rename_image(settings, db, "Film", "Extras", name, typed)
    else:
        assert rename_image(settings, db, "Film", "Extras", name, typed) == renamed
    assert listing(project / "Extras") == [renamed or name]


def test_restore_returns_to_a_folder_that_is_no_longer_storage(settings, db, project):
    storage(db, Extras=["other"])
    put(project / "Extras" / "notes.txt")
    report = delete_images(settings, db, "Film", "Extras", ["notes.txt"], NOW)
    storage(db)
    assert restore_trashed(settings, db, "Film", report.trash_ids[0]) == "Extras/notes.txt"
    assert (project / "Extras" / "notes.txt").is_file()


@pytest.mark.parametrize("folder, name", [("Shots", "notes.txt"), ("Extras", ".DS_Store"), ("Extras", "Thumbs.db"),
                                          ("Extras", "link.txt"), ("Extras", "Old")])
def test_a_crafted_name_in_a_gallery_folder_is_missing(settings, db, project, folder, name):
    storage(db, Extras=["other"])
    (project / "Extras" / "Old").mkdir(parents=True)
    if name == "link.txt":
        (project / "Extras" / name).symlink_to(put(project / "Images" / "notes.txt"))
    elif name != "Old":
        put(project / folder / name)
    before = listing(project / folder)
    assert move_images(settings, db, "Film", folder, [name], "Film", "Images").missing == [name]
    assert delete_images(settings, db, "Film", folder, [name], NOW).missing == [name]
    with pytest.raises(NotFound):
        rename_image(settings, db, "Film", folder, name, "b")
    assert listing(project / folder) == before


def test_rename_to_the_same_long_name_is_no_change(settings, db, project):
    long = "u" * 61 + ".webp"  # uploads keep 60 characters of a stem; "-2" can follow
    image(project / "Images" / long)
    assert rename_image(settings, db, "Film", "Images", long, long) == long


RENAME_ERRORS = pytest.mark.parametrize("error", [OSError(5, "share gone"), FileNotFoundError("F1.png")])


@RENAME_ERRORS
def test_an_error_for_a_rename_the_share_did_loses_no_file(settings, db, project, failing_rename, error):
    content = image(project / "Images" / "F1.png").read_bytes()
    (project / "Shots").mkdir(exist_ok=True)
    failing_rename("F1.png", error)
    assert move_images(settings, db, "Film", "Images", ["F1.png"], "Film", "Shots").moved == ["F1.png"]
    assert (project / "Shots" / "F1.png").read_bytes() == content and listing(project / "Images") == []


@RENAME_ERRORS
def test_rename_and_delete_survive_an_error_for_a_rename_the_share_did(settings, db, project, failing_rename, error):
    content = image(project / "Images" / "F1.png").read_bytes()
    failing_rename("F1.png", error)
    assert rename_image(settings, db, "Film", "Images", "F1.png", "F2") == "F2.png"
    assert (project / "Images" / "F2.png").read_bytes() == content
    failing_rename("F2.png", error)
    assert delete_images(settings, db, "Film", "Images", ["F2.png"], datetime(2026, 12, 22, tzinfo=UTC)).deleted == ["F2.png"]
    assert [path.read_bytes() for path in (project / "_trash").rglob("F2.png")] == [content]


def test_a_refused_move_keeps_what_someone_wrote_into_the_reserved_file(tmp_path, monkeypatch):
    source, target = tmp_path / "a.png", tmp_path / "b.png"
    source.write_bytes(b"mine")
    target.touch()

    def refuse(path, to):
        to.write_bytes(b"someone else")
        raise PermissionError("locked")

    monkeypatch.setattr(Path, "replace", refuse)
    with pytest.raises(PermissionError):
        move_to_reserved(source, target)
    assert (source.read_bytes(), target.read_bytes()) == (b"mine", b"someone else")


def test_a_refused_move_removes_the_reserved_file(tmp_path, monkeypatch):
    source, target = tmp_path / "a.png", tmp_path / "b.png"
    source.write_bytes(b"mine")
    target.touch()

    def refuse(path, to):
        raise PermissionError("locked")

    monkeypatch.setattr(Path, "replace", refuse)
    with pytest.raises(PermissionError):
        move_to_reserved(source, target)
    assert source.read_bytes() == b"mine" and not target.exists()


# --- a share that reports an error for a rename it did, with empty files ------------------------


def empty_names(project):
    """Every file of the project, all empty, without the marks of the app."""
    return sorted(path.relative_to(project).as_posix() for path in project.rglob("*") if path.is_file())


@pytest.mark.parametrize("change, left", [
    ("move", ["Extras/Old/marker.txt"]), ("delete", [f"_trash/{NOW.date()}/Extras/marker.txt"]),
    ("rename", ["Extras/done.txt"]), ("case", ["Extras/Marker.txt"])])
def test_an_empty_file_survives_an_error_for_a_rename_the_share_did(settings, db, project, monkeypatch, change, left):
    storage(db, Extras=["other"])
    (project / "Extras" / "Old").mkdir(parents=True)
    put(project / "Extras" / "marker.txt", b"")
    real, calls = Path.replace, []

    def late(self, target):
        moved = real(self, target)
        calls.append(target)
        if len(calls) <= 2:
            raise OSError(5, "Input/output error")
        return moved

    monkeypatch.setattr(Path, "replace", late)
    if change == "move":
        assert move_images(settings, db, "Film", "Extras", ["marker.txt"], "Film", "Extras/Old").moved == ["marker.txt"]
    elif change == "delete":
        assert delete_images(settings, db, "Film", "Extras", ["marker.txt"], NOW).deleted == ["marker.txt"]
    else:
        new = "done" if change == "rename" else "Marker"
        assert rename_image(settings, db, "Film", "Extras", "marker.txt", new) == f"{new}.txt"
    assert empty_names(project) == left


def test_an_empty_file_that_was_gone_before_leaves_no_reserved_file(tmp_path):
    target = tmp_path / "b.txt"
    target.touch()
    with pytest.raises(FileNotFoundError):
        move_to_reserved(tmp_path / "a.txt", target)
    assert listing(tmp_path) == []


def test_a_refused_move_of_an_empty_file_removes_the_reserved_file(tmp_path, monkeypatch):
    source, target = put(tmp_path / "a.txt", b""), put(tmp_path / "b.txt", b"")
    refuse_replace(monkeypatch, "a.txt")
    with pytest.raises(PermissionError):
        move_to_reserved(source, target)
    assert listing(tmp_path) == ["a.txt"]


def test_nothing_is_removed_while_the_share_does_not_answer(tmp_path, monkeypatch):
    source, target = put(tmp_path / "a.txt", b""), put(tmp_path / "b.txt", b"")

    def late(path, to):
        os.replace(path, to)
        monkeypatch.setattr("builtins.open", unanswered)
        raise OSError(5, "Input/output error")

    def unanswered(path, *args, **kwargs):
        raise OSError(112, "Host is down")

    monkeypatch.setattr(Path, "replace", late)
    with pytest.raises(OSError, match="Input/output error"):
        move_to_reserved(source, target)
    assert listing(tmp_path) == ["b.txt"]


# --- trash paths where a file and a folder had the same name --------------------------------------


def test_a_file_is_deleted_below_a_folder_whose_name_a_deleted_file_has(settings, db, project):
    storage(db, Extras=["other"])
    put(project / "Extras" / "Ton", b"file")
    first = delete_images(settings, db, "Film", "Extras", ["Ton"], NOW)
    put(project / "Extras" / "Ton" / "x" / "a.wav", b"one")
    put(project / "Extras" / "Ton" / "b.wav", b"two")
    second = delete_images(settings, db, "Film", "Extras/Ton/x", ["a.wav"], NOW)
    third = delete_images(settings, db, "Film", "Extras/Ton", ["b.wav"], NOW)
    day = project / "_trash" / str(NOW.date()) / "Extras"
    assert listing(day) == ["Ton", "Ton-2"] and listing(day / "Ton-2") == ["b.wav", "x"]
    assert [item.folder for item in list_trash(settings, db, "Film", NOW)] == ["Extras/Ton", "Extras/Ton/x", "Extras"]
    assert restore_trashed(settings, db, "Film", second.trash_ids[0]) == "Extras/Ton/x/a.wav"
    assert restore_trashed(settings, db, "Film", third.trash_ids[0]) == "Extras/Ton/b.wav"
    assert restore_trashed(settings, db, "Film", first.trash_ids[0]) == "Extras/Ton-2"


@pytest.mark.parametrize("folder, blocked", [("Extras/Ton", "Extras/Ton"), ("Extras/Ton/x", "Extras/Ton")])
def test_restoring_below_a_file_names_the_reason(settings, db, project, folder, blocked):
    storage(db, Extras=["other"])
    put(project / folder / "a.wav")
    [trash_id] = delete_images(settings, db, "Film", folder, ["a.wav"], NOW).trash_ids
    shutil.rmtree(project / "Extras" / "Ton")
    put(project / "Extras" / "Ton", b"file")
    with pytest.raises(UserError) as refused:
        restore_trashed(settings, db, "Film", trash_id)
    assert (refused.value.key, refused.value.params) == ("error.restore_blocked", {"name": blocked})
    assert (project / "Extras" / "Ton").read_bytes() == b"file"
    assert [item.id for item in list_trash(settings, db, "Film", NOW)] == [trash_id]
