"""Renaming a project: the folder and every row that names it go together, or nothing changes."""

import os
import shutil
import sqlite3
import threading
from contextlib import ExitStack, contextmanager
from pathlib import Path

import pytest

from visuai_atelier import fileops, project_rename, project_use
from visuai_atelier.db import Database
from visuai_atelier.drafts import Drafts
from visuai_atelier.errors import UserError
from visuai_atelier.fileops import (create_folder, delete_images, discard_several, discard_trashed, list_trash,
                                    move_images, place_without_overwrite, purge_trash_rows, rename_image,
                                    restore_several, restore_trashed)
from visuai_atelier.frames import save_frame
from visuai_atelier.inbox import count_inbox, discard_result, last_name_key, save_result
from visuai_atelier.jobs import ACTIVE
from visuai_atelier.main import create_app
from visuai_atelier.maintenance import housekeeping
from visuai_atelier.moved_files import current_paths
from visuai_atelier.presets import Presets, Snippets
from visuai_atelier.project_rename import PENDING, PROJECT_TABLES, finish_rename, rename_project
from visuai_atelier.project_use import ProjectRenamed, renamed_to
from visuai_atelier.projects import InvalidName, NotFound, ShareMissing, create_project, list_projects, name_key
from visuai_atelier.reference_roles import remember_roles, roles_of
from visuai_atelier.web import gallery_actions
from visuai_atelier.web.gallery_actions import delete_selection, move_back_selection, move_selection

from .conftest import MARKER, find_in_any_case, make_settings, signed_in
from .test_fileops import NOW, db, image, other, project, row, saved_result  # noqa: F401
from .test_inbox import JOB, add_result
from .test_moved_files import add_user
from .test_presets import GPT


@pytest.fixture
def filled(settings, db, project, clock):
    """The project Film with a row in every table and setting that names it."""
    saved_result(settings, db, project, "Images/F1_v1.png")
    add_result(db, project, 2)
    image(project / "Images" / "gone.png")
    delete_images(settings, db, "Film", "Images", ["gone.png"], NOW)
    image(project / "Images" / "old.png")
    rename_image(settings, db, "Film", "Images", "old.png", "new")
    remember_roles(db, "Film", {"Images/F1_v1.png": "red boat"}, ())
    Presets(settings, db, clock).create("image", {"name": "Style", "project": "Film", "values": GPT})
    Snippets(settings, db, clock).create("", {"name": "Anchor", "project": "Film", "text": "Film still."})
    Drafts(db).save(add_user(db), "Film", "image", 0, "pc", {"pc": 1}, {"prompt": "Night."})
    db.set_setting("ui.current_project", "Film")
    return project


def names_in(db) -> dict[str, set[str]]:
    """The projects that each table names, and those of the settings."""
    with db.connect() as conn:
        found = {table: {row[0] for row in conn.execute(f"SELECT project FROM {table}")} for table in PROJECT_TABLES}
    last = {name for name in ("Film", "film", "Kino", "Other") if db.get_setting(last_name_key(name)) == "F1_v1.png"}
    return found | {"current": {db.get_setting("ui.current_project")}, "last name": last}


def assert_all_name(db, name: str) -> None:
    found = names_in(db)
    assert found == dict.fromkeys(found, {name})


def assert_untouched(settings, db) -> None:
    assert list_projects(settings) == ["Film"] and (settings.base_dir / "Film" / "Images" / "F1_v1.png").is_file()
    assert_all_name(db, "Film")
    assert renamed_to(settings, db, "Film") is None and db.get_setting(PENDING) is None


@pytest.fixture
def share_without_case(monkeypatch):
    """Linux leaves out a rename that only changes the letter case on such a share, and reports success."""
    rename = os.rename

    def skipping(source, target):
        if name_key(Path(source).name) != name_key(Path(target).name):
            rename(source, target)

    monkeypatch.setattr(os, "rename", skipping)


def make_clips(db) -> None:
    """The results as those of clips, which have no file in the folder of the originals."""
    with db.connect() as conn:
        conn.execute("""UPDATE results
                        SET original_path = replace(replace(original_path, '_original', 'Inbox'), 'png', 'mp4')""")


@pytest.fixture
def power_cut(monkeypatch):
    """power_cut(n): the app ends right after its n-th rename of a folder, so that nothing after it runs."""
    rename = os.rename

    class PowerCut(BaseException):
        pass

    def arm(number: int):
        left = [number]

        def renamed(source, target):
            rename(source, target)
            left[0] -= 1
            if left[0] == 0:
                raise PowerCut

        monkeypatch.setattr(os, "rename", renamed)
        monkeypatch.setattr(project_rename, "_settle_quietly", lambda *args: None)
        return pytest.raises(PowerCut)

    return arm


@pytest.fixture
def unmounted(settings, tmp_path):
    """Within unmounted(), only the empty mount point is there."""
    @contextmanager
    def away():
        settings.base_dir.rename(tmp_path / "away")
        settings.base_dir.mkdir()
        yield
        settings.base_dir.rmdir()
        (tmp_path / "away").rename(settings.base_dir)

    return away


NAMED = {
    "move": lambda s, db: move_images(s, db, "Film", "Images", ["F1_v1.png"], "Film", "References"),
    "move here": lambda s, db: move_images(s, db, "Other", "Images", ["x.png"], "Film", "References"),
    "rename": lambda s, db: rename_image(s, db, "Film", "Images", "F1_v1.png", "x"),
    "delete": lambda s, db: delete_images(s, db, "Film", "Images", ["F1_v1.png"], NOW),
    "list trash": lambda s, db: list_trash(s, db, "Film", NOW),
    "restore": lambda s, db: restore_trashed(s, db, "Film", 1),
    "restore several": lambda s, db: restore_several(s, db, "Film", [1]),
    "discard": lambda s, db: discard_trashed(s, db, "Film", 1),
    "discard several": lambda s, db: discard_several(s, db, "Film", [1]),
    "move selection": lambda s, db: move_selection(s, db, "Film", "Images", ["F1_v1.png"], "Other", "Images"),
    "move back": lambda s, db: move_back_selection(s, db, "Film", {"Images/x.png": ""}, "Other", "Images"),
    "move back from here": lambda s, db: move_back_selection(s, db, "Other", {"Images/a.png": "0"}, "Film", "Images"),
    "delete selection": lambda s, db: delete_selection(s, db, "Film", "Images", ["F1_v1.png"], NOW),
}


@pytest.mark.parametrize("operation", NAMED.values(), ids=NAMED)
def test_an_operation_that_waited_for_a_rename_does_nothing_under_the_old_name(settings, db, filled, other, monkeypatch,
                                                                              operation):
    """A share without letter case finds the folder by the old name too, and the rows would get that name."""
    find_in_any_case(monkeypatch, fileops, gallery_actions)
    image(other / "Images" / "x.png")
    errors = []

    def run():
        try:
            operation(settings, db)
        except Exception as exc:
            errors.append(exc)

    late = threading.Thread(target=run)
    with project_use.all_projects_idle():
        late.start()
        late.join(0.1)
        assert late.is_alive()
        rename_project(settings, db, "Film", "film")
        before = sorted(settings.base_dir.rglob("*"))
    late.join(10)
    assert [type(error) for error in errors] == [ProjectRenamed]
    assert sorted(settings.base_dir.rglob("*")) == before
    assert_all_name(db, "film")


@pytest.mark.parametrize("operation", ["restore several", "discard several", "move selection", "move back",
                                       "delete selection"])
def test_no_rename_comes_between_the_files_of_a_selection(settings, db, filled, other, monkeypatch, operation):
    held = []
    for module, name in ((fileops, "restore_trashed"), (fileops, "discard_trashed"), (gallery_actions, "move_images"),
                         (gallery_actions, "delete_images"), (gallery_actions, "split_selection")):
        def watched(*args, _real=getattr(module, name)):
            held.append(project_use._running)
            return _real(*args)

        monkeypatch.setattr(module, name, watched)
    image(other / "Images" / "x.png")
    NAMED[operation](settings, db)
    assert held and 0 not in held


def test_a_page_asked_for_during_a_rename_does_not_wait_for_the_changes_after_it(settings, db, project):
    finished = []
    page = threading.Thread(target=lambda: finished.append(finish_rename(settings, db)))
    with ExitStack() as change:
        with project_use.all_projects_idle():
            db.set_setting(PENDING, ["Film", "Kino", "Kino-1a2b3c4d"])
            page.start()
            page.join(0.1)
            assert page.is_alive()
            rename_project(settings, db, "Film", "Kino")
            change.enter_context(project_use.project_in_use())
        page.join(5)  # less than WAIT_SECONDS
        assert finished == [True]


def assert_files_and_rows_agree(settings, db) -> None:
    """All is in Kino: the listed images of the trash, the results in the inbox and the saved ones."""
    kino = settings.base_dir / "Kino"
    assert list_projects(settings) == ["Kino"] and "Film" not in set().union(*names_in(db).values())
    with db.connect() as conn:
        listed = {row["trash_path"] for row in conn.execute("SELECT trash_path FROM trash")}
        results = [dict(row) for row in conn.execute("SELECT inbox_path, saved_path FROM results")]
    assert listed == {file.relative_to(kino).as_posix() for file in (kino / "_trash").rglob("*.png")}
    waiting = {result["inbox_path"] for result in results} - {None}
    assert waiting == {file.relative_to(kino).as_posix() for file in (kino / "Inbox").iterdir()}
    assert all((kino / result["saved_path"]).is_file() for result in results if result["saved_path"])


# --- folder and rows ---------------------------------------------------------------------


def test_folder_tables_and_settings_follow(settings, db, filled):
    assert_all_name(db, "Film")
    rename_project(settings, db, "Film", "Kino")
    assert list_projects(settings) == ["Kino"]
    assert (settings.base_dir / "Kino" / "Images" / "F1_v1.png").is_file()
    assert_all_name(db, "Kino")
    assert count_inbox(db, "Kino") == 1 and db.get_setting(PENDING) is None
    assert row(db, "r1")["saved_path"] == "Images/F1_v1.png"  # paths start in the project folder


def test_every_table_with_a_project_column_is_listed(db):
    with db.connect() as conn:
        tables = [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        found = {table for table in tables
                 if any(column["name"] == "project" for column in conn.execute(f"PRAGMA table_info({table})"))}
    assert found == set(PROJECT_TABLES)


def test_rows_of_a_former_project_with_the_new_name_give_way(settings, db, filled, clock):
    user = add_former_project(settings, db)
    rename_project(settings, db, "Film", "Kino")
    assert Drafts(db).get(user, "Kino", "image").content == {"prompt": "Night."}
    assert roles_of(db, "Kino") == {"Images/F1_v1.png": "red boat", "Images/kino.png": "figure F1"}
    assert db.get_setting(last_name_key("Kino")) == "F1_v1.png"


def add_former_project(settings, db) -> int:
    """Rows of a project Kino whose folder was deleted on the share."""
    with db.connect() as conn:
        user = conn.execute("SELECT user_id FROM drafts").fetchone()[0]
    Drafts(db).save(user, "Kino", "image", 0, "pc", {"pc": 1}, {"prompt": "Former."})
    remember_roles(db, "Kino", {"Images/F1_v1.png": "former", "Images/kino.png": "figure F1"}, ())
    db.set_setting(last_name_key("Kino"), "former.png")
    return user


def test_restore_from_the_trash_works_after_the_rename(settings, db, filled):
    rename_project(settings, db, "Film", "Kino")
    [item] = list_trash(settings, db, "Kino", NOW)
    assert restore_trashed(settings, db, "Kino", item.id) == "Images/gone.png"
    assert (settings.base_dir / "Kino" / "Images" / "gone.png").is_file()


def test_references_moved_before_the_rename_still_resolve(settings, db, filled):
    rename_project(settings, db, "Film", "Kino")
    assert current_paths(db, settings.base_dir / "Kino", ["Images/old.png"]) == {"Images/old.png": "Images/new.png"}


# --- refusals and errors -----------------------------------------------------------------


@pytest.mark.parametrize("status", ACTIVE)
def test_a_running_job_refuses(settings, db, filled, status):
    with db.connect() as conn:
        conn.execute("UPDATE jobs SET status = ?", (status,))
    with pytest.raises(UserError) as caught:
        rename_project(settings, db, "Film", "Kino")
    assert caught.value.key == "projects.error.running"
    assert_untouched(settings, db)


def test_a_running_job_in_another_spelling_refuses(settings, db, project):
    """On a share without case both names lead to the folder."""
    add_result(db, project)
    with db.connect() as conn:
        conn.execute("UPDATE jobs SET status = 'processing', project = 'film'")
    with pytest.raises(UserError):
        rename_project(settings, db, "Film", "Kino")
    assert list_projects(settings) == ["Film"]


@pytest.mark.parametrize("clip", [False, True])
def test_a_refusal_moves_no_rows_to_a_copy_and_searches_no_project(settings, db, filled, monkeypatch, clip):
    """The copy has the originals, which the project no longer has."""
    if clip:
        make_clips(db)
    shutil.copytree(filled, settings.base_dir / "Backup")
    shutil.rmtree(filled / "_original")
    shutil.rmtree(filled / "_meta")
    for number in range(20):
        (settings.base_dir / f"Project {number}").mkdir()
    with db.connect() as conn:
        conn.execute("UPDATE jobs SET status = 'processing'")
    listed, scandir = [], os.scandir

    def counted(path):
        listed.append(path)
        return scandir(path)

    monkeypatch.setattr(os, "scandir", counted)
    with pytest.raises(UserError):
        rename_project(settings, db, "Film", "Kino")
    assert set(listed) == {settings.base_dir} and len(listed) <= 4
    assert_all_name(db, "Film")
    assert db.get_setting(PENDING) is None


def test_no_job_starts_between_the_check_and_the_rows(settings, db, filled, monkeypatch):
    refuse_running = project_rename._refuse_running

    def checked(*args):
        refuse_running(*args)
        other = sqlite3.connect(db.path, timeout=0)
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            other.execute("UPDATE jobs SET status = 'queued'")
        other.close()

    monkeypatch.setattr(project_rename, "_refuse_running", checked)
    rename_project(settings, db, "Film", "Kino")


@pytest.mark.parametrize("status", ["completed", "failed", "unknown"])
def test_an_ended_job_does_not_refuse(settings, db, filled, status):
    with db.connect() as conn:
        conn.execute("UPDATE jobs SET status = ?", (status,))
    rename_project(settings, db, "Film", "Kino")
    assert_all_name(db, "Kino")


def test_a_job_of_another_project_does_not_refuse(settings, db, filled, other):
    with db.connect() as conn:
        conn.execute("UPDATE jobs SET status = 'processing', project = 'Other'")
    rename_project(settings, db, "Film", "Kino")
    assert list_projects(settings) == ["Kino", "Other"] and names_in(db)["jobs"] == {"Other"}


@pytest.mark.parametrize("new", ["Kino", "film"])
def test_a_refusing_share_changes_nothing(settings, db, filled, monkeypatch, new):
    def refuse(source, target):
        raise PermissionError(13, "Permission denied", str(source))

    monkeypatch.setattr(os, "rename", refuse)
    with pytest.raises(PermissionError):
        rename_project(settings, db, "Film", new)
    assert_untouched(settings, db)


def test_a_share_that_refuses_the_second_step_gets_the_first_back(settings, db, filled, monkeypatch):
    rename = os.rename

    def refuse(source, target):
        if Path(target).name == "film":
            raise PermissionError(13, "Permission denied", str(source))
        rename(source, target)

    monkeypatch.setattr(os, "rename", refuse)
    with pytest.raises(PermissionError):
        rename_project(settings, db, "Film", "film")
    assert_untouched(settings, db)


class RefusedCommit(sqlite3.Connection):
    """Refuses to commit once a folder was renamed, as a full disk does."""

    base: Path

    def commit(self):
        if not (self.base / "Film").exists():
            raise sqlite3.OperationalError("database or disk is full")
        super().commit()


@pytest.mark.parametrize("new", ["Kino", "film"])
def test_a_failed_commit_moves_the_folder_back(settings, db, filled, monkeypatch, new):
    connect = sqlite3.connect
    monkeypatch.setattr(RefusedCommit, "base", settings.base_dir, raising=False)
    monkeypatch.setattr(sqlite3, "connect", lambda *args, **options: connect(*args, factory=RefusedCommit, **options))
    with pytest.raises(sqlite3.OperationalError):
        rename_project(settings, db, "Film", new)
    monkeypatch.undo()
    assert_untouched(settings, db)


@pytest.mark.parametrize("new", ["Kino", "film"])
def test_a_rename_reported_as_failed_but_done_counts(settings, db, filled, monkeypatch, new):
    rename = os.rename

    def renamed_but_failed(source, target):
        rename(source, target)
        raise OSError(5, "Input/output error", str(source))

    monkeypatch.setattr(os, "rename", renamed_but_failed)
    rename_project(settings, db, "Film", new)
    assert list_projects(settings) == [new]
    assert_all_name(db, new)


def test_a_taken_name_is_refused_in_any_case(settings, db, filled, other):
    (settings.base_dir / "Empty").mkdir()
    (settings.base_dir / "notes").write_text("x")
    for taken in ("Other", "OTHER", "empty", "Empty", "Notes"):
        with pytest.raises(FileExistsError):
            rename_project(settings, db, "Film", taken)
    assert list_projects(settings) == ["Empty", "Film", "Other"]
    assert_all_name(db, "Film")


def test_unknown_projects_and_invalid_names_are_refused(settings, db, filled):
    for old in ("Kino", "film", "..", "_webtemp"):  # film: only the spelling of the folder names it
        with pytest.raises(NotFound):
            rename_project(settings, db, old, "New")
    for new in ("", "_x", "a/b", "CON", "x" * 65):
        with pytest.raises(InvalidName):
            rename_project(settings, db, "Film", new)
    rename_project(settings, db, "Film", "Film")
    assert_untouched(settings, db)


# --- letter case only --------------------------------------------------------------------


def test_only_the_letter_case_changes(settings, db, filled, share_without_case):
    rename_project(settings, db, "Film", "film")
    assert list_projects(settings) == ["film"] and (settings.base_dir / "film" / "Images" / "F1_v1.png").is_file()
    assert_all_name(db, "film")
    assert renamed_to(settings, db, "Film") == "film" and renamed_to(settings, db, "film") is None


def test_a_long_name_changes_its_letter_case(settings, db, share_without_case):
    create_project(settings, "X" * 64)
    seen = []
    rename = os.rename
    os.rename = lambda source, target: (seen.append(Path(target).name), rename(source, target))
    try:
        rename_project(settings, db, "X" * 64, "x" * 64)
    finally:
        os.rename = rename
    assert list_projects(settings) == ["x" * 64]
    assert len(seen) == 2 and len(seen[0]) == 64  # after a crash the folder is still a project


# --- a crash between folder and database --------------------------------------------------


def test_the_next_start_finishes_a_rename_that_was_cut_off(settings, db, filled, power_cut, clock, monkeypatch):
    with power_cut(1):
        rename_project(settings, db, "Film", "Kino")
    assert list_projects(settings) == ["Kino"] and names_in(db)["jobs"] == {"Film"}
    monkeypatch.undo()
    with signed_in(create_app(settings, clock)):
        assert_all_name(db, "Kino")
    assert renamed_to(settings, db, "Film") == "Kino" and db.get_setting(PENDING) is None
    assert len(list_trash(settings, db, "Kino", NOW)) == 1


def test_a_case_rename_that_was_cut_off_can_be_repeated(settings, db, filled, power_cut, monkeypatch):
    with power_cut(1):
        rename_project(settings, db, "Film", "film")
    [between] = list_projects(settings)
    assert between.startswith("film-")
    monkeypatch.undo()
    (settings.base_dir / "film").mkdir()  # made on the share since then
    finish_rename(settings, db)
    assert names_in(db)["jobs"] == {between}
    (settings.base_dir / "film").rmdir()
    rename_project(settings, db, between, "film")
    assert list_projects(settings) == ["film"]
    assert_all_name(db, "film")
    assert renamed_to(settings, db, "Film") == "film" and db.get_setting(PENDING) is None


def test_a_crash_before_the_folder_moved_changes_nothing(settings, db, filled):
    db.set_setting(PENDING, ["Film", "Kino", "Kino-1a2b3c4d"])
    (settings.base_dir / "Kino").mkdir()  # made on the share since then
    finish_rename(settings, db)
    (settings.base_dir / "Kino").rmdir()
    assert_untouched(settings, db)


def test_a_missing_share_leaves_the_rest_to_a_later_run(settings, db, filled, power_cut, unmounted, clock, monkeypatch):
    with power_cut(1):
        rename_project(settings, db, "Film", "Kino")
    monkeypatch.undo()
    with unmounted():
        (settings.base_dir / "Kino").mkdir()  # made while the share was not mounted; only the marker file is missing
        assert not finish_rename(settings, db)
        assert names_in(db)["jobs"] == {"Film"}
        (settings.base_dir / "Kino").rmdir()
    assert (settings.base_dir / MARKER).exists()
    housekeeping(settings, db, clock)
    assert_all_name(db, "Kino")


def test_a_missing_share_is_known_without_a_marker_file(tmp_path, power_cut, unmounted, clock, monkeypatch):
    settings = make_settings(tmp_path, _keep_marker=False, base_dir_marker="")
    db = Database(settings.data_dir / "atelier.db")
    db.migrate()
    create_project(settings, "Film")
    db.set_setting("ui.current_project", "Film")
    with power_cut(1):
        rename_project(settings, db, "Film", "Kino")
    monkeypatch.undo()
    with unmounted():
        housekeeping(settings, db, clock)
        assert db.get_setting(PENDING)
    housekeeping(settings, db, clock)
    assert db.get_setting("ui.current_project") == "Kino" and db.get_setting(PENDING) is None


def test_a_folder_that_is_gone_holds_up_no_other_rename(settings, db, filled, other, power_cut, monkeypatch):
    with power_cut(1):
        rename_project(settings, db, "Film", "Kino")
    monkeypatch.undo()
    shutil.rmtree(settings.base_dir / "Kino")
    rename_project(settings, db, "Other", "Cinema")
    assert list_projects(settings) == ["Cinema"]
    assert names_in(db)["jobs"] == {"Film"} and db.get_setting(PENDING) is None


@pytest.mark.parametrize("generated", [True, False])
def test_a_former_folder_made_again_gets_no_rows(settings, db, project, power_cut, monkeypatch, generated):
    """Another program writes to the old path between the crash and the next start."""
    if generated:
        saved_result(settings, db, project, "Images/F1_v1.png")
    db.set_setting("ui.current_project", "Film")
    with power_cut(1):
        rename_project(settings, db, "Film", "Kino")
    monkeypatch.undo()
    (settings.base_dir / "Film" / "Shots").mkdir(parents=True)
    finish_rename(settings, db)
    assert db.get_setting("ui.current_project") == "Kino" and names_in(db)["jobs"] <= {"Kino"}


@pytest.mark.parametrize(("folders", "found"), [
    (("Film", "Kino"), "Film"), (("Kino-1a2b3c4d", "Kino"), "Kino-1a2b3c4d"), (("Kino", "Other"), "Kino"),
    (("Other",), "Film"),
])
def test_without_contents_the_order_of_the_names_decides(settings, db, folders, found):
    db.set_setting("ui.current_project", "Film")
    db.set_setting(PENDING, ["Film", "Kino", "Kino-1a2b3c4d"])
    for folder in folders:
        (settings.base_dir / folder).mkdir()
    assert finish_rename(settings, db) and db.get_setting("ui.current_project") == found


@pytest.mark.parametrize("clip", [False, True])
def test_a_new_project_gets_no_rows_of_a_folder_renamed_by_hand(settings, db, filled, clock, clip):
    if clip:
        make_clips(db)
        meta = create_project(settings, "Dune") / "_meta" / "F1_v1.json"  # one file name in common
        meta.touch()
    db.set_setting(PENDING, ["Film", "Kino", "Kino-1a2b3c4d"])  # the share failed before it renamed the folder
    filled.rename(settings.base_dir / "Film 2026")
    create_project(settings, "Kino")
    [user] = [row["user_id"] for row in rows_of(db, "drafts")]
    Drafts(db).save(user, "Kino", "image", 0, "pc", {"pc": 1}, {"prompt": "New project."})
    assert finish_rename(settings, db)
    assert names_in(db)["jobs"] == names_in(db)["trash"] == {"Film 2026"}
    assert Drafts(db).get(user, "Kino", "image").content == {"prompt": "New project."}
    assert Drafts(db).get(user, "Film 2026", "image").content == {"prompt": "Night."}


@pytest.mark.parametrize(("lost", "folder", "found"), [
    ("clip", "Kino", "Kino"), ("meta folder", "Kino", "Kino"), ("nothing", "Kino", "Kino"),
    ("nothing", "Film 2026", "Film")])
def test_a_name_typed_for_a_clip_leads_to_no_other_project(settings, db, project, lost, folder, found):
    """The meta file of a saved clip has that name too, and another project can have one of the same name."""
    saved_result(settings, db, project, "Images/F1_v1.png")
    make_clips(db)
    (create_project(settings, "Dune") / "_meta" / "F1_v1.json").touch()
    if lost == "clip":
        delete_images(settings, db, "Film", "Images", ["F1_v1.png"], NOW)
    elif lost == "meta folder":
        shutil.rmtree(project / "_meta")
    db.set_setting(PENDING, ["Film", "Kino", "Kino-1a2b3c4d"])
    project.rename(settings.base_dir / folder)
    assert finish_rename(settings, db) and names_in(db)["jobs"] == {found}


def test_a_name_typed_for_a_clip_tells_the_folder_from_a_new_project_under_the_old_name(settings, db, project):
    saved_result(settings, db, project, "Images/F1_v1.png")
    make_clips(db)
    db.set_setting(PENDING, ["Film", "Kino", "Kino-1a2b3c4d"])
    project.rename(settings.base_dir / "Kino")
    create_project(settings, "Film")
    assert finish_rename(settings, db) and names_in(db)["jobs"] == {"Kino"}


def test_the_trash_is_emptied_only_after_the_rename_has_ended(settings, db, filled, power_cut, unmounted, clock,
                                                              monkeypatch):
    """Else the due rows of the former name are dropped, and the originals of their images stay for good."""
    delete_images(settings, db, "Film", "Images", ["F1_v1.png"], NOW)
    original = f"_original/{JOB[:8]}_1.png"
    with power_cut(1):
        rename_project(settings, db, "Film", "Kino")
    monkeypatch.undo()
    clock.advance(days=100)
    with unmounted():
        assert housekeeping(settings, db, clock)["trash"] == 0
        assert len(rows_of(db, "trash")) == 2
    assert (settings.base_dir / "Kino" / original).is_file()
    housekeeping(settings, db, clock)
    assert rows_of(db, "trash") == [] and not (settings.base_dir / "Kino" / original).exists()


def test_the_trash_of_a_project_made_and_removed_on_the_share_under_a_former_name_is_emptied(settings, db, project,
                                                                                            clock):
    rename_project(settings, db, "Film", "Kino")
    folder = settings.base_dir / "Film" / "Images"
    folder.mkdir(parents=True)
    image(folder / "a.png")
    delete_images(settings, db, "Film", "Images", ["a.png"], NOW)
    shutil.rmtree(folder.parent)
    clock.advance(days=100)
    assert housekeeping(settings, db, clock)["trash"] == 1 and rows_of(db, "trash") == []


def rows_of(db, table: str) -> list[dict]:
    with db.connect() as conn:
        return [dict(row) for row in conn.execute(f"SELECT * FROM {table}")]


def test_an_unfinished_rename_ends_before_the_next_one(settings, db, filled, power_cut, monkeypatch):
    with power_cut(1):
        rename_project(settings, db, "Film", "Kino")
    monkeypatch.undo()
    rename_project(settings, db, "Kino", "Cinema")
    assert list_projects(settings) == ["Cinema"]
    assert names_in(db)["jobs"] == names_in(db)["trash"] == {"Cinema"}
    assert renamed_to(settings, db, "Film") == renamed_to(settings, db, "Kino") == "Cinema"


# --- former names ------------------------------------------------------------------------


def test_renamed_twice_leads_to_the_last_name(settings, db, project):
    rename_project(settings, db, "Film", "Kino")
    rename_project(settings, db, "Kino", "Cinema")
    assert renamed_to(settings, db, "Film") == renamed_to(settings, db, "Kino") == "Cinema"
    assert renamed_to(settings, db, "Cinema") is None and renamed_to(settings, db, "Other") is None


def test_back_to_the_first_name_leaves_no_loop(settings, db, project):
    rename_project(settings, db, "Film", "Kino")
    rename_project(settings, db, "Kino", "Film")
    assert renamed_to(settings, db, "Film") is None and renamed_to(settings, db, "Kino") == "Film"


def test_a_former_name_given_to_another_project_leads_nowhere(settings, db, project, other):
    rename_project(settings, db, "Film", "Kino")
    rename_project(settings, db, "Other", "Film")
    shutil.rmtree(settings.base_dir / "Film")
    assert renamed_to(settings, db, "Film") is None and renamed_to(settings, db, "Other") is None


def test_a_former_name_that_is_a_project_again_leads_nowhere(settings, db, project):
    rename_project(settings, db, "Film", "Kino")
    create_project(settings, "Film")
    assert renamed_to(settings, db, "Film") is None
    shutil.rmtree(settings.base_dir / "Film")
    assert renamed_to(settings, db, "Film") == "Kino"
    shutil.rmtree(settings.base_dir / "Kino")
    assert renamed_to(settings, db, "Film") is None


def test_an_empty_mount_point_says_nothing_about_a_former_name(settings, db, project, unmounted):
    rename_project(settings, db, "Film", "Kino")
    with unmounted(), pytest.raises(ShareMissing):
        renamed_to(settings, db, "Film")
    assert renamed_to(settings, db, "Film") == "Kino"


# --- file operations at the same time -----------------------------------------------------


# Operation → the step of fileops.py that comes after the file has moved and before its rows follow
HALFWAY = {
    "move": (lambda s, db: move_images(s, db, "Film", "Images", ["F1_v1.png"], "Film", "References"), "_follow_within"),
    "delete": (lambda s, db: delete_images(s, db, "Film", "Images", ["F1_v1.png"], NOW), "_trash_follow"),
    "restore": (lambda s, db: restore_trashed(s, db, "Film", 1), "_leave_trash"),
    "discard result": (lambda s, db: discard_result(s, db, "r2", NOW), "_record_trash"),
}


@pytest.mark.parametrize(("operation", "step"), HALFWAY.values(), ids=HALFWAY)
def test_a_rename_waits_until_the_rows_follow_the_file(settings, db, filled, monkeypatch, operation, step):
    halfway, go_on = threading.Event(), threading.Event()
    follow = getattr(fileops, step)

    def held_up(*args):
        halfway.set()
        assert go_on.wait(10)
        return follow(*args)

    monkeypatch.setattr(fileops, step, held_up)
    change = threading.Thread(target=operation, args=(settings, db))
    rename = threading.Thread(target=rename_project, args=(settings, db, "Film", "Kino"))
    change.start()
    assert halfway.wait(10)
    rename.start()
    rename.join(0.2)
    waiting = rename.is_alive() and list_projects(settings) == ["Film"]
    go_on.set()
    change.join(5)
    rename.join(5)  # less than WAIT_SECONDS: the end of the change wakes it up
    assert waiting
    assert_files_and_rows_agree(settings, db)


def test_a_file_operation_that_takes_too_long_refuses_the_rename(settings, db, filled, monkeypatch):
    monkeypatch.setattr(project_use, "WAIT_SECONDS", 0.01)
    with project_use.project_in_use(), pytest.raises(OSError):
        rename_project(settings, db, "Film", "Kino")
    assert_untouched(settings, db)


OPERATIONS = {
    "create folder": lambda s, db, film, clock: create_folder(s, film, "", "Shots"),
    "place": lambda s, db, film, clock: place_without_overwrite(film / "Images" / "new.png", film, "x", "png"),
    "move": lambda s, db, film, clock: move_images(s, db, "Film", "Images", ["new.png"], "Film", "References"),
    "rename": lambda s, db, film, clock: rename_image(s, db, "Film", "Images", "new.png", "x"),
    "delete": lambda s, db, film, clock: delete_images(s, db, "Film", "Images", ["new.png"], NOW),
    "list trash": lambda s, db, film, clock: list_trash(s, db, "Film", NOW),
    "restore": lambda s, db, film, clock: restore_trashed(s, db, "Film", 1),
    "discard": lambda s, db, film, clock: discard_trashed(s, db, "Film", 1),
    "purge": lambda s, db, film, clock: purge_trash_rows(s, db, clock()),
    "save": lambda s, db, film, clock: save_result(s, db, "r2", "Images", "F1_v2"),
    "discard result": lambda s, db, film, clock: discard_result(s, db, "r2", NOW),
    "frame": lambda s, db, film, clock: save_frame(s, film, "Images/a.mp4", None, "Stills", NOW),
}


@pytest.mark.parametrize("operation", OPERATIONS.values(), ids=OPERATIONS)
def test_an_operation_that_comes_during_a_rename_makes_no_second_folder(settings, db, filled, clock, operation):
    """It waits and then finds no project of the old name, so it neither writes there nor drops rows."""
    clock.advance(days=100)  # the trash is due
    errors = []

    def run():
        try:
            operation(settings, db, filled, clock)
        except (LookupError, OSError, ValueError, ProjectRenamed) as exc:
            errors.append(exc)

    late = threading.Thread(target=run)
    with project_use.all_projects_idle():
        late.start()
        late.join(0.1)
        assert late.is_alive() and not errors
        rename_project(settings, db, "Film", "Kino")
    late.join(10)
    assert not late.is_alive()
    assert_files_and_rows_agree(settings, db)
