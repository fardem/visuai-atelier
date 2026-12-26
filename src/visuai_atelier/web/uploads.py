"""Uploads: size checked before reading, content checked, all or nothing."""

import re
import shutil
import unicodedata
import uuid
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import BinaryIO

import anyio
from fastapi import Request
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from ..clips import ClipCache, clip_extension
from ..errors import UserError
from ..gallery import is_media_name, split_name
from ..imaging import image_extension
from ..projects import INVALID_CHARS, MAX_NAME_LENGTH, RESERVED_PREFIXES, InvalidName, validate_name

UPLOAD_CHUNK = 1024 * 1024
STEM_LENGTH = MAX_NAME_LENGTH - len("-999.webp")  # a taken name gets a number; the app cannot edit a longer name
DIRECTION_MARKS = r"\u200e\u200f\u202a-\u202e\u2066-\u2069"  # they can show another extension than the file has
FORBIDDEN = re.escape("".join(sorted(INVALID_CHARS))) + r"\x00-\x1f" + DIRECTION_MARKS
FORBIDDEN_RUN = re.compile(f" *[{FORBIDDEN}][{FORBIDDEN} ]*")


def sent_name(filename: str) -> str:
    """The name of an uploaded file without folders, in the composed spelling (NFC)."""
    return unicodedata.normalize("NFC", Path(filename.replace("\\", "/")).name)


def upload_stem(filename: str, fallback: str) -> str:
    """Name for an uploaded file without extension and what validate_name refuses; fallback if nothing is left."""
    stem, extension = split_name(sent_name(filename))
    if not extension and is_media_name(f"x{stem}"):  # ".png" is an extension without a name, ".env" is a name
        return fallback
    stem = FORBIDDEN_RUN.sub(" ", stem).lstrip("".join(RESERVED_PREFIXES) + " ")
    stem = stem[:min(STEM_LENGTH, MAX_NAME_LENGTH - len(f"-999.{extension}"))].rstrip(". ")
    try:
        return validate_name(stem)
    except InvalidName:
        return fallback


def _too_large(limit: int) -> UserError:
    return UserError("upload too large", "error.upload_too_large", mb=limit // (1024 * 1024))


def length_refusal(request: Request, limit: int) -> tuple[int, UserError] | None:
    """411 without Content-Length, 413 above limit, else None. Checked before Starlette spools the body."""
    length = request.headers.get("content-length")
    if length is None:
        return 411, UserError("upload size missing", "error.upload_length")
    if not length.isdigit() or int(length) > limit:
        return 413, _too_large(limit)
    return None


def media_extension(clips: ClipCache, path: Path, filename: str = "") -> str:
    """Extension of an image, MP4 or MOV by its content, whatever `filename` says; ValueError for anything else."""
    with path.open("rb") as file:
        is_clip = file.read(8)[4:] == b"ftyp"
    if not is_clip:
        return image_extension(path)
    facts = clips.facts(path)
    if facts is None or not facts.duration:  # HEIC and AVIF photos use the same container and have no length
        raise ValueError(f"not a readable video: {path.name}")
    return clip_extension(path)


def _store(source: BinaryIO, target: Path) -> None:
    with target.open("wb") as out:
        shutil.copyfileobj(source, out, UPLOAD_CHUNK)


async def remove_staged(files: Iterable[Path]) -> None:
    """Delete temp files of stage_uploads, also while the request is being cancelled."""
    def remove() -> None:
        for file in files:
            file.unlink(missing_ok=True)

    with anyio.CancelScope(shield=True):
        await run_in_threadpool(remove)


async def stage_uploads(request: Request, folder: Path, limit: int, extension_of: Callable[[Path, str], str],
                        refusal: str) -> list[tuple[Path, str, str]]:
    """Write all uploaded files to hidden temp files and check them; UserError leaves nothing behind.

    `extension_of(temp file, original filename)` raises UserError, or ValueError for the message `refusal`.
    Returns (temp file, original filename, extension) per file.
    """
    staged: list[tuple[Path, str, str]] = []
    try:
        uploads = [item for item in (await request.form()).getlist("files")
                   if isinstance(item, UploadFile) and (item.filename or item.size)]  # an empty field has neither
        if sum(upload.size or 0 for upload in uploads) > limit:
            raise _too_large(limit)
        for upload in uploads:
            filename = upload.filename or ""
            temp = folder / f".upload-{uuid.uuid4().hex}.partial"
            staged.append((temp, filename, ""))
            await run_in_threadpool(_store, upload.file, temp)
            try:
                extension = await run_in_threadpool(extension_of, temp, filename)
            except UserError:
                raise
            except ValueError as exc:
                raise UserError(str(exc), refusal, name=filename) from exc
            staged[-1] = (temp, filename, extension)
        if not staged:
            raise UserError("no files", "error.upload_none")
    except BaseException:
        await remove_staged([temp for temp, _, _ in staged])
        raise
    return staged
