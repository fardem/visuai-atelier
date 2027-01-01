"""What the video adapters of all services share: the request, a model's limits and the checks."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..errors import UserError
from . import MENTION, ROLE_SEPARATOR, Setting

MB = 1024 * 1024
MAX_SECONDS = 45  # longest clip the Atelier offers, also for models that take more
FRAMES, REFERENCES = "frames", "references"  # what the chosen images are: start and end frame, or references
EXTEND = "extend"  # the one chosen file is a clip, and the new one goes on from its end
WIDE_RATIOS = ("16:9", "9:16", "1:1", "4:3", "3:4", "21:9")
PHOTO_RATIOS = (*WIDE_RATIOS, "3:2", "2:3")
AUDIO = Setting("audio", ("on", "off"), "on")


@dataclass(frozen=True)
class VideoSpec:
    family: str
    variant: str
    channel: str
    prompt: str
    inputs: str  # FRAMES, REFERENCES or EXTEND
    image_urls: tuple[str, ...]  # FRAMES: start frame, then end frame; EXTEND: the clip
    resolution: str
    duration: int  # seconds
    aspect: str  # ignored where the clip has the shape of its image; empty for the estimate of an extended clip
    options: Mapping[str, Any]

    @property
    def frames(self) -> tuple[str, ...]:
        return self.image_urls if self.inputs == FRAMES else ()

    @property
    def references(self) -> tuple[str, ...]:
        return self.image_urls if self.inputs == REFERENCES else ()

    @property
    def source_clip(self) -> str:
        """The clip to extend, else empty."""
        return self.image_urls[0] if self.inputs == EXTEND else ""


@dataclass(frozen=True)
class Lengths:
    """Clip lengths in seconds: first, first + step … last."""

    first: int
    last: int
    step: int = 1

    def __contains__(self, seconds: int) -> bool:
        return self.first <= seconds <= self.last and (seconds - self.first) % self.step == 0

    def nearest(self, seconds: int) -> int:
        return min(range(self.first, self.last + 1, self.step), key=lambda length: abs(length - seconds))


@dataclass(frozen=True)
class VideoCapabilities:
    """What one video model on one channel accepts."""

    resolutions: tuple[str, ...]
    lengths: Lengths
    max_prompt_chars: int
    aspects: tuple[str, ...] = WIDE_RATIOS  # empty: the clip always has the shape of its image
    max_frames: int = 2  # 0: none, 1: start frame, 2: also an end frame
    max_references: int = 0
    min_images: int = 0  # 1: a prompt alone is not enough
    mention: str = MENTION
    role_separator: str = ROLE_SEPARATOR
    settings: tuple[Setting, ...] = (AUDIO,)  # without AUDIO the sound cannot be chosen
    hevc: tuple[str, ...] = ()  # resolutions delivered as H.265
    upscaled: tuple[str, ...] = ()  # resolutions that the service scales up
    pair_lengths: Lengths | None = None  # with start and end frame
    reference_lengths: Lengths | None = None
    aspect_with_frame: bool = False  # the ratio also applies with a start frame
    aspect_with_references: bool = True  # False: the clip has the shape of the reference
    one_image_only: tuple[str, ...] = ()  # resolutions that are not possible with two or more images
    max_count: int = 1
    extend_lead: str | None = None  # sent before the prompt when a clip is extended; None: the model does not do it

    @property
    def extends(self) -> bool:
        return self.extend_lead is not None

    @property
    def inputs(self) -> tuple[str, ...]:
        """What the user can choose between; EXTEND comes with a clip from the large view."""
        return tuple(name for name, limit in ((FRAMES, self.max_frames), (REFERENCES, self.max_references)) if limit)

    def max_images(self, inputs: str) -> int:
        if inputs == EXTEND:
            return int(self.extends)
        return self.max_references if inputs == REFERENCES else self.max_frames

    def lengths_for(self, inputs: str, images: int) -> Lengths:
        if inputs == REFERENCES and images:
            return self.reference_lengths or self.lengths
        if inputs == FRAMES and images == 2:
            return self.pair_lengths or self.lengths
        return self.lengths

    def aspect_applies(self, inputs: str, images: int) -> bool:
        if not self.aspects or inputs == EXTEND:
            return False
        if not max(images, self.min_images):
            return True
        return self.aspect_with_frame if inputs == FRAMES else self.aspect_with_references

    def aspect_possible(self, inputs: str) -> bool:
        """Whether the ratio applies with any number of images."""
        return self.aspect_applies(inputs, 0) or self.aspect_applies(inputs, 1)

    def resolutions_for(self, images: int) -> tuple[str, ...]:
        if images < 2:
            return self.resolutions
        return tuple(level for level in self.resolutions if level not in self.one_image_only)

    def closest_resolution(self, wanted: str, images: int) -> str:
        """`wanted`, else the next lower one that the images allow; the lowest for one that the model does not have."""
        allowed = self.resolutions_for(images)
        up_to = self.resolutions[:self.resolutions.index(wanted) + 1] if wanted in self.resolutions else ()
        return next((level for level in reversed(up_to) if level in allowed), allowed[0])


def image_needed_key(inputs: str) -> str:
    if inputs == EXTEND:
        return "error.clip_needed"
    return "error.start_frame_needed" if inputs == FRAMES else "error.reference_needed"


def checked_video(caps: VideoCapabilities, spec: VideoSpec) -> dict[str, str]:
    """The model's defaults merged with spec.options, after checking every field against the limits."""
    if not spec.prompt.strip():
        raise UserError("prompt must not be empty", "error.prompt_empty")
    if len(spec.prompt) > caps.max_prompt_chars:
        raise UserError(f"prompt must not exceed {caps.max_prompt_chars} characters", "error.prompt_too_long",
                        max=caps.max_prompt_chars)
    images = len(spec.image_urls)
    if spec.inputs == EXTEND and not caps.extends:
        raise UserError("this model does not extend clips", "error.extend_model")
    if spec.inputs == EXTEND and images != 1:
        raise UserError(f"{images} clips to extend instead of one", image_needed_key(EXTEND))
    if spec.inputs not in (FRAMES, REFERENCES, EXTEND) or images > caps.max_images(spec.inputs):
        raise UserError(f"{images} images as {spec.inputs} are too many", "error.video_images",
                        max=caps.max_images(spec.inputs), inputs=spec.inputs)
    if images < caps.min_images:
        raise UserError("this model needs an image", image_needed_key(spec.inputs))
    if spec.resolution not in caps.resolutions:
        raise UserError(f"unknown resolution: {spec.resolution}", "error.size")
    if spec.resolution not in caps.resolutions_for(images):
        raise UserError(f"{spec.resolution} is not possible with {images} images", "error.one_image_resolution",
                        resolution=spec.resolution)
    lengths = caps.lengths_for(spec.inputs, images)
    if spec.duration not in lengths:
        raise UserError(f"length not possible: {spec.duration} s", "error.length", first=lengths.first,
                        last=lengths.last, step=lengths.step)
    if caps.aspect_applies(spec.inputs, images) and spec.aspect not in caps.aspects:
        raise UserError(f"unknown aspect ratio: {spec.aspect}", "error.size")
    options = {setting.name: setting.default for setting in caps.settings}
    values = {setting.name: setting.values for setting in caps.settings}
    for key, value in spec.options.items():
        if value not in values.get(key, ()):
            raise UserError(f"invalid option {key}={value!r}", "error.option", name=key)
        options[key] = value
    return options


class VideoAdapter:
    """Base of the adapters: names, limits and one task per job."""

    kind = "video"
    family = ""
    models: dict[str, str] = {}  # variant → model id
    channels: tuple[str, ...] = ("standard",)
    caps: VideoCapabilities
    max_reference_bytes = 20 * MB
    reference_formats: tuple[str, ...] | None = None
    max_reference_pixels: int | None = None
    max_clip_bytes: int | None = None  # of a clip to extend; None: the service names no limit

    @property
    def variants(self) -> tuple[str, ...]:
        return tuple(self.models)

    def model_id(self, variant: str, channel: str) -> str:
        if variant not in self.models:
            raise UserError(f"unknown variant: {variant}", "error.model")
        if channel not in self.channels:
            raise UserError(f"unknown channel: {channel}", "error.model")
        return self.models[variant]

    def capabilities(self, variant: str, channel: str) -> VideoCapabilities:
        self.model_id(variant, channel)
        return self.caps

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        """The fields besides model and prompt; `audio` is True for a model without the choice."""
        raise NotImplementedError

    def _payload(self, model: str, fields: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    def build_payloads(self, spec: VideoSpec) -> list[dict[str, Any]]:
        model = self.model_id(spec.variant, spec.channel)
        options = checked_video(self.capabilities(spec.variant, spec.channel), spec)
        fields = {"prompt": spec.prompt, **self._fields(spec, options.get("audio", "on") == "on")}
        return [self._payload(model, fields)]


# Limits that hold at more than one service
KLING_45 = VideoCapabilities(resolutions=("480p", "1080p"), lengths=Lengths(3, MAX_SECONDS), settings=(),
                             # kie.ai: 52,000 for a prompt in English only, 22,000 for any other
                             max_prompt_chars=22_000)
PIXVERSE_7 = VideoCapabilities(resolutions=("480p", "720p", "1080p", "2K"), lengths=Lengths(3, MAX_SECONDS),
                               max_prompt_chars=20_000, aspects=PHOTO_RATIOS, max_frames=1, max_references=30,
                               mention="@Image{n}",
                               role_separator=" is ")  # the name needs a space after it
PIXVERSE_6 = VideoCapabilities(resolutions=("360p", "540p", "720p", "1080p"), lengths=Lengths(1, 15),
                               max_prompt_chars=5_000, aspects=PHOTO_RATIOS)
HAPPYWAN = VideoCapabilities(resolutions=("480p", "720p", "1080p"), lengths=Lengths(2, MAX_SECONDS),
                             max_prompt_chars=20_000, max_references=50, mention="Image{n}")
HAPPYWAN_PRIME = VideoCapabilities(resolutions=(*HAPPYWAN.resolutions, "4K"), lengths=HAPPYWAN.lengths,
                                   max_prompt_chars=20_000, max_references=50, mention="Image{n}", hevc=("4K",))
SEEDANCE_25 = VideoCapabilities(resolutions=("480p", "720p", "1080p", "4K"), lengths=Lengths(4, 30),
                                max_prompt_chars=20_000, max_references=30, mention="@Image {n}", hevc=("4K",))
SEEDANCE_26 = VideoCapabilities(resolutions=("720p", "1080p", "4K"), lengths=Lengths(4, 30),
                                max_prompt_chars=20_000, max_references=30, mention="@Image {n}", hevc=("1080p", "4K"))
VEO_31 = VideoCapabilities(resolutions=("720p", "1080p", "4K"), lengths=Lengths(8, 8), max_prompt_chars=4_000,
                           aspects=("16:9", "9:16"), max_references=3, settings=(), aspect_with_frame=True)
MUSE_2 = VideoCapabilities(resolutions=("720p",), lengths=Lengths(4, 30), max_prompt_chars=32_000, aspects=PHOTO_RATIOS,
                           max_references=20, mention="@Image{n}", settings=())
VIDU_Q4 = VideoCapabilities(resolutions=("540p", "720p", "1080p", "2K", "4K"), lengths=Lengths(3, 16),
                            max_prompt_chars=20_000, aspects=("16:9", "9:16", "1:1", "4:3", "3:4"), max_frames=1,
                            max_references=15, min_images=1, mention="reference image {n}", hevc=("2K", "4K"))
GEMINI_OMNI = VideoCapabilities(resolutions=("360p", "720p", "1080p", "4K"), lengths=Lengths(3, 15),
                                max_prompt_chars=20_000, aspects=("16:9", "9:16"), max_references=6,
                                mention="reference image {n}", settings=(), pair_lengths=Lengths(3, 10),
                                aspect_with_frame=True)
MUSE_REFERENCE_BYTES = 10 * MB  # reAPI takes 200 MiB for the 20 references together
PIXVERSE_7_REFERENCE_PIXELS = 4096 * 1755  # each edge at most 4096 up to a ratio of 21:9
SEEDANCE_REFERENCE_PIXELS = 6000 * 2571  # each edge at most 6000 up to a ratio of 21:9


def named_references(urls: tuple[str, ...], url_field: str) -> list[dict[str, str]]:
    """PixVerse V7: the prompt calls the references @Image1, @Image2 …"""
    return [{url_field: url, "ref_name": f"Image{number}"} for number, url in enumerate(urls, start=1)]


def ratio_of_clip(spec: VideoSpec, field: str) -> dict[str, str]:
    """The ratio of the clip to extend; jobs.py sets it, and an estimate goes without."""
    return {field: spec.aspect} if spec.aspect else {}
