import pytest

from visuai_atelier.errors import UserError
from visuai_atelier.models import GenerationSpec, get_adapter
from visuai_atelier.models.sizes import find_size
from visuai_atelier.models.wan import THINKING_MODE

URLS = ("https://atelier.example.com/webtemp/t/ref-01.png", "https://atelier.example.com/webtemp/t/ref-02.png")
PROMPT = "A lighthouse at night, cinematic still"


def spec(**overrides) -> GenerationSpec:
    values = {
        "family": "wan2.7-image",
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


def build(**overrides):
    return get_adapter("wan2.7-image").build_payloads(spec(**overrides))


def test_wan_payload():
    assert build(reference_urls=URLS, count=2) == [{
        "model": "wan2.7-image", "prompt": PROMPT, "size": "1920*1080", "n": 2, "watermark": False,
        "thinking_mode": True, "image_urls": list(URLS)}]


def test_wan_without_references_has_no_image_urls():
    assert "image_urls" not in build()[0]


def test_wan_pro_4k_without_references():
    payloads = build(variant="pro", target=find_size("16:9", "4K UHD"))
    assert payloads[0]["model"] == "wan2.7-image-pro"
    assert payloads[0]["size"] == "3840*2160"


def test_wan_pro_4k_with_reference_stays_at_2k_pixels():
    payloads = build(variant="pro", reference_urls=URLS[:1], target=find_size("16:9", "4K UHD"))
    assert payloads[0]["size"] == "2720*1536"


def test_wan_standard_4k():
    assert build(target=find_size("16:9", "4K UHD"))[0]["size"] == "2720*1536"


def test_wan_xga_unchanged():
    assert build(target=find_size("4:3", "XGA"))[0]["size"] == "1024*768"


def test_wan_thinking_off():
    assert build(options={"thinking_mode": "off"})[0]["thinking_mode"] is False


def test_wan_too_many_references():
    with pytest.raises(UserError) as exc:
        build(reference_urls=URLS * 5)
    assert exc.value.key == "error.too_many_references"


def test_wan_rejects_unknown_variant():
    with pytest.raises(UserError) as exc:
        build(variant="max")
    assert exc.value.key == "error.model"


@pytest.mark.parametrize("variant", ["", "pro"])
def test_wan_capabilities(variant):
    caps = get_adapter("wan2.7-image").capabilities(variant, "standard")
    assert (caps.max_references, caps.max_prompt_chars, caps.max_count, caps.settings, caps.max_pixels) == (
        9, 5000, 4, (THINKING_MODE,), 4_194_304)
