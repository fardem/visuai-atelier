"""The video models on kie.ai, under the family and variant names that the reAPI adapters use.

A payload is `{model, input}`. Fields and limits follow the kie.ai docs read on 21.12.2026; those of Muse Video 2,
Vidu Q4 and Grok Imagine Video follow the docs and the test jobs of 22.12.2026, those of Gemini Omni of 23.12.2026.
"""

from dataclasses import replace
from typing import Any

from .video import (GEMINI_OMNI, HAPPYWAN, HAPPYWAN_PRIME, KLING_45, MB, MUSE_2, MUSE_REFERENCE_BYTES, PIXVERSE_6,
                    PIXVERSE_7, PIXVERSE_7_REFERENCE_PIXELS, REFERENCES, SEEDANCE_25, SEEDANCE_26,
                    SEEDANCE_REFERENCE_PIXELS, VEO_31, VIDU_Q4, WIDE_RATIOS, Lengths, VideoAdapter, VideoCapabilities, VideoSpec, named_references)


class _KieVideo(VideoAdapter):
    def _payload(self, model: str, fields: dict[str, Any]) -> dict[str, Any]:
        return {"model": model, "input": fields}


class _ByMode(_KieVideo):
    """One kie.ai model per kind of input; `models` holds what comes before the slash."""

    def _mode(self, spec: VideoSpec) -> str:
        return "image-to-video" if spec.frames else "reference-to-video" if spec.references else "text-to-video"

    def build_payloads(self, spec: VideoSpec) -> list[dict[str, Any]]:
        return [payload | {"model": f"{payload['model']}/{self._mode(spec)}"} for payload in super().build_payloads(spec)]


class KieKling45Adapter(_ByMode):
    family = "kling-4.5-preview"
    models = {"": "kling-4.5-preview"}
    caps = KLING_45
    max_reference_bytes = 30 * MB
    reference_formats = ("png", "jpg")

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        fields: dict[str, Any] = {"duration": spec.duration, "resolution": spec.resolution}
        if not spec.frames:
            return fields | {"aspect_ratio": spec.aspect}
        return fields | dict(zip(("first_frame_url", "last_frame_url"), spec.frames, strict=False))


class KiePixVerse7Adapter(_ByMode):
    family = "pixverse-v7"
    models = {"": "pixverse-v7"}
    caps = PIXVERSE_7
    max_reference_bytes = 10 * MB
    max_reference_pixels = PIXVERSE_7_REFERENCE_PIXELS

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        fields: dict[str, Any] = {"duration": spec.duration, "quality": spec.resolution.lower(),
                                  "generate_audio_switch": audio}
        if spec.frames:
            return fields | {"image_urls": list(spec.frames)}
        if spec.references:
            fields["image_references"] = named_references(spec.references, "image_url")
        return fields | {"aspect_ratio": spec.aspect}


class KiePixVerse6Adapter(_ByMode):
    family = "pixverse-v6"
    models = {"": "pixverse-v6"}
    caps = PIXVERSE_6

    def _mode(self, spec: VideoSpec) -> str:
        return "transition" if len(spec.frames) == 2 else super()._mode(spec)

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        fields: dict[str, Any] = {"duration": spec.duration, "quality": spec.resolution, "generate_audio_switch": audio}
        if len(spec.frames) == 2:
            return fields | {"first_frame_image_url": spec.frames[0], "last_frame_image_url": spec.frames[1]}
        if spec.frames:
            return fields | {"image_urls": list(spec.frames)}
        return fields | {"aspect_ratio": spec.aspect}


def _frames_or_references(spec: VideoSpec) -> dict[str, Any]:
    if spec.frames:
        return {"aspect_ratio": "adaptive",
                **dict(zip(("first_frame_url", "last_frame_url"), spec.frames, strict=False))}
    fields: dict[str, Any] = {"aspect_ratio": spec.aspect}
    if spec.references:
        fields["reference_image_urls"] = list(spec.references)
    return fields


class KieHappyWanAdapter(_KieVideo):
    family = "happywan"
    models = {"": "happywan/video", "prime": "happywan/video-prime"}
    max_reference_bytes = 30 * MB

    def capabilities(self, variant: str, channel: str) -> VideoCapabilities:
        self.model_id(variant, channel)
        return HAPPYWAN_PRIME if variant == "prime" else HAPPYWAN

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        return {"duration": spec.duration, "resolution": spec.resolution.upper(), "audio": audio,
                **_frames_or_references(spec)}


class KieSeedance25Adapter(_KieVideo):
    family = "seedance-2.5"
    models = {"": "bytedance/seedance-2-5"}
    caps = SEEDANCE_25
    max_reference_bytes = 30 * MB
    max_reference_pixels = SEEDANCE_REFERENCE_PIXELS

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        return {"duration": spec.duration, "resolution": spec.resolution.lower(), "generate_audio": audio,
                **_frames_or_references(spec)}


class KieSeedance26Adapter(KieSeedance25Adapter):
    family = "seedance-2.6"
    models = {"": "bytedance/seedance-2-6"}
    caps = SEEDANCE_26


class KieVeo31Adapter(_KieVideo):
    family = "veo-3.1"
    models = {"lite": "veo-3-1"}
    caps = replace(VEO_31, lengths=Lengths(4, 8, 2), reference_lengths=Lengths(8, 8))

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        fields: dict[str, Any] = {"model": "veo3_lite", "duration": spec.duration,
                                  "resolution": spec.resolution.lower(), "aspect_ratio": spec.aspect,
                                  "generation_type": "TEXT_2_VIDEO"}
        if spec.image_urls:
            fields["image_urls"] = list(spec.image_urls)
            fields["generation_type"] = ("REFERENCE_2_VIDEO" if spec.inputs == REFERENCES
                                         else "FIRST_AND_LAST_FRAMES_2_VIDEO")
        return fields


class KieGeminiOmni12Adapter(_KieVideo):
    family = "gemini-omni-1.2-flash"
    models = {"": "google/gemini-omni-flash-1-2"}
    caps = GEMINI_OMNI
    max_reference_bytes = 20_000_000

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        fields: dict[str, Any] = {"duration": spec.duration, "resolution": spec.resolution.lower(),
                                  "aspect_ratio": spec.aspect}
        if spec.references:
            return fields | {"image_urls": list(spec.references)}
        return fields | dict(zip(("first_frame_url", "last_frame_url"), spec.frames, strict=False))


class KieMuseVideo2Adapter(_KieVideo):
    family = "muse-video-2"
    models = {"": "muse/video-2-0"}
    caps = replace(MUSE_2, aspects=WIDE_RATIOS, max_frames=0)
    max_reference_bytes = MUSE_REFERENCE_BYTES

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        fields: dict[str, Any] = {"duration": spec.duration, "resolution": spec.resolution, "ratio": spec.aspect}
        if spec.references:
            fields["reference_images"] = list(spec.references)
        return fields


class KieViduQ4Adapter(_ByMode):
    family = "vidu-q4"
    models = {"": "vidu-q4"}
    caps = VIDU_Q4

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        fields: dict[str, Any] = {"duration": spec.duration, "resolution": spec.resolution.lower(), "audio": audio}
        if spec.frames:
            return fields | {"image_url": spec.frames[0]}
        return fields | {"aspect_ratio": spec.aspect, "reference_image_urls": list(spec.references)}


class KieGrokImagineVideo15Adapter(_KieVideo):
    family = "grok-imagine-video-1.5"
    models = {"": "grok-imagine-video-1-5-preview"}
    caps = VideoCapabilities(resolutions=("480p", "720p", "1080p"), lengths=Lengths(1, 15), max_prompt_chars=4_096,
                             aspects=("16:9", "9:16", "1:1", "4:3", "3:4", "3:2", "2:3"), max_references=1,
                             mention="@image{n}", aspect_with_references=False, one_image_only=("1080p",),
                             pair_lengths=Lengths(3, 15))  # in 1 s the clip does not reach the end frame

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        fields: dict[str, Any] = {"duration": spec.duration, "resolution": spec.resolution, "enable_audio": audio,
                                  "aspect_ratio": "auto" if spec.image_urls else spec.aspect}
        if spec.references:
            return fields | {"image_urls": list(spec.references)}
        return fields | dict(zip(("first_frame_url", "last_frame_url"), spec.frames, strict=False))


KIE_VIDEO_ADAPTERS = (KieKling45Adapter, KiePixVerse7Adapter, KiePixVerse6Adapter, KieHappyWanAdapter,
                      KieSeedance26Adapter, KieSeedance25Adapter, KieVeo31Adapter, KieGeminiOmni12Adapter,
                      KieMuseVideo2Adapter, KieViduQ4Adapter, KieGrokImagineVideo15Adapter)
