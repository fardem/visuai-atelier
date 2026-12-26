"""GPT Image on reAPI: 2.6 and 2.5 (Sunburst, Flare) and GPT Image 2, each on its channels.

Fields and values follow the reAPI input schemas checked on 17.12.2026 (docs/concept.md §7).
"""

import math
from typing import Any

from ..errors import UserError
from . import Capabilities, GenerationSpec, Setting, checked_options
from .sizes import SizeOption

MAX_PROMPT_CHARS = 32_000
MAX_REFERENCES = 16
MAX_COUNT = 10
MAX_REFERENCE_BYTES = 50 * 1024 * 1024
MAX_EDGE = 3840
MIN_PIXELS = 655_360
MAX_PIXELS = 8_294_400
STANDARD_PIXELS = 2048 * 2048  # largest image of the channel standard before it is scaled up

QUALITY_FULL = Setting("quality", ("auto", "low", "medium", "high", "xhigh", "max"), "max")
COMPLEXITY = Setting("complexity", ("low", "medium", "high"), "high")
QUALITY_GPT2 = Setting("quality", ("auto", "low", "medium", "high"), "high")

# Aspect ratios GPT Image 2 accepts in `size`; every ratio of the size table is among them.
GPT2_RATIOS = ("1:1", "16:9", "9:16", "4:3", "3:4", "3:2", "2:3", "5:4", "4:5", "2:1", "1:2", "21:9", "9:21",
               "3:1", "1:3")


def gpt_render_size(width: int, height: int) -> tuple[int, int]:
    """Size to request: both edges rounded up to a multiple of 16, checked against reAPI's rules."""
    rw, rh = (16 * math.ceil(edge / 16) for edge in (width, height))
    if not 1 / 3 <= rw / rh <= 3:
        raise ValueError(f"{rw}x{rh}: aspect ratio must be between 1:3 and 3:1")
    if max(rw, rh) > MAX_EDGE:
        raise ValueError(f"{rw}x{rh}: no edge may exceed {MAX_EDGE} px")
    if not MIN_PIXELS <= rw * rh <= MAX_PIXELS:
        raise ValueError(f"{rw}x{rh}: pixel count must be between {MIN_PIXELS} and {MAX_PIXELS}")
    return rw, rh


def gpt2_resolution(target: SizeOption) -> str:
    """Smallest GPT Image 2 tier whose output covers the target.

    Test jobs (17.12.2026, 16:9): "2k" delivered 2736x1536 on standard and official, 2560x1440 on beta,
    so 2k covers a long edge up to 2560. "1k" (long edge about 1024) and "4k" are not measured.
    """
    edge = max(target.width, target.height)
    if edge <= 1024:
        return "1k"
    return "2k" if edge <= 2560 else "4k"


class _GptAdapter:
    """Shared parts: model id from family, variant and channel suffix."""

    family = ""
    variants: tuple[str, ...] = ()
    channels: tuple[str, ...] = ()
    max_reference_bytes = MAX_REFERENCE_BYTES
    reference_formats: tuple[str, ...] | None = None
    max_reference_pixels: int | None = None

    def model_id(self, variant: str, channel: str) -> str:
        if variant not in self.variants:
            raise UserError(f"unknown variant: {variant}", "error.model")
        if channel not in self.channels:
            raise UserError(f"unknown channel: {channel}", "error.model")
        suffix = "" if channel == "standard" else f"-{channel}"
        name = f"{self.family}-{variant}" if variant else self.family
        return f"{name}{suffix}"

    def _caps(self, channel: str, *settings: Setting) -> Capabilities:
        return Capabilities(max_references=MAX_REFERENCES, max_prompt_chars=MAX_PROMPT_CHARS, max_count=MAX_COUNT,
                            settings=settings, max_pixels=STANDARD_PIXELS if channel == "standard" else None)


class _PixelSizeAdapter(_GptAdapter):
    """2.6 and 2.5: exact pixel size, all images in one task (n) except 2.5 on standard."""

    variants = ("sunburst", "flare")
    channels = ("standard", "adobe", "official")

    def build_payloads(self, spec: GenerationSpec) -> list[dict[str, Any]]:
        model = self.model_id(spec.variant, spec.channel)
        options = checked_options(self.capabilities(spec.variant, spec.channel), spec)
        width, height = gpt_render_size(spec.target.width, spec.target.height)
        payload: dict[str, Any] = {
            "model": model,
            "prompt": spec.prompt,
            "size": f"{width}x{height}",
            "n": spec.count,
            **options,
            "output_format": "png",  # the Atelier always stores PNG
        }
        if spec.reference_urls:
            payload["image_urls"] = list(spec.reference_urls)
        return [payload]


class Gpt26Adapter(_PixelSizeAdapter):
    family = "gpt-image-2.6"

    def capabilities(self, variant: str, channel: str) -> Capabilities:
        self.model_id(variant, channel)
        return self._caps(channel, QUALITY_FULL, COMPLEXITY)


class Gpt25Adapter(_PixelSizeAdapter):
    family = "gpt-image-2.5"

    def capabilities(self, variant: str, channel: str) -> Capabilities:
        self.model_id(variant, channel)
        return self._caps(channel, QUALITY_FULL)

    def build_payloads(self, spec: GenerationSpec) -> list[dict[str, Any]]:
        """One task per image on standard, which delivers a single image whatever `n` says."""
        [payload] = super().build_payloads(spec)
        return [payload | {"n": 1} for _ in range(spec.count)] if spec.channel == "standard" else [payload]


class Gpt2Adapter(_GptAdapter):
    """GPT Image 2: aspect ratio plus tier (1k/2k/4k) instead of pixels.

    Standard and Beta take one image per task, so several images become parallel tasks.
    """

    family = "gpt-image-2"
    variants = ("",)
    channels = ("standard", "adobe", "official", "beta")

    def capabilities(self, variant: str, channel: str) -> Capabilities:
        self.model_id(variant, channel)
        return self._caps(channel, *((QUALITY_GPT2,) if channel in ("adobe", "official") else ()))

    def build_payloads(self, spec: GenerationSpec) -> list[dict[str, Any]]:
        model = self.model_id(spec.variant, spec.channel)
        options = checked_options(self.capabilities(spec.variant, spec.channel), spec)
        if spec.target.aspect not in GPT2_RATIOS:
            raise ValueError(f"GPT Image 2 has no aspect ratio {spec.target.aspect}")
        payload: dict[str, Any] = {
            "model": model,
            "prompt": spec.prompt,
            "size": spec.target.aspect,
            "resolution": gpt2_resolution(spec.target),
        }
        if spec.reference_urls:
            payload["image_urls"] = list(spec.reference_urls)
        if spec.channel in ("standard", "beta"):
            return [dict(payload) for _ in range(spec.count)]
        payload.update(n=spec.count, **options)
        if spec.channel == "adobe":
            payload["output_format"] = "png"
        return [payload]
