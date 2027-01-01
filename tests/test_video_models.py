"""Video models on reAPI and kie.ai: payload per kind of input, limits, estimate. BeatAPI: test_beatapi_models.py."""

import pytest

from visuai_atelier.errors import UserError
from visuai_atelier.kie.prices import credits_for
from visuai_atelier.models import get_adapter, offers_resolution, services_with
from visuai_atelier.models.catalog import VIDEO_PROVIDERS
from visuai_atelier.models.video import EXTEND, FRAMES, MAX_SECONDS, REFERENCES, Lengths, VideoSpec

from .test_kie_models import follows_a_change

A, B, C = (f"https://atelier.example.com/webtemp/x/ref-{number}.png" for number in range(3))
CLIP = "https://atelier.example.com/webtemp/x/ref-01.mp4"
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
        assert caps.lengths.last <= MAX_SECONDS and set(caps.hevc) <= {"1080p", "2K", "4K"}
        for inputs, count in [(FRAMES, n) for n in range(caps.min_images, caps.max_frames + 1)] + \
                             [(REFERENCES, n) for n in (1, caps.max_references) if caps.max_references]:
            for resolution in caps.resolutions_for(count):
                lengths = caps.lengths_for(inputs, count)
                for duration in (lengths.first, lengths.last):
                    built = payload(service, model.family, model.variant, [A] * count, inputs, resolution, duration,
                                    caps.aspects[0] if caps.aspects else "", channel)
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
    ("veo-3.1", "quality", [A], FRAMES, "veo3.1-quality",
     {"aspect_ratio": "9:16", "image_urls": [A], "generation_type": "frame"}),
    ("flux-3-video", "", [A, B], FRAMES, "flux-3-video", {"audio": True, "aspect_ratio": "auto", "image_urls": [A, B]}),
    ("muse-video-2", "", [], REFERENCES, "muse-video-2", {"aspect_ratio": "9:16"}),
    ("muse-video-2", "", [A], FRAMES, "muse-video-2",
     {"aspect_ratio": "auto", "generation_type": "frame", "first_frame_image": A}),
    ("muse-video-2", "", [A, B], FRAMES, "muse-video-2",
     {"aspect_ratio": "auto", "generation_type": "first_last", "first_frame_image": A, "last_frame_image": B}),
    ("muse-video-2", "", [A, B], REFERENCES, "muse-video-2",
     {"aspect_ratio": "9:16", "generation_type": "reference", "image_urls": [A, B]}),
    ("muse-video-2", "", [CLIP], EXTEND, "muse-video-2",
     {"aspect_ratio": "9:16", "generation_type": "extend", "previous_video": CLIP}),
    ("vidu-q4", "", [A], FRAMES, "viduq4-preview", {"audio": True, "first_frame_image": A}),
    ("vidu-q4", "", [A], REFERENCES, "viduq4-preview",
     {"audio": True, "aspect_ratio": "9:16", "image_with_roles": [{"url": A, "role": "reference_image"}]}),
    ("grok-imagine-video-1.5", "", [A], FRAMES, "grok-imagine-video-1.5-official", {"image_urls": [A]}),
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
    ("veo-3.1", "lite", [A], REFERENCES, "veo-3-1",
     {"model": "veo3_lite", "resolution": "720p", "aspect_ratio": "9:16", "image_urls": [A],
      "generation_type": "REFERENCE_2_VIDEO"}, 30),
    ("veo-3.1", "lite", [A, B], FRAMES, "veo-3-1",
     {"model": "veo3_lite", "resolution": "720p", "aspect_ratio": "9:16", "image_urls": [A, B],
      "generation_type": "FIRST_AND_LAST_FRAMES_2_VIDEO"}, 30),
    ("muse-video-2", "", [], REFERENCES, "muse/video-2-0", {"resolution": "720p", "ratio": "9:16"}, 48),
    ("muse-video-2", "", [A, B], REFERENCES, "muse/video-2-0",
     {"resolution": "720p", "ratio": "9:16", "reference_images": [A, B]}, 48),
    ("muse-video-2", "", [CLIP], EXTEND, "muse/video-2-0",
     {"resolution": "720p", "ratio": "9:16", "previous_video": CLIP}, 48),
    ("vidu-q4", "", [A], FRAMES, "vidu-q4/image-to-video",
     {"resolution": "720p", "audio": True, "image_url": A}, 121.6),
    ("vidu-q4", "", [A, B], REFERENCES, "vidu-q4/reference-to-video",
     {"resolution": "720p", "audio": True, "aspect_ratio": "9:16", "reference_image_urls": [A, B]}, 121.6),
    ("grok-imagine-video-1.5", "", [], FRAMES, "grok-imagine-video-1-5-preview",
     {"resolution": "720p", "enable_audio": True, "aspect_ratio": "9:16"}, 36),
    ("grok-imagine-video-1.5", "", [A, B], FRAMES, "grok-imagine-video-1-5-preview",
     {"resolution": "720p", "enable_audio": True, "aspect_ratio": "auto", "first_frame_url": A, "last_frame_url": B}, 36),
    ("grok-imagine-video-1.5", "", [A], REFERENCES, "grok-imagine-video-1-5-preview",
     {"resolution": "720p", "enable_audio": True, "aspect_ratio": "auto", "image_urls": [A]}, 36),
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


@pytest.mark.parametrize("service,family,inputs,images,applies", [
    ("reapi", "vidu-q4", FRAMES, 0, False),  # an image is required, so the ratio never applies
    ("reapi", "vidu-q4", REFERENCES, 0, True),
    ("kie", "grok-imagine-video-1.5", REFERENCES, 0, True),
    ("kie", "grok-imagine-video-1.5", REFERENCES, 1, False),
    ("reapi", "grok-imagine-video-1.5", FRAMES, 0, False),
    ("kie", "muse-video-2", REFERENCES, 20, True),
])
def test_where_the_ratio_applies(service, family, inputs, images, applies):
    assert get_adapter(family, service).capabilities("", "standard").aspect_applies(inputs, images) is applies


@pytest.mark.parametrize("service,family,changes,key", [
    ("kie", "vidu-q4", {}, "error.start_frame_needed"),
    ("kie", "vidu-q4", {"inputs": REFERENCES}, "error.reference_needed"),
    ("reapi", "grok-imagine-video-1.5", {}, "error.start_frame_needed"),
    ("kie", "grok-imagine-video-1.5", {"images": [A, B], "resolution": "1080p"}, "error.one_image_resolution"),
    ("kie", "grok-imagine-video-1.5", {"images": [A, B], "duration": 2}, "error.length"),
    ("kie", "muse-video-2", {"images": [A]}, "error.video_images"),
    ("kie", "muse-video-2", {"inputs": EXTEND}, "error.clip_needed"),
    ("kie", "muse-video-2", {"images": [CLIP, CLIP], "inputs": EXTEND}, "error.clip_needed"),
    ("reapi", "seedance-2.6", {"images": [CLIP], "inputs": EXTEND}, "error.extend_model"),
])
def test_limits_that_depend_on_the_images(service, family, changes, key):
    with pytest.raises(UserError) as error:
        payload(service, family, **changes)
    assert error.value.key == key


@pytest.mark.parametrize("changes", [{}, {"images": [A]}, {"images": [A], "inputs": REFERENCES}])
def test_grok_takes_1080p_without_an_end_frame(changes):
    assert payload("kie", "grok-imagine-video-1.5", resolution="1080p", **changes)["input"]["resolution"] == "1080p"


@pytest.mark.parametrize("wanted,images,level", [
    ("1080p", 0, "1080p"), ("1080p", 1, "1080p"), ("1080p", 2, "720p"), ("480p", 2, "480p"), ("4K", 2, "480p")])
def test_the_next_lower_resolution_that_the_images_allow(wanted, images, level):
    caps = get_adapter("grok-imagine-video-1.5", "kie").capabilities("", "standard")
    assert caps.closest_resolution(wanted, images) == level


def test_seedance_resolutions_per_channel():
    adapter = get_adapter("seedance-2.5")
    assert [adapter.capabilities("", channel).resolutions for channel in adapter.channels] == [
        ("480p", "720p", "1080p"), ("720p", "1080p"), ("480p", "720p", "1080p", "4K")]
    assert payload("reapi", "seedance-2.5", channel="face", resolution="4K")["resolution"] == "4k"


def test_nearest_length():
    assert [Lengths(5, 8, 3).nearest(value) for value in (1, 6, 7, 30)] == [5, 5, 8, 8]


def test_offers_resolution():
    job = {"family": "kling-4.5-preview", "variant": "", "service": "kie", "channel": "standard", "options": {},
           "references": []}
    assert offers_resolution(job, "1080p", "kie") and not offers_resolution(job, "4K", "kie")
    assert not offers_resolution(job | {"family": "gone"}, "1080p", "kie")
    assert not offers_resolution(job | {"family": "gpt-image-2"}, "1080p", "kie")
    assert offers_resolution(job | {"family": "seedance-2.5", "service": "reapi", "channel": "pr"}, "1080p", "beatapi")
    grok = job | {"family": "grok-imagine-video-1.5", "options": {"inputs": FRAMES}, "references": ["a.png"]}
    assert offers_resolution(grok, "1080p", "kie") and not offers_resolution(grok, "1080p", "reapi")
    assert not offers_resolution(grok | {"references": ["a.png", "b.png"]}, "1080p", "kie")
    assert offers_resolution(grok | {"options": {"inputs": REFERENCES}}, "1080p", "kie")


def test_which_models_extend_a_clip():
    extending = [(model.key, service) for model, service in MODELS
                 if get_adapter(model.family, service).capabilities(model.variant, "standard" if service != "reapi" else
                                                                    get_adapter(model.family).channels[0]).extends]
    assert extending == [("muse-video-2", "reapi"), ("muse-video-2", "kie"), ("muse-video-2", "beatapi")]


@pytest.mark.parametrize("service,lead", [
    ("reapi", "Continue from the last frame of @Video1."),
    ("kie", "Continue from the last frame of the previous video."),
    ("beatapi", "")])
def test_the_words_that_name_the_clip_to_extend(service, lead):
    """reAPI makes an unrelated clip when the prompt does not name @Video1."""
    assert get_adapter("muse-video-2", service).capabilities("", "standard").extend_lead == lead
