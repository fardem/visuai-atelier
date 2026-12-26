"""Files of a storage folder over HTTP: what opens in the browser, what is a download, and what stays closed."""

import pytest

from visuai_atelier.projects import create_project

from .conftest import make_settings, signed_in
from .test_gallery import make_image

DOWNLOAD = "application/octet-stream"
PDF_POLICY = "default-src 'none'; sandbox allow-scripts"


@pytest.fixture
def project(client, settings):
    """Film with the storage folder Extras for audio and text."""
    client.app.state.db.set_setting("ui.storage_folders", {"Extras": ["audio", "text"]})
    return create_project(settings, "Film", ["Extras/Ton", "Shots"])


def put(project, rel, content=b"0123456789abcdefghijklmnopqrstuvwxyz"):
    file = project / rel
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(content)
    return file


@pytest.mark.parametrize("name, media_type, opens", [
    ("a.png", "image/png", True), ("a.JPG", "image/jpeg", True), ("a.jpeg", "image/jpeg", True),
    ("a.webp", "image/webp", True), ("a.mp4", "video/mp4", True), ("a.mov", "video/quicktime", True),
    ("a.WAV", "audio/wav", True), ("a.mp3", "audio/mpeg", True), ("a.flac", "audio/flac", True),
    ("a.m4a", "audio/mp4", True), ("a.aiff", "audio/aiff", True), ("a.aif", "audio/aiff", True),
    ("a.pdf", "application/pdf", True),
    ("a.txt", DOWNLOAD, False), ("a.srt", DOWNLOAD, False), ("a.md", DOWNLOAD, False), ("a.svg", DOWNLOAD, False),
    ("a.html", DOWNLOAD, False), ("a.htm", DOWNLOAD, False), ("a.xml", DOWNLOAD, False), ("a.js", DOWNLOAD, False),
    ("a.docx", DOWNLOAD, False), ("README", DOWNLOAD, False), ("_notes.txt", DOWNLOAD, False),
])
def test_each_kind_has_its_headers(client, project, name, media_type, opens):
    file = put(project, f"Extras/Ton/{name}")
    for params in ({}, {"download": "1"}):
        response = client.get(f"/files/Film/Extras/Ton/{name}", params=params)
        assert response.status_code == 200 and response.content == file.read_bytes()
        assert response.headers["content-type"] == media_type
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["x-frame-options"] == "DENY"
        disposition = response.headers.get("content-disposition", "")
        assert disposition == ("" if opens and not params else f'attachment; filename="{name}"')
        assert response.headers.get("content-security-policy") == (PDF_POLICY if name == "a.pdf" else None)


def test_audio_answers_ranges(client, project):
    put(project, "Extras/a.mp3")
    part = client.get("/files/Film/Extras/a.mp3", headers={"Range": "bytes=10-19"})
    assert (part.status_code, part.content) == (206, b"abcdefghij")
    assert part.headers["content-type"] == "audio/mpeg"
    assert client.get("/files/Film/Extras/a.mp3", headers={"Range": "bytes=99-"}).status_code == 416


CLOSED = ["Shots/notes.txt", "top.txt", "Inbox/x.txt", "_meta/x.json", "_original/x.txt", "_x/a.txt",
          "Extras/%2E%2E/_meta/x.json", "Extras/%2E%2E/%2E%2E/secret.txt", "Extras/%2E/a.txt", "Extras//a.txt",
          "Extras/.DS_Store", "Extras/.hidden.txt", "Extras/Thumbs.db", "Extras/_x/a.txt", "Extras/@eaDir/a.txt",
          "Extras/meta.txt", "Extras/out.txt", "Extras/linked/x.json", "Extras/Ton", "Extras/gone.txt", "Extras", ""]


def closed_files(settings, project):
    for rel in ("Shots/notes.txt", "top.txt", "Inbox/x.txt", "_meta/x.json", "_original/x.txt", "_x/a.txt",
                "Extras/a.txt", "Extras/.DS_Store", "Extras/.hidden.txt", "Extras/Thumbs.db", "Extras/_x/a.txt",
                "Extras/@eaDir/a.txt"):
        put(project, rel)
    outside = put(settings.base_dir, "secret.txt")
    (project / "Extras/Ton").mkdir(exist_ok=True)
    (project / "Extras/meta.txt").symlink_to(project / "_meta/x.json")
    (project / "Extras/out.txt").symlink_to(outside)
    (project / "Extras/linked").symlink_to(project / "_meta", target_is_directory=True)


@pytest.mark.parametrize("rel", CLOSED)
def test_files_outside_storage_stay_404(client, settings, project, rel):
    closed_files(settings, project)
    assert client.get("/files/Film/Extras/a.txt").status_code == 200
    assert client.get(f"/files/Film/{rel}").status_code == 404
    assert client.get(f"/projects/Film/text?path={rel}").status_code == 404


def test_a_folder_that_is_no_storage_any_more_closes(client, project):
    put(project, "Extras/a.wav")
    make_image(project / "Extras/a.png")
    client.app.state.db.set_setting("ui.storage_folders", {})
    assert client.get("/files/Film/Extras/a.wav").status_code == 404
    assert client.get("/files/Film/Extras/a.png").status_code == 200


@pytest.mark.parametrize("meta", ["_meta", "Notes"])
def test_the_trash_gives_out_files_but_no_descriptions(tmp_path, clock, meta):
    from visuai_atelier.main import create_app

    settings = make_settings(tmp_path, folder_meta=meta)
    project = create_project(settings, "Film")
    put(project, "_trash/2026-12-17/Extras/a.html")
    put(project, "_trash/2026-12-17/Extras/a.txt")
    put(project, f"_trash/2026-12-17/{meta}/a.json")
    put(project, "_trash/2026-12-17/Extras/_x/a.txt")
    put(project, "_trash/2026-12-17/Extras/.a.txt")
    with signed_in(create_app(settings, clock)) as client:
        answer = client.get("/files/Film/_trash/2026-12-17/Extras/a.html")
        assert answer.status_code == 200 and "attachment" in answer.headers["content-disposition"]
        assert client.get("/projects/Film/text?path=_trash/2026-12-17/Extras/a.txt").status_code == 200
        for rel in (f"{meta}/a.json", "Extras/_x/a.txt", "Extras/.a.txt", f"%2E%2E/{meta}/a.json"):
            assert client.get(f"/files/Film/_trash/2026-12-17/{rel}").status_code == 404, rel


def test_download_keeps_names_with_umlauts(client, project):
    put(project, "Extras/Größe ışık.wav")
    response = client.get("/files/Film/Extras/Größe ışık.wav", params={"download": "1"})
    assert response.headers["content-disposition"] == (
        "attachment; filename*=utf-8''Gr%C3%B6%C3%9Fe%20%C4%B1%C5%9F%C4%B1k.wav")


def test_text_route_reads_only_text_files(client, project):
    put(project, "Extras/a.srt", "1\r\n<b>Grüße</b>".encode("cp1252"))
    put(project, "Extras/a.MD", b"# x")
    put(project, "Extras/long.txt", b"x" * 204801)
    for name in ("a.pdf", "a.html", "a.svg", "a.docx", "README"):
        put(project, f"Extras/{name}")
    make_image(project / "Extras/a.png")

    def read(name):
        return client.get("/projects/Film/text", params={"path": f"Extras/{name}"})

    assert read("a.srt").json() == {"text": "1\r\n<b>Grüße</b>", "shortened": False}
    assert read("a.srt").headers["content-type"] == "application/json"
    assert read("a.MD").json()["text"] == "# x"
    assert read("long.txt").json() == {"text": "x" * 204800, "shortened": True}
    for name in ("a.pdf", "a.html", "a.svg", "a.docx", "README", "a.png", "gone.txt"):
        assert read(name).status_code == 404, name
    assert client.get("/projects/Film/text").status_code == 404
    assert client.get("/projects/Gone/text", params={"path": "Extras/a.srt"}).status_code == 404


def test_storage_needs_a_sign_in(anon, settings):
    project = create_project(settings, "Film")
    anon.app.state.db.set_setting("ui.storage_folders", {"Extras": ["text"]})
    put(project, "Extras/a.txt")
    for url in ("/files/Film/Extras/a.txt", "/projects/Film/text?path=Extras/a.txt"):
        assert anon.get(url, follow_redirects=False).status_code in (303, 401)


@pytest.mark.parametrize("url", ["/projects/Film/gallery?path=Extras%00", "/projects/Film/details?path=Extras/%00.png",
                                 "/files/Film/Extras/%00.png", "/thumbs/Film/Extras/%00.png",
                                 "/files/Film/Extras/%00.txt", "/projects/Film/text?path=Extras/%00.txt"])
def test_a_null_character_in_the_address_is_not_found(client, project, url):
    assert client.get(url).status_code == 404
