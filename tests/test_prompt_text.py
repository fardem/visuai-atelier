"""prompt_text.py and web/static/prompt_text.js compose the same text. The second needs Node, as on GitHub."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from visuai_atelier.models import MENTION, ROLE_SEPARATOR
from visuai_atelier.prompt_text import clean_role, clean_text, compose_prompt, mention_name

SCRIPT = Path(__file__).parent.parent / "src" / "visuai_atelier" / "web" / "static" / "prompt_text.js"
NODE = shutil.which("node")
EMPTY = {"roles": [], "before": "", "after": "", "mention": MENTION, "separator": ROLE_SEPARATOR, "lead": ""}
CASES = json.loads((Path(__file__).parent / "prompt_text_cases.json").read_text("utf-8"))
DATA = [EMPTY | {key: value for key, value in case.items() if key not in ("name", "sent")} for case in CASES]
IDS = [case["name"] for case in CASES]


@pytest.mark.parametrize("index", range(len(CASES)), ids=IDS)
def test_composed_on_the_server(index):
    assert compose_prompt(**DATA[index]) == CASES[index]["sent"]


@pytest.fixture(scope="module")
def page():
    """Per case the text, its length, its parts and the cleaned fields, as the script answers them."""
    if not NODE:
        pytest.skip("Node is not installed")
    run = ("globalThis.window = {}; require(process.argv[1]); const text = window.promptText;"
           "const cases = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
           "console.log(JSON.stringify(cases.map((data) => ({sent: text.compose(data), parts: text.parts(data),"
           " length: text.length(text.compose(data)),"
           " names: data.roles.map((_, i) => text.mentionName(data.mention, i + 1)),"
           " roles: data.roles.map(text.cleanRole), texts: [data.before, data.after].map(text.cleanText)}))));")
    result = subprocess.run([NODE, "-e", run, str(SCRIPT)], input=json.dumps(DATA), capture_output=True, text=True,
                            timeout=30)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.mark.parametrize("index", range(len(CASES)), ids=IDS)
def test_composed_in_the_page(page, index):
    data, answer = DATA[index], page[index]
    assert answer["sent"] == CASES[index]["sent"]
    assert answer["length"] == len(answer["sent"])
    assert answer["roles"] == [clean_role(role) for role in data["roles"]]
    assert answer["texts"] == [clean_text(data["before"]), clean_text(data["after"])]
    assert answer["names"] == [mention_name(data["mention"], number) for number in range(1, len(data["roles"]) + 1)]


def test_parts_are_named_and_never_empty(page):
    by_name = dict(zip(IDS, page, strict=True))
    assert by_name["all parts"]["parts"] == [
        ["roles", "Image 1: red boat, shape and colour\nImage 2: light only"], ["before", "Film still."],
        ["prompt", "A boat"], ["after", "No text, no logo."]]
    assert by_name["a clip that is extended"]["parts"][0] == ["lead", "Continue from the last frame of @Video1."]
    assert by_name["all roles empty"]["parts"] == [["prompt", "A boat"]]
