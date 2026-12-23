"""BeatAPI prices in USD, read from its price list on 22.12.2026. price_check.py compares them with the list."""

import math
from collections.abc import Mapping
from typing import Any

# A key is "<model>-<level>", the `id` of the row in the list; models are named as in the payload.
IMAGES: dict[str, dict[str, float]] = {  # one image
    "gpt-image-2.6-sunburst-beta": {"1k": 0.015, "2k": 0.025, "4k": 0.035},
    "gpt-image-2.6-flare-beta": {"1k": 0.013, "2k": 0.022, "4k": 0.03},
    "gpt-image-2.5-sunburst": {"1k": 0.013, "2k": 0.018, "4k": 0.03},
    "gpt-image-2.5-flare": {"1k": 0.013, "2k": 0.018, "4k": 0.03},
    "gpt-image-2": {"1k": 0.013, "2k": 0.02, "4k": 0.03},
    "nano-banana-3-beta": {"1k": 0.025, "2k": 0.025, "4k": 0.035},
    "nano-banana-2.1": {"1k": 0.016, "2k": 0.018, "4k": 0.035},
    "nano-banana-2-lite": {"1k": 0.015},
    "seedream-5.5-beta": {"1k": 0.017, "2k": 0.025, "3k": 0.06},
    "seedream-5.5": {"1.5k": 0.0149, "2k": 0.0264},
    "seedream-5-pro": {"1k": 0.0344, "2k": 0.0688},
    "seedream-5-lite": {"2k": 0.0252},
    "qwen-image-2.1": {"1k": 0.01, "2k": 0.048},
    "kling-image-v4": {"2k": 0.0593, "4k": 0.0893},
    "muse-image-2": {"image": 0.008},
}
CLIPS: dict[str, dict[str, float]] = {  # 8 seconds in 16:9
    "kling-v4.5-preview": {"480p": 0.392, "1080p": 1.2608},
    "pixverse-v7": {"480p": 0.269952, "720p": 0.539904, "1080p": 1.079808, "2k": 2.02464},
    "happywan": {"480p": 0.2824, "720p": 0.5648, "1080p": 1.1296},
    "happywan-prime": {"480p": 0.4232, "720p": 0.8472, "1080p": 1.6944},
    "seedance-2.5": {"480p": 0.774512, "720p": 1.5633, "1080p": 3.869168, "4k": 6.612759},
    "seedance-2.6": {"720p": 1.570248, "1080p": 3.876984, "4k": 6.2532},
    "muse-video-2": {"720p": 0.08},
    "grok-imagine-video-1.5": {"480p": 0.2, "720p": 0.4, "1080p": 0.72},
    "gemini-omni-1.2-flash": {"720p": 0.392, "1080p": 0.5824, "4k": 1.1704},
}
VEO: dict[str, dict[str, float]] = {  # one clip, always 8 seconds
    "veo-3.1-lite": {"720p": 0.15, "1080p": 0.25, "4k": 0.75},
    "veo-3.1-fast": {"720p": 0.3, "1080p": 0.4, "4k": 0.9},
}
RATES: dict[str, dict[str, float]] = {  # per million tokens
    "gpt-image-2.6-sunburst": {"input": 4, "image-input": 6.4, "output": 24},
    "gpt-image-2.6-flare": {"input": 4, "image-input": 6.4, "output": 24},
    "minimax-h3-image": {"input": 1.61, "image-input": 1.05, "output": 2.66},
    "minimax-h3-image-highspeed": {"input": 1.61, "image-input": 2.1, "output": 5.32},
}
REFERENCE = {"seedream-5.5": 0.0057, "seedream-5-lite": 0.002, "kling-image-v4": 0.0026}  # per reference and task
SEEDREAM_5_PRO_REFERENCE = 0.002  # from the page of the model; the list does not name it

LISTED = {f"{model}-{level}": usd for table in (IMAGES, CLIPS, VEO, RATES) for model, levels in table.items()
          for level, usd in levels.items()} | {f"{model} reference": usd for model, usd in REFERENCE.items()}

CLIP_SECONDS = 8
SEEDANCE = ("seedance-2.5", "seedance-2.6")  # billed by frames: 24 per second and one more
# Quality of GPT Image 2.6 → patches along the longer edge. medium and max give BeatAPI's prices exactly, high and
# xhigh those of kie/prices.py; low is within 5 % of them.
GPT26_PATCHES = {"low": 33, "medium": 43, "high": 48, "xhigh": 64, "max": 96}
GPT26_PROMPT_TOKENS = 110  # a prompt of usual length
GPT26_REFERENCE_TOKENS = 1530
MINIMAX_SMALL_PIXELS = 4_500_000  # as in kie/prices.py
MINIMAX_OUTPUT_TOKENS = {"small": 4096, "large": 16384}
MINIMAX_PROMPT_TOKENS, MINIMAX_REFERENCE_TOKENS = 3000, 2048


def _pixel_size(size: str) -> tuple[int, int]:
    width, height = size.split("x")
    return int(width), int(height)


def _gpt_level(size: str) -> str:
    """The level that a GPT image of this size is billed as."""
    pixels = math.prod(_pixel_size(size))
    return "1k" if pixels <= 2_097_152 else "2k" if pixels <= 5_898_240 else "4k"


def gpt26_tokens(width: int, height: int, quality: str) -> int:
    """Output tokens of one image."""
    patches = GPT26_PATCHES[quality]
    short = round(patches * min(width, height) / max(width, height))
    return math.ceil(patches * short * (2_000_000 + width * height) / 4_000_000)


def _token_counts(model: str, input: Mapping[str, Any], references: int) -> dict[str, int]:
    width, height = _pixel_size(input["size"])
    if model.startswith("minimax"):
        size = "small" if width * height <= MINIMAX_SMALL_PIXELS else "large"
        return {"output": MINIMAX_OUTPUT_TOKENS[size], "input": MINIMAX_PROMPT_TOKENS,
                "image-input": MINIMAX_REFERENCE_TOKENS * references}
    return {"output": gpt26_tokens(width, height, input["quality"]), "input": GPT26_PROMPT_TOKENS,
            "image-input": GPT26_REFERENCE_TOKENS * references}


def credits_for(model: str, input: Mapping[str, Any], changed: Mapping[str, float] | None = None) -> float | None:
    """USD (1 credit = 1 $) for one task, or None without a known price.

    `input` is the payload without `model`; `changed` replaces prices of LISTED.
    """
    price = LISTED | dict(changed or {})
    references = len(input.get("images") or ())
    level = str(input.get("resolution", "")).lower()
    if model in RATES:
        usd = sum(price[f"{model}-{kind}"] * tokens / 1_000_000
                  for kind, tokens in _token_counts(model, input, references).items())
    elif model in IMAGES:
        if model == "muse-image-2":
            level = "image"
        elif model == "nano-banana-2-lite":
            level = "1k"
        elif "size" in input:
            level = _gpt_level(input["size"])
        usd = price.get(f"{model}-{level}")
        if usd is not None:
            per_reference = (SEEDREAM_5_PRO_REFERENCE if model == "seedream-5-pro"
                             else price.get(f"{model} reference", 0))
            usd = usd * input.get("n", 1) + per_reference * references
    elif model == "veo-3.1":
        usd = price.get(f"{model}-{input['quality']}-{level}")
    elif model in CLIPS:
        usd = price.get(f"{model}-{level}")
        if usd is not None:
            seconds = input["duration"]
            usd *= (24 * seconds + 1) / (24 * CLIP_SECONDS + 1) if model in SEEDANCE else seconds / CLIP_SECONDS
    else:
        usd = None
    return None if usd is None else round(usd, 6)
