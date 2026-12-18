from visuai_atelier.models import GenerationSpec, get_adapter
from visuai_atelier.models.sizes import find_size

URLS = ("https://atelier.example.com/webtemp/t/ref-01.png", "https://atelier.example.com/webtemp/t/ref-02.png")
PROMPT = "A lighthouse at night, cinematic still"


def spec(**overrides) -> GenerationSpec:
    values = {
        "family": "kling-image-4-0",
        "variant": "",
        "channel": "standard",
        "prompt": PROMPT,
        "reference_urls": (),
        "target": find_size("16:9", "QHD"),
        "options": {},
        "count": 1,
    }
    values.update(overrides)
    return GenerationSpec(**values)


def build(**overrides):
    return get_adapter("kling-image-4-0").build_payloads(spec(**overrides))


def test_kling_payload():
    assert build(reference_urls=URLS, count=3) == [{
        "model": "kling-image-4-0",
        "contents": [{"type": "prompt", "text": PROMPT},
                     {"type": "refer_image", "url": URLS[0]},
                     {"type": "refer_image", "url": URLS[1]}],
        "settings": {"resolution": "2k", "aspect_ratio": "16:9", "n": 3},
        "options": {"watermark_info": {"enabled": False}}}]


def test_kling_without_references_has_only_the_prompt():
    assert build()[0]["contents"] == [{"type": "prompt", "text": PROMPT}]


def test_kling_4k_uhd_takes_4k():
    assert build(target=find_size("16:9", "4K UHD"))[0]["settings"]["resolution"] == "4k"


def test_kling_1_1_2k_takes_2k():
    payload = build(target=find_size("1:1", "2K"))[0]
    assert payload["settings"]["resolution"] == "2k"
    assert payload["settings"]["aspect_ratio"] == "1:1"


def test_kling_21_9():
    assert build(target=find_size("21:9", "Full HD"))[0]["settings"]["aspect_ratio"] == "21:9"


def test_kling_takes_png_and_jpeg_references_only():
    assert get_adapter("kling-image-4-0").reference_formats == ("png", "jpg")


def test_kling_capabilities():
    caps = get_adapter("kling-image-4-0").capabilities("", "standard")
    assert (caps.max_references, caps.max_prompt_chars, caps.max_count, caps.settings, caps.max_pixels) == (
        10, 21_000, 9, (), None)
