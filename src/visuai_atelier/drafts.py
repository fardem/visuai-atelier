"""Drafts of the Generate page, one per user, project and kind, so that another device goes on with them."""

import json
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .db import Database

MAX_DRAFT_CHARS = 256 * 1024  # as JSON; the longest prompt a model takes has 32,000 characters
KEPT_PAGES = 100
PATH_LISTS = ("references", "typedRoles", "clearedRoles")  # as currentDraft() in generate.js and draft() in roles.js


def paths_in(content: Mapping[str, Any]) -> list[str]:
    """The paths of all images that a draft names. Its fields can hold anything: a browser sent them."""
    fields = [content.get(name) for name in (*PATH_LISTS, "roles")]
    return [path for field in fields if isinstance(field, list | dict) for path in field if isinstance(path, str)]


def with_paths(content: Mapping[str, Any], moved: Mapping[str, str]) -> dict[str, Any]:
    """The draft with the paths in `moved` (former → today) replaced."""
    def now(path: Any) -> Any:
        return moved.get(path, path) if isinstance(path, str) else path

    changed = dict(content)
    for name in PATH_LISTS:
        if isinstance(content.get(name), list):
            changed[name] = [now(path) for path in content[name]]
    if isinstance(content.get("roles"), dict):
        changed["roles"] = {now(path): role for path, role in content["roles"].items()}
    return changed


@dataclass(frozen=True)
class Draft:
    version: int
    content: dict[str, Any]
    page: str  # the opened page that wrote this version
    pages: dict[str, int]  # opened page → number of its last change that is in this version or one before

    def as_json(self) -> dict[str, Any]:
        return {"version": self.version, "draft": self.content, "page": self.page, "pages": self.pages}


class Drafts:
    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def _find(conn: sqlite3.Connection, key: tuple[int, str, str]) -> Draft | None:
        row = conn.execute("SELECT * FROM drafts WHERE user_id = ? AND project = ? AND kind = ?", key).fetchone()
        return Draft(row["version"], json.loads(row["draft_json"]), row["page"],
                     json.loads(row["pages_json"])) if row else None

    def get(self, user_id: int, project: str, kind: str) -> Draft | None:
        with self.db.connect() as conn:
            return self._find(conn, (user_id, project, kind))

    def save(self, user_id: int, project: str, kind: str, base: int, page: str, pages: dict[str, int],
             content: dict[str, Any]) -> tuple[bool, Draft]:
        """Store the draft of `page`, which goes on from version `base` and contains the changes in `pages`.

        False and the stored draft if that one has something else in it.
        """
        key = (user_id, project, kind)
        with self.db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            stored = self._find(conn, key)
            version, known = (stored.version, stored.pages) if stored else (0, {})
            if stored is None or stored.content != content:
                goes_on = stored is None or version == base or pages.get(stored.page, -1) >= known[stored.page]
                overtaken = pages[page] <= known.get(page, -1)  # a later save of the page has arrived before
                if not goes_on or overtaken:
                    return False, stored
                version += 1
            pages = known | {name: max(number, known.get(name, number)) for name, number in pages.items()}
            pages[page] = pages.pop(page)  # to the end, which is kept
            draft = Draft(version, content, page, dict(list(pages.items())[-KEPT_PAGES:]))
            conn.execute(
                """INSERT INTO drafts (user_id, project, kind, version, draft_json, page, pages_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT (user_id, project, kind) DO UPDATE SET version = excluded.version,
                       draft_json = excluded.draft_json, page = excluded.page, pages_json = excluded.pages_json""",
                (*key, version, json.dumps(content), page, json.dumps(draft.pages)))
            return True, draft
