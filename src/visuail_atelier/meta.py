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
