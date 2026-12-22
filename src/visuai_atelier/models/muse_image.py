"""Muse Image 2 on reAPI: an exact pixel size, one image per task. Limits follow docs and schema read on 22.12.2026."""

from typing import Any

from ..errors import UserError
from . import Capabilities, GenerationSpec, checked_options
from .sizes import fit_pixel_range

MIN_PIXELS, MAX_PIXELS = 262_144, 4_608_000


class MuseImage2Adapter:
    family = "muse-image-2"
    variants: tuple[str, ...] = ("",)
    channels: tuple[str, ...] = ("standard",)
    max_reference_bytes = max_total_reference_bytes = 11 * 1024 * 1024
    reference_formats: tuple[str, ...] | None = None
    max_reference_pixels: int | None = None

    def model_id(self, variant: str, channel: str) -> str:
        if variant not in self.variants:
            raise UserError(f"unknown variant: {variant}", "error.model")
        if channel not in self.channels:
            raise UserError(f"unknown channel: {channel}", "error.model")
        return self.family

    def capabilities(self, variant: str, channel: str) -> Capabilities:
        self.model_id(variant, channel)
        # reAPI names no limit for the prompt; this is the one of Muse Video 2.
        return Capabilities(max_references=10, max_prompt_chars=32_000, max_count=10, settings=(),
                            max_pixels=MAX_PIXELS, mention="@Image{n}")

    def build_payloads(self, spec: GenerationSpec) -> list[dict[str, Any]]:
        model = self.model_id(spec.variant, spec.channel)
        checked_options(self.capabilities(spec.variant, spec.channel), spec)
        width, height = fit_pixel_range(spec.target.width, spec.target.height, MIN_PIXELS, MAX_PIXELS)
        # Edges in multiples of 16, rounded up: the result is cropped to the target.
        payload: dict[str, Any] = {"model": model, "prompt": spec.prompt,
                                   "resolution": f"{-(-width // 16) * 16}x{-(-height // 16) * 16}"}
        if spec.reference_urls:
            payload["image_urls"] = list(spec.reference_urls)
        return [dict(payload) for _ in range(spec.count)]
