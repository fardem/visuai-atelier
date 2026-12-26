"""A single frame of a clip saved as PNG in the project, e.g. as the start frame of the next clip."""

import uuid
from datetime import datetime
from pathlib import Path

from .clips import frame_at, probe
from .config import Settings
from .errors import UserError
from .fileops import place_without_overwrite
from .imaging import save_png
from .meta import free_meta_path, write_meta
from .project_use import project_in_use
from .projects import create_subfolder, resolve_inside


@project_in_use()
def save_frame(settings: Settings, project: Path, rel: str, seconds: float | None, folder: str, now: datetime) -> str:
    """Save the frame shown at `seconds` (None: the last one) into `folder`; returns its project-relative path."""
    clip = resolve_inside(project, rel)
    facts = probe(clip)
    if not facts.frames_usable:
        raise UserError(f"clip too small for a frame: {facts.width} x {facts.height}", "error.frame_size")
    image, time = frame_at(clip, seconds)
    create_subfolder(project, folder)
    target = resolve_inside(project, folder)
    temp = target / f".frame-{uuid.uuid4().hex}.partial"
    try:
        save_png(image, temp)
        placed = place_without_overwrite(temp, target, f"{clip.stem}_f{round(time * facts.fps)}", "png")
    finally:
        temp.unlink(missing_ok=True)
    saved = placed.relative_to(project.resolve()).as_posix()
    meta_dir = project / settings.folder_meta
    meta_dir.mkdir(exist_ok=True)
    write_meta(free_meta_path(meta_dir, placed.stem, "frame"), {
        "saved_path": saved, "source_clip": rel, "source_seconds": round(time, 3), "stored_at": now.isoformat()})
    return saved
