import shutil
import os

import pytest
from fastapi.testclient import TestClient

from visuai_atelier.main import create_app
from visuai_atelier.projects import (
    InvalidName,
    NotFound,
    create_project,
    create_subfolder,
    ensure_structure,
    list_projects,
    list_unusable_folders,
    resolve_inside,
    validate_name,
)

STANDARD = ("Inbox", "References", "Images", "_original", "_meta")


def test_create_project_creates_subfolders(settings):
    path = create_project(settings, "Film 01")
    assert path == settings.base_dir / "Film 01"
    for folder in STANDARD:
        assert (path / folder).is_dir()


def test_duplicate_project_rejected(settings):
    create_project(settings, "Film")
    with pytest.raises(FileExistsError):
        create_project(settings, "Film")


def test_folder_created_outside_app_is_listed(settings):
    (settings.base_dir / "From Explorer").mkdir()
    assert "From Explorer" in list_projects(settings)


def test_list_is_sorted(settings):
    for name in ("b", "A", "c"):
        (settings.base_dir / name).mkdir()
    assert list_projects(settings) == ["A", "b", "c"]


def test_list_excludes_system_dirs(settings):
    for name in ("_webtemp", ".hidden", "@eaDir", "#recycle", "Film"):
        (settings.base_dir / name).mkdir()
    (settings.base_dir / "file.txt").write_text("x")
    assert list_projects(settings) == ["Film"]


def test_ensure_structure_adds_missing_subfolders(settings):
    project = settings.base_dir / "Old"
    (project / "Images").mkdir(parents=True)
    (project / "Images" / "keep.png").write_bytes(b"data")
    ensure_structure(settings, "Old")
    for folder in STANDARD:
        assert (project / folder).is_dir()
    assert (project / "Images" / "keep.png").read_bytes() == b"data"


def test_ensure_structure_unknown_project(settings):
    with pytest.raises(NotFound):
        ensure_structure(settings, "Missing")


@pytest.mark.parametrize(
    "name",
    ["", "..", "_x", ".x", "@x", "#x", "a/b", "a\\b", "a:b", "a*b", "CON", "lpt1", "con.txt",
     "name.", "name ", " name", "x" * 65, "a\x00b", "a\tb"],
)
def test_invalid_names_rejected(name):
    with pytest.raises(InvalidName):
        validate_name(name)


@pytest.mark.parametrize("name", ["Film 01", "F1-K1", "Shots", "S01", "Projekt_ä", "x" * 64])
def test_valid_names(name):
    assert validate_name(name) == name


def test_subfolder_nested(settings):
    project = create_project(settings, "Film")
    path = create_subfolder(project, "Shots/S01")
    assert path == project / "Shots" / "S01"
    assert path.is_dir()


@pytest.mark.parametrize("rel", ["../x", "Shots//S01", "Shots/../x", "Shots/CON", "/abs"])
def test_subfolder_invalid(settings, rel):
    project = create_project(settings, "Film")
    with pytest.raises(InvalidName):
        create_subfolder(project, rel)


@pytest.mark.parametrize("rel", ["../x", "/etc/passwd", "a/../../x"])
def test_resolve_inside_rejects_escape(tmp_path, rel):
    root = tmp_path / "root"
    root.mkdir()
    with pytest.raises(NotFound):
        resolve_inside(root, rel)


def test_resolve_inside_rejects_symlink_escape(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    os.symlink(outside, root / "link")
    with pytest.raises(NotFound):
        resolve_inside(root, "link/secret.png")


def test_resolve_inside_accepts_inner_path(tmp_path):
    root = tmp_path / "root"
    (root / "a").mkdir(parents=True)
    assert resolve_inside(root, "a/b.png") == (root / "a" / "b.png").resolve()


def test_projects_page_lists_projects(client, settings):
    create_project(settings, "Film")
    response = client.get("/")
    assert response.status_code == 200
    assert "Film" in response.text


def test_create_project_via_web(client, settings):
    response = client.post("/projects", data={"name": "Film 02"}, follow_redirects=False)
    assert response.status_code == 303
    assert (settings.base_dir / "Film 02" / "Inbox").is_dir()
    assert client.app.state.db.get_setting("ui.current_project") == "Film 02"


def test_create_project_invalid_name_via_web(client, settings):
    response = client.post("/projects", data={"name": "a:b"})
    assert response.status_code == 400
    assert not (settings.base_dir / "a:b").exists()


def test_create_project_duplicate_via_web(client, settings):
    create_project(settings, "Film")
    assert client.post("/projects", data={"name": "Film"}).status_code == 409


def test_select_existing_folder_adds_missing_subfolders(client, settings):
    project = settings.base_dir / "Old"
    (project / "Images").mkdir(parents=True)
    (project / "Images" / "keep.png").write_bytes(b"data")
    response = client.post("/projects/Old/select", follow_redirects=False)
    assert response.status_code == 303
    for folder in STANDARD:
        assert (project / folder).is_dir()
    assert (project / "Images" / "keep.png").read_bytes() == b"data"


def test_select_from_header_form(client, settings):
    (settings.base_dir / "Old").mkdir()
    response = client.post("/projects/select", data={"name": "Old"}, follow_redirects=False)
    assert response.status_code == 303
    assert client.app.state.db.get_setting("ui.current_project") == "Old"


def test_select_unknown_project_404(client):
    assert client.post("/projects/Missing/select").status_code == 404


def test_select_system_folder_404(client, settings):
    (settings.base_dir / "_webtemp").mkdir(exist_ok=True)
    assert client.post("/projects/_webtemp/select").status_code == 404


def test_current_project_persists(client, settings, clock):
    create_project(settings, "Film")
    client.post("/projects/Film/select")
    with TestClient(create_app(settings, clock)) as fresh:
        assert '<option value="Film" selected>' in fresh.get("/").text


def test_create_subfolder_via_web(client, settings):
    create_project(settings, "Film")
    response = client.post("/projects/Film/folders", data={"path": "Shots/S01"}, follow_redirects=False)
    assert response.status_code == 303
    assert (settings.base_dir / "Film" / "Shots" / "S01").is_dir()


def test_create_subfolder_invalid_via_web(client, settings):
    create_project(settings, "Film")
    assert client.post("/projects/Film/folders", data={"path": "../evil"}).status_code == 400
    assert not (settings.base_dir / "evil").exists()


def test_unusable_folders_listed_with_reason(settings):
    for name in ("Film", "CON", "trailing.", "_hidden", ".git", "@eaDir", "#recycle"):
        (settings.base_dir / name).mkdir()
    (settings.base_dir / "file.txt").write_text("x")
    unusable = list_unusable_folders(settings)
    assert [name for name, _ in unusable] == ["CON", "trailing."]
    assert all(reason for _, reason in unusable)


def test_projects_page_names_unusable_folders(client, settings):
    (settings.base_dir / "Shot.").mkdir()
    page = client.get("/").text
    assert "Shot." in page


def test_start_page_without_project_shows_the_project_list(client):
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 200
    assert 'action="/projects"' in response.text


def test_start_page_opens_generate_of_the_last_project(client):
    client.post("/projects", data={"name": "Film"})
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/projects/Film/generate"


def test_start_page_falls_back_when_the_last_project_is_gone(client, settings):
    client.post("/projects", data={"name": "Film"})
    shutil.rmtree(settings.base_dir / "Film")
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 200
    assert 'action="/projects"' in response.text


def test_project_list_has_its_own_address(client):
    client.post("/projects", data={"name": "Film"})
    page = client.get("/projects")
    assert page.status_code == 200
    assert 'action="/projects"' in page.text
    assert '<a href="/projects">' in page.text


def test_new_project_opens_its_generate_page(client):
    response = client.post("/projects", data={"name": "Film"}, follow_redirects=False)
    assert response.headers["location"] == "/projects/Film/generate"


def test_project_name_with_space_redirects_quoted(client):
    client.post("/projects", data={"name": "Mein Film"})
    assert client.get("/", follow_redirects=False).headers["location"] == "/projects/Mein%20Film/generate"
