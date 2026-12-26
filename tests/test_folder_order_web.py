"""The folder order from the Settings page on every page that lists folders, and the references folder."""

import re

import pytest

from visuai_atelier.folders import FolderRow, clean_folder_names, folder_order, folder_rows
from visuai_atelier.gallery import folder_tree
from visuai_atelier.projects import create_project
from visuai_atelier.storage import file_folders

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
    assert [row for row in folder_rows(db, settings) if row.ticked] == [
        FolderRow("Assets", True, frozenset()), FolderRow("Referenzen", True, None)]


def test_folder_that_no_project_has_can_be_unticked(client, settings):
    client.app.state.db.set_setting("ui.library_folders", ["Gone"])
    assert FolderRow("Gone", True, frozenset()) in folder_rows(client.app.state.db, settings)


def kinds_field(page, name):
    """The kinds offered in the row of a folder, each with its tick; None without the chip."""
    row = re.search(rf'<li>(?:(?!</li>).)*name="order" value="{name}".*?</li>', page, re.S).group(0)
    found = re.findall(rf'<input type="checkbox" name="kinds" value="{name}/([a-z]+)"[^>]*?( checked)?>', row)
    return {kind: bool(tick) for kind, tick in found} or None


def test_a_folder_becomes_a_storage_folder_with_its_kinds(client, settings):
    page = client.post("/settings/folder-order", data={"order": ["Assets", "Shots"], "folders": ["Shots"],
                                                       "kinds": ["Assets/text", "Assets/audio"]}).text
    assert "Folders saved." in page
    assert kinds_field(page, "Assets") == {"image": False, "video": False, "audio": True, "text": True, "other": False}
    assert not any(kinds_field(page, "Shots").values())
    assert ">Audio, Text files<" in page
    db = client.app.state.db
    assert db.get_setting("ui.storage_folders") == {"Assets": ["audio", "text"]}
    assert file_folders(db, settings).kinds_of("assets/Ton") == {"audio", "text"}
    assert db.get_setting("ui.library_folders") == ["Shots"]


def test_both_spellings_of_an_umlaut_are_one_folder(client, settings):
    composed, decomposed = "Töne", "To\u0308ne"  # macOS writes an umlaut as two characters
    (create_project(settings, "A") / composed).mkdir()
    (create_project(settings, "B") / decomposed).mkdir()
    db = client.app.state.db
    names = [composed, decomposed, composed.upper()]
    data = {"order": [composed, decomposed, "Shots"], "folders": [decomposed, composed], "kinds": f"{composed}/audio"}
    client.post("/settings/folder-order", data=data)
    assert db.get_setting("ui.folder_order") == [composed, "Shots"]
    assert db.get_setting("ui.library_folders") == [decomposed]
    order = folder_order(db, settings)
    assert {order.same(name) for name in names} == {order.same(composed)}
    assert all(order.key(name) < order.key("Shots") for name in names)
    [row] = [row for row in folder_rows(db, settings) if order.same(row.name) == order.same(composed)]
    assert (row.ticked, row.kinds) == (True, {"audio"})
    client.post("/settings/folder-order", data={"order": [row.name, "Shots"]})
    assert all(file_folders(db, settings).kinds_of(name) is None for name in names)


def test_no_kind_ends_the_storage_folder(client, settings):
    db = client.app.state.db
    db.set_setting("ui.storage_folders", {"Assets": ["audio"], "Gone": ["text"]})
    assert FolderRow("Gone", False, frozenset({"text"})) in folder_rows(db, settings)
    client.post("/settings/folder-order", data={"order": ["Assets", "Gone"]})
    assert db.get_setting("ui.storage_folders") == {}
    assert file_folders(db, settings).kinds_of("Assets") is None
    assert "Gone" not in [row.name for row in folder_rows(db, settings)]


def test_references_and_images_offer_no_storage(client, settings):
    create_project(settings, "Film")
    page = client.post("/settings/folder-order", data={
        "order": ["Referenzen", "Images", "Assets"], "kinds": ["Referenzen/audio", "Images/other", "Assets/other"]}).text
    assert kinds_field(page, "Referenzen") is None and kinds_field(page, "Images") is None
    assert kinds_field(page, "Assets")["other"]
    assert client.app.state.db.get_setting("ui.storage_folders") == {"Assets": ["other"]}


def test_unknown_kinds_and_folders_are_dropped(client):
    client.post("/settings/folder-order", data={
        "order": ["Assets", "Shots", "Inbox", "_x", "a:b"],
        "kinds": ["Assets/film", "Assets/audio", "Assets/audio", "Shots/", "Other/audio", "Inbox/audio", "_x/other",
                  "a:b/other", "Shots/Sub/audio", "audio"]})
    assert client.app.state.db.get_setting("ui.storage_folders") == {"Assets": ["audio"]}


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
