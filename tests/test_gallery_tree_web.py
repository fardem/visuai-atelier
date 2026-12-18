"""Gallery grouped by folder, sorting, and actions across folders (0.8.0)."""

import re

import pytest

from .test_gallery_actions import TRASH_DAY, german, image, listing, web  # noqa: F401  (fixture)


def section_titles(page):
    return re.findall(r'<summary><span class="section-title">(.*?)</span>', page)


def checkbox_values(page):
    return re.findall(r'<input type="checkbox" name="names" value="([^"]*)" form="move-form">', page)


def test_top_level_shows_all_folders_as_sections(web):
    image(web.project / "References" / "r.png")
    image(web.project / "References" / "Characters" / "c.png")
    image(web.project / "Images" / "Scene 1" / "s.png")
    image(web.project / "Inbox" / "new.png")
    image(web.project / "_original" / "raw.png")
    page = web.client.get("/projects/Film/gallery").text
    assert section_titles(page) == ["Images / Scene 1", "References", "References / Characters"]
    assert checkbox_values(page) == ["Images/Scene 1/s.png", "References/r.png", "References/Characters/c.png"]
    assert "new.png" not in page and "raw.png" not in page


def test_subfolder_view_names_sections_relative_to_it(web):
    image(web.project / "References" / "r.png")
    image(web.project / "References" / "Characters" / "c.png")
    page = web.client.get("/projects/Film/gallery?path=References").text
    assert section_titles(page) == ["References", "References / Characters"]
    assert checkbox_values(page) == ["r.png", "Characters/c.png"]


def test_inbox_view_lists_its_subfolders_without_controls(web):
    image(web.project / "Inbox" / "a.png")
    image(web.project / "Inbox" / "Later" / "b.png")
    page = web.client.get("/projects/Film/gallery?path=Inbox").text
    assert section_titles(page) == ["Inbox", "Inbox / Later"]
    assert checkbox_values(page) == [] and "/gallery/delete" not in page


def test_tile_forms_use_the_folder_of_their_section(web):
    image(web.project / "References" / "Characters" / "c.png")
    page = web.client.get("/projects/Film/gallery").text
    form = re.search(r'<form class="delete".*?</form>', page, re.S).group(0)
    assert '<input type="hidden" name="path" value="References/Characters">' in form
    assert '<input type="hidden" name="names" value="c.png">' in form
    rename = re.search(r'action="/projects/Film/gallery/rename">(.*?)</form>', page, re.S).group(1)
    assert '<input type="hidden" name="path" value="References/Characters">' in rename


def test_each_section_has_select_all(web):
    image(web.project / "References" / "r.png")
    image(web.project / "Images" / "i.png")
    page = web.client.get("/projects/Film/gallery").text
    assert page.count('class="select-section"') == 2


def test_sort_select_offers_four_orders_and_remembers_the_choice(web):
    for name in ["F10.png", "F2.png", "F1.png"]:
        image(web.project / "Images" / name)
    page = web.client.get("/projects/Film/gallery?path=Images").text
    assert re.findall(r'<option value="(\w+)"[^>]*>', re.search(r'<select name="sort".*?</select>', page, re.S)
                      .group(0)) == ["newest", "oldest", "name", "name_desc"]
    web.client.get("/projects/Film/gallery?path=Images&sort=name")
    page = web.client.get("/projects/Film/gallery?path=Images").text
    assert checkbox_values(page) == ["F1.png", "F2.png", "F10.png"]
    assert '<option value="name" selected>' in page
    web.client.get("/projects/Film/gallery?path=Images&sort=nonsense")
    assert '<option value="name" selected>' in web.client.get("/projects/Film/gallery?path=Images").text


def test_sort_names_translated(web):
    image(web.project / "Images" / "i.png")
    german(web)
    page = web.client.get("/projects/Film/gallery").text
    assert "Sortieren" in page and "Neueste zuerst" in page and "Name A–Z" in page


def test_move_across_folders(web):
    image(web.project / "References" / "r.png")
    image(web.project / "References" / "Characters" / "c.png")
    response = web.client.post("/projects/Film/gallery/move", data={
        "path": "", "names": ["References/r.png", "References/Characters/c.png"],
        "target_project": "Other", "target_path": "Images"}, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"].startswith("/projects/Film/gallery?path=&")
    assert listing(web.other / "Images") == ["c.png", "r.png"]
    assert "Moved: 2." in web.client.get(response.headers["location"]).text


def test_move_across_folders_skips_those_already_in_the_target(web):
    image(web.project / "References" / "r.png")
    image(web.project / "Images" / "i.png")
    response = web.client.post("/projects/Film/gallery/move", data={
        "path": "", "names": ["Images/i.png", "References/r.png"], "target_project": "Film",
        "target_path": "Images"})
    assert "Moved: 1." in response.text
    assert "Skipped, already in the target folder: Images/i.png" in response.text
    assert listing(web.project / "Images") == ["i.png", "r.png"]


def test_delete_across_folders(web):
    image(web.project / "References" / "r.png")
    image(web.project / "References" / "Characters" / "c.png")
    response = web.client.post("/projects/Film/gallery/delete", data={
        "path": "", "names": ["References/r.png", "References/Characters/c.png", "Images/gone.png"]})
    assert "Moved to the trash: 2." in response.text
    assert "Not found: Images/gone.png" in response.text
    assert (web.project / TRASH_DAY / "References" / "r.png").is_file()
    assert (web.project / TRASH_DAY / "References" / "Characters" / "c.png").is_file()


@pytest.mark.parametrize("name,status", [("../Other/Images/x.png", 200), ("_meta/x.png", 404),
                                         ("Inbox/x.png", 403), ("Images/../Inbox/x.png", 200)])
def test_crafted_paths_in_a_selection_do_nothing(web, name, status):
    image(web.project / "Inbox" / "x.png")
    image(web.project / "_meta" / "x.png")
    image(web.other / "Images" / "x.png")
    response = web.client.post("/projects/Film/gallery/delete", data={"path": "", "names": [name, "Images/y.png"]})
    assert response.status_code == status
    assert listing(web.project / "Inbox") == ["x.png"] and listing(web.project / "_meta") == ["x.png"]
    assert listing(web.other / "Images") == ["x.png"]
