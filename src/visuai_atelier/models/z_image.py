"""Z-Image and Z-Image Pro on reAPI, one channel each, no reference images.

Z-Image takes an aspect ratio, Z-Image Pro an exact pixel size. Every image is its own task. Limits and accepted
values were measured on 18.12.2026.
"""

from typing import Any

from ..errors import UserError
from . import Capabilities, GenerationSpec, Setting, checked_options
from .qwen import PROMPT_EXTEND_OFF
from .sizes import closest_ratio, fit_edges

Z_IMAGE_RATIOS = ("1:1", "4:3", "3:4", "16:9", "9:16")
Z_IMAGE_PRO_MAX_EDGE = 2560


class _ZImageAdapter:
    channels: tuple[str, ...] = ("standard",)
    variants: tuple[str, ...] = ("",)
    reference_formats: tuple[str, ...] | None = None
    max_reference_pixels: int | None = None
    max_reference_bytes = 10 * 1024 * 1024
    max_references = 0
    max_prompt_chars = 0
    max_count = 10
    max_pixels = 0
    ratios: tuple[str, ...] | None = None
    settings: tuple[Setting, ...] = ()
    family = ""

    def model_id(self, variant: str, channel: str) -> str:
        if variant not in self.variants:
            raise UserError(f"unknown variant: {variant}", "error.model")
        if channel not in self.channels:
            raise UserError(f"unknown channel: {channel}", "error.model")
        return self.family

    def capabilities(self, variant: str, channel: str) -> Capabilities:
        self.model_id(variant, channel)
        return Capabilities(max_references=self.max_references, max_prompt_chars=self.max_prompt_chars,
                            max_count=self.max_count, settings=self.settings, max_pixels=self.max_pixels,
                            ratios=self.ratios)


class ZImageAdapter(_ZImageAdapter):
    family = "z-image"
    max_prompt_chars = 1_000
    max_pixels = 921_600
    ratios = Z_IMAGE_RATIOS

    def build_payloads(self, spec: GenerationSpec) -> list[dict[str, Any]]:
        model = self.model_id(spec.variant, spec.channel)
        checked_options(self.capabilities(spec.variant, spec.channel), spec)
        payload: dict[str, Any] = {
            "model": model,
            "prompt": spec.prompt,
            "aspect_ratio": closest_ratio(spec.target.aspect, self.ratios),
        }
        return [dict(payload) for _ in range(spec.count)]


class ZImageProAdapter(_ZImageAdapter):
    family = "z-image-pro"
    max_prompt_chars = 32_000
    max_pixels = 6_553_600
    settings = (PROMPT_EXTEND_OFF,)

    def build_payloads(self, spec: GenerationSpec) -> list[dict[str, Any]]:
        model = self.model_id(spec.variant, spec.channel)
        options = checked_options(self.capabilities(spec.variant, spec.channel), spec)
        width, height = fit_edges(spec.target.width, spec.target.height, Z_IMAGE_PRO_MAX_EDGE)
        payload: dict[str, Any] = {
            "model": model,
            "prompt": spec.prompt,
            "width": width,
            "height": height,
            "prompt_extend": options["prompt_extend"] == "on",
        }
        return [dict(payload) for _ in range(spec.count)]
