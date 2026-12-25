"""Exact output sizes, PNG saving and size limits for reference images."""

import math
import shutil
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

SHRINK_STEP = 0.85
# Pillow reads a JPEG with a second embedded picture (phones: gain map, depth) as MPO; its first picture is the JPEG.
EXTENSIONS = {"PNG": "png", "JPEG": "jpg", "MPO": "jpg", "WEBP": "webp"}
MIN_EDGE = 16


def image_extension(path: Path) -> str:
    """Extension for the real image format; ValueError for anything but a complete PNG, JPEG or WebP."""
    try:
        with Image.open(path) as img:
            fmt = img.format
            img.verify()
        if fmt in EXTENSIONS:
            with Image.open(path) as img:
                img.load()  # verify() reads no pixels and accepts a JPEG that ends too early
    except Image.DecompressionBombError as exc:
        raise ValueError(f"image too large: {path.name}") from exc
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise ValueError(f"not a readable image: {path.name}") from exc
    if fmt not in EXTENSIONS:
        raise ValueError(f"unsupported image format {fmt}: {path.name}")
    return EXTENSIONS[fmt]


def fit_exact(img: Image.Image, width: int, height: int) -> Image.Image:
    """Scale so both edges cover the target, then crop the centre to exactly width x height."""
    w, h = img.size
    factor = max(width / w, height / h)
    if factor != 1:
        size = (max(width, math.ceil(w * factor)), max(height, math.ceil(h * factor)))
        img = img.resize(size, Image.Resampling.LANCZOS)
        w, h = img.size
    left = (w - width) // 2
    top = (h - height) // 2
    if (left, top, w, h) == (0, 0, width, height):
        return img
    return img.crop((left, top, left + width, top + height))


def _has_alpha(img: Image.Image) -> bool:
    return "A" in img.getbands() or "transparency" in img.info


def save_png(img: Image.Image, path: Path, *, optimize: bool = False) -> None:
    """Save as PNG: RGBA if the image has transparency, else RGB; keeps the ICC profile.

    Writes to a temporary name first, so a half-written file never shows up on the share.
    """
    icc = img.info.get("icc_profile")
    out = img.convert("RGBA" if _has_alpha(img) else "RGB")
    partial = path.with_name(f".{path.name}.partial")
    params = {"optimize": optimize}
    if icc:
        params["icc_profile"] = icc
    try:
        out.save(partial, format="PNG", **params)
        partial.replace(path)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise


def pixel_count(path: Path) -> int:
    """Width times height, read from the header only."""
    with Image.open(path) as img:
        return img.width * img.height


def png_within_limit(src: Path, dst: Path, max_bytes: int | None, *, max_pixels: int | None = None) -> Path:
    """Write src to dst as PNG (EXIF-rotated): scaled to at most max_pixels, then down until it fits max_bytes."""
    with Image.open(src) as source:
        img = ImageOps.exif_transpose(source)
        img.load()
    if max_pixels is not None and img.width * img.height > max_pixels:
        factor = math.sqrt(max_pixels / (img.width * img.height))
        size = (max(1, math.floor(img.width * factor)), max(1, math.floor(img.height * factor)))
        img = img.resize(size, Image.Resampling.LANCZOS)
    while True:
        save_png(img, dst, optimize=max_bytes is not None)
        if max_bytes is None or dst.stat().st_size <= max_bytes:
            return dst
        width, height = (int(edge * SHRINK_STEP) for edge in img.size)
        if min(width, height) < MIN_EDGE:
            dst.unlink(missing_ok=True)
            raise ValueError(f"cannot shrink {src.name} below {max_bytes} bytes")
        img = img.resize((width, height), Image.Resampling.LANCZOS)


def shrink_to_limit(src: Path, dst: Path, max_bytes: int) -> Path:
    """Copy src to dst if it fits max_bytes; else write an optimised PNG, scaled down until it fits."""
    if src.stat().st_size <= max_bytes:
        shutil.copyfile(src, dst)
        return dst
    return png_within_limit(src, dst, max_bytes)
