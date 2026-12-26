"""Model adapters: one per service and model family, each turns a GenerationSpec (video: a VideoSpec) into payloads."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from ..errors import UserError
from .sizes import SizeOption

MENTION = "Image {n}"  # how the prompt names reference n, unless the model's documentation says otherwise
ROLE_SEPARATOR = ": "  # between this name and the role of the reference


@dataclass(frozen=True)
class GenerationSpec:
    family: str
    variant: str
    channel: str
    prompt: str
    reference_urls: tuple[str, ...]
    target: SizeOption
    options: Mapping[str, Any]
    count: int


@dataclass(frozen=True)
class Setting:
    """A choice the user makes for a model (e.g. quality), with the values the model accepts."""

    name: str
    values: tuple[str, ...]
    default: str
    hint: str = ""  # i18n key of a note under the values; empty: no note


@dataclass(frozen=True)
class Capabilities:
    """What one model on one channel accepts; settings are listed in display order."""

    max_references: int
    max_prompt_chars: int
    max_count: int
    settings: tuple[Setting, ...]
    max_pixels: int | None = None  # largest image the model delivers; larger sizes are upscaled
    mention: str = MENTION
    role_separator: str = ROLE_SEPARATOR
    ratios: tuple[str, ...] | None = None  # accepted aspect ratios, others are cropped from the closest; None: all
    reference_ratios: tuple[str, ...] | None = None  # with references, where they differ from ratios


def checked_options(caps: Capabilities, spec: GenerationSpec) -> dict[str, str]:
    """The model's defaults merged with spec.options, after checking prompt, references, count and values."""
    if not spec.prompt.strip():
        raise UserError("prompt must not be empty", "error.prompt_empty")
    if len(spec.prompt) > caps.max_prompt_chars:
        raise UserError(f"prompt must not exceed {caps.max_prompt_chars} characters", "error.prompt_too_long",
                        max=caps.max_prompt_chars)
    if spec.reference_urls and caps.max_references == 0:
        raise UserError("this model takes no reference images", "error.no_references")
    if len(spec.reference_urls) > caps.max_references:
        key = "error.too_many_references_one" if caps.max_references == 1 else "error.too_many_references"
        raise UserError(f"at most {caps.max_references} reference images", key, max=caps.max_references)
    if not 1 <= spec.count <= caps.max_count:
        raise UserError(f"count must be 1 to {caps.max_count}", "error.count", max=caps.max_count)
    settings = {setting.name: setting for setting in caps.settings}
    options = {setting.name: setting.default for setting in caps.settings}
    for key, value in spec.options.items():
        if key not in settings or value not in settings[key].values:
            raise UserError(f"invalid option {key}={value!r}", "error.option", name=key)
        options[key] = value
    return options


class ModelAdapter(Protocol):
    family: str
    variants: tuple[str, ...]  # ("",) for a model without variants
    channels: tuple[str, ...]
    max_reference_bytes: int
    reference_formats: tuple[str, ...] | None  # e.g. ("png", "jpg"); None: PNG, JPEG and WebP
    max_reference_pixels: int | None  # larger references are scaled down on hand-over; None: no limit
    # optional: max_total_reference_bytes: int, for all references of a job together

    def model_id(self, variant: str, channel: str) -> str: ...

    def capabilities(self, variant: str, channel: str) -> Capabilities: ...

    def build_payloads(self, spec: GenerationSpec) -> list[dict[str, Any]]:
        """One entry per task."""
        ...


# Family → adapter class, per service. Filled below; tests may add a family with monkeypatch.setitem.
ADAPTERS: dict[str, type] = {}
KIE_ADAPTERS: dict[str, type] = {}
BEATAPI_ADAPTERS: dict[str, type] = {}
ADAPTERS_BY_SERVICE = {"reapi": ADAPTERS, "kie": KIE_ADAPTERS, "beatapi": BEATAPI_ADAPTERS}


def get_adapter(family: str, service: str = "reapi") -> ModelAdapter:
    adapters = ADAPTERS_BY_SERVICE.get(service, {})
    if family not in adapters:
        raise ValueError(f"unknown model family on {service}: {family}")
    return adapters[family]()


def kind_of(adapter: Any) -> str:
    """image or video"""
    return getattr(adapter, "kind", "image")


def shown_model(payload: dict[str, Any]) -> str:
    """The model id for lists and Costs; Veo at BeatAPI has one id for qualities with different prices."""
    return f"{payload['model']}-{payload['quality']}" if payload["model"] == "veo-3.1" else payload["model"]


def offers_resolution(job: dict[str, Any], resolution: str, service: str) -> bool:
    """Whether the model of a stored video job delivers `resolution` at `service` with the images of the job."""
    try:
        adapter = get_adapter(job["family"], service)
        if kind_of(adapter) != "video":
            return False
        channel = job["channel"] if job["channel"] in adapter.channels else adapter.channels[0]
        return resolution in adapter.capabilities(job["variant"], channel).resolutions_for(len(job["references"]))
    except ValueError:  # no longer offered
        return False


def services_with(family: str, variant: str) -> list[str]:
    """The services that offer a model."""
    return [service for service, adapters in ADAPTERS_BY_SERVICE.items()
            if family in adapters and variant in adapters[family]().variants]


from .gpt_image import Gpt2Adapter, Gpt25Adapter, Gpt26Adapter  # noqa: E402  (needs the names above)
from .nano_banana import NanoBanana2LiteAdapter, NanoBanana3Adapter, NanoBanana21Adapter  # noqa: E402
from .minimax import MiniMaxH3Adapter  # noqa: E402
from .qwen import Qwen2Adapter, Qwen3Adapter, Qwen21Adapter  # noqa: E402
from .kling import KlingImage4Adapter  # noqa: E402
from .flux import Flux2ProAdapter, Flux31ImageAdapter  # noqa: E402
from .muse_image import MuseImage2Adapter  # noqa: E402
from .wan import WanAdapter  # noqa: E402
from .z_image import ZImageAdapter, ZImageProAdapter  # noqa: E402
from .seedream import (  # noqa: E402
    Seedream50FlashAdapter, Seedream50LiteAdapter, Seedream50ProAdapter, Seedream55Adapter)
from .reapi_video import REAPI_VIDEO_ADAPTERS  # noqa: E402

ADAPTERS.update({adapter.family: adapter for adapter in (
    Gpt26Adapter, Gpt25Adapter, Gpt2Adapter, NanoBanana3Adapter, NanoBanana21Adapter, NanoBanana2LiteAdapter,
    Seedream55Adapter, Seedream50ProAdapter, Seedream50FlashAdapter, Seedream50LiteAdapter, MiniMaxH3Adapter,
    Qwen3Adapter, Qwen21Adapter, Qwen2Adapter, WanAdapter, ZImageProAdapter, ZImageAdapter,
    KlingImage4Adapter, Flux31ImageAdapter, Flux2ProAdapter, MuseImage2Adapter, *REAPI_VIDEO_ADAPTERS)})

from .kie import KIE_ADAPTER_CLASSES  # noqa: E402
from .kie_video import KIE_VIDEO_ADAPTERS  # noqa: E402

KIE_ADAPTERS.update({adapter.family: adapter for adapter in (*KIE_ADAPTER_CLASSES, *KIE_VIDEO_ADAPTERS)})

from .beatapi import BEATAPI_ADAPTER_CLASSES  # noqa: E402
from .beatapi_video import BEATAPI_VIDEO_ADAPTERS  # noqa: E402

BEATAPI_ADAPTERS.update({adapter.family: adapter for adapter in (*BEATAPI_ADAPTER_CLASSES, *BEATAPI_VIDEO_ADAPTERS)})
