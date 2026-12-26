import io
import os
import re
from html import unescape
from pathlib import Path
from types import SimpleNamespace

import av
import pytest
from PIL import Image

from visuai_atelier import __version__, clips
from visuai_atelier.main import create_app
from visuai_atelier.projects import create_project
from visuai_atelier.storage import STORAGE_SETTING
from visuai_atelier.web import gallery_actions

from .conftest import make_clip, make_settings, signed_in
from .test_fileops import row, saved_result


JSON = {"Accept": "application/json"}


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
    with signed_in(app) as client:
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
    assert "This folder name is not allowed: at most 64 characters" in response.text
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


def test_new_folder_answers_json(web):
    def create(name, path="References"):
        response = web.client.post("/projects/Film/gallery/folder", data={"path": path, "folder_name": name}, headers=JSON)
        return response.status_code, response.json()

    assert create(" Faces ") == (201, {"path": "References/Faces"})
    assert create("Cars", path="") == (201, {"path": "Cars"})
    assert create("faces") == (409, {"error": "faces already exists here."})
    status, answer = create("a:b")
    assert status == 400 and answer["error"].startswith("This folder name is not allowed: at most 64 characters")
    assert listing(web.project / "References") == ["Faces"]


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
    assert "Files uploaded: 2." in web.client.get(response.headers["location"]).text


def test_upload_never_overwrites(web):
    (web.project / "Images" / "a.png").write_bytes(b"old")
    web.client.post("/projects/Film/gallery/upload?path=Images", files=[("files", ("A.png", png_bytes(), "image/png"))])
    assert listing(web.project / "Images") == ["A-2.png", "a.png"]
    assert (web.project / "Images" / "a.png").read_bytes() == b"old"


def test_upload_with_unusable_name_gets_fallback(web):
    web.client.post("/projects/Film/gallery/upload?path=", files=[("files", ("CON.png", png_bytes(), "image/png"))])
    assert "image.png" in listing(web.project)


def test_upload_names_the_files_it_renamed(web):
    (web.project / "Images" / "a.png").write_bytes(b"old")
    jpeg = io.BytesIO()
    Image.new("RGB", (16, 16), "red").save(jpeg, format="JPEG")
    files = [("files", (name, content, "image/png")) for name, content in (
        ("_MG_1.jpg", jpeg.getvalue()), ("a.png", png_bytes()), ("x.jpeg", jpeg.getvalue()),
        ("u\u0308ber.png", png_bytes()))]
    page = web.client.post("/projects/Film/gallery/upload?path=Images", files=files).text
    assert listing(web.project / "Images") == ["MG_1.jpg", "a-2.png", "a.png", "x.jpg", "\u00fcber.png"]
    notice = page[page.index('<div class="notice"'):page.index("</div>", page.index('<div class="notice"'))]
    assert "Files uploaded: 4." in notice
    assert "Saved under another name: _MG_1.jpg \u2192 MG_1.jpg, a.png \u2192 a-2.png" in notice
    assert "x.jp" not in notice and "ber.png" not in notice


def test_upload_names_at_most_twenty_renamed_files(web):
    files = [("files", (f"_{number:02}.png", png_bytes(), "image/png")) for number in range(23)]
    page = web.client.post("/projects/Film/gallery/upload?path=Images", files=files).text
    assert "_19.png \u2192 19.png" in page and "_20.png \u2192" not in page
    assert "\u2026 and 3 more" in page


def test_the_address_after_an_upload_stays_short(web):
    names = [f"_{'\u00fc' * 90}_{number:02}.png" for number in range(20)]
    files = [("files", (name, png_bytes(), "image/png")) for name in names]
    response = web.client.post("/projects/Film/gallery/upload?path=Images", files=files, follow_redirects=False)
    location = response.headers["location"]
    assert 1000 < len(location) < 2300
    shown = location.count("&renamed=")
    assert 0 < shown < 20 and f"&more={20 - shown}" in location
    assert f"\u2026 and {20 - shown} more" in web.client.get(location).text


def test_one_name_too_long_for_the_address_is_counted(web):
    files = [("files", ("_" + "\u6e2f" * 300 + ".png", png_bytes(), "image/png")),
             ("files", ("_a.png", png_bytes(), "image/png"))]
    response = web.client.post("/projects/Film/gallery/upload?path=Images", files=files, follow_redirects=False)
    assert len(response.headers["location"]) < 300 and "&more=2" in response.headers["location"]


@pytest.mark.parametrize("action", ["move", "delete"])
def test_the_address_after_missing_images_stays_short(web, action):
    data = {"path": "Images", "names": [f"{'\u00fc' * 90}_{number:02}.png" for number in range(25)],
            "target_project": "Film", "target_path": "References"}
    response = web.client.post(f"/projects/Film/gallery/{action}", data=data, follow_redirects=False)
    location = response.headers["location"]
    shown = location.count("&missing=")
    assert len(location) < 2300 and 0 < shown < 20 and f"&more={25 - shown}" in location


def test_an_uploaded_name_fits_the_field_for_renaming(web):
    webp = io.BytesIO()
    Image.new("RGB", (16, 16), "red").save(webp, format="WEBP")
    for _ in range(11):
        web.client.post("/projects/Film/gallery/upload?path=Images",
                        files=[("files", ("x" * 80 + ".webp", webp.getvalue(), "image/webp"))])
    names = listing(web.project / "Images")
    assert len(names) == 11 and "x" * 50 + "-11.webp" in [name[-58:] for name in names]
    assert max(map(len, names)) <= 64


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
    assert "Nothing was uploaded: evil.png is not a readable image (PNG, JPEG, WebP) or video (MP4, MOV)." in response.text
    assert listing(web.project / "Images") == []


def clip_bytes(folder, **options) -> bytes:
    """One second long."""
    return make_clip(folder / "made.clip", frames=24, **options).read_bytes()


def sound_only(folder) -> bytes:
    """An MP4 without a picture."""
    path = folder / "sound.mp4"
    with av.open(str(make_clip(folder / "made.clip", audio_seconds=1))) as clip, av.open(str(path), "w", format="mp4") as out:
        stream = out.add_stream_from_template(clip.streams.audio[0])
        for packet in clip.demux(clip.streams.audio[0]):
            if packet.dts is not None:
                packet.stream = stream
                out.mux(packet)
    return path.read_bytes()


def photo(folder, format) -> bytes:
    Image.new("RGB", (64, 48), "red").save(folder / "photo", format=format)
    return (folder / "photo").read_bytes()


def send(web, *files, path="Shots", **kwargs):
    return web.client.post(f"/projects/Film/gallery/upload?path={path}", files=[("files", file) for file in files], **kwargs)


@pytest.fixture
def shots(web):
    folder = web.project / "Shots"
    folder.mkdir(exist_ok=True)
    return folder


def test_upload_takes_images_and_clips_together(web, shots, tmp_path):
    response = send(web, ("S01.mp4", clip_bytes(tmp_path), "video/mp4"),
                    ("S02.MOV", clip_bytes(tmp_path, container="mov"), "video/quicktime"),
                    ("sheet.png", png_bytes(), "image/png"), ("_x.mov", clip_bytes(tmp_path, container="mov"), "video/quicktime"))
    assert response.status_code == 200 and "Files uploaded: 4." in response.text
    assert listing(shots) == ["S01.mp4", "S02.mov", "sheet.png", "x.mov"]
    assert response.text.count("▶ 0:01") == 3


def test_upload_names_a_clip_by_its_content(web, shots, tmp_path):
    send(web, ("S01.png", clip_bytes(tmp_path), "image/png"), ("S02.mp4", png_bytes(), "video/mp4"))
    assert listing(shots) == ["S01.mp4", "S02.png"]


@pytest.mark.parametrize("content", [
    lambda folder: clip_bytes(folder, container="matroska"),
    sound_only,
    lambda folder: photo(folder, "AVIF"),  # like HEIC a photo in the container of MP4
    lambda folder: photo(folder, "GIF"),
    lambda folder: clip_bytes(folder)[:200],
    lambda folder: b"ffconcat version 1.0\nfile /etc/hostname\n",
], ids=["mkv", "sound", "avif", "gif", "cut off", "ffconcat"])
def test_upload_refuses_any_other_file(web, shots, tmp_path, content):
    response = send(web, ("sheet.png", png_bytes(), "image/png"), ("S01.mp4", content(tmp_path), "video/mp4"))
    assert response.status_code == 400
    assert "S01.mp4 is not a readable image (PNG, JPEG, WebP) or video (MP4, MOV)." in response.text
    assert listing(shots) == []


def test_upload_reads_a_clip_once(web, shots, tmp_path, monkeypatch):
    read, probe = [], clips.probe
    monkeypatch.setattr(clips, "probe", lambda path: read.append(path.name) or probe(path))
    response = send(web, ("S01.mp4", clip_bytes(tmp_path), "video/mp4"))
    assert response.text.count("▶ 0:01") == 1  # the page after the upload shows the length
    assert len(read) == 1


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


# --- move -------------------------------------------------------------------------------

ODD = "F1 face #2 & 100%.png"


def image(path, color="teal"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png_bytes(color))
    return path


def move(web, names, target_project="Other", target_path="Images", path="References", **kwargs):
    data = {"path": path, "names": names, "target_project": target_project, "target_path": target_path}
    return web.client.post("/projects/Film/gallery/move", data=data, **kwargs)


def test_gallery_shows_move_and_rename_controls(web):
    image(web.project / "References" / "a.png")
    (web.project / "References" / "Faces").mkdir()
    page = web.client.get("/projects/Film/gallery?path=References").text
    assert '<input type="checkbox" name="names" value="a.png" form="move-form" aria-label="Select: a.png">' in page
    assert 'id="move-form"' in page and 'action="/projects/Film/gallery/move"' in page
    assert '<option value="Other">Other</option>' in page and '<option value="Film" selected>Film</option>' in page
    assert 'hx-get="/gallery/targets"' in page and 'hx-target="#target-path"' in page
    assert '<option value="References/Faces">References/Faces</option>' in page
    assert 'action="/projects/Film/gallery/rename"' in page and 'name="new_name"' in page
    assert 'data-rename="a.png" data-folder="References"' in page
    assert 'class="select-section"' in page


def test_inbox_has_no_move_or_rename_controls(web):
    image(web.project / "Inbox" / "a.png")
    page = web.client.get("/projects/Film/gallery?path=Inbox").text
    assert 'name="names"' not in page and "/gallery/rename" not in page and 'id="move-form"' not in page


def test_move_to_other_project_redirects_and_reports(web):
    image(web.project / "References" / "a.png")
    response = move(web, ["a.png"], follow_redirects=False)
    assert response.status_code == 303
    location = response.headers["location"]
    assert location.startswith("/projects/Film/gallery?path=References&")
    assert "done=move" in location and "count=1" in location and "to_project=Other" in location
    assert (web.other / "Images" / "a.png").is_file() and not (web.project / "References" / "a.png").exists()
    page = web.client.get(location).text
    assert "Moved: 1." in page
    assert 'href="/projects/Other/gallery?path=Images"' in page


def test_move_report_round_trips_odd_names(web):
    image(web.project / "References" / ODD)
    image(web.other / "Images" / ODD, "red")
    image(web.project / "References" / "Ölçü é.png")
    response = move(web, [ODD, "Ölçü é.png", "gone #1.png"])
    assert response.status_code == 200
    assert "Moved: 1." in response.text
    assert "Skipped, already in the target folder: F1 face #2 &amp; 100%.png" in response.text
    assert "Not found: gone #1.png" in response.text
    assert (web.other / "Images" / "Ölçü é.png").is_file()
    assert (web.project / "References" / ODD).is_file()


def test_move_report_caps_long_lists(web):
    names = [f"n{i:02d}.png" for i in range(25)]
    response = move(web, names, follow_redirects=False)
    location = response.headers["location"]
    assert location.count("missing=") == 20 and "more=5" in location
    assert "and 5 more" in web.client.get(location).text


def test_move_within_project_in_german(web):
    image(web.project / "References" / "a.png")
    german(web)
    response = move(web, ["a.png"], target_project="Film", target_path="Images")
    assert "Verschoben: 1." in response.text
    assert (web.project / "Images" / "a.png").is_file()


def test_move_nothing_selected_and_same_folder_are_400(web):
    image(web.project / "References" / "a.png")
    response = move(web, [])
    assert response.status_code == 400 and "Select at least one file." in response.text
    response = move(web, ["a.png"], target_project="Film", target_path="References")
    assert response.status_code == 400 and "already in this folder" in response.text


@pytest.mark.parametrize("target_project,target_path,status", [
    ("Film", "../Other", 404), ("Film", "_meta", 404), ("Film", "Inbox", 403), ("Film", "/tmp", 404),
    ("../Film", "Images", 404), ("Nope", "Images", 404),
])
def test_move_with_crafted_target_does_nothing(web, target_project, target_path, status):
    image(web.project / "References" / "a.png")
    response = move(web, ["a.png"], target_project=target_project, target_path=target_path)
    assert response.status_code == status
    assert listing(web.project / "References") == ["a.png"]


def test_move_from_inbox_is_403(web):
    image(web.project / "Inbox" / "a.png")
    assert move(web, ["a.png"], path="Inbox").status_code == 403
    assert listing(web.project / "Inbox") == ["a.png"]


# --- undo of a move ---------------------------------------------------------------------


def undo_data(page):
    """What the button Undo in the notice of a move sends, None without the button."""
    form = re.search(r'<form class="undo" method="post" action="/projects/Film/gallery/move/undo">(.*?)</form>', page, re.S)
    if form is None:
        return None
    assert ">Undo</button>" in form.group(1)
    data = {}
    for name, value in re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)">', form.group(1)):
        data.setdefault(name, []).append(unescape(value))
    return data


def undo_move(web, page, **kwargs):
    return web.client.post("/projects/Film/gallery/move/undo", data=undo_data(page), **kwargs)


def test_undo_after_moving_from_several_folders(web):
    image(web.project / "References" / ODD)
    image(web.project / "References" / "S01" / "b.png")
    view = referer("References", "&q=png&page=1")
    page = move(web, [ODD, "S01/b.png"], target_project="Film", target_path="Images", headers=view).text
    assert listing(web.project / "Images") == [ODD, "b.png"]
    data = undo_data(page)
    assert [value if value.endswith("/") else value[8:] for value in data.pop("moved")] == [
        "References/", ODD, "References/S01/", "b.png"]
    assert data == {"from_project": ["Film"], "from_path": ["Images"]}
    response = undo_move(web, page, headers=view, follow_redirects=False)
    location = response.headers["location"]
    assert response.status_code == 303
    assert location == "/projects/Film/gallery?path=References&q=png&page=1&done=move_back&count=2"
    assert "Moved back: 2." in web.client.get(location).text
    assert listing(web.project / "Images") == [] and listing(web.project / "References" / "S01") == ["b.png"]
    assert (web.project / "References" / ODD).is_file()


def test_undo_after_moving_to_another_project(web):
    state = web.client.app.state
    result_id = saved_result(web.settings, state.db, web.project, "Images/F1_v1.png")

    def pictures():
        return [state.overview.summary(web.settings, state.db, name).image_count for name in ("Film", "Other")]

    page = move(web, ["F1_v1.png"], path="Images", target_path="References").text
    assert row(state.db, result_id)["status"] == "moved" and pictures() == [0, 1]
    assert "Moved back: 1." in undo_move(web, page).text
    result = row(state.db, result_id)
    assert (result["status"], result["saved_path"]) == ("saved", "Images/F1_v1.png") and pictures() == [1, 0]
    assert listing(web.project / "Images") == ["F1_v1.png"] and listing(web.other / "References") == []


def test_undo_of_a_move_never_overwrites(web):
    for name in ("a.png", "b.png", "c.png"):
        image(web.project / "References" / name)
    page = move(web, ["a.png", "b.png", "c.png"]).text
    image(web.project / "References" / "a.png", "red")
    (web.other / "Images" / "c.png").unlink()
    page = undo_move(web, page).text
    assert "Moved back: 1." in page and "Open target folder" not in page and undo_data(page) is None
    assert "Skipped, already in the target folder: References/a.png" in page and "Not found: References/c.png" in page
    assert (web.project / "References" / "a.png").read_bytes() == png_bytes("red")
    assert listing(web.other / "Images") == ["a.png"] and listing(web.project / "References") == ["a.png", "b.png"]


def upload_again(web, folder):
    """Deleted in the app, then another image uploaded under the same name."""
    delete(web, ["a.png"], path="Images")
    web.client.post("/projects/Film/gallery/upload?path=Images", files=[("files", ("a.png", png_bytes("red"), "image/png"))])


def replace_on_the_share(web, folder):
    image(folder / "a.png", "red")
    os.utime(folder / "a.png", ns=(1, 1))


@pytest.mark.parametrize("target_project, replace", [("Film", upload_again), ("Film", replace_on_the_share),
                                                     ("Other", replace_on_the_share)])
def test_undo_of_a_move_leaves_a_file_replaced_since(web, target_project, replace):
    for name in ("a.png", "b.png"):
        image(web.project / "References" / name)
    folder = web.settings.base_dir / target_project / "Images"
    page = move(web, ["a.png", "b.png"], target_project=target_project).text
    replace(web, folder)
    page = undo_move(web, page).text
    assert "Moved back: 1." in page and "Not found: References/a.png" in page
    assert (folder / "a.png").read_bytes() == png_bytes("red") and listing(web.project / "References") == ["b.png"]


ORDINARY = "K\u00fcstenstra\u00dfe bei D\u00e4mmerung mit gr\u00f6\u00dferem Blick"  # with number and .png 50 characters


@pytest.mark.parametrize("count, stem, offered", [
    (20, "n", True), (21, "n", False), (20, ORDINARY, True), (20, "\u00fc" * 50, False)])
def test_no_undo_for_more_than_20_moved_files(web, count, stem, offered):
    """Nor for names too long for the address: Undo never brings back only a part."""
    names = [f"{stem} {number:02}.png" for number in range(count)]
    for name in names:
        image(web.project / "References" / "Stra\u00dfen und H\u00e4fen" / name)
    location = move(web, names, path="References/Stra\u00dfen und H\u00e4fen", follow_redirects=False).headers["location"]
    page = web.client.get(location).text
    assert f"Moved: {count}." in page and "more=" not in location
    assert location.count("moved=") == (count + 1 if offered else 0) and (undo_data(page) is not None) == offered


@pytest.mark.parametrize("action, sent, kept", [("move", "moved=", 21), ("delete", "undo=", 20)])
def test_the_header_of_a_full_notice_stays_short(web, action, sent, kept):
    folder = "Referenzen/Stra\u00dfen und H\u00e4fen"
    there, taken, gone = ([f"{ORDINARY} {letter}{number:02}.png" for number in range(25)] for letter in "abc")
    for name in there[:20] + taken:
        image(web.project / folder / name)
    if action == "move":
        for name in taken:
            image(web.other / folder / name)
    data = {"path": folder, "names": there[:20] + taken * (action == "move") + gone, "target_project": "Other",
            "target_path": folder}
    (web.other / folder).mkdir(parents=True, exist_ok=True)
    response = web.client.post(f"/projects/Film/gallery/{action}", data=data, follow_redirects=False)
    assert sum(len(key) + len(value) + 4 for key, value in response.headers.raw) < 3500  # nginx takes 4 KB
    location = response.headers["location"]
    names = location.count("skipped=") + location.count("missing=")
    assert location.count(sent) == kept and 0 < names and f"&more={len(data['names']) - 20 - names}" in location


def test_no_undo_when_nothing_was_moved(web):
    assert undo_data(move(web, ["gone.png"]).text) is None


def test_undo_of_a_move_into_a_folder_that_is_gone_moves_nothing(web):
    image(web.project / "References" / "a.png")
    image(web.project / "References" / "S01" / "b.png")
    page = move(web, ["a.png", "S01/b.png"]).text
    (web.project / "References" / "S01").rmdir()
    assert undo_move(web, page).status_code == 404
    assert listing(web.other / "Images") == ["a.png", "b.png"] and listing(web.project / "References") == []


@pytest.mark.parametrize("paths, from_path, status", [
    ([], "Images", 400), (["References/", "00000000a.png"], "../Other", 404), (["Inbox/", "00000000a.png"], "Images", 403),
    (["_meta/", "00000000a.png"], "Images", 404), (["../Other/", "00000000a.png"], "Images", 404),
    (["References/", "00000000a.png", "x", "", f"00000000{'x' * 300}.png", "00000000\0"], "Images", 200)])
def test_undo_of_a_move_with_crafted_paths_does_nothing(web, paths, from_path, status):
    image(web.project / "Images" / "a.png")
    data = {"moved": paths, "from_project": "Film", "from_path": from_path}
    assert web.client.post("/projects/Film/gallery/move/undo", data=data).status_code == status
    assert listing(web.project / "Images") == ["a.png"]


def storage(web, **kinds):
    web.client.app.state.db.set_setting(STORAGE_SETTING, kinds)


def put(path, content=b"content"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


@pytest.mark.parametrize("lang, text", [
    ("en", "Not moved because the target folder does not take this kind of file: Extras/a.wav, Extras/README"),
    ("de", "Nicht verschoben, weil der Zielordner diese Dateiart nicht annimmt: Extras/a.wav, Extras/README")])
def test_move_notice_names_refused_files(web, lang, text):
    storage(web, Extras=["other"])
    names = ["Extras/a.wav", "Extras/README", "Extras/c.png"]
    for name in names:
        put(web.project / name)
    web.client.post("/language", data={"lang": lang})
    page = move(web, names, path="").text
    assert text in page and listing(web.other / "Images") == ["c.png"]
    assert listing(web.project / "Extras") == ["README", "a.wav"]


def test_refused_files_of_one_folder_are_named_too(web):
    storage(web, Extras=["other"])
    put(web.project / "Extras" / "a.wav")
    page = move(web, ["a.wav"], path="Extras").text
    assert "does not take this kind of file: a.wav" in page and undo_data(page) is None


def move_error(page: str) -> str:
    """The message about a move that moved nothing."""
    assert '<div class="notice"' not in page
    return " ".join(re.search(r'<div class="error" role="alert">\s*<p>(.*?)</p>', page, re.S).group(1).split())


def test_a_move_without_a_moved_file_shows_only_the_reasons(web):
    storage(web, Extras=["other"])
    put(web.project / "Extras" / "a.wav")
    refused = "Not moved because the target folder does not take this kind of file: a.wav"
    assert move_error(move(web, ["a.wav"], path="Extras").text) == refused
    for folder in (web.project, web.other):
        put(folder / "Extras" / "b.png")
    page = move(web, ["b.png", "gone.png"], path="Extras", target_path="Extras").text
    assert move_error(page) == "Skipped, already in the target folder: b.png<br>Not found: gone.png"


def test_undo_of_a_move_without_a_file_shows_only_the_reason(web):
    image(web.project / "References" / "a.png")
    page = move(web, ["a.png"]).text
    (web.other / "Images" / "a.png").unlink()
    assert move_error(undo_move(web, page).text) == "Not found: References/a.png"


@pytest.mark.parametrize("target_project", ["Film", "Other"])
def test_undo_of_a_move_does_not_check_the_kind(web, target_project):
    storage(web, Extras=["text"], Sounds=["audio"])
    put(web.project / "Extras" / "Night" / "a.mp3")
    put(web.settings.base_dir / target_project / "Sounds" / "b.mp3")
    page = move(web, ["Night/a.mp3"], path="Extras", target_project=target_project, target_path="Sounds").text
    assert "Moved: 1." in page and not (web.project / "Extras" / "Night" / "a.mp3").exists()
    assert "Moved back: 1." in undo_move(web, page).text
    assert listing(web.project / "Extras" / "Night") == ["a.mp3"]


# --- rename -----------------------------------------------------------------------------


def rename(web, name, new_name, path="Images", **kwargs):
    return web.client.post("/projects/Film/gallery/rename", data={"path": path, "name": name, "new_name": new_name},
                           **kwargs)


def test_rename_redirects_and_shows_new_name(web):
    image(web.project / "Images" / "a.png")
    response = rename(web, "a.png", f" {ODD[:-4]} ", follow_redirects=False)
    assert response.status_code == 303
    assert "done=rename" in response.headers["location"]
    assert listing(web.project / "Images") == [ODD]
    assert "Renamed to F1 face #2 &amp; 100%.png." in web.client.get(response.headers["location"]).text


def test_rename_conflict_is_409(web):
    image(web.project / "Images" / "a.png")
    image(web.project / "Images" / "B.png")
    response = rename(web, "a.png", "b")
    assert response.status_code == 409
    assert "b.png already exists in this folder." in response.text
    assert listing(web.project / "Images") == ["B.png", "a.png"]


def test_rename_invalid_name_is_400_and_missing_file_is_404(web):
    image(web.project / "Images" / "a.png")
    response = rename(web, "a.png", "CON")
    assert response.status_code == 400 and "This file name is not allowed: no" in response.text
    assert rename(web, "gone.png", "x").status_code == 404
    assert rename(web, "../a.png", "x").status_code == 404
    assert rename(web, "a.png", "x", path="Inbox").status_code == 403


# --- target folders ---------------------------------------------------------------------


def test_targets_fragment_lists_folders_of_chosen_project(web):
    (web.other / "Images" / "Shots").mkdir()
    response = web.client.get("/gallery/targets", params={"target_project": "Other"})
    assert response.status_code == 200
    assert '<option value="Images/Shots">Images/Shots</option>' in response.text
    assert '<option value="">(top level)</option>' in response.text
    assert "Inbox" not in response.text and "_meta" not in response.text


def test_targets_fragment_unknown_project_is_404(web):
    assert web.client.get("/gallery/targets", params={"target_project": "Nope"}).status_code == 404
    assert web.client.get("/gallery/targets", params={"target_project": "../Film"}).status_code == 404


def test_move_refuses_foreign_origin(web):
    image(web.project / "References" / "a.png")
    assert move(web, ["a.png"], headers={"Origin": "https://evil.example"}).status_code == 403
    assert rename(web, "a.png", "b", path="References", headers={"Origin": "https://evil.example"}).status_code == 403
    assert listing(web.project / "References") == ["a.png"]


# --- file system errors -----------------------------------------------------------------

FS_ERROR_DE = "Das Dateisystem hat die Änderung abgelehnt"


def refuse(monkeypatch, attribute):
    def refused(*args, **kwargs):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(f"visuai_atelier.web.gallery_actions.{attribute}", refused)


def test_file_system_error_when_moving_is_explained(web, monkeypatch):
    image(web.project / "References" / "a.png")
    german(web)
    refuse(monkeypatch, "move_images")
    response = move(web, ["a.png"])
    assert response.status_code == 500
    assert FS_ERROR_DE in response.text


def test_file_system_error_when_renaming_creating_or_uploading_is_explained(web, monkeypatch):
    image(web.project / "Images" / "a.png")
    for attribute in ("rename_image", "create_folder", "place_without_overwrite"):
        refuse(monkeypatch, attribute)
    responses = [
        rename(web, "a.png", "b"),
        web.client.post("/projects/Film/gallery/folder", data={"path": "", "folder_name": "x"}),
        web.client.post("/projects/Film/gallery/upload?path=Images", files=[("files", ("c.png", png_bytes(), "image/png"))]),
    ]
    for response in responses:
        assert response.status_code == 500
        assert "The file system refused the change" in response.text
    assert listing(web.project / "Images") == ["a.png"]


def test_an_upload_refused_while_placing_says_how_many_files_came(web, monkeypatch):
    place, placed = gallery_actions.place_without_overwrite, []

    def flaky(*args):
        if len(placed) == 2:
            raise PermissionError(13, "Permission denied")
        placed.append(place(*args))
        return placed[-1]

    monkeypatch.setattr(gallery_actions, "place_without_overwrite", flaky)
    files = [("files", (f"{name}.png", png_bytes(), "image/png")) for name in "abc"]
    response = web.client.post("/projects/Film/gallery/upload?path=Images", files=files)
    assert response.status_code == 500
    assert "Files uploaded: 2 of 3. The file system refused the rest" in response.text
    assert "Nothing was uploaded" not in response.text
    assert listing(web.project / "Images") == ["a.png", "b.png"]


def test_missing_length_has_its_own_message(web):
    def body():
        yield b"--x\r\n"

    response = web.client.post("/projects/Film/gallery/upload?path=Images", content=body(),
                               headers={"content-type": "multipart/form-data; boundary=x"})
    assert response.status_code == 411
    assert "did not send the size of the upload" in response.text


# --- delete into the trash ----------------------------------------------------------------

TRASH_DAY = "_trash/2026-12-17"  # the test clock's day


def delete(web, names, path="References", **kwargs):
    return web.client.post("/projects/Film/gallery/delete", data={"path": path, "names": names}, **kwargs)


def test_gallery_shows_delete_controls(web):
    image(web.project / "References" / ODD)
    page = web.client.get("/projects/Film/gallery?path=References").text
    tools = re.search(r'<div class="tile-tools">(.*?)</div>', page, re.S)
    assert tools, "no icons over the image"
    form = re.search(r'<form class="delete"[^>]*>(.*?)</form>', tools.group(1), re.S)
    assert form, "no delete form over the image"
    assert ('<form class="delete" method="post" action="/projects/Film/gallery/delete" '
            'data-confirm="Move F1 face #2 &amp; 100%.png to the trash?" data-confirm-yes="Delete">') in form.group(0)
    assert '<input type="hidden" name="path" value="References">' in form.group(1)
    assert '<input type="hidden" name="names" value="F1 face #2 &amp; 100%.png">' in form.group(1)
    assert ('<button type="submit" class="icon danger" title="Delete" '
            'aria-label="Delete: F1 face #2 &amp; 100%.png"><svg') in form.group(1)
    bar = re.search(r'<form id="move-form".*?</form>', page, re.S).group(0)
    assert re.search(r'<button type="submit" class="btn btn-danger" formaction="/projects/Film/gallery/delete"\s+'
                     r'data-confirm-selected="Move the selection \(\{count\}\) to the trash\?" data-confirm-yes="Delete">'
                     r'Delete</button>', bar)


def test_pages_ask_in_a_dialog_with_the_focus_on_cancel(web):
    page = web.client.get("/projects/Film/gallery").text
    dialog = re.search(r'<dialog id="confirm-dialog"[^>]*>(.*?)</dialog>', page, re.S)
    assert dialog, "no question dialog"
    assert '<button type="button" class="confirm-no" autofocus>Cancel</button>' in dialog.group(1)
    assert '<button type="button" class="confirm-yes">Delete</button>' in dialog.group(1)
    assert f'<script src="/static/confirm.js?v={__version__}" defer></script>' in page
    script = (Path(__file__).parents[1] / "src/visuai_atelier/web/static/confirm.js").read_text()
    assert "showModal" in script and "data-confirm" in script
    assert "window.confirm" not in (Path(__file__).parents[1] / "src/visuai_atelier/web/static/files.js").read_text()


def test_inbox_has_no_delete_controls(web):
    image(web.project / "Inbox" / "a.png")
    page = web.client.get("/projects/Film/gallery?path=Inbox").text
    assert "/gallery/delete" not in page


def test_delete_redirects_and_reports(web):
    image(web.project / "References" / "a.png")
    response = delete(web, ["a.png"], follow_redirects=False)
    assert response.status_code == 303
    location = response.headers["location"]
    assert location.startswith("/projects/Film/gallery?path=References&")
    assert "done=delete" in location and "count=1" in location
    assert listing(web.project / "References") == []
    assert (web.project / TRASH_DAY / "References" / "a.png").is_file()
    page = web.client.get(location).text
    assert re.search(r"<p>\s*Moved to the trash: 1\.\s*</p>", page)
    assert 'value="a.png"' not in page


def test_delete_reports_trash_ids(web):
    image(web.project / "References" / "a.png")
    image(web.project / "References" / "b.png")
    response = delete(web, ["a.png", "b.png"], follow_redirects=False)
    location = response.headers["location"]
    assert "&undo=1&undo=2" in location
    page = web.client.get(location).text
    undo = re.search(r'<form [^>]*action="/projects/Film/trash/restore"[^>]*>(.*?)</form>', page, re.S)
    assert undo, "no undo form in the notice"
    assert re.findall(r'<input type="hidden" name="ids" value="(\d+)">', undo.group(1)) == ["1", "2"]
    assert '<input type="hidden" name="next" value="/projects/Film/gallery?path=References">' in undo.group(1)
    assert ">Undo</button>" in undo.group(1)


def test_delete_offers_no_undo_for_very_many_images(web):
    from visuai_atelier.web.gallery_actions import UNDO_IDS

    names = [f"n{i:03d}.png" for i in range(UNDO_IDS + 1)]
    for name in names:
        image(web.project / "References" / name)
    location = delete(web, names, follow_redirects=False).headers["location"]
    assert "undo=" not in location
    assert "/trash/restore" not in web.client.get(location).text


def test_delete_from_the_move_bar_ignores_the_target_fields(web):
    image(web.project / "References" / "a.png")
    image(web.project / "References" / "b.png")
    response = web.client.post("/projects/Film/gallery/delete", data={
        "path": "References", "names": ["a.png", "b.png"], "target_project": "Other", "target_path": "Images"})
    assert "Moved to the trash: 2." in response.text
    assert listing(web.project / TRASH_DAY / "References") == ["a.png", "b.png"]
    assert listing(web.other / "Images") == []


def test_delete_reports_missing_names(web):
    image(web.project / "References" / ODD)
    response = delete(web, [ODD, "gone #1.png"])
    assert "Moved to the trash: 1." in response.text
    assert "Not found: gone #1.png" in response.text
    assert (web.project / TRASH_DAY / "References" / ODD).is_file()
    page = delete(web, ["gone.png"]).text
    notice = re.search(r'<div class="notice" role="status">\s*<p>(.*?)</p>', page, re.S).group(1)
    assert " ".join(notice.split()) == "Not found: gone.png"


def test_delete_report_caps_long_lists(web):
    response = delete(web, [f"n{i:02d}.png" for i in range(25)], follow_redirects=False)
    location = response.headers["location"]
    assert location.count("missing=") == 20 and "more=5" in location
    assert "and 5 more" in web.client.get(location).text


def test_delete_nothing_selected_is_400(web):
    response = delete(web, [])
    assert response.status_code == 400 and "Select at least one file." in response.text


@pytest.mark.parametrize("path,status", [("Inbox", 403), ("_meta", 404), ("_trash", 404), ("../Other", 404)])
def test_delete_from_inbox_or_hidden_folders_is_refused(web, path, status):
    image(web.project / "Inbox" / "a.png")
    image(web.project / "_trash" / "a.png")
    assert delete(web, ["a.png"], path=path).status_code == status
    assert listing(web.project / "Inbox") == ["a.png"] and listing(web.project / "_trash") == ["a.png"]


def test_delete_unknown_project_is_404(web):
    response = web.client.post("/projects/Nope/gallery/delete", data={"path": "Images", "names": ["a.png"]})
    assert response.status_code == 404


def test_delete_refuses_foreign_origin(web):
    image(web.project / "References" / "a.png")
    assert delete(web, ["a.png"], headers={"Origin": "https://evil.example"}).status_code == 403
    assert listing(web.project / "References") == ["a.png"]


def test_delete_file_system_error_is_explained(web, monkeypatch):
    image(web.project / "References" / "a.png")
    refuse(monkeypatch, "delete_images")
    german(web)
    response = delete(web, ["a.png"])
    assert response.status_code == 500 and FS_ERROR_DE in response.text


@pytest.mark.parametrize("lang,button,confirm,done", [
    ("de", "Löschen", "a.png in den Papierkorb legen?", "In den Papierkorb gelegt: 1."),
    ("tr", "Sil", "a.png çöp kutusuna taşınsın mı?", "Çöp kutusuna taşınan: 1."),
])
def test_delete_texts_translated(web, lang, button, confirm, done):
    image(web.project / "References" / "a.png")
    image(web.project / "References" / "b.png")
    web.client.post("/language", data={"lang": lang})
    page = web.client.get("/projects/Film/gallery?path=References").text
    assert f'title="{button}"' in page and f'data-confirm="{confirm}"' in page
    assert f'<button type="button" class="confirm-yes">{button}</button>' in page
    assert done in delete(web, ["a.png"]).text



@pytest.mark.parametrize("lang,cancel", [("de", "Abbrechen"), ("tr", "Vazgeç"), ("en", "Cancel")])
def test_question_dialog_translated(web, lang, cancel):
    web.client.post("/language", data={"lang": lang})
    assert f'<button type="button" class="confirm-no" autofocus>{cancel}</button>' in web.client.get("/").text


# --- filter and page of the gallery after an action ----------------------------------------


def referer(path, extra=""):
    return {"referer": f"http://testserver/projects/Film/gallery?path={path}{extra}"}


def test_actions_keep_filter_and_page_of_the_gallery(web):
    for name in ("a.png", "b.png", "c.png"):
        image(web.project / "References" / name)
    image(web.project / "Images" / "x.png")
    view = referer("References", "&q=png&page=2")
    renamed = rename(web, "a.png", "d", path="References", headers=view, follow_redirects=False)
    deleted = delete(web, ["b.png"], headers=view, follow_redirects=False)
    moved = move(web, ["c.png"], headers=view, follow_redirects=False)
    for response in (renamed, deleted, moved):
        assert response.status_code == 303
        assert "path=References&q=png&page=2&done=" in response.headers["location"]
    other = rename(web, "x.png", "y", headers=referer("References", "&q=png&page=2"), follow_redirects=False)
    assert "q=" not in other.headers["location"] and "page=" not in other.headers["location"]


def test_actions_ignore_a_referer_from_another_origin(web):
    image(web.project / "Images" / "a.png")
    headers = {"referer": "http://elsewhere/projects/Film/gallery?path=Images&q=a&page=2"}
    response = rename(web, "a.png", "b", headers=headers, follow_redirects=False)
    assert response.headers["location"] == "/projects/Film/gallery?path=Images&done=rename&item=b.png"


def test_undo_returns_to_the_same_page(web):
    for number in range(27):
        image(web.project / "References" / f"{number:02}.png")
    image(web.project / "References" / "a.png")
    web.client.get("/projects/Film/gallery?path=References&size=25")
    location = delete(web, ["a.png"], headers=referer("References", "&page=2"), follow_redirects=False).headers["location"]
    page = web.client.get(location).text
    assert '<input type="hidden" name="next" value="/projects/Film/gallery?path=References&amp;page=2">' in page


def test_rename_to_the_same_name_reports_nothing(web):
    image(web.project / "Images" / "a.png")
    response = rename(web, "a.png", "a.png", follow_redirects=False)
    assert response.headers["location"] == "/projects/Film/gallery?path=Images"
    assert listing(web.project / "Images") == ["a.png"]


def test_refusals_keep_filter_and_page_of_the_gallery(web):
    for number in range(27):
        image(web.project / "References" / f"{number:02}.png")
    web.client.get("/projects/Film/gallery?path=References&size=25")
    response = rename(web, "00.png", "01", path="References", headers=referer("References", "&q=png&page=2"))
    assert response.status_code == 409
    assert 'id="gallery-search" name="q" value="png"' in response.text
    assert '&amp;page=2" aria-current="page">2</a>' in response.text
    # the page answers a POST; gallery scripts load the shown page again from this address
    assert '<div id="gallery-results" data-url="/projects/Film/gallery?path=References&amp;q=png&amp;page=2">' in response.text


def test_actions_on_a_subfolder_section_return_to_the_shown_folder(web):
    image(web.project / "References" / "a.png")
    image(web.project / "References" / "Faces" / "f.png")
    view = referer("References", "&q=png&page=1")
    renamed = rename(web, "f.png", "g", path="References/Faces", headers=view, follow_redirects=False)
    assert renamed.headers["location"] == "/projects/Film/gallery?path=References&q=png&page=1&done=rename&item=g.png"
    refused = rename(web, "g.png", "../x", path="References/Faces", headers=view)
    assert refused.status_code == 400 and 'id="gallery-search" name="q" value="png"' in refused.text
    assert "<title>" in refused.text and "References / Faces" not in refused.text.split("<h1", 1)[1].split("</h1>", 1)[0]
