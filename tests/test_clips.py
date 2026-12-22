import av
import pytest
from PIL import Image

from tests.conftest import make_clip
from visuai_atelier.clips import ClipCache, ClipError, ClipFacts, clock_text, frame_at, poster, probe
from visuai_atelier.db import Database
from visuai_atelier.gallery import thumbnail


def near(pixel, wanted, tolerance=6):
    return all(abs(a - b) <= tolerance for a, b in zip(pixel, wanted, strict=True))


def test_probe(tmp_path):
    facts = probe(make_clip(tmp_path / "a.mp4", audio_seconds=1))
    assert (facts.width, facts.height, facts.codec, facts.fps, facts.has_audio) == (320, 180, "h264", 24.0, True)
    assert facts.duration == pytest.approx(0.5, abs=0.01)  # the picture, not the longer sound
    assert facts.codec_label == "H.264"
    assert not facts.frames_usable


def test_probe_h265(tmp_path):
    facts = probe(make_clip(tmp_path / "a.mp4", size=(1920, 1080), frames=2, codec="libx265"))
    assert (facts.codec, facts.codec_label, facts.has_audio, facts.frames_usable) == ("hevc", "H.265", False, True)


@pytest.mark.parametrize("width,height,usable", [
    (1920, 1080, True), (1440, 1080, True), (1080, 1440, True), (1664, 1248, True), (1080, 1080, True),
    (2176, 928, True), (1280, 720, False), (1920, 800, False)])
def test_frames_are_usable_from_1080p_on(width, height, usable):
    assert ClipFacts(width, height, 5.0, 24.0, "h264", False).frames_usable is usable


def test_an_attached_cover_is_not_the_clip(tmp_path):
    clip = make_clip(tmp_path / "a.mp4", audio_seconds=1, cover=True)
    with av.open(str(clip)) as container:
        assert [stream.codec_context.name for stream in container.streams.video] == ["h264", "mjpeg"]
    facts = probe(clip)
    assert (facts.width, facts.height, facts.codec, facts.fps, facts.has_audio) == (320, 180, "h264", 24.0, True)
    assert facts.duration == pytest.approx(0.5, abs=0.01)
    assert near(poster(clip).getpixel((50, 50)), (200, 40, 40))
    image, time = frame_at(clip, None)
    assert (image.size, time) == ((320, 180), pytest.approx(11 / 24, abs=0.001))
    assert near(image.getpixel((50, 50)), (130,) * 3)


def test_probe_refuses_other_files(tmp_path):
    path = tmp_path / "a.mp4"
    path.write_bytes(b"not a video")
    with pytest.raises(ClipError):
        probe(path)


@pytest.mark.parametrize("size", [(320, 180), (1280, 720)])
def test_colours_stay(tmp_path, size):
    image = poster(make_clip(tmp_path / "a.mp4", size=size))
    assert image.size == size
    assert near(image.getpixel((50, 50)), (200, 40, 40))


@pytest.mark.parametrize(("seconds", "number"), [
    (0, 0), (4 / 24, 4), (4.5 / 24, 4), (4.99 / 24, 4), (11 / 24, 11), (99, 11), (None, 11)])
def test_frame_at(tmp_path, seconds, number):
    clip = make_clip(tmp_path / "a.mp4", audio_seconds=1)
    image, time = frame_at(clip, seconds)
    assert time == pytest.approx(number / 24, abs=0.001)
    grey = 20 + 10 * number
    assert near(image.getpixel((50, 50)), (grey,) * 3 if number else (200, 40, 40))


def test_thumbnail_of_a_clip(tmp_path):
    thumb = thumbnail(tmp_path, make_clip(tmp_path / "a.mp4", size=(1280, 720)))
    with Image.open(thumb) as image:
        assert (image.format, image.size) == ("WEBP", (384, 216))


def test_cache_reads_a_file_once_also_after_a_move(settings, tmp_path, monkeypatch):
    db = Database(settings.data_dir / "atelier.db")
    db.migrate()
    cache = ClipCache(db)
    clip = make_clip(tmp_path / "a.mp4")
    first = cache.facts(clip)
    monkeypatch.setattr("visuai_atelier.clips.probe", lambda path: pytest.fail("read again"))
    assert cache.facts(clip.rename(tmp_path / "b.mp4")) == first
    assert cache.facts(tmp_path / "gone.mp4") is None


def test_clock_text():
    assert [clock_text(value) for value in (0.4, 5.04, 72)] == ["0:00", "0:05", "1:12"]
