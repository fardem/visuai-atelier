import pytest

from visuai_atelier.errors import UserError
from visuai_atelier.i18n import Translator
from visuai_atelier.models import GenerationSpec, get_adapter
from visuai_atelier.models.minimax import PROMPT_ENHANCEMENT
from visuai_atelier.models.sizes import find_size

URLS = ("https://atelier.example.com/webtemp/t/ref-01.png", "https://atelier.example.com/webtemp/t/ref-02.png")
FAMILY = "minimax-h3-image"


def spec(**overrides) -> GenerationSpec:
    values = {
        "family": FAMILY,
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


@pytest.mark.parametrize("variant,model_id", [("", "minimax-h3-image"), ("highspeed", "minimax-h3-image-highspeed")])
def test_minimax_model_ids(variant, model_id):
    assert get_adapter(FAMILY).model_id(variant, "standard") == model_id


@pytest.mark.parametrize("variant,channel", [("turbo", "standard"), ("", "official")])
def test_minimax_rejects_unknown_variant_or_channel(variant, channel):
    with pytest.raises(UserError) as exc:
        get_adapter(FAMILY).model_id(variant, channel)
    assert exc.value.key == "error.model"


@pytest.mark.parametrize("variant", ["", "highspeed"])
def test_minimax_capabilities(variant):
    caps = get_adapter(FAMILY).capabilities(variant, "standard")
    assert (caps.max_references, caps.max_prompt_chars, caps.max_count, caps.settings, caps.max_pixels) == (
        16, 32_000, 10, (PROMPT_ENHANCEMENT,), None)
    assert (PROMPT_ENHANCEMENT.name, PROMPT_ENHANCEMENT.values, PROMPT_ENHANCEMENT.default) == (
        "prompt_enhancement", ("on", "off"), "on")


def test_minimax_payload_one_task_for_all_images():
    payloads = get_adapter(FAMILY).build_payloads(spec(reference_urls=URLS, count=3))
    assert payloads == [{
        "model": "minimax-h3-image",
        "prompt": "A lighthouse at night, cinematic still",
        "size": "1920x1080",
        "n": 3,
        "output_format": "png",
        "aigc_watermark": False,
        "disable_prompt_enhanced": False,
        "images": [{"image_url": URLS[0]}, {"image_url": URLS[1]}],
    }]


def test_minimax_prompt_enhancement_off():
    payload = get_adapter(FAMILY).build_payloads(
        spec(variant="highspeed", options={"prompt_enhancement": "off"}, count=3))[0]
    assert payload["model"] == "minimax-h3-image-highspeed"
    assert payload["disable_prompt_enhanced"] is True
    assert payload["n"] == 3
    assert "prompt_enhancement" not in payload


def test_minimax_rejects_unknown_prompt_enhancement():
    with pytest.raises(UserError) as exc:
        get_adapter(FAMILY).build_payloads(spec(options={"prompt_enhancement": "maybe"}))
    assert exc.value.key == "error.option"


def test_minimax_without_references_sends_no_images():
    assert "images" not in get_adapter(FAMILY).build_payloads(spec())[0]


def test_minimax_xga_is_sent_exactly():
    assert get_adapter(FAMILY).build_payloads(spec(target=find_size("4:3", "XGA")))[0]["size"] == "1024x768"


def test_minimax_reference_limits():
    adapter = get_adapter(FAMILY)
    assert adapter.max_reference_bytes == 30 * 1024 * 1024
    assert adapter.reference_formats is None


@pytest.mark.parametrize("lang,label", [("en", "Prompt enhancement"), ("de", "Prompt-Verbesserung"),
                                        ("tr", "Prompt iyileştirme")])
def test_prompt_enhancement_label(lang, label):
    assert Translator().t(lang, "generate.prompt_enhancement") == label


def test_prompt_enhancement_keeps_its_hint():
    assert PROMPT_ENHANCEMENT.hint == "generate.prompt_enhancement_hint"


def test_minimax_enhancement_off_with_references_refused():
    # Measured 18.12.2026: MiniMax rejects disable_prompt_enhanced with reference images (error 80007).
    with pytest.raises(UserError) as exc:
        get_adapter(FAMILY).build_payloads(spec(reference_urls=URLS, options={"prompt_enhancement": "off"}))
    assert exc.value.key == "error.enhancement_with_references"


def test_minimax_enhancement_on_with_references_allowed():
    payload = get_adapter(FAMILY).build_payloads(spec(reference_urls=URLS, options={"prompt_enhancement": "on"}))[0]
    assert payload["disable_prompt_enhanced"] is False


@pytest.mark.parametrize("lang,text", [
    ("en", "Prompt enhancement can only be turned off without reference images."),
    ("de", "Die Prompt-Verbesserung lässt sich nur ohne Referenzbilder ausschalten."),
    ("tr", "Prompt iyileştirme yalnızca referans görsel olmadan kapatılabilir.")])
def test_enhancement_with_references_message(lang, text):
    assert Translator().t(lang, "error.enhancement_with_references") == text
