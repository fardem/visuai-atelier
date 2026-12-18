"""Inbox: name, save or discard new results. Saved files are never overwritten."""

import json
import re
import shutil
from pathlib import Path
from typing import Any

from .config import Settings
from .db import Database
from .meta import write_meta
from .projects import InvalidName, NotFound, create_subfolder, project_dir, resolve_inside, validate_name

DEFAULT_NAME_PATTERN = "{id}_v{n}"
ASSET_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
APPROVED_SUFFIX = "_APPROVED"


def validate_asset_id(asset_id: str) -> str:
    """IDs from the screenplay template, e.g. F1, F1-K1, R2-A, G2, S01."""
    if not ASSET_ID_RE.fullmatch(asset_id):
        raise ValueError("asset ID: letters, digits, - and _ only, starting with a letter or digit")
    return asset_id


def suggest_name(target_dir: Path, asset_id: str, pattern: str = DEFAULT_NAME_PATTERN) -> str:
    """Next free version for asset_id in target_dir; approved files count as taken."""
    validate_asset_id(asset_id)
    if "{id}" not in pattern or "{n}" not in pattern:
        raise ValueError("name pattern needs {id} and {n}")
    parts = re.split(r"(\{id\}|\{n\})", pattern)
    body = "".join(
        re.escape(asset_id) if part == "{id}" else r"(\d+)" if part == "{n}" else re.escape(part) for part in parts
    )
    matcher = re.compile(f"^{body}(?:{APPROVED_SUFFIX})?\\.[A-Za-z0-9]+$", re.IGNORECASE)
    taken = [0]
    if target_dir.is_dir():
        for entry in target_dir.iterdir():
            match = matcher.match(entry.name)
            if match:
                taken.append(int(match.group(1)))
    return pattern.format(id=asset_id, n=max(taken) + 1) + ".png"


def count_inbox(db: Database, project: str) -> int:
    """Results of the project still waiting in the inbox."""
    with db.connect() as conn:
        row = conn.execute(
            """SELECT COUNT(*) FROM results JOIN jobs ON jobs.id = results.job_id
               WHERE jobs.project = ? AND results.status = 'inbox'""",
            (project,),
        ).fetchone()
    return row[0]


def get_result(db: Database, result_id: str) -> dict[str, Any] | None:
    with db.connect() as conn:
        row = conn.execute(
            "SELECT results.*, jobs.project FROM results JOIN jobs ON jobs.id = results.job_id WHERE results.id = ?",
            (result_id,),
        ).fetchone()
    return dict(row) if row else None


def _inbox_result(settings: Settings, db: Database, result_id: str) -> tuple[dict[str, Any], Path]:
    result = get_result(db, result_id)
    if result is None:
        raise LookupError(f"unknown result: {result_id}")
    if result["status"] != "inbox":
        raise ValueError(f"result is already {result['status']}")
    try:
        return result, project_dir(settings, result["project"])
    except NotFound as exc:
        raise LookupError(f"project folder is missing: {result['project']}") from exc


def _png_filename(filename: str) -> str:
    filename = filename.strip()
    if not filename.lower().endswith(".png"):
        filename += ".png"
    try:
        return validate_name(filename)
    except InvalidName as exc:
        raise ValueError(f"invalid file name: {exc}") from exc


META_NAME_ATTEMPTS = 100


def free_meta_path(meta_dir: Path, stem: str, fallback: str) -> Path:
    """`stem.json`, else `stem__fallback.json`, else `stem__fallback-2.json` …; never an existing file."""
    names = [f"{stem}.json", f"{stem}__{fallback}.json"]
    names += [f"{stem}__{fallback}-{number}.json" for number in range(2, META_NAME_ATTEMPTS)]
    for name in names:
        if not (meta_dir / name).exists():
            return meta_dir / name
    raise FileExistsError(f"meta file for {stem} exists")


def save_result(settings: Settings, db: Database, result_id: str, target_rel: str, filename: str) -> Path:
    """Move the inbox PNG to target_rel/filename and rename its meta file along. Never overwrites."""
    result, project = _inbox_result(settings, db, result_id)
    filename = _png_filename(filename)
    target_rel = target_rel.strip()
    if Path(target_rel).is_absolute() or "\\" in target_rel:
        raise ValueError(f"invalid target folder: {target_rel}")
    target_rel = target_rel.strip("/")
    try:
        create_subfolder(project, target_rel)
        folder = resolve_inside(project, target_rel)  # also catches symlinks leading out
    except (InvalidName, NotFound) as exc:
        raise ValueError(f"invalid target folder: {target_rel}") from exc
    if any(entry.name.casefold() == filename.casefold() for entry in folder.iterdir()):
        raise FileExistsError(f"{target_rel}/{filename} exists")
    dest = folder / filename

    source = project / result["inbox_path"]
    shutil.move(source, dest)
    saved_rel = dest.relative_to(project.resolve()).as_posix()

    old_meta = project / result["meta_path"]
    meta = json.loads(old_meta.read_text("utf-8")) if old_meta.is_file() else {}
    meta["saved_path"] = saved_rel
    new_meta = free_meta_path(old_meta.parent, dest.stem, old_meta.stem)
    write_meta(new_meta, meta)
    if old_meta != new_meta:
        old_meta.unlink(missing_ok=True)

    with db.connect() as conn:
        conn.execute(
            "UPDATE results SET status = 'saved', saved_path = ?, inbox_path = NULL, meta_path = ? WHERE id = ?",
            (saved_rel, new_meta.relative_to(project).as_posix(), result_id),
        )
    return dest


def discard_result(settings: Settings, db: Database, result_id: str) -> None:
    """Delete the inbox PNG; the original and the meta file stay for later."""
    result, project = _inbox_result(settings, db, result_id)
    (project / result["inbox_path"]).unlink(missing_ok=True)
    with db.connect() as conn:
        conn.execute("UPDATE results SET status = 'discarded', inbox_path = NULL WHERE id = ?", (result_id,))
