"""Kinds of files, and the top folders that take other files than images and clips."""

import pytest

from visuai_atelier.db import Database
from visuai_atelier.gallery import KINDS, file_kind, split_name
from visuai_atelier.projects import REFERENCES_SETTING
from visuai_atelier.storage import STORAGE_SETTING, FileFolders, file_folders

from .conftest import make_settings


@pytest.fixture
def db(settings) -> Database:
    database = Database(settings.data_dir / "atelier.db")
    database.migrate()
    return database


@pytest.mark.parametrize("kind, names", [
    ("image", ["a.png", "a.jpg", "a.jpeg", "a.WebP"]),
    ("video", ["a.mp4", "a.MOV"]),
    ("audio", ["a.WAV", "a.mp3", "a.flac", "a.m4a", "a.aiff", "a.aif"]),
    ("text", ["a.txt", "a.srt", "a.md", "a.PDF"]),
    ("other", ["a.docx", "a.svg", "a.zip", "a.html", "README", "Notiz vom 3. Mai", "a.", ".txt", ""]),
])
def test_kind_follows_the_extension(kind, names):
    assert [file_kind(name) for name in names] == [kind] * len(names)
    assert kind in KINDS


@pytest.mark.parametrize("name, parts", [
    ("boat.png", ("boat", "png")),
    ("Boat.WAV", ("Boat", "WAV")),
    ("archiv.tar.gz", ("archiv.tar", "gz")),
    ("README", ("README", "")),
    ("Notiz vom 3. Mai", ("Notiz vom 3. Mai", "")),
    ("cut.12345678901", ("cut.12345678901", "")),
    ("dot.", ("dot.", "")),
    (".gitignore", (".gitignore", "")),
])
def test_names_without_an_extension_are_split(name, parts):
    assert split_name(name) == parts


def test_setting_counts_for_subfolders_in_any_case(db, settings):
    db.set_setting(STORAGE_SETTING, {"Extras": ["audio", "text"], "Über": ["other"]})
    folders = file_folders(db, settings)
    for rel in ("Extras", "extras/Ton", "EXTRAS/Ton/Roh"):
        assert folders.kinds_of(rel) == {"audio", "text"}
    assert folders.kinds_of("U\u0308ber/x") == {"other"}  # as macOS writes it
    for rel in ("", "Shots", "Shots/Extras", "Extras 2"):
        assert folders.kinds_of(rel) is None


def test_storage_shows_every_file_and_a_gallery_folder_images_and_clips(db, settings):
    db.set_setting(STORAGE_SETTING, {"Extras": ["audio"]})
    folders = file_folders(db, settings)
    assert all(folders.shows("Extras/Ton", name) for name in ("a.wav", "a.txt", "a.docx", "README", "a.png"))
    assert [folders.shows("Shots", name) for name in ("a.png", "a.mp4", "a.wav", "README")] == [True, True, False, False]


def test_a_folder_accepts_its_kinds(db, settings):
    db.set_setting(STORAGE_SETTING, {"Extras": ["audio"]})
    folders = file_folders(db, settings)
    assert [folders.accepts("Extras/Ton", name) for name in ("a.wav", "a.png", "a.txt", "README")] == [
        True, False, False, False]
    assert [folders.accepts("", name) for name in ("a.png", "a.mov", "a.wav")] == [True, True, False]


def test_references_images_and_inbox_are_never_storage(tmp_path):
    settings = make_settings(tmp_path, folder_meta="meta")
    db = Database(settings.data_dir / "atelier.db")
    db.migrate()
    db.set_setting(REFERENCES_SETTING, "Refs")
    names = ["refs", "References", "images", "INBOX", "meta", "_original", "_trash", "_x", "a/b", "", "Extras"]
    db.set_setting(STORAGE_SETTING, {name: ["other"] for name in names})
    folders = file_folders(db, settings)
    assert [name for name in names if folders.kinds_of(name) is not None] == ["Extras"]


@pytest.mark.parametrize("saved", [None, [], "x", {"Extras": []}, {"Extras": "audio"}, {"Extras": ["film", 3]}])
def test_a_setting_without_a_known_kind_makes_no_storage(db, settings, saved):
    db.set_setting(STORAGE_SETTING, saved)
    assert file_folders(db, settings).kinds_of("Extras") is None


def test_other_accepts_every_file():
    folders = FileFolders({"extras": frozenset({"other"})})
    assert all(folders.accepts("Extras", name) for name in ("a.png", "a.mp4", "a.wav", "a.txt", "a.docx", "README"))
