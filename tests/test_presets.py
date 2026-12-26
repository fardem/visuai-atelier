"""Presets and snippets in the database: names, order, versions, projects and the values a preset keeps."""

import shutil
import threading
from datetime import timedelta

import pytest

from visuai_atelier import presets as presets_module
from visuai_atelier import project_use
from visuai_atelier.db import Database
from visuai_atelier.presets import EntryError, Presets, Snippets, purge_deleted
from visuai_atelier.project_rename import rename_project
from visuai_atelier.projects import create_project

GPT = {"model": "gpt-image-2.6:sunburst", "channel": "standard", "aspect": "16:9", "tier": "Full HD", "count": "1",
       "quality": "max", "complexity": "high"}
SEEDANCE = {"model": "seedance-2.5", "channel": "pr", "inputs": "references", "aspect": "16:9", "tier": "720p",
            "duration": "8", "audio": "off"}


@pytest.fixture
def db(settings) -> Database:
    database = Database(settings.data_dir / "atelier.db")
    database.migrate()
    for name in ("Film", "Other"):
        create_project(settings, name)
    return database


@pytest.fixture
def presets(settings, db, clock) -> Presets:
    return Presets(settings, db, clock)


@pytest.fixture
def snippets(settings, db, clock) -> Snippets:
    return Snippets(settings, db, clock)


def preset(presets, name="Style", kind="image", **fields):
    return presets.create(kind, {"name": name, "values": GPT if kind == "image" else SEEDANCE} | fields)


def snippet(snippets, name="Anchor", project="", text="Film still."):
    return snippets.create("", {"name": name, "project": project, "text": text})


def names(store, project="Film", kind="") -> list[str]:
    return [entry.name for entry in store.listed(project, kind)]


def refused(action, *args) -> EntryError:
    with pytest.raises(EntryError) as caught:
        action(*args)
    return caught.value


# --- values -----------------------------------------------------------------------------


def test_a_preset_keeps_model_output_and_settings(presets):
    form = GPT | {"provider": "openai", "service": "reapi", "service_for": "", "prompt": "x", "audio": "on",
                  "thinking_level": "high", "inputs": "frames", "duration": "5"}
    entry = preset(presets, values=form, before=" Film still.\r\nGrain. \n", after="No text.")
    assert entry.values == GPT | {"channel": ""}
    assert list(entry.values)[-2:] == ["quality", "complexity"]  # in the order of the page
    assert (entry.before, entry.after, entry.service, entry.project) == ("Film still.\nGrain.", "No text.", "", "")
    assert presets.get(entry.id) == entry


@pytest.mark.parametrize("model,inputs,kept", [
    ("vidu-q4", "frames", False), ("vidu-q4", "references", True),
    ("grok-imagine-video-1.5", "frames", True),  # at kie.ai it applies without an image
    ("kling-4.5-preview", "frames", True)])
def test_a_preset_has_no_ratio_where_none_applies(presets, model, inputs, kept):
    values = {"model": model, "inputs": inputs, "aspect": "9:16", "tier": "480p", "duration": "5"}
    assert ("aspect" in preset(presets, kind="video", values=values).values) is kept


def test_a_video_preset_keeps_input_and_length_but_no_count(presets):
    entry = preset(presets, kind="video", values=SEEDANCE | {"count": "3"})
    assert entry.values == SEEDANCE | {"channel": ""}


@pytest.mark.parametrize("channel, service, kept", [
    ("pr", "", ""), ("standard", "", ""), ("standard", "kie", ""),  # the first channel of reAPI and of kie.ai
    ("eco", "", "eco"), ("eco", "reapi", "eco"), ("eco", "kie", ""), ("", "", ""),
])
def test_the_first_channel_is_stored_empty(presets, channel, service, kept):
    entry = preset(presets, kind="video", values=SEEDANCE | {"channel": channel}, service=service)
    assert entry.values["channel"] == kept


def test_kie_as_fixed_service_ends_the_channel(presets):
    entry = preset(presets, values=GPT | {"channel": "official"}, service="reapi")
    changed = presets.update(entry.id, entry.version, {"service": "kie"})
    assert (changed.service, changed.values["channel"]) == ("kie", "")


def test_a_fixed_service_without_the_channel_ends_it(presets):
    entry = preset(presets, values=GPT | {"model": "gpt-image-2.6:sunburst", "channel": "adobe"}, service="reapi")
    assert entry.values["channel"] == "adobe"
    assert presets.update(entry.id, entry.version, {"service": "beatapi"}).values["channel"] == ""
    other = preset(presets, "Other", values=entry.values | {"channel": "official"}, service="beatapi")
    assert other.values["channel"] == "official"


def test_settings_of_every_service_and_channel_are_kept(presets):
    # GPT Image 2 has a quality on two channels of reAPI only, none on the first one and none at kie.ai
    values = {"model": "gpt-image-2", "channel": "", "aspect": "1:1", "tier": "Full HD", "count": "1", "quality": "low"}
    assert preset(presets, values=values).values == values


def test_empty_and_missing_values_are_left_out(presets):
    entry = preset(presets, values={"model": "gpt-image-2.6:flare", "aspect": "", "quality": "low"})
    assert entry.values == {"model": "gpt-image-2.6:flare", "channel": "", "quality": "low"}


def test_an_unknown_model_is_refused(presets):
    for values in ({"model": "gone"}, {}, {"model": "seedance-2.5"}, {"model": 5}):  # a video model for images
        error = refused(presets.create, "image", {"name": "Style", "values": values})
        assert (error.reason, error.key) == ("model", "error.model")


def gone_model(db, entry_id: int) -> None:
    with db.connect() as conn:
        conn.execute("UPDATE presets SET values_json = REPLACE(values_json, 'gpt-image-2.6:sunburst', 'gone') "
                     "WHERE id = ?", (entry_id,))


def test_a_preset_whose_model_is_gone_can_be_edited(presets, db):
    entry = preset(presets)
    gone_model(db, entry.id)
    stored = presets.get(entry.id).values
    changed = presets.update(entry.id, 1, {"name": "Old", "project": "Film", "before": "Ink.", "values": stored})
    assert (changed.name, changed.project, changed.before, changed.values) == ("Old", "Film", "Ink.", stored)
    assert refused(presets.update, entry.id, 2, {"values": {"model": "also gone"}}).reason == "model"
    assert refused(presets.create, "image", {"name": "Copy", "values": stored}).reason == "model"
    assert presets.update(entry.id, 2, {"values": GPT}).values["model"] == GPT["model"]


# --- names and texts --------------------------------------------------------------------


def test_names_are_trimmed_and_limited(snippets):
    assert snippet(snippets, "  Style \t\n anchor ").name == "Style anchor"
    assert snippet(snippets, "x" * 60).name == "x" * 60
    for name in ("", " \n ", "y" * 61):
        error = refused(snippet, snippets, name)
        assert (error.reason, error.key, error.params) == ("name", "error.entry_name", {"max": 60})


def test_texts_are_limited(presets, snippets):
    assert len(snippet(snippets, text="x" * 4000 + " \n").text) == 4000
    error = refused(snippet, snippets, "Long", "", "x" * 4001)
    assert (error.reason, error.key, error.params) == ("text", "error.text_too_long", {"max": 4000})
    assert refused(snippet, snippets, "Empty", "", " \r\n").key == "error.entry_text"
    entry = preset(presets, before="x" * 4000)
    for part in ("before", "after"):
        assert refused(presets.update, entry.id, 1, {part: "x" * 4001}).reason == "text"
    assert presets.update(entry.id, 1, {"before": ""}).before == ""


def test_a_name_stands_once_among_the_entries_seen_together(presets):
    preset(presets, "Style", project="Film")
    error = refused(preset, presets, " STYLE ")
    assert (error.reason, error.key, error.params) == (
        "name_taken", "error.entry_name_taken_in", {"name": "Style", "project": "Film"})
    assert refused(presets.create, "image", {"name": "Style", "values": GPT, "project": "Film"}).key == "error.entry_name_taken"
    for project in ("", "Film"):  # for all projects: against every entry of the list
        fields = {"name": "style", "values": GPT, "project": project}
        assert refused(presets.create, "image", fields).reason == "name_taken"
    preset(presets, "Style", project="Other")
    preset(presets, "Style", kind="video")
    everywhere = preset(presets, "Straße")
    fields = {"name": "STRASSE", "values": GPT, "project": "Other"}
    assert refused(presets.create, "image", fields).reason == "name_taken"
    assert refused(presets.update, everywhere.id, 1, {"name": "style"}).reason == "name_taken"
    assert presets.update(everywhere.id, 1, {"name": "STRASSE"}).name == "STRASSE"  # its own name


def test_moving_an_entry_checks_its_name_there(snippets):
    snippet(snippets, "Anchor", "Film")
    other = snippet(snippets, "Anchor", "Other")
    for project in ("Film", ""):
        assert refused(snippets.update, other.id, 1, {"project": project}).reason == "name_taken"


@pytest.mark.parametrize("fields", [
    {"name": 5}, {"name": None}, {"project": "Nowhere"}, {"project": ["Film"]}, {"service": "other"}, {"before": 1},
    {"values": []}, {"values": GPT | {"count": 3}}, {"values": GPT | {"count": 0}}, {"values": GPT | {"channel": None}},
    {"values": GPT | {"tier": "x" * 61}}, {"id": 3}, {"text": "x"},
    {"kind": None}, {"orphan": False},
])
def test_other_fields_and_types_are_refused(presets, fields):
    entry = preset(presets)
    for action, args in ((presets.create, ("image", {"name": "New", "values": GPT} | fields)),
                         (presets.update, (entry.id, 1, fields))):
        error = refused(action, *args)
        assert (error.reason, error.key) == ("form", "error.form_incomplete")
    assert names(presets, kind="image") == ["Style"] and presets.get(entry.id) == entry


@pytest.mark.parametrize("kind", ["", "audio", None, ["image"]])
def test_a_preset_is_for_images_or_clips(presets, kind):
    assert refused(presets.create, kind, {"name": "Style", "values": GPT}).reason == "form"
    assert refused(presets.sort, kind, []).reason == "form"


# --- change, delete, restore ------------------------------------------------------------


def test_every_change_raises_the_version(snippets):
    entry = snippet(snippets)
    assert entry.version == 1
    changed = snippets.update(entry.id, 1, {"text": "Drawing."})
    assert (changed.version, changed.name, changed.text) == (2, "Anchor", "Drawing.")
    error = refused(snippets.update, entry.id, 1, {"text": "Ink."})
    assert (error.reason, error.key) == ("changed", "error.entry_changed")
    assert snippets.update(entry.id, None, {"text": "Ink."}).version == 3  # overwrites


def test_restore_brings_back_place_and_content(snippets, clock):
    first, second, third = (snippet(snippets, name) for name in ("A", "B", "C"))
    snippets.delete(second.id)
    assert names(snippets) == ["A", "C"]
    for action in (snippets.get, snippets.delete):
        assert refused(action, second.id).reason == "gone"
    assert refused(snippets.update, second.id, None, {}).reason == "gone"
    snippet(snippets, "D")
    assert snippets.restore(second.id) == second
    assert names(snippets) == ["A", "B", "C", "D"]
    assert snippets.restore(second.id) == second  # pressed twice


def test_restore_refuses_a_name_taken_since(snippets):
    entry = snippet(snippets)
    snippets.delete(entry.id)
    snippet(snippets, "anchor")
    assert refused(snippets.restore, entry.id).reason == "name_taken"
    assert names(snippets) == ["anchor"]


def test_purge_removes_what_was_deleted_a_day_ago(presets, snippets, db, clock):
    kept, old, recent = (snippet(snippets, name) for name in ("A", "B", "C"))
    old_preset = preset(presets)
    snippets.delete(old.id)
    presets.delete(old_preset.id)
    clock.advance(hours=2)
    snippets.delete(recent.id)
    assert purge_deleted(db, clock() + timedelta(hours=21)) == 0
    assert purge_deleted(db, clock() + timedelta(hours=23)) == 2
    assert refused(snippets.restore, old.id).reason == "gone"
    assert refused(presets.restore, old_preset.id).reason == "gone"
    snippets.restore(recent.id)
    assert names(snippets) == ["A", "C"]
    assert snippet(snippets, "D").id > recent.id > kept.id  # no id is used twice


# --- order and projects -----------------------------------------------------------------


def test_new_entries_come_last_and_sorting_swaps_the_given_ones(snippets):
    ids = {name: snippet(snippets, name, project).id for name, project in
           (("A", ""), ("X", "Other"), ("B", "Film"), ("C", ""))}
    assert names(snippets) == ["A", "B", "C"]
    snippets.sort("", [ids["C"], ids["A"], ids["B"]])
    assert names(snippets) == ["C", "A", "B"]
    assert names(snippets, "Other") == ["C", "X", "A"]  # X keeps its place between the first and the third
    assert snippets.get(ids["C"]).version == 1


def test_sorting_skips_ids_that_are_not_in_the_list(presets):
    first, second = preset(presets, "A"), preset(presets, "B")
    clip = preset(presets, "Clip", kind="video")
    deleted = preset(presets, "Deleted")
    presets.delete(deleted.id)
    presets.sort("image", [second.id, 999, clip.id, deleted.id, second.id, first.id, 10**30])
    assert names(presets, kind="image") == ["B", "A"]
    presets.restore(deleted.id)
    assert names(presets, kind="image") == ["B", "A", "Deleted"] and names(presets, kind="video") == ["Clip"]


def test_an_entry_is_stored_before_or_after_a_rename(snippets, monkeypatch):
    """Else the rename could come after the names of the projects are read, and miss the entry."""
    held, real = [], presets_module.list_projects

    def watched(settings):
        held.append(project_use._running)
        return real(settings)

    monkeypatch.setattr(presets_module, "list_projects", watched)
    entry = snippet(snippets, project="Film")
    snippets.update(entry.id, 1, {"project": "Other"})
    assert held == [1, 1]


def test_a_former_name_stands_for_the_project_of_today(settings, db, snippets):
    rename_project(settings, db, "Film", "Kino")
    entry = snippet(snippets, project="Film")
    assert entry.project == "Kino"
    assert refused(snippets.create, "", {"name": "anchor", "project": "Film", "text": "Ink."}).reason == "name_taken"
    assert snippets.update(entry.id, 1, {"project": "Film", "text": "Ink."}).project == "Kino"


def test_entries_of_a_removed_project_are_listed_everywhere(presets, settings):
    entry = preset(presets, "Lost", project="Other")
    assert not entry.orphan and names(presets, kind="image") == []
    shutil.rmtree(settings.base_dir / "Other")
    assert [(item.name, item.project, item.orphan) for item in presets.listed("Film", "image")] == [
        ("Lost", "Other", True)]
    assert presets.get(entry.id).orphan
    assert refused(preset, presets, "lost").reason == "name_taken"
    assert presets.update(entry.id, 1, {"before": "Ink."}).orphan  # everything else stays editable
    assert not presets.update(entry.id, 2, {"project": "Film"}).orphan


def test_a_name_shared_through_a_removed_project_blocks_nothing_else(snippets, settings):
    kept, lost = snippet(snippets, "Anchor", "Film"), snippet(snippets, "Anchor", "Other")
    shutil.rmtree(settings.base_dir / "Other")
    assert names(snippets) == ["Anchor", "Anchor"]
    assert snippets.update(kept.id, 1, {"text": "Ink."}).text == "Ink."
    assert refused(snippets.update, lost.id, 1, {"project": "Film"}).reason == "name_taken"
    assert snippets.update(lost.id, 1, {"project": "Film", "name": "Anchor 2"}).project == "Film"


def test_two_requests_at_once_do_not_share_name_or_place(snippets):
    errors = []

    def add(name):
        try:
            snippet(snippets, name)
        except EntryError as exc:
            errors.append(exc.reason)

    threads = [threading.Thread(target=add, args=(name,)) for name in ("Same", "Same", "A", "B", "C", "D")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == ["name_taken"] and len(names(snippets)) == 5
    with snippets.db.connect() as conn:
        assert conn.execute("SELECT COUNT(DISTINCT position) FROM snippets").fetchone()[0] == 5
