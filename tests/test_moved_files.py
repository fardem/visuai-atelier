"""Jobs, drafts and open pages find an image under its new path."""

import json

import pytest

from visuai_atelier.drafts import Drafts
from visuai_atelier.fileops import delete_images, move_images, rename_image
from visuai_atelier.inbox import save_result
from visuai_atelier.moved_files import current_paths, follow_file
from visuai_atelier.reference_roles import roles_of

from .conftest import TEST_USER
from .test_drafts import URL
from .test_fileops import NOW, db, image, other, project, saved_result  # noqa: F401
from .test_generate_web import form, generate, wait_final, web  # noqa: F401
from .test_inbox import JOB, add_result
from .test_reference_roles import INBOX_PATH, refuse_unlink


def content(path):
    return {"prompt": "Night.", "references": ["References/other.png", path], "roles": {path: "boat", "x.png": ""},
            "typedRoles": [path], "clearedRoles": ["x.png", path]}


def add_user(db):
    with db.connect() as conn:
        return conn.execute("INSERT INTO users (username, password_hash, created_at, password_changed_at) "
                            "VALUES ('editor', '', '', '')").lastrowid


@pytest.fixture
def named(db):
    """named(path) lets a job and the draft of a user name the image; named() returns what they name now."""
    user = add_user(db)

    def references(path=None):
        if path is not None:
            assert Drafts(db).save(user, "Film", "image", 0, "pc", {"pc": 1}, content(path))[0]
            with db.connect() as conn:
                conn.execute("UPDATE jobs SET references_json = ? WHERE id = ?",
                             (json.dumps([path, "References/other.png", path]), JOB))
            return None
        with db.connect() as conn:
            job = json.loads(conn.execute("SELECT references_json FROM jobs WHERE id = ?", (JOB,)).fetchone()[0])
        assert job[0] == job[2] and job[1] == "References/other.png"
        draft = Drafts(db).get(user, "Film", "image")
        assert draft.version == 1
        assert draft.content == content(draft.content["references"][1])
        return job[0], draft.content["references"][1]

    return references


def test_a_reference_follows_save_rename_and_move(settings, db, project, named):
    result_id = add_result(db, project)
    named(INBOX_PATH)
    old = [INBOX_PATH, "Images/F1_v1.png", "Images/F1_final.png"]
    save_result(settings, db, result_id, "Images", "F1_v1")
    assert named() == ("Images/F1_v1.png",) * 2
    rename_image(settings, db, "Film", "Images", "F1_v1.png", "F1_final")
    assert named() == ("Images/F1_final.png",) * 2
    move_images(settings, db, "Film", "Images", ["F1_final.png"], "Film", "References")
    assert named() == ("References/F1_final.png",) * 2
    assert current_paths(db, project, [*old, "Images/unknown.png"]) == dict.fromkeys(old, "References/F1_final.png")
    move_images(settings, db, "Film", "References", ["F1_final.png"], "Film", "Images")  # back to a former place
    assert current_paths(db, project, [*old, "References/F1_final.png"]) == {
        INBOX_PATH: old[2], old[1]: old[2], "References/F1_final.png": old[2]}


def test_to_another_project_and_back(settings, db, project, other, named):
    saved_result(settings, db, project, "Images/a.png")
    rename_image(settings, db, "Film", "Images", "a.png", "b")
    named("Images/b.png")
    move_images(settings, db, "Film", "Images", ["b.png"], "Other", "Images")
    assert named() == ("Images/b.png",) * 2
    assert current_paths(db, project, ["Images/a.png", "Images/b.png"]) == {}
    move_images(settings, db, "Other", "Images", ["b.png"], "Film", "Images")
    assert named() == ("Images/b.png",) * 2 and (project / "Images" / "b.png").is_file()


def test_a_new_file_at_the_old_path_counts(settings, db, project):
    image(project / "Images" / "a.png")
    rename_image(settings, db, "Film", "Images", "a.png", "b")
    assert current_paths(db, project, ["Images/a.png"]) == {"Images/a.png": "Images/b.png"}
    image(project / "Images" / "a.png", "red")
    assert current_paths(db, project, ["Images/a.png"]) == {}
    delete_images(settings, db, "Film", "Images", ["a.png"], NOW)
    assert current_paths(db, project, ["Images/a.png"]) == {}


def test_a_deleted_target_ends_the_old_path(settings, db, project):
    image(project / "Images" / "x.png")
    rename_image(settings, db, "Film", "Images", "x.png", "b")
    delete_images(settings, db, "Film", "Images", ["b.png"], NOW)
    image(project / "Images" / "b.png", "red")
    assert current_paths(db, project, ["Images/x.png"]) == {}


def test_a_target_removed_on_the_share_ends_the_old_path(settings, db, project):
    image(project / "Images" / "x.png")
    image(project / "Images" / "a.png")
    rename_image(settings, db, "Film", "Images", "x.png", "b")
    (project / "Images" / "b.png").unlink()
    rename_image(settings, db, "Film", "Images", "a.png", "b")
    assert current_paths(db, project, ["Images/x.png", "Images/a.png"]) == {"Images/a.png": "Images/b.png"}


@pytest.mark.parametrize("step", ["rename", "save", "other project"])
def test_a_failed_rename_and_a_failed_save_leave_the_references(settings, db, project, other, named, monkeypatch, step):
    image(project / "Images" / "x.png")
    if step == "save":
        result_id, path, meta = add_result(db, project), INBOX_PATH, f"{JOB[:8]}_1.json"
    else:
        saved_result(settings, db, project, "Images/F1_v1.png")
        path, meta = "Images/F1_v1.png", "F1_v1.json"
    named(path)
    follow_file(db, "Film", "Images/older.png", path)
    refuse_unlink(monkeypatch, meta)
    monkeypatch.setattr("visuai_atelier.fileops._return_home", lambda *args: (project / "_meta" / meta).unlink())
    with pytest.raises(PermissionError):
        if step == "save":
            save_result(settings, db, result_id, "Images", "F1_v1")
        elif step == "rename":
            rename_image(settings, db, "Film", "Images", "F1_v1.png", "F1_final")
        else:
            move_images(settings, db, "Film", "Images", ["F1_v1.png"], "Other", "Images")
    assert named() == (path, path) and (project / path).is_file()
    assert current_paths(db, project, [path, "Images/older.png"]) == {"Images/older.png": path}


@pytest.mark.parametrize("draft", [{}, {"references": None, "roles": [], "typedRoles": {}},
                                   {"references": [1, None, {"a": 1}, "\ud83d"], "roles": {"\ud83d": 1}}])
def test_a_draft_of_another_shape_stays_as_it_is(db, draft):
    user = add_user(db)
    Drafts(db).save(user, "Film", "image", 0, "pc", {"pc": 1}, draft)
    follow_file(db, "Film", "a.png", "b.png")
    assert Drafts(db).get(user, "Film", "image").content == draft


# --- pages opened before ----------------------------------------------------------------------


def rename_sheet(web):
    response = web.client.post("/projects/Film/gallery/rename", follow_redirects=False,
                               data={"path": "References", "name": "sheet.png", "new_name": "harbour"})
    assert response.status_code == 303


def test_an_open_page_sends_and_saves_an_old_path(web):
    rename_sheet(web)
    old, new = "References/sheet.png", "References/harbour.png"
    job_id = generate(web, references=old, roles="the harbour", roles_cleared="")
    assert generate(web, references=old, roles="the harbour", roles_cleared="") == job_id
    job = wait_final(web.app, job_id)
    assert (job["references"], job["roles"], job["status"]) == ([new], ["the harbour"], "completed")
    assert roles_of(web.app.state.db, "Film") == {new: "the harbour"}

    draft = {"references": [old], "roles": {old: "boat"}, "typedRoles": [old], "clearedRoles": ["\ud83d"]}
    body = {"base": 0, "page": "pc", "pages": {"pc": 1}, "draft": draft}
    for _ in range(2):  # the second one changes nothing
        answer = web.client.post(URL, content=json.dumps(body), headers={"Content-Type": "application/json"})
        assert answer.json() == {"version": 1}
    user = web.app.state.users.find_user(TEST_USER).id
    assert web.app.state.drafts.get(user, "Film", "image").content == {
        "references": [new], "roles": {new: "boat"}, "typedRoles": [new], "clearedRoles": ["\ud83d"]}


def test_repeat_keeps_a_renamed_reference(web):
    job_id = generate(web, references="References/sheet.png", roles="", roles_cleared="")
    wait_final(web.app, job_id)
    rename_sheet(web)
    page = web.client.get(f"/projects/Film/generate?from={job_id}").text
    assert 'name="references" value="References/harbour.png"' in page
    assert "References/sheet.png" not in page and "Left out" not in page


def test_the_thumbnail_of_an_old_path(web):
    new = web.client.get("/thumbs/Film/References/sheet.png")
    rename_sheet(web)
    old = web.client.get("/thumbs/Film/References/sheet.png")
    assert old.status_code == 200 and old.content == new.content
    assert web.client.get("/thumbs/Film/References/unknown.png").status_code == 404
    assert web.client.get("/thumbs/Other/References/sheet.png").status_code == 404
    (web.project / "References" / "harbour.png").unlink()
    assert web.client.get("/thumbs/Film/References/sheet.png").status_code == 404
