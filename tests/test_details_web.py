import json
import re
from types import SimpleNamespace

import pytest
from PIL import Image

from visuai_atelier import __version__
from visuai_atelier.fileops import list_trash
from visuai_atelier.web.deps import file_size

from .conftest import make_clip
from .test_generate_web import JSON, form, generate, png_bytes, wait_final, web  # noqa: F401
from .test_storage_web import put


def test_details_of_a_result_show_prompt_and_actions(web):
    job_id = generate(web, prompt="F1 at the harbour")
    wait_final(web.app, job_id)
    [inbox] = [p for p in (web.project / "Inbox").iterdir() if p.suffix == ".png"]
    response = web.client.get("/projects/Film/details", params={"path": f"Inbox/{inbox.name}"})
    assert response.status_code == 200
    assert "F1 at the harbour" in response.text
    assert "gpt-image-2.6" in response.text
    assert f"/projects/Film/generate?from={job_id}" in response.text
    assert f'data-use-reference="Inbox/{inbox.name}"' in response.text
    assert "<dd>Quality: max · Complexity: high</dd>" in response.text  # names as on the job page
    web.client.post("/language", data={"lang": "de"})
    german = web.client.get("/projects/Film/details", params={"path": f"Inbox/{inbox.name}"}).text
    assert "<dd>Qualität: max · Komplexität: high</dd>" in german
    assert "<html" not in response.text


def test_details_of_an_upload_have_no_job_link(web):
    response = web.client.get("/projects/Film/details", params={"path": "References/sheet.png"})
    assert response.status_code == 200
    assert "?from=" not in response.text
    assert "16 × 16" in response.text
    assert 'data-use-reference="References/sheet.png"' in response.text


@pytest.mark.parametrize("lang, file, ordered, unit", [("en", "0.5 s · 24 fps", "480p · 5 s", "s"),
                                                       ("tr", "0,5 sn · 24 fps", "480p · 5 sn", "sn")])
def test_seconds_have_the_turkish_unit(web, lang, file, ordered, unit):
    make_clip(web.project / "Shots" / "S01.mp4", frames=12)
    (web.project / "_meta" / "S01.json").write_text(json.dumps(
        {"saved_path": "Shots/S01.mp4", "prompt": "Waves", "model_id": "seedance-2.6", "tier": "480p", "duration": 5}))
    web.client.post("/language", data={"lang": lang})
    panel = web.client.get("/projects/Film/details", params={"path": "Shots/S01.mp4"}).text
    assert f"{file} ·" in panel and f"{ordered}</dd>" in panel
    page = web.client.get("/projects/Film/generate?mode=video").text
    assert f'data-seconds="{unit}"' in page and f'<span class="muted">{unit}</span>' in page


@pytest.mark.parametrize("lang,label,this,last", [
    ("en", "Save:", ("Save this frame", "This frame"), ("Save last frame", "Last frame")),
    ("de", "Frame speichern:", ("Diesen Frame speichern", "Diesen"), ("Letzten Frame speichern", "Letzten")),
    ("tr", "Kaydet:", ("Bu kareyi kaydet", "Bu kare"), ("Son kareyi kaydet", "Son kare"))])
def test_the_buttons_that_save_a_frame(web, lang, label, this, last):
    make_clip(web.project / "Shots" / "S01.mp4", size=(1440, 1080), frames=2)
    web.client.post("/language", data={"lang": lang})
    panel = web.client.get("/projects/Film/details", params={"path": "Shots/S01.mp4"}).text
    assert f">{label}</span>" in panel
    assert re.findall(r'data-frame-save="\w+" aria-label="([^"]+)">([^<]+)<', panel) == [this, last]


def test_a_small_clip_has_the_counter_but_no_buttons_to_save(web):
    make_clip(web.project / "Shots" / "S01.mp4", size=(1280, 720), frames=2)
    panel = web.client.get("/projects/Film/details", params={"path": "Shots/S01.mp4"}).text
    assert panel.count("data-frame-step") == 2 and "clip-time" in panel
    assert "data-frame-save" not in panel and "Save:" not in panel and "Frames can be saved from 1080p on." in panel


@pytest.mark.parametrize("codec, text", [
    ("libvpx-vp9", "This browser does not play the clip (vp9). Download the file."),
    ("libx265", "This browser does not play the clip (H.265). Open the Atelier in Chrome or download the file.")])
def test_only_h265_is_sent_to_chrome(web, codec, text):
    make_clip(web.project / "Shots" / "S01.mp4", frames=2, codec=codec)
    panel = web.client.get("/projects/Film/details", params={"path": "Shots/S01.mp4"}).text
    assert f'<p class="error clip-unplayable" hidden>{text}</p>' in panel


@pytest.mark.parametrize("path", ["../x.png", "_meta/a.json", "_meta/a.png", "References/../../x.png",
                                  "References/missing.png", "References/sheet.txt", "", "/etc/passwd"])
def test_details_refuse_paths_outside(web, path):
    (web.project / "_meta").mkdir(exist_ok=True)
    (web.project / "_meta" / "a.png").write_bytes(png_bytes())
    assert web.client.get("/projects/Film/details", params={"path": path}).status_code == 404


def file_details(web, path, **params):
    return web.client.get("/projects/Film/details", params={"path": path, **params})


@pytest.mark.parametrize("name, stem, limit, line", [
    ("Take 1.WAV", "Take 1", 60, "WAV · 2.0\u00a0KB"), ("Notes.md", "Notes", 61, "MD · 2.0\u00a0KB"),
    ("Plan.pdf", "Plan", 60, "PDF · 2.0\u00a0KB"), ("Notes of 3. May", "Notes of 3. May", 64, "2.0\u00a0KB")])
def test_details_of_audio_and_text(web, name, stem, limit, line):
    put(web.project, f"Extras/Ton/{name}", b"x" * 2048)
    assert file_details(web, f"Extras/Ton/{name}").status_code == 404
    web.app.state.db.set_setting("ui.storage_folders", {"Extras": ["audio", "text"]})
    response = file_details(web, f"Extras/Ton/{name}", **{"from": "gallery"})
    assert response.status_code == 200
    panel = response.text
    assert f'<span class="details-name-text">{name}</span>' in panel and "<dd>Extras/Ton</dd>" in panel
    assert f"<dt>File</dt><dd>{line}</dd>" in panel and "×" not in panel and "None" not in panel
    assert f'<input name="new_name" value="{stem}" required maxlength="{limit}"' in panel
    assert "data-use-reference" not in panel and "mode=video" not in panel and "clip-tools" not in panel


@pytest.mark.parametrize("name", ["a.png", "a.mp4", "a.MOV"])
def test_details_of_a_damaged_image_or_clip(web, name):
    """Only a storage folder has them: a clip may still be on its way there."""
    put(web.project, f"Extras/{name}", b"x" * 2048)
    assert file_details(web, f"Extras/{name}").status_code == 404
    web.app.state.db.set_setting("ui.storage_folders", {"Extras": ["other"]})
    response = file_details(web, f"Extras/{name}")
    assert response.status_code == 200
    panel, kind = response.text, name.partition(".")[2].upper()
    assert f"<dt>File</dt><dd>{kind} · 2.0\u00a0KB</dd>" in panel and "data-rename-open" in panel
    assert "data-use-reference" not in panel and "mode=video" not in panel and "clip-tools" not in panel
    web.client.post("/projects/Film/images/delete", data={"path": f"Extras/{name}"}, headers=JSON)
    [item] = list_trash(web.settings, web.app.state.db, "Film", web.clock())
    assert file_details(web, item.trash_path, **{"from": "trash"}).status_code == 200


def test_details_show_no_file_that_a_storage_folder_hides(web, tmp_path):
    web.app.state.db.set_setting("ui.storage_folders", {"Extras": ["text"]})
    for path in ("Extras/_old/a.txt", "Extras/.a.txt", "Extras/Thumbs.db", "_meta/a.txt", "Shots/a.txt", "a.txt"):
        put(web.project, path)
        assert file_details(web, path).status_code == 404, path
    (web.project / "Extras" / "link.txt").symlink_to(web.project / "Shots" / "a.txt")
    (web.project / "Extras" / "out.txt").symlink_to(put(tmp_path, "outside.txt"))
    for path in ("Extras/link.txt", "Extras/out.txt", "Extras/a\0.txt", "Extras/../Shots/a.txt", "Extras/_old"):
        assert file_details(web, path).status_code == 404, path


def test_details_unknown_project(web):
    assert web.client.get("/projects/Nope/details", params={"path": "a.png"}).status_code == 404


def lightbox(page: str) -> str:
    start = page.index('<dialog id="lightbox"')
    return page[start:page.index("</dialog>", start)]


@pytest.mark.parametrize("path", ["/projects", "/settings"])
def test_lightbox_dialog_is_on_every_page(client, path):
    page = client.get(path).text
    dialog = lightbox(page)
    assert 'id="lightbox-details"' in dialog
    assert re.search(r'<a class="icon lightbox-download"[^>]* download[ >]', dialog)
    assert re.search(r'<button type="button" class="icon danger lightbox-delete"[^>]* hidden[ >]', dialog)
    assert f'<script src="/static/lightbox.js?v={__version__}" defer></script>' in page
    assert client.get("/static/lightbox.js").status_code == 200


def test_library_tiles_open_the_lightbox(web):
    page = web.client.get("/projects/Film/generate").text
    library = page[page.index('<aside class="library'):page.index("</aside>")]
    recent = web.client.get("/projects/Film/library", params={"view": "recent"}).text
    links = re.findall(r'<a [^>]*data-lightbox="[^"]*"[^>]*>', library + recent)
    assert len(links) == 2  # sheet.png under References and under Recent
    for link in links:
        assert 'href="/files/Film/References/sheet.png"' in link
        assert 'data-src="/files/Film/References/sheet.png"' in link
        assert 'data-details="/projects/Film/details?path=References/sheet.png"' in link
        assert 'data-delete="/projects/Film/images/delete"' in link


def test_library_inbox_images_cannot_be_deleted_from_the_lightbox(web):
    wait_final(web.app, generate(web))
    recent = web.client.get("/projects/Film/library", params={"view": "recent"}).text
    link = re.search(r'<a [^>]*href="/files/Film/Inbox/[^"]*"[^>]*>', recent).group(0)
    assert "data-lightbox=" in link and "data-delete" not in link


def test_delete_route_moves_one_image_into_the_trash(web):
    response = web.client.post("/projects/Film/images/delete", data={"path": "References/sheet.png"},
                               headers={"Accept": "application/json"})
    assert not (web.project / "References" / "sheet.png").exists()
    [item] = list_trash(web.settings, web.app.state.db, "Film", web.clock())
    assert (item.folder, item.name) == ("References", "sheet.png")
    assert response.status_code == 200 and response.json() == {"undo": [item.id]}


def test_delete_route_without_json_redirects_to_the_folder(web):
    response = web.client.post("/projects/Film/images/delete", data={"path": "References/sheet.png"},
                               follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"].startswith("/projects/Film/gallery?path=References&done=delete")
    assert response.headers["location"].endswith("&undo=1")
    assert list_trash(web.settings, web.app.state.db, "Film", web.clock())


@pytest.mark.parametrize("project,path", [("Nope", "References/sheet.png"), ("Film", "References/missing.png"),
                                          ("Film", ""), ("Film", "../sheet.png"), ("Film", "References/../../x.png")])
def test_delete_route_unknown_project_or_path_is_404(web, project, path):
    response = web.client.post(f"/projects/{project}/images/delete", data={"path": path},
                               headers={"Accept": "application/json"})
    assert response.status_code == 404
    assert (web.project / "References" / "sheet.png").exists()


@pytest.mark.parametrize("path", ["References/missing.png", "Gone/sheet.png"])
def test_deleting_an_image_that_is_gone_answers_with_a_text(web, path):
    response = web.client.post("/projects/Film/images/delete", data={"path": path}, headers=JSON)
    assert response.status_code == 404
    assert response.json() == {"error": "This file is no longer in the folder."}


def test_delete_route_refuses_the_inbox_with_a_text(web):
    inbox = wait_final(web.app, generate(web))["results"][0]["inbox_path"]
    response = web.client.post("/projects/Film/images/delete", data={"path": inbox},
                               headers={"Accept": "application/json"})
    assert response.status_code == 403
    assert response.json() == {"error": "The Inbox cannot be changed in the gallery. Use the Inbox page."}
    assert (web.project / inbox).exists()


def test_discard_with_json_answers_the_trash_id(web):
    result = wait_final(web.app, generate(web))["results"][0]
    response = web.client.post(f"/results/{result['id']}/discard", headers={"Accept": "application/json"})
    [item] = list_trash(web.settings, web.app.state.db, "Film", web.clock())
    assert response.status_code == 200 and response.json() == {"undo": [item.id]}
    assert not (web.project / result["inbox_path"]).exists()
    again = web.client.post(f"/results/{result['id']}/discard", headers={"Accept": "application/json"})
    assert again.status_code == 400 and again.json()["error"]


def keep_as(filename: str) -> dict:
    return {"target": "Images", "filename": filename}


@pytest.fixture
def places(web):
    """A saved result with references, a result in the Inbox and a deleted result in the trash."""
    saved_job = generate(web, references=["References/sheet.png"])
    saved = wait_final(web.app, saved_job)["results"][0]
    web.client.post(f"/results/{saved['id']}/save", data=keep_as("F1_v1.png"))
    inbox_job = generate(web, client_token="tok-2", prompt="Still in the inbox")
    inbox = wait_final(web.app, inbox_job)["results"][0]
    deleted = wait_final(web.app, generate(web, client_token="tok-3", prompt="Deleted at dawn"))["results"][0]
    web.client.post(f"/results/{deleted['id']}/save", data=keep_as("F1_v2.png"))
    web.client.post("/projects/Film/images/delete", data={"path": "Images/F1_v2.png"}, headers=JSON)
    [trashed] = list_trash(web.settings, web.app.state.db, "Film", web.clock())
    return SimpleNamespace(web=web, saved_job=saved_job, saved="Images/F1_v1.png", inbox_job=inbox_job,
                           inbox=inbox["inbox_path"], trashed=trashed.trash_path)


TILE = re.compile(r'<(figure|label)\b[^>]*\bclass="tile(?: [^"]*)?"[^>]*>.*?</\1>', re.S)
TRIGGER = re.compile(r'<a\b[^>]*\bdata-lightbox="[^"]*"[^>]*>')


def attribute(tag: str, name: str) -> str | None:
    found = re.search(rf'\b{name}="([^"]*)"', tag)
    return None if found is None else found.group(1)


def test_every_image_tile_opens_the_lightbox(places):
    pages = [
        ("/projects/Film/gallery", "gallery"),
        ("/projects/Film/gallery?path=Inbox", "gallery"),
        ("/projects/Film/inbox", "inbox"),
        (f"/jobs/{places.saved_job}", "job"),  # a saved result and a reference
        (f"/jobs/{places.inbox_job}", "job"),  # a result in the Inbox
        ("/projects/Film/trash", "trash"),
        ("/projects/Film/generate", None),  # the library
    ]
    for url, place in pages:
        page = places.web.client.get(url).text
        tiles = [tile.group(0) for tile in TILE.finditer(page) if "<img" in tile.group(0)]
        assert tiles, url
        for tile in tiles:
            triggers = TRIGGER.findall(tile)
            assert triggers, (url, tile)
            thumb = attribute(tile[tile.index("<img"):], "src")
            assert all(attribute(trigger, "data-src") == thumb.replace("/thumbs/", "/files/", 1)
                       for trigger in triggers), (url, tile)
        for trigger in TRIGGER.findall(page):
            details = attribute(trigger, "data-details")
            assert attribute(trigger, "data-src") and details, (url, trigger)
            assert details.startswith("/projects/Film/details?path=")
            assert ("&amp;from=" not in details) if place is None else details.endswith(f"&amp;from={place}"), url


def actions(panel: str) -> set[str]:
    """The actions a details panel offers."""
    found = {
        "reference": "data-use-reference=" in panel,
        "start": 'href="/projects/Film/generate?mode=video&amp;start=' in panel,
        "repeat": "/projects/Film/generate?from=" in panel,
        "keep": re.search(r'hx-post="/results/[^"]+/save"', panel) is not None,
        "discard": "/discard" in panel,
        "download": re.search(r"\bdownload\b", panel) is not None,
    }
    return {name for name, offered in found.items() if offered}


def test_details_actions_depend_on_the_place(places):
    client = places.web.client
    cases = [
        (places.saved, None, {"reference", "start", "repeat"}),
        (places.saved, "gallery", {"reference", "start", "repeat"}),
        ("References/sheet.png", "gallery", {"reference", "start"}),
        (places.inbox, None, {"reference", "start", "repeat"}),
        (places.inbox, "gallery", {"reference", "start", "repeat"}),
        (places.saved, "job", {"reference", "start", "repeat"}),
        (places.inbox, "job", {"reference", "start", "repeat"}),
        ("References/sheet.png", "job", {"reference", "start"}),
        (places.inbox, "inbox", {"keep", "discard", "reference", "start", "repeat"}),
        (places.trashed, "trash", set()),
    ]
    for path, place, expected in cases:
        params = {"path": path} | ({"from": place} if place else {})
        response = client.get("/projects/Film/details", params=params)
        assert response.status_code == 200, (path, place)
        assert actions(response.text) == expected, (path, place)
    trash_panel = client.get("/projects/Film/details", params={"path": places.trashed, "from": "trash"}).text
    assert "Deleted at dawn" in trash_panel  # its description, read from the trash
    assert '<span class="details-name-text">F1_v2.png</span>' in trash_panel and "<dd>Images</dd>" in trash_panel  # where it came from
    for place in (None, "gallery", "inbox", "job"):
        params = {"path": places.trashed} | ({"from": place} if place else {})
        assert client.get("/projects/Film/details", params=params).status_code == 404, place


def test_the_job_page_links_to_the_inbox_instead_of_itself(places):
    def links(path: str, page: str) -> tuple[bool, bool]:
        """Whether the details, opened on this page, link to the job and to the inbox."""
        answer = places.web.client.get("/projects/Film/details", params={"path": path, "from": "job"},
                                headers={"HX-Request": "true", "HX-Current-URL": f"https://atelier.example.com{page}"})
        return ">Open job</a>" in answer.text, '<a class="btn" href="/projects/Film/inbox">' in answer.text

    assert links(places.inbox, f"/jobs/{places.inbox_job}") == (False, True)
    assert links(places.saved, f"/jobs/{places.saved_job}?x=1") == (False, False)
    assert links(places.saved, f"/jobs/{places.inbox_job}") == (True, False)  # a reference made by another job
    assert links(places.saved, "/projects/Film/gallery") == (True, False)


@pytest.mark.parametrize("path", ["References/sheet.png", "_trash", "_trash/{day}", "_trash/{day}/_meta/a.png",
                                  "_trash/../References/sheet.png", "_trash/{day}/../../References/sheet.png",
                                  "_trash/{day}/References/missing.png", "_trash/{day}/Images/stray.png",
                                  "_TRASH/{day}/References/sheet.png", "_meta/a.png", "../x.png", "/etc/passwd"])
def test_details_from_the_trash_only_show_listed_trash_images(web, path):
    web.client.post("/projects/Film/images/delete", data={"path": "References/sheet.png"}, headers=JSON)
    [item] = list_trash(web.settings, web.app.state.db, "Film", web.clock())
    day = item.trash_path.split("/")[1]
    trash_day = web.project / "_trash" / day
    for folder in (trash_day / "_meta", trash_day / "Images", web.project / "_meta"):
        folder.mkdir(parents=True, exist_ok=True)
    (trash_day / "_meta" / "a.png").write_bytes(png_bytes())
    (web.project / "_meta" / "a.png").write_bytes(png_bytes())
    (trash_day / "Images" / "stray.png").write_bytes(png_bytes())  # not in the trash list
    (web.project / "References" / "sheet.png").write_bytes(png_bytes())
    listed = web.client.get("/projects/Film/details", params={"path": item.trash_path, "from": "trash"})
    assert listed.status_code == 200
    response = web.client.get("/projects/Film/details", params={"path": path.format(day=day), "from": "trash"})
    assert response.status_code == 404


def test_details_name_the_format_from_the_content_and_the_file_size(web):
    photo = web.project / "References" / "photo.png"
    Image.new("RGB", (400, 300), "green").save(photo, format="JPEG")
    kilobytes = f"{photo.stat().st_size / 1024:.1f}"
    panel = web.client.get("/projects/Film/details", params={"path": "References/photo.png"}).text
    assert f"<dt>File</dt><dd>400 × 300 · JPEG · {kilobytes}\u00a0KB</dd>" in panel
    web.client.post("/language", data={"lang": "de"})
    panel = web.client.get("/projects/Film/details", params={"path": "References/photo.png"}).text
    assert f"<dt>Datei</dt><dd>400 × 300 · JPEG · {kilobytes.replace('.', ',')}\u00a0KB</dd>" in panel


@pytest.mark.parametrize("size,lang,text", [
    (0, "en", "0 B"),
    (36, "de", "36 B"),
    (1023, "tr", "1023 B"),
    (1024, "tr", "1,0 KB"),
    (1536, "de", "1,5 KB"),
    (1_048_524, "en", "1023.9 KB"),  # the largest size shown in KB
    (1_048_525, "tr", "1,0 MB"),  # 1023.95 KB would round to 1024.0 KB
    (1_048_576, "en", "1.0 MB"),
    (1_258_291, "de", "1,2 MB"),
    (52_428_800, "en", "50.0 MB"),
    (1_073_689_395, "en", "1023.9 MB"),
    (1_073_689_396, "de", "1,0 GB"),  # 1023.95 MB
    (51_539_607_552, "tr", "48,0 GB"),
    (5 * 1024 ** 4, "en", "5120.0 GB"),
])
def test_file_size_counts_like_windows_explorer(size, lang, text):
    assert file_size(size, lang) == text.replace(" ", "\u00a0")  # number and unit stay in one line


# --- rename in the large view ------------------------------------------------------------


def test_details_offer_rename_in_a_managed_folder(web):
    panel = web.client.get("/projects/Film/details", params={"path": "References/sheet.png"}).text
    assert re.search(r'<button type="button" class="icon" data-rename-open title="Rename" aria-label="Rename"', panel)
    form = re.search(r'<form class="rename-inline" method="post" action="/projects/Film/gallery/rename"[^>]*>', panel)
    assert form and " hidden" in form.group(0)
    assert '<input type="hidden" name="path" value="References">' in panel
    assert '<input type="hidden" name="name" value="sheet.png">' in panel
    assert re.search(r'<input name="new_name" value="sheet" required maxlength="60"', panel)  # 64 with ".png"
    assert '<p class="rename-error" hidden></p>' in panel


def test_details_offer_no_rename_in_the_inbox_or_the_trash(places):
    client = places.web.client
    assert "data-rename-open" in client.get("/projects/Film/details", params={"path": places.saved}).text
    for params in ({"path": places.inbox, "from": "inbox"}, {"path": places.inbox},
                   {"path": places.trashed, "from": "trash"}):
        assert "data-rename-open" not in client.get("/projects/Film/details", params=params).text, params


def test_rename_answers_json_for_the_large_view(web):
    response = web.client.post("/projects/Film/gallery/rename", headers=JSON,
                               data={"path": "References", "name": "sheet.png", "new_name": "Hero.png"})
    assert response.status_code == 200
    assert response.json() == {"name": "Hero.png", "path": "References/Hero.png"}
    assert (web.project / "References" / "Hero.png").is_file()


def test_rename_refusals_answer_json(web):
    (web.project / "References" / "taken.png").write_bytes(png_bytes())
    taken = web.client.post("/projects/Film/gallery/rename", headers=JSON,
                            data={"path": "References", "name": "sheet.png", "new_name": "TAKEN"})
    assert taken.status_code == 409 and "TAKEN.png" in taken.json()["error"]
    invalid = web.client.post("/projects/Film/gallery/rename", headers=JSON,
                              data={"path": "References", "name": "sheet.png", "new_name": "a/b"})
    assert invalid.status_code == 400 and invalid.json()["error"]
    assert (web.project / "References" / "sheet.png").is_file()


def test_rename_names_the_length_limit_and_a_missing_image(web):
    rename = {"path": "References", "name": "sheet.png", "new_name": "x" * 61}
    long = web.client.post("/projects/Film/gallery/rename", headers=JSON, data=rename)
    assert long.status_code == 400 and long.json() == {"error": "The name may have at most 60 characters."}
    gone = web.client.post("/projects/Film/gallery/rename", headers=JSON, data=rename | {"name": "gone.png"})
    assert gone.status_code == 404 and gone.json() == {"error": "This file is no longer in the folder."}
