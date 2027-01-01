"""Compares the tables in prices.py with BeatAPI's public price list. Free, creates no task:

    python -m visuai_atelier.beatapi.price_check
"""

import math
import sys
from collections.abc import Mapping
from typing import Any

import httpx

from ..kie.price_check import MAX_FACTOR, Difference
from . import prices

BASE_URL = "https://api.beatapi.io"
# Key in prices.LISTED → what the `spec` of its row must name: a price for another unit is not a changed price.
UNITS = {f"{model}-{level}": unit
         for table, unit in ((prices.IMAGES, "1 image"), (prices.CLIPS, "8 sec"), (prices.RATES, "per 1M tokens"))
         for model, levels in table.items() for level in levels}
# Key in prices.LISTED → its model
MODELS = {f"{model}-{level}": model for table in (prices.IMAGES, prices.CLIPS, prices.RATES)
          for model, levels in table.items() for level in levels} | {
              f"{model} reference": model for model in prices.REFERENCE}


def _usd(row: Mapping[str, Any]) -> float | None:
    usd = row["beatapiUsd"]
    return float(usd) if isinstance(usd, int | float) and math.isfinite(usd) else None


def read_rows(data: Any) -> dict[str, tuple[float | None, str]]:
    """Key as in prices.LISTED → (USD, wording) for every row; ValueError if the list has another structure."""
    rows: dict[str, tuple[float | None, str]] = {}
    try:
        for group in data["data"]["groups"]:
            for row in [*group["specs"], *group.get("tokenRates", [])]:
                rows[row["id"]] = _usd(row), row["spec"]
                for extra in row.get("surcharges", []):
                    model = row["id"].rpartition("-")[0]
                    if extra["unit"] == "reference_image" and model in prices.REFERENCE:
                        rows.setdefault(f"{model} reference", (_usd(extra), extra["spec"]))
    except (AttributeError, KeyError, TypeError) as exc:
        raise ValueError("unexpected structure of the price list") from exc
    if not rows:
        raise ValueError("the list is empty")
    return rows


def differences(rows: Mapping[str, tuple[float | None, str]],
                changed: Mapping[str, float] | None = None) -> list[Difference]:
    """The prices that differ from prices.py and those that the list no longer has.

    `changed` holds the prices taken over before, by key.
    """
    result = []
    for key, ours in prices.LISTED.items():
        used = (changed or {}).get(key, ours)
        theirs, wording = rows.get(key, (None, ""))
        if UNITS.get(key, "") not in wording:
            theirs = None
        if theirs is not None and used / MAX_FACTOR <= theirs <= used * MAX_FACTOR:
            used = theirs
        if theirs != ours:
            result.append(Difference(key, ours, theirs, key in rows, used, key, MODELS[key]))
    return result


def fetch_rows(http: httpx.Client) -> dict[str, tuple[float | None, str]]:
    """The price list; httpx.HTTPError or ValueError if it cannot be read."""
    response = http.get("/v1/pricing")
    response.raise_for_status()
    return read_rows(response.json())


def main(http: httpx.Client | None = None) -> int:
    """0: all prices agree, 1: differences, 2: the list could not be read."""
    with http or httpx.Client(base_url=BASE_URL, timeout=30) as client:
        try:
            found = differences(fetch_rows(client))
        except (httpx.HTTPError, ValueError) as exc:
            print(f"BeatAPI price list not readable: {exc}")
            return 2
    for name, ours, theirs, listed, *_ in found:
        print(f"{name}: Atelier {ours:g}, BeatAPI {'without a price' if theirs is None else f'{theirs:g}'}" if listed
              else f"{name}: no longer in the list")
    if not found:
        print(f"{len(prices.LISTED)} prices agree with BeatAPI")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
