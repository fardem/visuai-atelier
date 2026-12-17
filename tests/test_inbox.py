import json
from pathlib import Path

import pytest
from PIL import Image

from visuail_atelier.db import Database
from visuail_atelier.inbox import (
    DEFAULT_NAME_PATTERN,
    discard_result,
    get_result,
    save_result,
    suggest_name,
    validate_asset_id,
)
from visuail_atelier.projects import create_project

JOB = "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6"


@pytest.fixture
def db(settings) -> Database:
    database = Database(settings.data_dir / "atelier.db")
    database.migrate()
    return database


@pytest.fixture
def project(settings) -> Path:
    return create_project(settings, "Film")


def add_result(db, project: Path, idx: int = 1) -> str:
    """A result as the job service leaves it: PNG in Eingang, original and meta kept."""
    base = f"{JOB[:8]}_{idx}"
    Image.new("RGB", (32, 18), "teal").save(project / "Eingang" / f"{base}.png")
    Image.new("RGB", (32, 20), "teal").save(project / "_original" / f"{base}.png")
    (project / "_meta" / f"{base}.json").write_text(json.dumps({"job_id": JOB, "result_index": idx}), "utf-8")
    result_id = f"r{idx}"
    with db.connect() as conn:
        conn.execute(
            """INSERT OR IGNORE INTO jobs (id, client_token, project, family, variant, model_id, channel, prompt,
                   references_json, options_json, aspect, tier, target_width, target_height, count, status, created_at)
               VALUES (?, 'tok', 'Film', 'gpt-image-2.6', 'sunburst', 'gpt-image-2.6-sunburst', 'standard', 'p',
                   '[]', '{}', '16:9', 'Full HD', 32, 18, 1, 'completed', '2026-12-17T12:00:00+00:00')""",
            (JOB,),
        )
        conn.execute(
            """INSERT INTO results (id, job_id, idx, original_path, inbox_path, meta_path, width, height, status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, 32, 18, 'inbox', '2026-12-17T12:01:00+00:00')""",
            (result_id, JOB, idx, f"_original/{base}.png", f"Eingang/{base}.png", f"_meta/{base}.json"),
        )
    return result_id


def test_default_pattern():
    assert DEFAULT_NAME_PATTERN == "{id}_v{n}"


def test_suggest_v1_when_empty(tmp_path):
    assert suggest_name(tmp_path, "F1-K1") == "F1-K1_v1.png"


def test_suggest_v1_when_folder_missing(tmp_path):
    assert suggest_name(tmp_path / "nope", "F1") == "F1_v1.png"


def test_suggest_skips_existing_and_approved(tmp_path):
    (tmp_path / "F1-K1_v1.png").touch()
    (tmp_path / "F1-K1_v2_APPROVED.png").touch()
    assert suggest_name(tmp_path, "F1-K1") == "F1-K1_v3.png"


def test_suggest_ignores_other_ids_and_counts_case_insensitively(tmp_path):
    (tmp_path / "F1-K1_v7.png").touch()
    (tmp_path / "f1_v2.png").touch()
    (tmp_path / "F10_v9.png").touch()
    assert suggest_name(tmp_path, "F1") == "F1_v3.png"


def test_suggest_custom_pattern(tmp_path):
    (tmp_path / "S01-F1-v4.png").touch()
    assert suggest_name(tmp_path, "F1", "S01-{id}-v{n}") == "S01-F1-v5.png"


def test_suggest_pattern_needs_placeholders(tmp_path):
    with pytest.raises(ValueError):
        suggest_name(tmp_path, "F1", "{id}_final")


@pytest.mark.parametrize("asset_id", ["F1", "F1-K1", "R2-A", "G2", "S01", "o_3"])
def test_valid_asset_ids(asset_id):
    assert validate_asset_id(asset_id) == asset_id


@pytest.mark.parametrize("asset_id", ["", "a/b", "x:y", " F1", "F1 ", "-F1", "Gölge", "a" * 65, "..", "F1.png"])
def test_invalid_asset_ids(asset_id):
    with pytest.raises(ValueError):
        validate_asset_id(asset_id)


def test_get_result(settings, db, project):
    result_id = add_result(db, project)
    result = get_result(db, result_id)
    assert result["project"] == "Film"
    assert result["status"] == "inbox"
    assert get_result(db, "missing") is None


def test_save_moves_png_and_meta(settings, db, project):
    result_id = add_result(db, project)
    dest = save_result(settings, db, result_id, "Bilder", "F1_v1.png")

    assert dest == project / "Bilder" / "F1_v1.png"
    with Image.open(dest) as img:
        assert img.size == (32, 18)
    assert not (project / "Eingang" / f"{JOB[:8]}_1.png").exists()
    assert (project / "_original" / f"{JOB[:8]}_1.png").exists()
    meta_path = project / "_meta" / "F1_v1.json"
    meta = json.loads(meta_path.read_text("utf-8"))
    assert meta["saved_path"] == "Bilder/F1_v1.png"
    assert not (project / "_meta" / f"{JOB[:8]}_1.json").exists()

    result = get_result(db, result_id)
    assert (result["status"], result["saved_path"], result["inbox_path"]) == ("saved", "Bilder/F1_v1.png", None)
    assert result["meta_path"] == "_meta/F1_v1.json"


def test_save_appends_png_extension(settings, db, project):
    dest = save_result(settings, db, add_result(db, project), "Bilder", "F1_v1")
    assert dest.name == "F1_v1.png"


def test_save_creates_missing_subfolder(settings, db, project):
    dest = save_result(settings, db, add_result(db, project), "Shots/S01", "S01_v1.png")
    assert dest == project / "Shots" / "S01" / "S01_v1.png"


def test_save_refuses_overwrite(settings, db, project):
    existing = project / "Bilder" / "F1_v1.png"
    existing.write_bytes(b"keep me")
    result_id = add_result(db, project)
    with pytest.raises(FileExistsError):
        save_result(settings, db, result_id, "Bilder", "F1_v1.png")
    assert existing.read_bytes() == b"keep me"
    assert get_result(db, result_id)["status"] == "inbox"


def test_save_refuses_overwrite_case_insensitive(settings, db, project):
    (project / "Bilder" / "f1_v1.png").write_bytes(b"keep me")
    with pytest.raises(FileExistsError):
        save_result(settings, db, add_result(db, project), "Bilder", "F1_v1.png")


@pytest.mark.parametrize("target", ["../Other", "/tmp", "_original", "Bilder/../../x", "Bilder/_meta"])
def test_save_rejects_traversal_target(settings, db, project, target):
    result_id = add_result(db, project)
    with pytest.raises(ValueError):
        save_result(settings, db, result_id, target, "F1_v1.png")
    assert get_result(db, result_id)["status"] == "inbox"


@pytest.mark.parametrize("filename", ["", "../F1.png", "a/b.png", "CON.png", "x:y.png", "_hidden.png"])
def test_save_rejects_bad_filenames(settings, db, project, filename):
    with pytest.raises(ValueError):
        save_result(settings, db, add_result(db, project), "Bilder", filename)


def test_save_twice_is_rejected(settings, db, project):
    result_id = add_result(db, project)
    save_result(settings, db, result_id, "Bilder", "F1_v1.png")
    with pytest.raises(ValueError):
        save_result(settings, db, result_id, "Bilder", "F1_v2.png")


def test_meta_name_collision_keeps_both(settings, db, project):
    first = add_result(db, project, 1)
    second = add_result(db, project, 2)
    save_result(settings, db, first, "Bilder", "F1_v1.png")
    save_result(settings, db, second, "Shots", "F1_v1.png")
    metas = sorted(p.name for p in (project / "_meta").iterdir())
    assert "F1_v1.json" in metas
    assert len(metas) == 2
    second_meta = project / get_result(db, second)["meta_path"]
    assert json.loads(second_meta.read_text("utf-8"))["saved_path"] == "Shots/F1_v1.png"


def test_discard_keeps_original_and_meta(settings, db, project):
    result_id = add_result(db, project)
    discard_result(settings, db, result_id)
    assert not (project / "Eingang" / f"{JOB[:8]}_1.png").exists()
    assert (project / "_original" / f"{JOB[:8]}_1.png").exists()
    assert (project / "_meta" / f"{JOB[:8]}_1.json").exists()
    result = get_result(db, result_id)
    assert (result["status"], result["inbox_path"]) == ("discarded", None)


def test_discard_saved_result_is_rejected(settings, db, project):
    result_id = add_result(db, project)
    save_result(settings, db, result_id, "Bilder", "F1_v1.png")
    with pytest.raises(ValueError):
        discard_result(settings, db, result_id)
    assert (project / "Bilder" / "F1_v1.png").exists()
