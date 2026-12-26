import re
import shutil
import sqlite3
import threading
import os
from html import escape, unescape
from urllib.parse import quote

import pytest
from PIL import Image

from visuai_atelier import fileops, jobs, project_use
from visuai_atelier.db import Database
from visuai_atelier.errors import UserError
from visuai_atelier.i18n import Translator
from visuai_atelier.inbox import count_inbox
from visuai_atelier.main import create_app
from visuai_atelier.project_rename import PENDING, rename_project
from visuai_atelier.projects import (
    InvalidName,
    NotFound,
    create_project,
    create_subfolder,
    ensure_structure,
    folder_template,
    list_projects,
    list_unusable_folders,
    parse_folder_template,
    resolve_inside,
    validate_name,
)
from visuai_atelier.reference_roles import remember_roles, roles_of
from visuai_atelier.web import gallery_actions, generate, inbox, pages

from .conftest import MARKER, TEST_USER, find_in_any_case, make_settings, signed_in
from .test_generate_web import form, make_job, png_bytes, wait_until, web  # noqa: F401
from .test_inbox import JOB, add_result

STANDARD = ("Inbox", "References", "Images", "_original", "_meta")


@pytest.fixture
def db(settings) -> Database:
    database = Database(settings.data_dir / "atelier.db")
    database.migrate()
    return database


def cards(html: str) -> dict[str, str]:
    """Each project card's HTML by project name."""
    found = re.findall(r'<form method="post" action="/projects/([^"/]+)/select" class="project-card-form">(.*?)</form>',
                       html, re.S)
    assert found, "no project cards"
    return dict(found)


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
    assert not (project / "References").exists()  # only the first upload creates it
    for folder in set(STANDARD) - {"References"}:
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
    assert not (project / "References").exists()  # only the first upload creates it
    for folder in set(STANDARD) - {"References"}:
        assert (project / folder).is_dir()
    assert (project / "Images" / "keep.png").read_bytes() == b"data"


def test_select_unknown_project_404(client):
    assert client.post("/projects/Missing/select").status_code == 404


def test_select_system_folder_404(client, settings):
    (settings.base_dir / "_webtemp").mkdir(exist_ok=True)
    assert client.post("/projects/_webtemp/select").status_code == 404


def test_current_project_persists(client, settings, clock):
    create_project(settings, "Film")
    client.post("/projects/Film/select")
    with signed_in(create_app(settings, clock)) as fresh:
        assert '<span class="chip-value">Film</span>' in fresh.get("/").text


def test_unusable_folders_listed_with_reason(settings):
    for name in ("Film", "CON", "trailing.", "_hidden", ".git", "@eaDir", "#recycle"):
        (settings.base_dir / name).mkdir()
    (settings.base_dir / "file.txt").write_text("x")
    unusable = list_unusable_folders(settings)
    assert [(name, reason.key) for name, reason in unusable] == [("CON", "projects.invalid.reserved"),
                                                                 ("trailing.", "projects.invalid.end")]


def test_projects_page_names_unusable_folders(client, settings):
    (settings.base_dir / "Shot.").mkdir()
    page = client.get("/").text
    assert "Shot." in page


@pytest.mark.parametrize("name,reason", [
    ("CON", "unter Windows reserviert"), ("Shot.", "endet mit einem Punkt oder Leerzeichen"),
    (" Shot", "beginnt mit _ . @ # oder einem Leerzeichen"), ("x" * 65, "länger als 64 Zeichen"),
    ("a:b", "enthält eines der Zeichen < > : \" / \\ | ? * oder ein Steuerzeichen")])
def test_the_reason_of_an_unusable_folder_follows_the_language(client, settings, name, reason):
    (settings.base_dir / name).mkdir()
    client.post("/language", data={"lang": "de"})
    page = client.get("/projects").text
    [section] = re.findall(r"<h2>Ordner, die nicht nutzbar sind</h2>(.*?)</section>", page, re.S)
    [entry] = re.findall(r"<li>(.*?)</li>", section)
    assert unescape(re.sub(r"<[^>]+>", "", entry)) == f"{name} – {reason}"
    client.post("/language", data={"lang": "tr"})
    turkish = unescape(client.get("/projects").text)
    assert reason not in turkish and "reserved on Windows" not in page + turkish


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


def test_duplicate_project_ignores_case(settings):
    create_project(settings, "Film")
    with pytest.raises(FileExistsError):
        create_project(settings, "FILM")


# --- folder template --------------------------------------------------------------------


TEMPLATE = ["Referenzen", "Shots", "Assets", "Images"]


def test_template_defaults(db, settings):
    assert folder_template(db, settings) == TEMPLATE


def test_template_can_be_empty(db, settings):
    db.set_setting("ui.folder_template", [])
    assert folder_template(db, settings) == []


def test_template_follows_the_configured_folders(tmp_path, db):
    settings = make_settings(tmp_path, folder_images="Bilder")
    assert folder_template(db, settings) == ["Referenzen", "Shots", "Assets", "Bilder"]
    db.set_setting("ui.folder_template", ["Images/Shots", "Bilder/shots", "Pictures/Old", "Inbox/x", "References/Props"])
    assert folder_template(db, settings) == ["Bilder/Shots", "Pictures/Old", "Referenzen/Props"]


def test_parse_template_skips_blank_and_duplicate_lines(settings):
    assert parse_folder_template("Images/A\n\nimages/a\nReferences/B\n", settings, "References") == ["Images/A", "References/B"]


def test_parse_template_keeps_the_first_spelling(settings):
    text = " images/Scenes/Intro \nIMAGES/scenes/Chorus/\nreferences/x"
    assert parse_folder_template(text, settings, "References") == ["Images/Scenes/Intro", "Images/Scenes/Chorus", "References/x"]


def test_parse_template_takes_any_top_folder(settings):
    assert parse_folder_template("Assets/Characters\nassets/Props\nAssets", settings, "References") == [
        "Assets/Characters", "Assets/Props", "Assets"]


@pytest.mark.parametrize("line", ["../x", "Images/_geheim", "Inbox/x", "inbox", "_x/y", "Images/a:b"])
def test_parse_template_refuses(settings, line):
    with pytest.raises(UserError) as refused:
        parse_folder_template(line, settings, "References")
    assert refused.value.key == "template.error.line"
    assert refused.value.params == {"line": 1, "path": line}


def test_parse_template_counts_blank_lines(settings):
    with pytest.raises(UserError) as refused:
        parse_folder_template("Images/A\n\nImages/.x\n", settings, "References")
    assert refused.value.params == {"line": 3, "path": "Images/.x"}


def test_create_project_with_folders(settings):
    path = create_project(settings, "Film", ["Images/Scenes/Intro", "References/Characters"])
    assert (path / "Images" / "Scenes" / "Intro").is_dir() and (path / "References" / "Characters").is_dir()


def test_new_project_with_template(client, settings):
    client.post("/projects", data={"name": "With", "template": "1"})
    for rel in TEMPLATE:
        assert (settings.base_dir / "With" / rel).is_dir(), rel
    client.post("/projects", data={"name": "Without"})
    project = settings.base_dir / "Without"
    assert sorted(entry.name for entry in project.iterdir()) == sorted({*STANDARD, "Referenzen"} - {"References"})
    assert not any((project / "Images").iterdir()) and not any((project / "Referenzen").iterdir())


def test_new_project_uses_the_saved_template(client, settings):
    client.app.state.db.set_setting("ui.folder_template", ["Images/Shots"])
    response = client.post("/projects", data={"name": "Film", "template": "1"}, follow_redirects=False)
    assert response.headers["location"] == "/projects/Film/generate"
    assert (settings.base_dir / "Film" / "Images" / "Shots").is_dir()
    assert not (settings.base_dir / "Film" / "Images" / "Startframes").exists()


def test_new_project_dialog(client):
    page = client.get("/projects").text
    dialog = re.search(r'<dialog id="new-project".*?</dialog>', page, re.S).group(0)
    assert 'action="/projects"' in dialog and 'name="name"' in dialog
    assert re.search(r'<input type="checkbox" name="template" value="1" checked', dialog)
    for rel in TEMPLATE:
        assert f"<li>{rel}</li>" in dialog
    assert " open" not in dialog.split(">")[0]
    assert 'href="#new"' in page  # the main button and the empty state
    assert "/folders" not in page  # "New folder" is in the gallery


def test_refused_name_opens_the_dialog_again(client):
    response = client.post("/projects", data={"name": "a:b"})
    assert response.status_code == 400
    dialog = re.search(r'<dialog id="new-project".*?</dialog>', response.text, re.S).group(0)
    assert re.match(r'<dialog id="new-project"[^>]* open', dialog)
    assert "This name is not allowed." in dialog and 'value="a:b"' in dialog
    assert 'name="template" value="1" checked' not in dialog


# --- project cards ----------------------------------------------------------------------


def add_image(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (4, 4)).save(path, format="PNG")


def test_project_cards(client, settings):
    film = create_project(settings, "Film")
    create_project(settings, "Empty")
    add_image(film / "Images" / "a.png")
    add_image(film / "References" / "b.png")
    client.post("/projects/Film/select")
    found = cards(client.get("/projects").text)
    assert list(found) == ["Empty", "Film"]
    assert 'class="badge"' in found["Film"] and 'class="badge"' not in found["Empty"]
    assert "2 files · 0 in inbox" in found["Film"]
    assert len(re.findall(r'<img src="/thumbs/Film/', found["Film"])) == 2
    assert 'class="project-mosaic is-2"' in found["Film"]
    assert 'class="project-mosaic is-0"' in found["Empty"] and "logo.svg" in found["Empty"]
    assert "No activity yet" in found["Empty"]


def test_project_card_shows_one_image_in_the_singular(client, settings):
    add_image(create_project(settings, "Film") / "Images" / "a.png")
    assert "1 file · 0 in inbox" in cards(client.get("/projects").text)["Film"]


def test_card_selects_and_opens_generate(client, settings):
    create_project(settings, "A")
    card = cards(client.get("/projects").text)["A"]
    assert '<input type="hidden" name="next" value="/projects/A/generate">' in card
    assert re.search(r'<button type="submit" class="project-card', card)
    response = client.post("/projects/A/select", data={"next": "/projects/A/generate"}, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/projects/A/generate"
    assert client.app.state.db.get_setting("ui.current_project") == "A"


def test_card_of_a_name_with_space(client, settings):
    create_project(settings, "Mein Film")
    card = cards(client.get("/projects").text)["Mein%20Film"]
    assert 'value="/projects/Mein%20Film/generate"' in card


@pytest.mark.parametrize("next_url", ["//evil.example", "https://evil.example/", "/\\evil.example", ""])
def test_select_ignores_foreign_next(client, settings, next_url):
    create_project(settings, "Film")
    response = client.post("/projects/Film/select", data={"next": next_url},
                           headers={"referer": "http://testserver/projects/Film/gallery?path=Images"},
                           follow_redirects=False)
    assert response.headers["location"] == "/projects/Film/gallery?path=Images"
    response = client.post("/projects/Film/select", data={"next": next_url}, follow_redirects=False)
    assert response.headers["location"] == "/"


def test_projects_page_without_projects_shows_the_empty_state(client):
    page = client.get("/projects").text
    assert 'class="empty"' in page and "No projects yet." in page
    assert "project-card" not in page


def test_dialog_without_a_template_has_no_box(client):
    client.app.state.db.set_setting("ui.folder_template", [])
    dialog = re.search(r'<dialog id="new-project".*?</dialog>', client.get("/projects").text, re.S).group(0)
    assert 'name="template"' not in dialog and "template-list" not in dialog


def test_template_line_that_no_longer_fits_is_neither_shown_nor_created(client, settings):
    client.app.state.db.set_setting("ui.folder_template", ["Inbox/Old", "References/Props"])
    dialog = re.search(r'<dialog id="new-project".*?</dialog>', client.get("/projects").text, re.S).group(0)
    assert re.findall(r"<li>(.*?)</li>", dialog) == ["Referenzen/Props"]
    client.post("/projects", data={"name": "Film", "template": "1"})
    project = settings.base_dir / "Film"
    assert (project / "Referenzen" / "Props").is_dir()
    assert not (project / "Inbox" / "Old").exists()


def test_new_project_uses_the_configured_folders(tmp_path, clock):
    settings = make_settings(tmp_path, folder_images="Bilder")
    with signed_in(create_app(settings, clock)) as client:
        dialog = re.search(r'<dialog id="new-project".*?</dialog>', client.get("/projects").text, re.S).group(0)
        assert "<li>Bilder</li>" in dialog and "Images" not in dialog
        client.post("/projects", data={"name": "Film", "template": "1"})
    project = settings.base_dir / "Film"
    assert (project / "Bilder").is_dir()
    assert not (project / "Images").exists()


# --- rename a project -------------------------------------------------------------------


def rename(client, old: str, new: str):
    return client.post(f"/projects/{quote(old)}/rename", data={"new_name": new}, follow_redirects=False)


def location(client, url: str, method: str = "GET", **kwargs) -> tuple[int, str]:
    response = client.request(method, url, follow_redirects=False, **kwargs)
    return response.status_code, response.headers.get("location", "")


def test_rename_from_the_card(web):
    add_result(web.app.state.db, web.project)
    page = web.client.get("/projects").text
    assert 'data-action="/projects/Film/rename"' in cards(page)["Film"] and 'title="Rename project"' in page
    assert re.search(r'<dialog id="rename-project"[^>]*>', page).group(0).endswith('title">')  # closed
    response = rename(web.client, "Film", " Für #2 100% ")
    assert response.status_code == 303
    page = web.client.get(response.headers["location"]).text
    assert list(cards(page)) == [quote("Für #2 100%")] and "Renamed to Für #2 100%." in page
    assert "1 file · 1 in inbox" in cards(page)[quote("Für #2 100%")]
    assert JOB in web.client.get(f"/projects/{quote('Für #2 100%')}/jobs").text
    assert "Renamed to" not in web.client.get("/projects?renamed=Film").text
    assert rename(web.client, "Für #2 100%", "Für #2 100%").headers["location"] == "/projects"


REFUSALS = {
    "invalid": ("a:b", 400, "projects.error.invalid_name"),
    "taken": ("second", 409, "projects.error.exists"),
    "running": ("Kino", 409, "projects.error.running"),
    "refused": ("Kino", 500, "projects.error.rename_refused"),
    "waiting": ("Kino", 503, "projects.error.rename_later"),
    "locked": ("Kino", 503, "projects.error.rename_later"),
}


@pytest.mark.parametrize("reason", REFUSALS)
def test_a_refused_rename_opens_the_dialog_again(web, monkeypatch, reason):
    new, status, key = REFUSALS[reason]
    create_project(web.settings, "Second")
    if reason == "running":
        make_job(web)
    elif reason == "refused":
        def refuse(*args):
            raise PermissionError(13, "Permission denied")

        monkeypatch.setattr(os, "rename", refuse)
    elif reason == "waiting":
        monkeypatch.setattr(project_use, "WAIT_SECONDS", 0.05)
    elif reason == "locked":
        def locked(*args):
            raise sqlite3.OperationalError("database is locked")

        monkeypatch.setattr("visuai_atelier.project_rename._rename_rows", locked)
    if reason == "waiting":
        with project_use.project_in_use():
            response = rename(web.client, "Film", new)
    else:
        response = rename(web.client, "Film", new)
    dialog = re.search(r'<dialog id="rename-project".*?</dialog>', response.text, re.S).group(0)
    assert response.status_code == status and re.match(r'<dialog id="rename-project"[^>]* open>', dialog)
    assert escape(Translator().t("en", key)) in dialog and f'value="{new}"' in dialog
    assert 'action="/projects/Film/rename"' in dialog and 'aria-invalid="true"' in dialog
    assert not re.search(r'<dialog id="new-project"[^>]* open', response.text)
    assert re.search(r'<a href="/projects" aria-current="page">', response.text)
    assert list_projects(web.settings) == ["Film", "Second"] and list(cards(response.text)) == ["Film", "Second"]


@pytest.mark.parametrize("lang", ["en", "de", "tr"])
def test_a_rename_that_waited_too_long_blames_neither_files_nor_rights(lang):
    text = Translator().t(lang, "projects.error.rename_later")
    assert not re.search("open|permission|geöffnet|rechte|açık|izn", text, re.I)


def test_a_second_click_on_save_name_ends_like_the_first(web):
    """Both requests come before the rename; the second one waits and then finds the project renamed."""
    answers = []

    def click():
        answers.append(rename(web.client, "Film", "Kino"))

    clicks = [threading.Thread(target=click) for _ in range(2)]
    with web.app.state.service_lock:
        for one in clicks:
            one.start()
            one.join(0.3)
        assert answers == []
    for one in clicks:
        one.join(10)
    assert [(answer.status_code, answer.headers["location"]) for answer in answers] == [
        (303, "/projects?renamed=Kino")] * 2
    assert rename(web.client, "Film", " Kino ").headers["location"] == "/projects?renamed=Kino"
    assert rename(web.client, "Film", "Drama").headers["location"] == "/projects/Kino/rename"
    assert list_projects(web.settings) == ["Kino"]


def test_no_job_starts_during_a_rename(web, monkeypatch):
    lock, held = web.app.state.service_lock, []
    monkeypatch.setattr(pages, "rename_project", lambda *args: held.append(lock._is_owned()))
    assert rename(web.client, "Film", "Kino").status_code == 303 and held == [True]


def test_a_missing_share_is_named_and_not_the_rename(web, monkeypatch):
    def unplug(*args):
        (web.settings.base_dir / MARKER).unlink()
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(os, "rename", unplug)
    assert rename(web.client, "Film", "Kino").status_code == 503
    assert web.app.state.db.get_setting(PENDING) is not None  # ended when the share is back


def test_the_renamed_project_stays_selected(client, settings):
    for name in ("Film", "Second"):
        create_project(settings, name)
    client.post("/projects/Film/select")
    rename(client, "Second", "Third")
    assert client.app.state.db.get_setting("ui.current_project") == "Film"
    rename(client, "Film", "Kino")
    assert location(client, "/") == (303, "/projects/Kino/generate")
    assert 'class="badge"' in cards(client.get("/projects").text)["Kino"]


def test_the_cards_of_both_names_are_counted_anew(client, settings):
    kino = create_project(settings, "Kino")
    for number in range(3):
        add_image(kino / "Images" / f"{number}.png")
    create_project(settings, "Film")
    client.get("/projects")  # both counts are kept for a minute
    shutil.rmtree(kino)
    rename(client, "Film", "Kino")
    add_image(create_project(settings, "Film") / "Images" / "a.png")
    found = cards(client.get("/projects").text)
    assert "0 files" in found["Kino"] and "1 file " in found["Film"]


def test_old_addresses_lead_to_the_new_name(client, settings):
    add_image(create_project(settings, "Grün & Co") / "Images" / "Bär #1.png")
    old, new = quote("Grün & Co"), quote("Kinö #1")
    rename(client, "Grün & Co", "Kino")
    rename(client, "Kino", "Kinö #1")
    for rest in ("gallery?path=Images&q=B%C3%A4r%26", "generate", "library?view=all"):
        assert location(client, f"/projects/{old}/{rest}") == (307, f"/projects/{new}/{rest}")
        assert client.get(f"/projects/{old}/{rest}").status_code == 200
    for place in ("files", "thumbs"):
        url = f"/{place}/{old}/Images/B%C3%A4r%20%231.png?x=1"
        assert location(client, url) == (307, url.replace(old, new))
        assert client.get(url).content == client.get(url.replace(old, new)).content
    assert location(client, "/projects/Kino/inbox") == (307, f"/projects/{new}/inbox")
    data = {"next": f"/projects/{old}/gallery"}
    assert location(client, f"/projects/{old}/select", "POST", data=data) == (307, f"/projects/{new}/select")
    client.app.state.db.set_setting("ui.current_project", "")
    assert client.post(f"/projects/{old}/select", data=data).url.path == "/projects/Kinö #1/gallery"
    assert client.app.state.db.get_setting("ui.current_project") == "Kinö #1"


def test_a_form_of_the_old_name_does_its_work_once(web):
    rename(web.client, "Film", "Kino")
    response = web.client.post("/projects/Film/gallery/rename",
                               data={"path": "References", "name": "sheet.png", "new_name": "harbour"})
    assert response.status_code == 200 and "Renamed to harbour.png." in response.text
    assert web.client.post("/projects/Film/references", files={"files": ("a.png", png_bytes(), "image/png")},
                           headers={"accept": "application/json"}).json() == {"paths": ["References/a.png"]}
    folder = web.settings.base_dir / "Kino" / "References"
    assert sorted(file.name for file in folder.iterdir()) == ["a.png", "harbour.png"]
    assert rename(web.client, "Film", "Drama").status_code == 307


def test_the_old_name_is_followed_on_a_share_without_letter_case(web, monkeypatch):
    """There the folder is found under the old spelling too, but no row."""
    rename(web.client, "Film", "FILM")
    find_in_any_case(monkeypatch, pages, gallery_actions, fileops)
    assert location(web.client, "/projects/Film/jobs") == (307, "/projects/FILM/jobs")
    assert web.client.get("/gallery/targets?target_project=Film").status_code == 404


@pytest.mark.parametrize("new", ["Kino", "FILM"])
def test_a_move_within_a_renamed_project_goes_on_in_an_old_tab(web, monkeypatch, new):
    remember_roles(web.app.state.db, "Film", {"References/sheet.png": "red boat"}, ())
    rename(web.client, "Film", new)
    find_in_any_case(monkeypatch, pages, gallery_actions, fileops)
    folder = web.settings.base_dir / new
    move = {"path": "References", "names": "sheet.png", "target_project": "Film", "target_path": "Images"}
    done = web.client.post("/projects/Film/gallery/move", data=move)
    assert done.status_code == 200 and done.url.params["to_project"] == new
    assert (folder / "Images" / "sheet.png").is_file()
    assert roles_of(web.app.state.db, new) == {"Images/sheet.png": "red boat"}
    mark = gallery_actions.file_mark(folder / "Images" / "sheet.png")
    back = {"moved": ["References/", f"{mark}sheet.png"], "from_project": "Film", "from_path": "Images"}
    assert web.client.post("/projects/Film/gallery/move/undo", data=back).status_code == 200
    assert (folder / "References" / "sheet.png").is_file()
    assert roles_of(web.app.state.db, new) == {"References/sheet.png": "red boat"}


def test_the_old_name_used_again_opens_the_new_project(client, settings):
    create_project(settings, "Film")
    rename(client, "Film", "Kino")
    assert client.post("/projects", data={"name": "Film"}).url.path == "/projects/Film/generate"
    assert location(client, "/projects/Film/gallery") == (200, "")
    shutil.rmtree(settings.base_dir / "Film")
    assert location(client, "/projects/Film/gallery") == (404, "")


def test_unknown_projects_stay_404(web):
    rename(web.client, "Film", "Kino")
    for url in ("/projects/Nope/gallery", "/files/Nope/a.png", "/thumbs/Nope/a.png", "/projects/_meta/gallery"):
        assert location(web.client, url) == (404, "")
    assert location(web.client, "/gallery/targets?target_project=Film") == (404, "")
    move = {"path": "References", "names": "sheet.png", "target_project": "Nope", "target_path": "Images"}
    assert location(web.client, "/projects/Kino/gallery/move", "POST", data=move) == (404, "")
    assert (web.settings.base_dir / "Kino" / "References" / "sheet.png").is_file()
    assert rename(web.client, "Nope", "Other").status_code == 404


def test_after_the_last_project_was_deleted_no_share_is_missing(web):
    rename(web.client, "Film", "Kino")
    shutil.rmtree(web.settings.base_dir / "Kino")
    for url in ("/projects/Film/gallery", "/projects/Kino/gallery", "/projects/Film/drafts/image"):
        assert location(web.client, url)[0] == (200 if "drafts" in url else 404)
    assert web.client.get("/jobs/state?project=Film").json()["inbox"] == 0


def test_the_inbox_count_of_an_open_page_goes_on(web):
    add_result(web.app.state.db, web.project)
    rename(web.client, "Film", "Kino")
    assert [web.client.get(f"/jobs/state?project={name}").json()["inbox"] for name in ("Film", "Kino", "Nope", "")] == [
        1, 1, 0, 0]


def overtake(web, monkeypatch, module, name: str, number: int = 1, new: str = "Kino") -> None:
    """The project Film gets the name `new` just before the function `name` is called for the n-th time."""
    real, calls = getattr(module, name), []

    def overtaken(*args):
        calls.append(args)
        if len(calls) == number:
            rename_project(web.settings, web.app.state.db, "Film", new)
        return real(*args)

    monkeypatch.setattr(module, name, overtaken)


THREE = [("files", (f"{number}.png", png_bytes(), "image/png")) for number in range(3)]


def kino_images(web, folder: str) -> list[str]:
    assert list_projects(web.settings) == ["Kino"]
    return sorted(file.name for file in (web.settings.base_dir / "Kino" / folder).iterdir() if file.suffix == ".png")


@pytest.mark.parametrize("step,number,status,placed", [
    ("stage_uploads", 1, 200, ["0.png", "1.png", "2.png"]),
    ("place_without_overwrite", 1, 200, ["0.png", "1.png", "2.png"]),
    ("place_without_overwrite", 3, 500, ["0.png", "1.png"])])
def test_an_upload_overtaken_by_a_rename_places_no_file_twice(web, monkeypatch, step, number, status, placed):
    overtake(web, monkeypatch, gallery_actions, step, number)
    response = web.client.post("/projects/Film/gallery/upload?path=Images", files=THREE)
    assert response.status_code == status and kino_images(web, "Images") == placed
    assert 'src="/thumbs/Kino/Images/0.png' in response.text
    assert (escape(Translator().t("en", "error.upload_partly", count=2, total=3)) in response.text) == (status == 500)


@pytest.mark.parametrize("step,number,status,placed", [
    ("stage_uploads", 1, 201, 3), ("place_without_overwrite", 1, 201, 3), ("place_without_overwrite", 3, 500, 2)])
def test_references_overtaken_by_a_rename_are_placed_once(web, monkeypatch, step, number, status, placed):
    overtake(web, monkeypatch, generate, step, number)
    response = web.client.post("/projects/Film/references", files=THREE, headers={"accept": "application/json"})
    names = [f"{number}.png" for number in range(placed)]
    assert response.status_code == status and response.json()["paths"] == [f"References/{name}" for name in names]
    assert kino_images(web, "References") == [*names, "sheet.png"]


@pytest.mark.parametrize("new", ["Kino", "FILM"])
def test_a_job_overtaken_by_a_rename_starts_once_under_the_new_name(web, monkeypatch, new):
    """On a share without letter case, the old name still finds the folder if only the case has changed."""
    find_in_any_case(monkeypatch, pages, generate, jobs, fileops)
    overtake(web, monkeypatch, generate, "create_job_with_key", new=new)
    response = web.client.post("/projects/Film/generate", data=form(), headers={"hx-request": "true"})
    assert response.status_code == 204
    wait_until(lambda: not web.app.state.jobs.running_ids())
    with web.app.state.db.connect() as conn:
        assert [tuple(row) for row in conn.execute("SELECT project, status FROM jobs")] == [(new, "completed")]
    assert len(web.reapi.submits) == 1 and count_inbox(web.app.state.db, new) == 1


@pytest.mark.parametrize("step,url,data", [
    ("delete_selection", "/projects/Film/gallery/delete", {"path": "References", "names": "sheet.png"}),
    ("delete_images", "/projects/Film/images/delete", {"path": "References/sheet.png"}),
    ("rename_image", "/projects/Film/gallery/rename", {"path": "References", "name": "sheet.png", "new_name": "x"}),
    ("move_selection", "/projects/Film/gallery/move",
     {"path": "References", "names": "sheet.png", "target_project": "Film", "target_path": "Images"}),
    ("move_selection", "/projects/Other/gallery/move",
     {"path": "Images", "names": "b.png", "target_project": "Film", "target_path": "Images"})])
def test_a_change_overtaken_by_a_rename_is_done_once_under_the_new_name(web, monkeypatch, step, url, data):
    add_image(create_project(web.settings, "Other") / "Images" / "b.png")
    remember_roles(web.app.state.db, "Film", {"References/sheet.png": "red boat"}, ())
    find_in_any_case(monkeypatch, pages, gallery_actions, fileops)
    overtake(web, monkeypatch, gallery_actions, step, new="FILM")
    assert web.client.post(url, data=data).status_code == 200
    with web.app.state.db.connect() as conn:
        named = {row[0] for table in ("trash", "reference_roles", "moved_files")
                 for row in conn.execute(f"SELECT project FROM {table}")}
    assert named == {"FILM"} or named == {"FILM", "Other"} and "Other" in url
    left = {file.name for file in (web.settings.base_dir / "FILM" / "References").iterdir()}
    assert left == ({"sheet.png"} if "Other" in url else {"x.png"} if step == "rename_image" else set())


@pytest.mark.parametrize("step,data,status,key", [
    ("save_result", {"target": "Inbox", "filename": "x"}, 400, "inbox.error.folder"),
    ("save_result", {"target": "References", "filename": "sheet"}, 409, "inbox.error.exists"),
    ("save_result", {"target": "Images", "filename": "x"}, 400, "inbox.error.gone"),
    ("discard_result", {}, 400, "inbox.error.gone")])
def test_a_refusal_overtaken_by_a_rename_is_shown_in_the_inbox(web, monkeypatch, step, data, status, key):
    """Without JavaScript the address names the result only."""
    result = add_result(web.app.state.db, web.project)
    if key == "inbox.error.gone":
        web.client.post(f"/results/{result}/discard")
    overtake(web, monkeypatch, inbox, step)
    response = web.client.post(f"/results/{result}/{step.partition('_')[0]}", data=data)
    assert response.status_code == status and escape(Translator().t("en", key)) in response.text
    assert 'data-suggest="/projects/Kino/suggest"' in response.text


@pytest.mark.parametrize("step", ["save_result", "discard_result"])
def test_an_error_of_the_share_after_a_rename_is_shown_in_the_inbox(web, monkeypatch, step):
    result = add_result(web.app.state.db, web.project)

    def refuse(*args):
        rename_project(web.settings, web.app.state.db, "Film", "Kino")
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(inbox, step, refuse)
    response = web.client.post(f"/results/{result}/{step.partition('_')[0]}",
                               data={"target": "Images", "filename": "x"})
    assert response.status_code == 500 and 'data-suggest="/projects/Kino/suggest"' in response.text


def test_discarded_results_of_a_project_renamed_meanwhile(web, monkeypatch):
    """No further rename comes between two results."""
    for number in (1, 2):
        add_result(web.app.state.db, web.project, number)
    discard, held = inbox.discard_result, []

    def watched(*args):
        held.append(project_use._running)
        return discard(*args)

    monkeypatch.setattr(inbox, "discard_result", watched)
    overtake(web, monkeypatch, inbox, "_discard_several")
    done = web.client.post("/projects/Film/inbox/discard", data={"ids": ["r1", "r2"]})
    assert done.status_code == 200 and done.url.path == "/projects/Kino/inbox"
    assert count_inbox(web.app.state.db, "Kino") == 0 and held == [1, 1]


@pytest.fixture
def cut_off(web):
    """The app ended after the folder had its new name Kino and before the rows had it."""
    user = web.app.state.users.find_user(TEST_USER).id
    web.app.state.drafts.save(user, "Film", "image", 0, "pc", {"pc": 1}, {"prompt": "Night."})
    web.app.state.db.set_setting(PENDING, ["Film", "Kino", "Kino-12345678"])
    web.project.rename(web.settings.base_dir / "Kino")
    return lambda name: web.app.state.drafts.get(user, name, "image")


@pytest.mark.parametrize("method,url,data", [
    ("GET", "/", None), ("GET", "/projects", None), ("GET", "/projects/Kino/generate", None),
    ("GET", "/files/Kino/References/sheet.png", None), ("POST", "/projects", {"name": "Film"}),
    ("POST", "/projects/Kino/select", {}), ("POST", "/projects/Kino/estimate", {}),
    ("POST", "/projects/Kino/rename", {"new_name": "Drama"})])
def test_a_rename_cut_off_is_finished_first(web, cut_off, method, url, data):
    assert web.client.request(method, url, data=data, follow_redirects=False).status_code in (200, 303)
    assert web.app.state.db.get_setting(PENDING) is None
    assert cut_off("Drama" if "rename" in url else "Kino").content == {"prompt": "Night."}


def test_a_project_is_created_and_chosen_before_or_after_a_rename(web, monkeypatch):
    """Else the rename could take the folder of the new project, or a folder come back under the old name."""
    held = []

    def watch(name: str) -> None:
        real = getattr(pages, name)

        def watched(*args):
            held.append(project_use._running)
            return real(*args)

        monkeypatch.setattr(pages, name, watched)

    watch("create_project")
    watch("ensure_structure")
    web.client.post("/projects", data={"name": "Second"})
    web.client.post("/projects/Film/select")
    assert held == [1, 1]
