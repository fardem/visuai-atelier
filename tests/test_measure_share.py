"""scripts/measure_share.py runs against the installed version and reads only."""

import importlib.util
from pathlib import Path

import pytest

from visuai_atelier.db import Database
from visuai_atelier.projects import create_project

from .test_gallery import make_image

SCRIPT = Path(__file__).parent.parent / "scripts" / "measure_share.py"


@pytest.fixture
def run(settings, monkeypatch, capsys):
    spec = importlib.util.spec_from_file_location("measure_share", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "RUNS", 1)
    monkeypatch.setattr(module, "PAUSE", 0)
    monkeypatch.setattr(module, "Settings", lambda: settings)
    make_image(create_project(settings, "Film") / "Images" / "a.png")
    db = Database(settings.data_dir / "atelier.db")
    db.migrate()

    def call(*names, chosen=None):
        if chosen:
            db.set_setting("ui.current_project", chosen)
        monkeypatch.setattr(module.sys, "argv", ["-", *names])
        return module.main(), capsys.readouterr()

    return call


def test_measures_the_chosen_project(run):
    code, output = run(chosen="Film")
    assert code == 0 and "1 projects, 1 images in the library of Film" in output.out
    assert [line.split("  ")[0] for line in output.out.splitlines()[1:]] == ["Project list", "Library", "Gallery"]


def test_names_a_missing_project(run):
    assert run("Nope")[0] == run()[0] == 2
