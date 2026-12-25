import hashlib
import os
from pathlib import Path

import pytest
from PIL import Image, ImageCms

from visuai_atelier.handover.webtemp import WebtempHandover
from visuai_atelier.imaging import fit_exact, image_extension, png_within_limit, save_png, shrink_to_limit


def row_coded(width: int, height: int) -> Image.Image:
    """Each row y has the colour (y % 256, y // 256, 0), so crops can be checked by row."""
    img = Image.new("RGB", (width, height))
    for y in range(height):
        img.paste((y % 256, y // 256, 0), (0, y, width, y + 1))
    return img


def column_coded(width: int, height: int) -> Image.Image:
    img = Image.new("RGB", (width, height))
    for x in range(width):
        img.paste((x % 256, x // 256, 0), (x, 0, x + 1, height))
    return img


def code_at(img: Image.Image, xy: tuple[int, int]) -> int:
    r, g, _ = img.getpixel(xy)
    return r + 256 * g


def noisy_png(path: Path, size=(400, 400)) -> Path:
    Image.frombytes("RGB", size, os.urandom(size[0] * size[1] * 3)).save(path)
    return path


def test_crop_1920x1088_to_1080():
    out = fit_exact(row_coded(1920, 1088), 1920, 1080)
    assert out.size == (1920, 1080)
    assert code_at(out, (0, 0)) == 4  # rows 0-3 dropped
    assert code_at(out, (0, 1079)) == 1083  # rows 1084-1087 dropped


def test_crop_1088x1920_to_1080_width():
    out = fit_exact(column_coded(1088, 1920), 1080, 1920)
    assert out.size == (1080, 1920)
    assert code_at(out, (0, 0)) == 4
    assert code_at(out, (1079, 0)) == 1083


def test_scale_4096x2304_to_1920x1080():
    out = fit_exact(Image.new("RGB", (4096, 2304), "white"), 1920, 1080)
    assert out.size == (1920, 1080)


def test_square_to_16_9_center_crop():
    square = Image.new("RGB", (1024, 1024), (255, 0, 0))
    square.paste((0, 0, 255), (0, 512, 1024, 1024))  # top red, bottom blue
    out = fit_exact(square, 1920, 1080)
    assert out.size == (1920, 1080)
    assert out.getpixel((960, 5)) == (255, 0, 0)
    assert out.getpixel((960, 1074)) == (0, 0, 255)
    # 1024 -> 1920 tall, 420 rows cut on each side: the red/blue edge stays in the middle.
    assert out.getpixel((960, 530)) == (255, 0, 0)
    assert out.getpixel((960, 550)) == (0, 0, 255)


def test_identity_when_exact():
    src = row_coded(64, 32)
    out = fit_exact(src, 64, 32)
    assert out.size == (64, 32)
    assert out.tobytes() == src.tobytes()


def test_jpeg_saved_as_png_rgb(tmp_path):
    jpeg = tmp_path / "in.jpg"
    Image.new("RGB", (40, 30), "orange").save(jpeg, format="JPEG")
    with Image.open(jpeg) as img:
        save_png(img, tmp_path / "out.png")
    with Image.open(tmp_path / "out.png") as out:
        assert out.format == "PNG"
        assert out.mode == "RGB"
        assert out.size == (40, 30)


def test_alpha_kept(tmp_path):
    save_png(Image.new("RGBA", (10, 10), (1, 2, 3, 100)), tmp_path / "a.png")
    with Image.open(tmp_path / "a.png") as out:
        assert out.mode == "RGBA"
        assert out.getpixel((0, 0)) == (1, 2, 3, 100)


def test_icc_profile_kept_through_crop(tmp_path):
    icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    src = tmp_path / "icc.png"
    Image.new("RGB", (40, 24), "teal").save(src, icc_profile=icc)
    with Image.open(src) as img:
        save_png(fit_exact(img, 32, 24), tmp_path / "out.png")
    with Image.open(tmp_path / "out.png") as out:
        assert out.info.get("icc_profile") == icc


def test_save_png_leaves_no_temp_file(tmp_path):
    save_png(Image.new("RGB", (8, 8)), tmp_path / "x.png")
    assert [p.name for p in tmp_path.iterdir()] == ["x.png"]


def test_shrink_to_limit_below_max(tmp_path):
    src = noisy_png(tmp_path / "small.png", (20, 20))
    dst = shrink_to_limit(src, tmp_path / "copy.png", max_bytes=10_000_000)
    assert dst.read_bytes() == src.read_bytes()


def test_shrink_to_limit_above_max(tmp_path):
    src = noisy_png(tmp_path / "big.png")
    limit = src.stat().st_size // 3
    dst = shrink_to_limit(src, tmp_path / "out.png", max_bytes=limit)
    assert dst.stat().st_size <= limit
    with Image.open(dst) as out:
        assert out.format == "PNG"
        assert out.width < 400
        assert out.width / out.height == pytest.approx(1.0, abs=0.01)


def test_webtemp_publish_shrinks_large_file(settings, clock, tmp_path):
    from visuai_atelier.db import Database

    db = Database(settings.data_dir / "atelier.db")
    db.migrate()
    handover = WebtempHandover(settings, db, clock)
    src = noisy_png(tmp_path / "big.png")
    before = hashlib.sha256(src.read_bytes()).hexdigest()
    limit = src.stat().st_size // 3

    publication = handover.publish([src], max_bytes=limit)

    published = settings.webtemp_dir / publication.handle / "ref-01.png"
    assert published.stat().st_size <= limit
    assert hashlib.sha256(src.read_bytes()).hexdigest() == before


def test_webtemp_publish_large_jpeg_becomes_png(settings, clock, tmp_path):
    from visuai_atelier.db import Database

    db = Database(settings.data_dir / "atelier.db")
    db.migrate()
    handover = WebtempHandover(settings, db, clock)
    src = tmp_path / "big.jpg"
    Image.frombytes("RGB", (400, 400), os.urandom(400 * 400 * 3)).save(src, format="JPEG", quality=95)

    publication = handover.publish([src], max_bytes=src.stat().st_size // 4)

    assert publication.urls[0].endswith("/ref-01.png")
    assert (settings.webtemp_dir / publication.handle / "ref-01.png").is_file()


def test_image_extension_rejects_huge_image(tmp_path, monkeypatch):
    path = tmp_path / "huge.png"
    Image.new("RGB", (64, 64)).save(path)
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 100)
    with pytest.raises(ValueError):
        image_extension(path)


@pytest.mark.parametrize("fmt", ["JPEG", "WEBP", "PNG"])
def test_image_extension_rejects_a_truncated_jpeg(tmp_path, fmt):
    whole, cut = tmp_path / "whole", tmp_path / "cut"
    Image.frombytes("RGB", (400, 400), os.urandom(400 * 400 * 3)).save(whole, format=fmt)
    cut.write_bytes(whole.read_bytes()[:whole.stat().st_size // 3])
    assert image_extension(whole) == {"JPEG": "jpg"}.get(fmt, fmt.lower())
    with pytest.raises(ValueError, match="not a readable image"):
        image_extension(cut)


def test_converted_reference_respects_max_bytes(settings, clock, tmp_path):
    from visuai_atelier.db import Database

    db = Database(settings.data_dir / "atelier.db")
    db.migrate()
    handover = WebtempHandover(settings, db, clock)
    src = tmp_path / "noise.webp"
    Image.frombytes("RGB", (400, 400), os.urandom(400 * 400 * 3)).save(src, format="WEBP", quality=90)
    limit = 50_000

    publication = handover.publish([src], max_bytes=limit, formats=("png", "jpg"))

    published = settings.webtemp_dir / publication.handle / "ref-01.png"
    assert published.stat().st_size <= limit
    with Image.open(published) as out:
        assert out.format == "PNG"


def test_png_within_pixel_limit_keeps_the_aspect_ratio(tmp_path):
    src = tmp_path / "wide.jpg"
    Image.new("RGB", (400, 200), "teal").save(src, "JPEG")
    png_within_limit(src, tmp_path / "out.png", None, max_pixels=20_000)
    with Image.open(tmp_path / "out.png") as out:
        width, height = out.size
        assert out.format == "PNG"
    assert width * height <= 20_000
    assert (width, height) == (200, 100)


def test_png_within_pixel_limit_leaves_small_images(tmp_path):
    src = tmp_path / "small.png"
    Image.new("RGB", (100, 50), "teal").save(src, "PNG")
    png_within_limit(src, tmp_path / "out.png", None, max_pixels=20_000)
    with Image.open(tmp_path / "out.png") as out:
        assert out.size == (100, 50)
