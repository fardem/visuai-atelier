"""Video jobs from the form to the project, clips in every list, and saving frames."""

import io
import json
import re
import shutil
from types import SimpleNamespace

import pytest
from PIL import Image

from visuai_atelier.inbox import get_result
from visuai_atelier.jobs import MAX_VIDEO_BYTES, MAX_VIDEO_POLL_SECONDS, JobRequest
from visuai_atelier.main import create_app
from visuai_atelier.projects import InvalidName, create_project
from visuai_atelier.reference_roles import remember_roles, roles_of
from visuai_atelier.service_choice import set_active
from visuai_atelier.services import TaskState
from visuai_atelier.web.deps import frame_rate
from visuai_atelier.web.generate_video import VIDEO_DEFAULTS

from .conftest import make_clip, make_settings, save_key, signed_in
from .test_generate_web import FakeMcp, checked, png_bytes, radio_values, wait_final
from .test_jobs import CDN
from .test_services_web import both, three  # noqa: F401


class VideoClient:
    def __init__(self, clip):
        self.clip = clip
        self.submits: list[dict] = []
        self.downloads: list[int] = []
        self.states = [TaskState("completed", [f"{CDN}/0.mp4"], 162)]

    def submit_video(self, payload):
        self.submits.append(payload)
        return f"task_{len(self.submits)}"

    def get_task(self, task_id):
        return self.states.pop(0) if len(self.states) > 1 else self.states[0]

    def download(self, url, dest, max_bytes=0):
        self.downloads.append(max_bytes)
        shutil.copyfile(self.clip, dest)
        return dest


@pytest.fixture(scope="session")
def clip_file(tmp_path_factory):
    return make_clip(tmp_path_factory.mktemp("clips") / "clip.mp4", frames=6)


@pytest.fixture(scope="session")
def large_clip(tmp_path_factory):
    return make_clip(tmp_path_factory.mktemp("clips") / "large.mp4", size=(1920, 1080), frames=6)


@pytest.fixture
def web(tmp_path, clock, clip_file):
    settings = make_settings(tmp_path)
    save_key(settings, "reapi", "sk-test")
    project = create_project(settings, "Film")
    for name in ("a.png", "b.png"):
        (project / "References" / name).write_bytes(png_bytes())
    reapi, mcp = VideoClient(clip_file), FakeMcp(credits=162)
    app = create_app(settings, clock, connections={"reapi": (reapi, mcp)})
    with signed_in(app) as client:
        client.post("/projects/Film/select")
        yield SimpleNamespace(client=client, app=app, project=project, reapi=reapi, mcp=mcp)


def form(**overrides) -> dict:
    return {"client_token": "tok-1", "kind": "video", "provider": "kuaishou", "model": "kling-4.5-preview",
            "service": "reapi", "channel": "standard", "inputs": "frames", "aspect": "16:9", "tier": "480p",
            "duration": "3", "prompt": "Waves roll in", "estimated_cost": "162000"} | overrides


GROK = form(provider="xai", model="grok-imagine-video-1.5", service="kie", service_for="grok")


def rules_of(page: str) -> dict:
    return json.loads(re.search(r'data-rules="([^"]*)"', page)[1].replace("&#34;", '"'))


def run(web, **overrides) -> dict:
    response = web.client.post("/projects/Film/generate", data=form(**overrides), follow_redirects=False)
    assert response.status_code == 303, response.text
    return wait_final(web.app, response.headers["location"].rsplit("/", 1)[-1])


def put_clip(web, source, folder="Shots", name="S01.mp4"):
    (web.project / folder).mkdir(exist_ok=True)
    return shutil.copyfile(source, web.project / folder / name)


# --- form ---------------------------------------------------------------------------------


def test_mode_is_remembered(web):
    page = web.client.get("/projects/Film/generate?mode=video").text
    assert 'data-kind="video"' in page and 'id="hevc-note"' in page
    assert checked(page, "model") == "kling-4.5-preview" and checked(page, "tier") == "480p"
    assert re.search(r'name="duration"[^>]*value="5" min="3" max="45" step="1"', page)
    assert 'data-kind="video"' in web.client.get("/projects/Film/generate").text
    page = web.client.get("/projects/Film/generate?mode=image").text
    assert 'data-kind="image"' in page and "hevc-note" not in page and checked(page, "count") == "1"


def test_model_fields_correct_stale_values(web):
    page = web.client.get("/projects/Film/model-fields", params=form(
        provider="pixverse", model="pixverse-v6", inputs="references", tier="4K", duration="40")).text
    assert 'id="output-row" hx-swap-oob="true"' in page
    assert checked(page, "tier") == "360p" and 'value="15" min="1" max="15"' in page
    assert '<input type="hidden" name="inputs" value="frames">' in page
    assert rules_of(page) == {"lengths": [[1, 15, 1], [1, 15, 1], [5, 8, 3]], "aspect": [True, False], "hevc": [],
                              "blocked": [[], [], []]}


def test_input_kinds(web):
    page = web.client.get("/projects/Film/model-fields", params=form(
        provider="bytedance", model="seedance-2.6", inputs="references", tier="1080p")).text
    assert radio_values(page, "inputs") == ["frames", "references"]
    assert 'data-max-references="30"' in page and "@Image 1" in page and page.count("H.265") == 2
    frames = web.client.get("/projects/Film/model-fields", params=form(provider="bytedance", model="seedance-2.6")).text
    assert 'data-max-references="2"' in frames and 'data-frames="true"' in frames
    omni = web.client.get("/projects/Film/model-fields", params=form(
        provider="google", model="gemini-omni-1.2-flash", inputs="references")).text
    assert 'data-max-references="6"' in omni and "are called reference image 1, reference image 2" in omni


def test_gemini_omni_marks_upscaled_resolutions_at_reapi_only(three):  # noqa: F811
    def marked(service: str) -> list[str]:
        page = three.client.get("/projects/Film/model-fields", params=form(
            provider="google", model="gemini-omni-1.2-flash", service=service, service_for="gemini-omni")).text
        return re.findall(r'data-label="(\w+)"[^>]*>\w+ <span class="tier-note">upscaled</span>', page)

    assert marked("reapi") == ["1080p", "4K"]
    assert marked("kie") == marked("beatapi") == []


def test_references_are_named_as_the_model_knows_them(both):  # noqa: F811
    page = both.client.get("/projects/Film/model-fields", params=form(
        provider="vidu", model="vidu-q4", inputs="references")).text
    assert "are called reference image 1, reference image 2, …" in page and 'data-max-references="15"' in page
    page = both.client.get("/projects/Film/model-fields", params=GROK | {"inputs": "references"}).text
    assert 'data-refs-hint="In the prompt, the image is called @image1. The ratio is that of the reference."' in page
    assert "up to 1 reference<" in page and "@image2" not in page
    assert "@image1. The ratio" not in re.search(r'data-prompt-placeholder="([^"]*)"', page)[1]


def test_a_model_that_needs_an_image_says_so(both):  # noqa: F811
    vidu = form(provider="vidu", model="vidu-q4")
    page = both.client.get("/projects/Film/model-fields", params=vidu).text
    assert 'data-needed-text="This model needs a start frame."' in page
    assert 'data-refs-empty="Start frame: choose an image' in page
    page = both.client.get("/projects/Film/model-fields", params=vidu | {"inputs": "references"}).text
    assert 'data-needed-text="This model needs at least one reference."' in page
    for kind in ("image", "video"):
        assert 'data-needed-text=""' in both.client.get(f"/projects/Film/generate?mode={kind}").text


def test_the_ratio_is_offered_only_where_it_can_apply(both):  # noqa: F811
    vidu = form(provider="vidu", model="vidu-q4", aspect="9:16")
    frames = both.client.get("/projects/Film/model-fields", params=vidu).text
    assert 'id="aspect-panel"' not in frames and 'type="hidden" name="aspect" value="9:16"' in frames
    references = both.client.get("/projects/Film/model-fields", params=vidu | {"inputs": "references"}).text
    assert radio_values(references, "aspect") == ["16:9", "9:16", "1:1", "4:3", "3:4"]
    assert checked(references, "aspect") == "9:16"
    reapi = GROK | {"service": "reapi", "service_for": "grok", "aspect": "3:2", "tier": "1080p"}
    page = both.client.get("/projects/Film/model-fields", params=reapi).text
    assert 'id="aspect-panel"' not in page and 'type="hidden" name="aspect" value="3:2"' in page
    assert checked(page, "tier") == "480p" and rules_of(page)["aspect"] == [False, False]


def test_a_resolution_that_two_images_rule_out(both):  # noqa: F811
    def level(**query) -> tuple[str, bool]:
        page = both.client.get("/projects/Film/model-fields", params=GROK | {"tier": "1080p"} | query).text
        assert "1080p is only possible with a single image or none" in page
        return checked(page, "tier"), bool(re.search(r'name="tier" value="1080p"[^>]* disabled', page))

    assert level() == level(images="1") == level(images="1", inputs="references") == ("1080p", False)
    assert level(images="2") == ("720p", True)
    page = both.client.get("/projects/Film/model-fields", params=GROK).text
    assert rules_of(page)["blocked"] == [[], [], ["1080p"]]


def test_the_length_fits_the_chosen_images(both):  # noqa: F811
    page = both.client.get("/projects/Film/model-fields", params=GROK | {"duration": "1", "images": "2"}).text
    assert 'value="3" min="3" max="15" step="1"' in page


def test_estimate_without_the_image_that_a_model_needs(both):  # noqa: F811
    page = both.client.post("/projects/Film/estimate", data=form(provider="vidu", model="vidu-q4", service="kie")).text
    assert 'data-service-price="kie">≈ $0.030<' in page and 'data-service-price="reapi">≈ $0.010<' in page
    model, sent = both.accounts.kie.estimates[-1]
    assert model == "vidu-q4/image-to-video" and sent["input"]["image_url"].startswith("https://")


def test_estimate_with_a_resolution_that_the_images_do_not_allow(both):  # noqa: F811
    both.client.post("/projects/Film/estimate", data=GROK | {
        "tier": "1080p", "references": ["References/a.png", "References/b.png"]})
    assert both.accounts.kie.estimates[-1][1]["input"]["resolution"] == "720p"


def test_estimate(web):
    page = web.client.post("/projects/Film/estimate", data=form(references=["References/a.png"])).text
    assert "$0.162" in page and "×" not in page
    model, sent = web.mcp.estimates[-1]
    assert model == "kling-4-5-preview" and sent["duration"] == 3 and "aspect_ratio" not in sent


# --- job ----------------------------------------------------------------------------------


def test_job_from_form_to_inbox(web, clip_file):
    job = run(web, references=["References/a.png", "References/b.png"])
    assert (job["status"], job["kind"], job["duration"], job["tier"], job["aspect"]) == (
        "completed", "video", 3, "480p", "")
    (payload,) = web.reapi.submits
    assert payload["first_frame_image"].endswith("ref-01.png") and payload["last_frame_image"].endswith("ref-02.png")
    assert web.reapi.downloads == [MAX_VIDEO_BYTES]
    (result,) = job["results"]
    assert result["inbox_path"].endswith(".mp4") and (result["width"], result["height"]) == (320, 180)
    assert (web.project / result["inbox_path"]).read_bytes() == clip_file.read_bytes()
    assert not list((web.project / "_original").iterdir())  # one copy only
    meta = json.loads((web.project / result["meta_path"]).read_text("utf-8"))
    assert (meta["kind"], meta["codec"], meta["duration"], meta["cost_usd"]) == ("video", "h264", 3, 0.162)
    assert web.app.state.db.get_setting("ui.last_video")["duration"] == "3"
    assert web.app.state.db.get_setting("ui.last_generation") is None

    page = web.client.get(f"/jobs/{job['id']}").text
    assert "clip-mark" in page and ">Start<" in page and ">End<" in page and "3 s" in page
    assert "Video, 3 s" in web.client.get("/projects/Film/jobs").text


def test_a_clip_with_the_shape_of_its_image(web):
    job = run(web, provider="xai", model="grok-imagine-video-1.5", duration="6", references=["References/a.png"])
    assert (job["status"], job["aspect"], job["tier"]) == ("completed", "", "480p")
    (payload,) = web.reapi.submits
    assert payload.keys() == {"model", "prompt", "duration", "resolution", "image_urls"}
    assert web.app.state.db.get_setting("ui.last_video")["aspect"] == "16:9"  # for the next model
    page = web.client.get(f"/jobs/{job['id']}").text
    assert "480p" in page and "aspect-shape" not in page
    assert 'name="aspect" value="16:9"' in web.client.get(f"/projects/Film/generate?from={job['id']}").text


@pytest.mark.parametrize("inputs,text", [("frames", "This model needs a start frame."),
                                         ("references", "This model needs at least one reference.")])
def test_a_clip_without_the_image_it_needs_is_refused(web, inputs, text):
    response = web.client.post("/projects/Film/generate", data=form(
        provider="vidu", model="vidu-q4", tier="540p", inputs=inputs))
    assert response.status_code == 400 and f"Not sent: {text}" in response.text and web.reapi.submits == []


def test_same_form_twice_is_one_job(web):
    assert run(web)["id"] == run(web)["id"] and len(web.reapi.submits) == 1
    response = web.client.post("/projects/Film/generate", data=form(duration="4"))
    assert response.status_code == 409 and 'value="4" min="3"' in response.text


@pytest.mark.parametrize("changes", [
    {"duration": "46"}, {"duration": ""}, {"tier": "4K"}, {"inputs": "references", "references": "References/a.png"},
    {"references": "Shots/S01.mp4"}, {"model": "gpt-image-2"}])
def test_refused_forms_send_nothing(web, clip_file, changes):
    put_clip(web, clip_file)
    response = web.client.post("/projects/Film/generate", data=form(**changes))
    assert response.status_code == 400 and 'data-kind="video"' in response.text
    assert web.reapi.submits == []


def test_frames_send_the_typed_text(web):
    refs = ["References/a.png", "References/b.png"]
    remember_roles(web.app.state.db, "Film", {refs[1]: "the lake"}, [])
    job = run(web, references=refs, roles=["red boat", ""], roles_cleared=["", "1"], prompt_after="Duration: 3 s")
    assert web.reapi.submits[0]["prompt"] == job["prompt"] == "Waves roll in\n\nDuration: 3 s"
    assert job["roles"] == ["red boat", ""]  # back as soon as the images are references again
    assert roles_of(web.app.state.db, "Film") == {refs[1]: "the lake"}


def test_references_send_their_roles_in_the_spelling_of_the_model(web):
    refs = ["References/a.png", "References/b.png"]
    job = run(web, provider="pixverse", model="pixverse-v7", inputs="references", references=refs,
              roles=["the red boat", "the lake"], roles_cleared=["", ""])
    assert web.reapi.submits[0]["prompt"] == job["prompt"] == (
        "@Image1 is the red boat\n@Image2 is the lake\n\nWaves roll in")
    assert roles_of(web.app.state.db, "Film") == dict(zip(refs, ["the red boat", "the lake"], strict=True))
    assert set(web.app.state.db.get_setting("ui.last_video")) == set(VIDEO_DEFAULTS) | set(job["options"])


def test_refusal_keeps_a_length_by_hand(web):
    response = web.client.post("/projects/Film/generate", data=form(prompt=" ", length_by_hand="1"))
    assert response.status_code == 400
    assert '<input type="hidden" name="length_by_hand" value="1">' in response.text


def test_unreadable_download_fails_the_job(web, tmp_path):
    web.reapi.clip = tmp_path / "broken"
    web.reapi.clip.write_bytes(b"<html>")
    job = run(web)
    reason = json.loads(job["message_json"])["cause"]
    assert (job["status"], job["error_message"], reason["key"]) == ("failed", None, "error.upload_not_media")
    assert not list((web.project / "_original").iterdir()) and not list((web.project / "Inbox").iterdir())


def test_video_is_polled_longer(web):
    jobs = web.app.state.jobs
    assert jobs._max_poll_seconds("video") == MAX_VIDEO_POLL_SECONDS > jobs._max_poll_seconds("image")


def test_repeat_without_the_start_frame_leaves_out_the_end_frame(web):
    job = run(web, references=["References/a.png", "References/b.png"], roles=["left over", ""])
    (web.project / "References" / "a.png").unlink()
    page = web.client.get(f"/projects/Film/generate?from={job['id']}").text
    assert "Left out, no longer in the project: References/a.png<br>" in page  # frames have no roles
    assert "The end frame References/b.png is left out too, because it would become the start frame." in page
    assert 'data-path="References/b.png" ' not in page.split('id="selected-references"')[1].split("</form>")[0]
    (web.project / "References" / "a.png").write_bytes(png_bytes())
    (web.project / "References" / "b.png").unlink()
    page = web.client.get(f"/projects/Film/generate?from={job['id']}").text
    assert "Left out, no longer in the project: References/b.png</p>" in page
    assert 'data-path="References/a.png"' in page.split('id="selected-references"')[1].split("</form>")[0]


@pytest.mark.parametrize("kie_active", [True, False])
def test_1080p_is_offered_only_where_the_repeated_job_opens(both, clip_file, monkeypatch, kie_active):  # noqa: F811
    monkeypatch.setitem(both.app.state.jobs.clients, "kie", VideoClient(clip_file))
    (both.project / "References" / "a.png").write_bytes(png_bytes())
    job = run(both, **GROK | {"tier": "720p", "references": ["References/a.png"]})
    assert job["status"] == "completed", job["error"]
    set_active(both.app.state.db, "kie", kie_active)  # reAPI has Grok in 480p and 720p
    path = job["results"][0]["inbox_path"]
    page = both.client.get("/projects/Film/details", params={"path": path, "from": "job"}).text
    assert ("tier=1080p" in page) is kie_active


def test_repeat_and_repeat_in_1080p(web):
    job = run(web, references=["References/a.png"], duration="7")
    page = web.client.get(f"/projects/Film/generate?from={job['id']}").text
    assert 'data-kind="video"' in page and checked(page, "tier") == "480p" and 'name="duration" class="mono" value="7"' in page
    assert 'data-path="References/a.png"' in page
    page = web.client.get(f"/projects/Film/generate?from={job['id']}&tier=1080p").text
    assert checked(page, "tier") == "1080p"
    details = web.client.get("/projects/Film/details", params={"path": job["results"][0]["inbox_path"], "from": "job"}).text
    assert f"from={job['id']}&amp;tier=1080p" in details and "data-frame-save" in details


def test_a_seedance_job_of_kie_repeats_at_another_service(both):  # noqa: F811
    job_id = both.app.state.jobs.create_job(JobRequest(
        project="Film", family="seedance-2.6", variant="", channel="standard", prompt="Waves", references=[],
        aspect="16:9", tier="1080p", options={"inputs": "frames"}, kind="video", duration=5), "tok-1")
    with both.db.connect() as conn:
        conn.execute("UPDATE jobs SET service = 'kie', model_id = 'bytedance/seedance-2-6', status = 'completed'")
    page = both.client.get(f"/projects/Film/generate?from={job_id}").text
    assert [checked(page, name) for name in ("model", "tier", "service")] == ["seedance-2.6", "1080p", "reapi"]


# --- inbox and lists ------------------------------------------------------------------------


def test_clips_are_saved_to_shots(web):
    result = run(web)["results"][0]
    web.app.state.db.set_setting("ui.last_name.Film", "S01_v4.png")
    page = web.client.get("/projects/Film/inbox").text
    assert 'name="target" value="Shots"' in page and 'value="S01_v1"' in page and "480p · 3 s" in page
    assert 'data-extension="mp4"' in page and 'placeholder="name_v1"' in page
    saved = web.client.post(f"/results/{result['id']}/save", data={"target": "Shots", "filename": "S01_v1.png"},
                            follow_redirects=False)
    assert saved.status_code == 303
    assert get_result(web.app.state.db, result["id"])["saved_path"] == "Shots/S01_v1.mp4"


def test_discarded_clip_can_be_restored(web):
    result = run(web)["results"][0]
    web.client.post(f"/results/{result['id']}/discard")
    assert "clip-mark" in web.client.get("/projects/Film/trash").text
    undo = web.app.state.db.connect
    with undo() as conn:
        trash_id = conn.execute("SELECT id FROM trash").fetchone()["id"]
    web.client.post("/projects/Film/trash/restore", data={"ids": trash_id})
    assert (web.project / result["inbox_path"]).is_file()


def test_clips_in_gallery_library_and_project_card(web, clip_file):
    put_clip(web, clip_file)
    gallery = web.client.get("/projects/Film/gallery").text
    assert 'data-path="Shots/S01.mp4"' in gallery and gallery.count("clip-mark") == 1
    assert "S01.mp4" not in web.client.get("/projects/Film/library?view=refs").text
    assert "S01.mp4" not in web.client.get("/projects/Film/library?view=recent").text
    web.app.state.overview.forget("Film")
    assert "3 files" in web.client.get("/projects").text


def edge(response) -> int:
    with Image.open(io.BytesIO(response.content)) as img:
        return max(img.size)


def test_large_thumbnail_for_the_player(web):
    make_clip(web.project / "Shots" / "S02.mp4", size=(1920, 1080), frames=2)
    make_clip(web.project / "Shots" / "small.mp4", size=(640, 360), frames=2)
    url = "/thumbs/Film/Shots/S02.mp4"
    assert (edge(web.client.get(url)), edge(web.client.get(url, params={"size": "large"}))) == (384, 1280)
    assert edge(web.client.get("/thumbs/Film/Shots/small.mp4", params={"size": "large"})) == 640
    assert edge(web.client.get(url, params={"size": "huge"})) == 384


def test_file_and_thumbnail_routes(web, clip_file):
    put_clip(web, clip_file)
    part = web.client.get("/files/Film/Shots/S01.mp4", headers={"Range": "bytes=0-9"})
    assert (part.status_code, len(part.content), part.headers["content-type"]) == (206, 10, "video/mp4")
    assert web.client.get("/thumbs/Film/Shots/S01.mp4").headers["content-type"] == "image/webp"
    (web.project / "Shots" / "bad.mp4").write_bytes(b"x")
    assert web.client.get("/thumbs/Film/Shots/bad.mp4").status_code == 404
    assert web.client.get("/projects/Film/gallery").status_code == 200


def test_move_and_rename_a_clip(web, clip_file):
    put_clip(web, clip_file)
    web.client.post("/projects/Film/gallery/rename", data={"path": "Shots", "name": "S01.mp4", "new_name": "S02"})
    web.client.post("/projects/Film/gallery/move", data={
        "path": "Shots", "names": "S02.mp4", "target_project": "Film", "target_path": "Images"})
    assert (web.project / "Images" / "S02.mp4").is_file()


@pytest.mark.parametrize("fps, en, de", [(24000 / 1001, "23.976", "23,976"), (30000 / 1001, "29.97", "29,97"),
                                         (24.0, "24", "24"), (120.0, "120", "120")])
def test_the_frame_rate_keeps_three_decimals(fps, en, de):
    assert (frame_rate(fps, "en"), frame_rate(fps, "de"), frame_rate(fps, "tr")) == (en, de, de)


# --- frames -----------------------------------------------------------------------------------


def test_save_frames(web, large_clip):
    put_clip(web, large_clip)
    details = web.client.get("/projects/Film/details?path=Shots/S01.mp4").text
    assert "1920 × 1080 · H.264 · 0.2 s · 24 fps" in details and "data-frame-save" in details
    assert "data-use-reference" not in details

    def save(**data):
        return web.client.post("/projects/Film/frames", data={"path": "Shots/S01.mp4"} | data)

    start = save(seconds="0.09", use="start")
    assert (start.status_code, start.json()) == (201, {"path": "References/S01_f2.png"})
    assert save(seconds="", use="keep").json() == {"path": "Images/S01_f5.png"}
    assert save(seconds="", use="keep").json()["path"] != "Images/S01_f5.png"  # nothing is overwritten
    with Image.open(web.project / "Images" / "S01_f5.png") as image:
        assert image.size == (1920, 1080) and abs(image.getpixel((5, 5))[0] - 70) < 6
    details = web.client.get("/projects/Film/details?path=Images/S01_f5.png").text
    assert "From clip" in details and "Shots/S01.mp4 · 0.2 s" in details and "details-prompt" not in details


@pytest.mark.parametrize("size", [(848, 480), (720, 1280), (1920, 800), (3840, 2160)])
def test_a_frame_has_the_size_of_its_clip(web, size):
    make_clip(web.project / "Shots" / "S01.mp4", size=size, frames=2)
    saved = web.client.post("/projects/Film/frames", data={"path": "Shots/S01.mp4", "use": "start"})
    assert saved.status_code == 201, saved.text
    with Image.open(web.project / saved.json()["path"]) as image:
        assert image.size == size


@pytest.mark.parametrize("data,status", [
    ({"path": "References/a.png"}, 404), ({"path": "Shots/none.mp4"}, 404), ({"path": "../x.mp4"}, 404),
    ({"path": "Shots/S01.mp4", "seconds": "nan"}, 400),
    ({"path": "Shots/S01.mp4", "seconds": "-1"}, 400)])
def test_save_frame_refuses(web, clip_file, data, status):
    put_clip(web, clip_file)
    before = sorted((web.project / "Images").iterdir())
    assert web.client.post("/projects/Film/frames", data=data).status_code == status
    assert sorted((web.project / "Images").iterdir()) == before


def test_a_folder_name_that_cannot_be_used_is_no_message_for_a_frame(web, clip_file, monkeypatch):
    def refuse(*args):
        raise InvalidName("name is reserved on Windows", "projects.invalid.reserved")

    monkeypatch.setattr("visuai_atelier.web.frames.save_frame", refuse)
    put_clip(web, clip_file)
    response = web.client.post("/projects/Film/frames", data={"path": "Shots/S01.mp4"})
    assert (response.status_code, response.json()) == (400, {"error": "The frame could not be saved."})


def test_image_jobs_are_unchanged_by_the_migration(web):
    with web.app.state.db.connect() as conn:
        columns = {row["name"]: row["dflt_value"] for row in conn.execute("PRAGMA table_info(jobs)")}
    assert columns["kind"] == "'image'" and columns["duration"] is None
