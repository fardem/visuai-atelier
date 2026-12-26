import pytest

from visuai_atelier.errors import UserError
from visuai_atelier.models import GenerationSpec, get_adapter
from visuai_atelier.models.sizes import find_size

URLS = ("https://atelier.example.com/webtemp/t/ref-01.png", "https://atelier.example.com/webtemp/t/ref-02.png")


def spec(family: str, **overrides) -> GenerationSpec:
    values = {
        "family": family,
        "variant": "",
        "channel": "standard",
        "prompt": "A lighthouse at night, cinematic still",
        "reference_urls": (),
        "target": find_size("16:9", "Full HD"),
        "options": {},
        "count": 1,
    }
    values.update(overrides)
    return GenerationSpec(**values)


@pytest.mark.parametrize("family,channel,model_id", [
    ("nano-banana-3", "standard", "nano-banana-3"),
    ("nano-banana-3", "official", "nano-banana-3-official"),
    ("nano-banana-2.1", "standard", "nano-banana-2.1"),
    ("nano-banana-2.1", "official", "nano-banana-2.1-official"),
    ("nano-banana-2-lite", "standard", "nano-banana-2-lite"),
])
def test_model_ids(family, channel, model_id):
    assert get_adapter(family).model_id("", channel) == model_id


def test_lite_has_no_official_channel():
    with pytest.raises(UserError) as exc:
        get_adapter("nano-banana-2-lite").model_id("", "official")
    assert exc.value.key == "error.model"


@pytest.mark.parametrize("family", ["nano-banana-3", "nano-banana-2.1"])
@pytest.mark.parametrize("channel", ["standard", "official"])
def test_capabilities(family, channel):
    caps = get_adapter(family).capabilities("", channel)
    assert (caps.max_references, caps.max_prompt_chars, caps.max_count) == (14, 262_144, 10)
    assert [(s.name, s.values, s.default) for s in caps.settings] == [
        ("thinking_level", ("minimal", "medium", "high"), "high")]
    assert caps.max_pixels is None


def test_lite_capabilities():
    caps = get_adapter("nano-banana-2-lite").capabilities("", "standard")
    assert (caps.max_references, caps.max_prompt_chars, caps.max_count) == (10, 20_000, 10)
    assert caps.settings == ()
    assert caps.max_pixels == 1376 * 768


def test_gpt_models_have_a_pixel_limit_on_standard_only():
    for family, variant in (("gpt-image-2.6", "sunburst"), ("gpt-image-2.5", "flare"), ("gpt-image-2", "")):
        limits = [get_adapter(family).capabilities(variant, channel).max_pixels for channel in ("standard", "official")]
        assert limits == [2048 * 2048, None]


@pytest.mark.parametrize("aspect,tier,resolution", [
    ("16:9", "HD", "1k"), ("1:1", "1K", "1k"), ("4:3", "XGA", "1k"), ("16:9", "Full HD", "2k"),
    ("16:9", "QHD", "2k"), ("1:1", "2K", "2k"), ("21:9", "Full HD", "2k"), ("16:9", "4K UHD", "4k"),
])
def test_nano_resolution(aspect, tier, resolution):
    from visuai_atelier.models.nano_banana import nano_resolution

    assert nano_resolution(find_size(aspect, tier)) == resolution


def test_nb3_payloads():
    payloads = get_adapter("nano-banana-3").build_payloads(spec("nano-banana-3", count=2, reference_urls=URLS))
    assert payloads == [{
        "model": "nano-banana-3", "prompt": "A lighthouse at night, cinematic still", "aspect_ratio": "16:9",
        "resolution": "2k", "thinking_level": "high", "output_format": "png", "image_urls": list(URLS),
    }] * 2


def test_nb21_payload():
    [payload] = get_adapter("nano-banana-2.1").build_payloads(
        spec("nano-banana-2.1", channel="official", options={"thinking_level": "medium"}))
    assert payload == {"model": "nano-banana-2.1-official", "prompt": "A lighthouse at night, cinematic still",
                       "aspect_ratio": "16:9", "resolution": "2k", "thinking_level": "medium"}


def test_lite_payloads():
    payloads = get_adapter("nano-banana-2-lite").build_payloads(spec("nano-banana-2-lite", count=3))
    assert payloads == [{"model": "nano-banana-2-lite", "prompt": "A lighthouse at night, cinematic still",
                         "aspect_ratio": "16:9"}] * 3


@pytest.mark.parametrize("overrides,key", [
    ({"reference_urls": tuple(f"https://a.example/{i}.png" for i in range(11))}, "error.too_many_references"),
    ({"prompt": "x" * 20_001}, "error.prompt_too_long"),
    ({"options": {"thinking_level": "high"}}, "error.option"),
])
def test_lite_limits(overrides, key):
    with pytest.raises(UserError) as exc:
        get_adapter("nano-banana-2-lite").build_payloads(spec("nano-banana-2-lite", **overrides))
    assert exc.value.key == key
    if key == "error.too_many_references":
        assert exc.value.params == {"max": 10}


@pytest.mark.parametrize("family", ["nano-banana-3", "nano-banana-2.1", "nano-banana-2-lite"])
def test_reference_size_limit(family):
    assert get_adapter(family).max_reference_bytes == 20 * 1024 * 1024


# Test job 17.12.2026: Nano Banana 3 at 2k, 16:9 delivered 2688x1512 (standard) and 2720x1530 (official),
# a little less than 2.1 (2752x1536). 1:1 2K (2048x2048) is more than that and needs 4k.
@pytest.mark.parametrize("aspect,tier,resolution", [
    ("16:9", "HD", "1k"), ("1:1", "1K", "2k"), ("16:9", "Full HD", "2k"), ("16:9", "QHD", "2k"),
    ("1:1", "2K", "4k"), ("16:9", "4K UHD", "4k"),
])
def test_nb3_resolution_follows_its_measured_sizes(aspect, tier, resolution):
    [payload] = get_adapter("nano-banana-3").build_payloads(spec("nano-banana-3", target=find_size(aspect, tier)))
    assert payload["resolution"] == resolution


def test_nb21_resolution_keeps_its_measured_sizes():
    [payload] = get_adapter("nano-banana-2.1").build_payloads(spec("nano-banana-2.1", target=find_size("1:1", "2K")))
    assert payload["resolution"] == "2k"
