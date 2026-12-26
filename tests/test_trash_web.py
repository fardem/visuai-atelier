import re
import shutil
from types import SimpleNamespace

import pytest

from visuai_atelier.main import create_app
from visuai_atelier.projects import create_project

from .conftest import make_settings, signed_in
from .test_gallery_actions import image, listing
from .test_inbox import JOB, add_result
from .test_storage_web import put

DAY = "_trash/2026-12-17"  # the test clock's day


@pytest.fixture
def web(tmp_path, clock):
    settings = make_settings(tmp_path)
    project = create_project(settings, "Film")
    other = create_project(settings, "Other")
    app = create_app(settings, clock)
    with signed_in(app) as client:
        client.post("/projects/Film/select")
        yield SimpleNamespace(client=client, settings=settings, project=project, other=other, app=app)


def delete(web, names, path="References"):
    for name in names:
        image(web.project / path / name)
    response = web.client.post("/projects/Film/gallery/delete", data={"path": path, "names": names},
                               follow_redirects=False)
    assert response.status_code == 303


def tile(page, name):
    found = re.search(rf'<figure class="tile managed">(?:(?!</figure>).)*?{re.escape(name)}(?:(?!</figure>).)*</figure>',
                      page, re.S)
    assert found, f"no tile for {name}"
    return found.group(0)


def test_trash_page_lists_deleted_images(web):
    delete(web, ["a.png"])
    delete(web, ["S1.png"], path="Images")
    page = web.client.get("/projects/Film/trash").text
    assert page.index("S1.png") < page.index("a.png")  # newest first (same time: higher number first)
    a = tile(page, "a.png")
    assert f'src="/thumbs/Film/{DAY}/References/a.png"' in a
    assert "from References" in a and "30 days left" in a and "2026-12-17" in a
    assert 'action="/projects/Film/trash/1/restore"' in a
    assert 'action="/projects/Film/trash/1/discard"' in a
    assert 'data-confirm="Delete a.png for good? This cannot be undone."' in a
    assert "Deleted files stay here for 30 days" in page


def delete_files(web, *names):
    """Delete files of the storage folder Extras, the first one last."""
    web.app.state.db.set_setting("ui.storage_folders", {"Extras": ["other"]})
    for name in reversed(names):
        put(web.project, f"Extras/{name}", f"Text of {name}".encode())
        response = web.client.post("/projects/Film/gallery/delete", data={"path": "Extras", "names": name})
        assert response.status_code == 200


def test_files_without_a_picture_show_their_extension(web):
    delete_files(web, "Take.wav", "notes.txt", "plan.pdf", "page.html", "README")
    page = web.client.get("/projects/Film/trash").text
    for name, badge in (("Take.wav", "WAV"), ("notes.txt", "TXT"), ("plan.pdf", "PDF"), ("page.html", "HTML"),
                        ("README", "—")):
        file = tile(page, name)
        assert f">{badge}</span>" in file and "<img" not in file and "/thumbs/" not in file
        assert "/restore" in file and "/discard" in file
        assert ("data-lightbox" in file) == (name in ("Take.wav", "notes.txt")), name
        assert f'href="/files/Film/{DAY}/Extras/{name}"' not in file or name == "Take.wav", name
    delete(web, ["a.png"])
    a = tile(web.client.get("/projects/Film/trash").text, "a.png")
    assert "/thumbs/Film/" in a and "file-badge" not in a


def test_a_deleted_text_opens_from_the_trash(web):
    delete_files(web, "notes.txt", "Take.wav")
    web.app.state.db.set_setting("ui.storage_folders", {})  # the trash shows it all the same
    page = web.client.get("/projects/Film/trash").text
    path = f"{DAY}/Extras/notes.txt"
    file = tile(page, "notes.txt")
    link = re.search(r'<button type="button"[^>]* data-lightbox="trash"[^>]*>', file).group(0)
    assert 'data-kind="text"' in link and 'aria-label="notes.txt"' in link
    text = re.search(r'data-text="([^"]+)"', link).group(1)
    assert web.client.get(text).json() == {"text": "Text of notes.txt", "shortened": False}
    details = web.client.get(re.search(r'data-details="([^"]+)"', link).group(1).replace("&amp;", "&"))
    assert details.status_code == 200
    assert '<span class="details-name-text">notes.txt</span>' in details.text and "<dd>Extras</dd>" in details.text
    assert "TXT · 17\u00a0B" in details.text and "data-rename-open" not in details.text
    assert 'data-kind="audio"' in tile(page, "Take.wav")
    put(web.project, f"{DAY}/Extras/stray.txt")
    for params in ({"path": path}, {"path": f"{DAY}/Extras/stray.txt", "from": "trash"},
                   {"path": f"{DAY}/_meta/notes.txt", "from": "trash"}):
        assert web.client.get("/projects/Film/details", params=params).status_code == 404, params


def test_trash_page_empty(web):
    page = web.client.get("/projects/Film/trash").text
    assert "The trash is empty." in page


def test_trash_page_unknown_project_is_404(web):
    assert web.client.get("/projects/Nope/trash").status_code == 404


def test_restore_route_puts_the_image_back(web):
    delete(web, ["a.png"])
    response = web.client.post("/projects/Film/trash/1/restore", follow_redirects=False)
    assert response.status_code == 303
    location = response.headers["location"]
    assert location.startswith("/projects/Film/trash?") and "done=restore" in location
    assert listing(web.project / "References") == ["a.png"]
    page = web.client.get(location).text
    assert "Restored: References/a.png." in page
    assert 'href="/projects/Film/gallery?path=References"' in page
    assert "The trash is empty." in page


def test_discard_route_deletes_for_good(web):
    delete(web, ["a.png"])
    response = web.client.post("/projects/Film/trash/1/discard", follow_redirects=False)
    assert response.status_code == 303
    assert "Deleted for good: a.png." in web.client.get(response.headers["location"]).text
    assert not list((web.project / "_trash").rglob("*.png"))


@pytest.mark.parametrize("action", ["restore", "discard"])
@pytest.mark.parametrize("url", ["/projects/Film/trash/9/{}", "/projects/Other/trash/1/{}", "/projects/Nope/trash/1/{}",
                                 "/projects/Film/trash/x/{}"])
def test_unknown_trash_entries_are_404(web, action, url):
    delete(web, ["a.png"])
    assert web.client.post(url.format(action)).status_code in (404, 422)
    assert (web.project / DAY / "References" / "a.png").is_file()


def test_restore_of_an_image_gone_from_the_trash_is_explained(web):
    delete(web, ["a.png"])
    (web.project / DAY / "References" / "a.png").unlink()
    response = web.client.post("/projects/Film/trash/1/restore")
    assert response.status_code == 409
    assert "This file is no longer in the trash." in response.text


def test_trash_routes_refuse_foreign_origin(web):
    delete(web, ["a.png"])
    for action in ("restore", "discard"):
        response = web.client.post(f"/projects/Film/trash/1/{action}", headers={"Origin": "https://evil.example"})
        assert response.status_code == 403
    assert (web.project / DAY / "References" / "a.png").is_file()


def trash_link(page):
    return re.search(r'<a href="/projects/Film/trash">.*?</a>', page, re.S).group(0)


def test_gallery_links_to_the_trash_with_its_count(web):
    link = trash_link(web.client.get("/projects/Film/gallery").text)
    assert '<span class="tree-name">Trash</span><span class="tree-count trash-count">0</span>' in link
    delete(web, ["a.png", "b.png"])
    link = trash_link(web.client.get("/projects/Film/gallery?path=References").text)
    assert '<span class="tree-count trash-count">2</span>' in link


def test_one_day_left_is_singular(web, clock):
    delete(web, ["a.png"])
    clock.advance(days=29, hours=1)
    assert "1 day left" in web.client.get("/projects/Film/trash").text


@pytest.mark.parametrize("lang,texts", [
    ("de", ["Papierkorb", "aus References", "noch 30 Tage", "gelöscht am 2026-12-17", "Wiederherstellen",
            "a.png endgültig löschen? Das lässt sich nicht rückgängig machen."]),
    ("tr", ["Çöp kutusu", "References klasöründen", "30 gün kaldı", "Geri yükle",
            "a.png kalıcı olarak silinsin mi? Bu geri alınamaz."]),
])
def test_trash_texts_translated(web, lang, texts):
    delete(web, ["a.png"])
    web.client.post("/language", data={"lang": lang})
    page = web.client.get("/projects/Film/trash").text
    for text in texts:
        assert text in page, text


# --- restore several (Undo after deleting) ---------------------------------------------------


def test_restore_several(web):
    delete(web, ["a.png", "b.png"])
    response = web.client.post("/projects/Film/trash/restore", data={"ids": ["1", "2"]}, follow_redirects=False)
    assert response.status_code == 303
    location = response.headers["location"]
    assert location.startswith("/projects/Film/gallery?path=References&") and "done=restore" in location
    assert listing(web.project / "References") == ["a.png", "b.png"]
    assert "Restored: 2." in web.client.get(location).text
    assert '<figure class="tile' not in web.client.get("/projects/Film/trash").text


def test_restore_several_goes_to_next_with_the_message(web):
    delete(web, ["a.png"])
    response = web.client.post("/projects/Film/trash/restore",
                               data={"ids": "1", "next": "/projects/Film/gallery?path=Images"},
                               follow_redirects=False)
    assert response.headers["location"] == "/projects/Film/gallery?path=Images&done=restore&count=1"
    delete(web, ["b.png"])
    response = web.client.post("/projects/Film/trash/restore", data={"ids": "2", "next": "//evil.example/x"},
                               follow_redirects=False)
    assert response.headers["location"].startswith("/?")


def test_restore_several_with_an_unknown_id_restores_nothing(web):
    delete(web, ["a.png", "b.png"])
    for ids in (["1", "9"], ["1", "x"], []):
        response = web.client.post("/projects/Film/trash/restore", data={"ids": ids})
        assert response.status_code == 404
        assert "This file is no longer in the trash." in response.text and tile(response.text, "a.png")
    assert listing(web.project / DAY / "References") == ["a.png", "b.png"]
    assert web.client.post("/projects/Other/trash/restore", data={"ids": ["1"]}).status_code == 404
    assert listing(web.project / DAY / "References") == ["a.png", "b.png"]


def test_restore_several_answers_json(web):
    delete(web, ["a.png", "b.png"])
    response = web.client.post("/projects/Film/trash/restore", data={"ids": ["2", "1"]},
                               headers={"Accept": "application/json"})
    assert response.status_code == 200 and response.json() == {"restored": 2, "names": ["b.png", "a.png"]}
    again = web.client.post("/projects/Film/trash/restore", data={"ids": ["1"]}, headers={"Accept": "application/json"})
    assert again.status_code == 404
    assert again.json() == {"error": "This file is no longer in the trash."}


def test_restore_names_the_file_under_its_new_name(web):
    delete(web, ["a.png"])
    image(web.project / "References" / "a.png")
    response = web.client.post("/projects/Film/trash/restore", data={"ids": ["1"]}, headers={"Accept": "application/json"})
    assert response.json() == {"restored": 1, "names": ["a-2.png"]}


def test_restore_several_forgets_the_project_card(web):
    delete(web, ["a.png"])
    state = web.app.state
    assert state.overview.summary(state.settings, state.db, "Film").image_count == 0
    web.client.post("/projects/Film/trash/restore", data={"ids": ["1"]})
    assert state.overview.summary(state.settings, state.db, "Film").image_count == 1


def test_restore_several_refuses_foreign_origin(web):
    delete(web, ["a.png"])
    response = web.client.post("/projects/Film/trash/restore", data={"ids": ["1"]},
                               headers={"Origin": "https://evil.example"})
    assert response.status_code == 403
    assert (web.project / DAY / "References" / "a.png").is_file()


# --- selection on the trash page ------------------------------------------------------------


def notice(page):
    return re.search(r'<p class="notice".*?</p>', page, re.S).group(0)


def test_the_trash_page_offers_a_selection(web):
    assert "trash-form" not in web.client.get("/projects/Film/trash").text  # nothing to select
    delete(web, ["a.png"])
    page = web.client.get("/projects/Film/trash").text
    assert '<input type="checkbox" name="ids" value="1" form="trash-form" aria-label="Select: a.png">' in tile(page, "a.png")
    bar = page[page.index('<form id="trash-form"'):page.index("</form>", page.index('<form id="trash-form"'))]
    assert 'action="/projects/Film/trash/restore"' in bar and 'name="next" value="/projects/Film/trash"' in bar
    assert 'formaction="/projects/Film/trash/discard"' in bar
    assert 'data-confirm-selected="Delete {count} files for good? This cannot be undone."' in bar


def test_restore_from_the_selection_returns_to_the_trash(web):
    delete(web, ["a.png", "b.png", "c.png"])
    response = web.client.post("/projects/Film/trash/restore", follow_redirects=False,
                               data={"ids": ["1", "3"], "next": "/projects/Film/trash"})
    assert response.headers["location"] == "/projects/Film/trash?done=restore&count=2"
    page = web.client.get(response.headers["location"]).text
    assert "Restored: 2." in notice(page) and "<a " not in notice(page)
    assert listing(web.project / "References") == ["a.png", "c.png"]


def test_discard_several(web):
    delete(web, ["a.png", "b.png", "c.png"])
    response = web.client.post("/projects/Film/trash/discard", data={"ids": ["1", "2"]}, follow_redirects=False)
    assert response.status_code == 303
    page = web.client.get(response.headers["location"]).text
    assert "Deleted for good: 2." in notice(page)
    assert listing(web.project / DAY / "References") == ["c.png"]
    empty = web.client.post("/projects/Film/trash/discard")
    assert empty.status_code == 400 and "Select at least one file." in empty.text
    assert web.client.post("/projects/Film/trash/discard", data={"ids": ["x"]}).status_code == 404
    foreign = web.client.post("/projects/Film/trash/discard", data={"ids": ["3"]},
                              headers={"Origin": "https://evil.example"})
    assert foreign.status_code == 403
    assert web.client.post("/projects/Other/trash/discard", data={"ids": ["3"]}).status_code == 200
    assert listing(web.project / DAY / "References") == ["c.png"]


@pytest.mark.parametrize("action, done", [("restore", "Restored: 2."), ("discard", "Deleted for good: 2.")])
def test_a_selection_of_more_than_a_thousand(web, action, done):
    delete(web, ["a.png", "b.png"])
    response = web.client.post(f"/projects/Film/trash/{action}", data={"ids": ["1", "2"] * 501,
                                                                       "next": "/projects/Film/trash"})
    assert response.status_code == 200 and done in notice(response.text)


# --- Undo after discarding in the inbox -----------------------------------------------------


def test_undo_after_discard_brings_the_result_back_to_the_inbox(web):
    result_id = add_result(web.app.state.db, web.project)
    name = f"{JOB[:8]}_1.png"
    web.client.post(f"/results/{result_id}/discard")
    assert name not in web.client.get("/projects/Film/inbox").text
    assert "from Inbox" in tile(web.client.get("/projects/Film/trash").text, name)

    response = web.client.post("/projects/Film/trash/restore", data={"ids": ["1"], "next": "/projects/Film/inbox"},
                               follow_redirects=False)
    assert response.headers["location"] == "/projects/Film/inbox?done=restore&count=1"
    page = web.client.get(response.headers["location"]).text
    assert "Restored: 1." in page
    assert f'data-src="/files/Film/Inbox/{name}"' in page
    assert listing(web.project / "Inbox") == [name]


def test_undo_after_discard_in_the_lightbox(web):
    result_id = add_result(web.app.state.db, web.project)
    response = web.client.post(f"/results/{result_id}/discard", headers={"Accept": "application/json"})
    assert response.status_code == 200 and response.json() == {"undo": [1]}
    restored = web.client.post("/projects/Film/trash/restore", data={"ids": ["1"]},
                               headers={"Accept": "application/json"})
    assert restored.json() == {"restored": 1, "names": [f"{JOB[:8]}_1.png"]}
    assert f"/results/{result_id}/save" in web.client.get("/projects/Film/inbox").text


def test_restore_from_the_trash_page_into_a_taken_inbox_name(web):
    result_id = add_result(web.app.state.db, web.project)
    name = f"{JOB[:8]}_1.png"
    web.client.post(f"/results/{result_id}/discard")
    (web.project / "Inbox" / name).write_bytes(b"keep me")
    response = web.client.post("/projects/Film/trash/1/restore", follow_redirects=False)
    assert response.status_code == 303
    assert (web.project / "Inbox" / name).read_bytes() == b"keep me"
    assert listing(web.project / "Inbox") == [f"{JOB[:8]}_1-2.png", name]
    assert f'data-src="/files/Film/Inbox/{JOB[:8]}_1-2.png"' in web.client.get("/projects/Film/inbox").text


# --- lightbox and the original place -----------------------------------------------------------


def test_trash_tiles_open_the_lightbox(web):
    delete(web, ["a.png"])
    result_id = add_result(web.app.state.db, web.project)
    web.client.post(f"/results/{result_id}/discard")
    page = web.client.get("/projects/Film/trash").text

    a = tile(page, "a.png")
    link = re.search(r"<a [^>]*data-lightbox[^>]*>", a).group(0)
    assert 'data-lightbox="trash"' in link
    assert f'href="/files/Film/{DAY}/References/a.png"' in link
    assert f'data-src="/files/Film/{DAY}/References/a.png"' in link
    assert f'data-details="/projects/Film/details?path={DAY}/References/a.png&amp;from=trash"' in link
    assert "data-delete" not in a  # the lightbox offers only Download
    assert '<a href="/projects/Film/gallery?path=References">from References</a>' in a

    inbox = tile(page, f"{JOB[:8]}_1.png")
    assert 'data-lightbox="trash"' in inbox and "data-delete" not in inbox
    assert '<a href="/projects/Film/inbox">from Inbox</a>' in inbox
    panel = web.client.get("/projects/Film/details", params={"path": f"{DAY}/Inbox/{JOB[:8]}_1.png", "from": "trash"})
    assert f'<span class="details-name-text">{JOB[:8]}_1.png</span>' in panel.text and "<dd>Inbox</dd>" in panel.text
    assert "data-rename-open" not in panel.text
    assert f'href="/jobs/{JOB}"' in panel.text  # the meta file stayed in the meta folder
    assert "/discard" not in panel.text and "/save" not in panel.text


def test_trash_tile_from_the_top_level_links_the_gallery(web):
    image(web.project / "top.png")
    web.client.post("/projects/Film/gallery/delete", data={"path": "", "names": ["top.png"]})
    assert '<a href="/projects/Film/gallery?path=">from (top level)</a>' in tile(
        web.client.get("/projects/Film/trash").text, "top.png")


def test_restored_inbox_result_links_the_inbox_page(web):
    result_id = add_result(web.app.state.db, web.project)
    web.client.post(f"/results/{result_id}/discard")
    response = web.client.post("/projects/Film/trash/1/restore", follow_redirects=False)
    notice = re.search(r'<p class="notice".*?</p>', web.client.get(response.headers["location"]).text, re.S).group(0)
    assert 'href="/projects/Film/inbox"' in notice and "gallery" not in notice

    web.client.post(f"/results/{result_id}/discard")
    response = web.client.post("/projects/Film/trash/restore", data={"ids": ["2"]}, follow_redirects=False)
    assert response.headers["location"] == "/projects/Film/inbox?done=restore&count=1"
    assert "Restored: 1." in web.client.get(response.headers["location"]).text


def test_restore_refuses_ids_too_long(web):
    response = web.client.post("/projects/Film/trash/restore", data={"ids": "9" * 5000}, follow_redirects=False)
    assert response.status_code == 404


@pytest.mark.parametrize("page", ["trash", "inbox"])
def test_the_hints_name_the_configured_folder_of_the_originals(tmp_path, clock, page):
    settings = make_settings(tmp_path, folder_original="_raw")
    create_project(settings, "Film")
    with signed_in(create_app(settings, clock)) as client:
        text = client.get(f"/projects/Film/{page}").text
    assert "_raw" in text and "_original" not in text


def test_restoring_below_a_file_says_which_file(web):
    delete(web, ["a.png"], path="Shots/Day 1")
    shutil.rmtree(web.project / "Shots" / "Day 1")
    put(web.project, "Shots/Day 1")
    reason = "Cannot restore: Shots/Day 1 is now a file, not a folder. Rename or move it."
    page = web.client.post("/projects/Film/trash/1/restore")
    assert page.status_code == 400 and reason in page.text and tile(page.text, "a.png")
    answer = web.client.post("/projects/Film/trash/restore", data={"ids": "1"}, headers={"Accept": "application/json"})
    assert (answer.status_code, answer.json()) == (409, {"error": reason})
