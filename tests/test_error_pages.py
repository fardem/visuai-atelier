"""Pages for errors: missing share, unknown address, error of the app. Scripts keep JSON."""

import inspect
import shutil

import pytest
from markupsafe import escape

from visuai_atelier.i18n import Translator
from visuai_atelier.inbox import get_result
from visuai_atelier.main import create_app
from visuai_atelier.projects import create_project
from visuai_atelier.web import error_pages
from visuai_atelier.web.auth import COOKIE_NAME

from .conftest import TEST_PASSWORD, TEST_USER, addresses, make_settings, signed_in
from .test_inbox import add_result

PAGE = {"Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}
TO_PROJECTS = '<a class="btn btn-primary" href="/projects">'


def shown(key: str) -> str:
    return str(escape(Translator().t("en", key)))


def take_away(folder):
    """The folder as after the share was disconnected."""
    folder.rename(folder.with_name("elsewhere"))


@pytest.fixture
def film(client, settings):
    create_project(settings, "Film")
    client.post("/projects/Film/select")
    return client


@pytest.mark.parametrize("path", ["/", "/projects", "/settings", "/projects/Film/gallery", "/jobs/none",
                                  "/projects/Film/gallery?q=a%26b", "/projects/F%C3%BCr%20%23%202/inbox"])
def test_a_missing_share_has_its_own_page(film, settings, caplog, path):
    take_away(settings.base_dir)
    response = film.get(path, headers=PAGE)
    assert response.status_code == 503 and response.headers["content-type"].startswith("text/html")
    assert shown("error_page.share") in response.text
    assert f'href="{path}">{shown("error_page.reload")}</a>' in response.text
    assert [record.exc_info for record in caplog.records if str(settings.base_dir) in record.getMessage()] == [None]


def test_reload_after_a_form_leads_to_the_projects(film, settings):
    take_away(settings.base_dir)
    response = film.post("/projects/Film/select", headers=PAGE)
    assert response.status_code == 503 and f'href="/projects">{shown("error_page.reload")}</a>' in response.text


@pytest.mark.parametrize("place", ["files", "thumbs"])
def test_a_file_on_a_missing_share_is_not_reported_as_deleted(film, settings, place):
    assert film.get(f"/{place}/Film/References/a.png").status_code == 404
    take_away(settings.base_dir)
    response = film.get(f"/{place}/Film/References/a.png")
    assert response.status_code == 503 and response.json() == {"error": Translator().t("en", "error_page.share")}


@pytest.mark.parametrize("action", ["save", "discard"])
def test_an_inbox_image_on_a_missing_share_is_not_reported_as_unknown(film, settings, action):
    result = add_result(film.app.state.db, settings.base_dir / "Film")
    data = {"target": "Images", "filename": "F1"}
    assert film.post(f"/results/none/{action}", data=data).status_code == 404
    take_away(settings.base_dir)
    settings.base_dir.mkdir()
    for headers in ({"HX-Request": "true"}, {"Accept": "application/json"}):
        response = film.post(f"/results/{result}/{action}", data=data, headers=headers)
        assert response.status_code == 503 and response.json() == {"error": Translator().t("en", "error_page.share")}
    page = film.post(f"/results/{result}/{action}", data=data, headers=PAGE)
    assert page.status_code == 503 and shown("error_page.share") in page.text
    assert get_result(film.app.state.db, result)["status"] == "inbox"


def test_an_empty_mount_point_counts_as_a_missing_share(film, settings):
    shutil.rmtree(settings.base_dir)
    settings.base_dir.mkdir()
    response = film.get("/projects", headers=PAGE)
    assert response.status_code == 503 and shown("error_page.share") in response.text
    assert shown("projects.empty") not in response.text


def test_an_empty_mount_point_takes_no_new_project(film, settings):
    """The form can come from a page that was opened before the share went away."""
    shutil.rmtree(settings.base_dir)
    settings.base_dir.mkdir()
    response = film.post("/projects", data={"name": "Second", "template": "1"}, headers=PAGE, follow_redirects=False)
    assert response.status_code == 503 and shown("error_page.share") in response.text
    assert list(settings.base_dir.iterdir()) == []
    assert film.app.state.db.get_setting("ui.current_project") == "Film"


def test_an_empty_base_folder_without_a_marker_name_is_fine(tmp_path, clock):
    with signed_in(create_app(make_settings(tmp_path, _keep_marker=False, base_dir_marker=""), clock)) as client:
        response = client.get("/projects", headers=PAGE)
    assert response.status_code == 200 and shown("projects.empty") in response.text


def test_sign_in_works_without_the_share(anon, settings):
    take_away(settings.base_dir)
    assert anon.get("/login", headers=PAGE).status_code == 200
    form = {"username": TEST_USER, "password": TEST_PASSWORD}
    assert anon.post("/login", data=form, headers=PAGE, follow_redirects=False).status_code == 303


@pytest.mark.parametrize("path,status", [("/projects/None/gallery", 404), ("/jobs/none", 404), ("/nowhere", 404),
                                         ("/projects/Film/gallery/folder", 405)])
def test_unknown_pages_answer_with_a_page(film, path, status):
    response = film.get(path, headers=PAGE)
    assert response.status_code == status and response.headers["content-type"].startswith("text/html")
    assert shown("error_page.not_found") in response.text and TO_PROJECTS in response.text
    assert ("allow" in response.headers) == (status == 405)


@pytest.mark.parametrize("headers", [{"Accept": "*/*"}, {"Accept": "application/json"}, PAGE | {"HX-Request": "true"}])
def test_scripts_still_get_json(film, settings, headers):
    for path, status in (("/projects/None/gallery", 404), ("/jobs/none", 404), ("/nowhere", 404),
                         ("/projects/Film/gallery/folder", 405)):
        response = film.get(path, headers=headers)
        assert response.status_code == status and response.json().keys() == {"detail"}
    take_away(settings.base_dir)
    response = film.get("/projects/Film/gallery", headers=headers)
    assert response.status_code == 503 and response.json() == {"error": Translator().t("en", "error_page.share")}


def test_a_visitor_without_a_session_sees_no_projects(anon, settings):
    create_project(settings, "Film")
    response = anon.get("/static/none.css", headers=PAGE)
    assert response.status_code == 404 and response.json().keys() == {"detail"} and "Film" not in response.text


@pytest.mark.parametrize("error", [RuntimeError("broken"), PermissionError(13, "Permission denied")])
def test_an_error_of_the_app_has_a_page(settings, clock, caplog, error):
    app = create_app(settings, clock)

    @app.get("/broken")
    def broken():
        raise error

    with signed_in(app, raise_server_exceptions=False) as client:
        page, script = client.get("/broken", headers=PAGE), client.get("/broken")
    assert page.status_code == script.status_code == 500
    assert page.headers["content-type"].startswith("text/html") and page.headers["x-frame-options"] == "DENY"
    assert shown("error_page.server") in page.text and TO_PROJECTS in page.text
    assert script.json() == {"error": Translator().t("en", "error_page.server")}
    if isinstance(error, OSError):  # uvicorn writes the traceback of the others
        assert "GET /broken" in caplog.text and "Permission denied" in caplog.text and "Traceback" in caplog.text


def test_an_error_of_the_error_page_ends_as_text(settings, clock, monkeypatch):
    app = create_app(settings, clock)

    @app.get("/broken")
    def broken():
        raise RuntimeError("broken")

    def no_page(*args, **kwargs):
        raise RuntimeError("no page either")

    with signed_in(app, raise_server_exceptions=False) as client:
        monkeypatch.setattr(error_pages, "render", no_page)
        response = client.get("/broken", headers=PAGE)
    assert (response.status_code, response.text) == (500, "Internal Server Error")
    assert response.headers["x-frame-options"] == "DENY"


@pytest.mark.parametrize("content_type", ["application/json", "application/x-www-form-urlencoded",
                                          "multipart/form-data; boundary=x"])
def test_a_visitor_who_leaves_while_sending_is_no_error(film, caplog, content_type):
    """The server writes a traceback for every exception that leaves the app."""
    headers = {"Host": "testserver", "Cookie": f"{COOKIE_NAME}={film.cookies[COOKIE_NAME]}",
               "Content-Type": content_type, "Content-Length": "1000"}

    async def send_and_leave(path: str) -> None:
        messages = iter([{"type": "http.request", "body": b"--x\r\n", "more_body": True}])

        async def receive() -> dict:
            return next(messages, {"type": "http.disconnect"})

        async def send(message: dict) -> None:
            pass

        await film.app({"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST",
                        "scheme": "http", "path": path, "raw_path": path.encode(), "root_path": "", "query_string": b"",
                        "headers": [(name.lower().encode(), value.encode()) for name, value in headers.items()],
                        "client": ("testclient", 1), "server": ("testserver", 80)}, receive, send)

    paths = [path for path in addresses(film.app, "POST") if path.startswith("/projects/Film/")]
    assert {"/projects/Film/drafts/image", "/projects/Film/presets", "/projects/Film/gallery/upload"} <= set(paths)
    for path in paths:
        film.portal.call(send_and_leave, path)
    assert [record.getMessage() for record in caplog.records if record.exc_info] == []


def test_healthz_does_not_wait_for_a_thread(client):
    [route] = [route for route in client.app.routes if getattr(route, "path", "") == "/healthz"]
    assert inspect.iscoroutinefunction(route.endpoint)
