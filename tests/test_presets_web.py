"""Presets and snippets over HTTP: JSON routes, the chip rows with the values of a preset, the data of the page."""

import json
import re
import shutil

import pytest

from visuai_atelier.i18n import Translator
from visuai_atelier.projects import create_project
from visuai_atelier.reference_roles import remember_roles
from visuai_atelier.service_choice import set_active

from .test_generate_web import checked
from .test_presets import GPT, SEEDANCE, gone_model
from .test_services_web import both, choose  # noqa: F401

PRESETS, SNIPPETS = "/projects/Film/presets", "/projects/Film/snippets"
NANO = {"model": "nano-banana-3", "channel": "", "aspect": "16:9", "tier": "Full HD", "count": "1",
        "thinking_level": "medium"}


@pytest.fixture
def web(both):  # noqa: F811
    create_project(both.settings, "Other")
    return both.client


def post(web, url, status=200, **body) -> dict:
    response = web.post(url, json=body)
    assert response.status_code == status, response.text
    return response.json()


def add_preset(web, name="Style", kind="image", **fields) -> dict:
    values = GPT if kind == "image" else SEEDANCE
    return post(web, PRESETS, 201, **{"kind": kind, "name": name, "project": "", "values": values} | fields)["entry"]


def add_snippet(web, name="Anchor", **fields) -> dict:
    body = {"kind": "image", "name": name, "project": "", "text": "Film still."} | fields
    return post(web, SNIPPETS, 201, **body)["entry"]


def names(answer: dict) -> list[str]:
    return [entry["name"] for entry in answer["entries"]]


def fields_of(web, entry: dict, status=200, **query) -> dict:
    response = web.get(f"{PRESETS}/{entry['id']}/fields", params=query)
    assert response.status_code == status, response.text
    return response.json()


def hidden(rows: str, name: str) -> str:
    found = re.findall(rf'<input type="hidden" name="{name}" value="([^"]*)"', rows)
    assert len(found) == 1, f"{len(found)} hidden fields {name}"
    return found[0]


# --- list, create, change ---------------------------------------------------------------


def test_create_list_and_change_a_preset(web):
    entry = add_preset(web, before="Film still.", after="No text.")
    assert entry == {
        "id": entry["id"], "version": 1, "name": "Style", "project": "", "orphan": False, "service": "",
        "services": ["reapi", "kie", "beatapi"], "before": "Film still.", "after": "No text.", "values": GPT | {"channel": ""},
        "gone": "", "summary": "GPT Image 2.6 Sunburst · 16:9 · Full HD · Quality max · Complexity high",
        "labels": {"model": ["Model", "GPT Image 2.6 Sunburst"], "channel": ["Channel", "standard"],
                   "aspect": ["Aspect ratio", "16:9"], "tier": ["Size", "Full HD"], "count": ["Images", "1"],
                   "quality": ["Quality", "max"], "complexity": ["Complexity", "high"],
                   "service": ["Service", "As in Settings"]},
    }
    assert web.get(PRESETS, params={"kind": "image"}).json() == {"entries": [entry]}
    assert web.get(PRESETS, params={"kind": "video"}).json() == {"entries": []}
    changed = post(web, f"{PRESETS}/{entry['id']}", kind="image", version=1, name="Look", project="Film",
                   service="reapi", before="", after="No logo.", values=GPT | {"count": "3", "channel": "official"})
    assert changed["entries"] == [changed["entry"]] and changed["entry"]["version"] == 2
    assert changed["entry"]["summary"] == (
        "GPT Image 2.6 Sunburst · reAPI · official · 16:9 · Full HD · 3 images · Quality max · Complexity high")
    assert changed["entry"]["labels"]["channel"] == ["Channel", "official"]
    assert changed["entry"]["labels"]["service"] == ["Service", "reAPI"]


def test_a_video_preset_names_input_and_length(web):
    web.post("/language", data={"lang": "de"})
    entry = add_preset(web, kind="video")
    assert entry["summary"] == "Seedance 2.5 · 16:9 · 720p · Referenzen · 8 s · Ton off"
    assert entry["labels"]["duration"] == ["Länge", "8 s"] and entry["labels"]["tier"] == ["Auflösung", "720p"]
    assert entry["labels"]["inputs"] == ["Eingabe", "Referenzen"]
    web.post("/language", data={"lang": "tr"})
    [entry] = web.get(PRESETS, params={"kind": "video"}).json()["entries"]
    assert " · 8 sn · " in entry["summary"] and entry["labels"]["duration"] == ["Süre", "8 sn"]


def test_the_first_channel_shows_its_name_at_the_service(web, both):  # noqa: F811
    entry = add_preset(web, kind="video")
    assert entry["labels"]["channel"][1] == "pr" and entry["values"]["channel"] == ""
    choose(both, seedance="beatapi")
    listed = web.get(PRESETS, params={"kind": "video"}).json()["entries"]
    assert listed[0]["labels"]["channel"][1] == "standard"
    assert add_preset(web, "Fixed", "video", service="reapi")["labels"]["channel"][1] == "pr"


def test_create_and_change_a_snippet(web):
    entry = add_snippet(web, project="Film")
    assert entry == {"id": entry["id"], "version": 1, "name": "Anchor", "project": "Film", "orphan": False,
                     "text": "Film still."}
    changed = post(web, f"{SNIPPETS}/{entry['id']}", version=None, name="Anchor", project="", text="Ink.")
    assert changed["entry"]["text"] == "Ink." and changed["entries"] == [changed["entry"]]
    for kind in ("image", "video", ""):  # one list for both pages
        assert web.get(SNIPPETS, params={"kind": kind}).json() == {"entries": [changed["entry"]]}


def test_delete_and_restore(web):
    first, second = add_preset(web, "A", "video"), add_preset(web, "B", "video")
    deleted = post(web, f"{PRESETS}/{first['id']}/delete")
    assert deleted == {"entry": first, "entries": [second]}
    assert post(web, f"{PRESETS}/{first['id']}/restore") == {"entry": first, "entries": [first, second]}


def test_order(web):
    ids = [add_preset(web, name)["id"] for name in ("A", "B", "C")]
    assert names(post(web, f"{PRESETS}/order", kind="image", ids=ids[::-1])) == ["C", "B", "A"]
    snippet_ids = [add_snippet(web, name)["id"] for name in ("A", "B")]
    assert names(post(web, f"{SNIPPETS}/order", ids=snippet_ids[::-1])) == ["B", "A"]


def test_entries_of_other_projects_stay_out_until_these_are_gone(web, both):  # noqa: F811
    add_preset(web, "Here", project="Film")
    add_preset(web, "There", project="Other")
    assert names(web.get(PRESETS).json()) == ["Here"]
    shutil.rmtree(both.settings.base_dir / "Other")
    listed = web.get(PRESETS).json()["entries"]
    assert [(entry["name"], entry["orphan"]) for entry in listed] == [("Here", False), ("There", True)]


# --- refusals ---------------------------------------------------------------------------


def test_refusals_name_the_reason_and_bring_the_list(web):
    entry = add_preset(web)
    url = f"{PRESETS}/{entry['id']}"
    long = "The" + " x" * 2000
    for target, body, status, reason, text in (
        (PRESETS, {"name": " "}, 400, "name", "Enter a name of at most 60 characters."),
        (PRESETS, {"name": "N", "after": long}, 400, "text", "A text may have at most 4000 characters."),
        (PRESETS, {"name": "N", "values": {"model": "gone"}}, 400, "model", "Unknown model or channel."),
        (PRESETS, {"name": "style"}, 409, "name_taken", "“Style” already exists."),
        (url, {"version": 7}, 409, "changed", "This entry was changed in another tab."),
        (f"{PRESETS}/999", {"version": 1}, 404, "gone", "This entry was deleted in another tab."),
    ):
        answer = post(web, target, status, **{"kind": "image", "values": GPT} | body)
        assert answer == {"error": text, "reason": reason, "entries": [entry]}


@pytest.mark.parametrize("body", [
    b"", b"{", b"[]", b"null", b'"x"', b"\xff", b"[" * 200_000, b'{"kind": "image", "name": "\\ud83d"}',
    b'{"kind": "image", "name": "New", "colour": "red"}', b'{"kind": "sound", "name": "New"}', b'{"name": "New"}',
    b'{"kind": ["image"], "name": "New"}', b'{"kind": "image", "name": NaN}', b'{"kind": "image", "name": {"a": 1}}',
])
def test_a_broken_body_is_refused(web, body):
    entry = add_preset(web)
    for url in (PRESETS, f"{PRESETS}/{entry['id']}", f"{PRESETS}/order"):
        response = web.post(url, content=body, headers={"content-type": "application/json"})
        assert (response.status_code, response.json()["reason"]) == (400, "form"), url
        assert response.json()["entries"] == [entry]


@pytest.mark.parametrize("body", [{"version": "1"}, {"version": True}, {"version": 1.0}, {}, {"version": 1, "ids": []}])
def test_a_change_needs_a_version(web, body):
    entry = add_preset(web)
    assert post(web, f"{PRESETS}/{entry['id']}", 400, **body)["reason"] == "form"


@pytest.mark.parametrize("ids", [None, 5, "12", ["1"], [1.5], [True], [[1]]])
def test_the_order_needs_numbers(web, ids):
    assert post(web, f"{PRESETS}/order", 400, kind="image", ids=ids)["reason"] == "form"


def test_huge_numbers_find_nothing(web):
    entry = add_preset(web)
    assert names(post(web, f"{PRESETS}/order", kind="image", ids=[10**40, entry["id"]])) == ["Style"]
    assert post(web, f"{PRESETS}/{entry['id']}", 409, version=10**40)["reason"] == "changed"
    for wrong in ("9" * 40, "0", "-1", "abc"):
        assert post(web, f"{PRESETS}/{wrong}", 404, version=1)["reason"] == "gone"
        assert web.get(f"{PRESETS}/{wrong}/fields").status_code == 404


def test_an_id_of_another_list_is_not_found(web):
    add_snippet(web, "First")
    snippet = add_snippet(web, "Second")
    image, clip = add_preset(web), add_preset(web, kind="video")
    snippet_url, clip_url = f"{SNIPPETS}/{snippet['id'] + 1}", f"{PRESETS}/{clip['id']}"
    for action in ("", "/delete", "/restore"):
        assert post(web, snippet_url + action, 404, version=1)["entries"][-1] == snippet
        answer = post(web, clip_url + action, 404, kind="image", version=1)
        assert (answer["reason"], answer["entries"]) == ("gone", [image])
    assert web.get(PRESETS, params={"kind": "video"}).json()["entries"] == [clip]


def test_a_deleted_entry_answers_with_its_list(web, both):  # noqa: F811
    clip, kept = add_preset(web, "A", "video"), add_preset(web, "B", "video")
    post(web, f"{PRESETS}/{clip['id']}/delete")
    for action in ("", "/delete"):
        answer = post(web, f"{PRESETS}/{clip['id']}{action}", 404, version=1)
        assert (answer["reason"], answer["entries"]) == ("gone", [kept])
    assert fields_of(web, clip, 404)["entries"] == [kept]
    with both.db.connect() as conn:  # a day later the row is gone, and only the page knows the list
        conn.execute("DELETE FROM presets WHERE id = ?", (clip["id"],))
    assert post(web, f"{PRESETS}/{clip['id']}/delete", 404, kind="video")["entries"] == [kept]
    assert fields_of(web, clip, 404, kind="video")["entries"] == [kept]


def test_an_old_tab_goes_on_after_the_project_was_renamed(web):
    entry = add_preset(web, project="Film")
    web.post("/projects/Film/rename", data={"new_name": "Kino"})
    changed = post(web, f"{PRESETS}/{entry['id']}", version=1, project="Film", before="Ink.")
    assert (changed["entry"]["project"], changed["entry"]["before"]) == ("Kino", "Ink.")
    assert add_snippet(web, project="Film")["project"] == "Kino"


def test_an_unknown_project_is_not_found(web):
    assert web.get("/projects/Nowhere/presets").status_code == 404
    assert web.post("/projects/Nowhere/snippets", json={"name": "A", "text": "B"}).status_code == 404


def test_a_request_without_a_session_is_refused(anon, settings):
    create_project(settings, "Film")
    headers = {"Accept": "application/json"}
    for url in (PRESETS, f"{SNIPPETS}/order", f"{PRESETS}/1", f"{PRESETS}/1/delete", f"{SNIPPETS}/1/restore"):
        assert anon.post(url, json={"kind": "image"}, headers=headers).status_code == 401
    for url in (PRESETS, SNIPPETS, f"{PRESETS}/1/fields"):
        assert anon.get(url, headers=headers).status_code == 401


def test_a_request_of_another_site_is_refused(web):
    response = web.post(SNIPPETS, json={"name": "A", "text": "B"}, headers={"Origin": "https://evil.example"})
    assert response.status_code == 403 and web.get(SNIPPETS).json() == {"entries": []}


# --- the rows with the values of a preset -----------------------------------------------


def test_the_rows_show_the_values_of_the_preset(web):
    entry = add_preset(web, values=NANO | {"aspect": "1:1", "tier": "2K", "count": "2"})
    answer = fields_of(web, entry, images="3")
    rows = answer["rows"]
    assert answer["entry"] == entry and answer["replaced"] == [] and answer["service"] is None
    assert rows.lstrip().startswith('<div id="model-row"') and 'id="output-row" hx-swap-oob="true"' in rows
    shown = {name: checked(rows, name) for name in ("provider", "model", "aspect", "tier", "count", "thinking_level")}
    assert shown == {"provider": "google", "model": "nano-banana-3", "aspect": "1:1", "tier": "2K", "count": "2",
                     "thinking_level": "medium"}
    assert checked(rows, "channel") == "standard"


def test_a_missing_setting_gets_the_default_of_the_model(web):
    values = {key: value for key, value in GPT.items() if key not in ("quality", "count")}
    answer = fields_of(web, add_preset(web, values=values), quality="low", count="3")
    assert (checked(answer["rows"], "quality"), checked(answer["rows"], "count")) == ("max", "1")
    assert answer["replaced"] == []


def test_a_clip_gets_a_length_that_fits_its_images(web):
    values = {"model": "veo-3.1:lite", "aspect": "9:16", "tier": "4K", "inputs": "references", "duration": "5"}
    answer = fields_of(web, add_preset(web, kind="video", values=values), images="2")
    assert 'name="duration" class="mono" value="8"' in answer["rows"] and answer["replaced"] == []
    assert checked(answer["rows"], "aspect") == "9:16"


def test_values_that_are_not_offered_are_named(web):
    image = add_preset(web, values=GPT | {"aspect": "21:9", "tier": "9K", "count": "40", "quality": "best"})
    assert fields_of(web, image)["replaced"] == [
        {"key": "tier", "label": "Size", "wanted": "9K", "set": "Full HD"},
        {"key": "count", "label": "Images", "wanted": "40", "set": "10"},
        {"key": "quality", "label": "Quality", "wanted": "best", "set": "max"}]
    clip = add_preset(web, kind="video", values={"model": "kling-4.5-preview", "inputs": "references",
                                                 "tier": "4K", "duration": "99"})
    assert fields_of(web, clip)["replaced"] == [
        {"key": "inputs", "label": "Input", "wanted": "References", "set": "Frames"},
        {"key": "tier", "label": "Resolution", "wanted": "4K", "set": "480p"}]


def test_a_resolution_that_the_chosen_images_do_not_allow_is_named(web):
    grok = {"model": "grok-imagine-video-1.5", "aspect": "3:2", "tier": "1080p", "inputs": "frames", "duration": "5"}
    clip = add_preset(web, kind="video", values=grok, service="kie")
    assert fields_of(web, clip, images="1")["replaced"] == []
    assert fields_of(web, clip, images="2")["replaced"] == [
        {"key": "tier", "label": "Resolution", "wanted": "1080p", "set": "720p"}]
    at_reapi = add_preset(web, "reAPI", kind="video", values=grok | {"tier": "480p", "duration": "6"}, service="reapi")
    assert fields_of(web, at_reapi, images="1")["replaced"] == []  # its clips have the shape of the start frame


def test_a_setting_that_the_service_does_not_have_is_not_reported(web, both):  # noqa: F811
    entry = add_preset(web, values=NANO | {"channel": "official"})
    choose(both, "kie")
    answer = fields_of(web, entry)
    assert checked(answer["rows"], "service") == "kie" and answer["service"] is None
    assert answer["replaced"] == [{"key": "channel", "label": "Channel", "wanted": "official", "set": "standard"}]


def test_a_fixed_service_wins_over_settings_and_hand(web, both):  # noqa: F811
    entry = add_preset(web, values=NANO, service="kie")
    answer = fields_of(web, entry, service="reapi", service_for="nano-banana", service_from="hand")
    rows = answer["rows"]
    assert checked(rows, "service") == "kie" and answer["service"] is None
    assert (hidden(rows, "fixed_service"), hidden(rows, "service_for"), hidden(rows, "service_from")) == (
        "nano-banana:kie", "", "")


def test_a_fixed_service_that_takes_no_jobs_is_named(web, both):  # noqa: F811
    entry = add_preset(web, values=NANO | {"channel": "official"}, service="reapi")
    set_active(both.db, "reapi", False)
    answer = fields_of(web, entry)
    assert checked(answer["rows"], "service") == "kie"
    assert answer["service"] == {"fixed": "reAPI", "used": "kie.ai"}
    assert hidden(answer["rows"], "fixed_service") == "nano-banana:reapi"
    set_active(both.db, "kie", False)  # nobody takes the job: the fixed one stays in the form
    assert fields_of(web, entry)["service"] is None


def test_as_in_settings_keeps_only_a_service_chosen_by_hand(web):
    entry = add_preset(web, values=NANO)
    by_hand = {"service": "kie", "service_for": "nano-banana", "service_from": "hand"}
    rows = fields_of(web, entry, **by_hand)["rows"]
    assert (checked(rows, "service"), hidden(rows, "service_for"), hidden(rows, "service_from")) == (
        "kie", "nano-banana", "hand")
    for other in ({"service_from": "job"}, {"service_from": ""}, {"service_for": "gpt-image"}):
        rows = fields_of(web, entry, **by_hand | other)["rows"]
        assert (checked(rows, "service"), hidden(rows, "service_for"), hidden(rows, "fixed_service")) == (
            "reapi", "", "")


def test_a_model_that_is_gone_sets_nothing(web, both):  # noqa: F811
    entry = add_preset(web, service="reapi")
    gone_model(both.db, entry["id"])
    listed = web.get(PRESETS).json()["entries"]
    assert (listed[0]["gone"], listed[0]["services"]) == ("gone is no longer offered.", [])
    assert listed[0]["summary"] == "gone · reAPI · 16:9 · Full HD · Quality max · Complexity high"
    assert fields_of(web, entry, 409) == {"error": listed[0]["gone"], "reason": "model", "entries": listed}
    renamed = post(web, f"{PRESETS}/{entry['id']}", version=1, name="Old look", values=listed[0]["values"])
    assert names(renamed) == ["Old look"]
    assert post(web, f"{PRESETS}/{entry['id']}/delete")["entries"] == []


# --- the page ---------------------------------------------------------------------------


def page_data(page: str) -> dict:
    """The JSON that the page hands to its scripts."""
    start = page.index('id="entry-data">') + len('id="entry-data">')
    return json.loads(page[start:page.index("</script>", start)])


def test_the_page_starts_with_its_entries_and_roles(web, both):  # noqa: F811
    image, clip = add_preset(web, "</script><b>{count}"), add_preset(web, kind="video")
    snippet = add_snippet(web, text='"</script><!-- & {name}')
    add_preset(web, "There", project="Other")
    remember_roles(both.db, "Film", {"References/a.png": "</script>red boat"}, ())
    remember_roles(both.db, "Other", {"References/b.png": "house"}, ())
    for mode, presets in (("image", [image]), ("video", [clip])):
        page = web.get("/projects/Film/generate", params={"mode": mode}).text
        assert page_data(page) == {"presets": presets, "snippets": [snippet],
                                   "roles": {"References/a.png": "</script>red boat"}}
        assert "<b>{count}" not in page and "</script>red" not in page


def test_a_refused_job_brings_the_entries_too(web):
    entry = add_preset(web)
    response = web.post("/projects/Film/generate", data={"kind": "image", "prompt": ""})
    assert response.status_code == 400 and page_data(response.text)["presets"] == [entry]


@pytest.mark.parametrize("lang", ["en", "de", "tr"])
def test_every_label_has_a_text(web, lang):
    web.post("/language", data={"lang": lang})
    catalog = Translator().catalogs[lang]
    entries = [add_preset(web), add_preset(web, "Nano", values=NANO), add_preset(web, kind="video")]
    labels = [text for entry in entries for pair in entry["labels"].values() for text in pair]
    assert not [text for text in labels if not text or text.startswith(("generate.", "preset."))]
    assert entries[0]["labels"]["service"] == [catalog["generate.service"], catalog["preset.service_settings"]]
