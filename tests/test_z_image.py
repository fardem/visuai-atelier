import pytest

from visuai_atelier.errors import UserError
from visuai_atelier.models import GenerationSpec, get_adapter
from visuai_atelier.models.qwen import PROMPT_ENHANCEMENT_OFF
from visuai_atelier.models.sizes import find_size

URL = "https://atelier.example.com/webtemp/t/ref-01.png"
PROMPT = "A lighthouse at night, cinematic still"


def spec(family, **overrides) -> GenerationSpec:
    values = {
        "family": family,
        "variant": "",
        "channel": "standard",
        "prompt": PROMPT,
        "reference_urls": (),
        "target": find_size("16:9", "Full HD"),
        "options": {},
        "count": 1,
    }
    values.update(overrides)
    return GenerationSpec(**values)


def test_z_image_one_task_per_image():
    payloads = get_adapter("z-image").build_payloads(spec("z-image", count=2))
    assert payloads == [{"model": "z-image", "prompt": PROMPT, "aspect_ratio": "16:9"}] * 2


def test_z_image_21_9_asks_16_9():
    payloads = get_adapter("z-image").build_payloads(spec("z-image", target=find_size("21:9", "Full HD")))
    assert payloads[0]["aspect_ratio"] == "16:9"


def test_z_image_pro_exact_pixels():
    payloads = get_adapter("z-image-pro").build_payloads(spec("z-image-pro"))
    assert payloads == [{"model": "z-image-pro", "prompt": PROMPT, "width": 1920, "height": 1080,
                         "prompt_extend": False}]


def test_z_image_pro_4k_capped():
    payloads = get_adapter("z-image-pro").build_payloads(
        spec("z-image-pro", target=find_size("16:9", "4K UHD")))
    assert (payloads[0]["width"], payloads[0]["height"]) == (2560, 1440)


def test_z_image_pro_prompt_enhancement_on():
    payloads = get_adapter("z-image-pro").build_payloads(
        spec("z-image-pro", options={"prompt_enhancement": "on"}))
    assert payloads[0]["prompt_extend"] is True


@pytest.mark.parametrize("family", ["z-image", "z-image-pro"])
def test_z_image_refuses_references(family):
    with pytest.raises(UserError) as exc:
        get_adapter(family).build_payloads(spec(family, reference_urls=(URL,)))
    assert exc.value.key == "error.no_references"


@pytest.mark.parametrize("family", ["z-image", "z-image-pro"])
def test_z_image_rejects_unknown_variant(family):
    with pytest.raises(UserError) as exc:
        get_adapter(family).build_payloads(spec(family, variant="pro"))
    assert exc.value.key == "error.model"


def test_z_image_capabilities():
    plain = get_adapter("z-image").capabilities("", "standard")
    pro = get_adapter("z-image-pro").capabilities("", "standard")
    assert (plain.max_references, plain.max_prompt_chars, plain.max_count, plain.settings, plain.max_pixels) == (
        0, 1_000, 10, (), 921_600)
    assert (pro.max_references, pro.max_prompt_chars, pro.max_count, pro.settings, pro.max_pixels) == (
        0, 32_000, 10, (PROMPT_ENHANCEMENT_OFF,), 6_553_600)
