"""The image models on kie.ai, under the family and variant names that the reAPI adapters use.

A payload is `{model, input}`. Text-to-image and image-to-image are separate models for most families. Fields and
limits follow the kie.ai docs read on 21.12.2026, image sizes the test jobs of that day.
"""

from typing import Any

from ..errors import UserError
from . import MENTION, Capabilities, GenerationSpec, Setting, checked_options
from .gpt_image import COMPLEXITY, QUALITY_FULL
from .minimax import MINIMAX_MAX_PIXELS, MINIMAX_MENTION, MINIMAX_MIN_PIXELS
from .qwen import PROMPT_EXTEND_OFF, PROMPT_EXTEND_ON, QWEN2_RATIOS_WITH_REFERENCE, QWEN2_RATIOS_WITHOUT_REFERENCE
from .sizes import SizeOption, closest_ratio, fit_pixel_range, smallest_tier
from .wan import THINKING_MODE
from .z_image import Z_IMAGE_RATIOS

MB = 1024 * 1024
MAX_COUNT = 10
# Unlike on reAPI, "off" works with references too.
PROMPT_ENHANCEMENT = Setting("prompt_enhancement", ("on", "off"), "on", hint="generate.prompt_enhancement_hint_plain")
FLUX2_RATIOS = ("1:1", "4:3", "3:4", "16:9", "9:16", "3:2", "2:3")
K1, K2, K3, K4 = (edge * edge for edge in (1024, 2048, 3072, 4096))

# GPT Image 2.6: width and height per ratio at 1K, 2K and 4K
GPT26_SIZES = {
    "1:1": ((1024, 1024), (2048, 2048), (2880, 2880)),
    "16:9": ((1536, 864), (2048, 1152), (3840, 2160)),
    "9:16": ((864, 1536), (1152, 2048), (2160, 3840)),
    "4:3": ((1024, 768), (2048, 1536), (3312, 2480)),
    "3:4": ((768, 1024), (1536, 2048), (2480, 3312)),
    "21:9": ((2016, 864), (2688, 1152), (3840, 1648)),
}


def gpt26_resolution(target: SizeOption) -> str:
    """Smallest level whose image covers both edges of the target, else 4K."""
    for tier, (width, height) in zip(("1K", "2K", "4K"), GPT26_SIZES[target.aspect], strict=True):
        if width >= target.width and height >= target.height:
            return tier
    return "4K"


# GPT Image 2.5 and 2: 16:9 gave 1672x941 at 1K and at least 2560x1440 at 2K, 1:1 gave 2048x2048 at 2K
GPT_LEVEL_PIXELS = {"1K": 1672 * 941, "2K": K2, "4K": K4}


class _KieAdapter:
    """Shared parts: the two model names, checks and one task per image."""

    family = ""
    # variant → (model without references, model with references)
    models: dict[str, tuple[str, str]] = {}
    channels: tuple[str, ...] = ("standard",)
    max_reference_bytes = 30 * MB
    reference_formats: tuple[str, ...] | None = None
    max_reference_pixels: int | None = None
    max_references = 0
    max_prompt_chars = 5_000
    max_count = MAX_COUNT
    max_pixels: int | None = None
    ratios: tuple[str, ...] | None = None
    reference_ratios: tuple[str, ...] | None = None
    settings: tuple[Setting, ...] = ()
    mention = MENTION
    reference_field = "image_urls"
    count_field = ""  # the field for several images in one task; empty: one task per image

    @property
    def variants(self) -> tuple[str, ...]:
        return tuple(self.models)

    def model_id(self, variant: str, channel: str) -> str:
        if variant not in self.models:
            raise UserError(f"unknown variant: {variant}", "error.model")
        if channel not in self.channels:
            raise UserError(f"unknown channel: {channel}", "error.model")
        return self.models[variant][0]

    def capabilities(self, variant: str, channel: str) -> Capabilities:
        self.model_id(variant, channel)
        return Capabilities(max_references=self.max_references, max_prompt_chars=self.max_prompt_chars,
                            max_count=self.max_count, settings=self.settings, max_pixels=self.max_pixels,
                            mention=self.mention, ratios=self.ratios, reference_ratios=self.reference_ratios)

    def _fields(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        """The input fields besides prompt, references and count."""
        raise NotImplementedError

    def build_payloads(self, spec: GenerationSpec) -> list[dict[str, Any]]:
        self.model_id(spec.variant, spec.channel)
        options = checked_options(self.capabilities(spec.variant, spec.channel), spec)
        fields = {"prompt": spec.prompt, **self._fields(spec, options)}
        if spec.reference_urls:
            fields[self.reference_field] = list(spec.reference_urls)
        model = self.models[spec.variant][1 if spec.reference_urls else 0]
        if self.count_field:
            return [{"model": model, "input": fields | {self.count_field: spec.count}}]
        return [{"model": model, "input": dict(fields)} for _ in range(spec.count)]


def _pair(prefix: str) -> tuple[str, str]:
    return f"{prefix}text-to-image", f"{prefix}image-to-image"


class KieGpt26Adapter(_KieAdapter):
    family = "gpt-image-2.6"
    models = {variant: _pair(f"gpt-image-2-6/{variant}-") for variant in ("sunburst", "flare")}
    max_references = 16
    max_prompt_chars = 32_000
    settings = (QUALITY_FULL, COMPLEXITY)
    reference_field = "input_urls"

    def _fields(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        return {"aspect_ratio": spec.target.aspect, "resolution": gpt26_resolution(spec.target), **options,
                "output_format": "png"}


class KieGpt25Adapter(_KieAdapter):
    family = "gpt-image-2.5"
    models = {variant: _pair(f"gpt-image-2-5-{variant}-") for variant in ("sunburst", "flare")}
    max_references = 16
    max_prompt_chars = 20_000
    reference_field = "input_urls"

    def _fields(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        return {"aspect_ratio": spec.target.aspect, "resolution": smallest_tier(spec.target, GPT_LEVEL_PIXELS)}


class KieGpt2Adapter(KieGpt25Adapter):
    family = "gpt-image-2"
    models = {"": _pair("gpt-image-2-")}


class KieNanoBanana3Adapter(_KieAdapter):
    family = "nano-banana-3"
    models = {"": ("nano-banana-3", "nano-banana-3")}
    max_references = 14
    max_prompt_chars = 20_000
    reference_field = "image_input"

    def _fields(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        return {"aspect_ratio": spec.target.aspect,
                "resolution": smallest_tier(spec.target, {"1K": K1, "2K": K2, "4K": K4}), "output_format": "png"}


class KieNanoBanana21Adapter(KieNanoBanana3Adapter):
    family = "nano-banana-2.1"
    models = {"": ("nano-banana-2-1", "nano-banana-2-1")}
    max_references = 10


class KieNanoBanana2LiteAdapter(_KieAdapter):
    family = "nano-banana-2-lite"
    models = {"": ("nano-banana-2-lite", "nano-banana-2-lite")}
    max_references = 10
    max_prompt_chars = 20_000
    max_pixels = 1376 * 768

    def _fields(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        return {"aspect_ratio": spec.target.aspect}


class _KieSeedreamAdapter(_KieAdapter):
    max_references = 10
    max_pixels = K2
    size_field = "size"
    levels: dict[str, int] = {}

    def _fields(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        return {"aspect_ratio": spec.target.aspect, self.size_field: smallest_tier(spec.target, self.levels),
                "output_format": "png"}


class KieSeedream55Adapter(_KieSeedreamAdapter):
    family = "doubao-seedream-5-5"
    models = {"": _pair("seedream/5-5-")}
    max_reference_bytes = 10 * MB
    max_pixels = None
    levels = {"1K": K1, "1.5K": 1536 * 1536, "2K": K2, "3K": 3840 * 2160}


class KieSeedream50ProAdapter(_KieSeedreamAdapter):
    family = "doubao-seedream-5-0-pro"
    models = {"": _pair("seedream/5-pro-")}
    size_field = "quality"
    levels = {"basic": K1, "high": K2}


class KieSeedream50FlashAdapter(_KieSeedreamAdapter):
    family = "doubao-seedream-5-0-flash"
    models = {"": _pair("seedream/5-flash-")}
    levels = {"2K": K2}  # every level costs the same


class KieSeedream50LiteAdapter(_KieSeedreamAdapter):
    family = "doubao-seedream-5-0-lite"
    models = {"": _pair("seedream/5-lite-")}
    max_references = 14
    max_prompt_chars = 2_995
    max_pixels = None
    size_field = "quality"
    levels = {"basic": K2, "high": K3, "ultra": K4}


class KieMiniMaxH3Adapter(_KieAdapter):
    family = "minimax-h3-image"
    models = {"": ("minimax-h3/text-to-image", "minimax-h3/image-edit")}
    mention = MINIMAX_MENTION
    max_reference_bytes = 20 * MB
    max_references = 16
    settings = (PROMPT_ENHANCEMENT,)

    def _fields(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        width, height = fit_pixel_range(spec.target.width, spec.target.height, MINIMAX_MIN_PIXELS, MINIMAX_MAX_PIXELS)
        return {"width": width, "height": height, "expand_prompt": options["prompt_enhancement"] == "on",
                "output_format": "png"}


class KieQwen3Adapter(_KieAdapter):
    family = "qwen-image-3.0"
    models = {"": _pair("qwen3/"), "pro": _pair("qwen3/pro-")}
    max_reference_bytes = 10 * MB
    max_references = 3
    max_pixels = K2
    settings = (PROMPT_EXTEND_OFF,)

    def _fields(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        return {"image_size": spec.target.aspect, "resolution": smallest_tier(spec.target, {"1K": K1, "2K": K2}),
                "prompt_extend": options["prompt_extend"] == "on", "output_format": "png"}


class KieQwen21Adapter(_KieAdapter):
    family = "qwen-image-2.1"
    models = {"": _pair("qwen2-1/")}
    max_reference_pixels = 25_000_000
    max_references = 10
    max_pixels = K2
    settings = (PROMPT_EXTEND_ON,)

    def _fields(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        return {"aspect_ratio": spec.target.aspect, "resolution": smallest_tier(spec.target, {"1K": K1, "2K": K2}),
                "enhance_prompt": options["prompt_extend"] == "on", "output_format": "png"}


class KieQwen2Adapter(_KieAdapter):
    family = "qwen-image-2"
    models = {"": ("qwen2/text-to-image", "qwen2/image-edit")}
    max_reference_bytes = 10 * MB
    max_references = 3
    max_prompt_chars = 800  # the limit with references; 5000 without
    max_pixels = 2688 * 1536
    ratios = QWEN2_RATIOS_WITHOUT_REFERENCE
    reference_ratios = QWEN2_RATIOS_WITH_REFERENCE
    reference_field = "image_url"

    def _fields(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        ratios = self.reference_ratios if spec.reference_urls else self.ratios
        return {"image_size": closest_ratio(spec.target.aspect, ratios), "output_format": "png"}


class KieWanAdapter(_KieAdapter):
    family = "wan2.7-image"
    models = {"": ("wan/2-7-image", "wan/2-7-image"), "pro": ("wan/2-7-image-pro", "wan/2-7-image-pro")}
    max_reference_bytes = 10 * MB
    max_references = 9
    max_count = 4
    max_pixels = K2
    settings = (THINKING_MODE,)
    reference_field = "input_urls"
    count_field = "n"

    def _fields(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        levels = {"1K": K1, "2K": K2}
        # With references the docs exclude the ratio, but without it the image takes the shape of the reference.
        fields: dict[str, Any] = {"watermark": False, "aspect_ratio": spec.target.aspect}
        if not spec.reference_urls:  # thinking mode and 4K are for generation only
            if spec.variant == "pro":
                levels["4K"] = K4
            fields["thinking_mode"] = options["thinking_mode"] == "on"
        return fields | {"resolution": smallest_tier(spec.target, levels)}


class KieZImageAdapter(_KieAdapter):
    family = "z-image"
    models = {"": ("z-image", "z-image")}
    max_prompt_chars = 1_000
    max_pixels = 1280 * 720
    ratios = Z_IMAGE_RATIOS

    def _fields(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        return {"aspect_ratio": closest_ratio(spec.target.aspect, self.ratios)}


class KieKlingImage4Adapter(_KieAdapter):
    family = "kling-image-4-0"
    models = {"": ("kling-4-0/image", "kling-4-0/image")}
    mention = "@image_{n}"
    max_reference_bytes = 20 * MB
    reference_formats = ("png", "jpg")
    max_references = 10
    max_prompt_chars = 20_000
    max_count = 9
    count_field = "count"

    def _fields(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        return {"aspect_ratio": spec.target.aspect, "resolution": smallest_tier(spec.target, {"2k": K2, "4k": K4})}


class KieFlux2ProAdapter(_KieAdapter):
    family = "flux-2-pro"
    models = {"": _pair("flux-2/pro-")}
    max_reference_bytes = 10 * MB
    max_references = 8
    max_pixels = K2
    ratios = FLUX2_RATIOS
    reference_field = "input_urls"

    def _fields(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        return {"aspect_ratio": closest_ratio(spec.target.aspect, self.ratios),
                "resolution": smallest_tier(spec.target, {"1K": K1, "2K": K2})}


class KieFlux3KleinAdapter(_KieAdapter):
    family = "flux-3-klein"
    models = {"": ("flux-3/klein-text-to-image", "flux-3/klein-edit-image")}
    max_references = 10
    max_count = 4
    settings = (PROMPT_ENHANCEMENT,)
    count_field = "num_images"

    def _fields(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        return {"aspect_ratio": spec.target.aspect,
                "resolution": smallest_tier(spec.target, {"1K": K1, "2K": K2, "4K": K4}),
                "enhance_prompt": options["prompt_enhancement"] == "on", "output_format": "png"}


KIE_ADAPTER_CLASSES = (
    KieGpt26Adapter, KieGpt25Adapter, KieGpt2Adapter, KieNanoBanana3Adapter, KieNanoBanana21Adapter,
    KieNanoBanana2LiteAdapter, KieSeedream55Adapter, KieSeedream50ProAdapter, KieSeedream50FlashAdapter,
    KieSeedream50LiteAdapter, KieMiniMaxH3Adapter, KieQwen3Adapter, KieQwen21Adapter, KieQwen2Adapter, KieWanAdapter,
    KieZImageAdapter, KieKlingImage4Adapter, KieFlux2ProAdapter, KieFlux3KleinAdapter)
