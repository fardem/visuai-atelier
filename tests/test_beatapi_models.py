"""BeatAPI models: payloads against a stored copy of its schemas, limits and estimates."""

import json
from pathlib import Path

import pytest

from visuai_atelier.beatapi.prices import credits_for
from visuai_atelier.errors import UserError
from visuai_atelier.models import BEATAPI_ADAPTERS, GenerationSpec, get_adapter, services_with
from visuai_atelier.models.catalog import PROVIDERS, VIDEO_PROVIDERS
from visuai_atelier.models.sizes import SIZE_OPTIONS, find_size
from visuai_atelier.models.video import EXTEND, FRAMES, MAX_SECONDS, REFERENCES, VideoSpec

# GET /v1/media/models on 01.01.2027, only the fields that limit a value
SCHEMAS = json.loads((Path(__file__).parent / "data" / "beatapi_models.json").read_text())
A, B = (f"https://atelier.example.com/webtemp/x/ref-{number}.png" for number in range(2))
IMAGE_MODELS = [model for provider in PROVIDERS for model in provider.models
                if "beatapi" in services_with(model.family, model.variant)]
VIDEO_MODELS = [model for provider in VIDEO_PROVIDERS for model in provider.models
                if "beatapi" in services_with(model.family, model.variant)]


def faults(payload: dict) -> list[str]:
    """What BeatAPI would refuse in the payload."""
    schema = SCHEMAS[payload["model"]]
    found = [f"{name} missing" for name in schema["required"] if name not in payload]
    for name, value in payload.items():
        rule = schema["properties"].get(name)
        if rule is None:
            found.append(f"{name} unknown")
        elif type(value) is not {"string": str, "integer": int, "boolean": bool, "array": list}[rule["type"]]:
            found.append(f"{name} has the wrong type")
        elif "enum" in rule and value not in rule["enum"]:
            found.append(f"{name}: {value}")
        elif rule["type"] == "integer" and not rule["minimum"] <= value <= rule["maximum"]:
            found.append(f"{name}: {value}")
        elif rule["type"] == "array" and not rule["minItems"] <= len(value) <= rule["maxItems"]:
            found.append(f"{name}: {len(value)} entries")
    if "images" in payload and "reference_images" in payload:
        found.append("frames beside references")
    if "size" in payload:
        width, height = map(int, payload["size"].split("x"))
        most = 20_000_000 if payload["model"].startswith("minimax") else 8_294_400
        edges_fit = payload["model"].startswith("minimax") or (width % 16 == height % 16 == 0 and max(width, height) <= 3840)
        if not 655_360 <= width * height <= most or max(width, height) > 3 * min(width, height) or not edges_fit:
            found.append(f"size {payload['size']}")
    return found


def images(family, variant="", channel="standard", size=("16:9", "Full HD"), references=0, count=1, **options):
    return get_adapter(family, "beatapi").build_payloads(GenerationSpec(
        family=family, variant=variant, channel=channel, prompt="A harbour", reference_urls=(A,) * references,
        target=find_size(*size), options=options, count=count))


def clip(family, variant="", urls=(), inputs=FRAMES, resolution="720p", duration=8, aspect="9:16", **options):
    (payload,) = get_adapter(family, "beatapi").build_payloads(VideoSpec(
        family=family, variant=variant, channel="standard", prompt="A slow pan", inputs=inputs, image_urls=tuple(urls),
        resolution=resolution, duration=duration, aspect=aspect, options=options))
    return payload


def test_models_on_beatapi():
    assert (len(IMAGE_MODELS), len(VIDEO_MODELS)) == (16, 9)
    used = {name for model in (*IMAGE_MODELS, *VIDEO_MODELS)
            for name in [get_adapter(model.family, "beatapi").model_id(model.variant, channel)
                         for channel in get_adapter(model.family, "beatapi").channels]}
    assert used == set(SCHEMAS)
    assert set(BEATAPI_ADAPTERS) == {model.family for model in (*IMAGE_MODELS, *VIDEO_MODELS)}


@pytest.mark.parametrize("model", IMAGE_MODELS, ids=lambda model: model.key)
def test_every_image_payload_fits_the_schema_and_has_a_price(model):
    adapter = get_adapter(model.family, "beatapi")
    for channel in adapter.channels:
        caps = adapter.capabilities(model.variant, channel)
        schema = SCHEMAS[adapter.model_id(model.variant, channel)]["properties"]
        assert caps.max_references == schema["images"]["maxItems"]
        assert caps.max_prompt_chars == schema["prompt"]["maxLength"]
        for option in SIZE_OPTIONS:
            for references in (0, 1, caps.max_references):
                for payload in images(model.family, model.variant, channel, (option.aspect, option.tier), references, 2):
                    fields = {name: value for name, value in payload.items() if name != "model"}
                    assert faults(payload) == [] and credits_for(payload["model"], fields) > 0


@pytest.mark.parametrize("model", VIDEO_MODELS, ids=lambda model: model.key)
def test_every_clip_payload_fits_the_schema_and_has_a_price(model):
    adapter = get_adapter(model.family, "beatapi")
    caps = adapter.capabilities(model.variant, "standard")
    kinds = [(FRAMES, count) for count in range(caps.min_images, caps.max_frames + 1)]
    kinds += [(REFERENCES, count) for count in {1, 2, caps.max_references} if count <= caps.max_references]
    assert kinds
    for inputs, count in kinds:
        lengths = caps.lengths_for(inputs, count)
        for resolution in caps.resolutions_for(count):
            for duration in {lengths.first, lengths.last}:
                for aspect in caps.aspects:
                    payload = clip(model.family, model.variant, [A] * count, inputs, resolution, duration, aspect)
                    fields = {name: value for name, value in payload.items() if name != "model"}
                    assert faults(payload) == [] and credits_for(payload["model"], fields) > 0


@pytest.mark.parametrize("model", VIDEO_MODELS, ids=lambda model: model.key)
def test_clips_offer_what_the_schema_has(model):
    adapter = get_adapter(model.family, "beatapi")
    caps, schema = adapter.capabilities(model.variant, "standard"), SCHEMAS[adapter.model_id(model.variant, "standard")]
    fields = schema["properties"]
    assert set(caps.resolutions) == set(fields["resolution"]["enum"])
    assert set(caps.aspects) == set(fields["aspect_ratio"]["enum"]) - {"adaptive", "auto"}
    assert caps.max_frames == fields.get("images", {}).get("maxItems", 0)
    if "duration" in fields:
        assert (caps.lengths.first, caps.lengths.last) == (fields["duration"]["minimum"],
                                                           min(fields["duration"]["maximum"], MAX_SECONDS))
    # 6 is the limit of Gemini Omni at reAPI and kie.ai
    limit = 6 if model.family == "gemini-omni-1.2-flash" else fields.get("reference_images", {}).get("maxItems", 0)
    assert caps.max_references == limit
    assert caps.max_prompt_chars == fields["prompt"]["maxLength"]


@pytest.mark.parametrize("family,variant,channel,size,options,model,fields", [
    ("gpt-image-2.6", "sunburst", "standard", ("16:9", "Full HD"), {}, "gpt-image-2.6-sunburst-beta",
     {"aspect_ratio": "16:9", "resolution": "4K"}),
    ("gpt-image-2.6", "flare", "official", ("16:9", "Full HD"), {"quality": "high"}, "gpt-image-2.6-flare",
     {"size": "1920x1088", "quality": "high"}),
    ("gpt-image-2.6", "flare", "official", ("16:9", "Full HD"), {}, "gpt-image-2.6-flare",
     {"size": "1920x1088", "quality": "max"}),
    ("gpt-image-2", "", "standard", ("16:9", "4K UHD"), {}, "gpt-image-2",
     {"aspect_ratio": "16:9", "resolution": "4K"}),
    ("nano-banana-3", "", "standard", ("16:9", "Full HD"), {}, "nano-banana-3-beta",
     {"aspect_ratio": "16:9", "resolution": "2K"}),
    ("nano-banana-2-lite", "", "standard", ("9:16", "HD"), {}, "nano-banana-2-lite", {"aspect_ratio": "9:16"}),
    ("doubao-seedream-5-5", "", "standard", ("16:9", "4K UHD"), {}, "seedream-5.5-beta",
     {"aspect_ratio": "16:9", "resolution": "3K"}),
    ("doubao-seedream-5-5", "", "official", ("16:9", "Full HD"), {}, "seedream-5.5",
     {"aspect_ratio": "16:9", "resolution": "1.5K"}),
    ("doubao-seedream-5-0-lite", "", "standard", ("21:9", "Full HD"), {}, "seedream-5-lite",
     {"aspect_ratio": "16:9", "resolution": "2K"}),
    ("qwen-image-2.1", "", "standard", ("16:9", "HD"), {"prompt_extend": "off"}, "qwen-image-2.1",
     {"aspect_ratio": "16:9", "resolution": "1K", "enhance_prompt": False}),
    ("muse-image-2", "", "standard", ("21:9", "Full HD"), {}, "muse-image-2", {"aspect_ratio": "16:9"}),
])
def test_image_payload(family, variant, channel, size, options, model, fields):
    assert images(family, variant, channel, size, **options) == [{"model": model, "prompt": "A harbour", **fields}]


@pytest.mark.parametrize("model", [model for model in IMAGE_MODELS if model.family.startswith("gpt-image-")],
                         ids=lambda model: model.key)
def test_gpt_image_at_a_fixed_price_takes_4k_above_1k(model):
    sent = {(option.aspect, option.tier): images(model.family, model.variant, size=(option.aspect, option.tier))[0]
            for option in SIZE_OPTIONS}
    small = {("16:9", "HD"), ("9:16", "HD"), ("4:3", "XGA"), ("3:4", "XGA"), ("1:1", "1K")}
    assert {size: payload["resolution"] for size, payload in sent.items()} == {
        size: "1K" if size in small else "4K" for size in sent}
    assert all(payload["aspect_ratio"] == aspect for (aspect, _), payload in sent.items())


def test_only_official_takes_16_references():
    assert len(images("gpt-image-2.6", "flare", "official", references=16)[0]["images"]) == 16
    for family, variant in (("gpt-image-2.6", "flare"), ("gpt-image-2.5", "sunburst"), ("gpt-image-2", "")):
        assert len(images(family, variant, references=10)[0]["images"]) == 10
        with pytest.raises(UserError) as caught:
            images(family, variant, references=11)
        assert (caught.value.key, caught.value.params) == ("error.too_many_references", {"max": 10})


def test_references_and_several_images():
    first, second = images("nano-banana-3", references=2, count=2)
    assert first == second and first["images"] == [A, A] and first is not second
    (only,) = images("kling-image-4-0", references=1, count=3)
    assert only["n"] == 3 and only["images"] == [A]  # one task: BeatAPI bills references per task


@pytest.mark.parametrize("channel,error", [("official", "error.model"), ("", "error.model")])
def test_a_channel_that_a_model_does_not_have(channel, error):
    with pytest.raises(UserError) as caught:
        images("gpt-image-2", channel=channel)
    assert caught.value.key == error


SOUND = {"generate_audio": True}


@pytest.mark.parametrize("family,variant,urls,inputs,resolution,model,fields", [
    ("kling-4.5-preview", "", [], FRAMES, "480p", "kling-v4.5-preview", SOUND | {"aspect_ratio": "9:16", "draft": True}),
    ("kling-4.5-preview", "", [A, B], FRAMES, "1080p", "kling-v4.5-preview", SOUND | {"images": [A, B]}),
    ("kling-4.5-preview", "", [A, B], REFERENCES, "480p", "kling-v4.5-preview",
     SOUND | {"aspect_ratio": "9:16", "reference_images": [A, B], "draft": True}),
    ("pixverse-v7", "", [A], REFERENCES, "2K", "pixverse-v7", {"aspect_ratio": "9:16", "reference_images": [A]}),
    ("happywan", "prime", [A], FRAMES, "720p", "happywan-prime", SOUND | {"images": [A]}),
    ("seedance-2.6", "", [A, B], REFERENCES, "4K", "seedance-2.6",
     SOUND | {"aspect_ratio": "9:16", "reference_images": [A, B]}),
    ("muse-video-2", "", [], REFERENCES, "720p", "muse-video-2", SOUND | {"aspect_ratio": "9:16"}),
    ("grok-imagine-video-1.5", "", [A], FRAMES, "1080p", "grok-imagine-video-1.5", {"images": [A]}),
    ("gemini-omni-1.2-flash", "", [A, B], FRAMES, "4K", "gemini-omni-1.2-flash",
     {"aspect_ratio": "9:16", "images": [A, B]}),
])
def test_clip_payload(family, variant, urls, inputs, resolution, model, fields):
    assert clip(family, variant, urls, inputs, resolution) == {
        "model": model, "prompt": "A slow pan", "duration": 8, "resolution": resolution, **fields}


def test_kling_45_takes_references_by_their_name():
    """Its page names @Image1 for the prompt and JPEG and PNG up to 30 MB."""
    adapter = get_adapter("kling-4.5-preview", "beatapi")
    assert adapter.capabilities("", "standard").mention == "@Image{n}"
    assert (adapter.reference_formats, adapter.max_reference_bytes) == (("png", "jpg"), 30_000_000)


def test_a_clip_that_is_extended():
    payload = clip("muse-video-2", urls=["https://atelier.example.com/webtemp/x/ref-01.mp4"], inputs=EXTEND)
    assert faults(payload) == []
    assert payload == {"model": "muse-video-2", "prompt": "A slow pan", "duration": 8, "resolution": "720p",
                       "generate_audio": True, "aspect_ratio": "9:16", "task_type": "extend",
                       "reference_videos": ["https://atelier.example.com/webtemp/x/ref-01.mp4"]}


def test_a_clip_without_sound():
    assert clip("happywan", audio="off")["generate_audio"] is False
    for family in ("pixverse-v7", "gemini-omni-1.2-flash", "grok-imagine-video-1.5"):
        assert get_adapter(family, "beatapi").capabilities("", "standard").settings == ()


@pytest.mark.parametrize("family,urls,inputs,resolution,error", [
    ("pixverse-v7", [], REFERENCES, "720p", "error.reference_needed"),
    ("muse-video-2", [A], FRAMES, "720p", "error.video_images"),
    ("kling-4.5-preview", [A] * 10, REFERENCES, "1080p", "error.video_images"),
    ("grok-imagine-video-1.5", [A, B], REFERENCES, "1080p", "error.one_image_resolution"),
])
def test_images_that_a_model_does_not_take(family, urls, inputs, resolution, error):
    with pytest.raises(UserError) as caught:
        clip(family, "", urls, inputs, resolution)
    assert caught.value.key == error
