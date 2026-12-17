import pytest

from visuail_atelier.models import GenerationSpec, get_adapter
from visuail_atelier.models.gpt_image import GptImageAdapter, gpt_render_size
from visuail_atelier.models.sizes import SIZE_OPTIONS, SizeOption, aspects, find_size, tiers

# Properties of the gpt-image-2.6-* input schema (docs/concept.md §7, checked 17.12.2026).
SCHEMA_PROPERTIES = {
    "prompt", "image_urls", "mask_url", "markup_url", "size", "quality", "complexity",
    "background", "output_format", "output_compression", "n", "moderation",
    "frame_count", "frame_duration_ms",
}


def spec(**overrides) -> GenerationSpec:
    values = {
        "family": "gpt-image-2.6",
        "variant": "sunburst",
        "channel": "standard",
        "prompt": "A lighthouse at night, cinematic still",
        "reference_urls": (),
        "target": find_size("16:9", "Full HD"),
        "options": {},
        "count": 1,
    }
    values.update(overrides)
    return GenerationSpec(**values)


@pytest.mark.parametrize(
    "w,h,rw,rh",
    [
        (1920, 1080, 1920, 1088), (1080, 1920, 1088, 1920), (1440, 1080, 1440, 1088),
        (1080, 1440, 1088, 1440), (2560, 1080, 2560, 1088), (3840, 2160, 3840, 2160),
        (1280, 720, 1280, 720), (1024, 1024, 1024, 1024),
    ],
)
def test_render_size(w, h, rw, rh):
    assert gpt_render_size(w, h) == (rw, rh)


def test_every_size_option_is_renderable():
    for option in SIZE_OPTIONS:
        rw, rh = gpt_render_size(option.width, option.height)
        assert rw >= option.width and rh >= option.height


@pytest.mark.parametrize("w,h", [(4000, 2000), (512, 512), (3840, 1000)])
def test_render_size_rules(w, h):
    with pytest.raises(ValueError):
        gpt_render_size(w, h)


def test_size_table_matches_concept():
    assert len(SIZE_OPTIONS) == 15
    assert aspects() == ["16:9", "9:16", "4:3", "3:4", "1:1", "21:9"]
    assert [o.tier for o in tiers("16:9")] == ["HD", "Full HD", "QHD", "4K UHD"]
    assert find_size("21:9", "Full HD") == SizeOption("21:9", "Full HD", 2560, 1080)
    assert find_size("3:4", "XGA") == SizeOption("3:4", "XGA", 768, 1024)


def test_find_size_unknown():
    with pytest.raises(ValueError):
        find_size("16:9", "8K")


def test_model_ids():
    adapter = get_adapter("gpt-image-2.6")
    assert adapter.model_id("sunburst", "standard") == "gpt-image-2.6-sunburst"
    assert adapter.model_id("flare", "official") == "gpt-image-2.6-flare-official"
    assert adapter.model_id("sunburst", "adobe") == "gpt-image-2.6-sunburst-adobe"


def test_model_id_rejects_unknown_variant_or_channel():
    adapter = GptImageAdapter()
    with pytest.raises(ValueError):
        adapter.model_id("nova", "standard")
    with pytest.raises(ValueError):
        adapter.model_id("sunburst", "cheap")


def test_unknown_family():
    with pytest.raises(ValueError):
        get_adapter("midjourney")


def test_adapter_facts():
    adapter = GptImageAdapter()
    assert adapter.variants == ("sunburst", "flare")
    assert adapter.channels == ("standard", "adobe", "official")
    assert adapter.max_references == 16
    assert adapter.max_reference_bytes == 50 * 1024 * 1024
    assert adapter.default_options() == {"quality": "max", "complexity": "high", "output_format": "png"}


def test_payload_without_references():
    [payload] = GptImageAdapter().build_payloads(spec(count=3))
    assert "image_urls" not in payload
    assert payload["model"] == "gpt-image-2.6-sunburst"
    assert payload["size"] == "1920x1088"
    assert payload["n"] == 3
    assert payload["quality"] == "max"
    assert payload["complexity"] == "high"
    assert payload["output_format"] == "png"


def test_payload_with_references_keeps_order():
    urls = ("https://a.example/webtemp/t/ref-01.png", "https://a.example/webtemp/t/ref-02.jpg")
    [payload] = GptImageAdapter().build_payloads(spec(reference_urls=urls))
    assert payload["image_urls"] == list(urls)


def test_options_override_defaults():
    [payload] = GptImageAdapter().build_payloads(spec(options={"quality": "high", "background": "opaque"}))
    assert payload["quality"] == "high"
    assert payload["background"] == "opaque"


@pytest.mark.parametrize(
    "options",
    [{"quality": "ultra"}, {"complexity": "max"}, {"output_format": "jpeg"}, {"seed": 1}, {"background": "glass"}],
)
def test_invalid_options(options):
    with pytest.raises(ValueError):
        GptImageAdapter().build_payloads(spec(options=options))


def test_too_many_references():
    urls = tuple(f"https://a.example/webtemp/t/ref-{i:02d}.png" for i in range(1, 18))
    with pytest.raises(ValueError):
        GptImageAdapter().build_payloads(spec(reference_urls=urls))


@pytest.mark.parametrize("count", [0, 11])
def test_count_range(count):
    with pytest.raises(ValueError):
        GptImageAdapter().build_payloads(spec(count=count))


def test_payload_keys_match_schema():
    urls = ("https://a.example/webtemp/t/ref-01.png",)
    options = {"quality": "high", "complexity": "low", "background": "auto", "moderation": "low"}
    [payload] = GptImageAdapter().build_payloads(spec(reference_urls=urls, options=options, count=2))
    assert set(payload) - {"model"} <= SCHEMA_PROPERTIES


def test_prompt_length_limit():
    GptImageAdapter().build_payloads(spec(prompt="x" * 32000))
    with pytest.raises(ValueError):
        GptImageAdapter().build_payloads(spec(prompt="x" * 32001))


def test_empty_prompt_rejected():
    with pytest.raises(ValueError):
        GptImageAdapter().build_payloads(spec(prompt="   "))
