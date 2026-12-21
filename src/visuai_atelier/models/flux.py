"""FLUX.2 Pro and FLUX 3 Image on reAPI, one image per task. Limits follow the docs read on 21.12.2026."""

from typing import Any

from ..errors import UserError
from . import Capabilities, GenerationSpec, checked_options
from .sizes import fit_pixel_range, smallest_tier

FLUX2_MIN_PIXELS, FLUX2_MAX_PIXELS = 512 * 512, 4_000_000
FLUX3_LEVEL_PIXELS = {"1k": 1024 * 1024, "1.5k": 1536 * 1536, "2k": 2048 * 2048, "4k": 4096 * 4096}


class _FluxAdapter:
    family = ""
    channels: tuple[str, ...] = ("standard",)
    variants: tuple[str, ...] = ("",)
    reference_formats: tuple[str, ...] | None = None
    max_reference_pixels: int | None = None
    max_reference_bytes = 20 * 1024 * 1024
    max_references = 0
    max_pixels: int | None = None

    def model_id(self, variant: str, channel: str) -> str:
        if variant not in self.variants:
            raise UserError(f"unknown variant: {variant}", "error.model")
        if channel not in self.channels:
            raise UserError(f"unknown channel: {channel}", "error.model")
        return self.family

    def capabilities(self, variant: str, channel: str) -> Capabilities:
        self.model_id(variant, channel)
        return Capabilities(max_references=self.max_references, max_prompt_chars=20_000, max_count=10, settings=(),
                            max_pixels=self.max_pixels)

    def _fields(self, spec: GenerationSpec) -> dict[str, Any]:
        raise NotImplementedError

    def build_payloads(self, spec: GenerationSpec) -> list[dict[str, Any]]:
        model = self.model_id(spec.variant, spec.channel)
        checked_options(self.capabilities(spec.variant, spec.channel), spec)
        payload = {"model": model, "prompt": spec.prompt, **self._fields(spec)}
        if spec.reference_urls:
            payload["image_urls"] = list(spec.reference_urls)
        return [dict(payload) for _ in range(spec.count)]


class Flux2ProAdapter(_FluxAdapter):
    family = "flux-2-pro"
    max_references = 8
    max_pixels = FLUX2_MAX_PIXELS

    def _fields(self, spec: GenerationSpec) -> dict[str, Any]:
        width, height = fit_pixel_range(spec.target.width, spec.target.height, FLUX2_MIN_PIXELS, FLUX2_MAX_PIXELS)
        # Edges in multiples of 16, rounded up: the result is cropped to the target.
        return {"width": -(-width // 16) * 16, "height": -(-height // 16) * 16, "output_format": "png"}


class Flux3ImageAdapter(_FluxAdapter):
    family = "flux-3-image"
    max_references = 10

    def _fields(self, spec: GenerationSpec) -> dict[str, Any]:
        # grounding lets the model search the web and is on by default
        return {"aspect_ratio": spec.target.aspect, "resolution": smallest_tier(spec.target, FLUX3_LEVEL_PIXELS),
                "grounding": False}
