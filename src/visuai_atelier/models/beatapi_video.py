"""The video models on BeatAPI, under the family and variant names that the reAPI adapters use.

A payload is flat: `model` beside its fields, and a field that the model does not have is refused. Fields and limits
follow the schemas and docs read on 22.12.2026 and the test jobs of 23.12.2026.
"""

from dataclasses import replace
from typing import Any

from . import MENTION, ROLE_SEPARATOR
from .video import (AUDIO, GEMINI_OMNI, HAPPYWAN, KLING_45, MAX_SECONDS, MUSE_2, PIXVERSE_7,
                    PIXVERSE_7_REFERENCE_PIXELS, SEEDANCE_25, SEEDANCE_26, SEEDANCE_REFERENCE_PIXELS, VEO_31, WIDE_RATIOS, Lengths, VideoAdapter,
                    VideoCapabilities, VideoSpec)

MB = 1_000_000
MAX_PROMPT_CHARS = 5_000
BY_POSITION = "reference image {n}"  # the docs give these models no names for the references


class _BeatVideo(VideoAdapter):
    def _payload(self, model: str, fields: dict[str, Any]) -> dict[str, Any]:
        return {"model": model, **fields}


def _images(spec: VideoSpec) -> dict[str, Any]:
    if spec.frames:
        return {"images": list(spec.frames)}
    return {"reference_images": list(spec.references)} if spec.references else {}


def _ratio_without_frame(spec: VideoSpec) -> dict[str, Any]:
    """Without the field the clip has the shape of its start frame."""
    return {} if spec.frames else {"aspect_ratio": spec.aspect}


class BeatKling45Adapter(_BeatVideo):
    family = "kling-4.5-preview"
    models = {"": "kling-v4.5-preview"}
    caps = replace(KLING_45, lengths=Lengths(4, MAX_SECONDS), max_prompt_chars=MAX_PROMPT_CHARS, settings=(AUDIO,))
    max_reference_bytes = 30 * MB

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        fields = {"duration": spec.duration, "resolution": spec.resolution, "generate_audio": audio,
                  **_ratio_without_frame(spec), **_images(spec)}
        return fields | {"draft": True} if spec.resolution == "480p" else fields  # 480p is refused without it


class BeatPixVerse7Adapter(_BeatVideo):
    family = "pixverse-v7"
    models = {"": "pixverse-v7"}
    caps = replace(PIXVERSE_7, lengths=Lengths(4, MAX_SECONDS), max_prompt_chars=MAX_PROMPT_CHARS,
                   aspects=("16:9", "9:16", "1:1", "4:3", "3:4", "3:2", "2:3"), max_frames=0, min_images=1, settings=(),
                   mention=BY_POSITION, role_separator=ROLE_SEPARATOR)
    max_reference_bytes = 10 * MB
    max_reference_pixels = PIXVERSE_7_REFERENCE_PIXELS

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        return {"duration": spec.duration, "resolution": spec.resolution, "aspect_ratio": spec.aspect, **_images(spec)}


class _WithSound(_BeatVideo):
    max_reference_bytes = 30 * MB

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        return {"duration": spec.duration, "resolution": spec.resolution, "generate_audio": audio,
                **_ratio_without_frame(spec), **_images(spec)}


class BeatHappyWanAdapter(_WithSound):
    family = "happywan"
    models = {"": "happywan", "prime": "happywan-prime"}
    caps = replace(HAPPYWAN, lengths=Lengths(4, MAX_SECONDS), mention=MENTION)


class BeatSeedance26Adapter(_WithSound):
    family = "seedance-2.6"
    models = {"": "seedance-2.6"}
    caps = replace(SEEDANCE_26, max_prompt_chars=MAX_PROMPT_CHARS, mention=BY_POSITION)
    max_reference_pixels = SEEDANCE_REFERENCE_PIXELS


class BeatSeedance25Adapter(BeatSeedance26Adapter):
    family = "seedance-2.5"
    models = {"": "seedance-2.5"}
    caps = replace(SEEDANCE_25, max_prompt_chars=MAX_PROMPT_CHARS, mention=BY_POSITION)


class BeatVeo31Adapter(_BeatVideo):
    family = "veo-3.1"
    models = {"lite": "veo-3.1", "fast": "veo-3.1"}
    caps = replace(VEO_31, max_prompt_chars=MAX_PROMPT_CHARS, mention=BY_POSITION)

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        return {"quality": spec.variant, "resolution": spec.resolution, "aspect_ratio": spec.aspect, **_images(spec)}


class BeatGeminiOmni12Adapter(_BeatVideo):
    family = "gemini-omni-1.2-flash"
    models = {"": "gemini-omni-1.2-flash"}
    caps = replace(GEMINI_OMNI, resolutions=("720p", "1080p", "4K"), max_prompt_chars=MAX_PROMPT_CHARS)

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        return {"duration": spec.duration, "resolution": spec.resolution, "aspect_ratio": spec.aspect, **_images(spec)}


class BeatMuseVideo2Adapter(_WithSound):
    family = "muse-video-2"
    models = {"": "muse-video-2"}
    caps = replace(MUSE_2, max_prompt_chars=MAX_PROMPT_CHARS, aspects=WIDE_RATIOS, max_frames=0, settings=(AUDIO,))
    max_reference_bytes = 50 * MB


class BeatGrokImagineVideo15Adapter(_BeatVideo):
    family = "grok-imagine-video-1.5"
    models = {"": "grok-imagine-video-1.5"}
    caps = VideoCapabilities(resolutions=("480p", "720p", "1080p"), lengths=Lengths(1, 15), max_prompt_chars=4_096,
                             aspects=("16:9", "9:16", "1:1", "3:2", "2:3"), max_frames=1, max_references=7,
                             mention=BY_POSITION, settings=(), one_image_only=("1080p",))

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        return {"duration": spec.duration, "resolution": spec.resolution, **_ratio_without_frame(spec), **_images(spec)}


BEATAPI_VIDEO_ADAPTERS = (BeatKling45Adapter, BeatPixVerse7Adapter, BeatHappyWanAdapter, BeatSeedance26Adapter,
                          BeatSeedance25Adapter, BeatVeo31Adapter, BeatGeminiOmni12Adapter, BeatMuseVideo2Adapter,
                          BeatGrokImagineVideo15Adapter)
