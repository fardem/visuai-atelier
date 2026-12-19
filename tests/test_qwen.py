import pytest

from visuai_atelier.errors import UserError
from visuai_atelier.i18n import Translator
from visuai_atelier.models import GenerationSpec, get_adapter
from visuai_atelier.models.qwen import PROMPT_EXTEND_OFF, PROMPT_EXTEND_ON
from visuai_atelier.models.sizes import find_size

URLS = ("https://atelier.example.com/webtemp/t/ref-01.png", "https://atelier.example.com/webtemp/t/ref-02.png")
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


def test_qwen3_payload_exact_pixels_one_task():
    payloads = get_adapter("qwen-image-3.0").build_payloads(spec("qwen-image-3.0", variant="pro",
                                                                 reference_urls=URLS, count=3))
    assert payloads == [{"model": "qwen-image-3.0-pro", "prompt": PROMPT, "size": "1920*1080", "n": 3,
                         "prompt_extend": False, "image_urls": list(URLS)}]


def test_qwen3_caps_4k_to_2560_edges():
    payloads = get_adapter("qwen-image-3.0").build_payloads(
        spec("qwen-image-3.0", target=find_size("16:9", "4K UHD")))
    assert payloads[0]["size"] == "2560*1440"


def test_qwen3_without_references_has_no_image_urls():
    payloads = get_adapter("qwen-image-3.0").build_payloads(spec("qwen-image-3.0"))
    assert "image_urls" not in payloads[0]
    assert payloads[0]["model"] == "qwen-image-3.0"


def test_qwen3_prompt_extend_on():
    payloads = get_adapter("qwen-image-3.0").build_payloads(
        spec("qwen-image-3.0", options={"prompt_extend": "on"}))
    assert payloads[0]["prompt_extend"] is True


def test_qwen3_too_many_references():
    with pytest.raises(UserError) as exc:
        get_adapter("qwen-image-3.0").build_payloads(
            spec("qwen-image-3.0", reference_urls=URLS + URLS))
    assert exc.value.key == "error.too_many_references"


def test_qwen3_rejects_unknown_variant():
    with pytest.raises(UserError) as exc:
        get_adapter("qwen-image-3.0").model_id("turbo", "standard")
    assert exc.value.key == "error.model"


def test_qwen21_one_task_per_image_with_level():
    payloads = get_adapter("qwen-image-2.1").build_payloads(
        spec("qwen-image-2.1", reference_urls=URLS[:1], count=2))
    expected = {"model": "qwen-image-2.1", "prompt": PROMPT, "aspect_ratio": "16:9", "resolution": "2K",
                "output_format": "png", "enhance_prompt": True, "image_urls": [URLS[0]]}
    assert payloads == [expected, expected]


def test_qwen21_hd_takes_1k():
    payloads = get_adapter("qwen-image-2.1").build_payloads(
        spec("qwen-image-2.1", target=find_size("16:9", "HD")))
    assert payloads[0]["resolution"] == "1K"
    assert "image_urls" not in payloads[0]


def test_qwen21_keeps_21_9():
    payloads = get_adapter("qwen-image-2.1").build_payloads(
        spec("qwen-image-2.1", target=find_size("21:9", "Full HD")))
    assert payloads[0]["aspect_ratio"] == "21:9"


def test_qwen21_enhancement_off():
    payloads = get_adapter("qwen-image-2.1").build_payloads(
        spec("qwen-image-2.1", options={"prompt_extend": "off"}))
    assert payloads[0]["enhance_prompt"] is False


def test_qwen2_payload_with_reference():
    payloads = get_adapter("qwen-image-2").build_payloads(
        spec("qwen-image-2", reference_urls=URLS[:1], target=find_size("21:9", "Full HD")))
    assert payloads == [{"model": "qwen-image-2", "prompt": PROMPT, "image_size": "21:9",
                         "output_format": "png", "image_url": URLS[0]}]


def test_qwen2_21_9_without_reference_asks_16_9():
    payloads = get_adapter("qwen-image-2").build_payloads(
        spec("qwen-image-2", target=find_size("21:9", "Full HD")))
    assert payloads[0]["image_size"] == "16:9"
    assert "image_url" not in payloads[0]


def test_qwen2_two_references_refused():
    with pytest.raises(UserError) as exc:
        get_adapter("qwen-image-2").build_payloads(spec("qwen-image-2", reference_urls=URLS))
    assert exc.value.key == "error.too_many_references_one"


def test_qwen2_count_one_task_each():
    assert len(get_adapter("qwen-image-2").build_payloads(spec("qwen-image-2", count=3))) == 3


@pytest.mark.parametrize("family,variant,expected", [
    ("qwen-image-3.0", "", (3, 20_000, 6, (PROMPT_EXTEND_OFF,), 6_553_600, 10 * 1024 * 1024, None)),
    ("qwen-image-3.0", "pro", (3, 20_000, 6, (PROMPT_EXTEND_OFF,), 6_553_600, 10 * 1024 * 1024, None)),
    ("qwen-image-2.1", "", (10, 5_000, 10, (PROMPT_EXTEND_ON,), 4_227_072, 30 * 1024 * 1024, 25_000_000)),
    ("qwen-image-2", "", (1, 800, 10, (), 2_073_600, 10 * 1024 * 1024, None)),
])
def test_qwen_capabilities(family, variant, expected):
    adapter = get_adapter(family)
    caps = adapter.capabilities(variant, "standard")
    assert (caps.max_references, caps.max_prompt_chars, caps.max_count, caps.settings, caps.max_pixels,
            adapter.max_reference_bytes, adapter.max_reference_pixels) == expected
    assert adapter.reference_formats is None


def test_qwen_prompt_extend_settings():
    assert (PROMPT_EXTEND_OFF.name, PROMPT_EXTEND_OFF.values, PROMPT_EXTEND_OFF.default,
            PROMPT_EXTEND_OFF.hint) == ("prompt_extend", ("on", "off"), "off",
                                        "generate.prompt_enhancement_hint_plain")
    assert PROMPT_EXTEND_ON.default == "on"


@pytest.mark.parametrize("lang", ["en", "de", "tr"])
def test_prompt_extend_has_the_prompt_enhancement_label(lang):
    t = Translator().t
    assert t(lang, "generate.prompt_extend") == t(lang, "generate.prompt_enhancement")
