"""The app on a local port with fake services, opened in Chromium by Playwright."""

import os
import shutil
import threading
import time
from collections.abc import Iterator
from importlib.util import find_spec
from types import SimpleNamespace

import pytest
import uvicorn

from visuai_atelier.main import create_app
from visuai_atelier.projects import create_project
from visuai_atelier.services import TaskState

from ..conftest import TEST_PASSWORD, TEST_USER, make_clip, make_settings, save_key
from ..test_gallery import make_image
from ..test_generate_web import FakeMcp
from ..test_jobs import CDN, FakeClient

WAIT_MS = 5000
# htmx logs these two when hx-sync ends a price request for a newer one.
ABORTED = ("htmx:afterRequest", "htmx:sendAbort")
# localStorage without the drafts that the server has not confirmed; what a page has stored on its size stays.
FORGET_DRAFTS = """Object.keys(localStorage).filter(key => /draft\\./i.test(key))
  .forEach(key => localStorage.removeItem(key))"""

if find_spec("playwright") is None:
    collect_ignore_glob = ["test_*.py"]


class Service(FakeClient):
    """Completes each task at the second look; hold keeps the tasks running."""

    poll_interval = 0.05

    def __init__(self, clip):
        super().__init__()
        self.clip = clip
        self.hold = False

    def submit_video(self, payload):
        return self.submit_image(payload)

    def get_task(self, task_id):
        self.polls.append(task_id)
        if self.hold or self.polls.count(task_id) == 1:
            return TaskState("processing")
        video = "duration" in self.submits[int(task_id.removeprefix("task_")) - 1]
        return TaskState("completed", [f"{CDN}/{task_id}.{'mp4' if video else 'png'}"], 10)

    def download(self, url, dest, max_bytes=0):
        return shutil.copyfile(self.clip, dest) if url.endswith(".mp4") else super().download(url, dest)


class Prices(FakeMcp):
    """10 credits, $0.01, per image and per second of a clip; delay in seconds before the answer."""

    delay = 0.0

    def estimate_cost(self, model, input):
        time.sleep(self.delay)
        super().estimate_cost(model, input)
        return 10 * int(input.get("duration", 1))


@pytest.fixture(scope="session")
def vp9_clip(tmp_path_factory):
    """Playwright's Chromium plays no H.264; frames can be saved from 1080p on."""
    return make_clip(tmp_path_factory.mktemp("clips") / "clip.mp4", size=(1920, 1080), codec="libvpx-vp9")


@pytest.fixture(scope="session")
def chromium() -> Iterator:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or None)
        yield browser
        browser.close()


@pytest.fixture
def studio(tmp_path, clock, vp9_clip) -> Iterator[SimpleNamespace]:
    """The running app with the project Film: References a, b and c, the clip Shots/S01.mp4 and an empty inbox."""
    settings = make_settings(tmp_path)
    save_key(settings, "reapi", "sk-test")
    project = create_project(settings, "Film")
    for name, color in (("a", "red"), ("b", "green"), ("c", "blue")):
        make_image(project / "References" / f"{name}.png", size=(64, 36), color=color)
    (project / "Shots").mkdir(exist_ok=True)
    shutil.copyfile(vp9_clip, project / "Shots" / "S01.mp4")
    reapi, kie, prices = Service(vp9_clip), Service(vp9_clip), Prices()
    app = create_app(settings, clock, connections={"reapi": (reapi, prices), "kie": (kie, prices)})
    app.state.users.create_user(TEST_USER, TEST_PASSWORD)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        assert thread.is_alive(), "the server did not start"
        time.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield SimpleNamespace(url=f"http://127.0.0.1:{port}", app=app, project=project, reapi=reapi, kie=kie,
                          prices=prices)
    server.should_exit = True
    thread.join(10)


@pytest.fixture
def problems() -> list[str]:
    """What went wrong in the page; a test that causes an error on purpose clears it."""
    return []


@pytest.fixture
def visitor(studio, chromium, problems) -> Iterator:
    """A page without a session. Fails the test on a script error, and on a request to another server."""
    context = chromium.new_context(base_url=studio.url, viewport={"width": 1440, "height": 900}, locale="en-US")
    page = context.new_page()
    page.set_default_timeout(WAIT_MS)
    page.on("pageerror", lambda error: problems.append(f"script error: {error}"))
    page.on("console", lambda message: message.type == "error" and not message.text.startswith(ABORTED)
            and problems.append(f"console: {message.text}"))
    page.on("request", lambda request: request.url.startswith((studio.url, "data:", "blob:"))
            or problems.append(f"foreign server: {request.url}"))
    yield page
    context.close()
    assert problems == []


@pytest.fixture
def page(studio, visitor):
    """Signed in, with Film as the current project."""
    form = {"username": TEST_USER, "password": TEST_PASSWORD}
    assert visitor.request.post("/login", form=form).ok
    assert visitor.request.post("/projects/Film/select").ok
    return visitor


def open_with_draft(page, draft: dict) -> None:
    """The page Generate with this draft and the price that belongs to it."""
    kind = draft["fields"]["kind"]
    path = f"/projects/Film/drafts/{kind}"
    page.goto("/projects")
    page.evaluate(FORGET_DRAFTS)
    for _ in range(3):  # the last save of a page left before can arrive in between
        version = (page.request.get(path).json() or {"version": 0})["version"]
        save = {"page": "test", "pages": {"test": version + 1}, "base": version, "draft": draft}
        if page.request.post(path, data=save).ok:
            break
    page.goto(f"/projects/Film/generate?mode={kind}")
    page.wait_for_function("window.atelierCard && !atelierCard.loading")
    page.locator("#price > span:not(.muted)").wait_for()


def wait_for_missing(page, name: str) -> None:
    """Until both requests for a deleted reference have failed: its picture and verifyTiles in generate.js."""
    page.wait_for_function("""name => performance.getEntriesByType("resource")
      .filter(entry => entry.name.endsWith(name) && entry.responseStatus === 404).length > 1""", arg=name)
