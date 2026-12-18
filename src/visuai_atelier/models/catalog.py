"""Which models the generate page offers: provider → models → channels.

A catalog model names an adapter family and variant; channels and capabilities come from the adapter.
"""

from dataclasses import dataclass

from ..errors import UserError
from . import Capabilities, get_adapter


@dataclass(frozen=True)
class CatalogModel:
    key: str  # form value: "family:variant", or the family alone for a model without variants
    label: str
    family: str
    variant: str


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
)

DEFAULT_MODEL = "gpt-image-2.6:sunburst"


@dataclass(frozen=True)
class Choice:
    provider: Provider
    model: CatalogModel
    channel: str
    channels: tuple[str, ...]
    capabilities: Capabilities


def _find(key: str) -> tuple[Provider, CatalogModel] | None:
    for provider in PROVIDERS:
        for model in provider.models:
            if model.key == key:
                return provider, model
    return None


def model_by_key(key: str) -> CatalogModel:
    """The model a form names; never another one (used when sending)."""
    found = _find(key)
    if found is None:
        raise UserError(f"unknown model: {key}", "error.model")
    return found[1]


def model_key_for(family: str, variant: str) -> tuple[str, str] | None:
    """(provider key, model key) of a stored family and variant; None for a model the catalog does not have."""
    for provider in PROVIDERS:
        for model in provider.models:
            if model.family == family and model.variant == variant:
                return provider.key, model.key
    return None


def resolve_choice(provider: str, model: str, channel: str) -> Choice:
    """A valid choice close to the given one, for showing the form.

    Unknown provider → the model's provider, else the default; a model the provider does not offer →
    its first model; a channel the model does not have → its first channel.
    """
    providers = {p.key: p for p in PROVIDERS}
    found = _find(model)
    if provider not in providers:
        found = found or _find(DEFAULT_MODEL)
        chosen_provider, chosen_model = found
    else:
        chosen_provider = providers[provider]
        if found is not None and found[0].key == chosen_provider.key:
            chosen_model = found[1]
        else:
            chosen_model = chosen_provider.models[0]
    adapter = get_adapter(chosen_model.family)
    channels = adapter.channels
    chosen_channel = channel if channel in channels else channels[0]
    return Choice(chosen_provider, chosen_model, chosen_channel, channels,
                  adapter.capabilities(chosen_model.variant, chosen_channel))
