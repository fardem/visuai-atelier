import re

import pytest

from visuai_atelier.paging import DEFAULT_PAGE_SIZE, PAGE_SIZES, page_numbers, page_of, page_size


def test_offered_sizes():
    assert PAGE_SIZES == (25, 50, 100) and DEFAULT_PAGE_SIZE == 50


def test_page_size_accepts_only_the_offered_sizes():
    assert [page_size(v) for v in (25, "25", "100", "7", None, "x", 50.0)] == [25, 25, 100, 50, 50, 50, 50]


def test_page_of_slices_and_clamps():
    page = page_of(120, "3", 50)
    assert (page.number, page.pages, page.start, page.end, page.first, page.last) == (3, 3, 100, 120, 101, 120)
    assert page_of(120, "99", 50).number == 3
    assert page_of(10, "abc", 25).number == 1 and page_of(10, "0", 25).number == 1 and page_of(10, None, 25).number == 1
    empty = page_of(0, "1", 50)
    assert (empty.pages, empty.start, empty.end, empty.first, empty.last) == (1, 0, 0, 0, 0)


@pytest.mark.parametrize("current, pages, expected", [
    (1, 1, [1]),
    (1, 3, [1, 2, 3]),
    (5, 9, [1, None, 4, 5, 6, None, 9]),
    (1, 9, [1, 2, None, 9]),
    (4, 7, [1, 2, 3, 4, 5, 6, 7]),
    (9, 9, [1, None, 8, 9]),
])
def test_page_numbers(current, pages, expected):
    assert page_numbers(page_of(pages * 10, current, 10)) == expected


def render_pager(page, url=None):
    from functools import partial
    from pathlib import Path

    from visuai_atelier.i18n import Translator
    from visuai_atelier.web.deps import TEMPLATES

    t = partial(Translator(Path(__file__).parent.parent / "src" / "visuai_atelier" / "i18n").t, "en")
    template = TEMPLATES.env.from_string('{% from "_pager.html" import pager with context %}{{ pager(page, url) }}')
    return template.render(page=page, url=url, t=t)


def test_pager_links_with_an_address():
    html = render_pager(page_of(120, 2, 50), "/g?path=&page=")
    assert '<nav class="pager" aria-label="Pages">' in html and "51–100 of 120" in html
    assert '<a href="/g?path=&amp;page=2" aria-current="page">2</a>' in html
    assert '<a class="pager-step" href="/g?path=&amp;page=1" aria-label="Previous page"' in html
    assert '<a class="pager-step" href="/g?path=&amp;page=3" aria-label="Next page"' in html


def test_pager_buttons_without_an_address():
    html = render_pager(page_of(120, 1, 50))
    assert '<button type="button" data-page="3">3</button>' in html
    assert '<button type="button" data-page="1" aria-current="page">1</button>' in html
    assert re.search(r'<button type="button" class="pager-step" aria-label="Previous page"[^>]*disabled', html)


def test_pager_with_one_page_shows_only_the_range():
    html = render_pager(page_of(10, 1, 50))
    assert "1–10 of 10" in html and "data-page" not in html and "pager-step" not in html


def test_pager_marks_left_out_pages():
    assert '<span class="pager-gap">…</span>' in render_pager(page_of(500, 5, 50))


def test_numbers_too_long_count_as_missing():
    assert page_size("1" * 5000) == DEFAULT_PAGE_SIZE
    assert page_of(10, "9" * 5000, 25).number == 1
    assert page_of(10, "\u00b2", 25).number == 1
