"""Wan 2.7 Image and Image Pro on reAPI, one channel each.

All images come from one task (`n`). Pro takes up to 8,294,400 pixels without references and 4,194,304 with
references; the minimum is 786,432 (measured 18.12.2026).
"""

from typing import Any

from ..errors import UserError
from . import Capabilities, GenerationSpec, Setting, checked_options
from .sizes import fit_pixel_range

THINKING_MODE = Setting("thinking_mode", ("on", "off"), "on", hint="generate.thinking_hint")

MIN_PIXELS = 786_432
MAX_PIXELS = 4_194_304
PRO_MAX_PIXELS_WITHOUT_REFERENCES = 8_294_400


class WanAdapter:
    family = "wan2.7-image"
    channels: tuple[str, ...] = ("standard",)
    variants: tuple[str, ...] = ("", "pro")
    reference_formats: tuple[str, ...] | None = None
    max_reference_pixels: int | None = None
    max_reference_bytes = 10 * 1024 * 1024
    max_references = 9
    max_prompt_chars = 5_000
    max_count = 4
    max_pixels = MAX_PIXELS
    settings: tuple[Setting, ...] = (THINKING_MODE,)

    def model_id(self, variant: str, channel: str) -> str:
        if variant not in self.variants:
            raise UserError(f"unknown variant: {variant}", "error.model")
        if channel not in self.channels:
            raise UserError(f"unknown channel: {channel}", "error.model")
        return f"{self.family}-{variant}" if variant else self.family

    def capabilities(self, variant: str, channel: str) -> Capabilities:
        self.model_id(variant, channel)
        return Capabilities(max_references=self.max_references, max_prompt_chars=self.max_prompt_chars,
                            max_count=self.max_count, settings=self.settings, max_pixels=self.max_pixels)

    def build_payloads(self, spec: GenerationSpec) -> list[dict[str, Any]]:
        model = self.model_id(spec.variant, spec.channel)
        options = checked_options(self.capabilities(spec.variant, spec.channel), spec)
        limit = MAX_PIXELS
        if spec.variant == "pro" and not spec.reference_urls:
            limit = PRO_MAX_PIXELS_WITHOUT_REFERENCES
        width, height = fit_pixel_range(spec.target.width, spec.target.height, MIN_PIXELS, limit)
        payload: dict[str, Any] = {
            "model": model,
            "prompt": spec.prompt,
            "size": f"{width}*{height}",
            "n": spec.count,
            "watermark": False,
            "thinking_mode": options["thinking_mode"] == "on",
        }
        if spec.reference_urls:
            payload["image_urls"] = list(spec.reference_urls)
        return [payload]
