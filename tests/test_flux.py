import pytest

from visuai_atelier.errors import UserError
from visuai_atelier.kie.prices import credits_for
from visuai_atelier.models import GenerationSpec, get_adapter
from visuai_atelier.models.sizes import SIZE_OPTIONS, find_size

URL = "https://atelier.example.com/webtemp/x/ref-{}.png"


def payloads(service, family, size=("16:9", "Full HD"), references=0, count=1, **options):
    spec = GenerationSpec(family=family, variant="", channel="standard", prompt="A harbour",
                          reference_urls=tuple(URL.format(i) for i in range(references)), target=find_size(*size),
                          options=options, count=count)
    return get_adapter(family, service).build_payloads(spec)


def test_flux_2_pro_on_reapi():
    assert payloads("reapi", "flux-2-pro", references=1, count=2) == [
        {"model": "flux-2-pro", "prompt": "A harbour", "width": 1920, "height": 1088, "output_format": "png",
         "image_urls": [URL.format(0)]}] * 2
    for option in SIZE_OPTIONS:
        (payload,) = payloads("reapi", "flux-2-pro", (option.aspect, option.tier))
        assert payload["width"] % 16 == payload["height"] % 16 == 0
        assert payload["width"] * payload["height"] <= 4 * 1024 * 1024


def test_flux_3_1_image():
    assert payloads("reapi", "flux-3.1-image", references=1, count=2) == [
        {"model": "flux-3.1-image", "prompt": "A harbour", "size": "1920x1080", "output_format": "png",
         "image_urls": [URL.format(0)]}] * 2
    (payload,) = payloads("reapi", "flux-3.1-image", ("21:9", "Full HD"))
    assert payload == {"model": "flux-3.1-image", "prompt": "A harbour", "size": "2560x1080", "output_format": "png"}
    with pytest.raises(UserError):
        payloads("reapi", "flux-3.1-image", references=11)


def test_flux_on_kie():
    (pro,) = payloads("kie", "flux-2-pro", ("21:9", "Full HD"), references=2)
    assert pro["model"] == "flux-2/pro-image-to-image" and credits_for(pro["model"], pro["input"]) == 7
    assert pro["input"] == {"prompt": "A harbour", "aspect_ratio": "16:9", "resolution": "2K",
                            "input_urls": [URL.format(0), URL.format(1)]}
    (klein,) = payloads("kie", "flux-3-klein", count=3, prompt_enhancement="off")
    assert klein == {"model": "flux-3/klein-text-to-image", "input": {
        "prompt": "A harbour", "aspect_ratio": "16:9", "resolution": "2K", "enhance_prompt": False,
        "output_format": "png", "num_images": 3}}
    assert credits_for(klein["model"], klein["input"]) == 7.5
