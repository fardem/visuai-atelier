"""Self-hosted fonts, the yellow palette, the logo "V." as favicon."""

import re
import tomllib
from pathlib import Path

import pytest

from visuai_atelier import __version__

ROOT = Path(__file__).parent.parent
STATIC = ROOT / "src" / "visuai_atelier" / "web" / "static"
APP_CSS = STATIC / "app.css"
FONTS = STATIC / "fonts"


def test_css_loads_only_local_files():
    css = APP_CSS.read_text("utf-8")
    assert "http" not in css
    for url in re.findall(r'url\("?([^")]+)"?\)', css):
        assert (STATIC / url).is_file(), url


def test_every_font_ships_with_its_licence():
    for family in ("bricolage-grotesque", "plus-jakarta-sans", "jetbrains-mono"):
        assert (FONTS / f"OFL-{family}.txt").is_file()
        assert list(FONTS.glob(f"{family}-latin-ext-*.woff2")) and list(FONTS.glob(f"{family}-latin-[0-9]*.woff2"))


def test_every_static_file_ships_in_the_package():
    # The image is built with "pip install .": a file that no package-data glob covers is missing there.
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
    globs = pyproject["tool"]["setuptools"]["package-data"]["visuai_atelier"]
    package = STATIC.parent.parent
    for path in STATIC.rglob("*"):
        if path.is_file():
            rel = path.relative_to(package)
            assert any(rel.full_match(pattern) for pattern in globs), rel


def test_palette_is_yellow_not_orange():
    css = APP_CSS.read_text("utf-8").lower()
    assert "#fbbf24" in css and "#f59e0b" not in css and "orange" not in css


def css_outside_the_token_block() -> str:
    """app.css without comments and without the token block (the first rule on :root)."""
    css = re.sub(r"/\*.*?\*/", "", APP_CSS.read_text("utf-8"), flags=re.S)
    start = css.index(":root")
    return css[:start] + css[css.index("}", start) + 1:]


def token(name: str) -> tuple[float, ...]:
    """Red, green, blue and opacity of a colour token."""
    value = re.search(rf"{name}:\s*([^;]+);", APP_CSS.read_text("utf-8"))[1]
    if value.startswith("#"):
        return (*bytes.fromhex(value[1:]), 1.0)
    return tuple(float(part) for part in re.findall(r"[\d.]+", value))


def contrast(text: str, tint: str, ground: str) -> float:
    """WCAG contrast of a text on a see-through tint over a ground."""
    opacity = token(tint)[3]
    mixed = [over * opacity + under * (1 - opacity) for over, under in zip(token(tint)[:3], token(ground)[:3])]

    def luminance(colour) -> float:
        linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (c / 255 for c in colour)]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    light, dark = sorted((luminance(token(text)[:3]), luminance(mixed)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def rule(selector: str) -> str:
    """The declarations of the last rule with this selector."""
    css = re.sub(r"/\*.*?\*/", "", APP_CSS.read_text("utf-8"), flags=re.S)
    return [body for selectors, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css)
            if selector in [one.strip() for one in re.split(r",\n", selectors)]][-1]


@pytest.mark.parametrize("text, tint, grounds, selectors", [
    ("--status-danger-text", "--status-danger-soft", ("--bg-panel", "--bg-elevated", "--bg-canvas", "--surface-media"),
     (".btn-danger", "button.danger:not(.icon)", ".status-failed", ".status-unknown", ".ref-tile.is-missing .ref-missing")),
    ("--text-secondary", "--accent-soft", ("--bg-panel", "--bg-elevated"),
     (".chip-panel label:has(> input:checked) small", '.tree-item > a[aria-current="page"] .tree-count')),
])
def test_small_text_on_tinted_ground_is_readable(text, tint, grounds, selectors):
    for ground in grounds:
        assert contrast(text, tint, ground) >= 4.5, ground
    for selector in selectors:
        assert f"color: var({text});" in rule(selector), selector


def test_no_rule_without_a_use():
    css = re.sub(r"/\*.*?\*/", "", APP_CSS.read_text("utf-8"), flags=re.S)
    assert re.findall(r"^(?:kbd|samp|pre)\b|\.spinner\b|\.is-selected\b", css, re.M) == []


def test_colours_and_radii_come_from_the_token_block():
    rest = css_outside_the_token_block()
    declarations = " ".join(re.findall(r"\{([^{}]*)\}", rest))  # innermost blocks: no selector such as #add-folder
    assert re.findall(r"#[0-9a-fA-F]{3,8}(?![\w-])|\b(?:rgba?|hsla?)\(", declarations) == []  # also shadow black
    for value in re.findall(r"border-radius:\s*([^;]+);", rest):
        plain = re.sub(r"calc\(var\(--radius-[a-z0-9]+\) - 1px\)|var\(--radius-[a-z0-9]+\)", "", value).split()
        assert set(plain) <= {"0", "999px", "50%", "inherit"}, value


def test_every_variable_is_defined():
    """In app.css itself, or set by a script or a style attribute (--w, --at-x)."""
    css = APP_CSS.read_text("utf-8")
    files = [path for path in STATIC.parent.rglob("*") if path.suffix in (".js", ".html")]
    elsewhere = "".join(path.read_text("utf-8") for path in files)
    used = set(re.findall(r"var\((--[\w-]+)", css))
    assert {name for name in used if f"{name}:" not in css and name not in elsewhere} == set()


def test_hidden_always_hides():
    assert re.search(r"\[hidden\]\s*\{[^}]*display:\s*none\s*!important", APP_CSS.read_text("utf-8"))


def test_reduced_motion_is_respected():
    assert "prefers-reduced-motion: reduce" in APP_CSS.read_text("utf-8")


def test_pages_link_the_favicons(client):
    html = client.get("/projects").text
    assert f'href="/static/favicon.svg?v={__version__}"' in html
    assert f'href="/static/apple-touch-icon.png?v={__version__}"' in html


def test_favicon_ico_is_public(anon):
    r = anon.get("/favicon.ico")
    assert r.status_code == 200 and r.content[:4] == b"\x00\x00\x01\x00"


def test_every_tile_lifts_on_hover():
    css = APP_CSS.read_text("utf-8")
    assert re.search(r"\.tile:hover \{[^}]*transform: translateY\(-2px\)", css)
    assert re.search(r"prefers-reduced-motion: reduce\) \{.*\.tile:hover,.*transform: none", css, re.S)
