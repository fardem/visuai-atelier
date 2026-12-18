"""The look of 0.9.0: self-hosted fonts, the yellow palette, logo B as favicon."""

import re
import tomllib
from pathlib import Path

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
