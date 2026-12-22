"""MiniMax H3 on reAPI: H3 and H3 Highspeed, one channel.

Exact pixel size, all images in one task (`n`). MiniMax rewrites the prompt unless `disable_prompt_enhanced`
is set, which needs a pixel size or a fixed aspect ratio (the Atelier always sends a pixel size) and works only
without reference images (measured 18.12.2026). Values follow the reAPI docs read on 17.12.2026 (docs/concept.md §7).
"""

from typing import Any

from ..errors import UserError
from . import Capabilities, GenerationSpec, Setting, checked_options
from .sizes import fit_pixel_range

MINIMAX_MENTION = "<Picture {n}>"
MINIMAX_MIN_PIXELS = 655_360
MINIMAX_MAX_PIXELS = 20_000_000
MAX_REFERENCES = 16
MAX_PROMPT_CHARS = 32_000
MAX_COUNT = 10
MAX_REFERENCE_BYTES = 30 * 1024 * 1024  # 64 MiB allowed; larger references are shrunk on hand-over
PROMPT_ENHANCEMENT = Setting("prompt_enhancement", ("on", "off"), "on", hint="generate.prompt_enhancement_hint")


class MiniMaxH3Adapter:
    family = "minimax-h3-image"
    variants: tuple[str, ...] = ("", "highspeed")
    channels: tuple[str, ...] = ("standard",)
    max_reference_bytes = MAX_REFERENCE_BYTES
    reference_formats: tuple[str, ...] | None = None
    max_reference_pixels: int | None = None

    def model_id(self, variant: str, channel: str) -> str:
        if variant not in self.variants:
            raise UserError(f"unknown variant: {variant}", "error.model")
        if channel not in self.channels:
            raise UserError(f"unknown channel: {channel}", "error.model")
        return f"{self.family}-{variant}" if variant else self.family

    def capabilities(self, variant: str, channel: str) -> Capabilities:
        self.model_id(variant, channel)
        return Capabilities(max_references=MAX_REFERENCES, max_prompt_chars=MAX_PROMPT_CHARS, max_count=MAX_COUNT,
                            settings=(PROMPT_ENHANCEMENT,), mention=MINIMAX_MENTION)

    def build_payloads(self, spec: GenerationSpec) -> list[dict[str, Any]]:
        model = self.model_id(spec.variant, spec.channel)
        options = checked_options(self.capabilities(spec.variant, spec.channel), spec)
        if spec.reference_urls and options["prompt_enhancement"] == "off":
            # MiniMax takes disable_prompt_enhanced for generation only; with references it fails (measured 18.12.2026)
            raise UserError("prompt enhancement can only be turned off without reference images",
                            "error.enhancement_with_references")
        width, height = fit_pixel_range(spec.target.width, spec.target.height, MINIMAX_MIN_PIXELS,
                                        MINIMAX_MAX_PIXELS)
        payload: dict[str, Any] = {
            "model": model,
            "prompt": spec.prompt,
            "size": f"{width}x{height}",
            "n": spec.count,
            "output_format": "png",  # the Atelier stores PNG; avoids a second lossy step
            "aigc_watermark": False,
            "disable_prompt_enhanced": options["prompt_enhancement"] == "off",
        }
        if spec.reference_urls:
            payload["images"] = [{"image_url": url} for url in spec.reference_urls]
        return [payload]
