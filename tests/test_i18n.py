import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from visuail_atelier.i18n import SUPPORTED_LANGUAGES, Translator
from visuail_atelier.main import create_app

CATALOG_DIR = Path(__file__).parent.parent / "src" / "visuail_atelier" / "i18n"


@pytest.fixture
def small_catalogs(tmp_path: Path) -> Path:
    (tmp_path / "en.json").write_text(json.dumps({"hello": "Hello", "only.en": "English only", "files": "{n} files"}))
    (tmp_path / "de.json").write_text(json.dumps({"hello": "Hallo", "files": "{n} Dateien"}))
    (tmp_path / "tr.json").write_text(json.dumps({"hello": "Merhaba", "files": "{n} dosya"}))
    return tmp_path


def test_supported_languages():
    assert SUPPORTED_LANGUAGES == ("en", "de", "tr")


def test_catalogs_have_same_keys():
    keys = {lang: set(json.loads((CATALOG_DIR / f"{lang}.json").read_text("utf-8"))) for lang in SUPPORTED_LANGUAGES}
    assert keys["en"], "English catalog is empty"
    assert keys["de"] == keys["en"]
    assert keys["tr"] == keys["en"]


def test_translates(small_catalogs):
    assert Translator(small_catalogs).t("de", "hello") == "Hallo"


def test_fallback_to_english(small_catalogs):
    assert Translator(small_catalogs).t("de", "only.en") == "English only"


def test_unknown_key_returns_key(small_catalogs):
    assert Translator(small_catalogs).t("tr", "no.such.key") == "no.such.key"


def test_params_are_formatted(small_catalogs):
    assert Translator(small_catalogs).t("de", "files", n=3) == "3 Dateien"


def test_default_language_from_settings(client):
    assert '<html lang="en">' in client.get("/").text


def test_language_switch_persists(client, settings, clock):
    response = client.post("/language", data={"lang": "de"}, follow_redirects=False)
    assert response.status_code == 303
    assert '<html lang="de">' in client.get("/").text
    with TestClient(create_app(settings, clock)) as fresh:
        assert '<html lang="de">' in fresh.get("/").text


def test_language_redirects_to_same_origin_referer(client):
    response = client.post(
        "/language",
        data={"lang": "tr"},
        headers={"referer": "http://testserver/some/page?x=1"},
        follow_redirects=False,
    )
    assert response.headers["location"] == "/some/page?x=1"


def test_language_redirect_ignores_foreign_referer(client):
    response = client.post(
        "/language",
        data={"lang": "tr"},
        headers={"referer": "https://evil.example/phish"},
        follow_redirects=False,
    )
    assert response.headers["location"] == "/"


def test_language_redirect_rejects_protocol_relative_path(client):
    response = client.post(
        "/language",
        data={"lang": "tr"},
        headers={"referer": "http://testserver//evil.example/phish"},
        follow_redirects=False,
    )
    assert response.headers["location"] == "/"


def test_invalid_language_rejected(client):
    assert client.post("/language", data={"lang": "xx"}).status_code == 400


def test_manifest_served(client):
    response = client.get("/static/manifest.webmanifest")
    assert response.status_code == 200
    manifest = json.loads(response.text)
    assert manifest["display"] == "standalone"
    assert {icon["sizes"] for icon in manifest["icons"]} == {"192x192", "512x512"}


def test_icons_served(client):
    for size in (192, 512):
        response = client.get(f"/static/icon-{size}.png")
        assert response.status_code == 200
        assert response.headers["content-type"] == "image/png"


def test_no_animations_in_css(client):
    css = client.get("/static/app.css").text
    assert "animation: none !important" in css
    assert "transition: none !important" in css
