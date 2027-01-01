"""Hand-over of reference images and clips to the services, which accept only public URLs."""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

from ..clock import Clock
from ..config import Settings
from ..db import Database

if TYPE_CHECKING:
    from .webtemp import WebtempHandover


@dataclass(frozen=True)
class Publication:
    handle: str  # what release() needs; webtemp: the token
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

    def publish_clip(self, file: Path, *, job_id: str | None = None) -> Publication: ...

    def release(self, handle: str) -> None: ...

    def purge_expired(self) -> int: ...


def create_handover(settings: Settings, db: Database, clock: Clock) -> "WebtempHandover":
    from .webtemp import WebtempHandover  # imports Publication from here

    return WebtempHandover(settings, db, clock)
