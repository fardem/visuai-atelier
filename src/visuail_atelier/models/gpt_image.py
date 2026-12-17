"""GPT Image 2.6 (Sunburst, Flare) on reAPI: standard, Adobe and official channel."""

import math
from typing import Any

from ..errors import UserError
from . import GenerationSpec

MAX_PROMPT_CHARS = 32_000
MAX_EDGE = 3840
MIN_PIXELS = 655_360
MAX_PIXELS = 8_294_400
OPTION_VALUES: dict[str, tuple[str, ...]] = {
    "quality": ("auto", "low", "medium", "high", "xhigh", "max"),
    "complexity": ("low", "medium", "high"),
    "background": ("auto", "opaque", "transparent"),
    "moderation": ("auto", "low"),
    "output_format": ("png",),  # the Atelier always stores PNG
}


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


class GptImageAdapter:
    family = "gpt-image-2.6"
    variants = ("sunburst", "flare")
    channels = ("standard", "adobe", "official")
    max_references = 16
    max_reference_bytes = 50 * 1024 * 1024
    max_count = 10

    def model_id(self, variant: str, channel: str) -> str:
        if variant not in self.variants:
            raise UserError(f"unknown variant: {variant}", "error.model")
        if channel not in self.channels:
            raise UserError(f"unknown channel: {channel}", "error.model")
        suffix = "" if channel == "standard" else f"-{channel}"
        return f"{self.family}-{variant}{suffix}"

    def default_options(self) -> dict[str, Any]:
        return {"quality": "max", "complexity": "high", "output_format": "png"}

    def build_payloads(self, spec: GenerationSpec) -> list[dict[str, Any]]:
        """GPT renders all variants in one task (n = count)."""
        if not spec.prompt.strip():
            raise UserError("prompt must not be empty", "error.prompt_empty")
        if len(spec.prompt) > MAX_PROMPT_CHARS:
            raise UserError(f"prompt must not exceed {MAX_PROMPT_CHARS} characters", "error.prompt_too_long",
                            max=MAX_PROMPT_CHARS)
        if len(spec.reference_urls) > self.max_references:
            raise UserError(f"at most {self.max_references} reference images", "error.too_many_references",
                            max=self.max_references)
        if not 1 <= spec.count <= self.max_count:
            raise UserError(f"count must be 1 to {self.max_count}", "error.count", max=self.max_count)
        options = self.default_options() | dict(spec.options)
        for key, value in options.items():
            if value not in OPTION_VALUES.get(key, ()):
                raise UserError(f"invalid option {key}={value!r}", "error.option", name=key)
        width, height = gpt_render_size(spec.target.width, spec.target.height)
        payload: dict[str, Any] = {
            "model": self.model_id(spec.variant, spec.channel),
            "prompt": spec.prompt,
            "size": f"{width}x{height}",
            "n": spec.count,
            **options,
        }
        if spec.reference_urls:
            payload["image_urls"] = list(spec.reference_urls)
        return [payload]
