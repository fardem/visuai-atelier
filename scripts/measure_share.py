"""Time the listings of project folders on the real share. Reads only.

Runs inside the container against the installed version, so it can compare two versions:

    docker compose exec -T atelier python - < scripts/measure_share.py
    docker compose exec -T atelier python - "My Project" < scripts/measure_share.py

Without a name it takes the project last chosen in the app.
"""

import statistics
import sys
import time
from collections.abc import Callable
from functools import cache

from visuai_atelier import __version__, projects
from visuai_atelier.config import Settings
from visuai_atelier.db import Database
from visuai_atelier.fileops import target_folders
from visuai_atelier.gallery import folder_tree, list_tree
from visuai_atelier.library import library_lists
from visuai_atelier.projects import list_projects, project_dir

RUNS = 5
PAUSE = 2.0  # seconds; a CIFS mount keeps attributes for 1 s unless actimeo says otherwise


def gallery(settings: Settings, project) -> None:
    """What the gallery page lists; its three views share one listing per folder where the version can do that."""
    inbox = frozenset({settings.folder_inbox})
    shared = {"read": cache(projects.read_existing)} if hasattr(projects, "read_existing") else {}
    list_tree(project, "", "newest", skip=inbox, **shared)
    folder_tree(project, inbox, **shared)
    target_folders(settings, project, **shared)


def median_ms(action: Callable[[], object]) -> float:
    times = []
    for _ in range(RUNS):
        time.sleep(PAUSE)
        start = time.perf_counter()
        action()
        times.append((time.perf_counter() - start) * 1000)
    return statistics.median(times)


def main() -> int:
    settings = Settings()
    name = sys.argv[1] if len(sys.argv) > 1 else Database(settings.data_dir / "atelier.db").get_setting("ui.current_project")
    if not name:
        print("No project chosen in the app; give a project name.", file=sys.stderr)
        return 2
    try:
        project = project_dir(settings, name)
    except projects.NotFound:
        print(f"No project folder: {name}", file=sys.stderr)
        return 2
    images = len(library_lists(settings, project)[0])
    print(f"Version {__version__}, {len(list_projects(settings))} projects, {images} images in the library of {name}")
    for label, action in (("Project list", lambda: list_projects(settings)),
                          ("Library", lambda: library_lists(settings, project)),
                          ("Gallery", lambda: gallery(settings, project))):
        print(f"{label:14}{median_ms(action):8.1f} ms")
    return 0


if __name__ == "__main__":
    sys.exit(main())
