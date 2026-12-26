"""Files of a storage folder over HTTP: what opens in the browser, what is a download, what stays closed, what an
upload takes, and the list in the gallery."""

import io
import os
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
from PIL import Image

from visuai_atelier.projects import create_project

from .conftest import make_clip, make_settings, signed_in
from .test_gallery import make_image
from .test_gallery_actions import listing, png_bytes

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


# --- upload -----------------------------------------------------------------------------


def send(client, *files, path="Extras"):
    """Upload (name, content) pairs into a gallery folder."""
    return client.post(f"/projects/Film/gallery/upload?path={path}",
                       files=[("files", (name, content, "application/octet-stream")) for name, content in files])


def storage(client, *kinds):
    client.app.state.db.set_setting("ui.storage_folders", {"Extras": list(kinds)})


def test_storage_folder_takes_its_kinds(client, project):
    response = send(client, ("Ton 1.WAV", b"RIFF"), ("Szene.srt", b"1"), ("Skript.pdf", b"%PDF"), path="Extras/Ton")
    assert response.status_code == 200 and "Files uploaded: 3." in response.text
    assert "Saved under another name" not in response.text
    assert listing(project / "Extras/Ton") == ["Skript.pdf", "Szene.srt", "Ton 1.WAV"]
    assert (project / "Extras/Ton/Ton 1.WAV").read_bytes() == b"RIFF"


@pytest.mark.parametrize("lang, text", [
    ("en", "Ton.mp3 does not fit into this folder. It takes: Text files."),
    ("de", "Ton.mp3 passt nicht in diesen Ordner. Er nimmt an: Textdateien."),
])
def test_a_kind_the_folder_does_not_take_is_refused_and_named(client, project, lang, text):
    storage(client, "text")
    client.app.state.db.set_setting("ui.language", lang)
    response = send(client, ("Ton.mp3", b"ID3"))
    assert response.status_code == 400 and text in response.text
    assert listing(project / "Extras") == ["Ton"]


def test_a_gallery_folder_still_takes_only_images_and_clips(client, project):
    response = send(client, ("Ton.mp3", b"ID3"), path="Shots")
    assert response.status_code == 400
    assert "Ton.mp3 is not a readable image (PNG, JPEG, WebP) or video (MP4, MOV)." in response.text
    assert listing(project / "Shots") == []


def test_one_refused_file_stops_the_whole_upload(client, project):
    response = send(client, ("a.wav", b"1"), ("b.docx", b"2"), ("c.txt", b"3"))
    assert response.status_code == 400
    assert "b.docx does not fit into this folder. It takes: Audio, Text files." in response.text
    assert listing(project / "Extras") == ["Ton"]


def test_other_takes_any_file_unchanged(client, project):
    storage(client, "other")
    files = {"Vertrag.docx": b"PK1", "logo.svg": b"<svg onload='x'/>", "a.ZIP": b"PK2", "README": b"read me",
             "Notiz vom 3. Mai": b"note", "leer.txt": b"", "a.tar.gz": b"gz", "kaputt.PNG": b"no image",
             "leer.mp4": b""}
    response = send(client, *files.items())
    assert response.status_code == 200 and "Files uploaded: 9." in response.text
    assert "Saved under another name" not in response.text
    assert {file.name: file.read_bytes() for file in (project / "Extras").iterdir() if file.is_file()} == files
    page = send(client, ("README", b"second")).text
    assert "README → README-2" in page and (project / "Extras/README").read_bytes() == b"read me"


def test_an_image_in_storage_gets_the_extension_of_its_content(client, project, tmp_path):
    storage(client, "image", "audio")
    jpeg = io.BytesIO()
    Image.new("RGB", (16, 16), "red").save(jpeg, format="JPEG")
    assert send(client, ("a.png", jpeg.getvalue()), ("b.PNG", png_bytes())).status_code == 200
    assert listing(project / "Extras") == ["Ton", "a.jpg", "b.png"]
    broken = send(client, ("c.png", b"no image"))
    assert broken.status_code == 400 and "c.png is not a readable image" in broken.text
    clip = make_clip(tmp_path / "clip.mp4").read_bytes()
    disguised = send(client, ("d.png", clip))
    assert disguised.status_code == 400 and "It takes: Image, Audio." in disguised.text
    assert listing(project / "Extras") == ["Ton", "a.jpg", "b.png"]


def test_a_name_with_nothing_left_gets_the_one_of_its_kind(client, project):
    storage(client, "other")
    send(client, ("CON.png", png_bytes()), ("___.wav", b"1"), ("AUX.md", b"2"), ("??.zip", b"3"), ("PRN", b"4"))
    assert listing(project / "Extras") == ["Ton", "audio.wav", "file", "file.zip", "image.png", "text.md"]


def test_a_form_without_a_file_uploads_nothing(client, project):
    storage(client, "other")
    body = (b'--x\r\nContent-Disposition: form-data; name="files"; filename=""\r\n'
            b"Content-Type: application/octet-stream\r\n\r\n\r\n--x--\r\n")
    response = client.post("/projects/Film/gallery/upload?path=Extras", content=body,
                           headers={"content-type": "multipart/form-data; boundary=x"})
    assert response.status_code == 400 and "Choose at least one file." in response.text
    assert listing(project / "Extras") == ["Ton"]


def test_the_file_field_offers_the_kinds_of_the_folder(client, project):
    def offered(path):
        page = client.get("/projects/Film/gallery", params={"path": path}).text
        field = re.search(r'<input type="file" name="files"[^>]*>', page).group(0)
        found = re.search(r'accept="([^"]*)"', field)
        return found and set(found[1].split(","))

    media = {"image/png", "image/jpeg", "image/webp", "video/mp4", "video/quicktime", ".mp4", ".mov"}
    assert offered("") == offered("Shots") == media
    assert offered("Extras/Ton") == {".wav", ".mp3", ".flac", ".m4a", ".aiff", ".aif", ".txt", ".srt", ".md", ".pdf"}
    storage(client, "image")
    assert offered("Extras") == {"image/png", "image/jpeg", "image/webp"}
    storage(client, "image", "other")
    assert offered("Extras") is None


@pytest.mark.parametrize("name", ["desktop.ini", "Thumbs.db", "THUMBS.DB", "_Thumbs.db"])
def test_a_file_the_gallery_would_hide_is_refused(client, project, name):
    storage(client, "other")
    response = send(client, ("a.txt", b"1"), (name, b"2"))
    assert response.status_code == 400
    assert f"{name} is a system file of Windows and is not uploaded." in response.text
    assert listing(project / "Extras") == ["Ton"]


def test_a_leading_dot_goes_and_the_name_stays(client, project):
    storage(client, "other")
    page = send(client, (".gitignore", b"1"), (".htaccess", b"2"), (".env.local", b"3"), (".png", png_bytes())).text
    assert listing(project / "Extras") == ["Ton", "env.local", "file", "gitignore", "htaccess"]
    assert ".gitignore → gitignore" in page


def test_the_kinds_count_when_the_files_have_arrived(client, project):
    storage(client, "audio")
    data = (b'--x\r\nContent-Disposition: form-data; name="files"; filename="a.wav"\r\n\r\nRIFF\r\n--x--\r\n')

    def body():
        storage(client, "text")  # changed on the Settings page while the upload runs
        yield data

    response = client.post("/projects/Film/gallery/upload?path=Extras", content=body(), headers={
        "content-type": "multipart/form-data; boundary=x", "content-length": str(len(data))})
    assert response.status_code == 400 and "It takes: Text files." in response.text
    assert listing(project / "Extras") == ["Ton"]


# --- the list in the gallery ----------------------------------------------------------------


def shelf(client, project, *names, path="Extras"):
    """Files of 1, 2, 3 … KB, each a day newer than the one before."""
    storage(client, "other")
    for number, name in enumerate(names, 1):
        file = put(project, f"{path}/{name}", b"x" * 1024 * number)
        day = datetime(2026, 12, number, 9, 30, tzinfo=UTC).timestamp()
        os.utime(file, (day, day))


def gallery(client, path="Extras", **params):
    response = client.get("/projects/Film/gallery", params={"path": path, **params})
    assert response.status_code == 200
    return response.text


def managed(page):
    """The names of the shown files in their order."""
    return re.findall(r'class="[^"]*managed[^"]*"[^>]* data-name="([^"]*)"', page)


def row_of(page, name):
    return re.search(rf'<tr class="file-row managed"[^>]* data-name="{re.escape(name)}".*?</tr>', page, re.S).group(0)


def cells(row):
    """What the row shows, without the menu."""
    return [" ".join(re.sub(r"<[^>]+>", " ", cell).split())
            for cell in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)[1:-1]]


def test_storage_folder_lists_every_file(client, project):
    shelf(client, project, "Take 1.WAV", "README", "_MG_1.jpg", ".DS_Store", "Thumbs.db", "Notes of 3. May")
    put(project, "Extras/_old/hidden.txt")
    page = gallery(client)
    assert managed(page) == ["_MG_1.jpg", "Notes of 3. May", "README", "Take 1.WAV"]
    assert cells(row_of(page, "Take 1.WAV")) == ["WAV Take 1.WAV", "WAV", "1.0 KB", "2026-12-01 09:30"]
    assert cells(row_of(page, "_MG_1.jpg")) == ["_MG_1.jpg", "JPG", "3.0 KB", "2026-12-03 09:30"]
    assert cells(row_of(page, "README"))[1] == cells(row_of(page, "Notes of 3. May"))[1] == "\u2014"
    assert 'src="/thumbs/Film/Extras/_MG_1.jpg"' in page and "/thumbs/Film/Extras/README" not in page
    assert "/files/Film/Extras/Take%201.WAV?download=1" in row_of(page, "Take 1.WAV")


def test_a_file_name_is_text_in_the_list(client, project):
    name = '<img src=x onerror=alert(1)>&".svg'
    shelf(client, project, name)
    for view in ("list", "tiles"):
        page = gallery(client, view=view)
        assert name not in page and "&lt;img src=x onerror=alert(1)&gt;&amp;&#34;.svg" in page


@pytest.mark.parametrize("column, first, second, up", [
    ("name", "name", "name_desc", "name"), ("type", "type", "type_desc", "type"),
    ("size", "largest", "smallest", "smallest"), ("date", "newest", "oldest", "oldest")])
def test_columns_sort_in_both_directions(client, project, column, first, second, up):
    shelf(client, project, "B", "d.md", "b9.txt", "b10.txt", "C.md")

    def head(page):
        """The address behind the head of the column, and its aria-sort."""
        found = re.search(rf'<th scope="col" class="file-{column}"(?: aria-sort="(\w+)")?>'
                          rf'<a id="file-menu-1-sort-{column}" href="([^"]*)" hx-get="([^"]*)">', page)
        assert found[2] == found[3]  # the same without JavaScript
        return found[2].replace("&amp;", "&"), found[1]

    link, _ = head(gallery(client, sort="oldest" if column != "date" else "name"))
    orders = []
    for sort in (first, second, first):
        assert link == f"/projects/Film/gallery?path=Extras&sort={sort}"
        client.get(link)
        page = gallery(client)  # kept
        link, direction = head(page)
        assert direction == ("ascending" if sort == up else "descending")
        assert page.count("aria-sort=") == 1
        assert re.search(rf'<a href="[^"]*&amp;sort={sort}" aria-current="true">', page)
        orders.append(managed(page))
    assert orders[0] == orders[2] and orders[0] != orders[1]
    if column == "type":
        assert orders[:2] == [["B", "C.md", "d.md", "b9.txt", "b10.txt"], ["b9.txt", "b10.txt", "C.md", "d.md", "B"]]
    else:
        by_name, latest = ["B", "b9.txt", "b10.txt", "C.md", "d.md"], ["C.md", "b10.txt", "b9.txt", "d.md", "B"]
        assert orders[0] == (by_name if column == "name" else latest) and orders[1] == orders[0][::-1]


def test_a_link_counts_as_the_folder_it_leads_to(client, project):
    shelf(client, project, "b.txt", "a.txt")
    (project / "Shelf").symlink_to(project / "Extras")
    (project / "Extras" / "Pictures").symlink_to(project / "Shots")
    db = client.app.state.db
    assert managed(gallery(client, "Shelf", sort="largest", view="tiles")) == ["a.txt", "b.txt"]
    gallery(client, "Extras/Pictures", sort="oldest", density="small")
    assert (db.get_setting("ui.files_sort"), db.get_setting("ui.files_view")) == ("largest", "tiles")
    assert (db.get_setting("ui.gallery_sort"), db.get_setting("ui.gallery_density")) == ("oldest", "small")
    for path, status in (("Shelf", 303), ("Extras/Pictures", 400)):
        response = client.post("/projects/Film/gallery/upload", params={"path": path},
                               files={"files": ("c.txt", b"text")}, follow_redirects=False)
        assert response.status_code == status, path
    assert (project / "Extras" / "c.txt").is_file() and listing(project / "Shots") == []


def test_names_that_are_not_utf_8_are_left_out_and_logged_once(client, project, caplog):
    """A share can hold names in another encoding; no address can name them."""
    shelf(client, project, "b.txt")
    put(project, "Extras/Kaş.png", png_bytes())
    for rel in (b"Extras/a\xe7.txt", b"Extras/a\xe7.png", b"Shots/a\xe7.png", b"Extras/Ses\xfd/a.txt", b"../\xd6zet/a.png"):
        path = os.path.join(os.fsencode(project), rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        Path(os.fsdecode(path)).write_bytes(png_bytes())
    for view in ("list", "tiles"):
        assert managed(gallery(client, view=view)) == ["b.txt", "Kaş.png"]
    assert managed(gallery(client, "")) == ["Kaş.png"] and managed(gallery(client, "Shots")) == []
    for url in ("/projects", "/projects/Film/generate", "/projects/Film/library", "/settings", "/projects/Film/trash"):
        assert client.get(url).status_code == 200, url
    told = [record.getMessage() for record in caplog.records if "UTF-8" in record.getMessage()]
    assert len(told) == len(set(told)) == 5
    assert any(r"a\udce7.txt" in line for line in told)


def test_the_sort_of_the_gallery_stays_its_own(client, project):
    shelf(client, project, "a.txt", "b.txt")
    for number, name in enumerate(("a.png", "b.png"), 1):
        os.utime(put(project, f"Shots/{name}", png_bytes()), (number, number))
    gallery(client, sort="oldest")
    gallery(client, "Shots", sort="name_desc", density="small")
    assert managed(gallery(client)) == ["a.txt", "b.txt"] and managed(gallery(client, "Shots")) == ["b.png", "a.png"]
    gallery(client, sort="name_desc", view="tiles")
    gallery(client, "Shots", sort="oldest")
    assert managed(gallery(client)) == ["b.txt", "a.txt"] and managed(gallery(client, "Shots")) == ["a.png", "b.png"]
    gallery(client, "Shots", sort="largest", view="list")  # belong to storage folders only
    page = gallery(client, "Shots")
    assert managed(page) == ["a.png", "b.png"] and "is-small" in page and "file-list" not in page


def test_list_is_the_first_view_and_tiles_are_kept(client, project):
    shelf(client, project, "a.wav", "Ton/b.txt")
    page = gallery(client)
    assert '<table class="file-list">' in page and "file-tile" not in page
    assert re.search(r'id="density-panel".*?view=list" aria-current="true">List</a>\s*'
                     r'<a href="[^"]*&amp;view=tiles">Tiles', page, re.S)
    gallery(client, view="tiles")
    page = gallery(client, "Extras/Ton")
    assert "file-list" not in page and managed(page) == ["b.txt"]
    tile = re.search(r'<figure class="tile file-tile managed".*?</figure>', page, re.S).group(0)
    assert "TXT" in tile and "b.txt" in tile and "2.0\u00a0KB" in tile
    gallery(client, view="other")
    assert "file-tile" in gallery(client)


def test_the_project_view_shows_only_images_and_clips_of_a_storage_folder(client, project):
    shelf(client, project, "a.wav", "README")
    put(project, "Extras/Ton/c.png", png_bytes())
    page = gallery(client, "")
    assert managed(page) == ["c.png"] and "file-list" not in page
    assert managed(gallery(client)) == ["a.wav", "README", "c.png"]


def test_a_hidden_folder_of_a_storage_folder_lists_no_files(client, project):
    shelf(client, project, "a.wav")
    put(project, "Extras/_old/hidden.txt")
    assert "hidden.txt" not in gallery(client, "Extras/_old")


def test_an_empty_storage_folder_says_so(client, project):
    assert "No files in this folder." in gallery(client, "Extras/Ton")
    assert "No images or clips in this folder." in gallery(client, "Shots")


@pytest.mark.parametrize("name, kind", [
    ("a.png", "image"), ("a.MOV", "video"), ("a.aiff", "audio"), ("a.txt", "text"), ("a.srt", "text"), ("a.md", "text"),
    ("a.pdf", "tab"), ("a.docx", None), ("a.svg", None), ("a.html", None), ("a.zip", None), ("README", None)])
@pytest.mark.parametrize("view", ["list", "tiles"])
def test_only_files_with_a_view_offer_open(client, project, name, kind, view):
    shelf(client, project, name)
    page = gallery(client, view=view)
    panel = re.search(r'<div class="chip file-menu" data-chip>.*?</div>', page, re.S).group(0)
    entries = re.findall(r">([^<>]+)</(?:a|button)>", panel)
    assert entries == ["Open"] * bool(kind) + ["Download", "Rename", "Move", "Delete"]
    assert f'aria-label="Menu for {name}"' in page
    link = re.search(r'<a [^>]*class="file-link"[^>]*>', page).group(0)  # Firefox drags no button
    assert "download" not in link and 'data-delete="/projects/Film/images/delete"' in link
    if kind == "tab":
        for opener in (link, panel):
            assert 'href="/files/Film/Extras/a.pdf" target="_blank" rel="noopener"' in opener
    assert ("data-lightbox" in link) == (kind not in (None, "tab"))
    assert ('role="button" tabindex="0"' in link) == ("href=" not in link) == (kind in (None, "text"))
    if kind not in (None, "tab"):
        assert f'data-kind="{kind}"' in link
    assert ('data-text="/projects/Film/text?path=Extras/' in link) == (kind == "text")
    assert "data-file-menu" in link or kind


def test_the_dialog_gets_the_name_without_its_extension(client, project):
    shelf(client, project, "Notes of 3. May", "a.tar.gz")
    put(project, "Shots/F1.2.png", png_bytes())
    page = gallery(client) + gallery(client, "Shots")
    for name, stem, limit in (("Notes of 3. May", "Notes of 3. May", 64), ("a.tar.gz", "a.tar", 61),
                              ("F1.2.png", "F1.2", 60)):
        button = re.search(rf'<button [^>]*data-rename="{re.escape(name)}"[^>]*>', page).group(0)
        assert f'data-stem="{stem}"' in button and f'data-max="{limit}"' in button
