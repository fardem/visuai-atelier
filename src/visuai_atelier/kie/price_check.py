"""Compares the tables in prices.py with kie.ai's public price list. Free, creates no task:

    python -m visuai_atelier.kie.price_check
"""

import sys
from fnmatch import fnmatchcase
from typing import Any

import httpx

from . import prices

BASE_URL = "https://api.kie.ai"
PAGE_SIZE = 100
MAX_PAGES = 100
# Credits per million tokens that the GPT Image 2.6 table was calculated with
GPT26_TOKENS = {"Image Output": 5400, "Image Input": 1440, "Text Input": 900}
# Key in prices.TIERED → pattern of its rows in the list, and of the row for a reference image
TIERED_ROWS = {
    "gpt-image-2-5-sunburst": ("gpt-image-2-5-sunburst, *-to-image, {}", ""),
    "gpt-image-2-5-flare": ("gpt-image-2-5-flare, *-to-image, {}", ""),
    "gpt-image-2": ("gpt image 2, *-to-image, {}", ""),
    "nano-banana-3": ("nano-banana-3, {}", ""),
    "nano-banana-2-1": ("nano-banana-2-1, {}", ""),
    "seedream/5-5": ("seedream 5.5, * to image, {}", "seedream 5.5, input image, *"),
    "qwen3/pro": ("Qwen image 3.0 Pro, text to image, {}", "Qwen image 3.0 Pro, input, *"),
    "qwen3": ("Qwen image 3.0, text to image, {}", "Qwen image 3.0, input, *"),
    "qwen2-1": ("Qwen-Image-2.1, * to image, {}", ""),
    "flux-2/pro": ("Black Forest Labs flux-2 pro, *, 1.0s-{}", ""),
    "flux-3/klein": ("Black Forest Labs Flux 3 Klein, *, {}", ""),
    "kling-4-0/image": ("kling image 4.0, image, {}", "kling image 4.0, image, reference image *"),
}
FLAT_ROWS = {
    "nano-banana-2-lite": "nano-banana-2-lite, 1k",
    "seedream/5-flash": "seedream 5 Flash, * to image, *",
    "seedream/5-lite": "seedream 5.0 Lite, *-to-image",
    "qwen2": "Qwen Image 2, *-to-image",
    "wan/2-7-image": "wan 2.7 image",
    "wan/2-7-image-pro": "wan 2.7 image pro",
    "z-image": "Qwen z-image, text-to-image, *",
}
VIDEO_ROWS = {
    "kling-4.5-preview": "kling 4.5 preview, *-to-video, {}",
    "pixverse-v7": "pixverse-v7, * to Video, {}",
    "happywan/video": "HappyWan, video generation, {}",
    "happywan/video-prime": "HappyWan Prime, video generation, {} output video",
    "bytedance/seedance-2-5": "bytedance/seedance-2-5, {} no video",
    "bytedance/seedance-2-6": "bytedance/seedance-2-6, {} no video",
}


def expected_rows() -> list[tuple[str, float]]:
    """Pattern of `modelDescription` in the list and the credits that prices.py has for it."""
    rows: list[tuple[str, float]] = []
    for model, (_, tiers, per_reference) in prices.TIERED.items():
        pattern, reference = TIERED_ROWS[model]
        rows += [(pattern.format(tier), credits) for tier, credits in tiers.items()]
        if per_reference:
            rows.append((reference, per_reference))
    rows += [(FLAT_ROWS[model], credits) for model, credits in prices.FLAT.items()]
    for model, (_, seconds) in prices.VIDEO_SECONDS.items():
        rows += [(VIDEO_ROWS[model].format(size), credits) for size, credits in seconds.items()]
    for size, (silent, with_sound) in prices.PIXVERSE_6_SECOND.items():
        rows += [(f"pixverse-v6, *, {size}(no audio)", silent), (f"pixverse-v6, *, {size}(with audio)", with_sound)]
    rows += [(f"Google veo 3.1, *-to-video, Lite-{size}", credits) for size, credits in prices.VEO_LITE_CLIP.items()]
    rows += [(f"gpt-image-2-6-{variant}, text-to-image / image-to-image, {kind}", credits)
             for variant in ("sunburst", "flare") for kind, credits in GPT26_TOKENS.items()]
    # Two models whose prices stand in prices.credits_for itself
    rows += [("MiniMax H3 Image, *, 1K / 2K *", prices.MINIMAX_SMALL), ("MiniMax H3 Image, *, 4K *", prices.MINIMAX_LARGE),
             ("MiniMax H3 Image, *, reference image *", prices.MINIMAX_REFERENCE),
             ("seedream 5 Pro, *-to-image, 1K", prices.SEEDREAM_5_PRO["basic"]),
             ("seedream 5 Pro, *-to-image, 2K", prices.SEEDREAM_5_PRO["high"]),
             ("seedream 5 Pro, input image, *", prices.SEEDREAM_5_PRO_REFERENCE)]
    return rows


def _credits(row: dict[str, Any]) -> float | None:
    try:
        return float(row["creditPrice"])
    except (KeyError, TypeError, ValueError):
        return None


def compare(rows: list[dict[str, Any]]) -> list[str]:
    """One line per price that differs and per price that the list no longer has."""
    named = [(str(row.get("modelDescription", "")).strip(), _credits(row)) for row in rows]
    differences = []
    for pattern, expected in expected_rows():
        found = [(name, credits) for name, credits in named if fnmatchcase(name.casefold(), pattern.casefold())]
        if not found:
            differences.append(f"{pattern}: no longer in the list")
        differences += [f"{name}: Atelier {expected:g}, kie.ai {'without a price' if credits is None else f'{credits:g}'}"
                        for name, credits in found if credits != expected]
    return differences


def fetch_rows(http: httpx.Client) -> list[dict[str, Any]]:
    """All rows of the price list; httpx.HTTPError or ValueError if it cannot be read."""
    rows: list[dict[str, Any]] = []
    for number in range(1, MAX_PAGES + 1):
        response = http.post("/client/v1/model-pricing/page", json={
            "pageNum": number, "pageSize": PAGE_SIZE, "modelDescription": "", "interfaceType": ""})
        response.raise_for_status()
        try:
            data = response.json()["data"]
            page, total = data["records"], int(data["total"])
        except (KeyError, TypeError) as exc:
            raise ValueError(f"unexpected answer: {response.text[:200]}") from exc
        rows += page
        if not page or len(rows) >= total:
            break
    if not rows:
        raise ValueError("the list is empty")
    return rows


def main(http: httpx.Client | None = None) -> int:
    """0: all prices agree, 1: differences, 2: the list could not be read."""
    with http or httpx.Client(base_url=BASE_URL, timeout=30) as client:
        try:
            differences = compare(fetch_rows(client))
        except (httpx.HTTPError, ValueError) as exc:
            print(f"kie.ai price list not readable: {exc}")
            return 2
    for line in differences:
        print(line)
    if not differences:
        print(f"{len(expected_rows())} prices agree with kie.ai")
    return 1 if differences else 0


if __name__ == "__main__":
    sys.exit(main())
