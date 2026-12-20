from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from visuai_atelier import users
from visuai_atelier.config import Settings
from visuai_atelier.main import create_app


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


@pytest.fixture(autouse=True)
def fast_scrypt(request, monkeypatch):
    """Hash with a small scrypt cost; a test marked real_scrypt keeps the production value."""
    if request.node.get_closest_marker("real_scrypt") is None:
        monkeypatch.setattr(users, "SCRYPT_N", 2**10)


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


@pytest.fixture
def png(settings: Settings) -> Path:
    """A small PNG in the project "Film"."""
    path = settings.base_dir / "Film" / "References" / "sheet.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (16, 16), "blue").save(path, format="PNG")
    return path
