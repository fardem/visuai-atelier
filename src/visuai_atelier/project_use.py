"""Changes in projects run side by side, and renaming a project waits until none runs.

New changes start while the rename waits, as some are part of one under way; they are held up only during the rename.
"""

import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import wraps
from typing import Any

from .config import Settings
from .db import Database
from .projects import projects_on_share

WAIT_SECONDS = 10
gate = threading.Condition()  # held during a rename
_running = 0


class ProjectRenamed(Exception):
    """A change names a project by a former name, as a rename came before it; it has done nothing yet."""


@contextmanager
def project_in_use() -> Iterator[None]:
    """Around everything that changes files of a project and the rows that belong to them; also a decorator."""
    global _running
    with gate:
        _running += 1
    try:
        yield
    finally:
        with gate:
            _running -= 1
            gate.notify_all()


@contextmanager
def all_projects_idle() -> Iterator[None]:
    """TimeoutError if the changes under way take longer than WAIT_SECONDS."""
    with gate:
        if not gate.wait_for(lambda: _running == 0, WAIT_SECONDS):
            raise TimeoutError("files of a project are still being changed")
        yield


def renamed_to(settings: Settings, db: Database, name: str) -> str | None:
    """The project of today that had this name; None if there is none or `name` is a project itself.

    The share is only read if a project had this name.
    """
    with db.connect() as conn:
        found = conn.execute("SELECT new_name FROM project_renames WHERE old_name = ?", (name,)).fetchone()
    if found is None:
        return None
    projects = projects_on_share(settings)
    return found["new_name"] if name not in projects and found["new_name"] in projects else None


def name_today(settings: Settings, db: Database, name: str) -> str:
    return renamed_to(settings, db, name) or name


def refuse_former_name(settings: Settings, db: Database, name: str) -> None:
    """ProjectRenamed for a former name: on a share without letter case it can still lead to the folder.

    Only within project_in_use() or app.state.service_lock does the answer hold until the change is done.
    """
    if renamed_to(settings, db, name) is not None:
        raise ProjectRenamed(name)


def changes_project[T](change: Callable[..., T]) -> Callable[..., T]:
    """project_in_use and refuse_former_name for a function of the settings, the database and the name of a project."""
    @wraps(change)
    def checked(settings: Settings, db: Database, project_name: str, *args: Any, **kwargs: Any) -> T:
        with project_in_use():
            refuse_former_name(settings, db, project_name)
            return change(settings, db, project_name, *args, **kwargs)

    return checked
