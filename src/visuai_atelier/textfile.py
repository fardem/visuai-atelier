"""The start of a text file as text, whatever encoding it was saved in."""

import codecs
import re
from pathlib import Path

TEXT_LIMIT = 200 * 1024  # bytes read of a file
READABLE = frozenset({"txt", "srt", "md"})  # extensions; a PDF opens in the browser
MARKS = ((codecs.BOM_UTF8, "utf-8-sig"), (codecs.BOM_UTF16_LE, "utf-16"), (codecs.BOM_UTF16_BE, "utf-16"))
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")  # all but tab and line ends
NON_ASCII = re.compile(r"[^\x00-\x7f]")


def _utf16_without_mark(data: bytes) -> str | None:
    """Spaces and Latin letters have a zero byte in UTF-16, always the first or always the second of the two."""
    first, second = data[0::2].count(0), data[1::2].count(0)
    more, fewer = max(first, second), min(first, second)
    if more <= 2 * fewer or more * 10 < len(data) // 2:  # at least one character in ten
        return None
    return "utf-16-be" if first > second else "utf-16-le"


def decode_text(data: bytes, cut: bool = False) -> str:
    """The text without control characters. `cut`: the file goes on, so a character half at the end is left out."""

    def decoded(encoding: str, errors: str) -> str:
        return codecs.getincrementaldecoder(encoding)(errors).decode(data, final=not cut)

    marked = next((encoding for mark, encoding in MARKS if data.startswith(mark)), None)
    if encoding := marked or _utf16_without_mark(data):
        return CONTROL.sub("", decoded(encoding, "replace"))
    text = decoded("utf-8", "replace")
    broken = text.count("\ufffd") - data.count("\ufffd".encode())
    if broken * 4 <= len(NON_ASCII.findall(text)) - broken:  # at most one in five; text in another encoding breaks more
        return CONTROL.sub("", text)
    # Turkish before Western: cp1252 differs in six letters that German and English lack, and in Ž and ž, which
    # cp1254 refuses.
    try:
        text = decoded("cp1254", "strict")
    except UnicodeDecodeError:
        text = decoded("cp1252", "replace")
    return CONTROL.sub("", text)


def read_text(path: Path) -> tuple[str, bool]:
    """The text in the first TEXT_LIMIT bytes, and whether the file is longer."""
    with path.open("rb") as file:
        data = file.read(TEXT_LIMIT + 1)
    shortened = len(data) > TEXT_LIMIT
    return decode_text(data[:TEXT_LIMIT], shortened), shortened
