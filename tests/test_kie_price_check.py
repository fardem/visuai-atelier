"""kie/price_check.py: the tables of kie/prices.py against kie.ai's public price list."""

import json

import httpx
import pytest

from visuai_atelier.kie import prices
from visuai_atelier.kie.price_check import Difference, compare, differences, expected_rows, fetch_rows, main


def listed(**changed: float) -> list[dict]:
    """A price list that agrees with the tables; `changed` sets the price of rows by the start of their name."""
    rows = []
    for pattern, credits in expected_rows():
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
    assert Difference("nano-banana-2-lite, 1k", prices.FLAT["nano-banana-2-lite"], None, False) in found
    assert {(d.theirs, d.listed) for d in found if d.name.startswith("kling 4.5 preview")} == {(1.0, True)}


def test_every_table_is_covered():
    values = {credits for _, credits in expected_rows()}
    wanted = set(prices.FLAT.values())
    for _, tiers, per_reference in prices.TIERED.values():
        wanted |= set(tiers.values()) | ({per_reference} if per_reference else set())
    for _, seconds in prices.VIDEO_SECONDS.values():
        wanted |= set(seconds.values())
    wanted |= {value for pair in prices.PIXVERSE_6_SECOND.values() for value in pair}
    wanted |= set(prices.VEO_LITE_CLIP.values())
    assert wanted <= values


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
