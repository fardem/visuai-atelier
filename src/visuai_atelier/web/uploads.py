"""Image uploads: size checked before reading, content checked, all or nothing."""

import uuid
from pathlib import Path

from fastapi import Request
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from ..errors import UserError
from ..imaging import image_extension
from ..projects import InvalidName, validate_name

UPLOAD_CHUNK = 1024 * 1024


def upload_stem(filename: str, fallback: str) -> str:
    """Name for an uploaded file without extension; fallback if the name is not usable."""
    stem = Path(filename.replace("\\", "/")).name.rsplit(".", 1)[0].strip()[:60].strip()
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


async def stage_uploads(request: Request, folder: Path, limit: int) -> list[tuple[Path, str, str]]:
    """Write all uploaded files to hidden temp files and check them; UserError leaves nothing behind.

    Returns (temp file, original filename, extension) per file.
    """
    staged: list[tuple[Path, str, str]] = []
    try:
        uploads = [item for item in (await request.form()).getlist("files") if isinstance(item, UploadFile)]
        total = 0
        for upload in uploads:
            filename = upload.filename or ""
            temp = folder / f".upload-{uuid.uuid4().hex}.partial"
            staged.append((temp, filename, ""))
            with temp.open("wb") as out:
                while chunk := await upload.read(UPLOAD_CHUNK):
                    total += len(chunk)
                    if total > limit:
                        raise _too_large(limit)
                    out.write(chunk)
            try:
                extension = await run_in_threadpool(image_extension, temp)
            except ValueError as exc:
                raise UserError(str(exc), "error.upload_not_image", name=filename) from exc
            staged[-1] = (temp, filename, extension)
        if not staged:
            raise UserError("no files", "error.upload_none")
    except BaseException:
        for temp, _, _ in staged:
            temp.unlink(missing_ok=True)
        raise
    return staged
