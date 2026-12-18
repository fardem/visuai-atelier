"""Target sizes offered in the user interface (docs/concept.md §6)."""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ..errors import UserError


@dataclass(frozen=True)
class SizeOption:
    aspect: str
    tier: str
    width: int
    height: int


SIZE_OPTIONS: tuple[SizeOption, ...] = (
    SizeOption("16:9", "HD", 1280, 720),
    SizeOption("16:9", "Full HD", 1920, 1080),
    SizeOption("16:9", "QHD", 2560, 1440),
    SizeOption("16:9", "4K UHD", 3840, 2160),
    SizeOption("9:16", "HD", 720, 1280),
    SizeOption("9:16", "Full HD", 1080, 1920),
    SizeOption("9:16", "QHD", 1440, 2560),
    SizeOption("4:3", "XGA", 1024, 768),
    SizeOption("4:3", "Full HD", 1440, 1080),
    SizeOption("4:3", "QXGA", 2048, 1536),
    SizeOption("3:4", "XGA", 768, 1024),
    SizeOption("3:4", "Full HD", 1080, 1440),
    SizeOption("1:1", "1K", 1024, 1024),
    SizeOption("1:1", "2K", 2048, 2048),
    SizeOption("21:9", "Full HD", 2560, 1080),
)


def aspects() -> list[str]:
    """Aspect ratios in table order, each once."""
    return list(dict.fromkeys(option.aspect for option in SIZE_OPTIONS))


def tiers(aspect: str) -> list[SizeOption]:
    return [option for option in SIZE_OPTIONS if option.aspect == aspect]


def find_size(aspect: str, tier: str) -> SizeOption:
    for option in SIZE_OPTIONS:
        if option.aspect == aspect and option.tier == tier:
            return option
    raise UserError(f"unknown size: {aspect} {tier}", "error.size")


def pick_tier(aspect: str, tier: str) -> str:
    """tier if the aspect ratio offers it, else Full HD, else its first size."""
    names = [option.tier for option in tiers(aspect)]
    if not names:
        raise UserError(f"unknown aspect ratio: {aspect}", "error.size")
    return tier if tier in names else ("Full HD" if "Full HD" in names else names[0])


def fit_pixel_range(width: int, height: int, min_pixels: int, max_pixels: int) -> tuple[int, int]:
    """Size to request from a model that takes min_pixels to max_pixels.

    Inside the range the size stays as it is. Outside, it is scaled in the same aspect ratio and both edges
    are rounded to a multiple of 16: up below the minimum, down above the maximum, so the limit holds.
    """
    pixels = width * height
    if min_pixels <= pixels <= max_pixels:
        return width, height
    factor = math.sqrt((min_pixels if pixels < min_pixels else max_pixels) / pixels)
    if pixels < min_pixels:
        return tuple(16 * math.ceil(edge * factor / 16) for edge in (width, height))
    return tuple(16 * math.floor(edge * factor / 16) for edge in (width, height))


def fit_edges(width: int, height: int, max_edge: int) -> tuple[int, int]:
    """Size in the same aspect ratio whose longer edge is at most max_edge; a size inside stays as it is."""
    longer = max(width, height)
    if longer <= max_edge:
        return width, height
    return round(width * max_edge / longer), round(height * max_edge / longer)


def _ratio_value(aspect: str) -> float:
    width, height = aspect.split(":")
    return int(width) / int(height)


def closest_ratio(aspect: str, accepted: Sequence[str]) -> str:
    """aspect if accepted, else the accepted ratio nearest to it."""
    if aspect in accepted:
        return aspect
    target = math.log(_ratio_value(aspect))
    # On a log scale 2:1 and 1:2 are equally far from 1:1.
    return min(accepted, key=lambda other: abs(math.log(_ratio_value(other)) - target))


def smallest_tier(target: SizeOption, tier_pixels: Mapping[str, int]) -> str:
    """First tier, in mapping order, with at least as many pixels as the target; else the last tier."""
    pixels = target.width * target.height
    return next((tier for tier, limit in tier_pixels.items() if limit >= pixels), [*tier_pixels][-1])
