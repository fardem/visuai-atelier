"""Folder views and cached thumbnails for the gallery."""

import hashlib
import os
import threading
import time
import uuid
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image, ImageOps

from .projects import RESERVED_PREFIXES, NotFound, resolve_inside

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
THUMB_MAX_EDGE = 384
THUMBS_DIRNAME = "thumbs"
USED_MARK_SECONDS = 24 * 3600


@dataclass(frozen=True)
class ImageEntry:
    name: str
    rel_path: str
    size_bytes: int
    mtime: float


@dataclass(frozen=True)
class FolderView:
    rel: str
    subfolders: list[str]
    images: list[ImageEntry]


def is_image_name(name: str) -> bool:
    return Path(name).suffix.lower() in IMAGE_EXTS


def list_folder(project_dir: Path, rel: str) -> FolderView:
    """Images (newest first) and visible subfolders of a folder inside a project."""
    root = project_dir.resolve()
    folder = resolve_inside(root, rel) if rel else root
    if not folder.is_dir():
        raise NotFound(rel)
    subfolders: list[str] = []
    images: list[ImageEntry] = []
    for entry in folder.iterdir():
        if entry.name.startswith(RESERVED_PREFIXES):
            continue
        if entry.is_dir():
            subfolders.append(entry.name)
        elif entry.is_file() and is_image_name(entry.name):
            stat = entry.stat()
            images.append(
                ImageEntry(
                    name=entry.name,
                    rel_path=entry.relative_to(root).as_posix(),
                    size_bytes=stat.st_size,
                    mtime=stat.st_mtime,
                )
            )
    subfolders.sort(key=str.casefold)
    images.sort(key=lambda image: image.mtime, reverse=True)
    rel_posix = folder.relative_to(root).as_posix()
    return FolderView(rel="" if rel_posix == "." else rel_posix, subfolders=subfolders, images=images)


def _cached(target: Path) -> bool:
    """True if the thumbnail exists; marks it as used (at most once a day) for pruning."""
    try:
        age = time.time() - target.stat().st_mtime
    except FileNotFoundError:
        return False
    if age > USED_MARK_SECONDS:
        os.utime(target)
    return True


def thumbnail(
    data_dir: Path,
    file: Path,
    max_edge: int = THUMB_MAX_EDGE,
    slots: threading.BoundedSemaphore | None = None,
) -> Path:
    """WebP thumbnail, cached by path, modification time and size of the source.

    slots limits how many thumbnails are rendered at once (memory on small machines).
    """
    stat = file.stat()
    key = hashlib.sha1(f"{file.resolve()}|{stat.st_mtime_ns}|{stat.st_size}|{max_edge}".encode()).hexdigest()
    target = data_dir / THUMBS_DIRNAME / f"{key}.webp"
    if _cached(target):
        return target
    with slots or nullcontext():
        if _cached(target):  # rendered by another request while this one waited
            return target
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_suffix(f".{uuid.uuid4().hex}.tmp")
        try:
            with Image.open(file) as source:
                img = ImageOps.exif_transpose(source)
                img = img.convert("RGBA" if "A" in img.getbands() else "RGB")
                img.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
                img.save(partial, format="WEBP", quality=80)
            partial.replace(target)
        finally:
            partial.unlink(missing_ok=True)
    return target


def prune_thumbnails(data_dir: Path, now: datetime, days: int) -> int:
    """Delete thumbnails unused for `days` days and leftover temp files; return how many."""
    folder = data_dir / THUMBS_DIRNAME
    if not folder.is_dir():
        return 0
    unused_before = (now - timedelta(days=days)).timestamp()
    stale_before = (now - timedelta(hours=1)).timestamp()
    removed = 0
    for entry in folder.iterdir():
        if not entry.is_file():
            continue
        limit = unused_before if entry.suffix == ".webp" else stale_before if entry.suffix == ".tmp" else None
        if limit is not None and entry.stat().st_mtime < limit:
            entry.unlink(missing_ok=True)
            removed += 1
    return removed
