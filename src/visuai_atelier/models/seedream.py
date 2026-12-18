"""ByteDance Seedream on reAPI: 5.5, 5.0 Pro, 5.0 Flash and 5.0 Lite, one channel each.

5.5, Pro and Flash take an exact pixel size; Lite takes an aspect ratio and a resolution level. Every image is
its own task (5.5, Pro and Flash have no `n`; on Lite `n > 1` would make a connected series). Values follow the
reAPI docs read on 17.12.2026 (docs/concept.md §7).
"""

from typing import Any

from ..errors import UserError
from . import Capabilities, GenerationSpec, checked_options
from .sizes import SizeOption, fit_pixel_range

MB = 1024 * 1024
SEEDREAM_MIN_PIXELS = 921_600
SEEDREAM_55_MAX_PIXELS = 8_294_400
SEEDREAM_50_MAX_PIXELS = 4_624_220
MAX_PROMPT_CHARS = 32_000  # documented for 5.0 Pro and Flash; 5.5 names no limit
LITE_MAX_PROMPT_CHARS = 4_000
MAX_COUNT = 10
# Pixels per Lite level, taken from 1:1 (2048x2048, 3072x3072, 4096x4096); 16:9 gets a little more
# (2848x1600, 4096x2304, 5504x3040), so a level that covers the area at 1:1 covers it at every ratio.
LITE_TIER_PIXELS = {"2K": 2048 * 2048, "3K": 3072 * 3072, "4K": 4096 * 4096}


def lite_resolution(target: SizeOption) -> str:
    """Smallest Lite level whose image has at least as many pixels as the target."""
    pixels = target.width * target.height
    return next((tier for tier, limit in LITE_TIER_PIXELS.items() if limit >= pixels), "4K")


class _SeedreamAdapter:
    """Shared parts: one channel, model id = family, exact pixel size, one task per image."""

    family = ""
    variants: tuple[str, ...] = ("",)
    channels: tuple[str, ...] = ("standard",)
    max_reference_bytes = 30 * MB
    reference_formats: tuple[str, ...] | None = None  # PNG, JPEG and WebP all fine
    max_reference_pixels: int | None = None
    max_pixels: int | None = None
    max_references = 10
    max_prompt_chars = MAX_PROMPT_CHARS
    reference_field = "image_urls"

    def model_id(self, variant: str, channel: str) -> str:
        if variant not in self.variants:
            raise UserError(f"unknown variant: {variant}", "error.model")
        if channel not in self.channels:
            raise UserError(f"unknown channel: {channel}", "error.model")
        return self.family

    def capabilities(self, variant: str, channel: str) -> Capabilities:
        self.model_id(variant, channel)
        return Capabilities(max_references=self.max_references, max_prompt_chars=self.max_prompt_chars,
                            max_count=MAX_COUNT, settings=(), max_pixels=self.max_pixels)

    def _size(self, target: SizeOption) -> dict[str, str]:
        width, height = fit_pixel_range(target.width, target.height, SEEDREAM_MIN_PIXELS,
                                        self.max_pixels or SEEDREAM_55_MAX_PIXELS)
        return {"size": f"{width}x{height}"}

    def build_payloads(self, spec: GenerationSpec) -> list[dict[str, Any]]:
        model = self.model_id(spec.variant, spec.channel)
        checked_options(self.capabilities(spec.variant, spec.channel), spec)
        payload: dict[str, Any] = {
            "model": model,
            "prompt": spec.prompt,
            **self._size(spec.target),
            "output_format": "png",  # the Atelier stores PNG; avoids a second lossy step
            "watermark": False,
        }
        if spec.reference_urls:
            payload[self.reference_field] = list(spec.reference_urls)
        return [dict(payload) for _ in range(spec.count)]


class Seedream55Adapter(_SeedreamAdapter):
    family = "doubao-seedream-5-5"
    reference_field = "image"


class Seedream50ProAdapter(_SeedreamAdapter):
    family = "doubao-seedream-5-0-pro"
    max_pixels = SEEDREAM_50_MAX_PIXELS
    max_reference_bytes = 10 * MB  # the docs name no limit


class Seedream50FlashAdapter(_SeedreamAdapter):
    family = "doubao-seedream-5-0-flash"
    max_pixels = SEEDREAM_50_MAX_PIXELS


class Seedream50LiteAdapter(_SeedreamAdapter):
    family = "doubao-seedream-5-0-lite"
    max_reference_bytes = 10 * MB
    reference_formats = ("png", "jpg")  # Lite takes JPEG and PNG only
    max_reference_pixels = 36_000_000  # documented limit per reference
    max_references = 14
    max_prompt_chars = LITE_MAX_PROMPT_CHARS

    def _size(self, target: SizeOption) -> dict[str, str]:
        return {"size": target.aspect, "resolution": lite_resolution(target)}
