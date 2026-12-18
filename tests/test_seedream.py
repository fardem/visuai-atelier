import pytest

from visuai_atelier.errors import UserError
from visuai_atelier.models import GenerationSpec, get_adapter
from visuai_atelier.models.seedream import lite_resolution
from visuai_atelier.models.sizes import find_size, fit_pixel_range

URLS = ("https://atelier.example.com/webtemp/t/ref-01.png", "https://atelier.example.com/webtemp/t/ref-02.png")
FAMILIES = ("doubao-seedream-5-5", "doubao-seedream-5-0-pro", "doubao-seedream-5-0-flash", "doubao-seedream-5-0-lite")
MB = 1024 * 1024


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


def test_fit_pixel_range_keeps_sizes_inside():
    assert fit_pixel_range(1920, 1080, 921_600, 4_624_220) == (1920, 1080)
    assert fit_pixel_range(1280, 720, 921_600, 4_624_220) == (1280, 720)  # exactly the minimum


def test_fit_pixel_range_scales_small_sizes_up():
    assert fit_pixel_range(1024, 768, 921_600, 4_624_220) == (1120, 832)
    assert fit_pixel_range(768, 1024, 921_600, 4_624_220) == (832, 1120)


def test_fit_pixel_range_scales_large_sizes_down():
    assert fit_pixel_range(3840, 2160, 921_600, 4_624_220) == (2864, 1600)
    assert fit_pixel_range(3840, 2160, 921_600, 8_294_400) == (3840, 2160)


@pytest.mark.parametrize("family", FAMILIES)
def test_seedream_model_ids(family):
    adapter = get_adapter(family)
    assert adapter.model_id("", "standard") == family
    with pytest.raises(UserError) as exc:
        adapter.model_id("", "official")
    assert exc.value.key == "error.model"


@pytest.mark.parametrize("family,expected", [
    ("doubao-seedream-5-5", (10, 32_000, 10, (), None)),
    ("doubao-seedream-5-0-pro", (10, 32_000, 10, (), 4_624_220)),
    ("doubao-seedream-5-0-flash", (10, 32_000, 10, (), 4_624_220)),
    ("doubao-seedream-5-0-lite", (14, 4_000, 10, (), None)),
])
def test_seedream_capabilities(family, expected):
    caps = get_adapter(family).capabilities("", "standard")
    assert (caps.max_references, caps.max_prompt_chars, caps.max_count, caps.settings, caps.max_pixels) == expected


def test_seedream_55_payload():
    payloads = get_adapter("doubao-seedream-5-5").build_payloads(
        spec("doubao-seedream-5-5", reference_urls=URLS, count=2))
    assert payloads == [{
        "model": "doubao-seedream-5-5",
        "prompt": "A lighthouse at night, cinematic still",
        "size": "1920x1080",
        "output_format": "png",
        "watermark": False,
        "image": list(URLS),
    }] * 2


@pytest.mark.parametrize("family", ["doubao-seedream-5-0-pro", "doubao-seedream-5-0-flash"])
def test_seedream_pro_and_flash_payload(family):
    payloads = get_adapter(family).build_payloads(spec(family, reference_urls=URLS))
    assert payloads == [{
        "model": family,
        "prompt": "A lighthouse at night, cinematic still",
        "size": "1920x1080",
        "output_format": "png",
        "watermark": False,
        "image_urls": list(URLS),
    }]


def test_seedream_without_references_sends_none():
    for family in FAMILIES:
        payload = get_adapter(family).build_payloads(spec(family))[0]
        assert "image" not in payload and "image_urls" not in payload


def test_seedream_xga_asks_for_minimum():
    payload = get_adapter("doubao-seedream-5-0-pro").build_payloads(
        spec("doubao-seedream-5-0-pro", target=find_size("4:3", "XGA")))[0]
    assert payload["size"] == "1120x832"


@pytest.mark.parametrize("family,size", [
    ("doubao-seedream-5-0-pro", "2864x1600"),
    ("doubao-seedream-5-0-flash", "2864x1600"),
    ("doubao-seedream-5-5", "3840x2160"),
])
def test_seedream_4k_uhd_stays_within_the_maximum(family, size):
    payload = get_adapter(family).build_payloads(spec(family, target=find_size("16:9", "4K UHD")))[0]
    assert payload["size"] == size


@pytest.mark.parametrize("aspect,tier,resolution", [
    ("16:9", "HD", "2K"),
    ("16:9", "Full HD", "2K"),
    ("16:9", "QHD", "2K"),
    ("16:9", "4K UHD", "3K"),
    ("1:1", "2K", "2K"),
])
def test_lite_resolution(aspect, tier, resolution):
    assert lite_resolution(find_size(aspect, tier)) == resolution


def test_lite_payload():
    payloads = get_adapter("doubao-seedream-5-0-lite").build_payloads(
        spec("doubao-seedream-5-0-lite", reference_urls=URLS, count=3))
    assert payloads == [{
        "model": "doubao-seedream-5-0-lite",
        "prompt": "A lighthouse at night, cinematic still",
        "size": "16:9",
        "resolution": "2K",
        "output_format": "png",
        "watermark": False,
        "image_urls": list(URLS),
    }] * 3


def test_lite_limits():
    adapter = get_adapter("doubao-seedream-5-0-lite")
    with pytest.raises(UserError) as exc:
        adapter.build_payloads(spec("doubao-seedream-5-0-lite", reference_urls=URLS * 7 + URLS[:1]))
    assert exc.value.key == "error.too_many_references"
    with pytest.raises(UserError) as exc:
        adapter.build_payloads(spec("doubao-seedream-5-0-lite", prompt="x" * 4_001))
    assert exc.value.key == "error.prompt_too_long"
    assert adapter.build_payloads(spec("doubao-seedream-5-0-lite", prompt="x" * 4_000))


@pytest.mark.parametrize("family,max_bytes,formats", [
    ("doubao-seedream-5-5", 30 * MB, None),
    ("doubao-seedream-5-0-pro", 10 * MB, None),
    ("doubao-seedream-5-0-flash", 30 * MB, None),
    ("doubao-seedream-5-0-lite", 10 * MB, ("png", "jpg")),
])
def test_seedream_reference_limits(family, max_bytes, formats):
    adapter = get_adapter(family)
    assert adapter.max_reference_bytes == max_bytes
    assert adapter.reference_formats == formats


@pytest.mark.parametrize("family,max_pixels", [
    ("doubao-seedream-5-5", None), ("doubao-seedream-5-0-pro", None), ("doubao-seedream-5-0-flash", None),
    ("doubao-seedream-5-0-lite", 36_000_000), ("minimax-h3-image", None), ("gpt-image-2.6", None),
    ("nano-banana-3", None)])
def test_reference_pixel_limits(family, max_pixels):
    assert get_adapter(family).max_reference_pixels == max_pixels
