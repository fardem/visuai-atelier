"""kie.ai credits per task, read from its price list on 22.12.2026. price_check.py compares them with the list.

GPT Image 2.6 is billed by tokens; its values are kie.ai's estimates per size and quality.
"""

from collections.abc import Mapping
from typing import Any

GPT26_QUALITIES = ("low", "medium", "high", "xhigh", "max")
_GPT26_WIDE = ((2.72, 3.56, 8.41), (4.99, 6.54, 15.42), (5.82, 7.63, 18.01), (10.35, 13.56, 32.02),
               (23.28, 30.51, 72.05))
_GPT26_CLASSIC = ((3.04, 5.60, 11.13), (5.36, 9.91, 19.67), (6.50, 12.00, 23.83), (11.56, 21.34, 42.36),
                  (26.00, 48.02, 95.31))
# Aspect ratio → per quality (GPT26_QUALITIES) the credits at 1K, 2K and 4K
GPT26_CREDITS = {
    "1:1": ((4.44, 9.00, 14.95), (7.82, 15.90, 26.43), (9.48, 19.27, 32.02), (16.86, 34.25, 56.93),
            (37.93, 77.07, 128.08)),
    "16:9": _GPT26_WIDE,
    "9:16": _GPT26_WIDE,
    "4:3": _GPT26_CLASSIC,
    "3:4": _GPT26_CLASSIC,
    "21:9": ((2.38, 3.25, 5.31), (4.01, 5.45, 8.91), (5.09, 6.94, 11.33), (8.73, 11.89, 19.43), (19.88, 27.09, 44.26)),
}
GPT26_PROMPT = 0.1  # a prompt of usual length
GPT26_REFERENCE = 2.2

GPT_TIERS = {"1K": 6.0, "2K": 10.0, "4K": 16.0}
NANO_BANANA_TIERS = {"1K": 4.0, "2K": 6.0, "4K": 9.0}
SEEDREAM_55_TIERS = {"1K": 3.6, "1.5K": 3.6, "2K": 6.3, "3K": 14.2}
MINIMAX_SMALL_PIXELS = 4_500_000  # up to here the price "small"
MINIMAX = {"small": 1.8, "large": 5.5, "reference": 0.5}
SEEDREAM_5_PRO = {"basic": 7.0, "high": 14.0, "reference": 0.5}  # reference: from the second one on

# Model without the text-to-image or image-to-image ending → (input field, credits per value, credits per reference)
TIERED: dict[str, tuple[str, dict[str, float], float]] = {
    "gpt-image-2-5-sunburst": ("resolution", GPT_TIERS, 0),
    "gpt-image-2-5-flare": ("resolution", GPT_TIERS, 0),
    "gpt-image-2": ("resolution", GPT_TIERS, 0),
    "nano-banana-3": ("resolution", NANO_BANANA_TIERS, 0),
    "nano-banana-2-1": ("resolution", NANO_BANANA_TIERS, 0),
    "seedream/5-5": ("size", SEEDREAM_55_TIERS, 1.44),
    "qwen3/pro": ("resolution", {"1K": 6.4, "2K": 12.0}, 0.5),
    "qwen3": ("resolution", {"1K": 4.8, "2K": 4.8}, 0.5),
    "qwen2-1": ("resolution", {"1K": 4.0, "2K": 8.0}, 0),
    "flux-2/pro": ("resolution", {"1K": 5.0, "2K": 7.0}, 0),
    "flux-3/klein": ("resolution", {"1K": 1.6, "2K": 2.5, "4K": 6.5}, 0),
    "kling-4-0/image": ("resolution", {"2k": 11.3, "4k": 17.0}, 0.5),
}
FLAT = {
    "nano-banana-2-lite": 4.0,
    "seedream/5-flash": 3.24,
    "seedream/5-lite": 5.5,
    "qwen2": 5.6,
    "wan/2-7-image": 4.8,
    "wan/2-7-image-pro": 12.0,
    "z-image": 0.8,
}
# Video model → (input field, credits per second and value), without a reference video
VIDEO_SECONDS: dict[str, tuple[str, dict[str, float]]] = {
    "kling-4.5-preview": ("resolution", {"480p": 11.8, "1080p": 44.2}),
    "pixverse-v7": ("quality", {"480p": 7.2, "720p": 14.2, "1080p": 28.4, "2k": 53.4}),
    "happywan/video": ("resolution", {"480P": 10.0, "720P": 20.0, "1080P": 40.0}),
    "happywan/video-prime": ("resolution", {"480P": 13.6, "720P": 28.0, "1080P": 56.0, "4K": 102.0}),
    "bytedance/seedance-2-5": ("resolution", {"480p": 28.0, "720p": 63.0, "1080p": 158.0, "4k": 251.0}),
    "bytedance/seedance-2-6": ("resolution", {"720p": 66.5, "1080p": 167.5, "4k": 267.0}),
    "muse/video-2-0": ("resolution", {"720p": 6.0}),
    "vidu-q4": ("resolution", {"540p": 7.2, "720p": 15.2, "1080p": 19.2, "2k": 30.4, "4k": 62.4}),
    "grok-imagine-video-1-5-preview": ("resolution", {"480p": 2.4, "720p": 4.5, "1080p": 8.0}),
    "google/gemini-omni-flash-1-2": ("resolution", {"360p": 4.0, "720p": 9.0, "1080p": 10.0, "4k": 22.0}),
}
# Credits per second without and with sound
PIXVERSE_6_SECOND = {"360p": (4.0, 5.6), "540p": (5.6, 7.2), "720p": (7.2, 9.6), "1080p": (14.4, 18.4)}
VEO_LITE_CLIP = {"720p": 30.0, "1080p": 35.0, "4k": 150.0}  # credits per clip of any length
REFERENCE_FIELDS = ("input_urls", "image_input", "image_urls", "image_url")
_ENDINGS = ("-text-to-image", "-image-to-image", "/text-to-image", "/image-to-image", "/image-edit",
            "-edit-image", "/text-to-video", "/image-to-video", "/reference-to-video", "/transition")


def _listed() -> dict[str, float]:
    """"<model> <value>" → credits, for every price that kie.ai's list names as it is; GPT Image 2.6 is not among them.

    The prices taken over from the list (kie/settings.py KEY_PRICES) are stored under the same names.
    """
    tables = {model: tiers | ({"reference": per_reference} if per_reference else {})
              for model, (_, tiers, per_reference) in TIERED.items()}
    tables |= {model: seconds for model, (_, seconds) in VIDEO_SECONDS.items()}
    tables |= {
        "pixverse-v6": {f"{size} {sound}": credits for size, pair in PIXVERSE_6_SECOND.items()
                        for sound, credits in zip(("silent", "sound"), pair, strict=True)},
        "veo-3-1": VEO_LITE_CLIP,
        "minimax-h3": MINIMAX,
        "seedream/5-pro": SEEDREAM_5_PRO,
    }
    return FLAT | {f"{model} {value}": credits for model, table in tables.items() for value, credits in table.items()}


LISTED = _listed()


def _base(model: str) -> str:
    return next((model.removesuffix(ending) for ending in _ENDINGS if model.endswith(ending)), model)


def _gpt26(input: dict[str, Any], references: int) -> float | None:
    sizes = GPT26_CREDITS.get(input.get("aspect_ratio", ""))
    quality, resolution = input.get("quality"), input.get("resolution")
    if sizes is None or quality not in GPT26_QUALITIES or resolution not in GPT_TIERS:
        return None
    return (sizes[GPT26_QUALITIES.index(quality)][[*GPT_TIERS].index(resolution)] + GPT26_PROMPT
            + GPT26_REFERENCE * references)


def credits_for(model: str, input: dict[str, Any], changed: Mapping[str, float] | None = None) -> float | None:
    """Credits for one task, or None when the list has no price for it. `changed` replaces prices of LISTED."""
    base = _base(model)
    price = LISTED | dict(changed or {})
    references = next((len(input[field]) for field in REFERENCE_FIELDS if input.get(field)), 0)
    images = input.get("n") or input.get("count") or input.get("num_images") or 1
    if base.startswith("gpt-image-2-6/"):
        credits = _gpt26(input, references)
    elif base == "minimax-h3":
        small = input["width"] * input["height"] <= MINIMAX_SMALL_PIXELS
        credits = price[f"{base} {'small' if small else 'large'}"] + price[f"{base} reference"] * references
    elif base == "seedream/5-pro":
        credits = price[f"{base} {input['quality']}"] + price[f"{base} reference"] * max(references - 1, 0)
    elif base in VIDEO_SECONDS:
        field, _ = VIDEO_SECONDS[base]
        credits = price[f"{base} {input[field]}"] * input["duration"]
    elif base == "pixverse-v6":
        sound = "sound" if input["generate_audio_switch"] else "silent"
        credits = price[f"{base} {input['quality']} {sound}"] * input["duration"]
    elif base == "veo-3-1":
        credits = price[f"{base} {input['resolution']}"]
    elif base in TIERED:
        field, _, _ = TIERED[base]
        credits = price.get(f"{base} {input.get(field, '')}")
        if credits is not None:
            credits = credits * images + price.get(f"{base} reference", 0) * references
    else:
        credits = price.get(base)
        if credits is not None:
            credits *= images
    return None if credits is None else round(credits, 2)
