"""Kling Image 4 on reAPI, one channel, up to 9 images per task.

Kling takes an aspect ratio and a resolution level. Limits and accepted values were measured on 18.12.2026.
"""

from typing import Any

from ..errors import UserError
from . import Capabilities, GenerationSpec, checked_options
from .sizes import smallest_tier

# 2k up to 2048×2048 pixels, else 4k; 16:9 2k measured 2720×1536 on 18.12.2026
KLING_LEVEL_PIXELS = {"2k": 4_194_304, "4k": 16_777_216}


class KlingImage4Adapter:
    family = "kling-image-4-0"
    channels: tuple[str, ...] = ("standard",)
    variants: tuple[str, ...] = ("",)
    reference_formats: tuple[str, ...] | None = ("png", "jpg")
    max_reference_pixels: int | None = None
    max_reference_bytes = 30 * 1024 * 1024
    max_references = 10
    max_prompt_chars = 21_000
    max_count = 9

    def model_id(self, variant: str, channel: str) -> str:
        if variant not in self.variants:
            raise UserError(f"unknown variant: {variant}", "error.model")
        if channel not in self.channels:
            raise UserError(f"unknown channel: {channel}", "error.model")
        return self.family

    def capabilities(self, variant: str, channel: str) -> Capabilities:
        self.model_id(variant, channel)
        return Capabilities(max_references=self.max_references, max_prompt_chars=self.max_prompt_chars,
                            max_count=self.max_count, settings=(), max_pixels=None, mention="@Image{n}")

    def build_payloads(self, spec: GenerationSpec) -> list[dict[str, Any]]:
        model = self.model_id(spec.variant, spec.channel)
        checked_options(self.capabilities(spec.variant, spec.channel), spec)
        contents: list[dict[str, str]] = [{"type": "prompt", "text": spec.prompt}]
        contents += [{"type": "refer_image", "url": url} for url in spec.reference_urls]
        return [{
            "model": model,
            "contents": contents,
            "settings": {"resolution": smallest_tier(spec.target, KLING_LEVEL_PIXELS),
                         "aspect_ratio": spec.target.aspect, "n": spec.count},
            "options": {"watermark_info": {"enabled": False}},
        }]
