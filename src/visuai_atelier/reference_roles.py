"""The role last sent with each image of a project; the Generate page fills it in when the image is chosen again."""

import sqlite3
from collections.abc import Callable, Collection, Mapping

from .db import Database


def set_role(conn: sqlite3.Connection, project: str, path: str, role: str | None) -> None:
    """Within the caller's transaction; None drops the role."""
    if role is None:
        conn.execute("DELETE FROM reference_roles WHERE project = ? AND path = ?", (project, path))
        return
    conn.execute(
        """INSERT INTO reference_roles (project, path, role) VALUES (?, ?, ?)
           ON CONFLICT (project, path) DO UPDATE SET role = excluded.role""",
        (project, path, role),
    )


def _role(conn: sqlite3.Connection, project: str, path: str) -> str | None:
    found = conn.execute("SELECT role FROM reference_roles WHERE project = ? AND path = ?", (project, path)).fetchone()
    return found["role"] if found else None


def roles_of(db: Database, project: str) -> dict[str, str]:
    """Path → role of every image of the project that has one."""
    with db.connect() as conn:
        return dict(conn.execute("SELECT path, role FROM reference_roles WHERE project = ?", (project,)).fetchall())


def remember_roles(db: Database, project: str, sent: Mapping[str, str], cleared: Collection[str]) -> None:
    """Keep the roles in `sent` (path → role); a path in `cleared` that has none there loses its role."""
    with db.connect() as conn:
        for path in cleared:
            if not sent.get(path):
                set_role(conn, project, path, None)
        for path, role in sent.items():
            if role:
                set_role(conn, project, path, role)


def move_role(db: Database, project: str, path: str, new_project: str, new_path: str) -> Callable[[], None]:
    """The role follows its image and replaces the one at the new path, also when the image has none.

    Returns the step that undoes this at both paths.
    """
    with db.connect() as conn:
        role, replaced = _role(conn, project, path), _role(conn, new_project, new_path)
        set_role(conn, project, path, None)
        set_role(conn, new_project, new_path, role)

    def undo() -> None:
        with db.connect() as conn:
            set_role(conn, new_project, new_path, replaced)
            set_role(conn, project, path, role)

    return undo
