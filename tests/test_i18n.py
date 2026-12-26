import json
import re
from pathlib import Path

import pytest
from jinja2 import nodes

from visuai_atelier.i18n import SUPPORTED_LANGUAGES, Translator
from visuai_atelier.main import create_app
from visuai_atelier.web.deps import TEMPLATES

from .conftest import signed_in

CATALOG_DIR = Path(__file__).parent.parent / "src" / "visuai_atelier" / "i18n"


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


def catalog(lang: str) -> dict[str, str]:
    return json.loads((CATALOG_DIR / f"{lang}.json").read_text("utf-8"))


@pytest.mark.parametrize("lang, words, prefix", [
    ("de", r"Endbild|Startbild|[Aa]bgeschaltet|abschalten|Bitte|\bbitte|[Dd]em NAS", ""),
    ("tr", r"İptal|Gelen (?!kutusu)|\} s\b", ""),
    ("en", "the library", "generate."),
])
def test_removed_and_unused_words_stay_out(lang, words, prefix):
    texts = catalog(lang)
    assert not {"inbox.hint", "costs.hint"} & set(texts)
    assert {key: text for key, text in texts.items() if key.startswith(prefix) and re.search(words, text)} == {}


def values_of(text: str) -> set[str]:
    return set(re.findall(r"{(\w+)}", text))


def test_the_languages_have_the_same_values():
    english = {key: values_of(text) for key, text in catalog("en").items()}
    for lang in SUPPORTED_LANGUAGES:
        assert {key: values_of(text) for key, text in catalog(lang).items()} == english, lang


def test_every_text_gets_its_parameters():
    texts, seen = catalog("en"), 0
    for path in sorted((CATALOG_DIR.parent / "web" / "templates").glob("*.html")):
        for call in TEMPLATES.env.parse(path.read_text("utf-8")).find_all(nodes.Call):
            is_t = isinstance(call.node, nodes.Name) and call.node.name == "t"
            if is_t and isinstance(call.args[0], nodes.Const) and call.dyn_kwargs is None:
                key, seen = call.args[0].value, seen + 1
                assert {value.key for value in call.kwargs} == values_of(texts[key]), (path.name, call.lineno, key)
    assert seen > 400


def test_every_message_of_a_job_has_a_translation():
    source = (CATALOG_DIR.parent / "jobs.py").read_text("utf-8")
    keys = set(re.findall(r'own_message\(\s*"([^"]+)"', source))
    assert {key for key in re.findall(r'"([\w.]+)"', source) if key.startswith("job.error.")} <= keys and len(keys) > 8
    catalogs = {lang: json.loads((CATALOG_DIR / f"{lang}.json").read_text("utf-8")) for lang in SUPPORTED_LANGUAGES}
    for key in keys:
        [values] = {frozenset(re.findall(r"{(\w+)}", catalog[key])) for catalog in catalogs.values()}
        assert values <= {"service", "failed", "total", "minutes", "task", "status"}, key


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
    with signed_in(create_app(settings, clock)) as fresh:
        assert '<html lang="de">' in fresh.get("/").text


def test_language_redirects_to_same_origin_referer(client):
    response = client.post(
        "/language",
        data={"lang": "tr"},
        headers={"referer": "http://testserver/projects?x=1"},
        follow_redirects=False,
    )
    assert response.headers["location"] == "/projects?x=1"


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
