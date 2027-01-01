import os
import re
from pathlib import Path

import pytest
from PIL import Image

from visuai_atelier.db import Database
from visuai_atelier.handover import Publication, create_handover
from visuai_atelier.clips import ClipError
from visuai_atelier.handover.webtemp import FILENAME_RE, TOKEN_RE, WebtempHandover


from .conftest import make_clip


def make_image(path: Path, fmt: str, size=(32, 32)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, "green").save(path, format=fmt)
    return path


@pytest.fixture
def db(settings) -> Database:
    database = Database(settings.data_dir / "atelier.db")
    database.migrate()
    return database


@pytest.fixture
def handover(settings, db, clock) -> WebtempHandover:
    return WebtempHandover(settings, db, clock)


@pytest.fixture
def png(settings) -> Path:
    return make_image(settings.base_dir / "Film" / "References" / "F1 sheet.png", "PNG")


@pytest.fixture
def jpg(settings) -> Path:
    return make_image(settings.base_dir / "Film" / "References" / "jacket.jpeg", "JPEG")


def token_dirs(settings) -> list[Path]:
    return [p for p in settings.webtemp_dir.iterdir() if p.is_dir()] if settings.webtemp_dir.exists() else []


def test_token_has_at_least_128_bits(handover, png):
    publication = handover.publish([png])
    assert isinstance(publication, Publication)
    assert re.fullmatch(TOKEN_RE, publication.handle)
    assert len(publication.handle) >= 43
    assert len(publication.handle) * 6 >= 128


def test_tokens_unique_per_publish(handover, png):
    assert handover.publish([png]).handle != handover.publish([png]).handle


def test_publish_copies_files_in_order(handover, settings, png, jpg):
    original = png.read_bytes()
    publication = handover.publish([png, jpg])
    token = publication.handle
    assert publication.urls == (
        f"https://atelier.example.com/webtemp/{token}/ref-01.png",
        f"https://atelier.example.com/webtemp/{token}/ref-02.jpg",
    )
    assert (settings.webtemp_dir / token / "ref-01.png").read_bytes() == original
    assert png.read_bytes() == original


def test_published_names_hide_project_names(handover, png):
    url = handover.publish([png]).urls[0]
    assert "Film" not in url and "sheet" not in url


def test_extension_follows_content(handover, settings):
    disguised = make_image(settings.base_dir / "x" / "really-jpeg.png", "JPEG")
    assert handover.publish([disguised]).urls[0].endswith("/ref-01.jpg")


def phone_jpeg(path: Path, size=(32, 24)) -> Path:
    """A JPEG with a second embedded picture (as phones write it); Pillow reads its format as MPO."""
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, "green").save(path, format="MPO", save_all=True,
                                          append_images=[Image.new("RGB", (8, 6), "blue")])
    return path


def test_phone_jpeg_is_handed_over_as_jpeg(handover, settings):
    photo = phone_jpeg(settings.base_dir / "Film" / "References" / "IMG_0001.jpg")
    publication = handover.publish([photo])
    assert publication.urls[0].endswith("/ref-01.jpg")
    assert (settings.webtemp_dir / publication.handle / "ref-01.jpg").read_bytes() == photo.read_bytes()


def test_phone_jpeg_is_converted_where_the_model_takes_no_jpeg(handover, settings):
    photo = phone_jpeg(settings.base_dir / "Film" / "References" / "IMG_0002.jpg")
    publication = handover.publish([photo], formats=("png",))
    with Image.open(settings.webtemp_dir / publication.handle / "ref-01.png") as sent:
        assert (sent.format, sent.size) == ("PNG", (32, 24))


def test_expiry_uses_ttl(handover, clock, png):
    publication = handover.publish([png])
    assert (publication.expires_at - clock.now).total_seconds() == 60 * 60


@pytest.mark.parametrize("kind", ["txt", "gif", "svg", "png-with-text", "truncated-png"])
def test_publish_rejects_non_image_formats(handover, settings, tmp_path, png, kind):
    if kind == "txt":
        bad = tmp_path / "notes.txt"
        bad.write_text("hello")
    elif kind == "gif":
        bad = make_image(tmp_path / "anim.gif", "GIF")
    elif kind == "svg":
        bad = tmp_path / "vector.svg"
        bad.write_text('<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>')
    elif kind == "png-with-text":
        bad = tmp_path / "fake.png"
        bad.write_text("not really a png")
    else:
        bad = tmp_path / "cut.png"
        bad.write_bytes(png.read_bytes()[:60])
    with pytest.raises(ValueError):
        handover.publish([png, bad])
    assert token_dirs(settings) == []


def test_publish_rejects_empty_list(handover):
    with pytest.raises(ValueError):
        handover.publish([])


def test_resolve_valid(handover, settings, png):
    publication = handover.publish([png])
    assert handover.resolve(publication.handle, "ref-01.png") == settings.webtemp_dir / publication.handle / "ref-01.png"


@pytest.mark.parametrize("filename", ["ref-01.txt", "../x", "ref-1.png", "ref-02.png", "REF-01.PNG", ""])
def test_resolve_wrong_name(handover, png, filename):
    publication = handover.publish([png])
    assert handover.resolve(publication.handle, filename) is None


@pytest.mark.parametrize("token", ["", "short", "A" * 43, "../" + "A" * 40, "A" * 44])
def test_resolve_wrong_token(handover, png, token):
    handover.publish([png])
    assert handover.resolve(token, "ref-01.png") is None


def test_resolve_after_expiry_returns_none(handover, settings, clock, png):
    publication = handover.publish([png])
    clock.advance(minutes=61)
    assert (settings.webtemp_dir / publication.handle / "ref-01.png").exists()
    assert handover.resolve(publication.handle, "ref-01.png") is None


def test_purge_deletes_expired_keeps_live(handover, settings, clock, png):
    old = handover.publish([png])
    clock.advance(minutes=30)
    live = handover.publish([png])
    clock.advance(minutes=31)
    assert handover.purge_expired() == 1
    assert not (settings.webtemp_dir / old.handle).exists()
    assert (settings.webtemp_dir / live.handle).exists()
    assert handover.resolve(live.handle, "ref-01.png") is not None


def test_purge_removes_orphan_dirs_older_than_ttl(handover, settings, clock):
    old_orphan = settings.webtemp_dir / ("O" * 43)
    young_orphan = settings.webtemp_dir / ("Y" * 43)
    for folder, age_minutes in ((old_orphan, 120), (young_orphan, 1)):
        folder.mkdir(parents=True)
        (folder / "ref-01.png").write_bytes(b"x")
        stamp = (clock.now.timestamp() - age_minutes * 60)
        os.utime(folder, (stamp, stamp))
    assert handover.purge_expired() == 1
    assert not old_orphan.exists()
    assert young_orphan.exists()


def test_purge_ignores_stray_files(handover, settings, clock):
    settings.webtemp_dir.mkdir(parents=True, exist_ok=True)
    stray = settings.webtemp_dir / "readme.txt"
    stray.write_text("x")
    assert handover.purge_expired() == 0


def test_release_deletes_immediately(handover, settings, png):
    publication = handover.publish([png])
    handover.release(publication.handle)
    assert not (settings.webtemp_dir / publication.handle).exists()
    assert handover.resolve(publication.handle, "ref-01.png") is None


def test_release_unknown_handle_is_harmless(handover):
    handover.release("Z" * 43)
    handover.release("../../etc")


def test_create_handover_webtemp(settings, db, clock):
    assert isinstance(create_handover(settings, db, clock), WebtempHandover)


def test_filename_pattern():
    assert re.fullmatch(FILENAME_RE, "ref-16.webp")
    assert not re.fullmatch(FILENAME_RE, "ref-16.gif")


def test_purge_never_touches_folders_that_are_not_tokens(handover, settings, clock):
    # Defence in depth: whatever ends up in the webtemp folder (a misconfigured
    # WEBTEMP_DIRNAME, Synology's @eaDir, a project), only token folders go.
    stamp = clock.now.timestamp() - 24 * 3600
    for name in ("Film", "@eaDir", "#recycle", "O" * 42):
        folder = settings.webtemp_dir / name
        folder.mkdir(parents=True)
        os.utime(folder, (stamp, stamp))
    assert handover.purge_expired() == 0
    for name in ("Film", "@eaDir", "#recycle", "O" * 42):
        assert (settings.webtemp_dir / name).is_dir()


def test_publish_converts_formats_the_model_does_not_take(handover, settings):
    webp = make_image(settings.base_dir / "Film" / "References" / "pose.webp", "WEBP", size=(64, 48))
    publication = handover.publish([webp], formats=("png", "jpg"))
    assert publication.urls[0].endswith("/ref-01.png")
    with Image.open(settings.webtemp_dir / publication.handle / "ref-01.png") as out:
        assert (out.format, out.size) == ("PNG", (64, 48))


def test_publish_keeps_allowed_formats(handover, settings, jpg):
    publication = handover.publish([jpg], formats=("png", "jpg"))
    assert publication.urls[0].endswith("/ref-01.jpg")
    assert (settings.webtemp_dir / publication.handle / "ref-01.jpg").read_bytes() == jpg.read_bytes()


def test_publish_without_formats_keeps_webp(handover, settings):
    webp = make_image(settings.base_dir / "Film" / "References" / "pose.webp", "WEBP")
    publication = handover.publish([webp])
    assert publication.urls[0].endswith("/ref-01.webp")
    assert (settings.webtemp_dir / publication.handle / "ref-01.webp").read_bytes() == webp.read_bytes()


def test_publish_shrinks_references_above_the_pixel_limit(handover, settings):
    big = make_image(settings.base_dir / "Film" / "References" / "photo.jpg", "JPEG", size=(400, 300))
    publication = handover.publish([big], formats=("png", "jpg"), max_pixels=30_000)
    assert publication.urls[0].endswith("/ref-01.png")
    with Image.open(settings.webtemp_dir / publication.handle / "ref-01.png") as out:
        assert out.size[0] * out.size[1] <= 30_000
        assert out.size == (200, 150)


def test_publish_keeps_references_within_the_pixel_limit(handover, settings, jpg):
    publication = handover.publish([jpg], formats=("png", "jpg"), max_pixels=36_000_000)
    assert (settings.webtemp_dir / publication.handle / "ref-01.jpg").read_bytes() == jpg.read_bytes()


@pytest.mark.parametrize("extension", ["mp4", "mov"])
def test_publish_a_clip(handover, settings, extension):
    clip = make_clip(settings.base_dir / f"S01.{extension}", container=extension)
    publication = handover.publish_clip(clip, job_id="job")
    (url,) = publication.urls
    assert url == f"https://atelier.example.com/webtemp/{publication.handle}/ref-01.{extension}"
    published = handover.resolve(publication.handle, f"ref-01.{extension}")
    assert published.read_bytes() == clip.read_bytes()
    handover.release(publication.handle)
    assert token_dirs(settings) == []


def test_a_broken_clip_is_not_published(handover, settings):
    broken = settings.base_dir / "S01.mp4"
    broken.write_bytes(b"<html>")
    with pytest.raises(ClipError):
        handover.publish_clip(broken)
    assert token_dirs(settings) == []
