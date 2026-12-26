"""The folder order from the Settings page on every page that lists folders, and the references folder."""

import re

import pytest

from visuai_atelier.folders import clean_folder_names, folder_order, folder_rows
from visuai_atelier.gallery import folder_tree
from visuai_atelier.projects import create_project

from .test_generate_web import png_bytes

ORDER = ["Shots", "Images", "Referenzen", "Assets"]


def add(project, *paths):
    for path in paths:
        file = project / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(png_bytes())


@pytest.fixture
def film(client, settings):
    client.post("/projects", data={"name": "Film", "template": "1"})
    project = settings.base_dir / "Film"
    add(project, "Assets/F10/a.png", "Assets/F2/a.png", "Images/b.png", "Referenzen/c.png", "Shots/d.png", "Aaa/e.png")
    client.post("/settings/folder-order", data={"order": ORDER})
    return project


SORTED = ["Shots", "Images", "Referenzen", "Assets", "Assets/F2", "Assets/F10", "Aaa"]


def options(text):
    return [value for value in re.findall(r'<option value="([^"]*)"', text) if value]


def test_order_applies_everywhere(client, film):
    page = client.get("/projects/Film/gallery").text
    tree = re.search(r'<nav class="folder-tree".*?</nav>', page, re.S).group(0)
    assert re.findall(r'data-drop-target="([^"]+)"', tree) == SORTED
    assert re.findall(r'<details class="folder-section" data-rel="([^"]*)"', page) == [
        "Shots", "Images", "Referenzen", "Assets/F2", "Assets/F10", "Aaa"]
    chips = re.search(r'<nav class="subfolders".*?</nav>', page, re.S).group(0)
    assert re.findall(r'">([^<]+)</a>', chips) == ["Shots", "Images", "Referenzen", "Assets", "Aaa"]
    move = page[page.index('id="move-form"'):]
    assert [name for name in options(move) if name in SORTED] == SORTED
    library = client.get("/projects/Film/library").text
    assert re.findall(r'name="library-folder" value="([^"]+)"', library) == [
        "Shots", "Images", "Referenzen", "Assets/F2", "Assets/F10", "Aaa"]


def test_order_applies_to_the_keep_form(client, film, settings):
    from visuai_atelier.inbox import save_form

    assert [name for name in options(client.get("/projects/Film/inbox").text) if name in SORTED] == SORTED
    assert save_form(settings, client.app.state.db, film).target == "Referenzen"
    assert save_form(settings, client.app.state.db, film, "mp4").target == "Shots"


def test_ticks_filter_and_the_order_sorts(client, film):
    client.post("/settings/folder-order", data={"order": ORDER, "folders": ["Assets", "Images"]})
    library = client.get("/projects/Film/library").text
    assert re.findall(r'name="library-folder" value="([^"]+)"', library) == ["Images", "Assets/F2", "Assets/F10"]


def test_saved_library_order_counts_until_an_order_is_saved(client, settings):
    db = client.app.state.db
    db.set_setting("ui.library_folders", ["Assets", "References"])
    names = ["Images", "References", "Referenzen", "Shots", "Assets", "Zzz"]
    assert sorted(names, key=folder_order(db, settings).key) == [
        "Assets", "References", "Referenzen", "Shots", "Images", "Zzz"]
    assert [row for row in folder_rows(db, settings) if row[1]] == [("Assets", True), ("Referenzen", True)]


def test_folder_that_no_project_has_can_be_unticked(client, settings):
    client.app.state.db.set_setting("ui.library_folders", ["Gone"])
    assert ("Gone", True) in folder_rows(client.app.state.db, settings)


def test_clean_folder_names_drops_repeats_and_unusable_names():
    names = ["Assets", "assets", "", " ", "Inbox", "inbox", "_meta", "Assets/Props", "a:b", "References"]
    assert clean_folder_names(names, "Inbox") == ["Assets", "References"]


def test_tree_without_an_order_is_sorted_by_name(settings):
    project = create_project(settings, "Film")
    assert [node.rel for node in folder_tree(project, frozenset({"Inbox"}))] == ["", "Images", "References"]


def upload(client, name="new.png"):
    response = client.post("/projects/Film/references", files={"files": (name, png_bytes(), "image/png")},
                           headers={"accept": "application/json"})
    assert response.status_code == 201, response.text
    return response.json()["paths"]


def test_older_project_keeps_its_references_folder(client, settings):
    project = create_project(settings, "Film")
    client.post("/projects/Film/select")
    assert upload(client) == ["References/new.png"]
    assert not (project / "Referenzen").exists()
    assert "References" in client.get("/projects/Film/generate").text


def test_project_with_both_folders_uses_the_current_name(client, settings):
    project = create_project(settings, "Film")
    (project / "Referenzen").mkdir()
    assert upload(client) == ["Referenzen/new.png"]
    add(project, "References/old.png")
    library = client.get("/projects/Film/library").text
    assert re.findall(r'name="library-folder" value="([^"]+)"', library) == ["References", "Referenzen"]


def test_new_project_takes_the_name_from_the_settings(client, settings):
    client.post("/settings/folder-template", data={"references": "Refs", "folders": "Refs/Faces\nShots"})
    client.post("/projects", data={"name": "Film", "template": "1"})
    names = {entry.name for entry in (settings.base_dir / "Film").iterdir()}
    assert {"Refs", "Shots"} <= names and not names & {"References", "Referenzen"}
    assert upload(client) == ["Refs/new.png"]


def test_template_saved_by_an_older_version_makes_one_references_folder(client, settings):
    client.app.state.db.set_setting("ui.folder_template", ["References/Characters", "Images/Scenes"])
    client.post("/projects", data={"name": "Film", "template": "1"})
    project = settings.base_dir / "Film"
    assert (project / "Referenzen" / "Characters").is_dir() and not (project / "References").exists()


def test_upload_creates_a_missing_references_folder(client, settings):
    (settings.base_dir / "Film").mkdir()
    client.post("/projects/Film/select")
    assert upload(client) == ["Referenzen/new.png"]
