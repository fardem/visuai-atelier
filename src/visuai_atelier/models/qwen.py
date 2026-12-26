"""Qwen Image on reAPI: 3.0 and 3.0 Pro, 2.1 and 2, one channel each.

Qwen 3.0 takes an exact pixel size and returns all images from one task (`n`). Qwen 2.1 and 2 take an aspect
ratio, so every image is its own task. Limits and accepted values were measured on 18.12.2026.
"""

from typing import Any

from ..errors import UserError
from . import Capabilities, GenerationSpec, Setting, checked_options
from .sizes import closest_ratio, fit_edges, fit_pixel_range, smallest_tier

# Not named prompt_enhancement like MiniMax's setting: a value carries over on a model change, and MiniMax
# refuses "off" with reference images.
PROMPT_EXTEND_OFF = Setting("prompt_extend", ("on", "off"), "off", hint="generate.prompt_enhancement_hint_plain")
PROMPT_EXTEND_ON = Setting("prompt_extend", ("on", "off"), "on", hint="generate.prompt_enhancement_hint_plain")

QWEN3_MAX_EDGE = 2560
QWEN3_MIN_PIXELS = 262_144
QWEN3_MAX_PIXELS = 6_553_600
# Pixels of the 1K and 2K level at 16:9
QWEN21_LEVEL_PIXELS = {"1K": 1376 * 768, "2K": 2752 * 1536}
QWEN2_RATIOS_WITH_REFERENCE = ("1:1", "2:3", "3:2", "3:4", "4:3", "9:16", "16:9", "21:9")
QWEN2_RATIOS_WITHOUT_REFERENCE = ("1:1", "3:4", "4:3", "9:16", "16:9")


class _QwenAdapter:
    channels: tuple[str, ...] = ("standard",)
    variants: tuple[str, ...] = ("",)
    reference_formats: tuple[str, ...] | None = None
    max_reference_pixels: int | None = None
    max_reference_bytes = 10 * 1024 * 1024
    max_references = 0
    max_prompt_chars = 0
    max_count = 0
    max_pixels = 0
    ratios: tuple[str, ...] | None = None
    reference_ratios: tuple[str, ...] | None = None
    settings: tuple[Setting, ...] = ()
    family = ""

    def model_id(self, variant: str, channel: str) -> str:
        if variant not in self.variants:
            raise UserError(f"unknown variant: {variant}", "error.model")
        if channel not in self.channels:
            raise UserError(f"unknown channel: {channel}", "error.model")
        return f"{self.family}-{variant}" if variant else self.family

    def capabilities(self, variant: str, channel: str) -> Capabilities:
        self.model_id(variant, channel)
        return Capabilities(max_references=self.max_references, max_prompt_chars=self.max_prompt_chars,
                            max_count=self.max_count, settings=self.settings, max_pixels=self.max_pixels,
                            ratios=self.ratios, reference_ratios=self.reference_ratios)


class Qwen3Adapter(_QwenAdapter):
    family = "qwen-image-3.0"
    variants = ("", "pro")
    max_references = 3
    max_prompt_chars = 20_000
    max_count = 6
    max_pixels = QWEN3_MAX_PIXELS
    settings = (PROMPT_EXTEND_OFF,)

    def build_payloads(self, spec: GenerationSpec) -> list[dict[str, Any]]:
        model = self.model_id(spec.variant, spec.channel)
        options = checked_options(self.capabilities(spec.variant, spec.channel), spec)
        width, height = fit_edges(spec.target.width, spec.target.height, QWEN3_MAX_EDGE)
        width, height = fit_pixel_range(width, height, QWEN3_MIN_PIXELS, QWEN3_MAX_PIXELS)
        payload: dict[str, Any] = {
            "model": model,
            "prompt": spec.prompt,
            "size": f"{width}*{height}",
            "n": spec.count,
            "prompt_extend": options["prompt_extend"] == "on",
        }
        if spec.reference_urls:
            payload["image_urls"] = list(spec.reference_urls)
        return [payload]


class Qwen21Adapter(_QwenAdapter):
    family = "qwen-image-2.1"
    max_references = 10
    max_prompt_chars = 5_000
    max_count = 10
    max_pixels = 4_227_072
    max_reference_bytes = 30 * 1024 * 1024
    max_reference_pixels = 25_000_000
    settings = (PROMPT_EXTEND_ON,)

    def build_payloads(self, spec: GenerationSpec) -> list[dict[str, Any]]:
        model = self.model_id(spec.variant, spec.channel)
        options = checked_options(self.capabilities(spec.variant, spec.channel), spec)
        payload: dict[str, Any] = {
            "model": model,
            "prompt": spec.prompt,
            "aspect_ratio": spec.target.aspect,
            "resolution": smallest_tier(spec.target, QWEN21_LEVEL_PIXELS),
            "output_format": "png",  # the Atelier stores PNG; avoids a second lossy step
            "enhance_prompt": options["prompt_extend"] == "on",
        }
        if spec.reference_urls:
            payload["image_urls"] = list(spec.reference_urls)
        return [dict(payload) for _ in range(spec.count)]


class Qwen2Adapter(_QwenAdapter):
    family = "qwen-image-2"
    max_references = 1
    max_prompt_chars = 800
    max_count = 10
    max_pixels = 2_073_600
    ratios = QWEN2_RATIOS_WITHOUT_REFERENCE
    reference_ratios = QWEN2_RATIOS_WITH_REFERENCE

    def build_payloads(self, spec: GenerationSpec) -> list[dict[str, Any]]:
        model = self.model_id(spec.variant, spec.channel)
        checked_options(self.capabilities(spec.variant, spec.channel), spec)
        ratios = self.reference_ratios if spec.reference_urls else self.ratios
        payload: dict[str, Any] = {
            "model": model,
            "prompt": spec.prompt,
            "image_size": closest_ratio(spec.target.aspect, ratios),
            "output_format": "png",
        }
        if spec.reference_urls:
            payload["image_url"] = spec.reference_urls[0]
        return [dict(payload) for _ in range(spec.count)]
