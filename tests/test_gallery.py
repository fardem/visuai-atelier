import os
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from PIL import Image

from visuail_atelier import gallery
from visuail_atelier.gallery import IMAGE_EXTS, list_folder, prune_thumbnails, thumbnail
from visuail_atelier.projects import NotFound, create_project


def make_image(path: Path, size=(64, 32), color="red", fmt=None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path, format=fmt)
    return path


def set_mtime(path: Path, seconds: int) -> None:
    os.utime(path, (seconds, seconds))


@pytest.fixture
def project(settings) -> Path:
    return create_project(settings, "Film")


def test_image_extensions():
    assert IMAGE_EXTS == {".png", ".jpg", ".jpeg", ".webp"}


def test_lists_only_images(project):
    make_image(project / "Bilder" / "a.png")
    make_image(project / "Bilder" / "b.JPG", fmt="JPEG")
    make_image(project / "Bilder" / "c.webp")
    (project / "Bilder" / "notes.txt").write_text("x")
    view = list_folder(project, "Bilder")
    assert sorted(entry.name for entry in view.images) == ["a.png", "b.JPG", "c.webp"]
    assert {entry.rel_path for entry in view.images} == {"Bilder/a.png", "Bilder/b.JPG", "Bilder/c.webp"}


def test_newest_first(project):
    for index, name in enumerate(["old.png", "mid.png", "new.png"]):
        set_mtime(make_image(project / "Bilder" / name), 1_000_000 + index * 100)
    assert [entry.name for entry in list_folder(project, "Bilder").images] == ["new.png", "mid.png", "old.png"]


def test_subfolders_listed_without_internal_ones(project):
    view = list_folder(project, "")
    assert view.subfolders == ["Bilder", "Eingang", "Referenzen"]


def test_nested_subfolder(project):
    make_image(project / "Shots" / "S01" / "x.png")
    assert [entry.rel_path for entry in list_folder(project, "Shots/S01").images] == ["Shots/S01/x.png"]


def test_list_folder_rejects_escape(project):
    with pytest.raises(NotFound):
        list_folder(project, "../..")


def test_list_folder_missing(project):
    with pytest.raises(NotFound):
        list_folder(project, "Nope")


def test_thumbnail_max_edge(settings, project):
    source = make_image(project / "Bilder" / "wide.png", size=(2000, 1000))
    thumb = thumbnail(settings.data_dir, source)
    with Image.open(thumb) as img:
        assert img.size == (384, 192)
        assert img.format == "WEBP"


def test_thumbnail_cached(settings, project):
    source = make_image(project / "Bilder" / "a.png", size=(800, 800))
    first = thumbnail(settings.data_dir, source)
    stamp = first.stat().st_mtime_ns
    second = thumbnail(settings.data_dir, source)
    assert second == first
    assert second.stat().st_mtime_ns == stamp


def test_thumbnail_refreshed_when_source_changes(settings, project):
    source = make_image(project / "Bilder" / "a.png", size=(800, 800))
    first = thumbnail(settings.data_dir, source)
    make_image(source, size=(800, 400), color="blue")
    set_mtime(source, 2_000_000)
    assert thumbnail(settings.data_dir, source) != first


def test_gallery_page_renders(client, project):
    make_image(project / "Bilder" / "F1_v1.png")
    response = client.get("/projects/Film/gallery", params={"path": "Bilder"})
    assert response.status_code == 200
    assert "F1_v1.png" in response.text
    assert "/thumbs/Film/Bilder/F1_v1.png" in response.text


def test_gallery_unknown_project_404(client):
    assert client.get("/projects/Nope/gallery").status_code == 404


def test_gallery_traversal_404(client, project):
    assert client.get("/projects/Film/gallery", params={"path": "../.."}).status_code == 404


def test_file_route_serves_image(client, project):
    make_image(project / "Bilder" / "a.png")
    response = client.get("/files/Film/Bilder/a.png")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/png"


def test_file_route_rejects_traversal(client, settings, project):
    make_image(settings.base_dir / "secret.png")
    assert client.get("/files/Film/..%2F..%2Fsecret.png").status_code == 404
    assert client.get("/files/Film/Bilder/%2E%2E/%2E%2E/secret.png").status_code == 404


def test_file_route_rejects_non_image(client, project):
    (project / "Bilder" / "notes.txt").write_text("x")
    assert client.get("/files/Film/Bilder/notes.txt").status_code == 404


def test_thumb_route(client, project):
    make_image(project / "Bilder" / "a.png", size=(1000, 500))
    response = client.get("/thumbs/Film/Bilder/a.png")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/webp"


def test_thumb_route_broken_image_404(client, project):
    (project / "Bilder" / "broken.png").write_bytes(b"not an image")
    assert client.get("/thumbs/Film/Bilder/broken.png").status_code == 404


def test_thumbnail_hit_marks_old_thumbnail_as_used(settings, project):
    source = make_image(project / "Bilder" / "a.png")
    thumb = thumbnail(settings.data_dir, source)
    set_mtime(thumb, int(time.time()) - 3 * 86400)
    thumbnail(settings.data_dir, source)
    assert time.time() - thumb.stat().st_mtime < 60


def test_prune_thumbnails_removes_unused(settings, project):
    now = datetime.now(UTC)
    old = thumbnail(settings.data_dir, make_image(project / "Bilder" / "old.png"))
    young = thumbnail(settings.data_dir, make_image(project / "Bilder" / "young.png"))
    stale_tmp = settings.data_dir / "thumbs" / "x.1234.tmp"
    stale_tmp.write_bytes(b"half")
    set_mtime(old, int((now - timedelta(days=31)).timestamp()))
    set_mtime(stale_tmp, int((now - timedelta(hours=2)).timestamp()))
    assert prune_thumbnails(settings.data_dir, now, days=30) == 2
    assert not old.exists() and not stale_tmp.exists()
    assert young.exists()


def test_prune_thumbnails_without_cache_folder(settings):
    assert prune_thumbnails(settings.data_dir, datetime.now(UTC), days=30) == 0


def test_same_thumbnail_rendered_twice_at_once(settings, project, monkeypatch):
    source = make_image(project / "Bilder" / "a.png")
    barrier = threading.Barrier(2, timeout=5)
    save = Image.Image.save

    def save_together(self, fp, *args, **kwargs):
        barrier.wait()  # both threads write their temp file at the same moment
        return save(self, fp, *args, **kwargs)

    monkeypatch.setattr(Image.Image, "save", save_together)
    errors = []

    def render():
        try:
            thumbnail(settings.data_dir, source)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=render, daemon=True) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert errors == []


def test_thumbnail_renders_are_bounded(settings, project, monkeypatch):
    sources = [make_image(project / "Bilder" / f"{i}.png") for i in range(4)]
    active, peak, lock = [0], [0], threading.Lock()
    transpose = gallery.ImageOps.exif_transpose

    def slow_transpose(img, **kwargs):
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        time.sleep(0.05)
        with lock:
            active[0] -= 1
        return transpose(img, **kwargs)

    monkeypatch.setattr(gallery.ImageOps, "exif_transpose", slow_transpose)
    slots = threading.BoundedSemaphore(1)
    threads = [threading.Thread(target=thumbnail, args=(settings.data_dir, s), kwargs={"slots": slots}, daemon=True)
               for s in sources]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
    assert peak[0] == 1
    assert len(list((settings.data_dir / "thumbs").glob("*.webp"))) == 4


def test_thumb_route_huge_image_404(client, project, monkeypatch):
    make_image(project / "Bilder" / "huge.png", size=(64, 64))
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 100)  # 64×64 is now a "decompression bomb"
    assert client.get("/thumbs/Film/Bilder/huge.png").status_code == 404
