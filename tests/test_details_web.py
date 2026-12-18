import re

import pytest

from visuai_atelier import __version__
from visuai_atelier.fileops import list_trash

from .test_generate_web import form, generate, png_bytes, wait_final, web  # noqa: F401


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
    assert f"/projects/Film/generate?ref=Inbox/{inbox.name}" in response.text
    assert "<html" not in response.text


def test_details_of_an_upload_have_no_job_link(web):
    response = web.client.get("/projects/Film/details", params={"path": "References/sheet.png"})
    assert response.status_code == 200
    assert "?from=" not in response.text
    assert "16 × 16" in response.text
    assert 'data-use-reference="References/sheet.png"' in response.text


@pytest.mark.parametrize("path", ["../x.png", "_meta/a.json", "_meta/a.png", "References/../../x.png",
                                  "References/missing.png", "References/sheet.txt", "", "/etc/passwd"])
def test_details_refuse_paths_outside(web, path):
    (web.project / "_meta").mkdir(exist_ok=True)
    (web.project / "_meta" / "a.png").write_bytes(png_bytes())
    assert web.client.get("/projects/Film/details", params={"path": path}).status_code == 404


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
    links = re.findall(r'<a [^>]*data-lightbox="[^"]*"[^>]*>', library)
    assert len(links) == 2  # sheet.png under References and under Recent
    for link in links:
        assert 'href="/files/Film/References/sheet.png"' in link
        assert 'data-src="/files/Film/References/sheet.png"' in link
        assert 'data-details="/projects/Film/details?path=References/sheet.png"' in link
        assert 'data-delete="/projects/Film/images/delete"' in link


def test_library_inbox_images_cannot_be_deleted_from_the_lightbox(web):
    wait_final(web.app, generate(web))
    page = web.client.get("/projects/Film/generate").text
    recent = page[page.index('data-library="recent"'):page.index("</aside>")]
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
