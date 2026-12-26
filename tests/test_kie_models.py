"""kie.ai models: payload, size level and estimate per model."""

import pytest

from visuai_atelier.errors import UserError
from visuai_atelier.kie.prices import LISTED, credits_for
from visuai_atelier.models import GenerationSpec, get_adapter, services_with
from visuai_atelier.models.catalog import GROUPS, PROVIDERS, VIDEO_PROVIDERS
from visuai_atelier.models.sizes import SIZE_OPTIONS, find_size

URL = "https://atelier.example.com/webtemp/x/ref-{}.png"
FULL_HD = ("16:9", "Full HD")
CATALOG = [model for provider in PROVIDERS for model in provider.models]
ON_KIE = [model for model in CATALOG if "kie" in services_with(model.family, model.variant)]


def payloads(family, variant="", size=FULL_HD, references=0, count=1, prompt="A harbour at night", **options):
    spec = GenerationSpec(family=family, variant=variant, channel="standard", prompt=prompt,
                          reference_urls=tuple(URL.format(i) for i in range(references)), target=find_size(*size),
                          options=options, count=count)
    return get_adapter(family, "kie").build_payloads(spec)


def test_models_missing_on_kie():
    assert len(ON_KIE) == 23
    assert [model.key for model in CATALOG if model not in ON_KIE] == ["minimax-h3-image:highspeed", "z-image-pro",
                                                                            "flux-3.1-image", "muse-image-2"]


def test_seedance_is_not_at_kie():
    assert services_with("seedance-2.6", "") == services_with("seedance-2.5", "") == ["reapi", "beatapi"]


def test_every_model_belongs_to_a_group():
    keys = {key for key, _, _ in GROUPS}
    models = [*CATALOG, *(model for provider in VIDEO_PROVIDERS for model in provider.models)]
    assert {model.group for model in models} == keys and len(keys) == 19


def follows_a_change(payload: dict) -> bool:
    """Whether twice the price in the list doubles the estimate; that of GPT Image 2.6 is not in the list."""
    changed = credits_for(payload["model"], payload["input"], {key: 2 * credits for key, credits in LISTED.items()})
    factor = 1 if payload["model"].startswith("gpt-image-2-6/") else 2
    return changed == pytest.approx(factor * credits_for(payload["model"], payload["input"]), abs=0.011)


@pytest.mark.parametrize("model", ON_KIE, ids=lambda model: model.key)
def test_every_model_and_size_has_a_payload_and_a_price(model):
    limit = get_adapter(model.family, "kie").capabilities(model.variant, "standard").max_references
    for option in SIZE_OPTIONS:
        for references in {0, min(limit, 1), limit}:
            for payload in payloads(model.family, model.variant, (option.aspect, option.tier), references, count=2):
                assert set(payload) == {"model", "input"}
                assert credits_for(payload["model"], payload["input"]) > 0
                assert follows_a_change(payload)


@pytest.mark.parametrize("family,variant,references,model,fields,credits", [
    ("gpt-image-2.6", "sunburst", 0, "gpt-image-2-6/sunburst-text-to-image",
     {"aspect_ratio": "16:9", "resolution": "2K", "quality": "max", "complexity": "high", "output_format": "png"}, 30.61),
    ("gpt-image-2.6", "flare", 2, "gpt-image-2-6/flare-image-to-image",
     {"aspect_ratio": "16:9", "resolution": "2K", "quality": "max", "complexity": "high", "output_format": "png",
      "input_urls": [URL.format(0), URL.format(1)]}, 35.01),
    ("gpt-image-2.5", "flare", 1, "gpt-image-2-5-flare-image-to-image",
     {"aspect_ratio": "16:9", "resolution": "2K", "input_urls": [URL.format(0)]}, 10),
    ("gpt-image-2", "", 0, "gpt-image-2-text-to-image", {"aspect_ratio": "16:9", "resolution": "2K"}, 10),
    ("nano-banana-3", "", 1, "nano-banana-3",
     {"aspect_ratio": "16:9", "resolution": "2K", "output_format": "png", "image_input": [URL.format(0)]}, 6),
    ("nano-banana-2-lite", "", 0, "nano-banana-2-lite", {"aspect_ratio": "16:9"}, 4),
    ("doubao-seedream-5-5", "", 1, "seedream/5-5-image-to-image",
     {"aspect_ratio": "16:9", "size": "1.5K", "output_format": "png", "image_urls": [URL.format(0)]}, 5.04),
    ("doubao-seedream-5-0-pro", "", 3, "seedream/5-pro-image-to-image",
     {"aspect_ratio": "16:9", "quality": "high", "output_format": "png",
      "image_urls": [URL.format(i) for i in range(3)]}, 15),
    ("doubao-seedream-5-0-lite", "", 0, "seedream/5-lite-text-to-image",
     {"aspect_ratio": "16:9", "quality": "basic", "output_format": "png"}, 5.5),
    ("minimax-h3-image", "", 1, "minimax-h3/image-edit",
     {"width": 1920, "height": 1080, "expand_prompt": True, "output_format": "png", "image_urls": [URL.format(0)]}, 2.3),
    ("qwen-image-3.0", "pro", 0, "qwen3/pro-text-to-image",
     {"image_size": "16:9", "resolution": "2K", "prompt_extend": False, "output_format": "png"}, 12),
    ("qwen-image-2.1", "", 1, "qwen2-1/image-to-image",
     {"aspect_ratio": "16:9", "resolution": "2K", "enhance_prompt": True, "output_format": "png",
      "image_urls": [URL.format(0)]}, 8),
    ("qwen-image-2", "", 1, "qwen2/image-edit",
     {"image_size": "16:9", "output_format": "png", "image_url": [URL.format(0)]}, 5.6),
    ("z-image", "", 0, "z-image", {"aspect_ratio": "16:9"}, 0.8),
])
def test_payload_and_price(family, variant, references, model, fields, credits):
    [payload] = payloads(family, variant, references=references)
    assert payload == {"model": model, "input": {"prompt": "A harbour at night", **fields}}
    assert credits_for(model, payload["input"]) == credits


def test_wan_sends_the_count_and_drops_what_references_exclude():
    [plain] = payloads("wan2.7-image", "pro", ("16:9", "4K UHD"), count=2, thinking_mode="off")
    assert plain == {"model": "wan/2-7-image-pro", "input": {
        "prompt": "A harbour at night", "watermark": False, "aspect_ratio": "16:9", "thinking_mode": False,
        "resolution": "4K", "n": 2}}
    assert credits_for(plain["model"], plain["input"]) == 24
    [edit] = payloads("wan2.7-image", "pro", ("16:9", "4K UHD"), references=1)
    assert edit["input"] == {"prompt": "A harbour at night", "watermark": False, "aspect_ratio": "16:9",
                             "resolution": "2K", "input_urls": [URL.format(0)], "n": 1}


def test_kling_sends_all_images_in_one_task():
    [payload] = payloads("kling-image-4-0", references=1, count=3)
    assert payload["input"]["count"] == 3 and payload["input"]["resolution"] == "2k"
    assert credits_for(payload["model"], payload["input"]) == 34.4


def test_other_models_send_one_task_per_image():
    assert len(payloads("nano-banana-3", count=4)) == 4


@pytest.mark.parametrize("size,tier", [(("16:9", "HD"), "1K"), (("16:9", "Full HD"), "2K"), (("16:9", "QHD"), "4K"),
                                       (("4:3", "XGA"), "1K"), (("4:3", "QXGA"), "2K"), (("9:16", "QHD"), "4K"),
                                       (("1:1", "2K"), "2K"), (("21:9", "Full HD"), "2K")])
def test_gpt_level_covers_both_edges(size, tier):
    assert payloads("gpt-image-2.6", "flare", size)[0]["input"]["resolution"] == tier


@pytest.mark.parametrize("size,tier", [(("16:9", "HD"), "1K"), (("16:9", "QHD"), "2K"), (("1:1", "2K"), "2K"),
                                       (("16:9", "4K UHD"), "4K")])
def test_level_of_the_older_gpt_models(size, tier):
    for family, variant in (("gpt-image-2.5", "flare"), ("gpt-image-2", "")):
        assert payloads(family, variant, size)[0]["input"]["resolution"] == tier


def test_automatic_quality_has_no_price():
    [payload] = payloads("gpt-image-2.6", "flare", quality="auto")
    assert credits_for(payload["model"], payload["input"]) is None


def test_limits_are_checked():
    with pytest.raises(UserError):
        payloads("qwen-image-3.0", references=4)
    with pytest.raises(UserError):
        payloads("gpt-image-2.5", "flare", quality="max")
    with pytest.raises(UserError):
        payloads("minimax-h3-image", "highspeed")
