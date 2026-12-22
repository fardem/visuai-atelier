"""Video files: size, length and codec, the poster image and single frames, read with PyAV."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import av
from av.video.reformatter import Colorspace
from PIL import Image

from .db import Database

HD_HEIGHT = 720  # from here on untagged video is BT.709, below BT.601
# Colour matrix number in the file (ITU-T H.273) → matrix for the conversion
COLORSPACES = {1: Colorspace.ITU709, 5: Colorspace.ITU601, 6: Colorspace.ITU601, 9: Colorspace.BT2020}
MIN_FRAME_EDGE = 1080
MIN_FRAME_PIXELS = 1_800_000  # 21:9 at 1080p has fewer lines than 1080 at some models
CODEC_LABELS = {"h264": "H.264", "hevc": "H.265"}


class ClipError(ValueError):
    """The file is no readable video."""


@dataclass(frozen=True)
class ClipFacts:
    width: int
    height: int
    duration: float  # seconds of the picture
    fps: float
    codec: str  # FFmpeg name, e.g. h264, hevc
    has_audio: bool

    @property
    def codec_label(self) -> str:
        return CODEC_LABELS.get(self.codec, self.codec)

    @property
    def frames_usable(self) -> bool:
        """Large enough for a start frame."""
        return min(self.width, self.height) >= MIN_FRAME_EDGE or self.width * self.height >= MIN_FRAME_PIXELS


@contextmanager
def _open(path: Path) -> Iterator[tuple[av.container.InputContainer, av.VideoStream]]:
    try:
        with av.open(str(path)) as container:
            if not container.streams.video:
                raise ClipError(f"no video in {path.name}")
            yield container, container.streams.video[0]
    except av.FFmpegError as exc:
        raise ClipError(f"not a readable video: {path.name}") from exc


def _image(frame: av.VideoFrame) -> Image.Image:
    """The frame as RGB; without the source matrix named, FFmpeg converts HD video with the one for SD."""
    source = COLORSPACES.get(int(frame.colorspace))
    if source is None:
        source = Colorspace.ITU709 if frame.height >= HD_HEIGHT else Colorspace.ITU601
    image = frame.to_image(src_colorspace=source)
    return image.rotate(frame.rotation, expand=True) if frame.rotation else image


def probe(path: Path) -> ClipFacts:
    with _open(path) as (container, stream):
        fps = float(stream.average_rate or stream.guessed_rate or 0)
        if stream.duration is not None:
            duration = float(stream.duration * stream.time_base)
        else:
            duration = (container.duration or 0) / av.time_base
        frame = next(container.decode(stream), None)
        if frame is None:
            raise ClipError(f"no picture in {path.name}")
        width, height = frame.width, frame.height
        if frame.rotation % 180:
            width, height = height, width
        return ClipFacts(width, height, duration, fps, stream.codec_context.name, bool(container.streams.audio))


def clip_extension(path: Path) -> str:
    """mov for a QuickTime file, else mp4; a result URL need not end in the right extension."""
    with path.open("rb") as file:
        return "mov" if file.read(12)[4:12] == b"ftypqt  " else "mp4"


def poster(path: Path) -> Image.Image:
    with _open(path) as (container, stream):
        frame = next(container.decode(stream), None)
        if frame is None:
            raise ClipError(f"no picture in {path.name}")
        return _image(frame)


def frame_at(path: Path, seconds: float | None) -> tuple[Image.Image, float]:
    """The frame that a player shows at `seconds` (None: the last one), and the time it starts at."""
    with _open(path) as (container, stream):
        base = float(stream.time_base)
        start = (stream.start_time or 0) * base
        length = float(stream.duration * stream.time_base) if stream.duration is not None else 0.0
        wanted = float("inf") if seconds is None else max(seconds, 0.0)
        container.seek(int((start + min(wanted, length)) / base), stream=stream, backward=True)
        half_tick = base / 2
        shown = None
        for frame in container.decode(stream):
            if frame.pts is None:
                continue
            if shown is not None and frame.pts * base - start > wanted + half_tick:
                break
            shown = frame
        if shown is None:
            raise ClipError(f"no picture in {path.name}")
        return _image(shown), shown.pts * base - start


class ClipCache:
    """probe() once per file. The key survives moving and renaming: both keep modification time and size."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def facts(self, path: Path) -> ClipFacts | None:
        """None for a file that is gone or no readable video."""
        try:
            stat = path.stat()
        except OSError:
            return None
        key = f"{stat.st_mtime_ns}|{stat.st_size}"
        with self.db.connect() as conn:
            row = conn.execute("SELECT width, height, duration, fps, codec, has_audio FROM clips WHERE key = ?",
                               (key,)).fetchone()
        if row is not None:
            return ClipFacts(row["width"], row["height"], row["duration"], row["fps"], row["codec"],
                             bool(row["has_audio"]))
        try:
            facts = probe(path)
        except (ClipError, OSError):
            return None
        with self.db.connect() as conn:
            conn.execute("INSERT OR REPLACE INTO clips (key, width, height, duration, fps, codec, has_audio) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (key, facts.width, facts.height, facts.duration, facts.fps, facts.codec, facts.has_audio))
        return facts


def clock_text(seconds: float) -> str:
    """Length on a tile: 0:05, 1:12."""
    whole = max(round(seconds), 0)
    return f"{whole // 60}:{whole % 60:02d}"
