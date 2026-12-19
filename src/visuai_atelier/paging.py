"""Pages of a long list of images: Library and Gallery."""

from dataclasses import dataclass

PAGE_SIZES = (25, 50, 100)
DEFAULT_PAGE_SIZE = 50
MAX_DIGITS = 6  # int() refuses strings of more than 4300 digits; no list has a million pages


def _number(value: object) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, str) and value.isdecimal() and len(value) <= MAX_DIGITS:
        return int(value)
    return None


def chosen_size(value: object) -> int | None:
    """The page size `value` names, None if it names none of PAGE_SIZES."""
    size = _number(value)
    return size if size in PAGE_SIZES else None


def page_size(value: object) -> int:
    """One of PAGE_SIZES, else DEFAULT_PAGE_SIZE."""
    return chosen_size(value) or DEFAULT_PAGE_SIZE


@dataclass(frozen=True)
class Page:
    number: int  # from 1
    size: int
    total: int

    @property
    def pages(self) -> int:
        return max(1, -(-self.total // self.size))

    @property
    def start(self) -> int:
        return (self.number - 1) * self.size

    @property
    def end(self) -> int:
        return min(self.start + self.size, self.total)

    @property
    def first(self) -> int:
        return self.start + 1 if self.total else 0

    @property
    def last(self) -> int:
        return self.end


def page_of(total: int, number: object, size: int) -> Page:
    """The page `number`, held between the first and the last page."""
    pages = Page(1, size, total).pages
    return Page(min(max(_number(number) or 1, 1), pages), size, total)


def page_numbers(page: Page) -> list[int | None]:
    """First, last and the pages next to the current one; None stands for the pages left out."""
    shown = sorted({1, page.pages} | {n for n in range(page.number - 1, page.number + 2) if 1 <= n <= page.pages})
    numbers: list[int | None] = []
    for n in shown:
        if numbers and n - numbers[-1] == 2:  # one page left out is shown instead of a gap
            numbers.append(n - 1)
        elif numbers and n - numbers[-1] > 2:
            numbers.append(None)
        numbers.append(n)
    return numbers
