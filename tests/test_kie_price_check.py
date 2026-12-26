"""kie/price_check.py: the tables of kie/prices.py against kie.ai's public price list."""

import json

import httpx
import pytest

from visuai_atelier.kie import prices
from visuai_atelier.kie.price_check import Difference, compare, differences, expected_rows, fetch_rows, main
from visuai_atelier.service_check import built_in_ids


def listed(**changed: float) -> list[dict]:
    """A price list that agrees with the tables; `changed` sets the price of rows by the start of their name."""
    rows = []
    for pattern, credits, *_ in expected_rows():
        name = pattern.replace("*", "x")
        rows.append({"modelDescription": name, "creditPrice": str(credits)})
    for start, credits in changed.items():
        for row in rows:
            if row["modelDescription"].startswith(start):
                row["creditPrice"] = str(credits)
    return rows


def test_no_difference_when_the_list_agrees():
    assert compare(listed()) == []


def test_a_changed_price_is_named_with_both_values():
    rows = listed()
    row = next(row for row in rows if row["modelDescription"].startswith("kling 4.5 preview") and "1080p" in row["modelDescription"])
    row["creditPrice"] = "50.1"
    assert compare(rows) == [f"{row['modelDescription']}: Atelier 44.2, kie.ai 50.1"]


def test_letter_case_and_number_format_do_not_matter():
    rows = [row | {"modelDescription": row["modelDescription"].upper()} for row in listed()]
    rows[0]["creditPrice"] = f"{float(rows[0]['creditPrice']):.3f}"
    assert compare(rows) == []


def test_a_price_that_left_the_list_is_named():
    rows = [row for row in listed() if not row["modelDescription"].startswith("nano-banana-2-lite")]
    assert compare(rows) == ["nano-banana-2-lite, 1k: no longer in the list"]


@pytest.mark.parametrize("price", ["NaN", "Infinity"])
def test_a_price_that_is_no_amount_counts_as_missing(price):
    rows = listed()
    rows[0]["creditPrice"] = price
    assert [(d.theirs, d.listed) for d in differences(rows)] == [(None, True)]


def test_an_unreadable_price_is_a_difference():
    rows = listed()
    rows[0]["creditPrice"] = ""
    assert len(compare(rows)) == 1


def test_a_difference_holds_both_prices_and_whether_the_row_is_listed():
    rows = [row for row in listed(**{"kling 4.5 preview": 1}) if not row["modelDescription"].startswith("nano-banana-2-lite")]
    found = differences(rows)
    credits = prices.FLAT["nano-banana-2-lite"]
    assert Difference("nano-banana-2-lite, 1k", credits, None, False, credits, "nano-banana-2-lite",
                      "nano-banana-2-lite") in found
    assert {(d.theirs, d.listed) for d in found if d.name.startswith("kling 4.5 preview")} == {(1.0, True)}


def test_every_table_is_covered():
    values = {row.credits for row in expected_rows()}
    wanted = set(prices.FLAT.values())
    for _, tiers, per_reference in prices.TIERED.values():
        wanted |= set(tiers.values()) | ({per_reference} if per_reference else set())
    for _, seconds in prices.VIDEO_SECONDS.values():
        wanted |= set(seconds.values())
    wanted |= {value for pair in prices.PIXVERSE_6_SECOND.values() for value in pair}
    wanted |= set(prices.VEO_LITE_CLIP.values())
    assert wanted <= values


def test_every_model_on_kie_has_a_row():
    models = {row.model for row in expected_rows()}
    assert {prices.base_name(name) for name in built_in_ids("kie")} == models


@pytest.mark.parametrize("row,key", [
    ("Muse Video 2.0, video generation, 720p", "muse/video-2-0 720p"),
    ("Vidu Q4, image-to-video, 540p", "vidu-q4 540p"),
    ("Vidu Q4, reference-to-video, 2k", "vidu-q4 2k"),
    ("grok-imagine-video-1-5-preview, 1080p", "grok-imagine-video-1-5-preview 1080p"),
])
def test_the_rows_of_the_list_are_found(row, key):
    """Names as in kie.ai's list."""
    found = differences(listed() + [{"modelDescription": row, "creditPrice": "9999"}])
    assert [(difference.name, difference.key) for difference in found] == [(row, key)]


# ---- Prices taken over from the list ----

ROW, KEY = "Qwen Image 2, x-to-image", "qwen2"  # 5.6 credits in prices.py


def offered(*credits, changed=None) -> list[tuple[float | None, float]]:
    """(price in the list, price used from now on) of the differences when the rows of KEY cost `credits`."""
    rows = [row for row in listed() if row["modelDescription"] != ROW]
    rows += [{"modelDescription": ROW, "creditPrice": str(price)} for price in credits]
    found = differences(rows, changed)
    assert {difference.key for difference in found} <= {KEY}
    return [(difference.theirs, difference.used) for difference in found]


def test_every_price_but_the_tokens_of_gpt_image_can_be_taken_over():
    without_key = [row.pattern for row in expected_rows() if not row.key]
    assert len(without_key) == 6 and all(name.startswith("gpt-image-2-6") for name in without_key)
    assert {row.key: row.credits for row in expected_rows() if row.key} == prices.LISTED


@pytest.mark.parametrize("credits", [6.2, 1.9, 16.7])
def test_a_changed_price_is_used(credits):
    assert offered(credits) == [(credits, credits)]
    assert offered(credits, credits) == [(credits, credits)] * 2


@pytest.mark.parametrize("credits", [[56], [1.6], [0], [-5.6], [""], ["NaN"], [], [6.2, 5.8], [6.2, ""]])
def test_a_doubtful_price_is_only_reported(credits):
    found = offered(*credits)
    assert found and {used for _, used in found} == {5.6}
    assert {used for _, used in offered(*credits, changed={KEY: 5.0})} == {5.0}  # taken over before


def test_the_price_in_use_counts_for_the_next_step():
    assert offered(18, changed={KEY: 6.2}) == [(18, 18)]
    assert offered(18, changed={KEY: 5.6}) == [(18, 5.6)]


def test_a_changed_token_price_is_only_reported():
    [first, second] = differences(listed(**{"gpt-image-2-6-sunburst": 5000, "gpt-image-2-6-flare": 5400}))[:2]
    assert (first.theirs, first.used, first.key, first.taken_over) == (5000, 5400, "", False)
    assert second.used == second.ours


def answering(pages: list[list[dict]], status: int = 200) -> httpx.Client:
    total = sum(map(len, pages))

    def answer(request: httpx.Request) -> httpx.Response:
        number = json.loads(request.content)["pageNum"]
        assert request.url.path == "/client/v1/model-pricing/page"
        return httpx.Response(status, json={"code": 200, "data": {"total": total, "records": pages[number - 1]}})

    return httpx.Client(transport=httpx.MockTransport(answer), base_url="https://api.kie.ai")


def test_all_pages_are_read():
    rows = listed()
    assert fetch_rows(answering([rows[:5], rows[5:]])) == rows


def test_an_empty_page_ends_the_reading():
    rows = listed()
    client = answering([rows, []])
    assert len(fetch_rows(client)) == len(rows)


@pytest.mark.parametrize("rows,code,text", [
    (listed(), 0, "prices agree"),
    (listed(**{"kling 4.5 preview": 1}), 1, "Atelier 11.8, kie.ai 1"),
])
def test_command_reports_and_sets_the_exit_code(capsys, rows, code, text):
    assert main(answering([rows])) == code
    assert text in capsys.readouterr().out


def test_command_without_a_readable_list(capsys):
    assert main(answering([listed()], status=503)) == 2
    assert "price list not readable" in capsys.readouterr().out
