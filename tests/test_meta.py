"""Descriptions of images that get the same name at the same time."""

import json
import sqlite3
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from visuai_atelier import fileops, frames
from visuai_atelier.fileops import delete_images, image_record, move_images, rename_image, restore_trashed
from visuai_atelier.frames import save_frame
from visuai_atelier.inbox import save_result
from visuai_atelier import meta

from .test_fileops import NOW, db, other, project, row  # noqa: F401
from .test_inbox import JOB, OTHER_JOB, add_result

FOLDERS = ("Images", "References")


@pytest.fixture
def slow_share(monkeypatch):
    """The answer to a question and a write take 20 ms each, so that requests sent together overlap."""
    exists, write_text = Path.exists, Path.write_text

    def late_exists(self, **kwargs):
        found = exists(self, **kwargs)
        time.sleep(0.02)
        return found

    def late_write(self, *args, **kwargs):
        time.sleep(0.02)
        return write_text(self, *args, **kwargs)

    monkeypatch.setattr(Path, "exists", late_exists)
    monkeypatch.setattr(Path, "write_text", late_write)


def at_once(*calls) -> list:
    """What each call returns or raises when all start together."""
    start, answers = threading.Barrier(len(calls)), [None] * len(calls)

    def run(place, call):
        start.wait()
        try:
            answers[place] = call()
        except Exception as exc:
            answers[place] = exc

    threads = [threading.Thread(target=run, args=numbered) for numbered in enumerate(calls)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return answers


def saved(settings, db, project, folder: str, name: str, job: str) -> str:
    result_id = add_result(db, project, job=job)
    save_result(settings, db, result_id, folder, name)
    return result_id


def described_by(project: Path, meta_path: str) -> tuple[str, str]:
    """The job and the place that the description names."""
    data = json.loads((project / meta_path).read_text("utf-8"))
    return data["job_id"], data["saved_path"]


def assert_own_descriptions(db, project, name: str) -> None:
    """The images of both jobs are saved as `name`, each with its own description."""
    with db.connect() as conn:
        rows = conn.execute("SELECT job_id, saved_path, meta_path FROM results ORDER BY saved_path").fetchall()
    assert [found["saved_path"] for found in rows] == [f"{folder}/{name}" for folder in FOLDERS]
    assert [described_by(project, found["meta_path"]) for found in rows] == [
        (found["job_id"], found["saved_path"]) for found in rows]
    assert {found["job_id"] for found in rows} == {JOB, OTHER_JOB}
    assert len(list((project / "_meta").iterdir())) == 2


def test_each_new_description_gets_its_own_file(tmp_path, slow_share):
    paths = at_once(*(lambda n=n: meta.write_new_meta(tmp_path, "F1", "job", {"n": n}) for n in range(5)))
    assert sorted(path.name for path in paths) == [
        "F1.json", "F1__job-2.json", "F1__job-3.json", "F1__job-4.json", "F1__job.json"]
    assert [json.loads(path.read_text("utf-8"))["n"] for path in paths] == list(range(5))
    assert len(list(tmp_path.iterdir())) == 5


def test_two_results_saved_under_one_name(settings, db, project, slow_share):
    ids = [add_result(db, project, job=job) for job in (JOB, OTHER_JOB)]
    at_once(*(lambda i=i, folder=folder: save_result(settings, db, i, folder, "F1")
              for i, folder in zip(ids, FOLDERS, strict=True)))
    assert_own_descriptions(db, project, "F1.png")


def test_two_images_renamed_to_one_name(settings, db, project, slow_share):
    for folder, name, job in zip(FOLDERS, ("a", "b"), (JOB, OTHER_JOB), strict=True):
        saved(settings, db, project, folder, name, job)
    at_once(lambda: rename_image(settings, db, "Film", "Images", "a.png", "F1"),
            lambda: rename_image(settings, db, "Film", "References", "b.png", "F1"))
    assert_own_descriptions(db, project, "F1.png")


def test_a_change_of_the_letter_case_meets_a_save_under_that_name(settings, db, project, slow_share):
    saved(settings, db, project, "Images", "f1", JOB)
    waiting = add_result(db, project, job=OTHER_JOB)
    at_once(lambda: rename_image(settings, db, "Film", "Images", "f1.png", "F1"),
            lambda: save_result(settings, db, waiting, "References", "F1"))
    assert_own_descriptions(db, project, "F1.png")


def test_two_images_restored_under_one_name(settings, db, project, slow_share):
    for folder, job in zip(FOLDERS, (JOB, OTHER_JOB), strict=True):
        saved(settings, db, project, folder, "F1", job)
    ids = [delete_images(settings, db, "Film", folder, ["F1.png"], NOW).trash_ids[0] for folder in FOLDERS]
    at_once(*(lambda i=i: restore_trashed(settings, db, "Film", i) for i in ids))
    assert_own_descriptions(db, project, "F1.png")


def test_two_images_moved_to_another_project_under_one_name(settings, db, project, other, slow_share):
    for folder, job in zip(FOLDERS, (JOB, OTHER_JOB), strict=True):
        saved(settings, db, project, folder, "F1", job)
    at_once(*(lambda folder=folder: move_images(settings, db, "Film", folder, ["F1.png"], "Other", folder)
              for folder in FOLDERS))
    found = sorted(described_by(other, path) for path in (other / "_meta").iterdir())
    assert found == [(JOB, "Images/F1.png"), (OTHER_JOB, "References/F1.png")]


def test_two_frames_saved_under_one_name(settings, project, monkeypatch, slow_share):
    monkeypatch.setattr(frames, "probe", lambda clip: SimpleNamespace(frames_usable=True, fps=24))
    monkeypatch.setattr(frames, "frame_at", lambda clip, seconds: (Image.new("RGB", (8, 8)), 0.5))
    at_once(*(lambda folder=folder: save_frame(settings, project, f"{folder}/a.mp4", None, folder, NOW)
              for folder in FOLDERS))
    found = sorted(json.loads(path.read_text("utf-8"))["saved_path"] for path in (project / "_meta").iterdir())
    assert found == [f"{folder}/a_f12.png" for folder in FOLDERS]


# --- a change that fails while another image takes the name ------------------------------------


@pytest.fixture
def save_then_fail(settings, db, project, monkeypatch):
    """save_then_fail(step, name): that step of fileops.py first lets another image be saved as `name`, then fails."""
    waiting = add_result(db, project, job=OTHER_JOB)

    def arm(step: str, name: str) -> None:
        real = getattr(fileops, step)

        def broken(*args, **kwargs):
            monkeypatch.setattr(fileops, step, real)
            save_result(settings, db, waiting, "References", name)
            raise sqlite3.OperationalError("database is locked")

        monkeypatch.setattr(fileops, step, broken)

    yield arm
    meta_path = row(db, waiting)["meta_path"]
    assert described_by(project, meta_path)[0] == OTHER_JOB


@pytest.mark.parametrize("new_stem", ["F1", "g1"])
def test_a_failed_rename_leaves_the_description_of_another_image(settings, db, project, save_then_fail, new_stem):
    result_id = saved(settings, db, project, "Images", "f1", JOB)
    before = row(db, result_id)
    save_then_fail("follow_file", "f1")
    with pytest.raises(sqlite3.OperationalError):
        rename_image(settings, db, "Film", "Images", "f1.png", new_stem)
    assert row(db, result_id) == before
    assert described_by(project, before["meta_path"]) == (JOB, "Images/f1.png")


def test_a_failed_delete_leaves_the_description_of_another_image(settings, db, project, save_then_fail):
    result_id = saved(settings, db, project, "Images", "F1", JOB)
    save_then_fail("_record_trash", "F1")
    with pytest.raises(sqlite3.OperationalError):
        delete_images(settings, db, "Film", "Images", ["F1.png"], NOW)
    after = row(db, result_id)
    assert (after["status"], after["saved_path"]) == ("saved", "Images/F1.png")
    assert described_by(project, after["meta_path"]) == (JOB, "Images/F1.png")


# --- letter case ------------------------------------------------------------------------------


def test_letter_case_changes_beside_the_description_of_another_image(settings, db, project):
    saved(settings, db, project, "References", "F1", OTHER_JOB)
    saved(settings, db, project, "Images", "f1", JOB)
    rename_image(settings, db, "Film", "Images", "f1.png", "F1")
    assert_own_descriptions(db, project, "F1.png")


def test_a_description_without_a_result_is_found_in_another_letter_case(settings, db, project, other):
    saved(settings, db, project, "Images", "f1", JOB)
    move_images(settings, db, "Film", "Images", ["f1.png"], "Other", "Images")  # the result stays in Film
    rename_image(settings, db, "Other", "Images", "f1.png", "F1")
    found = image_record(settings, db, "Other", other, "Images/F1.png")
    assert (found.meta["job_id"], found.meta["saved_path"]) == (JOB, "Images/F1.png")
