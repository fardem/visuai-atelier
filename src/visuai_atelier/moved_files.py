"""Where the renamed, moved and saved files of a project are now, for jobs, drafts and pages opened before."""

import json
import sqlite3
from collections.abc import Callable, Iterable
from functools import partial
from pathlib import Path

from .db import Database
from .drafts import paths_in, with_paths


def forget_path(conn: sqlite3.Connection, project: str, path: str) -> None:
    """Within the caller's transaction: nothing leads from or to `path` any more."""
    conn.execute("DELETE FROM moved_files WHERE project = ? AND ? IN (path, new_path)", (project, path))


def follow_file(db: Database, project: str, path: str, new_path: str) -> Callable[[], object]:
    """The file at `path` is at `new_path` now: the project's jobs and drafts name it there, and all its former paths
    lead there.

    Returns the step that undoes this.
    """
    moved = {path: new_path}
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        jobs = conn.execute("""SELECT id, references_json FROM jobs WHERE project = ?
                                   AND EXISTS (SELECT 1 FROM json_each(references_json) WHERE value = ?)""",
                            (project, path)).fetchall()
        for job in jobs:
            references = [moved.get(reference, reference) for reference in json.loads(job["references_json"])]
            conn.execute("UPDATE jobs SET references_json = ? WHERE id = ?",
                         (json.dumps(references, ensure_ascii=False), job["id"]))
        drafts = conn.execute("SELECT user_id, kind, draft_json FROM drafts WHERE project = ?", (project,)).fetchall()
        for draft in drafts:
            content = json.loads(draft["draft_json"])
            if path in paths_in(content):  # the version stays: open pages see no other draft
                conn.execute("UPDATE drafts SET draft_json = ? WHERE user_id = ? AND project = ? AND kind = ?",
                             (json.dumps(with_paths(content, moved)), draft["user_id"], project, draft["kind"]))
        forget_path(conn, project, new_path)  # what led there meant a file that is gone
        conn.execute("UPDATE moved_files SET new_path = ? WHERE project = ? AND new_path = ?",
                     (new_path, project, path))
        conn.execute("""INSERT INTO moved_files (project, path, new_path) VALUES (?, ?, ?)
                        ON CONFLICT (project, path) DO UPDATE SET new_path = excluded.new_path""",
                     (project, path, new_path))
    return partial(follow_file, db, project, new_path, path)


def current_paths(db: Database, project: Path, paths: Iterable[str]) -> dict[str, str]:
    """Former path → path of today for those of `paths` whose file was renamed or moved within the project.

    A file at the former path counts; the share is only asked about paths that are in the table.
    """
    with db.connect() as conn:
        rows = conn.execute("""SELECT path, new_path FROM moved_files
                               WHERE project = ? AND path IN (SELECT value FROM json_each(?))""",
                            (project.name, json.dumps(list(paths)))).fetchall()
    return {row["path"]: row["new_path"] for row in rows if not (project / row["path"]).is_file()}
