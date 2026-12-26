"""beatapi/prices.py and price_check.py against a stored copy of BeatAPI's price list."""

import json
from pathlib import Path

import httpx
import pytest

from visuai_atelier.beatapi.price_check import UNITS, differences, fetch_rows, main, read_rows
from visuai_atelier.beatapi.prices import LISTED, credits_for, gpt26_tokens

# GET /v1/pricing on 25.12.2026, only the models of the Atelier
TEXT = (Path(__file__).parent / "data" / "beatapi_pricing.json").read_text()


@pytest.fixture
def rows() -> dict:
    return read_rows(json.loads(TEXT))


def http(text: str = TEXT, status: int = 200) -> httpx.Client:
    return httpx.Client(base_url="https://api.beatapi.test",
                        transport=httpx.MockTransport(lambda request: httpx.Response(status, text=text)))


def test_the_tables_agree_with_the_list(rows):
    assert differences(rows) == [] and fetch_rows(http()) == rows
    assert set(LISTED) <= set(rows) and set(UNITS) == {key for key in LISTED if not key.endswith(" reference")}


@pytest.mark.parametrize("theirs,used", [(0.012, 0.012), (0.09, 0.008), (0.0001, 0.008), (None, 0.008)])
def test_a_changed_price_is_taken_over_only_within_reason(rows, theirs, used):
    rows["muse-image-2-image"] = theirs, "1 image"
    (found,) = differences(rows)
    assert (found.name, found.ours, found.theirs, found.listed, found.used) == (
        "muse-image-2-image", 0.008, theirs, True, used)


def test_a_price_taken_over_before_is_the_measure(rows):
    rows["muse-image-2-image"] = 0.03, "1 image"
    (found,) = differences(rows, {"muse-image-2-image": 0.02})
    assert found.used == 0.03


def test_a_row_of_another_unit_or_without_an_entry_is_not_taken_over(rows):
    rows["muse-image-2-image"] = 0.009, "4 images"
    del rows["happywan-480p"]
    found = {difference.name: difference for difference in differences(rows)}
    assert set(found) == {"muse-image-2-image", "happywan-480p"}
    assert (found["muse-image-2-image"].theirs, found["muse-image-2-image"].used) == (None, 0.008)
    assert not found["happywan-480p"].listed


@pytest.mark.parametrize("data", [{}, {"data": {"groups": []}}, {"data": {"groups": [{"model": "x"}]}}, [], None])
def test_a_list_of_another_structure_is_an_error(data):
    with pytest.raises(ValueError):
        read_rows(data)


def test_the_command(capsys):
    assert main(http()) == 0 and f"{len(LISTED)} prices agree" in capsys.readouterr().out
    assert main(http(TEXT.replace('"beatapiUsd": 0.008,', '"beatapiUsd": 0.009,').replace(
        '"beatapiUsd": 0.008}', '"beatapiUsd": 0.009}'))) == 1
    assert "muse-image-2-image: Atelier 0.008, BeatAPI 0.009" in capsys.readouterr().out
    assert main(http(status=500)) == 2


# Billed for test jobs of 23.12. and 25.12.2026, Gemini Omni at its price since 25.12.2026
@pytest.mark.parametrize("model,input,usd", [
    ("gpt-image-2.6-sunburst-beta", {"aspect_ratio": "16:9", "resolution": "1K"}, 0.005),
    ("gpt-image-2.6-sunburst-beta", {"aspect_ratio": "16:9", "resolution": "4K"}, 0.045),
    ("muse-image-2", {"aspect_ratio": "4:3"}, 0.008),
    ("seedream-5.5", {"resolution": "1.5K"}, 0.0149),
    ("muse-video-2", {"resolution": "720p", "duration": 4, "reference_images": ["a"] * 11}, 0.04),
    ("grok-imagine-video-1.5", {"resolution": "480p", "duration": 1, "reference_images": ["a", "b"]}, 0.025),
    ("happywan", {"resolution": "480p", "duration": 4, "images": ["a", "b"]}, 0.1412),
    ("kling-v4.5-preview", {"resolution": "480p", "duration": 4, "images": ["a"], "draft": True}, 0.196),
    ("veo-3.1", {"resolution": "720p", "quality": "fast", "reference_images": ["a", "b"]}, 0.3),
    ("gemini-omni-1.2-flash", {"resolution": "720p", "duration": 3, "reference_images": ["a", "b"]}, 0.063),
])
def test_estimates_match_what_was_billed(model, input, usd):
    assert credits_for(model, input) == pytest.approx(usd, abs=0.0001)


def test_gpt_image_26_is_estimated_by_tokens():
    assert gpt26_tokens(1408, 480, "max") == 2120  # billed for a test job
    assert credits_for("gpt-image-2.6-sunburst", {"size": "1408x480", "quality": "max"}) == pytest.approx(0.05097, abs=0.0005)
    one = credits_for("gpt-image-2.6-sunburst", {"size": "1408x480", "quality": "max", "images": ["a"]})
    assert one > credits_for("gpt-image-2.6-sunburst", {"size": "1408x480", "quality": "low", "images": ["a"]})


def test_references_and_several_images():
    assert credits_for("seedream-5.5", {"resolution": "1.5K", "images": ["a"] * 4}) == pytest.approx(0.0377)
    assert credits_for("seedream-5-pro", {"resolution": "1K", "images": ["a"]}) == pytest.approx(0.0364)
    assert credits_for("kling-image-v4", {"resolution": "2K", "n": 3, "images": ["a"]}) == pytest.approx(0.1805)
    assert credits_for("seedream-5.5-beta", {"resolution": "3K", "images": ["a"] * 4}) == 0.06


def test_an_unknown_model_or_level_has_no_price():
    assert credits_for("other", {}) is None and credits_for("qwen-image-2.1", {"resolution": "8K"}) is None
    assert credits_for("happywan", {"resolution": "4K", "duration": 4}) is None
