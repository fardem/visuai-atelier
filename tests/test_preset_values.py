"""web/static/preset_values.js: what differs from a preset and what an update takes over. Needs Node, as on GitHub."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "src" / "visuai_atelier" / "web" / "static" / "preset_values.js"
NODE = shutil.which("node")

IMAGE = {
    "id": 1, "version": 3, "name": "Style", "project": "", "service": "", "before": "Film still.", "after": "No text.",
    "values": {"model": "gpt-image-2.5:sunburst", "channel": "", "aspect": "16:9", "tier": "Full HD", "count": "2",
               "quality": "max", "complexity": "high"},
}
IMAGE_FORM = {
    "fields": {"kind": "image", "provider": "openai", "model": "gpt-image-2.5:sunburst", "channel": "standard",
               "service": "reapi", "service_for": "", "service_from": "", "fixed_service": "", "aspect": "16:9",
               "tier": "Full HD", "count": "2", "quality": "max", "complexity": "high"},
    "firstChannel": "standard", "defaults": {"quality": "max", "complexity": "high"}, "hidden": [],
    "texts": {"before": "Film still.", "after": "No text.", "omitBefore": False, "omitAfter": False},
    "lengthFromText": None, "group": "gpt-image", "usable": ["reapi", "kie"], "offered": ["reapi", "kie"],
    "channels": {"reapi": ["standard", "adobe", "official"], "kie": ["standard"], "beatapi": ["standard", "official"]},
}
VIDEO = {
    "id": 2, "version": 1, "name": "Start frame", "project": "", "service": "", "before": "", "after": "",
    "values": {"model": "kling-4.5-preview", "channel": "", "inputs": "frames", "aspect": "16:9", "tier": "720p",
               "duration": "5", "audio": "on"},
}
VIDEO_FORM = {
    "fields": {"kind": "video", "provider": "kuaishou", "model": "kling-4.5-preview", "channel": "standard",
               "service": "reapi", "service_for": "", "service_from": "", "fixed_service": "", "inputs": "frames",
               "aspect": "16:9", "tier": "720p", "duration": "5", "audio": "on"},
    "firstChannel": "standard", "defaults": {"audio": "on"}, "ratio": "16:9", "hidden": [],
    "texts": {"before": "", "after": "", "omitBefore": False, "omitAfter": False},
    "lengthFromText": None, "group": "kling-video", "usable": ["reapi", "kie"], "offered": ["reapi", "kie"],
    "channels": {"reapi": ["standard", "adobe", "official"], "kie": ["standard"], "beatapi": ["standard", "official"]},
}


def changed(base: dict, **parts) -> dict:
    """A copy with other parts; a dict is laid over the one there, and None in it takes the key away."""
    def part(old, new):
        if not isinstance(new, dict):
            return new
        return {key: value for key, value in (old | new).items() if value is not None}
    return base | {key: part(base[key], new) for key, new in parts.items()}


def diff(key: str, old: str, new: str) -> dict:
    return {"key": key, "from": old, "to": new}


OTHER_MODEL = {"provider": "google", "model": "nano-banana-3", "quality": None, "complexity": None,
               "thinking_level": "medium"}
OTHER_DEFAULTS = {"quality": None, "complexity": None, "thinking_level": "high"}
AT_KIE = {"service": "kie", "service_for": "gpt-image", "service_from": "hand"}

# name: (preset, form, differences, what an update changes in the preset)
CASES = {
    "unchanged image": (IMAGE, IMAGE_FORM, [], {}),
    "unchanged clip": (VIDEO, VIDEO_FORM, [], {}),
    "every value, in the order of the page": (
        IMAGE,
        changed(IMAGE_FORM, fields={"channel": "adobe", "aspect": "1:1", "tier": "QHD", "count": "1", "quality": "low",
                                    "complexity": "low"}, texts={"before": "Drawing.", "after": "No logo."}),
        [diff("channel", "", "adobe"), diff("aspect", "16:9", "1:1"), diff("tier", "Full HD", "QHD"),
         diff("count", "2", "1"), diff("quality", "max", "low"), diff("complexity", "high", "low"),
         diff("before", "Film still.", "Drawing."), diff("after", "No text.", "No logo.")],
        {"values": {"channel": "adobe", "aspect": "1:1", "tier": "QHD", "count": "1", "quality": "low",
                    "complexity": "low"}, "before": "Drawing.", "after": "No logo."}),
    "every value of a clip": (
        VIDEO,
        changed(VIDEO_FORM, fields={"inputs": "references", "aspect": "9:16", "tier": "1080p", "duration": "8",
                                    "audio": "off"}),
        [diff("inputs", "frames", "references"), diff("aspect", "16:9", "9:16"), diff("tier", "720p", "1080p"),
         diff("duration", "5", "8"), diff("audio", "on", "off")],
        {"values": {"inputs": "references", "aspect": "9:16", "tier": "1080p", "duration": "8", "audio": "off"}}),
    "length from the text": (
        VIDEO, changed(VIDEO_FORM, fields={"duration": "8"}, lengthFromText=8), [], {}),
    "ratio that does not apply": (
        VIDEO, changed(VIDEO_FORM, fields={"aspect": "9:16"}, hidden=["aspect"]), [], {}),
    "ratio that the preset lacks, at its default": (
        changed(VIDEO, values={"aspect": None}), VIDEO_FORM, [], {"values": {"aspect": "16:9"}}),
    "ratio that the preset lacks, changed": (
        changed(VIDEO, values={"aspect": None}), changed(VIDEO_FORM, fields={"aspect": "3:2"}),
        [diff("aspect", "16:9", "3:2")], {"values": {"aspect": "3:2"}}),
    "setting that the preset lacks, at its default": (
        changed(IMAGE, values={"quality": None}), IMAGE_FORM, [], {"values": {"quality": "max"}}),
    "setting that the preset lacks, changed": (
        changed(IMAGE, values={"quality": None}), changed(IMAGE_FORM, fields={"quality": "low"}),
        [diff("quality", "max", "low")], {"values": {"quality": "low"}}),
    "setting that the shown service lacks": (
        changed(IMAGE, values={"quality": "low"}),
        changed(IMAGE_FORM, fields=AT_KIE | {"quality": None}, defaults={"quality": None}), [], {}),
    "first channel under another name": (
        VIDEO, changed(VIDEO_FORM, fields={"channel": "pr"}, firstChannel="pr"), [], {}),
    "back to the first channel": (
        changed(IMAGE, values={"channel": "adobe"}), IMAGE_FORM, [diff("channel", "adobe", "")],
        {"values": {"channel": ""}}),
    "channel that the shown service lacks": (
        changed(IMAGE, values={"channel": "adobe"}), changed(IMAGE_FORM, fields=AT_KIE, hidden=["channel"]), [], {}),
    "other model, its service lacks the channel of the preset": (
        changed(IMAGE, values={"channel": "adobe"}),
        changed(IMAGE_FORM, fields=OTHER_MODEL | AT_KIE, defaults=OTHER_DEFAULTS, hidden=["channel"]),
        [diff("model", "gpt-image-2.5:sunburst", "nano-banana-3")],
        {"values": {"model": "nano-banana-3", "channel": "", "quality": None, "complexity": None,
                    "thinking_level": "medium"}}),
    "service chosen by hand, as in Settings": (IMAGE, changed(IMAGE_FORM, fields=AT_KIE), [], {}),
    "service chosen by hand and back": (
        changed(IMAGE, service="reapi"), changed(IMAGE_FORM, fields=AT_KIE | {"service": "reapi"}), [], {}),
    "service chosen by hand, fixed in the preset": (
        changed(IMAGE, service="reapi"), changed(IMAGE_FORM, fields=AT_KIE), [diff("service", "reapi", "kie")],
        {"service": "kie"}),
    "fixed service without a key": (
        changed(IMAGE, service="kie"), changed(IMAGE_FORM, usable=["reapi"]), [], {}),
    "fixed service without a key that lacks the new model": (
        changed(IMAGE, service="kie"),
        changed(IMAGE_FORM, fields=OTHER_MODEL, defaults=OTHER_DEFAULTS, usable=["reapi"], offered=["reapi"]),
        [diff("model", "gpt-image-2.5:sunburst", "nano-banana-3"), diff("service", "kie", "reapi")],
        {"service": "reapi", "values": {"model": "nano-banana-3", "quality": None, "complexity": None,
                                        "thinking_level": "medium"}}),
    "fixed service that is shown and takes no jobs": (
        changed(IMAGE, service="reapi"), changed(IMAGE_FORM, usable=[]), [], {}),
    "kie.ai becomes the fixed service of a preset with a channel": (
        changed(IMAGE, service="reapi", values={"channel": "official"}),
        changed(IMAGE_FORM, fields=AT_KIE, hidden=["channel"]), [diff("service", "reapi", "kie")],
        {"service": "kie", "values": {"channel": ""}}),
    "BeatAPI becomes the fixed service and lacks the channel": (
        changed(IMAGE, service="reapi", values={"channel": "adobe"}),
        changed(IMAGE_FORM, fields=AT_KIE | {"service": "beatapi"}, usable=["reapi", "beatapi"],
                offered=["reapi", "kie", "beatapi"], hidden=["channel"]),
        [diff("service", "reapi", "beatapi")], {"service": "beatapi", "values": {"channel": ""}}),
    "channel at the substitute for kie.ai": (
        changed(IMAGE, service="kie"), changed(IMAGE_FORM, fields={"channel": "official"}, usable=["reapi"]),
        [diff("channel", "", "official")], {}),
    "other model": (
        changed(IMAGE, service="reapi", values={"channel": "adobe"}),
        changed(IMAGE_FORM, fields=OTHER_MODEL | {"service": "kie", "tier": "QHD", "count": "1"},
                defaults=OTHER_DEFAULTS, group="nano-banana"),
        [diff("model", "gpt-image-2.5:sunburst", "nano-banana-3"), diff("service", "reapi", "kie"),
         diff("tier", "Full HD", "QHD"), diff("count", "2", "1")],
        {"service": "kie", "values": {"model": "nano-banana-3", "channel": "", "tier": "QHD", "count": "1",
                                      "quality": None, "complexity": None, "thinking_level": "medium"}}),
    "other model, another channel than its first": (
        IMAGE,
        changed(IMAGE_FORM, fields=OTHER_MODEL | {"channel": "official"}, defaults=OTHER_DEFAULTS),
        [diff("model", "gpt-image-2.5:sunburst", "nano-banana-3")],
        {"values": {"model": "nano-banana-3", "channel": "official", "quality": None, "complexity": None,
                    "thinking_level": "medium"}}),
    "other model, length from the text and ratio that does not apply": (
        VIDEO,
        changed(VIDEO_FORM, fields={"model": "veo-3.1:lite", "aspect": "9:16", "duration": "8", "audio": None},
                defaults={"audio": None}, hidden=["aspect"], lengthFromText=8),
        [diff("model", "kling-4.5-preview", "veo-3.1:lite")],
        {"values": {"model": "veo-3.1:lite", "aspect": "9:16", "audio": None}}),
    "text left out": (
        IMAGE, changed(IMAGE_FORM, texts={"omitBefore": True}), [diff("before", "Film still.", "")], {}),
    "text emptied": (
        IMAGE, changed(IMAGE_FORM, texts={"after": " \n"}), [diff("after", "No text.", "")], {}),
    "text changed and left out": (
        IMAGE, changed(IMAGE_FORM, texts={"after": "No logo.", "omitAfter": True}), [diff("after", "No text.", "")],
        {}),
    "text added": (
        VIDEO, changed(VIDEO_FORM, texts={"before": "Film still."}), [diff("before", "", "Film still.")],
        {"before": "Film still."}),
    "blanks around a text": (
        IMAGE, changed(IMAGE_FORM, texts={"before": " \tFilm still.\r\n", "after": "\nNo text. "}), [], {}),
    "blanks around a changed text": (
        IMAGE, changed(IMAGE_FORM, texts={"before": "\n Drawing.\n\nInk. \n"}),
        [diff("before", "Film still.", "Drawing.\n\nInk.")], {"before": "Drawing.\n\nInk."}),
    "only blank, tab and line break count as blanks": (
        IMAGE, changed(IMAGE_FORM, texts={"before": "\u00a0Film still."}),
        [diff("before", "Film still.", "\u00a0Film still.")], {"before": "\u00a0Film still."}),
}
# Left out or replaced: the form still differs from the updated preset.
STILL_DIFFERENT = {"text left out", "text emptied", "text changed and left out", "channel at the substitute for kie.ai"}


@pytest.fixture(scope="module")
def results():
    if not NODE:
        pytest.skip("Node is not installed")
    run = ("globalThis.window = {}; require(process.argv[1]);"
           "const { differences, merged } = window.presetValues;"
           "const cases = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
           "console.log(JSON.stringify(cases.map(([preset, form]) => {"
           "  const update = merged(preset, form);"
           "  return { update, differences: differences(preset, form), preset,"
           "    left: differences({ ...preset, ...update }, form) };"
           "})));")
    result = subprocess.run([NODE, "-e", run, str(SCRIPT)], input=json.dumps([case[:2] for case in CASES.values()]),
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    return dict(zip(CASES, json.loads(result.stdout), strict=True))


@pytest.mark.parametrize("name", CASES)
def test_differences(results, name):
    assert results[name]["differences"] == CASES[name][2]


@pytest.mark.parametrize("name", CASES)
def test_merged(results, name):
    preset, _, _, update = CASES[name]
    expected = changed(preset, **update)
    assert results[name]["update"] == {key: expected[key] for key in ("values", "before", "after", "service")}
    assert results[name]["preset"] == preset  # the script leaves its arguments as they are


@pytest.mark.parametrize("name", CASES)
def test_nothing_differs_after_an_update(results, name):
    assert bool(results[name]["left"]) == (name in STILL_DIFFERENT)
