from pathlib import Path

import pytest
from PIL import Image

from visuai_atelier.handover import Publication
from visuai_atelier.main import create_app
from visuai_atelier.projects import create_project

from .conftest import make_clip, make_settings, save_key, signed_in


def make_png(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (16, 16), "blue").save(path, format="PNG")
    return path


@pytest.fixture
def published(client, png) -> Publication:
    return client.app.state.handover.publish([png])


def url_path(publication: Publication, index: int = 0) -> str:
    return publication.urls[index].removeprefix("https://atelier.example.com")


def access_rows(client) -> list[dict]:
    with client.app.state.db.connect() as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM webtemp_access ORDER BY id")]


def test_serves_published_file(client, published, png):
    response = client.get(url_path(published))
    assert response.status_code == 200
    assert response.content == png.read_bytes()
    assert response.headers["content-type"] == "image/png"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["x-frame-options"] == "DENY"
    missing = client.get(url_path(published).replace("ref-01", "ref-02"))
    assert missing.status_code == 404 and missing.headers["referrer-policy"] == "no-referrer"


def test_serves_a_clip_also_in_parts(client, settings):
    clip = make_clip(settings.base_dir / "S01.mp4")
    path = url_path(client.app.state.handover.publish_clip(clip))
    response = client.get(path)
    assert response.content == clip.read_bytes() and response.headers["content-type"] == "video/mp4"
    part = client.get(path, headers={"range": "bytes=0-9"})
    assert part.status_code == 206 and part.content == clip.read_bytes()[:10]


def test_head_allowed(client, published):
    response = client.head(url_path(published))
    assert response.status_code == 200
    assert response.content == b""


def test_no_directory_listing(client, published):
    token = published.handle
    for path in ("/webtemp", "/webtemp/", f"/webtemp/{token}", f"/webtemp/{token}/"):
        response = client.get(path)
        assert response.status_code == 404, path
        assert response.content == b"", path


def test_unknown_token_404(client, published):
    response = client.get("/webtemp/" + "A" * 43 + "/ref-01.png")
    assert response.status_code == 404
    assert response.content == b""


def test_expired_token_404(client, published, clock):
    clock.advance(minutes=61)
    assert client.get(url_path(published)).status_code == 404


def test_traversal_404(client, published):
    token = published.handle
    for path in (f"/webtemp/{token}/..%2F..%2F.env", f"/webtemp/{token}/%2e%2e/x", "/webtemp/..%2F..%2Fdata/atelier.db"):
        assert client.get(path).status_code == 404, path


def test_non_image_in_token_dir_404(client, settings, published):
    (settings.webtemp_dir / published.handle / "notes.txt").write_text("secret")
    assert client.get(f"/webtemp/{published.handle}/notes.txt").status_code == 404


def test_no_uploads(client, settings, published):
    folder = settings.webtemp_dir / published.handle
    before = sorted(p.name for p in folder.iterdir())
    for method in ("POST", "PUT", "DELETE"):
        response = client.request(method, url_path(published), content=b"data")
        assert response.status_code == 405, method
    assert client.post(f"/webtemp/{published.handle}/ref-02.png", content=b"data").status_code == 405
    assert sorted(p.name for p in folder.iterdir()) == before


def test_access_logged(client, published):
    client.get(url_path(published), headers={"user-agent": "reAPI-fetcher"})
    client.get("/webtemp/" + "B" * 43 + "/ref-01.png")
    rows = access_rows(client)
    assert [(row["status"], row["filename"]) for row in rows] == [(200, "ref-01.png"), (404, "ref-01.png")]
    assert rows[0]["ip"] == "testclient"
    assert rows[0]["token_prefix"] == published.handle[:8]
    assert rows[0]["user_agent"] == "reAPI-fetcher"
    assert rows[0]["ts"]


def test_access_log_never_stores_full_token(client, published):
    client.get(url_path(published))
    assert all(published.handle not in str(value) for value in access_rows(client)[0].values())


def test_other_paths_not_logged(client):
    client.get("/healthz")
    assert access_rows(client) == []


def test_startup_purges_expired(settings, clock, png):
    with signed_in(create_app(settings, clock)) as first:
        token = first.app.state.handover.publish([png]).handle
    assert (settings.webtemp_dir / token).exists()
    clock.advance(minutes=61)
    with signed_in(create_app(settings, clock)):
        assert not (settings.webtemp_dir / token).exists()


def test_settings_page_masks_key(tmp_path, clock):
    settings = make_settings(tmp_path)
    save_key(settings, "reapi", "secret-key-123")
    with signed_in(create_app(settings, clock)) as client:
        response = client.get("/settings")
    assert response.status_code == 200
    assert "secret-key-123" not in response.text
    assert "https://atelier.example.com" in response.text


def test_webtemp_test_link(client, settings):
    create_project(settings, "Film")
    make_png(settings.base_dir / "Film" / "References" / "sheet.png")
    client.post("/projects/Film/select")
    page = client.get("/settings").text
    assert "References/sheet.png" in page
    response = client.post("/settings/webtemp-test", data={"path": "References/sheet.png"})
    assert response.status_code == 200
    assert "https://atelier.example.com/webtemp/" in response.text


def test_webtemp_test_link_rejects_escape(client, settings):
    create_project(settings, "Film")
    make_png(settings.base_dir / "outside.png")
    client.post("/projects/Film/select")
    assert client.post("/settings/webtemp-test", data={"path": "../outside.png"}).status_code == 404


def test_webtemp_test_link_needs_project(client):
    assert client.post("/settings/webtemp-test", data={"path": "References/x.png"}).status_code == 404


def test_settings_page_shows_recent_access(client, published):
    client.get(url_path(published))
    assert published.handle[:8] in client.get("/settings").text


def test_test_link_keeps_chosen_image(client, settings):
    create_project(settings, "Film")
    make_png(settings.base_dir / "Film" / "References" / "a.png")
    make_png(settings.base_dir / "Film" / "References" / "b.png")
    client.post("/projects/Film/select")
    page = client.post("/settings/webtemp-test", data={"path": "References/b.png"}).text
    assert '<option value="References/b.png" selected>' in page


def test_access_row_without_token_shows_dash(client):
    client.get("/webtemp/")
    page = client.get("/settings").text
    assert "<td>…</td>" not in page
    assert "<td>—</td>" in page
