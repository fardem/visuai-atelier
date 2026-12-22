"""Video models on both services: payload per kind of input, limits, estimate."""

import pytest

from visuai_atelier.errors import UserError
from visuai_atelier.kie.prices import credits_for
from visuai_atelier.models import get_adapter, offers_resolution, services_with
from visuai_atelier.models.catalog import VIDEO_PROVIDERS
from visuai_atelier.models.video import FRAMES, MAX_SECONDS, REFERENCES, Lengths, VideoSpec

from .test_kie_models import follows_a_change

A, B, C = (f"https://atelier.example.com/webtemp/x/ref-{number}.png" for number in range(3))
MODELS = [(model, service) for provider in VIDEO_PROVIDERS for model in provider.models
          for service in services_with(model.family, model.variant)]


def payload(service, family, variant="", images=(), inputs=FRAMES, resolution="720p", duration=8, aspect="9:16",
            channel="", prompt="A slow pan", **options):
    adapter = get_adapter(family, service)
    spec = VideoSpec(family=family, variant=variant, channel=channel or adapter.channels[0], prompt=prompt,
                     inputs=inputs, image_urls=tuple(images), resolution=resolution, duration=duration, aspect=aspect,
                     options=options)
    (only,) = adapter.build_payloads(spec)
    return only


@pytest.mark.parametrize("model,service", MODELS, ids=lambda value: getattr(value, "key", value))
def test_every_offered_choice_has_a_payload_and_a_price(model, service):
    adapter = get_adapter(model.family, service)
    for channel in adapter.channels:
        caps = adapter.capabilities(model.variant, channel)
        assert caps.lengths.last <= MAX_SECONDS and set(caps.hevc) <= {"1080p", "4K"}
        for inputs, count in [(FRAMES, n) for n in range(caps.max_frames + 1)] + \
                             [(REFERENCES, n) for n in (1, caps.max_references) if caps.max_references]:
            for resolution in caps.resolutions:
                lengths = caps.lengths_for(inputs, count)
                for duration in (lengths.first, lengths.last):
                    built = payload(service, model.family, model.variant, [A] * count, inputs, resolution, duration,
                                    caps.aspects[0], channel)
                    if service == "kie":
                        assert set(built) == {"model", "input"}
                        assert credits_for(built["model"], built["input"]) > 0
                        assert follows_a_change(built)


@pytest.mark.parametrize("family,variant,images,inputs,model,fields", [
    ("kling-4.5-preview", "", [], FRAMES, "kling-4-5-preview", {"aspect_ratio": "9:16"}),
    ("kling-4.5-preview", "", [A, B], FRAMES, "kling-4-5-preview", {"first_frame_image": A, "last_frame_image": B}),
    ("pixverse-v7", "", [A], FRAMES, "pixverse-v7", {"audio": True, "image_urls": [A]}),
    ("pixverse-v7", "", [A, B], REFERENCES, "pixverse-v7",
     {"audio": True, "aspect_ratio": "9:16",
      "image_references": [{"url": A, "ref_name": "Image1"}, {"url": B, "ref_name": "Image2"}]}),
    ("pixverse-v6", "", [A, B], FRAMES, "pixverse-v6", {"audio": True, "first_frame_image": A, "last_frame_image": B}),
    ("happywan", "prime", [A], FRAMES, "happywan-prime",
     {"audio": True, "ratio": "adaptive", "media": [{"type": "first_frame", "url": A}]}),
    ("happywan", "", [A, B], REFERENCES, "happywan",
     {"audio": True, "ratio": "9:16", "reference_task_type": "reference",
      "media": [{"type": "reference_image", "url": A}, {"type": "reference_image", "url": B}]}),
    ("seedance-2.6", "", [A, B], FRAMES, "seedance-2-6",
     {"generate_audio": True, "size": "adaptive",
      "image_with_roles": [{"url": A, "role": "first_frame"}, {"url": B, "role": "last_frame"}]}),
    ("seedance-2.5", "", [A], REFERENCES, "seedance-2.5-pr",
     {"generate_audio": True, "size": "9:16", "image_urls": [A]}),
    ("veo-3.1", "fast", [A, B, C], REFERENCES, "veo3.1-fast",
     {"aspect_ratio": "9:16", "image_urls": [A, B, C], "generation_type": "reference"}),
    ("veo-3.1", "quality", [A], FRAMES, "veo3.1-quality",
     {"aspect_ratio": "9:16", "image_urls": [A], "generation_type": "frame"}),
    ("flux-3-video", "", [A, B], FRAMES, "flux-3-video", {"audio": True, "aspect_ratio": "auto", "image_urls": [A, B]}),
])
def test_reapi_payload(family, variant, images, inputs, model, fields):
    resolution = "480p" if family == "kling-4.5-preview" else "720p"
    built = payload("reapi", family, variant, images, inputs, resolution)
    written = {"flux-3-video": "hd", "happywan": "720P"}.get(family, resolution)
    assert built == {"model": model, "prompt": "A slow pan", "duration": 8, "resolution": written, **fields}


@pytest.mark.parametrize("family,variant,images,inputs,model,fields,credits", [
    ("kling-4.5-preview", "", [], FRAMES, "kling-4.5-preview/text-to-video",
     {"resolution": "480p", "aspect_ratio": "9:16"}, 94.4),
    ("kling-4.5-preview", "", [A, B], FRAMES, "kling-4.5-preview/image-to-video",
     {"resolution": "480p", "first_frame_url": A, "last_frame_url": B}, 94.4),
    ("pixverse-v7", "", [A], REFERENCES, "pixverse-v7/reference-to-video",
     {"quality": "720p", "generate_audio_switch": True, "aspect_ratio": "9:16",
      "image_references": [{"image_url": A, "ref_name": "Image1"}]}, 113.6),
    ("pixverse-v6", "", [A], FRAMES, "pixverse-v6/image-to-video",
     {"quality": "720p", "generate_audio_switch": True, "image_urls": [A]}, 76.8),
    ("pixverse-v6", "", [A, B], FRAMES, "pixverse-v6/transition",
     {"quality": "720p", "generate_audio_switch": True, "first_frame_image_url": A, "last_frame_image_url": B}, 76.8),
    ("happywan", "", [A], FRAMES, "happywan/video",
     {"resolution": "720P", "audio": True, "aspect_ratio": "adaptive", "first_frame_url": A}, 160),
    ("happywan", "prime", [A], REFERENCES, "happywan/video-prime",
     {"resolution": "720P", "audio": True, "aspect_ratio": "9:16", "reference_image_urls": [A]}, 224),
    ("seedance-2.5", "", [], FRAMES, "bytedance/seedance-2-5",
     {"resolution": "720p", "generate_audio": True, "aspect_ratio": "9:16"}, 504),
    ("seedance-2.6", "", [A], FRAMES, "bytedance/seedance-2-6",
     {"resolution": "720p", "generate_audio": True, "aspect_ratio": "adaptive", "first_frame_url": A}, 532),
    ("veo-3.1", "lite", [A], REFERENCES, "veo-3-1",
     {"model": "veo3_lite", "resolution": "720p", "aspect_ratio": "9:16", "image_urls": [A],
      "generation_type": "REFERENCE_2_VIDEO"}, 30),
    ("veo-3.1", "lite", [A, B], FRAMES, "veo-3-1",
     {"model": "veo3_lite", "resolution": "720p", "aspect_ratio": "9:16", "image_urls": [A, B],
      "generation_type": "FIRST_AND_LAST_FRAMES_2_VIDEO"}, 30),
])
def test_kie_payload_and_price(family, variant, images, inputs, model, fields, credits):
    built = payload("kie", family, variant, images, inputs, "480p" if family == "kling-4.5-preview" else "720p")
    assert built == {"model": model, "input": {"prompt": "A slow pan", "duration": 8, **fields}}
    assert credits_for(built["model"], built["input"]) == pytest.approx(credits)


def test_sound_off():
    assert payload("reapi", "seedance-2.6", audio="off")["generate_audio"] is False
    silent = payload("kie", "pixverse-v6", audio="off")["input"]
    assert silent["generate_audio_switch"] is False and credits_for("pixverse-v6/text-to-video", silent) == 57.6


@pytest.mark.parametrize("changes,key", [
    ({"prompt": "  "}, "error.prompt_empty"),
    ({"prompt": "x" * 5001}, "error.prompt_too_long"),
    ({"images": [A, B, C]}, "error.video_images"),
    ({"images": [A], "inputs": REFERENCES}, "error.video_images"),
    ({"inputs": "other"}, "error.video_images"),
    ({"resolution": "4K"}, "error.size"),
    ({"aspect": "5:4"}, "error.size"),
    ({"duration": 16}, "error.length"),
    ({"duration": 0}, "error.length"),
    ({"images": [A, B], "duration": 6}, "error.length"),
    ({"audio": "loud"}, "error.option"),
    ({"channel": "eco"}, "error.model"),
])
def test_limits(changes, key):
    with pytest.raises(UserError) as error:
        payload("reapi", "pixverse-v6", **changes)
    assert error.value.key == key


def test_ratio_is_ignored_with_a_start_frame():
    assert "aspect_ratio" not in payload("reapi", "kling-4.5-preview", images=[A], resolution="480p", aspect="")


def test_seedance_resolutions_per_channel():
    adapter = get_adapter("seedance-2.5")
    assert [adapter.capabilities("", channel).resolutions for channel in adapter.channels] == [
        ("480p", "720p", "1080p"), ("720p", "1080p"), ("480p", "720p", "1080p", "4K")]
    assert payload("reapi", "seedance-2.5", channel="face", resolution="4K")["resolution"] == "4k"


def test_nearest_length():
    assert [Lengths(5, 8, 3).nearest(value) for value in (1, 6, 7, 30)] == [5, 5, 8, 8]


def test_offers_resolution():
    job = {"family": "kling-4.5-preview", "variant": "", "service": "kie", "channel": "standard"}
    assert offers_resolution(job, "1080p") and not offers_resolution(job, "4K")
    assert not offers_resolution(job | {"family": "gone"}, "1080p")
    assert not offers_resolution(job | {"family": "gpt-image-2"}, "1080p")
