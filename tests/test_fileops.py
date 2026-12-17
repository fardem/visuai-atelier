import pytest

from visuail_atelier import fileops
from visuail_atelier.errors import UserError
from visuail_atelier.fileops import create_folder, free_name, managed_folder, place_without_overwrite, target_folders
from visuail_atelier.projects import NotFound, create_project
from visuail_atelier.web.uploads import upload_stem


@pytest.fixture
def project(settings):
    return create_project(settings, "Film")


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


def test_upload_stem_falls_back_for_invalid_names():
    assert upload_stem("C:\\x\\F1 face.png", "image") == "F1 face"
    assert upload_stem("_secret.png", "image") == "image"
    assert upload_stem("CON.png", "reference") == "reference"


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
