"""Changes in projects run side by side; renaming a project waits for them and holds up new ones."""

import threading
from collections.abc import Iterator
from contextlib import contextmanager

WAIT_SECONDS = 10
_idle = threading.Condition()
_running = 0


@contextmanager
def project_in_use() -> Iterator[None]:
    """Around everything that changes files of a project and the rows that belong to them; also a decorator."""
    global _running
    with _idle:
        _running += 1
    try:
        yield
    finally:
        with _idle:
            _running -= 1
            _idle.notify_all()


@contextmanager
def all_projects_idle() -> Iterator[None]:
    """TimeoutError if the changes under way take longer than WAIT_SECONDS."""
    with _idle:
        if not _idle.wait_for(lambda: _running == 0, WAIT_SECONDS):
            raise TimeoutError("files of a project are still being changed")
        yield
