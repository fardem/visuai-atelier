"""The video models on reAPI. Fields and limits follow the docs and request schemas read on 21.12.2026.

Those of Muse Video 2, Vidu Q4 and Grok Imagine Video follow those read on 22.12.2026 and the test jobs of that day,
those of Gemini Omni the docs and test jobs of 23.12.2026.
"""

from dataclasses import replace
from typing import Any

from . import MENTION
from .video import (GEMINI_OMNI, HAPPYWAN, HAPPYWAN_PRIME, KLING_45, MB, MUSE_2, MUSE_REFERENCE_BYTES, PIXVERSE_6,
                    PIXVERSE_7, PIXVERSE_7_REFERENCE_PIXELS, SEEDANCE_25, SEEDANCE_26, SEEDANCE_REFERENCE_PIXELS, VEO_31,
                    VIDU_Q4, WIDE_RATIOS, Lengths, VideoAdapter, VideoCapabilities, VideoSpec, named_references,
                    ratio_of_clip)


class _ReapiVideo(VideoAdapter):
    def _payload(self, model: str, fields: dict[str, Any]) -> dict[str, Any]:
        return {"model": model, **fields}


class Kling45Adapter(_ReapiVideo):
    family = "kling-4.5-preview"
    models = {"": "kling-4-5-preview"}
    caps = KLING_45
    max_reference_bytes = 30 * MB
    reference_formats = ("png", "jpg")

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        fields: dict[str, Any] = {"duration": spec.duration, "resolution": spec.resolution}
        if not spec.frames:
            return fields | {"aspect_ratio": spec.aspect}
        return fields | dict(zip(("first_frame_image", "last_frame_image"), spec.frames, strict=False))


class PixVerse7Adapter(_ReapiVideo):
    family = "pixverse-v7"
    models = {"": "pixverse-v7"}
    caps = PIXVERSE_7
    max_reference_bytes = 10 * MB
    max_reference_pixels = PIXVERSE_7_REFERENCE_PIXELS

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        fields: dict[str, Any] = {"duration": spec.duration, "resolution": spec.resolution.lower(), "audio": audio}
        if spec.frames:
            return fields | {"image_urls": list(spec.frames)}
        if spec.references:
            fields["image_references"] = named_references(spec.references, "url")
        return fields | {"aspect_ratio": spec.aspect}


class PixVerse6Adapter(_ReapiVideo):
    family = "pixverse-v6"
    models = {"": "pixverse-v6"}
    caps = replace(PIXVERSE_6, pair_lengths=Lengths(5, 8, 3))

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        fields: dict[str, Any] = {"duration": spec.duration, "resolution": spec.resolution, "audio": audio}
        if len(spec.frames) == 2:
            return fields | {"first_frame_image": spec.frames[0], "last_frame_image": spec.frames[1]}
        if spec.frames:
            return fields | {"image_urls": list(spec.frames)}
        return fields | {"size": spec.aspect}


def _media(types: tuple[str, ...], urls: tuple[str, ...]) -> list[dict[str, str]]:
    return [{"type": kind, "url": url} for kind, url in zip(types, urls, strict=False)]


class HappyWanAdapter(_ReapiVideo):
    family = "happywan"
    models = {"": "happywan", "prime": "happywan-prime"}
    max_reference_bytes = 30 * MB

    def capabilities(self, variant: str, channel: str) -> VideoCapabilities:
        self.model_id(variant, channel)
        return replace(HAPPYWAN_PRIME if variant == "prime" else HAPPYWAN, mention=MENTION)

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        fields: dict[str, Any] = {"duration": spec.duration, "resolution": spec.resolution.upper(), "audio": audio}
        # reAPI ignores the *_url fields of the model's llms.txt without an error; only `media` counts.
        if spec.frames:
            types = ("first_frame", "last_frame")
            return fields | {"ratio": "adaptive", "media": _media(types, spec.frames)}
        if spec.references:
            fields |= {"reference_task_type": "reference",
                       "media": _media(("reference_image",) * len(spec.references), spec.references)}
        return fields | {"ratio": spec.aspect}


class _Seedance(_ReapiVideo):
    max_reference_bytes = 30 * MB
    max_reference_pixels = SEEDANCE_REFERENCE_PIXELS

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        fields: dict[str, Any] = {"duration": spec.duration, "resolution": spec.resolution.lower(),
                                  "generate_audio": audio, "size": "adaptive" if spec.frames else spec.aspect}
        if spec.frames:
            fields["image_with_roles"] = [{"url": url, "role": role} for url, role in
                                          zip(spec.frames, ("first_frame", "last_frame"), strict=False)]
        elif spec.references:
            fields["image_urls"] = list(spec.references)
        return fields


class Seedance25Adapter(_Seedance):
    family = "seedance-2.5"
    models = {"": "seedance-2.5-pr"}
    channels = ("pr", "eco", "face")
    ids = {"pr": "seedance-2.5-pr", "eco": "doubao-seedance-2.5-eco", "face": "doubao-seedance-2.5-face"}
    resolutions = {"pr": ("480p", "720p", "1080p"), "eco": ("720p", "1080p"), "face": SEEDANCE_25.resolutions}

    def model_id(self, variant: str, channel: str) -> str:
        super().model_id(variant, channel)
        return self.ids[channel]

    def capabilities(self, variant: str, channel: str) -> VideoCapabilities:
        self.model_id(variant, channel)
        return replace(SEEDANCE_25, resolutions=self.resolutions[channel])


class Seedance26Adapter(_Seedance):
    family = "seedance-2.6"
    models = {"": "seedance-2-6"}
    caps = SEEDANCE_26


class Veo31Adapter(_ReapiVideo):
    family = "veo-3.1"
    models = {"lite": "veo3.1-lite", "quality": "veo3.1-quality"}  # veo3.1-fast is listed, but every job is refused
    limits = {"lite": replace(VEO_31, max_frames=0, max_references=0), "quality": replace(VEO_31, max_references=0)}

    def capabilities(self, variant: str, channel: str) -> VideoCapabilities:
        self.model_id(variant, channel)
        return self.limits[variant]

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        fields: dict[str, Any] = {"duration": spec.duration, "resolution": spec.resolution.lower(),
                                  "aspect_ratio": spec.aspect}
        return fields | {"image_urls": list(spec.frames), "generation_type": "frame"} if spec.frames else fields


class Flux3VideoAdapter(_ReapiVideo):
    family = "flux-3-video"
    models = {"": "flux-3-video"}
    caps = VideoCapabilities(resolutions=("720p", "1080p"), lengths=Lengths(5, 20), max_prompt_chars=20_000,
                             aspects=(*WIDE_RATIOS, "2:1"))
    levels = {"720p": "hd", "1080p": "fhd"}

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        fields: dict[str, Any] = {"duration": spec.duration, "resolution": self.levels[spec.resolution], "audio": audio,
                                  "aspect_ratio": "auto" if spec.frames else spec.aspect}
        if spec.frames:
            fields["image_urls"] = list(spec.frames)
        return fields


class GeminiOmni12Adapter(_ReapiVideo):
    family = "gemini-omni-1.2-flash"
    models = {"": "gemini-omni-1-2"}
    caps = replace(GEMINI_OMNI, upscaled=("1080p", "4K"))

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        fields: dict[str, Any] = {"duration": spec.duration, "resolution": spec.resolution.lower(),
                                  "aspect_ratio": spec.aspect}
        if spec.references:  # without the type a single reference becomes the start frame
            return fields | {"image_urls": list(spec.references), "omni_reference_task_type": "reference"}
        return fields | dict(zip(("first_frame_image", "last_frame_image"), spec.frames, strict=False))


class MuseVideo2Adapter(_ReapiVideo):
    family = "muse-video-2"
    models = {"": "muse-video-2"}
    # Without the name of the clip in the prompt reAPI makes an unrelated one, without an error.
    caps = replace(MUSE_2, extend_lead="Continue from the last frame of @Video1.")
    max_reference_bytes = MUSE_REFERENCE_BYTES
    max_clip_bytes = 40 * MB

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        if spec.source_clip:
            return {"duration": spec.duration, "resolution": spec.resolution, **ratio_of_clip(spec, "aspect_ratio"),
                    "generation_type": "extend", "previous_video": spec.source_clip}
        fields: dict[str, Any] = {"duration": spec.duration, "resolution": spec.resolution,
                                  "aspect_ratio": "auto" if spec.frames else spec.aspect}
        if spec.references:
            return fields | {"generation_type": "reference", "image_urls": list(spec.references)}
        if spec.frames:
            fields["generation_type"] = "first_last" if len(spec.frames) == 2 else "frame"
        return fields | dict(zip(("first_frame_image", "last_frame_image"), spec.frames, strict=False))


class ViduQ4Adapter(_ReapiVideo):
    family = "vidu-q4"
    models = {"": "viduq4-preview"}
    caps = VIDU_Q4

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        fields: dict[str, Any] = {"duration": spec.duration, "resolution": spec.resolution.lower(), "audio": audio}
        if spec.frames:
            return fields | {"first_frame_image": spec.frames[0]}
        # Without the role a single reference becomes the start frame.
        return fields | {"aspect_ratio": spec.aspect,
                         "image_with_roles": [{"url": url, "role": "reference_image"} for url in spec.references]}


class GrokImagineVideo15Adapter(_ReapiVideo):
    family = "grok-imagine-video-1.5"
    models = {"": "grok-imagine-video-1.5-official"}
    # reAPI ignores `aspect_ratio` and `audio`: the clip has the shape of the start frame and always sound.
    caps = VideoCapabilities(resolutions=("480p", "720p"), lengths=Lengths(6, 15), max_prompt_chars=10_000, aspects=(),
                             max_frames=1, min_images=1, settings=())

    def _fields(self, spec: VideoSpec, audio: bool) -> dict[str, Any]:
        return {"duration": spec.duration, "resolution": spec.resolution, "image_urls": list(spec.frames)}


REAPI_VIDEO_ADAPTERS = (Kling45Adapter, PixVerse7Adapter, PixVerse6Adapter, HappyWanAdapter, Seedance26Adapter,
                        Seedance25Adapter, Veo31Adapter, GeminiOmni12Adapter, Flux3VideoAdapter, MuseVideo2Adapter,
                        ViduQ4Adapter, GrokImagineVideo15Adapter)
