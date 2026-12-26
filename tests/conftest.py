import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from inspect import iscoroutinefunction
from pathlib import Path

import av
import pytest
from av.stream import Disposition
from av.video.reformatter import Colorspace
from fastapi import FastAPI
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient
from PIL import Image

from visuai_atelier import users
from visuai_atelier.config import Settings
from visuai_atelier.db import Database
from visuai_atelier.main import create_app
from visuai_atelier.projects import list_projects, name_key, project_dir
from visuai_atelier.service_check import ServiceCheck


class FakeClock:
    """Controllable UTC clock for tests."""

    def __init__(self, start: datetime | None = None) -> None:
        self.now = start or datetime(2026, 12, 17, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: float) -> None:
        self.now += timedelta(**kwargs)


MARKER = ".visuai-atelier"
TEST_USER = "admin"
TEST_PASSWORD = "correct-horse-42"


def make_settings(tmp_path: Path, _keep_marker: bool = True, **overrides) -> Settings:
    base = tmp_path / "base"
    data = tmp_path / "data"
    base.mkdir(exist_ok=True)
    data.mkdir(exist_ok=True)
    if _keep_marker:
        (base / MARKER).touch()  # marks the real share; missing when the NAS is not mounted
    values = {
        "base_dir": base,
        "data_dir": data,
        "public_base_url": "https://atelier.example.com",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


def find_in_any_case(monkeypatch, *modules) -> None:
    """These modules also find the folder of a project by another spelling, as on a share without letter case."""
    def any_case(settings: Settings, name: str) -> Path:
        return project_dir(settings, next((p for p in list_projects(settings) if name_key(p) == name_key(name)), name))

    for module in modules:
        monkeypatch.setattr(module, "project_dir", any_case)


def save_key(settings: Settings, service: str, key: str) -> None:
    """Store the key of a service; before create_app, which reads the keys only once."""
    db = Database(settings.data_dir / "atelier.db")
    db.migrate()
    db.set_setting(f"{service}.api_key", key)


@pytest.fixture(autouse=True)
def fast_scrypt(request, monkeypatch):
    """Hash with a small scrypt cost; a test marked real_scrypt keeps the production value."""
    if request.node.get_closest_marker("real_scrypt") is None:
        monkeypatch.setattr(users, "SCRYPT_N", 2**10)


@pytest.fixture(autouse=True)
def no_service_check(request, monkeypatch):
    """A page would start a thread that asks the fake accounts for models and prices."""
    if request.node.get_closest_marker("service_check") is None:
        monkeypatch.setattr(ServiceCheck, "start_due", lambda self: None)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return make_settings(tmp_path)


def sign_in(client: TestClient) -> TestClient:
    """Log the client in as TEST_USER, creating the user first if the app has none by that name."""
    users = client.app.state.users
    if users.find_user(TEST_USER) is None:
        users.create_user(TEST_USER, TEST_PASSWORD)
    response = client.post("/login", data={"username": TEST_USER, "password": TEST_PASSWORD}, follow_redirects=False)
    assert response.status_code == 303, response.text
    return client


@contextmanager
def signed_in(app: FastAPI, **kwargs) -> Iterator[TestClient]:
    with TestClient(app, **kwargs) as client:
        yield sign_in(client)


def addresses(app: FastAPI, method: str, only_async: bool = False) -> list[str]:
    """An address of each route of the app that takes `method`, in the project "Film" and with "1" as every id."""
    values = {"name": "Film", "kind": "image", "service": "reapi", "path": "References/sheet.png"}
    return [re.sub(r"{(\w+)[^}]*}", lambda part: values.get(part[1], "1"), route.path)
            for route in iter_route_contexts(app.routes)
            if method in (route.methods or ()) and (iscoroutinefunction(route.endpoint) or not only_async)]


@pytest.fixture
def client(settings: Settings, clock: FakeClock):
    with signed_in(create_app(settings, clock)) as test_client:
        yield test_client


@pytest.fixture
def anon(settings: Settings, clock: FakeClock):
    """A client without a session, of an app that already has TEST_USER."""
    app = create_app(settings, clock)
    app.state.users.create_user(TEST_USER, TEST_PASSWORD)
    with TestClient(app) as test_client:
        yield test_client


def make_clip(path: Path, size: tuple[int, int] = (320, 180), frames: int = 12, fps: int = 24, codec: str = "libx264",
              audio_seconds: float = 0, container: str = "mp4", cover: bool = False) -> Path:
    """A clip whose frame n has the grey value 20 + 10 n, except frame 0, which is (200, 40, 40). `cover` attaches a
    white picture of 64 x 36 pixels as a second video stream."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with av.open(str(path), "w", format=container) as out:
        options = {"crf": "8"} | ({} if codec == "libvpx-vp9" else {"preset": "ultrafast"})
        if codec == "libx265":  # with B-frames it gives a clip of a few frames random time stamps, which the muxer refuses
            options["x265-params"] = "bframes=0"
        stream = out.add_stream(codec, rate=fps, options=options)
        stream.width, stream.height, stream.pix_fmt = *size, "yuv420p"
        stream.codec_context.colorspace = 1
        sound = out.add_stream("aac", rate=44100) if audio_seconds else None
        if cover:
            picture = out.add_stream("mjpeg", rate=1)
            picture.width, picture.height, picture.pix_fmt = 64, 36, "yuvj420p"
            picture.disposition = Disposition.attached_pic
        for number in range(frames):
            grey = min(20 + 10 * number, 250)
            image = Image.new("RGB", size, (grey, grey, grey) if number else (200, 40, 40))
            frame = av.VideoFrame.from_image(image).reformat(format="yuv420p", dst_colorspace=Colorspace.ITU709)
            frame.pts = number
            out.mux(stream.encode(frame))
        out.mux(stream.encode(None))
        if sound:
            for number in range(int(audio_seconds * 44100 / 1024)):
                silence = av.AudioFrame(format="fltp", layout="stereo", samples=1024)
                for plane in silence.planes:
                    plane.update(bytes(plane.buffer_size))
                silence.sample_rate, silence.pts = 44100, number * 1024
                out.mux(sound.encode(silence))
            out.mux(sound.encode(None))
        if cover:
            white = av.VideoFrame.from_image(Image.new("RGB", (64, 36), "white")).reformat(format="yuvj420p")
            out.mux(picture.encode(white))
            out.mux(picture.encode(None))
    return path


def make_sound(path: Path, seconds: float = 5) -> Path:
    """Silence as .wav or .aiff."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with av.open(str(path), "w") as out:
        sound = out.add_stream("pcm_s16be" if path.suffix == ".aiff" else "pcm_s16le", rate=8000, layout="mono")
        silence = av.AudioFrame(format="s16", layout="mono", samples=int(8000 * seconds))
        silence.planes[0].update(bytes(silence.planes[0].buffer_size))
        silence.sample_rate, silence.pts = 8000, 0
        out.mux(sound.encode(silence))
        out.mux(sound.encode(None))
    return path


@pytest.fixture
def png(settings: Settings) -> Path:
    """A small PNG in the project "Film"."""
    path = settings.base_dir / "Film" / "References" / "sheet.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (16, 16), "blue").save(path, format="PNG")
    return path
