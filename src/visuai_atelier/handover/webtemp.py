"""`webtemp`: temporary public copies in BASE_DIR/_webtemp/<token>/ref-NN.<ext>.

Each publish gets a fresh token with 256 bits of randomness. Files are named
neutrally, so no project or file names leave the NAS. Links stop working at
expiry even before the purge job has deleted the folder.
"""

import re
import secrets
import shutil
from collections.abc import Callable, Collection, Sequence
from datetime import timedelta
from pathlib import Path

from ..clips import clip_extension, probe
from ..clock import Clock
from ..config import Settings
from ..db import Database
from ..imaging import image_extension, pixel_count, png_within_limit
from . import Publication

TOKEN_RE = r"^[A-Za-z0-9_-]{43}$"
FILENAME_RE = r"^ref-\d{2}\.(png|jpg|webp|mp4|mov)$"
MAX_FILES = 99


detect_extension = image_extension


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
        self,
        files: Sequence[Path],
        *,
        job_id: str | None = None,
        max_bytes: int | None = None,
        formats: Collection[str] | None = None,
        max_pixels: int | None = None,
    ) -> Publication:
        if not 1 <= len(files) <= MAX_FILES:
            raise ValueError(f"publish needs 1 to {MAX_FILES} files")
        extensions = [detect_extension(path) for path in files]  # validates every file first
        # As PNG: files above max_bytes or max_pixels, and formats the model does not take (e.g. WebP for
        # Seedream 5.0 Lite).
        as_png = [
            (max_bytes is not None and path.stat().st_size > max_bytes)
            or (formats is not None and ext not in formats)
            or (max_pixels is not None and pixel_count(path) > max_pixels)
            for path, ext in zip(files, extensions, strict=True)
        ]
        names = [
            f"ref-{index:02d}.{'png' if convert else ext}"
            for index, (ext, convert) in enumerate(zip(extensions, as_png, strict=True), start=1)
        ]

        def place(folder: Path) -> None:
            for path, name, convert in zip(files, names, as_png, strict=True):
                if convert:
                    png_within_limit(path, folder / name, max_bytes, max_pixels=max_pixels)
                else:
                    shutil.copyfile(path, folder / name)

        return self._publish(names, place, job_id)

    def publish_clip(self, file: Path, *, job_id: str | None = None) -> Publication:
        probe(file)  # refuses what is no clip
        name = f"ref-01.{clip_extension(file)}"
        return self._publish([name], lambda folder: shutil.copyfile(file, folder / name), job_id)

    def _publish(self, names: Sequence[str], place: Callable[[Path], object], job_id: str | None) -> Publication:
        """Links to the files that `place` puts into the folder of a new token."""
        token = secrets.token_urlsafe(32)
        folder = self.root / token
        folder.mkdir()
        try:
            place(folder)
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
