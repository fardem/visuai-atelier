"""The start of a text file in the encoding it was saved in."""

import codecs

import pytest

from visuai_atelier.textfile import TEXT_LIMIT, decode_text, read_text


@pytest.mark.parametrize("text, encoding", [
    ("Grüße, Işık söndü – 東京\r\n\tŽižek", "utf-8"),
    ("Grüße, Işık söndü", "utf-8-sig"),
    ("Grüße, Işık söndü 😀", "utf-16"),
    ("Grüße, Işık söndü", "utf-16-le"),
    ("Grüße, Işık söndü", "utf-16-be"),
    ("Привет, мир. Как дела?", "utf-16-le"),
    ("Işık söndü, gece ŞĞİ", "cp1254"),
    ("Grüße aus Köln", "cp1252"),
    ("Žižek", "cp1252"),
    ("", "utf-8"),
])
def test_encodings(tmp_path, text, encoding):
    file = tmp_path / "a.txt"
    file.write_bytes(text.encode(encoding))
    assert read_text(file) == (text, False)


def test_big_endian_with_a_byte_order_mark():
    assert decode_text(codecs.BOM_UTF16_BE + "Grüße".encode("utf-16-be")) == "Grüße"


def test_single_zero_bytes_do_not_make_utf16():
    assert decode_text("Grüße an alle, die das lesen".encode() + b"\0") == "Grüße an alle, die das lesen"
    assert decode_text("Grüße".encode() + bytes(500)) == "Grüße"


def test_a_byte_that_no_encoding_knows_is_replaced():
    assert decode_text(b"\x8eivot \x81") == "Život \ufffd"


@pytest.mark.parametrize("encoding, lead, repeated", [
    ("utf-8", "a", "ü"), ("utf-8", "", "東"), ("utf-16-le", "a", "ab😊"), ("utf-16", "", "ab😊")])
def test_a_character_cut_at_the_limit_keeps_utf8(tmp_path, encoding, lead, repeated):
    file = tmp_path / "a.txt"
    whole = lead + repeated * TEXT_LIMIT
    data = whole.encode(encoding)
    with pytest.raises(UnicodeDecodeError):
        data[:TEXT_LIMIT].decode(encoding)
    file.write_bytes(data)
    text, shortened = read_text(file)
    assert shortened and whole.startswith(text)
    assert TEXT_LIMIT - 4 <= len(text.encode(encoding)) < TEXT_LIMIT


def test_long_text_is_shortened_and_control_characters_go(tmp_path):
    file = tmp_path / "a.txt"
    file.write_bytes(b"x" * TEXT_LIMIT)
    assert read_text(file) == ("x" * TEXT_LIMIT, False)
    file.write_bytes(b"x" * TEXT_LIMIT + b"y")
    assert read_text(file) == ("x" * TEXT_LIMIT, True)
    file.write_bytes("a\x1b[31m\x07b\tc\r\nd\x0c\x7f\u0085e".encode())
    assert read_text(file) == ("a[31mb\tc\r\nde", False)
