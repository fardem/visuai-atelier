"""How often a page touches the project folders. They lie on a network share, where each access takes milliseconds."""

import collections
import errno
import os
import re

import pytest
from jinja2 import meta

from visuai_atelier.gallery import list_folder, list_tree
from visuai_atelier.projects import create_project, list_projects, read_existing
from visuai_atelier.web.deps import TEMPLATES

from .test_gallery import make_image
from .test_generate_web import make_job, web  # noqa: F401
from .test_inbox import add_result

IMAGES = 40


class CountedEntry:
    """os.DirEntry whose stat is counted; its type comes with the listing and costs nothing."""

    def __init__(self, entry, count):
        self._entry, self._count = entry, count

    def __getattr__(self, name):
        return getattr(self._entry, name)

    def __fspath__(self):
        return self._entry.path

    def stat(self, **kwargs):
        self._count["stat"] += 1
        return self._entry.stat(**kwargs)


@pytest.fixture
def access(web, monkeypatch):
    """access(url) loads a page and returns the accesses below BASE_DIR by kind."""
    for number in range(15):
        create_project(web.settings, f"Project {number:02d}")
    for number in range(IMAGES):
        make_image(web.project / "References" / f"r{number:02d}.png", size=(8, 8))
    count: collections.Counter[str] = collections.Counter()
    base = str(web.settings.base_dir)

    def counted(name):
        original = getattr(os, name)

        def call(path=".", *args, **kwargs):
            below = not isinstance(path, int) and str(os.fspath(path)).startswith(base)
            count[name] += below
            found = original(path, *args, **kwargs)
            if name != "scandir" or not below:
                return found
            with found:
                return Listing([CountedEntry(entry, count) for entry in found])

        monkeypatch.setattr(os, name, call)

    class Listing(list):
        def __enter__(self):
            return iter(self)

        def __exit__(self, *exc):
            return None

    for name in ("stat", "lstat", "scandir", "listdir"):
        counted(name)

    def load(url: str) -> collections.Counter[str]:
        count.clear()
        response = web.client.get(url)
        assert response.status_code == 200, response.text
        return collections.Counter(count)

    return load


@pytest.mark.parametrize("url", ["/projects/Film/last-job", "/jobs/{job}/status", "/projects/Film/jobs?part=list",
                                 "/balance", "/projects/Film/model-fields?provider=openai"])
def test_fragments_read_no_project_list(web, access, url):
    job_id = make_job(web)
    assert access(url.format(job=job_id)).total() <= 3


@pytest.mark.parametrize("url", ["/projects/Film/library", "/projects/Film/generate", "/projects/Film/gallery"])
def test_lists_ask_once_per_image(access, url):
    # 41 images; the rest are the folders on the way, in any project count
    assert access(url)["stat"] <= IMAGES + 1 + 15


def test_the_gallery_lists_each_folder_once(web, access):
    folders = sum(entry.is_dir() and not entry.name.startswith("_") for entry in web.project.iterdir())
    # the project folder, its folders, and BASE_DIR for the project chip
    assert access("/projects/Film/gallery")["scandir"] <= 1 + folders + 1


def test_the_inbox_lists_each_folder_once(web, access):
    add_result(web.app.state.db, web.project)
    add_result(web.app.state.db, web.project, 2)
    with web.app.state.db.connect() as conn:
        conn.execute("UPDATE results SET inbox_path = 'Inbox/x.mp4' WHERE id = 'r2'")
    before = access("/projects/Film/inbox")["scandir"]
    (web.project / "Shots" / "S01" / "T03" / "x").mkdir(parents=True)
    assert access("/projects/Film/inbox")["scandir"] == before + 4


def test_details_ask_only_for_the_description_of_the_image(web, access):
    for number in range(IMAGES):
        (web.project / "_meta" / f"other{number}.json").write_text("{}")
    assert access("/projects/Film/details?path=References/r01.png").total() <= 40


FRAGMENTS = sorted(name for name in TEMPLATES.env.list_templates() if name.startswith("_"))
PAGE_ONLY = {"projects", "current_project", "active_nav", "inbox_count", "chip_page", "version", "user", "language_names"}


@pytest.mark.parametrize("name", FRAGMENTS)
def test_fragments_do_not_use_what_only_pages_get(name):
    source = TEMPLATES.env.loader.get_source(TEMPLATES.env, name)[0]
    assert meta.find_undeclared_variables(TEMPLATES.env.parse(source)) & PAGE_ONLY == set()


def test_pages_still_show_projects_and_inbox(web):
    create_project(web.settings, "Zweites")
    add_result(web.app.state.db, web.project)
    page = web.client.get("/projects/Film/jobs").text
    assert 'action="/projects/Zweites/select"' in page
    assert re.search(r'<span class="badge inbox-count">1</span>', page)


def test_links_to_folders_and_files_count_as_before(settings, tmp_path):
    project = create_project(settings, "Film")
    outside = tmp_path / "outside"
    make_image(outside / "x.png")
    (settings.base_dir / "Linked").symlink_to(outside, target_is_directory=True)
    (project / "Images" / "folder").symlink_to(outside, target_is_directory=True)
    (project / "Images" / "file.png").symlink_to(outside / "x.png")
    (project / "Images" / "broken.png").symlink_to(outside / "gone.png")
    (project / "Images" / "loop").symlink_to(project / "Images" / "loop")
    (settings.base_dir / "Loop").symlink_to(settings.base_dir / "Loop")
    make_image(project / "Images" / "a.png")
    assert list_projects(settings) == ["Film", "Linked"]
    view = list_folder(project, "Images")
    assert view.subfolders == ["folder"] and sorted(image.name for image in view.images) == ["a.png", "file.png"]
    tree = list_tree(project, "Images", "name")
    assert tree.subfolders == ["folder"] and [image.name for image in tree.sections[0].images] == ["a.png"]


def test_a_file_gone_since_the_listing_is_left_out(settings, monkeypatch):
    project = create_project(settings, "Film")
    make_image(project / "Images" / "a.png")
    make_image(project / "Images" / "b.png")
    scandir = os.scandir

    def then_deleted(path="."):
        with scandir(path) as listing:
            entries = list(listing)
        (project / "Images" / "b.png").unlink(missing_ok=True)

        class Listing(list):
            def __enter__(self):
                return iter(self)

            def __exit__(self, *exc):
                return None

        return Listing(entries)

    monkeypatch.setattr(os, "scandir", then_deleted)
    assert [image.name for image in list_folder(project, "Images").images] == ["a.png"]


@pytest.mark.parametrize("error", [errno.EIO, errno.EHOSTDOWN, errno.EACCES])
def test_a_failing_share_is_no_empty_folder(settings, monkeypatch, error):
    project = create_project(settings, "Film")
    make_image(project / "Images" / "a.png")

    class Failing:
        def __init__(self, entry):
            self.name, self.path = entry.name, entry.path
            self.is_dir, self.is_file, self.is_symlink = entry.is_dir, entry.is_file, entry.is_symlink

        def stat(self, **kwargs):
            raise OSError(error, os.strerror(error))

    with pytest.raises(OSError, match=os.strerror(error)):
        list_tree(project, "Images", "name", read=lambda path: [Failing(entry) for entry in read_existing(path)])


def test_a_folder_gone_since_the_listing_is_left_out(settings, monkeypatch):
    project = create_project(settings, "Film")
    make_image(project / "Images" / "a.png")
    (project / "Images" / "Old").mkdir()
    folder = project / "Images" / "Old"

    def read(path):
        entries = read_existing(path)
        if folder.exists():
            folder.rmdir()
        return entries

    assert [section.rel for section in list_tree(project, "Images", "name", read=read).sections] == ["Images"]
    assert not folder.exists()
