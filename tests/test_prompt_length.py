"""web/static/prompt_length.js: the clip length a prompt names. Needs Node, as on GitHub."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "src" / "visuai_atelier" / "web" / "static" / "prompt_length.js"
NODE = shutil.which("node")

TIMELINE = """Single continuous shot, 35 mm lens, 24–70 mm zoom, 16:9, warm light at 4800K, 40% haze.
0–2 s: She looks up.
2–5 s: The camera moves in, 2–4 s of rain.
5–8 s: She smiles."""

CASES = [
    # timeline from 0
    (TIMELINE, 8),
    ("0-2s: a, 2-5s: b", 5),
    ("[0s-2s] a [2s-6s] b", 6),
    ("0 s to 3 s wide shot, 3 s to 9 s close-up", 9),
    ("(0:00–0:05) a\n(0:05–0:12) b", 12),
    ("00:00 - 00:04 a, 00:04 - 01:10 b", 70),
    ("0 bis 3 Sekunden: Totale. 3 bis 7 Sekunden: nah.", 7),
    ("0–2 sn: geniş plan. 2–6 sn: yakın plan.", 6),
    ("0-3 saniye: geniş. 3-10 saniye: yakın.", 10),
    ("Seconds 0–3: a\nSeconds 3–6: b", 6),
    ("Sekunde 0-3: a, Sekunde 3-7: b", 7),
    ("0–2 s: a. 3–5 s: b. 6–8 s: c.", 8),  # whole seconds counted without overlap
    ("5–8 s: c. 0–2 s: a. 2–5 s: b.", 8),
    ("0–2.5 s: a, 2.5–7.2 s: b", 8),
    ("0–2,5 s: a", 3),
    ("0–5 s: all of it, 1–2 s: a blink", 5),
    ("0–3 s: a, 3–6 s: b. The song has a break at 30–45 s.", 6),
    ("**0–2 s** a\n**2–4 s** b", 4),
    # a named duration goes first
    ("Duration: 8 s. 0–2 s: a", 8),
    ("duration 10 seconds", 10),
    ("A clip with a length of 6 sec", 6),
    ("**Duration:** 12s", 12),
    ('{"duration": "7s", "camera": "static"}', 7),
    ("Total duration = 0:15", 15),
    ("Dauer: 8 Sekunden", 8),
    ("Gesamtdauer: 9 s", 9),
    ("Länge: 5 Sek.", 5),
    ("Süre: 8 sn", 8),
    ("Toplam süre: 11 saniye", 11),
    ("DURATION: 8 S", 8),
    # described as a shot of that length
    ("An 8-second shot of a harbour", 8),
    ("A 10 second continuous cinematic video", 10),
    ("15s clip, neon", 15),
    ("Ein 8-Sekunden-Clip im Regen", 8),
    ("Eine 6 Sekunden lange Aufnahme", 6),
    ("8 saniyelik tek çekim", 8),
    # no length of the clip
    ("", None),
    ("A harbour at dusk, 4800K, 40%, 16:9, 24–70 mm, f/2.8, 1/50 s", None),
    ("2–4 s of silence, then rain", None),
    ("After 3 seconds the shot widens", None),
    ("Hold for 2 s before the scene opens", None),
    ("A 2-second pause before the shot", None),
    ("From 0 to 100 km/h in 3 s", None),
    ("0–100 % opacity", None),
    ("The 1970s to 1980s, 0–2 slides", None),
    ("Between 9:15 and 9:45, 9:15–9:45", None),
    ("Transition duration: 1 s", None),
    ("Übergangsdauer: 1 s", None),
    ("Focal length: 35 mm", None),
    ("Duration: 3 s per shot", None),
    ("Shot 1, duration: 3 s. Shot 2, duration: 5 s.", None),
    ("Shot 1 duration: 3 s. Shot 2 duration: 3 s.", None),
    ("A 3-second shot of a door, then a 3-second shot of a key", None),
    ("0–0 s", None),
    ("Duration: 5–8 s", None),
]


@pytest.fixture(scope="module")
def found():
    if not NODE:
        pytest.skip("Node is not installed")
    run = ("globalThis.window = {}; require(process.argv[1]);"
           "const texts = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
           "console.log(JSON.stringify(texts.map((text) => window.promptLength(text))));")
    result = subprocess.run([NODE, "-e", run, str(SCRIPT)], input=json.dumps([text for text, _ in CASES]),
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.mark.parametrize("index", range(len(CASES)), ids=[text.split("\n")[0][:50] or "empty" for text, _ in CASES])
def test_length_named_by_a_prompt(found, index):
    text, seconds = CASES[index]
    assert found[index] == seconds, text


def test_a_long_prompt_is_read_quickly(found):
    run = ("globalThis.window = {}; require(process.argv[1]); const start = performance.now();"
           "['0–1 '.repeat(5000), 'duration '.repeat(3000), '8 '.repeat(10000), '0'.repeat(20000), ' '.repeat(20000),"
           "'10 second long '.repeat(2000)].forEach((text) => window.promptLength(text));"
           "console.log(performance.now() - start);")
    result = subprocess.run([NODE, "-e", run, str(SCRIPT)], capture_output=True, text=True, timeout=30)
    assert float(result.stdout) < 500
