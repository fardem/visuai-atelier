"""User interface translations (English base, German and Turkish)."""

import json
from pathlib import Path

SUPPORTED_LANGUAGES: tuple[str, ...] = ("en", "de", "tr")
FALLBACK_LANGUAGE = "en"
CATALOG_DIR = Path(__file__).parent / "i18n"


class Translator:
    def __init__(self, catalog_dir: Path = CATALOG_DIR) -> None:
        self.catalogs: dict[str, dict[str, str]] = {}
        for lang in SUPPORTED_LANGUAGES:
            path = catalog_dir / f"{lang}.json"
            self.catalogs[lang] = json.loads(path.read_text("utf-8")) if path.exists() else {}

    def t(self, lang: str, key: str, **params: object) -> str:
        """Translate key; fall back to English, then to the key itself."""
        text = self.catalogs.get(lang, {}).get(key) or self.catalogs[FALLBACK_LANGUAGE].get(key) or key
        return text.format(**params) if params else text
