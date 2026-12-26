"""A project the app may not write to, and a share that does not answer: the rest of the app goes on."""

import asyncio
import builtins
import io
import os
import re
import shutil
import threading
from pathlib import Path
from urllib.parse import quote

import pytest
from markupsafe import escape

from visuai_atelier.i18n import Translator
from visuai_atelier.main import create_app
from visuai_atelier.projects import create_project
from visuai_atelier.web import deps, pages

from .conftest import MARKER, addresses, signed_in
from .test_error_pages import PAGE
from .test_generate_web import FakeMcp, form, png_bytes
from .test_jobs import FakeClient

REFUSED = PermissionError(13, "Permission denied")
FORM = {"path": "Images", "name": "a.png", "names": "a.png", "folder_name": "New", "new_name": "b", "ids": "1",
        "paths": "Images/a.png", "seconds": "0"}
FILE = {"files": ("a.png", png_bytes(), "image/png")}


def shown(key: str, **params) -> str:
    return str(escape(Translator().t("en", key, **params)))


@pytest.fixture
def film(clock, settings, png):
    """The project Film with a key for reAPI and the image References/sheet.png; it is the current project."""
    create_project(settings, "Second")
    app = create_app(settings, clock, connections={"reapi": (FakeClient(), FakeMcp())},
                     factories={"reapi": lambda config: (FakeClient(), FakeMcp())})
    with signed_in(app) as client:
        client.post("/projects/Film/select")
        yield client


@pytest.fixture
def read_only(settings, monkeypatch):
    """The share takes no new folder."""
    mkdir = Path.mkdir

    def refuse(self, *args, **kwargs):
        if self.is_relative_to(settings.base_dir) and not self.exists():
            raise REFUSED
        mkdir(self, *args, **kwargs)

    monkeypatch.setattr(Path, "mkdir", refuse)


# --- no write access ----------------------------------------------------------------------------


@pytest.mark.parametrize("target", ["/projects/Second/generate", "/projects/Second/gallery?path=Images"])
def test_a_project_without_write_access_still_opens(film, settings, read_only, caplog, target):
    (settings.base_dir / "Second" / "Inbox").rmdir()
    response = film.post("/projects/Second/select", data={"next": target}, follow_redirects=False)
    location = response.headers["location"]
    assert response.status_code == 303
    assert location == f"{target}{'&' if '?' in target else '?'}folders=Second"
    assert film.app.state.db.get_setting("ui.current_project") == "Second"
    assert "Second" in caplog.text and "Permission denied" in caplog.text
    page = film.get(location)
    note = shown("projects.folders_refused", project="Second")
    assert page.status_code == 200 and note in page.text
    assert note not in film.get(target).text


def test_the_note_on_missing_folders_is_only_for_its_project(film, settings, request):
    create_project(settings, "Çay & Kaffee")
    (settings.base_dir / "Çay & Kaffee" / "Inbox").rmdir()
    request.getfixturevalue("read_only")  # after the project was created
    old = film.post(f"/projects/{quote('Çay & Kaffee')}/select", data={"next": "/projects"}, follow_redirects=False)
    address = old.headers["location"]
    assert address == "/projects?folders=%C3%87ay%20%26%20Kaffee"
    assert shown("projects.folders_refused", project="Çay & Kaffee") in film.get(address).text
    film.post("/projects/Film/select")
    assert 'role="alert"' not in film.get(address).text  # "Back" in the browser after another project was chosen


def test_an_upload_without_a_references_folder_names_the_reason(film, settings, read_only, caplog):
    shutil.rmtree(settings.base_dir / "Film" / "References")
    page = film.post("/projects/Film/references", files=FILE)
    assert page.status_code == 500 and shown("error.file_system") in page.text
    answer = film.post("/projects/Film/references", files=FILE, headers={"accept": "application/json"})
    assert (answer.status_code, answer.json()) == (500, {"error": Translator().t("en", "error.file_system")})
    assert caplog.text.count("Permission denied") == 2


def test_a_project_that_misses_no_folder_opens_without_a_note(film, read_only):
    response = film.post("/projects/Second/select", data={"next": "/projects/Second/inbox"}, follow_redirects=False)
    assert response.headers["location"] == "/projects/Second/inbox"


def test_a_share_that_goes_away_while_a_project_opens_is_named(film, settings, read_only):
    (settings.base_dir / "Second" / "Inbox").rmdir()
    (settings.base_dir / MARKER).unlink()
    response = film.post("/projects/Second/select", headers=PAGE)
    assert response.status_code == 503 and shown("error_page.share") in response.text
    assert film.app.state.db.get_setting("ui.current_project") == "Film"


def test_a_new_project_on_a_read_only_share_names_the_reason(film, settings, read_only, caplog):
    response = film.post("/projects", data={"name": "Third"})
    assert response.status_code == 500
    assert re.search(r'<dialog id="new-project"[^>]* open>', response.text) and 'value="Third"' in response.text
    assert shown("error.file_system") in response.text and "Permission denied" in caplog.text
    assert not (settings.base_dir / "Third").exists()
    assert film.app.state.db.get_setting("ui.current_project") == "Film"


def test_a_test_link_on_a_read_only_share_names_the_reason(film, monkeypatch, caplog):
    def refuse(files):
        raise REFUSED

    monkeypatch.setattr(film.app.state.handover, "publish", refuse)
    response = film.post("/settings/webtemp-test", data={"path": "References/sheet.png"})
    card = re.search(r'<section class="card wide" id="handover-test">.*?</section>', response.text, re.S).group()
    assert response.status_code == 500 and shown("error.file_system") in card
    assert shown("settings.test.error") not in card and "Permission denied" in caplog.text
    assert '<option value="References/sheet.png" selected>' in card


# --- a share that does not answer ---------------------------------------------------------------


def on_event_loop() -> bool:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return False
    return True


@pytest.fixture
def on_loop(film, settings, monkeypatch) -> set[tuple[str, str]]:
    """What touched the share on the event loop, where a hanging share holds up every request."""
    seen: set[tuple[str, str]] = set()

    def watch(module, name: str) -> None:
        real = getattr(module, name)

        def watched(path, *args, **kwargs):
            if on_event_loop() and str(path).startswith(str(settings.base_dir)):
                seen.add((name, str(path)))
            return real(path, *args, **kwargs)

        monkeypatch.setattr(module, name, watched)

    for name in ("stat", "lstat", "scandir", "mkdir", "unlink", "rename", "open"):
        watch(os, name)
    watch(builtins, "open")
    watch(io, "open")
    return seen


def async_addresses(app) -> list[str]:
    found = [path for path in addresses(app, "POST", only_async=True) if "/Film" in path]
    assert {"/projects/Film/gallery/move/undo", "/projects/Film/trash/discard", "/projects/Film/frames",
            "/projects/Film/estimate", "/projects/Film/generate", "/projects/Film/references"} <= set(found)
    return found


def test_the_probe_sees_the_event_loop(film, on_loop, settings):
    async def look() -> None:
        settings.base_dir.is_dir()

    film.portal.call(look)
    assert on_loop == {("stat", str(settings.base_dir))}


def test_projects_are_looked_up_outside_the_event_loop(film, on_loop, settings):
    (settings.base_dir / "Film" / "Shots").mkdir()
    (settings.base_dir / "Film" / "Shots" / "S01.mp4").touch()
    for path in async_addresses(film.app):
        film.post(path)
        film.post(path, data=FORM)
        film.post(path, files=FILE)
        film.post(path, files={"files": ("a.png", b"no image", "image/png")})
    film.post("/projects/Film/generate", data=form(prompt=""))
    film.post("/projects/Film/generate", data=form(service="none"))
    film.post("/projects/Film/frames", data={"path": "Shots/S01.mp4", "use": "start"})
    film.post("/settings/services/reapi", data={"base_url": "no address"})
    film.post("/settings/services/reapi", data={"api_key": "sk-new"})
    film.get("/thumbs/Film/References/sheet.png")
    assert on_loop == set()


def test_uploads_that_the_share_refuses_are_cleared_outside_the_event_loop(film, on_loop, settings, monkeypatch):
    def refuse(*args):
        raise REFUSED

    for module in ("generate", "gallery_actions"):
        monkeypatch.setattr(f"visuai_atelier.web.{module}.place_without_overwrite", refuse)
    for path in ("/projects/Film/references", "/projects/Film/gallery/upload?path=Images"):
        assert film.post(path, files=FILE).status_code == 500
    assert on_loop == set() and list(settings.base_dir.rglob("*.partial")) == []


class Hanging:
    """Stands for a function that waits for the share until release() is called."""

    def __init__(self, real) -> None:
        self.real = real
        self.entered = threading.Event()
        self.released = threading.Event()

    def __call__(self, *args):
        self.entered.set()
        self.released.wait(10)
        return self.real(*args)


def answers_meanwhile(client, monkeypatch, module, name: str, path: str, data: dict) -> bool:
    """Whether /healthz answers while a form sent to `path` waits in the function."""
    with monkeypatch.context() as patch:
        hanging = Hanging(getattr(module, name))
        patch.setattr(module, name, hanging)
        request = threading.Thread(target=client.post, args=(path,), kwargs={"data": data})
        request.start()
        assert hanging.entered.wait(5), f"{path} does not use {name}"
        health: list[int] = []
        probe = threading.Thread(target=lambda: health.append(client.get("/healthz").status_code))
        probe.start()
        probe.join(2)
        answered = health == [200]
        hanging.released.set()
        for thread in (request, probe):
            thread.join(10)
    return answered


@pytest.mark.parametrize("name", ["project_dir", "finish_rename"])
def test_the_app_answers_while_a_request_waits_for_the_share(film, monkeypatch, name):
    for path in async_addresses(film.app):
        assert answers_meanwhile(film, monkeypatch, pages, name, path, FORM), path


@pytest.mark.parametrize("path,data", [
    ("gallery/folder", {"folder_name": "a/b"}),
    ("gallery/upload", {}),
    ("gallery/move", {"target_project": "Film"}),
    ("gallery/move/undo", {}),
    ("gallery/delete", {}),
    ("gallery/rename", {"path": "References", "name": "sheet.png", "new_name": "a/b"}),
    ("inbox/discard", {}),
    ("trash/restore", {}),
    ("trash/discard", {}),
    ("references", {}),
    ("generate", form(prompt="")),
])
def test_the_app_answers_while_a_refusal_waits_for_the_share(film, monkeypatch, path, data):
    """The page of the refusal reads the names of all projects."""
    assert answers_meanwhile(film, monkeypatch, deps, "list_projects", f"/projects/Film/{path}", data)


def test_the_app_answers_while_the_settings_wait_for_the_share(film, monkeypatch):
    for data in ({"base_url": "no address"}, {"api_key": "sk-new"}):
        assert answers_meanwhile(film, monkeypatch, deps, "list_projects", "/settings/services/reapi", data)
