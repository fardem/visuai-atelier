"""Hand-over of reference images to reAPI, which accepts only public URLs.

Each backend publishes local files under public URLs for a limited time.
Only `webtemp` is built; `imgbb` and `r2` can be added as further modules.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol

from ..clock import Clock
from ..config import Settings
from ..db import Database


@dataclass(frozen=True)
class Publication:
    handle: str  # webtemp: token; imgbb: delete ids; r2: object prefix
    urls: tuple[str, ...]  # same order as the published files
    expires_at: datetime


class ImageHandover(Protocol):
    name: str

    def publish(
        self,
        files: Sequence[Path],
        *,
        job_id: str | None = None,
        max_bytes: int | None = None,
        formats: Collection[str] | None = None,  # extensions the model takes; others are sent as PNG
        max_pixels: int | None = None,  # larger images are scaled down and sent as PNG
    ) -> Publication: ...

    def release(self, handle: str) -> None: ...

    def purge_expired(self) -> int: ...


class HandoverNotAvailable(RuntimeError):
    pass


def create_handover(settings: Settings, db: Database, clock: Clock) -> ImageHandover:
    if settings.handover_backend == "webtemp":
        from .webtemp import WebtempHandover

        return WebtempHandover(settings, db, clock)
    raise HandoverNotAvailable(f"hand-over backend {settings.handover_backend!r} is not implemented yet")
