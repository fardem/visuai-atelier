"""Folder views and cached thumbnails for the gallery."""

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageOps

from .projects import RESERVED_PREFIXES, NotFound, resolve_inside

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
THUMB_MAX_EDGE = 384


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


def thumbnail(data_dir: Path, file: Path, max_edge: int = THUMB_MAX_EDGE) -> Path:
    """WebP thumbnail, cached by path, modification time and size of the source."""
    stat = file.stat()
    key = hashlib.sha1(f"{file.resolve()}|{stat.st_mtime_ns}|{stat.st_size}|{max_edge}".encode()).hexdigest()
    target = data_dir / "thumbs" / f"{key}.webp"
    if target.exists():
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(file) as source:
        img = ImageOps.exif_transpose(source)
        img = img.convert("RGBA" if "A" in img.getbands() else "RGB")
        img.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
        partial = target.with_suffix(f".{os.getpid()}.tmp")
        img.save(partial, format="WEBP", quality=80)
    partial.replace(target)
    return target
