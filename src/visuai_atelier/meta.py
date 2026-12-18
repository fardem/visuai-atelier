"""One JSON file per result image in the project's _meta folder."""

import json
from pathlib import Path
from typing import Any


def write_meta(path: Path, data: dict[str, Any]) -> None:
    """Write UTF-8 JSON atomically, so the NAS never holds a half-written file."""
    partial = path.with_name(f".{path.name}.partial")
    try:
        partial.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        partial.replace(path)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise


META_NAME_ATTEMPTS = 100


def free_meta_path(meta_dir: Path, stem: str, fallback: str) -> Path:
    """`stem.json`, else `stem__fallback.json`, else `stem__fallback-2.json` …; never an existing file."""
    names = [f"{stem}.json", f"{stem}__{fallback}.json"]
    names += [f"{stem}__{fallback}-{number}.json" for number in range(2, META_NAME_ATTEMPTS)]
    for name in names:
        if not (meta_dir / name).exists():
            return meta_dir / name
    raise FileExistsError(f"meta file for {stem} exists")
