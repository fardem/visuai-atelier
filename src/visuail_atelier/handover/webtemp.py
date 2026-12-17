"""`webtemp`: temporary public copies in BASE_DIR/_webtemp/<token>/ref-NN.<ext>.

Each publish gets a fresh token with 256 bits of randomness. Files are named
neutrally, so no project or file names leave the NAS. Links stop working at
expiry even before the purge job has deleted the folder.
"""

import re
import secrets
import shutil
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from ..clock import Clock
from ..config import Settings
from ..db import Database
from ..imaging import shrink_to_limit
from . import Publication

TOKEN_RE = r"^[A-Za-z0-9_-]{43}$"
FILENAME_RE = r"^ref-\d{2}\.(png|jpg|webp)$"
EXTENSIONS = {"PNG": "png", "JPEG": "jpg", "WEBP": "webp"}
MAX_FILES = 99


def detect_extension(path: Path) -> str:
    """Extension for the real image format; ValueError for anything but PNG, JPEG or WebP."""
    try:
        with Image.open(path) as img:
            fmt = img.format
            img.verify()
    except (UnidentifiedImageError, OSError, SyntaxError) as exc:
        raise ValueError(f"not a readable image: {path.name}") from exc
    if fmt not in EXTENSIONS:
        raise ValueError(f"unsupported image format {fmt}: {path.name}")
    return EXTENSIONS[fmt]


class WebtempHandover:
    name = "webtemp"

    def __init__(self, settings: Settings, db: Database, clock: Clock) -> None:
        self.root = settings.webtemp_dir
        self.public_base_url = settings.public_base_url
        self.ttl = timedelta(minutes=settings.webtemp_ttl_minutes)
        self.db = db
        self.clock = clock
        self.root.mkdir(exist_ok=True)

    def publish(
        self, files: Sequence[Path], *, job_id: str | None = None, max_bytes: int | None = None
    ) -> Publication:
        if not 1 <= len(files) <= MAX_FILES:
            raise ValueError(f"publish needs 1 to {MAX_FILES} files")
        extensions = [detect_extension(path) for path in files]  # validates every file first
        too_big = [max_bytes is not None and path.stat().st_size > max_bytes for path in files]
        names = [
            f"ref-{index:02d}.{'png' if shrink else ext}"
            for index, (ext, shrink) in enumerate(zip(extensions, too_big, strict=True), start=1)
        ]

        token = secrets.token_urlsafe(32)
        folder = self.root / token
        folder.mkdir()
        try:
            for path, name, shrink in zip(files, names, too_big, strict=True):
                if shrink:
                    shrink_to_limit(path, folder / name, max_bytes)
                else:
                    shutil.copyfile(path, folder / name)
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise

        now = self.clock()
        expires_at = now + self.ttl
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO webtemp_tokens (token, job_id, file_count, created_at, expires_at) VALUES (?, ?, ?, ?, ?)",
                (token, job_id, len(names), now.isoformat(), expires_at.isoformat()),
            )
        urls = tuple(f"{self.public_base_url}/webtemp/{token}/{name}" for name in names)
        return Publication(handle=token, urls=urls, expires_at=expires_at)

    def resolve(self, token: str, filename: str) -> Path | None:
        """Path of a published file if token and name are valid and not expired, else None."""
        if not re.fullmatch(TOKEN_RE, token) or not re.fullmatch(FILENAME_RE, filename):
            return None
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM webtemp_tokens WHERE token = ? AND deleted_at IS NULL AND expires_at > ?",
                (token, self.clock().isoformat()),
            ).fetchone()
        if row is None:
            return None
        path = self.root / token / filename
        return path if path.is_file() else None

    def release(self, handle: str) -> None:
        if not re.fullmatch(TOKEN_RE, handle):
            return
        shutil.rmtree(self.root / handle, ignore_errors=True)
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE webtemp_tokens SET deleted_at = ? WHERE token = ? AND deleted_at IS NULL",
                (self.clock().isoformat(), handle),
            )

    def purge_expired(self) -> int:
        """Delete expired token folders and stale orphans; return how many folders were removed."""
        now = self.clock()
        with self.db.connect() as conn:
            expired = [
                row["token"]
                for row in conn.execute(
                    "SELECT token FROM webtemp_tokens WHERE deleted_at IS NULL AND expires_at <= ?",
                    (now.isoformat(),),
                )
            ]
            live = {
                row["token"]
                for row in conn.execute(
                    "SELECT token FROM webtemp_tokens WHERE deleted_at IS NULL AND expires_at > ?",
                    (now.isoformat(),),
                )
            }
        removed = 0
        for token in expired:
            if (self.root / token).exists():
                removed += 1
            self.release(token)
        oldest_allowed = (now - self.ttl).timestamp()
        for folder in self.root.iterdir():
            # Only token folders are ever deleted, whatever else lives here.
            if not folder.is_dir() or folder.name in live or not re.fullmatch(TOKEN_RE, folder.name):
                continue
            if folder.stat().st_mtime < oldest_allowed:
                shutil.rmtree(folder, ignore_errors=True)
                removed += 1
        return removed
