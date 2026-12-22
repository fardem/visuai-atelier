"""Muse Image 2 on reAPI: exact sizes, one image per task."""

import pytest

from visuai_atelier.errors import UserError
from visuai_atelier.models import GenerationSpec, get_adapter
from visuai_atelier.models.sizes import SIZE_OPTIONS, find_size

URL = "https://atelier.example.com/webtemp/x/ref-{}.png"


def payloads(size=("16:9", "Full HD"), references=0, count=1, prompt="A harbour"):
    spec = GenerationSpec(family="muse-image-2", variant="", channel="standard", prompt=prompt,
                          reference_urls=tuple(URL.format(i) for i in range(references)), target=find_size(*size),
                          options={}, count=count)
    return get_adapter("muse-image-2").build_payloads(spec)


def test_payload():
    assert payloads(("4:3", "XGA")) == [{"model": "muse-image-2", "prompt": "A harbour", "resolution": "1024x768"}]
    assert payloads(references=2, count=2) == [
        {"model": "muse-image-2", "prompt": "A harbour", "resolution": "1920x1088",
         "image_urls": [URL.format(0), URL.format(1)]}] * 2


def test_every_size_is_within_the_limits():
    for option in SIZE_OPTIONS:
        (payload,) = payloads((option.aspect, option.tier))
        width, height = map(int, payload["resolution"].split("x"))
        assert width % 16 == height % 16 == 0 and 262_144 <= width * height <= 4_608_000
        if option.tier != "4K UHD":
            assert width >= option.width and height >= option.height  # cropped, not enlarged


def test_limits():
    caps = get_adapter("muse-image-2").capabilities("", "standard")
    assert (caps.max_references, caps.max_count, caps.max_pixels) == (10, 10, 4_608_000)
    for changes in ({"references": 11}, {"count": 11}, {"prompt": "x" * 32_001}):
        with pytest.raises(UserError):
            payloads(**changes)
