"""The role last sent with an image follows its file."""

from pathlib import Path

import pytest

from visuai_atelier import fileops, inbox
from visuai_atelier.fileops import delete_images, move_images, rename_image, restore_trashed
from visuai_atelier.inbox import discard_result, save_result
from visuai_atelier.reference_roles import move_role, remember_roles, roles_of

from .test_fileops import NOW, db, fail_write_meta, image, other, project, saved_result  # noqa: F401
from .test_inbox import JOB, add_result

INBOX_PATH = f"Inbox/{JOB[:8]}_1.png"


def remember(db, *paths, name="Film"):
    """The role of each path is its own name, so a test sees where it went."""
    remember_roles(db, name, {path: f"role of {path}" for path in paths}, ())


def test_remember_keeps_sent_roles_and_forgets_only_cleared_ones(db):
    remember_roles(db, "Film", {"a.png": "red boat", "b.png": "figure F1", "c.png": "light only"}, ())
    remember_roles(db, "Film", {"a.png": "blue boat", "b.png": "", "c.png": "", "d.png": ""}, {"a.png", "b.png"})
    assert roles_of(db, "Film") == {"a.png": "blue boat", "c.png": "light only"}
    assert roles_of(db, "Other") == {}


def test_a_cleared_path_may_be_missing_among_the_sent_roles(db):
    remember(db, "a.png")
    remember_roles(db, "Film", {}, ["a.png"])
    assert roles_of(db, "Film") == {}


def test_move_role_replaces_and_its_undo_brings_both_back(db):
    remember(db, "a.png", "b.png")
    before = roles_of(db, "Film")
    undo = move_role(db, "Film", "a.png", "Film", "b.png")
    assert roles_of(db, "Film") == {"b.png": "role of a.png"}
    undo()
    assert roles_of(db, "Film") == before
    undo = move_role(db, "Film", "none.png", "Film", "b.png")
    assert roles_of(db, "Film") == {"a.png": "role of a.png"}
    undo()
    assert roles_of(db, "Film") == before


@pytest.mark.parametrize("new_stem", ["F1_final", "f1_v1"])
def test_rename_takes_the_role_along(settings, db, project, new_stem):
    saved_result(settings, db, project, "Images/F1_v1.png")
    remember(db, "Images/F1_v1.png")
    rename_image(settings, db, "Film", "Images", "F1_v1.png", new_stem)
    assert roles_of(db, "Film") == {f"Images/{new_stem}.png": "role of Images/F1_v1.png"}


def test_move_takes_the_role_along(settings, db, project):
    image(project / "Images" / "a.png")
    remember(db, "Images/a.png", "References/a.png")
    move_images(settings, db, "Film", "Images", ["a.png"], "Film", "References")
    assert roles_of(db, "Film") == {"References/a.png": "role of Images/a.png"}


def test_move_to_another_project_takes_the_role_along(settings, db, project, other):
    saved_result(settings, db, project, "Images/F1_v1.png")
    remember(db, "Images/F1_v1.png")
    remember(db, "References/F1_v1.png", name="Other")
    move_images(settings, db, "Film", "Images", ["F1_v1.png"], "Other", "References")
    assert roles_of(db, "Film") == {}
    assert roles_of(db, "Other") == {"References/F1_v1.png": "role of Images/F1_v1.png"}


def test_an_image_without_a_role_replaces_the_remembered_one(settings, db, project):
    image(project / "Images" / "a.png")
    remember(db, "Images/b.png", "References/a.png")
    move_images(settings, db, "Film", "Images", ["a.png"], "Film", "References")
    assert roles_of(db, "Film") == {"Images/b.png": "role of Images/b.png"}
    move_images(settings, db, "Film", "References", ["a.png"], "Film", "Images")
    rename_image(settings, db, "Film", "Images", "a.png", "b")
    assert roles_of(db, "Film") == {}


def test_keep_takes_the_role_along(settings, db, project):
    result_id = add_result(db, project)
    remember(db, INBOX_PATH, "Images/F1_v1.png")
    save_result(settings, db, result_id, "Images", "F1_v1.png")
    assert roles_of(db, "Film") == {"Images/F1_v1.png": f"role of {INBOX_PATH}"}


def refuse_unlink(monkeypatch, name):
    """The old meta file cannot go: the last step of a file operation fails."""
    unlink = Path.unlink

    def refuse(path, missing_ok=False):
        if path.name == name:
            raise PermissionError(13, "Permission denied", str(path))
        unlink(path, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", refuse)


@pytest.mark.parametrize("step", ["meta written", "old meta removed"])
def test_a_failed_rename_leaves_both_roles(settings, db, project, monkeypatch, step):
    saved_result(settings, db, project, "Images/F1_v1.png")
    remember(db, "Images/F1_v1.png", "Images/F1_final.png")
    before = roles_of(db, "Film")
    if step == "meta written":
        fail_write_meta(monkeypatch)
    else:
        refuse_unlink(monkeypatch, "F1_v1.json")
    with pytest.raises(PermissionError):
        rename_image(settings, db, "Film", "Images", "F1_v1.png", "F1_final")
    assert roles_of(db, "Film") == before


@pytest.mark.parametrize("step", ["meta written", "result returned"])
def test_a_failed_move_to_another_project_leaves_both_roles(settings, db, project, other, monkeypatch, step):
    saved_result(settings, db, project, "Images/F1_v1.png")
    remember(db, "Images/F1_v1.png")
    remember(db, "Images/F1_v1.png", name="Other")
    before = roles_of(db, "Film"), roles_of(db, "Other")

    def broken(*args):
        raise PermissionError(13, "Permission denied")

    if step == "meta written":
        fail_write_meta(monkeypatch, on_call=2)
    else:
        monkeypatch.setattr(fileops, "_return_home", broken)
    with pytest.raises(PermissionError):
        move_images(settings, db, "Film", "Images", ["F1_v1.png"], "Other", "Images")
    assert (roles_of(db, "Film"), roles_of(db, "Other")) == before


@pytest.mark.parametrize("step", ["meta written", "old meta removed"])
def test_a_failed_keep_leaves_both_roles(settings, db, project, monkeypatch, step):
    result_id = add_result(db, project)
    remember(db, INBOX_PATH, "Images/F1_v1.png")
    before = roles_of(db, "Film")

    def broken(*args):
        raise PermissionError(13, "Permission denied")

    if step == "meta written":
        monkeypatch.setattr(inbox, "write_meta", broken)
    else:
        refuse_unlink(monkeypatch, f"{JOB[:8]}_1.json")
    with pytest.raises(PermissionError):
        save_result(settings, db, result_id, "Images", "F1_v1.png")
    assert roles_of(db, "Film") == before


def test_delete_keeps_the_role_and_restore_brings_it_to_the_new_name(settings, db, project):
    image(project / "References" / "a.png")
    remember(db, "References/a.png")
    [trash_id] = delete_images(settings, db, "Film", "References", ["a.png"], NOW).trash_ids
    assert roles_of(db, "Film") == {"References/a.png": "role of References/a.png"}

    image(project / "References" / "a.png", "red")
    remember_roles(db, "Film", {"References/a.png": "another image"}, ())
    assert restore_trashed(settings, db, "Film", trash_id) == "References/a-2.png"
    assert roles_of(db, "Film") == {"References/a.png": "another image",
                                    "References/a-2.png": "role of References/a.png"}


def test_restore_of_an_image_deleted_without_a_role_changes_none(settings, db, project):
    image(project / "References" / "a.png")
    [trash_id] = delete_images(settings, db, "Film", "References", ["a.png"], NOW).trash_ids
    remember(db, "References/a.png")
    restore_trashed(settings, db, "Film", trash_id)
    assert roles_of(db, "Film") == {"References/a.png": "role of References/a.png"}


def test_undo_discard_brings_the_role_to_the_new_name(settings, db, project):
    result_id = add_result(db, project)
    remember(db, INBOX_PATH)
    trash_id = discard_result(settings, db, result_id, NOW)
    remember_roles(db, "Film", {}, [INBOX_PATH])
    (project / INBOX_PATH).write_bytes(b"keep me")
    restored = restore_trashed(settings, db, "Film", trash_id)
    assert restored == f"Inbox/{JOB[:8]}_1-2.png"
    assert roles_of(db, "Film") == {restored: f"role of {INBOX_PATH}"}


def test_a_failed_restore_leaves_the_roles_and_the_trash(settings, db, project, monkeypatch):
    saved_result(settings, db, project, "Images/F1_v1.png")
    remember(db, "Images/F1_v1.png")
    [trash_id] = delete_images(settings, db, "Film", "Images", ["F1_v1.png"], NOW).trash_ids
    remember_roles(db, "Film", {"Images/F1_v1.png": "typed later"}, ())
    with monkeypatch.context() as patch:
        fail_write_meta(patch)
        with pytest.raises(PermissionError):
            restore_trashed(settings, db, "Film", trash_id)
    assert roles_of(db, "Film") == {"Images/F1_v1.png": "typed later"}
    restore_trashed(settings, db, "Film", trash_id)
    assert roles_of(db, "Film") == {"Images/F1_v1.png": "role of Images/F1_v1.png"}
