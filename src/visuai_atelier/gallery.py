"""Folder views and cached thumbnails for the gallery."""

import hashlib
import os
import re
import time
import unicodedata
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Protocol

from PIL import Image, ImageOps

from . import clips
from .paging import Page
from .projects import (RESERVED_PREFIXES, NotFound, folder_names, is_gone, is_hidden_file, read_existing, read_folder,
                       resolve_inside)

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
VIDEO_EXTS = {".mp4", ".mov"}
AUDIO_EXTS = {".wav", ".mp3", ".flac", ".m4a", ".aiff", ".aif"}
TEXT_EXTS = {".txt", ".srt", ".md", ".pdf"}
KINDS = ("image", "video", "audio", "text", "other")
WITH_EXTENSION = re.compile(r"(.+)\.([A-Za-z0-9]{1,10})", re.DOTALL)
THUMB_MAX_EDGE = 384
POSTER_MAX_EDGE = 1280  # start picture of the player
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


def is_video_name(name: str) -> bool:
    return Path(name).suffix.lower() in VIDEO_EXTS


def is_media_name(name: str) -> bool:
    """What the gallery shows and manages; a reference has to be an image."""
    return is_image_name(name) or is_video_name(name)


def split_name(name: str) -> tuple[str, str]:
    """Stem and extension without its dot; "" for a name without one, such as `README` or `Notes of 3. May`."""
    found = WITH_EXTENSION.fullmatch(name)
    return (found[1], found[2]) if found else (name, "")


def file_kind(name: str) -> str:
    """One of KINDS, by the extension."""
    ending = f".{split_name(name)[1].lower()}"
    kinds = zip(KINDS, (IMAGE_EXTS, VIDEO_EXTS, AUDIO_EXTS, TEXT_EXTS))
    return next((kind for kind, endings in kinds if ending in endings), "other")


def shows_media(rel: str, name: str) -> bool:
    """Which files of the folder `rel` a list shows, unless storage.FileFolders.shows takes this place."""
    return is_media_name(name)


Shows = Callable[[str, str], bool]


def list_folder(project_dir: Path, rel: str, shows: Shows = shows_media) -> FolderView:
    """The files that `shows` lets through (newest first) and visible subfolders of a folder inside a project."""
    folder, own_rel = _folder_in(project_dir, rel)
    try:
        subfolders, images = _contents(read_folder(folder), own_rel, shows)
    except (FileNotFoundError, NotADirectoryError):
        raise NotFound(rel) from None
    images.sort(key=lambda image: image.mtime, reverse=True)
    return FolderView(rel=own_rel, subfolders=subfolders, images=images)


def _folder_in(project_dir: Path, rel: str) -> tuple[Path, str]:
    """The resolved folder and its path relative to the project ("" = the project itself)."""
    root = project_dir.resolve()
    folder = resolve_inside(root, rel) if rel else root
    own_rel = folder.relative_to(root).as_posix()
    return folder, "" if own_rel == "." else own_rel


def _contents(entries: Iterable[os.DirEntry[str]], rel: str, shows: Shows) -> tuple[list[str], list[ImageEntry]]:
    """Visible subfolders by name, and the shown files, of the folder `rel`; links are followed."""
    subfolders: list[str] = []
    images: list[ImageEntry] = []
    for entry in entries:
        try:
            if entry.is_dir():
                if not entry.name.startswith(RESERVED_PREFIXES):
                    subfolders.append(entry.name)
            elif shows(rel, entry.name) and not is_hidden_file(entry.name) and entry.is_file():
                stat = entry.stat()
                images.append(ImageEntry(name=entry.name, rel_path=f"{rel}/{entry.name}" if rel else entry.name,
                                         size_bytes=stat.st_size, mtime=stat.st_mtime))
        except OSError as exc:
            if not is_gone(exc):
                raise
    return sorted(subfolders, key=natural_key), images


SORTS = ("newest", "oldest", "name", "name_desc")  # first = default


@dataclass(frozen=True)
class Section:
    rel: str  # folder relative to the project
    sub: str  # folder relative to the viewed folder ("" = the viewed folder itself)
    images: list[ImageEntry]
    total: int  # images of the section after the filter, on all pages


@dataclass(frozen=True)
class TreeView:
    rel: str
    subfolders: list[str]  # direct subfolders, to open them
    sections: list[Section]  # the viewed folder first, then the others in tree order


def natural_key(name: str) -> tuple[tuple[int, int | str], ...]:
    """Sort key without case, numbers by value: F2 before F10."""
    return tuple((1, int(part)) if part.isdecimal() else (0, part) for part in re.split(r"(\d+)", name.casefold()))


class Sortable(Protocol):
    name: str
    mtime: float


def sorted_images[T: Sortable](images: Iterable[T], sort: str) -> list[T]:
    if sort == "oldest":
        return sorted(images, key=lambda image: (image.mtime, natural_key(image.name)))
    if sort in ("name", "name_desc"):
        return sorted(images, key=lambda image: natural_key(image.name), reverse=sort == "name_desc")
    return sorted(images, key=lambda image: (-image.mtime, natural_key(image.name)))


def list_tree(project_dir: Path, rel: str, sort: str, skip: frozenset[str] = frozenset(),
              top_key: Callable[[str], Any] = natural_key,
              read: Callable[[str], list[os.DirEntry[str]]] = read_existing, shows: Shows = shows_media,
              order: Callable[[list[ImageEntry], str], list[ImageEntry]] = sorted_images) -> TreeView:
    """All files below a folder that `shows` lets through, one section per folder that holds any, sorted by `order`.

    Hidden folders (RESERVED_PREFIXES) and the project-relative folders in `skip` (the inbox; without case, as
    on SMB) are left out; symbolic links to folders are not followed. `top_key` sorts the project's top folders.
    """
    top, top_rel = _folder_in(project_dir, rel)
    if not top.is_dir():
        raise NotFound(rel)
    skipped = {folder.casefold() for folder in skip}
    sections: list[Section] = []

    def visit(entries: list[os.DirEntry[str]], folder: str, current: str) -> None:
        subfolders, images = _contents([entry for entry in entries if not entry.is_symlink()], current, shows)
        if images:
            sub = current[len(top_rel) + 1:] if top_rel else current
            sections.append(Section(rel=current, sub=sub, images=order(images, sort), total=len(images)))
        for name in subfolders:
            child = f"{current}/{name}" if current else name
            if child.casefold() not in skipped:
                path = os.path.join(folder, name)
                visit(read(path), path, child)

    top_entries = read(str(top))
    visit(top_entries, str(top), top_rel)

    def tree_position(section: Section) -> tuple[Any, ...]:
        # per path segment, so the sections stand in the order of folder_tree: Scenes/F10 before Scenes-B
        first, *rest = section.rel.split("/")
        return section.rel != top_rel, (top_key(first), *map(natural_key, rest))

    sections.sort(key=tree_position)
    subfolders = [name for name in folder_names(top_entries) if not name.startswith(RESERVED_PREFIXES)]
    return TreeView(rel=top_rel, subfolders=sorted(subfolders, key=natural_key if top_rel else top_key),
                    sections=sections)


def search_key(text: str) -> str:
    """What a search compares: like projects.name_key, but the Turkish İ and ı count as i."""
    return unicodedata.normalize("NFC", text).replace("İ", "i").replace("ı", "i").casefold()


def filter_sections(sections: list[Section], query: str) -> list[Section]:
    """Images whose name contains the query, compared by search_key; sections without such images are left out."""
    needle = search_key(query.strip())
    if not needle:
        return sections
    found = []
    for section in sections:
        images = [image for image in section.images if needle in search_key(image.name)]
        if images:
            found.append(Section(rel=section.rel, sub=section.sub, images=images, total=len(images)))
    return found


def page_sections(sections: list[Section], page: Page) -> list[Section]:
    """The images of one page, counted across all sections; each section keeps its total."""
    shown, offset = [], 0
    for section in sections:
        start, end = max(page.start - offset, 0), min(page.end - offset, len(section.images))
        if start < end:
            shown.append(Section(rel=section.rel, sub=section.sub, images=section.images[start:end],
                                 total=section.total))
        offset += len(section.images)
    return shown


TREE_DEPTH = 6  # folder levels below the project that the folder tree shows


@dataclass(frozen=True)
class TreeNode:
    rel: str  # folder relative to the project ("" = the project folder)
    name: str
    depth: int  # 0 for the project folder, 1 for a top folder
    image_count: int  # shown files directly in the folder


def folder_tree(project_dir: Path, skip: frozenset[str],
                top_key: Callable[[str], Any] = natural_key,
                read: Callable[[str], list[os.DirEntry[str]]] = read_existing,
                shows: Shows = shows_media) -> list[TreeNode]:
    """The project folder, then each visible folder below it in tree order (`top_key` for the top
    folders, natural order below).

    Left out with all below them: hidden folders, symbolic links and `skip` (the inbox; without case, as on SMB)."""
    root = project_dir.resolve()
    skipped = {rel.casefold() for rel in skip}
    nodes: list[TreeNode] = []

    def visit(folder: Path, rel: str, depth: int) -> None:
        subfolders: list[os.DirEntry[str]] = []
        image_count = 0
        for entry in read(str(folder)):
            if entry.is_dir(follow_symlinks=False):
                if not entry.name.startswith(RESERVED_PREFIXES):
                    subfolders.append(entry)
            elif entry.is_file(follow_symlinks=False) and shows(rel, entry.name) and not is_hidden_file(entry.name):
                image_count += 1
        nodes.append(TreeNode(rel=rel, name=folder.name if rel else "", depth=depth, image_count=image_count))
        if depth == TREE_DEPTH:
            return
        by_name = natural_key if rel else top_key
        for entry in sorted(subfolders, key=lambda entry: by_name(entry.name)):
            child = f"{rel}/{entry.name}" if rel else entry.name
            if child.casefold() not in skipped:
                visit(Path(entry.path), child, depth + 1)

    visit(root, "", 0)
    return nodes


def _cached(target: Path) -> bool:
    """True if the thumbnail exists; marks it as used (at most once a day) for pruning."""
    try:
        age = time.time() - target.stat().st_mtime
    except FileNotFoundError:
        return False
    if age > USED_MARK_SECONDS:
        os.utime(target)
    return True


def _thumbnail_path(data_dir: Path, file: Path, max_edge: int) -> Path:
    stat = file.stat()
    key = hashlib.sha1(f"{file.resolve()}|{stat.st_mtime_ns}|{stat.st_size}|{max_edge}".encode()).hexdigest()
    return data_dir / THUMBS_DIRNAME / f"{key}.webp"


def cached_thumbnail(data_dir: Path, file: Path, max_edge: int) -> Path | None:
    """The thumbnail if it was rendered before."""
    target = _thumbnail_path(data_dir, file, max_edge)
    return target if _cached(target) else None


def thumbnail(data_dir: Path, file: Path, max_edge: int = THUMB_MAX_EDGE) -> Path:
    """WebP thumbnail of an image or a clip's first frame, cached by path, modification time and size of the source."""
    target = _thumbnail_path(data_dir, file, max_edge)
    if _cached(target):
        return target
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(f".{uuid.uuid4().hex}.tmp")
    try:
        if is_video_name(file.name):
            img = clips.poster(file)
        else:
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
