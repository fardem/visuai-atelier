import io
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from visuail_atelier.main import create_app
from visuail_atelier.projects import create_project

from .conftest import make_settings


def png_bytes(color="red") -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (16, 16), color).save(buffer, format="PNG")
    return buffer.getvalue()


def listing(folder):
    return sorted(entry.name for entry in folder.iterdir())


@pytest.fixture
def web(tmp_path, clock):
    settings = make_settings(tmp_path, upload_max_mb=1)
    project = create_project(settings, "Film")
    other = create_project(settings, "Other")
    app = create_app(settings, clock)
    with TestClient(app) as client:
        client.post("/projects/Film/select")
        yield SimpleNamespace(client=client, settings=settings, project=project, other=other)


def german(web):
    web.client.post("/language", data={"lang": "de"})


# --- page -------------------------------------------------------------------------------


def test_gallery_shows_actions_in_references_but_not_in_inbox(web):
    page = web.client.get("/projects/Film/gallery?path=References").text
    assert 'action="/projects/Film/gallery/folder"' in page
    assert 'id="drop-zone"' in page
    assert 'action="/projects/Film/gallery/upload?path=References"' in page
    inbox = web.client.get("/projects/Film/gallery?path=Inbox").text
    assert "/gallery/folder" not in inbox and 'id="drop-zone"' not in inbox
    assert 'href="/projects/Film/inbox"' in inbox


def test_gallery_shows_actions_on_top_level(web):
    page = web.client.get("/projects/Film/gallery").text
    assert 'id="drop-zone"' in page
    assert '<input type="hidden" name="path" value="">' in page


# --- new folder -------------------------------------------------------------------------


def test_create_folder_redirects_with_notice(web):
    response = web.client.post("/projects/Film/gallery/folder", data={"path": "References", "folder_name": " Faces "},
                               follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"].startswith("/projects/Film/gallery?path=References&")
    assert "done=folder" in response.headers["location"] and "item=Faces" in response.headers["location"]
    assert (web.project / "References" / "Faces").is_dir()
    assert "Folder Faces created." in web.client.get(response.headers["location"]).text


def test_create_existing_folder_is_409_with_message_in_german(web):
    (web.project / "References" / "Faces").mkdir()
    german(web)
    response = web.client.post("/projects/Film/gallery/folder", data={"path": "References", "folder_name": "faces"})
    assert response.status_code == 409
    assert "faces gibt es hier schon." in response.text


def test_create_folder_with_invalid_name_is_400(web):
    response = web.client.post("/projects/Film/gallery/folder", data={"path": "", "folder_name": "_hidden"})
    assert response.status_code == 400
    assert "This folder path is not allowed." in response.text
    assert not (web.project / "_hidden").exists()


def test_create_folder_in_inbox_is_403(web):
    response = web.client.post("/projects/Film/gallery/folder", data={"path": "Inbox", "folder_name": "x"})
    assert response.status_code == 403
    assert not (web.project / "Inbox" / "x").exists()


@pytest.mark.parametrize("path", ["../Other", "_meta", "missing"])
def test_create_folder_in_bad_folder_is_404(web, path):
    response = web.client.post("/projects/Film/gallery/folder", data={"path": path, "folder_name": "x"})
    assert response.status_code == 404
    assert not (web.other / "x").exists()


def test_create_folder_in_unknown_project_is_404(web):
    assert web.client.post("/projects/Nope/gallery/folder", data={"path": "", "folder_name": "x"}).status_code == 404


# --- upload -----------------------------------------------------------------------------


def test_upload_into_subfolder(web):
    (web.project / "References" / "Faces").mkdir()
    files = [("files", ("F1 face.png", png_bytes(), "image/png")), ("files", ("F2.png", png_bytes("blue"), "image/png"))]
    response = web.client.post("/projects/Film/gallery/upload?path=References/Faces", files=files,
                               follow_redirects=False)
    assert response.status_code == 303
    assert "done=upload" in response.headers["location"] and "count=2" in response.headers["location"]
    assert listing(web.project / "References" / "Faces") == ["F1 face.png", "F2.png"]
    assert "Images uploaded: 2." in web.client.get(response.headers["location"]).text


def test_upload_never_overwrites(web):
    (web.project / "Images" / "a.png").write_bytes(b"old")
    web.client.post("/projects/Film/gallery/upload?path=Images", files=[("files", ("A.png", png_bytes(), "image/png"))])
    assert listing(web.project / "Images") == ["A-2.png", "a.png"]
    assert (web.project / "Images" / "a.png").read_bytes() == b"old"


def test_upload_with_unusable_name_gets_fallback(web):
    web.client.post("/projects/Film/gallery/upload?path=", files=[("files", ("_x.png", png_bytes(), "image/png"))])
    assert "image.png" in listing(web.project)


def test_upload_into_inbox_is_403_and_keeps_nothing(web):
    response = web.client.post("/projects/Film/gallery/upload?path=Inbox",
                               files=[("files", ("a.png", png_bytes(), "image/png"))])
    assert response.status_code == 403
    assert listing(web.project / "Inbox") == []


def test_upload_into_hidden_folder_is_404(web):
    response = web.client.post("/projects/Film/gallery/upload?path=_meta",
                               files=[("files", ("a.png", png_bytes(), "image/png"))])
    assert response.status_code == 404
    assert listing(web.project / "_meta") == []


def test_upload_without_length_is_411(web):
    def body():
        yield b"--x\r\nContent-Disposition: form-data; name=\"files\"; filename=\"a.png\"\r\n\r\n"
        yield png_bytes()
        yield b"\r\n--x--\r\n"

    response = web.client.post("/projects/Film/gallery/upload?path=Images", content=body(),
                               headers={"content-type": "multipart/form-data; boundary=x"})
    assert response.status_code == 411
    assert listing(web.project / "Images") == []


def test_upload_too_large_is_413(web):
    big = png_bytes() + b"x" * (1024 * 1024)
    response = web.client.post("/projects/Film/gallery/upload?path=Images",
                               files=[("files", ("big.png", big, "image/png"))])
    assert response.status_code == 413
    assert "larger than 1 MB" in response.text
    assert listing(web.project / "Images") == []


def test_upload_not_image_keeps_nothing(web):
    files = [("files", ("ok.png", png_bytes(), "image/png")), ("files", ("evil.png", b"<script>", "image/png"))]
    response = web.client.post("/projects/Film/gallery/upload?path=Images", files=files)
    assert response.status_code == 400
    assert "evil.png is not a PNG, JPEG or WebP image." in response.text
    assert listing(web.project / "Images") == []


def test_upload_without_files_is_400(web):
    response = web.client.post("/projects/Film/gallery/upload?path=Images", data={"x": "1"})
    assert response.status_code == 400
    assert listing(web.project / "Images") == []


@pytest.mark.parametrize("headers", [{"Origin": "https://evil.example"}, {"Sec-Fetch-Site": "cross-site"}])
def test_gallery_actions_refuse_foreign_origin(web, headers):
    response = web.client.post("/projects/Film/gallery/folder", data={"path": "", "folder_name": "x"}, headers=headers)
    assert response.status_code == 403
    response = web.client.post("/projects/Film/gallery/upload?path=Images", headers=headers,
                               files=[("files", ("a.png", png_bytes(), "image/png"))])
    assert response.status_code == 403
    assert not (web.project / "x").exists()
    assert listing(web.project / "Images") == []
