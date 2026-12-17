from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from visuail_atelier.config import Settings
from visuail_atelier.main import create_app


class FakeClock:
    """Controllable UTC clock for tests."""

    def __init__(self, start: datetime | None = None) -> None:
        self.now = start or datetime(2026, 12, 17, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs: float) -> None:
        self.now += timedelta(**kwargs)


MARKER = ".visuail-atelier"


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


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return make_settings(tmp_path)


@pytest.fixture
def client(settings: Settings, clock: FakeClock):
    with TestClient(create_app(settings, clock)) as test_client:
        yield test_client
