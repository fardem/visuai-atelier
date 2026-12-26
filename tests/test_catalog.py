import pytest

from tests.fake_models import use_small_model
from visuai_atelier.errors import UserError
from visuai_atelier.models import GenerationSpec, get_adapter, kind_of, services_with
from visuai_atelier.models.catalog import DEFAULT_MODEL, PROVIDERS, VIDEO_PROVIDERS, model_by_key, resolve_choice
from visuai_atelier.models.sizes import SIZE_OPTIONS


def test_openai_models_in_order():
    assert [provider.key for provider in PROVIDERS] == ["openai", "google", "bytedance", "minimax", "alibaba", "kuaishou",
                                                         "bfl", "meta"]
    openai = PROVIDERS[0]
    assert openai.label == "OpenAI"
    assert [(m.key, m.label) for m in openai.models] == [
        ("gpt-image-2.6:sunburst", "GPT Image 2.6 Sunburst"),
        ("gpt-image-2.6:flare", "GPT Image 2.6 Flare"),
        ("gpt-image-2.5:sunburst", "GPT Image 2.5 Sunburst"),
        ("gpt-image-2.5:flare", "GPT Image 2.5 Flare"),
        ("gpt-image-2", "GPT Image 2"),
    ]
    assert DEFAULT_MODEL == "gpt-image-2.6:sunburst"


def test_google_models_in_order():
    google = PROVIDERS[1]
    assert (google.key, google.label) == ("google", "Google")
    assert [(m.key, m.label) for m in google.models] == [
        ("nano-banana-3", "Nano Banana 3"),
        ("nano-banana-2.1", "Nano Banana 2.1"),
        ("nano-banana-2-lite", "Nano Banana 2 Lite"),
    ]


def test_bytedance_models_in_order():
    bytedance = PROVIDERS[2]
    assert (bytedance.key, bytedance.label) == ("bytedance", "ByteDance")
    assert [(m.key, m.label) for m in bytedance.models] == [
        ("doubao-seedream-5-5", "Seedream 5.5"),
        ("doubao-seedream-5-0-pro", "Seedream 5.0 Pro"),
        ("doubao-seedream-5-0-flash", "Seedream 5.0 Flash"),
        ("doubao-seedream-5-0-lite", "Seedream 5.0 Lite"),
    ]


def test_minimax_models_in_order():
    minimax = PROVIDERS[3]
    assert (minimax.key, minimax.label) == ("minimax", "MiniMax")
    assert [(m.key, m.label) for m in minimax.models] == [
        ("minimax-h3-image", "MiniMax H3"),
        ("minimax-h3-image:highspeed", "MiniMax H3 Highspeed"),
    ]


def test_alibaba_models_in_order():
    alibaba = PROVIDERS[4]
    assert (alibaba.key, alibaba.label) == ("alibaba", "Alibaba")
    assert [(m.key, m.label) for m in alibaba.models] == [
        ("qwen-image-3.0:pro", "Qwen Image 3.0 Pro"),
        ("qwen-image-3.0", "Qwen Image 3.0"),
        ("qwen-image-2.1", "Qwen Image 2.1"),
        ("qwen-image-2", "Qwen Image 2"),
        ("wan2.7-image:pro", "Wan 2.7 Image Pro"),
        ("wan2.7-image", "Wan 2.7 Image"),
        ("z-image-pro", "Z-Image Pro"),
        ("z-image", "Z-Image"),
    ]


def test_kuaishou_models_in_order():
    kuaishou = PROVIDERS[5]
    assert (kuaishou.key, kuaishou.label) == ("kuaishou", "Kuaishou")
    assert [(m.key, m.label) for m in kuaishou.models] == [("kling-image-4-0", "Kling Image 4")]


def test_every_catalog_model_has_an_adapter():
    for kind, providers in (("image", PROVIDERS), ("video", VIDEO_PROVIDERS)):
        for model in (model for provider in providers for model in provider.models):
            assert services_with(model.family, model.variant)
            for service in services_with(model.family, model.variant):
                adapter = get_adapter(model.family, service)
                assert kind_of(adapter) == kind
                assert model.variant in adapter.variants
                assert adapter.channels
                for channel in adapter.channels:
                    adapter.capabilities(model.variant, channel)


def test_flux_models_in_order():
    assert [(m.key, m.label) for m in PROVIDERS[6].models] == [
        ("flux-3.1-image", "FLUX 3.1 Image"), ("flux-3-klein", "FLUX 3 Klein"), ("flux-2-pro", "FLUX.2 Pro")]


def test_models_of_meta_vidu_and_xai():
    assert [(m.key, m.label) for m in PROVIDERS[7].models] == [("muse-image-2", "Muse Image 2")]
    assert [(p.key, p.label, [(m.key, m.label, m.group) for m in p.models]) for p in VIDEO_PROVIDERS[-3:]] == [
        ("meta", "Meta", [("muse-video-2", "Muse Video 2", "muse-video")]),
        ("vidu", "Vidu", [("vidu-q4", "Vidu Q4", "vidu")]),
        ("xai", "xAI", [("grok-imagine-video-1.5", "Grok Imagine Video 1.5", "grok")]),
    ]


def test_image_and_video_models_stay_apart():
    assert model_by_key("kling-4.5-preview", "video").group == "kling-video"
    with pytest.raises(UserError):
        model_by_key("kling-4.5-preview")
    choice = resolve_choice("", "", "", "kie", "video")
    assert (choice.provider.key, choice.model.key, choice.channel) == ("kuaishou", "kling-4.5-preview", "standard")


def test_resolve_choice_defaults():
    choice = resolve_choice("", "", "")
    assert (choice.provider.key, choice.model.key, choice.channel) == ("openai", "gpt-image-2.6:sunburst", "standard")
    assert choice.channels == ("standard", "adobe", "official")
    assert [s.name for s in choice.capabilities.settings] == ["quality", "complexity"]


def test_resolve_choice_repairs_model_and_channel():
    choice = resolve_choice("openai", "nope", "adobe")
    assert (choice.model.key, choice.channel) == ("gpt-image-2.6:sunburst", "adobe")
    assert resolve_choice("openai", "gpt-image-2", "x").channel == "standard"
    choice = resolve_choice("openai", "gpt-image-2", "beta")
    assert choice.channel == "beta"
    assert choice.channels == ("standard", "adobe", "official", "beta")
    assert choice.capabilities.settings == ()


def test_resolve_choice_unknown_provider_follows_the_model():
    choice = resolve_choice("nobody", "gpt-image-2.5:flare", "official")
    assert (choice.provider.key, choice.model.key, choice.channel) == ("openai", "gpt-image-2.5:flare", "official")


def test_resolve_choice_switching_provider_takes_its_first_model(monkeypatch):
    use_small_model(monkeypatch)
    choice = resolve_choice("test", "gpt-image-2", "adobe")
    assert (choice.provider.key, choice.model.key, choice.channel) == ("test", "test-small", "standard")
    assert choice.capabilities.max_references == 2


def test_model_by_key():
    assert model_by_key("gpt-image-2").family == "gpt-image-2"
    assert model_by_key("gpt-image-2.5:flare").variant == "flare"
    with pytest.raises(UserError) as error:
        model_by_key("midjourney")
    assert error.value.key == "error.model"


@pytest.mark.parametrize(("family", "variant", "service", "mention", "separator"), [
    ("gpt-image-2.6", "sunburst", "reapi", "Image {n}", ": "),
    ("gpt-image-2.6", "sunburst", "kie", "Image {n}", ": "),
    ("veo-3.1", "lite", "kie", "Image {n}", ": "),
    ("seedance-2.5", "", "reapi", "@Image {n}", ": "),
    ("seedance-2.6", "", "reapi", "@Image {n}", ": "),
    ("happywan", "", "reapi", "Image {n}", ": "),
    ("happywan", "prime", "reapi", "Image {n}", ": "),
    ("happywan", "", "kie", "Image{n}", ": "),
    ("happywan", "prime", "kie", "Image{n}", ": "),
    ("pixverse-v7", "", "reapi", "@Image{n}", " is "),
    ("pixverse-v7", "", "kie", "@Image{n}", " is "),
    ("kling-image-4-0", "", "reapi", "@Image{n}", ": "),
    ("kling-image-4-0", "", "kie", "@image_{n}", ": "),
    ("minimax-h3-image", "", "reapi", "<Picture {n}>", ": "),
    ("minimax-h3-image", "", "kie", "<Picture {n}>", ": "),
    ("muse-image-2", "", "reapi", "@Image{n}", ": "),
    ("muse-video-2", "", "reapi", "@Image{n}", ": "),
    ("muse-video-2", "", "kie", "@Image{n}", ": "),
    ("vidu-q4", "", "reapi", "reference image {n}", ": "),
    ("vidu-q4", "", "kie", "reference image {n}", ": "),
    ("grok-imagine-video-1.5", "", "kie", "@image{n}", ": "),
])
def test_how_the_prompt_names_a_reference(family, variant, service, mention, separator):
    adapter = get_adapter(family, service)
    caps = adapter.capabilities(variant, adapter.channels[0])
    assert (caps.mention, caps.role_separator) == (mention, separator)


def sent_ratio(payload: dict) -> str | float:
    """The ratio of a job's fields: as text, else width through height of its pixel size."""
    fields = payload.get("input") or payload.get("settings") or payload
    if "width" in fields:
        return fields["width"] / fields["height"]
    value = next(fields[name] for name in ("aspect_ratio", "image_size", "size", "resolution") if name in fields)
    if ":" in value:
        return value
    width, height = value.replace("*", "x").split("x")
    return int(width) / int(height)


CHOICES = [(model.family, model.variant, service, channel) for provider in PROVIDERS for model in provider.models
           for service in services_with(model.family, model.variant)
           for channel in get_adapter(model.family, service).channels]


@pytest.mark.parametrize("family,variant,service,channel", CHOICES)
def test_the_note_on_cropping_agrees_with_the_payload(family, variant, service, channel):
    adapter = get_adapter(family, service)
    caps = adapter.capabilities(variant, channel)
    for size in SIZE_OPTIONS:
        for references in [(), ("https://example.com/a.png",)][:1 + bool(caps.max_references)]:
            sent = sent_ratio(adapter.build_payloads(GenerationSpec(
                family=family, variant=variant, channel=channel, prompt="Night", reference_urls=references, target=size,
                options={}, count=1))[0])
            ratios = caps.reference_ratios or caps.ratios if references else caps.ratios
            wanted = size.aspect if isinstance(sent, str) else pytest.approx(size.width / size.height, 0.02)
            assert (sent == wanted) == (ratios is None or size.aspect in ratios), (size, references, sent)
