import os

from PIL import Image

from visuai_atelier import library
from visuai_atelier.folders import FolderOrder
from visuai_atelier.library import (LibraryImage, chosen_images, filter_library, library_folders, library_lists,
                                    recent_library, reference_library)
from visuai_atelier.projects import create_project
from visuai_atelier.storage import FileFolders

ORDER = FolderOrder({"references": 0, "images": 1}, {})


def add(project, rel, mtime):
    path = project / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (4, 4)).save(path, format="PNG")
    os.utime(path, (mtime, mtime))


def test_reference_library_puts_references_first(settings):
    project = create_project(settings, "Film")
    add(project, "References/a.png", 100)
    add(project, "Images/b.png", 300)
    add(project, "References/Characters/c.png", 200)
    assert [i.rel_path for i in reference_library(settings, project, order=ORDER)] == [
        "References/Characters/c.png", "References/a.png", "Images/b.png"]


def test_reference_library_fields(settings):
    project = create_project(settings, "Film")
    add(project, "References/Characters/c.png", 200)
    [image] = reference_library(settings, project)
    assert image == LibraryImage("References/Characters/c.png", "c.png", "References/Characters", 200)


def test_reference_library_skips_hidden_and_inbox(settings):
    project = create_project(settings, "Film")
    add(project, "References/a.png", 100)
    add(project, "References/_meta/m.png", 100)
    add(project, "References/.x/h.png", 100)
    add(project, "Inbox/i.png", 100)
    assert [i.rel_path for i in reference_library(settings, project)] == ["References/a.png"]


def test_reference_library_reads_every_top_folder_but_the_inbox(settings):
    project = create_project(settings, "Film")
    add(project, "References/a.png", 100)
    add(project, "Images/b.png", 100)
    add(project, "Assets/c.png", 300)
    add(project, "Assets/Props/d.png", 400)
    add(project, "Take 10/e.png", 100)
    add(project, "Take 9/f.png", 100)
    add(project, "inbox/g.png", 100)  # any letter case, as on SMB
    add(project, "_meta/h.png", 100)
    add(project, "loose.png", 100)
    assert [i.rel_path for i in reference_library(settings, project, order=ORDER)] == [
        "References/a.png", "Images/b.png", "Assets/Props/d.png", "Assets/c.png", "Take 9/f.png", "Take 10/e.png"]


def test_recent_library_reads_every_top_folder(settings):
    project = create_project(settings, "Film")
    add(project, "References/a.png", 100)
    add(project, "Inbox/r.png", 200)
    add(project, "Assets/c.png", 300)
    assert [i.rel_path for i in recent_library(settings, project)] == ["Assets/c.png", "Inbox/r.png", "References/a.png"]


def test_library_shows_the_chosen_folders_in_their_order(settings):
    project = create_project(settings, "Film")
    add(project, "References/a.png", 100)
    add(project, "Images/b.png", 200)
    add(project, "Assets/c.png", 300)
    add(project, "Inbox/r.png", 400)
    chosen = {"folders": ["References", "assets", "Missing"], "order": FolderOrder({"assets": 0, "references": 1}, {})}
    assert [i.rel_path for i in reference_library(settings, project, **chosen)] == [
        "Assets/c.png", "References/a.png"]
    assert [i.rel_path for i in recent_library(settings, project, **chosen)] == [
        "Inbox/r.png", "Assets/c.png", "References/a.png"]
    refs, recent = library_lists(settings, project, **chosen)
    assert refs == reference_library(settings, project, **chosen)
    assert recent == recent_library(settings, project, **chosen)


def test_reference_library_depth(settings):
    project = create_project(settings, "Film")
    add(project, "References/a/b/c/d/e/ok.png", 100)  # six folders, as many as the folder tree shows
    add(project, "References/a/b/c/d/e/f/deep.png", 100)
    assert [i.name for i in reference_library(settings, project)] == ["ok.png"]


def test_recent_library_includes_inbox_newest_first(settings):
    project = create_project(settings, "Film")
    add(project, "References/a.png", 100)
    add(project, "Images/b.png", 200)
    add(project, "Inbox/r.png", 300)
    assert [i.rel_path for i in recent_library(settings, project)] == ["Inbox/r.png", "Images/b.png", "References/a.png"]


def test_recent_library_marks_inbox_images(settings):
    project = create_project(settings, "Film")
    add(project, "Images/b.png", 200)
    add(project, "Inbox/r.png", 300)
    assert [(i.rel_path, i.in_inbox) for i in recent_library(settings, project)] == [
        ("Inbox/r.png", True), ("Images/b.png", False)]


def test_recent_library_limit(settings):
    project = create_project(settings, "Film")
    for index in range(70):
        add(project, f"Images/{index:02d}.png", 1000 + index)
    images = recent_library(settings, project)
    assert len(images) == 60 and images[0].name == "69.png"
    assert len(recent_library(settings, project, limit=5)) == 5


def test_library_lists_only_images_of_a_storage_folder(settings):
    project = create_project(settings, "Film")
    add(project, "Extras/a.png", 100)
    for name in ("b.wav", "c.txt", "README", "d.mp4"):
        (project / "Extras" / name).write_bytes(b"x")
    storage = FileFolders({"extras": frozenset({"audio"})})
    assert [i.rel_path for i in reference_library(settings, project)] == ["Extras/a.png"]
    assert [i.rel_path for i in recent_library(settings, project)] == ["Extras/a.png"]
    assert sorted(i.name for i in reference_library(settings, project, shows=storage.shows)) == [
        "README", "a.png", "b.wav", "c.txt", "d.mp4"]


def test_library_folders_counts():
    images = [LibraryImage("References/Characters/c.png", "c.png", "References/Characters", 3),
              LibraryImage("References/a.png", "a.png", "References", 2),
              LibraryImage("References/Characters/d.png", "d.png", "References/Characters", 1)]
    assert library_folders(images) == [("References/Characters", 2), ("References", 1)]


def test_reference_library_sorts_within_each_group(settings):
    project = create_project(settings, "Film")
    add(project, "References/b.png", 300)
    add(project, "References/a.png", 100)
    add(project, "Images/c.png", 200)
    assert [i.rel_path for i in reference_library(settings, project, "name", order=ORDER)] == [
        "References/a.png", "References/b.png", "Images/c.png"]
    assert [i.rel_path for i in reference_library(settings, project, "oldest", order=ORDER)] == [
        "References/a.png", "References/b.png", "Images/c.png"]
    assert [i.rel_path for i in reference_library(settings, project, "name_desc", order=ORDER)] == [
        "References/b.png", "References/a.png", "Images/c.png"]


def test_filter_library_by_folder_and_text():
    images = [LibraryImage("References/a.png", "a.png", "References", 1),
              LibraryImage("Images/Shots/frame.png", "frame.png", "Images/Shots", 2),
              LibraryImage("Images/Shots/Sub/x.png", "x.png", "Images/Shots/Sub", 3)]
    assert filter_library(images, "Images/Shots", "") == [images[1]]
    assert filter_library(images, "", "SHOTS") == images[1:]
    assert filter_library(images, "", "  A.PNG ") == [images[0]]
    assert filter_library(images, "References", "frame") == []
    assert filter_library(images, "", "") == images


def test_library_lists_scan_each_folder_once(settings, monkeypatch):
    project = create_project(settings, "Film")
    add(project, "References/r.png", 300)
    add(project, "Images/i.png", 200)
    add(project, "Inbox/n.png", 100)
    add(project, "Assets/a.png", 50)
    scanned = []
    original = library._scan
    monkeypatch.setattr(library, "_scan", lambda *args: scanned.append(args[2]) or original(*args))
    refs, recent = library_lists(settings, project, "name")
    assert sorted(scanned) == sorted([settings.folder_references, settings.folder_images, "Assets",
                                      settings.folder_inbox])
    monkeypatch.undo()
    assert refs == reference_library(settings, project, "name")
    assert recent == recent_library(settings, project)


def test_chosen_images_come_from_any_folder_in_the_given_order(settings):
    project = create_project(settings, "Film")
    add(project, "References/a.png", 100)
    add(project, "Inbox/i.png", 200)
    add(project, "loose.png", 300)
    assert chosen_images(settings, project, ["loose.png", "Inbox/i.png", "References/a.png", "Inbox/i.png"]) == [
        LibraryImage("loose.png", "loose.png", "", 300),
        LibraryImage("Inbox/i.png", "i.png", "Inbox", 200, in_inbox=True),
        LibraryImage("References/a.png", "a.png", "References", 100)]


def test_chosen_images_leave_out_what_is_no_image_of_the_project(settings, tmp_path):
    project = create_project(settings, "Film")
    add(project, "References/a.png", 100)
    add(create_project(settings, "Other"), "References/b.png", 100)
    (project / "References" / "notes.txt").write_text("x")
    (project / "References" / "clip.mp4").write_bytes(b"x")
    (project / "References" / "folder.png").mkdir()
    (project / "References" / "link.png").symlink_to(project.parent / "Other" / "References" / "b.png")
    paths = ["../Other/References/b.png", str(project / "References/a.png"), "References/link.png", "References/gone.png",
             "References/notes.txt", "References/clip.mp4", "References/folder.png", "", "References/\0.png",
             "References/" + "x" * 300 + ".png", "References/a.png"]
    assert [image.rel_path for image in chosen_images(settings, project, paths)] == ["References/a.png"]


def test_chosen_images_read_no_folder(settings, monkeypatch):
    project = create_project(settings, "Film")
    add(project, "References/a.png", 100)
    monkeypatch.setattr(library, "list_folder", None)
    assert len(chosen_images(settings, project, ["References/a.png"])) == 1
