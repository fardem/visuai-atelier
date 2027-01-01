"""Which models the generate page offers for images and for video: provider → models → channels.

A catalog model names an adapter family and variant; channels and capabilities come from the service's adapter.
"""

from dataclasses import dataclass, replace
from typing import Any

from ..errors import UserError
from . import get_adapter, services_with


@dataclass(frozen=True)
class CatalogModel:
    key: str  # form value: "family:variant", or the family alone for a model without variants
    label: str
    family: str
    variant: str

    @property
    def group(self) -> str:
        """Key of the model group, see GROUPS; the family for a model outside of them."""
        return next((key for key, _, prefixes in GROUPS if self.family.startswith(prefixes)), self.family)


# Groups that share one assigned service: key, label, beginnings of the family names
GROUPS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("gpt-image", "GPT Image", ("gpt-image-",)),
    ("nano-banana", "Nano Banana", ("nano-banana-",)),
    ("seedream", "Seedream", ("doubao-seedream-",)),
    ("minimax", "MiniMax H3", ("minimax-",)),
    ("qwen", "Qwen Image", ("qwen-image-",)),
    ("wan", "Wan Image", ("wan2",)),
    ("z-image", "Z-Image", ("z-image",)),
    ("kling", "Kling Image", ("kling-image-",)),
    ("flux", "FLUX", ("flux-",)),
    ("muse-image", "Muse Image", ("muse-image-",)),
    ("kling-video", "Kling Video", ("kling-4",)),
    ("pixverse", "PixVerse", ("pixverse-",)),
    ("happywan", "HappyWan", ("happywan",)),
    ("seedance", "Seedance", ("seedance-",)),
    ("veo", "Veo", ("veo-",)),
    ("gemini-omni", "Gemini Omni", ("gemini-omni-",)),
    ("muse-video", "Muse Video", ("muse-video-",)),
    ("vidu", "Vidu", ("vidu-",)),
    ("grok", "Grok Video", ("grok-",)),
)


@dataclass(frozen=True)
class Provider:
    key: str
    label: str
    models: tuple[CatalogModel, ...]


def _model(label: str, family: str, variant: str = "") -> CatalogModel:
    return CatalogModel(f"{family}:{variant}" if variant else family, label, family, variant)


PROVIDERS: tuple[Provider, ...] = (
    Provider("openai", "OpenAI", (
        _model("GPT Image 2.6 Sunburst", "gpt-image-2.6", "sunburst"),
        _model("GPT Image 2.6 Flare", "gpt-image-2.6", "flare"),
        _model("GPT Image 2.5 Sunburst", "gpt-image-2.5", "sunburst"),
        _model("GPT Image 2.5 Flare", "gpt-image-2.5", "flare"),
        _model("GPT Image 2", "gpt-image-2"),
    )),
    Provider("google", "Google", (
        _model("Nano Banana 3", "nano-banana-3"),
        _model("Nano Banana 2.1", "nano-banana-2.1"),
        _model("Nano Banana 2 Lite", "nano-banana-2-lite"),
    )),
    Provider("bytedance", "ByteDance", (
        _model("Seedream 5.5", "doubao-seedream-5-5"),
        _model("Seedream 5.0 Pro", "doubao-seedream-5-0-pro"),
        _model("Seedream 5.0 Flash", "doubao-seedream-5-0-flash"),
        _model("Seedream 5.0 Lite", "doubao-seedream-5-0-lite"),
    )),
    Provider("minimax", "MiniMax", (
        _model("MiniMax H3", "minimax-h3-image"),
        _model("MiniMax H3 Highspeed", "minimax-h3-image", "highspeed"),
    )),
    Provider("alibaba", "Alibaba", (
        _model("Qwen Image 3.0 Pro", "qwen-image-3.0", "pro"),
        _model("Qwen Image 3.0", "qwen-image-3.0"),
        _model("Qwen Image 2.1", "qwen-image-2.1"),
        _model("Qwen Image 2", "qwen-image-2"),
        _model("Wan 2.7 Image Pro", "wan2.7-image", "pro"),
        _model("Wan 2.7 Image", "wan2.7-image"),
        _model("Z-Image Pro", "z-image-pro"),
        _model("Z-Image", "z-image"),
    )),
    Provider("kuaishou", "Kuaishou", (_model("Kling Image 4", "kling-image-4-0"),)),
    Provider("bfl", "Black Forest Labs", (
        _model("FLUX 3.1 Image", "flux-3.1-image"),
        _model("FLUX 3 Klein", "flux-3-klein"),
        _model("FLUX.2 Pro", "flux-2-pro"),
    )),
    Provider("meta", "Meta", (_model("Muse Image 2", "muse-image-2"),)),
)

VIDEO_PROVIDERS: tuple[Provider, ...] = (
    Provider("kuaishou", "Kuaishou", (_model("Kling 4.5 Preview", "kling-4.5-preview"),)),
    Provider("pixverse", "PixVerse", (
        _model("PixVerse V7", "pixverse-v7"),
        _model("PixVerse V6", "pixverse-v6"),
    )),
    Provider("alibaba", "Alibaba", (
        _model("HappyWan Prime", "happywan", "prime"),
        _model("HappyWan", "happywan"),
    )),
    Provider("bytedance", "ByteDance", (
        _model("Seedance 2.6", "seedance-2.6"),
        _model("Seedance 2.5", "seedance-2.5"),
    )),
    Provider("google", "Google", (
        _model("Veo 3.1 Lite", "veo-3.1", "lite"),
        _model("Veo 3.1 Quality", "veo-3.1", "quality"),
        _model("Gemini Omni 1.2 Flash", "gemini-omni-1.2-flash"),
    )),
    Provider("bfl", "Black Forest Labs", (_model("FLUX 3 Video", "flux-3-video"),)),
    Provider("meta", "Meta", (_model("Muse Video 2", "muse-video-2"),)),
    Provider("vidu", "Vidu", (_model("Vidu Q4", "vidu-q4"),)),
    Provider("xai", "xAI", (_model("Grok Imagine Video 1.5", "grok-imagine-video-1.5"),)),
)

# (family, variant) no longer offered → its successor, to repeat a stored job
REPLACED = {("flux-3-image", ""): ("flux-3.1-image", ""), ("veo-3.1", "fast"): ("veo-3.1", "lite")}
DEFAULT_MODEL = "gpt-image-2.6:sunburst"
DEFAULT_VIDEO_MODEL = "kling-4.5-preview"


def providers_of(kind: str) -> tuple[Provider, ...]:
    return VIDEO_PROVIDERS if kind == "video" else PROVIDERS


def extends_clips(model: CatalogModel) -> bool:
    """Whether the video model can go on from the end of a clip, at any of its services."""
    adapters = (get_adapter(model.family, service) for service in services_with(model.family, model.variant))
    return any(adapter.capabilities(model.variant, adapter.channels[0]).extends for adapter in adapters)


def providers_that_extend() -> tuple[Provider, ...]:
    """The video providers with only their models that extend clips."""
    found = (replace(provider, models=tuple(filter(extends_clips, provider.models))) for provider in VIDEO_PROVIDERS)
    return tuple(provider for provider in found if provider.models)


def all_models() -> list[CatalogModel]:
    return [model for provider in (*PROVIDERS, *VIDEO_PROVIDERS) for model in provider.models]


@dataclass(frozen=True)
class Choice:
    provider: Provider
    model: CatalogModel
    channel: str
    channels: tuple[str, ...]
    capabilities: Any  # Capabilities, for video VideoCapabilities


def _find(key: str, kind: str = "image") -> tuple[Provider, CatalogModel] | None:
    for provider in providers_of(kind):
        for model in provider.models:
            if model.key == key:
                return provider, model
    return None


def model_by_key(key: str, kind: str = "image") -> CatalogModel:
    """The model a form names; never another one (used when sending)."""
    found = _find(key, kind)
    if found is None:
        raise UserError(f"unknown model: {key}", "error.model")
    return found[1]


def model_key_for(family: str, variant: str, kind: str = "image") -> tuple[str, str] | None:
    """(provider key, model key) of a stored family and variant; None for a model the catalog does not have."""
    for provider in providers_of(kind):
        for model in provider.models:
            if model.family == family and model.variant == variant:
                return provider.key, model.key
    return None


def channels_at(model: CatalogModel, service: str) -> tuple[str, ...]:
    """The channels of a model at a service; none if the service does not have the model."""
    offered = service in services_with(model.family, model.variant)
    return tuple(get_adapter(model.family, service).channels) if offered else ()


def setting_names(kind: str = "image") -> list[str]:
    """The names of all settings that a model has at one of its services."""
    adapters = [(model, get_adapter(model.family, service)) for provider in providers_of(kind)
                for model in provider.models for service in services_with(model.family, model.variant)]
    return list(dict.fromkeys(setting.name for model, adapter in adapters for channel in adapter.channels
                              for setting in adapter.capabilities(model.variant, channel).settings))


def model_label(family: str, variant: str, kind: str = "image") -> str | None:
    """The name of a stored family and variant; None for a model the catalog does not have."""
    found = model_key_for(family, variant, kind)
    return model_by_key(found[1], kind).label if found else None


def resolve_model(provider: str, model: str, kind: str = "image") -> tuple[Provider, CatalogModel]:
    """A valid provider and model close to the given ones, for showing the form.

    Unknown provider → the model's provider, else the default; a model the provider does not offer →
    its first model.
    """
    providers = {p.key: p for p in providers_of(kind)}
    found = _find(model, kind)
    if provider not in providers:
        return found or _find(DEFAULT_VIDEO_MODEL if kind == "video" else DEFAULT_MODEL, kind)
    if found is not None and found[0].key == provider:
        return found
    return providers[provider], providers[provider].models[0]


def resolve_choice(provider: str, model: str, channel: str, service: str = "reapi", kind: str = "image") -> Choice:
    """resolve_model plus the channel; one that the model does not have on the service → its first channel."""
    chosen_provider, chosen_model = resolve_model(provider, model, kind)
    adapter = get_adapter(chosen_model.family, service)
    channels = adapter.channels
    chosen_channel = channel if channel in channels else channels[0]
    return Choice(chosen_provider, chosen_model, chosen_channel, channels,
                  adapter.capabilities(chosen_model.variant, chosen_channel))
