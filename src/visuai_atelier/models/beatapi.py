"""The image models on BeatAPI; fields and limits follow the schemas and docs read on 01.01.2027, image sizes the test
jobs of 23.12. and 25.12.2026."""

from typing import Any

from ..errors import UserError
from . import MENTION, Capabilities, GenerationSpec, Setting, checked_options
from .gpt_image import gpt_render_size
from .kie import gpt26_resolution
from .minimax import MINIMAX_MAX_PIXELS, MINIMAX_MENTION, MINIMAX_MIN_PIXELS
from .qwen import PROMPT_EXTEND_ON
from .sizes import closest_ratio, fit_pixel_range, smallest_tier

MB = 1_000_000
K1, K1_5, K2, K4 = (edge * edge for edge in (1024, 1536, 2048, 4096))
QUALITY = Setting("quality", ("low", "medium", "high", "xhigh", "max"), "max")
SEEDREAM_LITE_RATIOS = ("1:1", "16:9", "9:16", "4:3", "3:4", "3:2", "2:3")
MUSE_RATIOS = ("1:1", "16:9", "9:16", "4:3", "3:4")


class _BeatAdapter:
    """Shared parts: checks and one task per image."""

    family = ""
    models: dict[str, dict[str, str]] = {}  # channel → variant → model id
    max_reference_bytes = 50 * MB
    reference_formats: tuple[str, ...] | None = None
    max_reference_pixels: int | None = None
    max_references = 10
    max_prompt_chars = 32_000
    max_count = 10
    max_pixels: int | None = None
    ratios: tuple[str, ...] | None = None
    settings: tuple[Setting, ...] = ()
    mention = MENTION

    @property
    def channels(self) -> tuple[str, ...]:
        return tuple(self.models)

    @property
    def variants(self) -> tuple[str, ...]:
        return tuple(next(iter(self.models.values())))

    def model_id(self, variant: str, channel: str) -> str:
        if channel not in self.models:
            raise UserError(f"unknown channel: {channel}", "error.model")
        if variant not in self.models[channel]:
            raise UserError(f"unknown variant: {variant}", "error.model")
        return self.models[channel][variant]

    def capabilities(self, variant: str, channel: str) -> Capabilities:
        self.model_id(variant, channel)
        return Capabilities(max_references=self._references(channel), max_prompt_chars=self.max_prompt_chars,
                            max_count=self.max_count, settings=self._settings(channel), max_pixels=self._limit(channel),
                            mention=self.mention, ratios=self.ratios)

    def _settings(self, channel: str) -> tuple[Setting, ...]:
        return self.settings

    def _limit(self, channel: str) -> int | None:
        return self.max_pixels

    def _references(self, channel: str) -> int:
        return self.max_references

    def _fields(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        """The fields besides model, prompt and references."""
        raise NotImplementedError

    def build_payloads(self, spec: GenerationSpec) -> list[dict[str, Any]]:
        model = self.model_id(spec.variant, spec.channel)
        options = checked_options(self.capabilities(spec.variant, spec.channel), spec)
        payload = {"model": model, "prompt": spec.prompt, **self._fields(spec, options)}
        if spec.reference_urls:
            payload["images"] = list(spec.reference_urls)
        return [dict(payload) for _ in range(spec.count)]


class BeatGpt25Adapter(_BeatAdapter):
    """Fixed price per level: 1K gives 1672x941 in 16:9, 2K costs as much as 4K."""

    family = "gpt-image-2.5"
    models = {"standard": {variant: f"gpt-image-2.5-{variant}" for variant in ("sunburst", "flare")}}

    def _fields(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        return {"aspect_ratio": spec.target.aspect,
                "resolution": "1K" if gpt26_resolution(spec.target) == "1K" else "4K"}


class BeatGpt26Adapter(BeatGpt25Adapter):
    """`standard` has a fixed price and no quality, `official` is billed by tokens."""

    family = "gpt-image-2.6"
    models = {channel: {variant: f"gpt-image-2.6-{variant}{ending}" for variant in ("sunburst", "flare")}
              for channel, ending in (("standard", "-beta"), ("official", ""))}

    def _settings(self, channel: str) -> tuple[Setting, ...]:
        return (QUALITY,) if channel == "official" else ()

    def _references(self, channel: str) -> int:
        return 16 if channel == "official" else super()._references(channel)

    def _fields(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        if spec.channel != "official":
            return super()._fields(spec, options)
        width, height = gpt_render_size(spec.target.width, spec.target.height)
        return {"size": f"{width}x{height}", **options}


class BeatGpt2Adapter(BeatGpt25Adapter):
    family = "gpt-image-2"
    models = {"standard": {"": "gpt-image-2"}}


class _ByLevel(_BeatAdapter):
    levels: dict[str, int] = {}

    def _levels(self, channel: str) -> dict[str, int]:
        return self.levels

    def _fields(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        return {"aspect_ratio": spec.target.aspect,
                "resolution": smallest_tier(spec.target, self._levels(spec.channel))}


class BeatNanoBanana3Adapter(_ByLevel):
    family = "nano-banana-3"
    models = {"standard": {"": "nano-banana-3-beta"}}
    max_references = 14
    levels = {"1K": K1, "2K": K2, "4K": K4}


class BeatNanoBanana21Adapter(BeatNanoBanana3Adapter):
    family = "nano-banana-2.1"
    models = {"standard": {"": "nano-banana-2.1"}}


class BeatNanoBanana2LiteAdapter(_BeatAdapter):
    family = "nano-banana-2-lite"
    models = {"standard": {"": "nano-banana-2-lite"}}
    max_references = 14
    max_pixels = 1376 * 768

    def _fields(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        return {"aspect_ratio": spec.target.aspect}


class BeatSeedream55Adapter(_ByLevel):
    """`official` has the lower price up to 1.5K but bills references; `standard` also has 3K."""

    family = "doubao-seedream-5-5"
    models = {"standard": {"": "seedream-5.5-beta"}, "official": {"": "seedream-5.5"}}
    max_reference_bytes = 10 * MB
    max_prompt_chars = 12_000

    def _levels(self, channel: str) -> dict[str, int]:
        if channel == "official":
            return {"1.5K": K1_5, "2K": K2}  # 1K costs as much as 1.5K
        return {"1K": K1, "2K": K2, "3K": 3840 * 2160}  # 1.5K costs as much as 2K

    def _limit(self, channel: str) -> int | None:
        return K2 if channel == "official" else None


class BeatSeedream50ProAdapter(_ByLevel):
    family = "doubao-seedream-5-0-pro"
    models = {"standard": {"": "seedream-5-pro"}}
    max_reference_bytes = 10 * MB
    max_prompt_chars = 12_000
    max_pixels = K2
    levels = {"1K": K1, "2K": K2}


class BeatSeedream50LiteAdapter(_BeatAdapter):
    family = "doubao-seedream-5-0-lite"
    models = {"standard": {"": "seedream-5-lite"}}
    max_reference_bytes = 10 * MB
    max_prompt_chars = 12_000
    reference_formats = ("png", "jpg")
    max_reference_pixels = 36_000_000
    max_references = 6
    max_pixels = K2
    ratios = SEEDREAM_LITE_RATIOS

    def _fields(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        return {"aspect_ratio": closest_ratio(spec.target.aspect, self.ratios), "resolution": "2K"}


class BeatMiniMaxH3Adapter(_BeatAdapter):
    family = "minimax-h3-image"
    models = {"standard": {"": "minimax-h3-image", "highspeed": "minimax-h3-image-highspeed"}}
    mention = MINIMAX_MENTION
    max_references = 16

    def _fields(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        width, height = fit_pixel_range(spec.target.width, spec.target.height, MINIMAX_MIN_PIXELS, MINIMAX_MAX_PIXELS)
        return {"size": f"{width}x{height}"}


class BeatQwen21Adapter(_ByLevel):
    family = "qwen-image-2.1"
    models = {"standard": {"": "qwen-image-2.1"}}
    max_reference_pixels = 25_000_000
    max_prompt_chars = 5_000
    max_pixels = K2
    levels = {"1K": K1, "2K": K2}
    settings = (PROMPT_EXTEND_ON,)

    def _fields(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        return super()._fields(spec, options) | {"enhance_prompt": options["prompt_extend"] == "on"}


class BeatKlingImage4Adapter(_ByLevel):
    family = "kling-image-4-0"
    models = {"standard": {"": "kling-image-v4"}}
    mention = "@image_{n}"
    max_reference_bytes = 20 * MB
    reference_formats = ("png", "jpg")
    max_reference_pixels = 26_800_000  # each edge at most 8192 up to a ratio of 5:2
    max_prompt_chars = 20_000
    max_count = 9
    levels = {"2K": K2, "4K": K4}

    def build_payloads(self, spec: GenerationSpec) -> list[dict[str, Any]]:
        """One task for all images: references are billed once per task."""
        return [super().build_payloads(spec)[0] | {"n": spec.count}]


class BeatMuseImage2Adapter(_BeatAdapter):
    family = "muse-image-2"
    models = {"standard": {"": "muse-image-2"}}
    max_reference_bytes = 40 * MB
    max_pixels = 2048 * 1152  # the size cannot be chosen: 2048x1152 in 16:9, 1792x1344 in 4:3
    ratios = MUSE_RATIOS

    def _fields(self, spec: GenerationSpec, options: dict[str, str]) -> dict[str, Any]:
        return {"aspect_ratio": closest_ratio(spec.target.aspect, self.ratios)}


BEATAPI_ADAPTER_CLASSES = (
    BeatGpt26Adapter, BeatGpt25Adapter, BeatGpt2Adapter, BeatNanoBanana3Adapter, BeatNanoBanana21Adapter,
    BeatNanoBanana2LiteAdapter, BeatSeedream55Adapter, BeatSeedream50ProAdapter, BeatSeedream50LiteAdapter,
    BeatMiniMaxH3Adapter, BeatQwen21Adapter, BeatKlingImage4Adapter, BeatMuseImage2Adapter)
