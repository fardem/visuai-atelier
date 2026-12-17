"""Checks that .env.example, docker-compose.yml and Dockerfile agree with each other."""
import re
from pathlib import Path

import pytest

from visuail_atelier.config import Settings

ROOT = Path(__file__).parent.parent
APP_PORT = "3060"


def env_example() -> dict[str, str]:
    values = {}
    for line in (ROOT / ".env.example").read_text("utf-8").splitlines():
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


@pytest.mark.parametrize("name", ["FOLDER_INBOX", "FOLDER_REFERENCES", "FOLDER_IMAGES", "FOLDER_ORIGINAL", "FOLDER_META"])
def test_env_example_folder_names_match_defaults(name):
    assert env_example()[name] == Settings.model_fields[name.lower()].default


@pytest.mark.parametrize("name", ["HOST_BASE_DIR", "HOST_DATA_DIR"])
def test_env_example_host_paths_are_relative(name):
    # Docker reads a bare name such as "data" as a named volume, not a folder.
    assert re.match(r"\.\.?/", env_example()[name])


def test_app_port_is_the_same_everywhere():
    dockerfile = (ROOT / "Dockerfile").read_text("utf-8")
    compose = (ROOT / "docker-compose.yml").read_text("utf-8")
    assert env_example()["APP_PUBLISH"] == f"127.0.0.1:{APP_PORT}"
    assert f"${{APP_PUBLISH:-127.0.0.1:{APP_PORT}}}:{APP_PORT}" in compose
    assert f"EXPOSE {APP_PORT}" in dockerfile
    assert f"--port {APP_PORT}" in dockerfile
    assert f"http://127.0.0.1:{APP_PORT}/healthz" in dockerfile


def test_local_data_folder_stays_out_of_git_and_image():
    assert "/data/" in (ROOT / ".gitignore").read_text("utf-8").splitlines()
    assert "data" in (ROOT / ".dockerignore").read_text("utf-8").splitlines()
