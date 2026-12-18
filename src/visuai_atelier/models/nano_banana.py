"""Google Nano Banana on reAPI: 3 and 2.1 (standard, official) and 2 Lite.

Aspect ratio plus size level instead of pixels, one image per task. Fields follow the reAPI input
schemas checked on 17.12.2026 (docs/concept.md §7).
"""

from typing import Any

from ..errors import UserError
from . import Capabilities, GenerationSpec, Setting, checked_options
from .sizes import SizeOption

# Aspect ratios Nano Banana accepts in `aspect_ratio`; every ratio of the size table is among them.
NB_RATIOS = ("1:1", "1:4", "1:8", "2:3", "3:2", "3:4", "4:1", "4:3", "4:5", "5:4", "8:1", "9:16", "16:9", "21:9")
# Pixels per size level. Test jobs 17.12.2026 at 16:9: 2.1 delivered 2752x1536 at 2k (standard and official),
# 2 Lite 1376x768, Nano Banana 3 2688x1512 (standard) and 2720x1530 (official) at 2k, all as JPEG.
# 1k and 4k are not measured: a quarter and four times the 2k pixels.
TIER_PIXELS = {"1k": 1376 * 768, "2k": 2752 * 1536, "4k": 5504 * 3072}
NB3_TIER_PIXELS = {"1k": 2688 * 1512 // 4, "2k": 2688 * 1512, "4k": 2688 * 1512 * 4}
LITE_PIXELS = 1376 * 768  # 2 Lite has no size level
MAX_PROMPT_CHARS = 262_144
LITE_MAX_PROMPT_CHARS = 20_000
MAX_COUNT = 10
MAX_REFERENCE_BYTES = 20 * 1024 * 1024  # the docs name no limit; larger references are shrunk on hand-over
THINKING = Setting("thinking_level", ("minimal", "medium", "high"), "high")


def nano_resolution(target: SizeOption, tier_pixels: dict[str, int] = TIER_PIXELS) -> str:
    """Smallest size level whose image has at least as many pixels as the target (same aspect ratio)."""
    pixels = target.width * target.height
    return next((tier for tier, limit in tier_pixels.items() if limit >= pixels), "4k")


class _NanoBananaAdapter:
    """Shared parts: model id, checks, one payload per image."""

    family = ""
    variants: tuple[str, ...] = ("",)
    channels: tuple[str, ...] = ("standard", "official")
    max_reference_bytes = MAX_REFERENCE_BYTES
    reference_formats: tuple[str, ...] | None = None
    max_reference_pixels: int | None = None
    tier_pixels = TIER_PIXELS

    def model_id(self, variant: str, channel: str) -> str:
        if variant not in self.variants:
            raise UserError(f"unknown variant: {variant}", "error.model")
        if channel not in self.channels:
            raise UserError(f"unknown channel: {channel}", "error.model")
        return self.family if channel == "standard" else f"{self.family}-{channel}"

    def capabilities(self, variant: str, channel: str) -> Capabilities:
        self.model_id(variant, channel)
        return Capabilities(max_references=14, max_prompt_chars=MAX_PROMPT_CHARS, max_count=MAX_COUNT,
                            settings=(THINKING,))

    def _payload(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        return {"model": self.model_id(spec.variant, spec.channel), "prompt": spec.prompt,
                "aspect_ratio": spec.target.aspect, "resolution": nano_resolution(spec.target, self.tier_pixels), **options}

    def build_payloads(self, spec: GenerationSpec) -> list[dict[str, Any]]:
        self.model_id(spec.variant, spec.channel)
        options = checked_options(self.capabilities(spec.variant, spec.channel), spec)
        if spec.target.aspect not in NB_RATIOS:
            raise ValueError(f"Nano Banana has no aspect ratio {spec.target.aspect}")
        payload = self._payload(spec, options)
        if spec.reference_urls:
            payload["image_urls"] = list(spec.reference_urls)
        return [dict(payload) for _ in range(spec.count)]


class NanoBanana3Adapter(_NanoBananaAdapter):
    family = "nano-banana-3"
    tier_pixels = NB3_TIER_PIXELS

    def _payload(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        # Asked for PNG, but the test jobs still got JPEG; the inbox copy is PNG either way.
        return super()._payload(spec, options) | {"output_format": "png"}


class NanoBanana21Adapter(_NanoBananaAdapter):
    family = "nano-banana-2.1"  # delivers JPEG; the inbox copy is PNG


class NanoBanana2LiteAdapter(_NanoBananaAdapter):
    family = "nano-banana-2-lite"
    channels = ("standard",)

    def capabilities(self, variant: str, channel: str) -> Capabilities:
        self.model_id(variant, channel)
        return Capabilities(max_references=10, max_prompt_chars=LITE_MAX_PROMPT_CHARS, max_count=MAX_COUNT,
                            settings=(), max_pixels=LITE_PIXELS)

    def _payload(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        return {"model": self.model_id(spec.variant, spec.channel), "prompt": spec.prompt,
                "aspect_ratio": spec.target.aspect}
