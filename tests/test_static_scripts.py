"""Plain checks on the page scripts in web/static."""

import collections
import re
from pathlib import Path

import pytest

STATIC = Path(__file__).parent.parent / "src" / "visuai_atelier" / "web" / "static"
SCRIPTS = sorted(path for path in STATIC.glob("*.js") if not path.name.endswith(".min.js"))


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda path: path.name)
def test_no_function_is_declared_twice_in_the_same_scope(script):
    # Each script is one IIFE: its own functions start at two spaces; a second declaration replaces the first.
    names = re.findall(r"^  function (\w+)\(", script.read_text("utf-8"), re.M)
    assert [name for name, count in collections.Counter(names).items() if count > 1] == []


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda path: path.name)
def test_names_go_into_texts_as_they_are(script):
    # In a replacement given as text "$&" stands for the match; a file can be named so.
    assert re.findall(r"\.replace\(\"\{(?:name|path)\}\", (?!function).*", script.read_text("utf-8")) == []
