"""Images of a project as the reference library of the Generate page, and the details of one file."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, UnidentifiedImageError

from .clips import ClipCache, ClipFacts
from .config import Settings
from .db import Database
from .fileops import image_record, is_inbox, trash_record
from .folders import FolderOrder
from .gallery import (SORTS, TREE_DEPTH, Shows, file_kind, is_image_name, list_folder, search_key, shows_media,
                      sorted_images, split_name)
from .projects import RESERVED_PREFIXES, NotFound, is_hidden_file, project_dir, resolve_inside
from .storage import file_folders

RECENT_LIMIT = 60


@dataclass(frozen=True)
class LibraryImage:
    rel_path: str
    name: str
    folder: str
    mtime: float
    in_inbox: bool = False


@dataclass(frozen=True)
class ImageDetails:
    rel_path: str
    name: str
    folder: str
    kind: str  # one of gallery.KINDS
    width: int | None  # None unless an image or clip that can be read
    height: int | None
    file_format: str  # from the content: PNG, JPEG (also for Pillow's MPO), WEBP or a codec; else the extension
    size_bytes: int
    mtime: float
    meta: dict[str, Any] | None
    job_id: str | None
    result_id: str | None
    result_status: str | None
    clip: ClipFacts | None = None  # None unless a clip


def _scan(settings: Settings, project: Path, top: str, shows: Shows | None = None) -> list[LibraryImage]:
    """Images, or the files that `shows` lets through, in a top folder and below it down to TREE_DEPTH, newest first."""
    found: list[LibraryImage] = []
    in_inbox = is_inbox(settings, top)

    def collect(rel: str, depth: int) -> None:
        try:
            view = list_folder(project, rel, shows or shows_media)
        except NotFound:
            return
        found.extend(LibraryImage(entry.rel_path, entry.name, view.rel, entry.mtime, in_inbox)
                     for entry in view.images if shows or is_image_name(entry.name))
        if depth < TREE_DEPTH:
            for sub in view.subfolders:
                collect(f"{view.rel}/{sub}", depth + 1)

    collect(top, 1)
    return sorted(found, key=lambda image: image.mtime, reverse=True)


def _top_folders(settings: Settings, project: Path, order: FolderOrder | None, folders: list[str] | None) -> list[str]:
    """The project's top folders in the given order; with `folders` only those, found without case. Never the inbox."""
    try:
        present = [sub for sub in list_folder(project, "").subfolders if not is_inbox(settings, sub)]
    except NotFound:
        present = []
    if order is None:
        return present
    if folders:
        wanted = {order.same(name) for name in folders}
        present = [sub for sub in present if order.same(sub) in wanted]
    return sorted(present, key=order.key)


def reference_library(settings: Settings, project: Path, sort: str = SORTS[0], order: FolderOrder | None = None,
                      folders: list[str] | None = None, shows: Shows | None = None) -> list[LibraryImage]:
    """Images of the top folders in their order, sorted within each; with `shows` the files that it lets through."""
    return [image for top in _top_folders(settings, project, order, folders)
            for image in sorted_images(_scan(settings, project, top, shows), sort)]


def recent_library(settings: Settings, project: Path, limit: int = RECENT_LIMIT,
                   order: FolderOrder | None = None, folders: list[str] | None = None) -> list[LibraryImage]:
    """The newest images of the top folders and the inbox."""
    images = [image for top in (*_top_folders(settings, project, order, folders), settings.folder_inbox)
              for image in _scan(settings, project, top)]
    return sorted(images, key=lambda image: image.mtime, reverse=True)[:limit]


def library_lists(settings: Settings, project: Path, sort: str = SORTS[0], limit: int = RECENT_LIMIT,
                  order: FolderOrder | None = None, folders: list[str] | None = None) -> tuple[list[LibraryImage], list[LibraryImage]]:
    """reference_library and recent_library from one scan of each folder."""
    tops = [_scan(settings, project, top) for top in _top_folders(settings, project, order, folders)]
    inbox = _scan(settings, project, settings.folder_inbox)
    recent = sorted([image for images in tops for image in images] + inbox, key=lambda image: image.mtime,
                    reverse=True)[:limit]
    return [image for images in tops for image in sorted_images(images, sort)], recent


def chosen_images(settings: Settings, project: Path, paths: list[str]) -> list[LibraryImage]:
    """The images at `paths` in that order; a path that is no image file of the project is left out."""
    images = []
    for path in dict.fromkeys(paths):
        try:
            file = resolve_inside(project, path)
            if not is_image_name(path) or not file.is_file():
                continue
            mtime = file.stat().st_mtime
        except (NotFound, OSError, ValueError):  # ValueError: a null character in the path
            continue
        folder, _, name = path.rpartition("/")
        images.append(LibraryImage(path, name, folder, mtime, is_inbox(settings, path)))
    return images


def filter_library(images: list[LibraryImage], folder: str, query: str) -> list[LibraryImage]:
    """Images of one folder (all for ""), whose name or folder contains the query, compared by search_key."""
    needle = search_key(query.strip())
    return [image for image in images
            if (not folder or image.folder == folder) and needle in search_key(f"{image.name} {image.folder}")]


def library_folders(images: list[LibraryImage]) -> list[tuple[str, int]]:
    """Folders with their image count, in the order of first appearance."""
    counts: dict[str, int] = {}
    for image in images:
        counts[image.folder] = counts.get(image.folder, 0) + 1
    return list(counts.items())


def _media_facts(db: Database, file: Path, kind: str) -> tuple[int, int, str, ClipFacts | None] | None:
    """Width, height and format of an image or clip, and what is known of a clip; None for one that cannot be read and
    for any other file."""
    if kind == "video":
        clip = ClipCache(db).facts(file)
        return (clip.width, clip.height, clip.codec_label, clip) if clip else None
    if kind != "image":
        return None
    try:
        with Image.open(file) as image:
            return *image.size, "JPEG" if image.format == "MPO" else image.format or "", None
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        return None


def image_details(settings: Settings, db: Database, project_name: str, rel: str,
                  in_trash: bool = False) -> ImageDetails:
    """Size, date and, for a generated image or clip, its description. NotFound for a path the gallery does not list.

    An image or clip that cannot be read has details in a storage folder only: there it is a file like the others.
    With in_trash only files of the trash list, named and placed as before they were deleted.
    """
    project = project_dir(settings, project_name)
    parts = rel.split("/")
    below = parts[1:] if in_trash else parts  # inside the trash only the trash folder itself is hidden
    folders = file_folders(db, settings)
    listed = parts[0] == settings.folder_trash if in_trash else folders.shows("/".join(parts[:-1]), parts[-1])
    if (not rel or not listed
            or any(part.startswith(RESERVED_PREFIXES) or part == ".." for part in below[:-1])
            or is_hidden_file(parts[-1])):
        raise NotFound(rel)
    file = resolve_inside(project, rel)
    if not file.is_file() or file.relative_to(project.resolve()).as_posix() != rel:
        raise NotFound(rel)
    if in_trash:
        original, record = trash_record(settings, db, project_name, project, rel)
    else:
        original, record = rel, image_record(settings, db, project_name, project, rel)
    kind = file_kind(parts[-1])
    facts = _media_facts(db, file, kind)
    if facts is None and kind in ("image", "video") and folders.kinds_of(original) is None:
        raise NotFound(rel)
    width, height, file_format, clip = facts or (None, None, split_name(parts[-1])[1].upper(), None)
    folder, _, name = original.rpartition("/")
    stat = file.stat()
    job_id = record.meta.get("job_id") if record.meta else None
    return ImageDetails(
        rel_path=rel,
        name=name,
        folder=folder,
        kind=kind,
        width=width,
        height=height,
        file_format=file_format,
        size_bytes=stat.st_size,
        mtime=stat.st_mtime,
        meta=record.meta,
        job_id=job_id if isinstance(job_id, str) else None,
        result_id=record.result_id,
        result_status=record.result_status,
        clip=clip,
    )
