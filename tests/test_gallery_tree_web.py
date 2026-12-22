"""Gallery grouped by folder, sorting, and actions across folders."""

import json
import re

import pytest

from .test_gallery_actions import TRASH_DAY, german, image, listing, web  # noqa: F401  (fixture)


def section_titles(page):
    return re.findall(r'<summary><span class="section-title">(.*?)</span>', page)


def checkbox_values(page):
    return re.findall(r'<input type="checkbox" name="names" value="([^"]*)" form="move-form"', page)


def test_top_level_shows_all_folders_as_sections(web):
    image(web.project / "References" / "r.png")
    image(web.project / "References" / "Characters" / "c.png")
    image(web.project / "Images" / "Scene 1" / "s.png")
    image(web.project / "Inbox" / "new.png")
    image(web.project / "_original" / "raw.png")
    page = web.client.get("/projects/Film/gallery").text
    assert section_titles(page) == ["References", "References / Characters", "Images / Scene 1"]
    assert checkbox_values(page) == ["References/r.png", "References/Characters/c.png", "Images/Scene 1/s.png"]
    assert "new.png" not in page and "raw.png" not in page


def test_inbox_in_another_letter_case_stays_out_of_the_top_level(web):
    image(web.project / "References" / "r.png")
    image(web.project / "inbox" / "new.png")  # on SMB the same folder as Inbox
    page = web.client.get("/projects/Film/gallery").text
    assert section_titles(page) == ["References"]
    assert "new.png" not in page
    inbox = web.client.get("/projects/Film/gallery?path=inbox").text
    assert "new.png" in inbox and checkbox_values(inbox) == [] and 'data-delete="' not in inbox


def test_counts_can_follow_a_delete_in_the_lightbox(web):
    image(web.project / "References" / "r.png")
    image(web.project / "References" / "Characters" / "c.png")
    page = web.client.get("/projects/Film/gallery").text
    assert re.search(r'<details class="folder-section" data-rel="References/Characters" open>\s*<summary>'
                     r'<span class="section-title">[^<]*</span> <span class="muted section-count">\(1\)</span>', page)
    assert re.search(r'<li class="tree-item" data-rel="References/Characters"[^>]*>.*?'
                     r'<span class="tree-count">1</span>', page, re.S)
    assert re.search(r'<a href="/projects/Film/gallery\?path=References/Characters" data-rel="References/Characters"'
                     r'[^>]*>Characters<small>1</small></a>', page)
    assert '<span class="tree-count trash-count">0</span>' in page and '<small class="trash-count">0</small>' in page
    assert '<p class="muted gallery-empty" hidden>No images or clips in this folder.</p>' in page
    empty = web.client.get("/projects/Film/gallery?path=Images").text
    assert '<p class="muted gallery-empty">No images or clips in this folder.</p>' in empty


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
    assert '<button type="button" class="icon" data-rename="c.png" data-folder="References/Characters"' in page
    assert re.search(r'<figure class="tile managed"[^>]* data-folder="References/Characters"', page)


def test_each_section_has_select_all(web):
    image(web.project / "References" / "r.png")
    image(web.project / "Images" / "i.png")
    page = web.client.get("/projects/Film/gallery").text
    assert page.count('class="select-section"') == 2


def sort_panel(page):
    return re.search(r'<div class="chip-panel" id="sort-panel".*?</div>', page, re.S).group(0)


def test_sort_chip_offers_four_orders_and_remembers_the_choice(web):
    for name in ["F10.png", "F2.png", "F1.png"]:
        image(web.project / "Images" / name)
    page = web.client.get("/projects/Film/gallery?path=Images").text
    assert re.findall(r'&amp;sort=(\w+)"', sort_panel(page)) == ["newest", "oldest", "name", "name_desc"]
    web.client.get("/projects/Film/gallery?path=Images&sort=name")
    page = web.client.get("/projects/Film/gallery?path=Images").text
    assert checkbox_values(page) == ["F1.png", "F2.png", "F10.png"]
    assert '<a href="/projects/Film/gallery?path=Images&amp;sort=name" aria-current="true">' in sort_panel(page)
    web.client.get("/projects/Film/gallery?path=Images&sort=nonsense")
    assert 'sort=name" aria-current="true">' in web.client.get("/projects/Film/gallery?path=Images").text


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


# --- folder tree, search, density and the selection bar ---------------------------------------


def block(page, pattern):
    found = re.search(pattern, page, re.S)
    assert found, pattern
    return found.group(0)


def test_density_is_kept(web):
    image(web.project / "Images" / "i.png")
    page = web.client.get("/projects/Film/gallery?path=Images").text
    assert 'class="grid gallery-grid is-large"' in page
    web.client.get("/projects/Film/gallery?path=Images&density=small")
    assert web.client.app.state.db.get_setting("ui.gallery_density") == "small"
    page = web.client.get("/projects/Film/gallery?path=Images").text
    assert 'class="grid gallery-grid is-small"' in page
    chip = block(page, r'<div class="chip-panel is-end" id="density-panel".*?</div>')
    assert re.findall(r'<a href="([^"]+)"', chip) == ["/projects/Film/gallery?path=Images&amp;density=large",
                                                      "/projects/Film/gallery?path=Images&amp;density=small"]
    assert '<a href="/projects/Film/gallery?path=Images&amp;density=small" aria-current="true">Small</a>' in chip
    web.client.get("/projects/Film/gallery?path=Images&density=huge")
    assert 'class="grid gallery-grid is-small"' in web.client.get("/projects/Film/gallery?path=Images").text


def test_gallery_page_has_tree_search_and_hidden_bar(web):
    image(web.project / "top.png")
    image(web.project / "Images" / "Scenes" / "s1.png")
    image(web.project / "Images" / "Scenes" / "s2.png")
    image(web.project / "Inbox" / "new.png")
    image(web.project / "_meta" / "x.png")
    page = web.client.get("/projects/Film/gallery?path=Images").text
    tree = block(page, r'<nav class="folder-tree".*?</nav>')
    assert re.findall(r'data-drop-target="([^"]*)"', tree) == ["", "References", "Images", "Images/Scenes"]
    assert re.findall(r'<span class="tree-count">(\d+)</span>', tree)[:4] == ["1", "0", "0", "2"]
    assert re.search(r'<a href="/projects/Film/gallery\?path=Images" data-drop-target="Images" aria-current="page">',
                     tree)
    assert "Inbox" not in re.findall(r'data-drop-target="([^"]*)"', tree) and "_meta" not in tree
    foot = block(tree, r'<div class="tree-foot">.*?</div>')
    assert 'href="/projects/Film/inbox"' in foot and 'href="/projects/Film/trash"' in foot
    assert "data-drop-target" not in foot
    assert re.search(r'<input type="search"[^>]*>', page)
    assert re.search(r'<form id="move-form"[^>]* hidden[ >]', page)


def test_tree_opens_the_folders_on_the_way_to_the_shown_one(web):
    (web.project / "Images" / "Scenes" / "Intro").mkdir(parents=True)
    (web.project / "References" / "Characters").mkdir(parents=True)
    page = web.client.get("/projects/Film/gallery?path=Images").text
    tree = block(page, r'<nav class="folder-tree".*?</nav>')
    shown = re.findall(r'<li class="tree-item"[^>]*data-rel="([^"]*)"(?![^>]* hidden)[^>]*>', tree)
    assert shown == ["", "References", "Images", "Images/Scenes"]
    assert re.search(r'data-rel="References/Characters"[^>]* hidden', tree)


def test_tiles_open_the_lightbox(web):
    image(web.project / "References" / "r.png")
    image(web.project / "Inbox" / "new.png")
    page = web.client.get("/projects/Film/gallery").text
    [link] = re.findall(r'<a [^>]*data-lightbox="[^"]*"[^>]*>', page)
    assert 'data-lightbox="gallery"' in link
    assert 'data-src="/files/Film/References/r.png"' in link
    assert 'data-details="/projects/Film/details?path=References/r.png&amp;from=gallery"' in link
    assert 'data-delete="/projects/Film/images/delete"' in link
    assert 'data-restore="/projects/Film/trash/restore"' in link
    inbox = web.client.get("/projects/Film/gallery?path=Inbox").text
    [link] = re.findall(r'<a [^>]*data-lightbox="[^"]*"[^>]*>', inbox)
    assert 'data-src="/files/Film/Inbox/new.png"' in link and "data-delete" not in link


def test_selection_bar_offers_use_as_reference(web):
    image(web.project / "References" / "r.png")
    page = web.client.get("/projects/Film/gallery").text
    bar = block(page, r'<form id="move-form".*?</form>')
    assert 'data-generate="/projects/Film/generate"' in bar
    assert re.search(r'<button type="button" class="btn" data-as-reference>Use as reference</button>', bar)
    assert 'data-count="{count} selected"' in bar
    assert re.search(r'<button type="button" class="icon-btn" data-clear[^>]*aria-label="Clear selection"', bar)
    assert re.search(r'<figure class="tile managed"[^>]* data-path="References/r.png"', page)


def test_subfolder_chips_replace_folder_tiles(web):
    (web.project / "References" / "F10").mkdir()
    (web.project / "References" / "f2").mkdir()
    (web.project / "References" / "_hidden").mkdir()
    page = web.client.get("/projects/Film/gallery?path=References").text
    assert "tile folder" not in page
    chips = block(page, r'<nav class="subfolders".*?</nav>')
    assert re.findall(r'<a class="chip" href="([^"]+)">([^<]+)</a>', chips) == [
        ("/projects/Film/gallery?path=References/f2", "f2"), ("/projects/Film/gallery?path=References/F10", "F10")]
    top = web.client.get("/projects/Film/gallery").text
    chips = block(top, r'<nav class="subfolders".*?</nav>')
    assert re.findall(r'<a class="chip" href="[^"]+">([^<]+)</a>', chips) == ["References", "Images"]


def test_restore_notice_after_undo(web):
    image(web.project / "References" / "r.png")
    page = web.client.get("/projects/Film/gallery?path=References&done=restore&count=3").text
    assert "Restored: 3." in page


# --- pages and filter -------------------------------------------------------------------


def tiles(page):
    return re.findall(r'<figure class="tile managed"[^>]*data-path="([^"]*)"', page)


def test_gallery_pages_with_the_chosen_size(web):
    for index in range(30):
        image(web.project / "References" / f"r{index:02d}.png")
    first = web.client.get("/projects/Film/gallery?path=References&sort=name&size=25").text
    assert len(tiles(first)) == 25 and "1–25 of 30" in first
    assert '<a href="/projects/Film/gallery?path=References&amp;page=2">2</a>' in first
    assert re.search(r'<a href="/projects/Film/gallery\?path=References&amp;size=25" aria-current="true">', first)
    assert web.client.app.state.db.get_setting("ui.page_size") == 25
    second = web.client.get("/projects/Film/gallery?path=References&page=2").text
    assert tiles(second) == [f"References/r{index:02d}.png" for index in range(25, 30)]
    assert tiles(web.client.get("/projects/Film/gallery?path=References&page=99").text) == tiles(second)


def test_section_keeps_its_total_across_pages(web):
    for index in range(20):
        image(web.project / "References" / f"r{index:02d}.png")
    for index in range(10):
        image(web.project / "References" / "Characters" / f"c{index:02d}.png")
    web.client.get("/projects/Film/gallery?size=25&sort=name")
    for number, shown in ((1, 5), (2, 5)):
        page = web.client.get(f"/projects/Film/gallery?path=References&page={number}").text
        assert re.search(r'data-rel="References/Characters" open>\s*<summary><span class="section-title">[^<]*</span> '
                         r'<span class="muted section-count">\(10\)</span>', page)
        assert len([path for path in tiles(page) if path.startswith("References/Characters/")]) == shown


def test_gallery_filters_on_the_server(web):
    for name in ("cat.png", "Cactus.png", "dog.png"):
        image(web.project / "References" / name)
    page = web.client.get("/projects/Film/gallery?path=References&q=CA&sort=name").text
    assert tiles(page) == ["References/Cactus.png", "References/cat.png"]
    assert 'id="gallery-search" name="q" value="CA"' in page
    assert '<a href="/projects/Film/gallery?path=References&amp;q=CA&amp;sort=name" aria-current="true">' in page
    assert '<a href="/projects/Film/gallery?path=References&amp;q=CA&amp;size=25">' in page
    assert '<p class="gallery-none muted" hidden>' in page
    none = web.client.get("/projects/Film/gallery?path=References&q=zzz").text
    assert tiles(none) == [] and '<p class="gallery-none muted">' in none
    assert '<p class="muted gallery-empty" hidden>' in none


def test_gallery_search_swaps_only_the_results(web):
    image(web.project / "References" / "a.png")
    page = web.client.get("/projects/Film/gallery?path=References").text
    form = re.search(r'<form class="gallery-search"[^>]*>', page).group(0)
    for attribute in ('method="get"', 'action="/projects/Film/gallery"', 'hx-get="/projects/Film/gallery"',
                      'hx-select="#gallery-results"', 'hx-target="#gallery-results"', 'hx-swap="outerHTML"',
                      'hx-select-oob="#sort-panel,#density-panel,#size-panel"', 'hx-replace-url="true"',
                      'hx-sync="this:replace"'):
        assert attribute in form, attribute
    assert "hx-push-url" not in form
    assert '<input type="hidden" name="path" value="References">' in page
    assert page.index('<div id="gallery-results" ') < page.index('class="folder-section"')


def test_gallery_names_carry_their_full_name(web):
    image(web.project / "References" / "oey_08_Start_v1_APPROVE.png")
    page = web.client.get("/projects/Film/gallery?path=References").text
    assert ('<figcaption class="tile-caption" title="oey_08_Start_v1_APPROVE.png">'
            '<span class="tile-name">oey_08_Start_v1_APPROVE</span>'
            '<span class="tile-ext"><span class="visually-hidden">.</span>png</span></figcaption>') in page
    assert 'data-rename="oey_08_Start_v1_APPROVE.png" data-folder="References" data-max="60"' in page  # 64 with ".png"


def test_page_size_is_shared_with_the_library(web):
    for index in range(30):
        image(web.project / "References" / f"r{index:02d}.png")
    web.client.get("/projects/Film/library?size=25")
    assert len(tiles(web.client.get("/projects/Film/gallery?path=References").text)) == 25


def test_gallery_ignores_nonsense_paging(web):
    image(web.project / "References" / "a.png")
    page = web.client.get("/projects/Film/gallery?path=References&page=abc&size=7").text
    assert tiles(page) == ["References/a.png"] and "1–1 of 1" in page
    assert web.client.app.state.db.get_setting("ui.page_size") is None


def test_back_loads_a_page_fresh_instead_of_from_the_htmx_cache(web):
    page = web.client.get("/projects/Film/gallery?path=References").text
    config = json.loads(re.search(r"<meta name=\"htmx-config\" content='([^']*)'>", page).group(1))
    assert config["historyCacheSize"] == 0 and config["refreshOnHistoryMiss"] is True


def test_gallery_ignores_numbers_too_long_or_not_decimal(web):
    image(web.project / "References" / "a.png")
    long = "9" * 5000
    page = web.client.get(f"/projects/Film/gallery?path=References&page={long}&size={long}")
    assert page.status_code == 200 and tiles(page.text) == ["References/a.png"]
    notice = web.client.get(f"/projects/Film/gallery?path=References&done=upload&count={long}&more=%C2%B2")
    assert notice.status_code == 200
