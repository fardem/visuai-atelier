"""Where the renamed, moved and saved files of a project are now, for jobs, drafts and pages opened before."""

import json
import sqlite3
from collections.abc import Callable, Iterable
from pathlib import Path

from .db import Database
from .drafts import paths_in, with_paths
from .projects import name_key


def forget_path(conn: sqlite3.Connection, project: str, path: str) -> None:
    """Within the caller's transaction: nothing leads from or to `path` any more."""
    conn.execute("DELETE FROM moved_files WHERE project = ? AND ? IN (path, new_path)", (project, path))


def follow_file(db: Database, project: str, path: str, new_path: str) -> Callable[[], None]:
    """The file at `path` is at `new_path` now: the project's jobs and drafts name it there, and all its former paths
    lead there.

    Returns the step that undoes this.
    """
    moved = {path: new_path}
    set_references = "UPDATE jobs SET references_json = ? WHERE id = ? AND references_json = ?"
    set_draft = "UPDATE drafts SET draft_json = ? WHERE user_id = ? AND project = ? AND kind = ? AND draft_json = ?"
    back: list[tuple[str, tuple]] = []  # a job or draft changed again since then stays as it is
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        jobs = conn.execute("""SELECT id, references_json FROM jobs WHERE project = ?
                                   AND EXISTS (SELECT 1 FROM json_each(references_json) WHERE value = ?)""",
                            (project, path)).fetchall()
        for job in jobs:
            before = job["references_json"]
            after = json.dumps([moved.get(reference, reference) for reference in json.loads(before)],
                               ensure_ascii=False)
            conn.execute(set_references, (after, job["id"], before))
            back.append((set_references, (before, job["id"], after)))
        drafts = conn.execute("SELECT user_id, kind, draft_json FROM drafts WHERE project = ?", (project,)).fetchall()
        for draft in drafts:
            before = draft["draft_json"]
            content = json.loads(before)
            if path in paths_in(content):  # the version stays: open pages see no other draft
                after = json.dumps(with_paths(content, moved))
                key = (draft["user_id"], project, draft["kind"])
                conn.execute(set_draft, (after, *key, before))
                back.append((set_draft, (before, *key, after)))
        rows = conn.execute("""SELECT project, path, new_path FROM moved_files
                               WHERE project = ? AND (path IN (?, ?) OR new_path IN (?, ?))""",
                            (project, path, new_path, path, new_path)).fetchall()
        forget_path(conn, project, new_path)  # what led there meant a file that is gone
        conn.execute("UPDATE moved_files SET new_path = ? WHERE project = ? AND new_path = ?",
                     (new_path, project, path))
        conn.execute("""INSERT INTO moved_files (project, path, new_path) VALUES (?, ?, ?)
                        ON CONFLICT (project, path) DO UPDATE SET new_path = excluded.new_path""",
                     (project, path, new_path))

    def undo() -> None:
        with db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            for statement, values in back:
                conn.execute(statement, values)
            forget_path(conn, project, path)
            forget_path(conn, project, new_path)
            conn.executemany("INSERT OR IGNORE INTO moved_files (project, path, new_path) VALUES (?, ?, ?)",
                             [tuple(row) for row in rows])

    return undo


def current_paths(db: Database, project: Path, paths: Iterable[str]) -> dict[str, str]:
    """Former path → path of today for those of `paths` whose file was renamed or moved within the project.

    A new file at the former path counts, from then on; the share is only asked about paths that are in the table.
    """
    with db.connect() as conn:
        rows = conn.execute("""SELECT path, new_path FROM moved_files
                               WHERE project = ? AND path IN (SELECT value FROM json_each(?))""",
                            (project.name, json.dumps(list(paths)))).fetchall()
    taken = [tuple(row) for row in rows if (project / row["path"]).is_file()]
    # Names that differ only in case lead to one file on the share, so that file may be the renamed one.
    replaced = [(project.name, path, new_path) for path, new_path in taken if name_key(path) != name_key(new_path)]
    if replaced:
        with db.connect() as conn:
            conn.executemany("DELETE FROM moved_files WHERE project = ? AND path = ? AND new_path = ?", replaced)
    return {row["path"]: row["new_path"] for row in rows if tuple(row) not in taken}
