"""Extending a clip: from the large view over the form to the job."""

import re

import pytest

from visuai_atelier.models import get_adapter
from visuai_atelier.models.video import EXTEND
from visuai_atelier.service_choice import set_active

from .conftest import make_clip
from .test_generate_web import checked, radio_values
from .test_services_web import both, three  # noqa: F401
from .test_video_web import clip_file, form, put_clip, run, web  # noqa: F401

CLIP = "Shots/S01.mp4"
LEAD = "Continue from the last frame of @Video1."
MUSE = {"provider": "meta", "model": "muse-video-2", "inputs": EXTEND, "tier": "720p", "duration": "4",
        "references": [CLIP]}


@pytest.fixture
def film(web, clip_file):  # noqa: F811
    put_clip(web, clip_file)
    return web


def fields(client, **values) -> str:
    return client.get("/projects/Film/model-fields", params=form(**values)).text


def chosen_tiles(page: str) -> list[str]:
    row = page.split('id="selected-references"')[1].split("<template")[0]
    return re.findall(r'class="ref-tile"[^>]*data-path="([^"]*)"', row)


# --- job ----------------------------------------------------------------------------------


def test_a_clip_is_extended(film):
    job = run(film, **MUSE, roles=["a role of before"])
    assert (job["status"], job["aspect"], job["tier"], job["duration"]) == ("completed", "16:9", "720p", 4)
    (payload,) = film.reapi.submits
    source = payload.pop("previous_video")
    assert re.fullmatch(r"https://atelier\.example\.com/webtemp/[\w-]{43}/ref-01\.mp4", source)
    assert payload == {"model": "muse-video-2", "prompt": f"{LEAD}\n\nWaves roll in", "duration": 4,
                       "resolution": "720p", "aspect_ratio": "16:9", "generation_type": "extend"}
    assert (job["prompt"], job["typed_prompt"]) == (payload["prompt"], "Waves roll in")
    assert not any(film.app.state.settings.webtemp_dir.iterdir())
    page = film.client.get(f"/jobs/{job['id']}").text
    assert "<h3>Extend clip</h3>" in page and f'/thumbs/Film/{CLIP}"' in page


@pytest.mark.parametrize("size,aspect", [((180, 320), "9:16"), ((240, 240), "1:1"), ((426, 180), "21:9")])
def test_the_new_clip_has_the_shape_of_the_old_one(film, size, aspect):
    make_clip(film.project / CLIP, size=size, frames=2)
    assert run(film, **MUSE)["aspect"] == film.reapi.submits[0]["aspect_ratio"] == aspect


def test_the_same_form_twice_is_one_job(film):
    assert run(film, **MUSE)["id"] == run(film, **MUSE)["id"] and len(film.reapi.submits) == 1


@pytest.mark.parametrize("changes,text", [
    ({"references": []}, "Choose the clip to extend in its large view."),
    ({"references": ["References/a.png"]}, "Reference not found: References/a.png"),
    ({"references": ["Shots/S02.mp4"]}, "Reference not found: Shots/S02.mp4"),
    ({"references": ["Shots/broken.mp4"]}, "This file is no readable clip: Shots/broken.mp4"),
    ({"inputs": "frames"}, f"Reference not found: {CLIP}"),
    ({"provider": "bytedance", "model": "seedance-2.6"}, "This model does not extend clips."),
])
def test_refused_forms_send_nothing(film, changes, text):
    (film.project / "Shots" / "broken.mp4").write_bytes(b"<html>")
    response = film.client.post("/projects/Film/generate", data=form(**MUSE | changes))
    assert response.status_code == 400 and f"Not sent: {text}" in response.text and film.reapi.submits == []


def test_a_clip_too_large_for_the_service_is_refused(film, monkeypatch):
    size = (film.project / CLIP).stat().st_size
    monkeypatch.setattr(type(get_adapter("muse-video-2")), "max_clip_bytes", size)
    assert run(film, **MUSE)["status"] == "completed"
    monkeypatch.setattr(type(get_adapter("muse-video-2")), "max_clip_bytes", size - 1)
    response = film.client.post("/projects/Film/generate", data=form(**MUSE, client_token="tok-2"))
    assert response.status_code == 400 and "This clip is too large for reAPI" in response.text
    assert len(film.reapi.submits) == 1


def test_estimate(film):
    page = film.client.post("/projects/Film/estimate", data=form(**MUSE)).text
    assert "$0.162" in page
    model, sent = film.mcp.estimates[-1]
    assert model == "muse-video-2" and sent["generation_type"] == "extend" and "aspect_ratio" not in sent


# --- form ---------------------------------------------------------------------------------


def test_only_models_that_extend_are_offered(film):
    page = fields(film.client, inputs=EXTEND, images="1")
    assert radio_values(page, "provider") == ["meta"] and checked(page, "model") == "muse-video-2"
    assert '<input type="hidden" name="inputs" value="extend">' in page and 'data-chip="aspect"' not in page
    assert 'data-max-references="1"' in page and 'data-extend="true"' in page and f'data-lead="{LEAD}"' in page


def test_without_a_clip_the_form_has_all_models(film):
    page = fields(film.client, inputs=EXTEND)
    assert len(radio_values(page, "provider")) > 1 and checked(page, "model") == "kling-4.5-preview"
    assert checked(page, "inputs") != EXTEND and 'value="extend"' not in page and 'data-extend="false"' in page
    page = fields(film.client, provider="meta", model="muse-video-2", tier="720p", images="1")
    assert radio_values(page, "inputs") == ["frames", "references"] and 'data-lead=""' in page


def test_every_service_of_muse_extends(three):  # noqa: F811
    for service in ("reapi", "kie", "beatapi"):
        page = fields(three.client, **MUSE | {"references": ""}, images="1", service=service, service_for="muse-video")
        assert checked(page, "service") == service and 'value="extend"' in page


def test_a_preset_leaves_the_clip_in_place(film):
    answer = film.client.post("/projects/Film/presets", json={
        "kind": "video", "name": "Draft", "project": "", "before": "", "after": "", "service": "",
        "values": {"model": "kling-4.5-preview", "inputs": "frames", "tier": "480p", "duration": "5"}})
    entry = answer.json()["entry"]["id"]
    rows = film.client.get(f"/projects/Film/presets/{entry}/fields", params={"images": "1", "inputs": EXTEND}).json()
    assert 'value="extend"' in rows["rows"] and checked(rows["rows"], "model") == "muse-video-2"


def test_repeat_an_extension(film):
    job = run(film, **MUSE)
    page = film.client.get(f"/projects/Film/generate?from={job['id']}").text
    assert chosen_tiles(page) == [CLIP] and 'name="inputs" value="extend"' in page
    assert ">\nWaves roll in</textarea>" in page
    (film.project / CLIP).unlink()
    page = film.client.get(f"/projects/Film/generate?from={job['id']}").text
    assert f"Left out, no longer in the project: {CLIP}" in page and chosen_tiles(page) == []
    assert 'name="inputs" value="extend"' not in page


def test_the_next_visit_does_not_extend(film):
    run(film, **MUSE)
    page = film.client.get("/projects/Film/generate?mode=video").text
    assert checked(page, "model") == "muse-video-2" and 'value="extend"' not in page


# --- large view ------------------------------------------------------------------------------


def test_the_large_view_of_a_clip_leads_to_the_form(film):
    link = f'href="/projects/Film/generate?mode=video&amp;extend={CLIP}"'

    def panel(path: str) -> str:
        return film.client.get("/projects/Film/details", params={"path": path}).text

    assert link in panel(CLIP) and "extend=" not in panel("References/a.png")
    set_active(film.app.state.db, "reapi", False)
    assert "extend=" not in panel(CLIP)
