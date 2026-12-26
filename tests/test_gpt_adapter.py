import pytest

from visuai_atelier.errors import UserError
from visuai_atelier.models import Capabilities, GenerationSpec, Setting, checked_options, get_adapter
from visuai_atelier.models.gpt_image import Gpt2Adapter, Gpt25Adapter, Gpt26Adapter, gpt2_resolution, gpt_render_size
from visuai_atelier.models.sizes import SIZE_OPTIONS, SizeOption, aspects, find_size, tiers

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
    adapter = Gpt26Adapter()
    with pytest.raises(ValueError):
        adapter.model_id("nova", "standard")
    with pytest.raises(ValueError):
        adapter.model_id("sunburst", "cheap")


def test_unknown_family():
    with pytest.raises(ValueError):
        get_adapter("midjourney")


def test_adapter_facts():
    adapter = Gpt26Adapter()
    assert adapter.variants == ("sunburst", "flare")
    assert adapter.channels == ("standard", "adobe", "official")
    assert adapter.max_reference_bytes == 50 * 1024 * 1024
    caps = adapter.capabilities("sunburst", "standard")
    assert caps.max_references == 16
    assert {setting.name: setting.default for setting in caps.settings} == {"quality": "max", "complexity": "high"}


def test_payload_without_references():
    [payload] = Gpt26Adapter().build_payloads(spec(count=3))
    assert "image_urls" not in payload
    assert payload["model"] == "gpt-image-2.6-sunburst"
    assert payload["size"] == "1920x1088"
    assert payload["n"] == 3
    assert payload["quality"] == "max"
    assert payload["complexity"] == "high"
    assert payload["output_format"] == "png"


def test_payload_with_references_keeps_order():
    urls = ("https://a.example/webtemp/t/ref-01.png", "https://a.example/webtemp/t/ref-02.jpg")
    [payload] = Gpt26Adapter().build_payloads(spec(reference_urls=urls))
    assert payload["image_urls"] == list(urls)


def test_options_override_defaults():
    [payload] = Gpt26Adapter().build_payloads(spec(options={"quality": "high"}))
    assert payload["quality"] == "high"
    assert payload["complexity"] == "high"


@pytest.mark.parametrize(
    "options",
    [{"quality": "ultra"}, {"complexity": "max"}, {"output_format": "jpeg"}, {"seed": 1}, {"background": "glass"}],
)
def test_invalid_options(options):
    with pytest.raises(ValueError):
        Gpt26Adapter().build_payloads(spec(options=options))


def test_too_many_references():
    urls = tuple(f"https://a.example/webtemp/t/ref-{i:02d}.png" for i in range(1, 18))
    with pytest.raises(ValueError):
        Gpt26Adapter().build_payloads(spec(reference_urls=urls))


@pytest.mark.parametrize("count", [0, 11])
def test_count_range(count):
    with pytest.raises(ValueError):
        Gpt26Adapter().build_payloads(spec(count=count))


def test_payload_keys_match_schema():
    urls = ("https://a.example/webtemp/t/ref-01.png",)
    options = {"quality": "high", "complexity": "low"}
    [payload] = Gpt26Adapter().build_payloads(spec(reference_urls=urls, options=options, count=2))
    assert set(payload) - {"model"} <= SCHEMA_PROPERTIES


def test_prompt_length_limit():
    Gpt26Adapter().build_payloads(spec(prompt="x" * 32000))
    with pytest.raises(ValueError):
        Gpt26Adapter().build_payloads(spec(prompt="x" * 32001))


def test_empty_prompt_rejected():
    with pytest.raises(ValueError):
        Gpt26Adapter().build_payloads(spec(prompt="   "))


# --- model choice: capabilities and GPT Image 2.5 / 2 -------------------------------------

QUALITY_FULL = ("auto", "low", "medium", "high", "xhigh", "max")
QUALITY_GPT2 = ("auto", "low", "medium", "high")
URLS = ("https://a.example/webtemp/t/ref-01.png", "https://a.example/webtemp/t/ref-02.png")


@pytest.mark.parametrize("family,variant,channel,model", [
    ("gpt-image-2.6", "sunburst", "standard", "gpt-image-2.6-sunburst"),
    ("gpt-image-2.6", "flare", "official", "gpt-image-2.6-flare-official"),
    ("gpt-image-2.5", "flare", "adobe", "gpt-image-2.5-flare-adobe"),
    ("gpt-image-2.5", "sunburst", "standard", "gpt-image-2.5-sunburst"),
    ("gpt-image-2", "", "standard", "gpt-image-2"),
    ("gpt-image-2", "", "beta", "gpt-image-2-beta"),
    ("gpt-image-2", "", "official", "gpt-image-2-official"),
])
def test_model_ids_for_all_gpt_families(family, variant, channel, model):
    assert get_adapter(family).model_id(variant, channel) == model


def test_gpt2_rejects_a_variant():
    with pytest.raises(ValueError):
        get_adapter("gpt-image-2").model_id("sunburst", "standard")


def settings_of(caps: Capabilities) -> dict[str, tuple[tuple[str, ...], str]]:
    return {setting.name: (setting.values, setting.default) for setting in caps.settings}


@pytest.mark.parametrize("family,variant,channel,expected", [
    *[("gpt-image-2.6", v, c, {"quality": (QUALITY_FULL, "max"), "complexity": (("low", "medium", "high"), "high")})
      for v in ("sunburst", "flare") for c in ("standard", "adobe", "official")],
    *[("gpt-image-2.5", v, c, {"quality": (QUALITY_FULL, "max")})
      for v in ("sunburst", "flare") for c in ("standard", "adobe", "official")],
    ("gpt-image-2", "", "standard", {}),
    ("gpt-image-2", "", "beta", {}),
    ("gpt-image-2", "", "adobe", {"quality": (QUALITY_GPT2, "high")}),
    ("gpt-image-2", "", "official", {"quality": (QUALITY_GPT2, "high")}),
])
def test_capabilities_per_family_and_channel(family, variant, channel, expected):
    caps = get_adapter(family).capabilities(variant, channel)
    assert settings_of(caps) == expected
    assert (caps.max_references, caps.max_prompt_chars, caps.max_count) == (16, 32000, 10)


@pytest.mark.parametrize("family", ["gpt-image-2.6", "gpt-image-2.5", "gpt-image-2"])
def test_only_4k_of_standard_is_upscaled(family):
    adapter = get_adapter(family)
    for channel in adapter.channels:
        limit = adapter.capabilities(adapter.variants[0], channel).max_pixels
        above = {size.tier for size in SIZE_OPTIONS if limit and size.width * size.height > limit}
        assert above == ({"4K UHD"} if channel == "standard" else set())


def test_gpt25_payload_has_no_complexity():
    [payload] = Gpt25Adapter().build_payloads(spec(family="gpt-image-2.5", variant="flare"))
    assert set(payload) == {"model", "prompt", "size", "n", "quality", "output_format"}
    assert payload["size"] == "1920x1088"
    assert payload["model"] == "gpt-image-2.5-flare"
    assert payload["output_format"] == "png"


def test_gpt25_standard_sends_one_task_per_image():
    def tasks(channel):
        return Gpt25Adapter().build_payloads(spec(family="gpt-image-2.5", variant="flare", channel=channel, count=3,
                                                  reference_urls=URLS))

    assert [payload["n"] for payload in tasks("standard")] == [1, 1, 1]
    assert tasks("standard") == [tasks("adobe")[0] | {"model": "gpt-image-2.5-flare", "n": 1}] * 3
    for channel in ("adobe", "official"):
        assert [payload["n"] for payload in tasks(channel)] == [3]


def test_gpt2_standard_sends_one_task_per_image():
    payloads = Gpt2Adapter().build_payloads(spec(family="gpt-image-2", variant="", count=3, reference_urls=URLS))
    assert payloads == [{"model": "gpt-image-2", "prompt": "A lighthouse at night, cinematic still", "size": "16:9",
                         "resolution": "2k", "image_urls": list(URLS)}] * 3


def test_gpt2_adobe_uses_n_and_quality():
    [payload] = Gpt2Adapter().build_payloads(spec(family="gpt-image-2", variant="", channel="adobe", count=3))
    assert payload == {"model": "gpt-image-2-adobe", "prompt": "A lighthouse at night, cinematic still",
                       "size": "16:9", "resolution": "2k", "n": 3, "quality": "high", "output_format": "png"}


def test_gpt2_official_has_no_output_format():
    [payload] = Gpt2Adapter().build_payloads(spec(family="gpt-image-2", variant="", channel="official"))
    assert payload["model"] == "gpt-image-2-official"
    assert "output_format" not in payload
    assert payload["quality"] == "high"


# Test jobs on 17.12.2026: "2k" at 16:9 delivered 2736x1536 (standard, official) and 2560x1440 (beta).
@pytest.mark.parametrize("aspect,tier,resolution", [
    ("16:9", "HD", "2k"), ("1:1", "1K", "1k"), ("4:3", "XGA", "1k"), ("16:9", "Full HD", "2k"),
    ("16:9", "QHD", "2k"), ("9:16", "QHD", "2k"), ("21:9", "Full HD", "2k"), ("1:1", "2K", "2k"),
    ("16:9", "4K UHD", "4k"),
])
def test_gpt2_resolution_covers_the_target(aspect, tier, resolution):
    assert gpt2_resolution(find_size(aspect, tier)) == resolution


@pytest.mark.parametrize("family,variant,channel,overrides,key", [
    ("gpt-image-2.6", "sunburst", "standard", {"prompt": "  "}, "error.prompt_empty"),
    ("gpt-image-2.6", "sunburst", "standard", {"prompt": "x" * 32001}, "error.prompt_too_long"),
    ("gpt-image-2.6", "sunburst", "standard",
     {"reference_urls": tuple(f"https://a.example/r{i}.png" for i in range(17))}, "error.too_many_references"),
    ("gpt-image-2.6", "sunburst", "standard", {"count": 11}, "error.count"),
    ("gpt-image-2.5", "flare", "standard", {"options": {"complexity": "high"}}, "error.option"),
    ("gpt-image-2", "", "adobe", {"options": {"quality": "max"}}, "error.option"),
])
def test_checked_options_errors(family, variant, channel, overrides, key):
    adapter = get_adapter(family)
    with pytest.raises(UserError) as error:
        adapter.build_payloads(spec(family=family, variant=variant, channel=channel, **overrides))
    assert error.value.key == key


def test_checked_options_merges_defaults():
    caps = Capabilities(max_references=2, max_prompt_chars=10, max_count=1,
                        settings=(Setting("style", ("plain", "fancy"), "plain"),))
    assert checked_options(caps, spec(prompt="short")) == {"style": "plain"}
    assert checked_options(caps, spec(prompt="short", options={"style": "fancy"})) == {"style": "fancy"}


def test_checked_options_refuses_references_for_a_model_without_references():
    caps = Capabilities(max_references=0, max_prompt_chars=100, max_count=1, settings=())
    assert checked_options(caps, spec()) == {}
    with pytest.raises(UserError) as error:
        checked_options(caps, spec(reference_urls=("https://a.example/r1.png",)))
    assert error.value.key == "error.no_references"


def test_checked_options_names_a_limit_of_one_reference_in_the_singular():
    caps = Capabilities(max_references=1, max_prompt_chars=100, max_count=1, settings=())
    with pytest.raises(UserError) as error:
        checked_options(caps, spec(reference_urls=("https://a.example/r1.png", "https://a.example/r2.png")))
    assert error.value.key == "error.too_many_references_one"


def test_stored_gpt26_job_builds_the_same_payload():
    [payload] = get_adapter("gpt-image-2.6").build_payloads(
        spec(variant="flare", count=2, options={"quality": "max", "complexity": "high"}))
    assert payload == {"model": "gpt-image-2.6-flare", "prompt": "A lighthouse at night, cinematic still",
                       "size": "1920x1088", "n": 2, "quality": "max", "complexity": "high", "output_format": "png"}
