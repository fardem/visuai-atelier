"""Compares the tables in prices.py with kie.ai's public price list. Free, creates no task:

    python -m visuai_atelier.kie.price_check
"""

import math
import sys
from collections import Counter
from collections.abc import Mapping
from fnmatch import fnmatchcase
from typing import Any, NamedTuple

import httpx

from . import prices

BASE_URL = "https://api.kie.ai"
PAGE_SIZE = 100
MAX_PAGES = 100
MAX_FACTOR = 3  # a price that rises or falls by more is likely an error or counted in another unit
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
    "muse/video-2-0": "Muse Video 2.0, video generation, {}",
    "vidu-q4": "Vidu Q4, *-to-video, {}",
    "grok-imagine-video-1-5-preview": "grok-imagine-video-1-5-preview, {}",
    "google/gemini-omni-flash-1-2": "google/gemini-omni-flash-1-2, video, {}",
}


class Row(NamedTuple):
    pattern: str  # of `modelDescription` in the list
    credits: float  # as in prices.py
    key: str = ""  # in prices.LISTED; "" for a price that other values were calculated from
    model: str = ""  # as prices.base_name() gives it


class Difference(NamedTuple):
    name: str
    ours: float  # as in prices.py
    theirs: float | None  # None: listed without a price, or not listed
    listed: bool
    used: float  # what the estimates count with from now on
    key: str = ""  # as in Row
    model: str = ""  # as in Row; always "" for a row of BeatAPI

    @property
    def taken_over(self) -> bool:
        return self.used == self.theirs


def _patterns() -> dict[str, str]:
    """Key in prices.LISTED → pattern of its rows."""
    found = dict(FLAT_ROWS)
    for model, (_, tiers, per_reference) in prices.TIERED.items():
        pattern, reference = TIERED_ROWS[model]
        found |= {f"{model} {tier}": pattern.format(tier) for tier in tiers}
        if per_reference:
            found[f"{model} reference"] = reference
    for model, (_, seconds) in prices.VIDEO_SECONDS.items():
        found |= {f"{model} {size}": VIDEO_ROWS[model].format(size) for size in seconds}
    for size in prices.PIXVERSE_6_SECOND:
        found |= {f"pixverse-v6 {size} silent": f"pixverse-v6, *, {size}(no audio)",
                  f"pixverse-v6 {size} sound": f"pixverse-v6, *, {size}(with audio)"}
    found |= {f"veo-3-1 {size}": f"Google veo 3.1, *-to-video, Lite-{size}" for size in prices.VEO_LITE_CLIP}
    return found | {
        "minimax-h3 small": "MiniMax H3 Image, *, 1K / 2K *",
        "minimax-h3 large": "MiniMax H3 Image, *, 4K *",
        "minimax-h3 reference": "MiniMax H3 Image, *, reference image *",
        "seedream/5-pro basic": "seedream 5 Pro, *-to-image, 1K",
        "seedream/5-pro high": "seedream 5 Pro, *-to-image, 2K",
        "seedream/5-pro reference": "seedream 5 Pro, input image, *",
    }


def expected_rows() -> list[Row]:
    """The rows of the list that prices.py was read from."""
    patterns = _patterns()
    return [Row(patterns[key], credits, key, key.partition(" ")[0]) for key, credits in prices.LISTED.items()] + [
        Row(f"gpt-image-2-6-{variant}, text-to-image / image-to-image, {kind}", credits, "", f"gpt-image-2-6/{variant}")
        for variant in ("sunburst", "flare") for kind, credits in GPT26_TOKENS.items()]


def _credits(row: dict[str, Any]) -> float | None:
    try:
        credits = float(row["creditPrice"])
    except (KeyError, TypeError, ValueError):
        return None
    return credits if math.isfinite(credits) else None  # float() also reads "NaN" and "Infinity"


def _next_price(offered: set[float | None], used: float) -> float:
    """The one price that all rows name, unless it is too far from the price `used` so far."""
    price = offered.pop() if len(offered) == 1 else None
    return price if price is not None and used / MAX_FACTOR <= price <= used * MAX_FACTOR else used


def differences(rows: list[dict[str, Any]], changed: Mapping[str, float] | None = None) -> list[Difference]:
    """The prices that differ from prices.py and the prices that the list no longer has, in credits.

    `changed` holds the prices taken over before, by key.
    """
    named = [(str(row.get("modelDescription", "")).strip(), _credits(row)) for row in rows]
    result = []
    for pattern, ours, key, model in expected_rows():
        found = [(name, credits) for name, credits in named if fnmatchcase(name.casefold(), pattern.casefold())]
        used = (changed or {}).get(key, ours)
        if key:
            used = _next_price({credits for _, credits in found}, used)
        if not found:
            result.append(Difference(pattern, ours, None, False, used, key, model))
        result += [Difference(name, ours, credits, True, used, key, model)
                   for name, credits in found if credits != ours]
    return result


def gone_models(found: list[Difference]) -> set[str]:
    """The models without any row left in the list."""
    rows = Counter(row.model for row in expected_rows())
    missing = Counter(difference.model for difference in found if not difference.listed)
    return {model for model, count in rows.items() if missing[model] == count}


def compare(rows: list[dict[str, Any]]) -> list[str]:
    """One line per difference."""
    return [f"{name}: Atelier {ours:g}, kie.ai {'without a price' if theirs is None else f'{theirs:g}'}" if listed
            else f"{name}: no longer in the list" for name, ours, theirs, listed, *_ in differences(rows)]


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
            lines = compare(fetch_rows(client))
        except (httpx.HTTPError, ValueError) as exc:
            print(f"kie.ai price list not readable: {exc}")
            return 2
    for line in lines:
        print(line)
    if not lines:
        print(f"{len(expected_rows())} prices agree with kie.ai")
    return 1 if lines else 0


if __name__ == "__main__":
    sys.exit(main())
