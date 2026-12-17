# Modellauswahl Stufe 1 (Anbieter → Modell → Kanal, OpenAI) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Auf Generieren wählt man Anbieter → Modell → Kanal; Felder und Grenzen folgen dem Modell; alle GPT-Image-Modelle von reAPI (2.6, 2.5, 2) sind wählbar.

**Architecture:** Jede Modellfamilie bleibt ein Adapter in `models/`, ergänzt um `capabilities(variant, channel)` (Grenzen und Einstellungen). Ein Katalog (`models/catalog.py`) ordnet Anbieter → Modelle → Familie/Variante. Der modellabhängige Teil des Formulars (`#model-fields`) wird per htmx neu geholt; `references.js` übernimmt die Grenzen daraus.

**Tech Stack:** Python 3.13, FastAPI, Jinja2, htmx 2, SQLite, pytest, Playwright (Browsertest im Scratch).

**Spec:** `docs/superpowers/specs/2026-12-17-model-choice-design.md`

## Global Constraints

- Code, Bezeichner, Kommentare, Commit-Messages, Oberfläche auf Englisch; de und tr als Übersetzungen; en/de/tr haben dieselben Schlüssel (`test_catalogs_have_same_keys`).
- Erstes Feld: en „Provider“, de „Anbieter“, tr „Sağlayıcı“; im Code `provider`. Nie „Marke“/„Brand“.
- Keine kostenpflichtigen reAPI-Aufträge ohne ausdrückliches „los“ des Nutzers. `get_model_schema`, `estimate_cost`, Doku: jederzeit.
- Keine Datenbankänderung. Familie `gpt-image-2.6` mit Varianten `sunburst`/`flare` bleibt unverändert (alte Aufträge).
- Vorgabe: GPT Image 2.6 Sunburst, Kanal `standard`, quality `max`, complexity `high`.
- Gespeichert wird immer PNG; wo das Modell `output_format` kennt, wird `png` angefordert.
- Version danach: `0.4.0`. Auf main erst nach den Testaufträgen (Task 5).
- Tests: `timeout 600 .venv/bin/pytest` (addopts enthalten schon `-q`).

## Review Focus

1. Gespeicherte Wahl aus 0.3 (`ui.last_generation` mit `variant`, ohne `model`) → Seite öffnet ohne Fehler mit Vorgabemodell, übrige Werte (Seitenverhältnis, Kanal) bleiben (Test Task 3).
2. Wechsel auf ein Modell, das einen alten Feldwert nicht kennt (complexity bei 2.5, quality `max` bei GPT 2 Adobe) → Feld zeigt Vorgabe, nichts Ungültiges wird gesendet; direkt geposteter ungültiger Wert → 400, nichts gesendet (Tests Task 3).
3. GPT Image 2 Standard mit 3 Bildern → 3 Einzelaufträge, Preis summiert, Auftrag sammelt alle Bilder (Test Task 3).
4. Die Abfrage des Felderblocks schickt den Prompt nicht mit (URL-Länge bis 32.000 Zeichen) (Test Task 3).
5. Mehr Referenzen oder längerer Prompt als das Modell erlaubt → markiert, Hinweis, Generieren gesperrt, nichts still entfernt; wieder passend → frei (Browsertest Task 4 mit Testmodell).

---

### Task 1: Fähigkeiten und GPT-Adapter 2.6, 2.5, 2

**Files:**
- Modify: `src/visuail_atelier/models/__init__.py`, `src/visuail_atelier/models/gpt_image.py`
- Test: `tests/test_gpt_adapter.py`

**Interfaces:**
- Produces (in `models/__init__.py`):
  - `@dataclass(frozen=True) class Setting: name: str; values: tuple[str, ...]; default: str`
  - `@dataclass(frozen=True) class Capabilities: max_references: int; max_prompt_chars: int; max_count: int; settings: tuple[Setting, ...]` (Reihenfolge = Anzeige-Reihenfolge)
  - `def checked_options(caps: Capabilities, spec: GenerationSpec) -> dict[str, str]` – Vorgaben gemischt mit `spec.options`; `UserError` mit `error.prompt_empty`, `error.prompt_too_long` (`max`), `error.too_many_references` (`max`), `error.count` (`max`), `error.option` (`name`) für unbekannte Einstellung oder Wert.
  - `ModelAdapter` (Protocol): `family`, `variants`, `channels`, `max_reference_bytes`, `model_id(variant, channel) -> str`, `capabilities(variant, channel) -> Capabilities`, `build_payloads(spec) -> list[dict]`. `max_references` und `default_options()` entfallen.
  - `ADAPTERS: dict[str, type]` (Familie → Klasse), `get_adapter(family)` liest dort; Tests dürfen mit `monkeypatch.setitem` eine Familie ergänzen.
- Produces (in `models/gpt_image.py`): `Gpt26Adapter` (`gpt-image-2.6`), `Gpt25Adapter` (`gpt-image-2.5`), `Gpt2Adapter` (`gpt-image-2`, `variants == ("",)`, `channels == ("standard", "adobe", "official", "beta")`), `gpt2_resolution(target: SizeOption) -> str`, `GPT2_RATIOS`. `gpt_render_size` bleibt. `GptImageAdapter` entfällt (Tests anpassen).

Werte aus der Spec (Schemas 17.12.2026):

| Familie / Kanal | Einstellungen | Größe | Bilder |
|---|---|---|---|
| 2.6 alle | quality auto…max (Vorgabe max), complexity low/medium/high (high) | `size` = `gpt_render_size` | `n` |
| 2.5 alle | quality auto…max (max) | wie 2.6 | `n` |
| 2 standard, beta | keine | `size` = Seitenverhältnis, `resolution` = `gpt2_resolution` | je Bild ein Payload, kein `n` |
| 2 adobe | quality auto/low/medium/high (high) | wie 2 standard | `n` |
| 2 official | wie adobe | wie 2 standard | `n` |

Alle: 16 Referenzen, 32.000 Zeichen, 10 Bilder, `max_reference_bytes` 50 MB. `output_format: "png"` bei 2.6, 2.5 und 2 Adobe; bei 2 Standard/Beta/Official kein `output_format`. `gpt2_resolution`: lange Kante ≤ 1024 → `1k`, ≤ 2048 → `2k`, sonst `4k` (Annahme bis Task 5).

- [ ] **Step 1: Tests schreiben** (bestehende Tests auf die neuen Klassen umstellen, `test_adapter_facts` auf `capabilities`):
  - `test_model_ids_for_all_gpt_families` (parametrisiert): `("gpt-image-2.6","sunburst","standard")→"gpt-image-2.6-sunburst"`, `("gpt-image-2.6","flare","official")→"gpt-image-2.6-flare-official"`, `("gpt-image-2.5","flare","adobe")→"gpt-image-2.5-flare-adobe"`, `("gpt-image-2.5","sunburst","standard")→"gpt-image-2.5-sunburst"`, `("gpt-image-2","","standard")→"gpt-image-2"`, `("gpt-image-2","","beta")→"gpt-image-2-beta"`, `("gpt-image-2","","official")→"gpt-image-2-official"`.
  - `test_gpt2_rejects_a_variant`: `get_adapter("gpt-image-2").model_id("sunburst", "standard")` → `ValueError`.
  - `test_capabilities_per_family_and_channel`: Namen der Einstellungen je Zeile der Tabelle, Werte und Vorgaben wie oben; überall `max_references == 16`, `max_prompt_chars == 32000`, `max_count == 10`.
  - `test_gpt25_payload_has_no_complexity`: Flare Standard, Full HD → Schlüssel genau `{"model","prompt","size","n","quality","output_format"}`, `size == "1920x1088"`, `model == "gpt-image-2.5-flare"`.
  - `test_gpt2_standard_sends_one_task_per_image`: count 3, zwei Referenz-URLs → 3 Payloads, jeder `== {"model":"gpt-image-2","prompt":…,"size":"16:9","resolution":"2k","image_urls":[url1,url2]}`.
  - `test_gpt2_adobe_uses_n_and_quality`: count 3 → ein Payload mit `model "gpt-image-2-adobe"`, `n 3`, `quality "high"`, `output_format "png"`, `size "16:9"`, `resolution "2k"`.
  - `test_gpt2_official_has_no_output_format`.
  - `test_gpt2_resolution_covers_the_target` (parametrisiert): 16:9 HD→`2k`, 1:1 1K→`1k`, 4:3 XGA→`1k`, 16:9 Full HD→`2k`, 9:16 QHD→`4k`, 16:9 4K UHD→`4k`.
  - `test_checked_options_errors` (parametrisiert, prüft `.key`): leerer Prompt; 32.001 Zeichen; 17 Referenzen; count 11; `{"complexity": "high"}` bei 2.5; `{"quality": "max"}` bei GPT 2 Adobe.
  - `test_stored_gpt26_job_builds_the_same_payload`: Optionen `{"quality": "max", "complexity": "high"}` wie in alten Aufträgen → Payload genau wie vor der Änderung (`size 1920x1088`, `n`, `quality max`, `complexity high`, `output_format png`).
- [ ] **Step 2:** `timeout 600 .venv/bin/pytest tests/test_gpt_adapter.py` → FAIL (Import-/Attributfehler).
- [ ] **Step 3:** `Setting`, `Capabilities`, `checked_options`, `ADAPTERS`, drei Adapter umsetzen; `jobs.py` und `web/generate.py` nur so weit anpassen, dass sie weiter laufen (kein `GptImageAdapter`, kein `max_references`/`default_options` mehr).
- [ ] **Step 4:** `timeout 600 .venv/bin/pytest` → grün.
- [ ] **Step 5: Commit** – `git commit -m "Describe model capabilities; add GPT Image 2.5 and 2 adapters"`

### Task 2: Katalog Anbieter → Modelle

**Files:**
- Create: `src/visuail_atelier/models/catalog.py`, `tests/test_catalog.py`, `tests/fake_models.py`

**Interfaces:**
- Consumes: `get_adapter`, `ADAPTERS`, `Capabilities`, `Setting`, `checked_options` (Task 1).
- Produces:
  - `@dataclass(frozen=True) class CatalogModel: key: str; label: str; family: str; variant: str` – `key` ist `f"{family}:{variant}"`, ohne Variante nur `family`.
  - `@dataclass(frozen=True) class Provider: key: str; label: str; models: tuple[CatalogModel, ...]`
  - `PROVIDERS: tuple[Provider, ...]` = `(Provider("openai", "OpenAI", …),)` mit Modellen in dieser Reihenfolge: `GPT Image 2.6 Sunburst` (`gpt-image-2.6:sunburst`), `GPT Image 2.6 Flare`, `GPT Image 2.5 Sunburst`, `GPT Image 2.5 Flare`, `GPT Image 2` (`gpt-image-2`).
  - `DEFAULT_MODEL = "gpt-image-2.6:sunburst"`
  - `@dataclass(frozen=True) class Choice: provider: Provider; model: CatalogModel; channel: str; channels: tuple[str, ...]; capabilities: Capabilities`
  - `def resolve_choice(provider: str, model: str, channel: str) -> Choice` – zum Anzeigen: unbekannter Anbieter → Anbieter des Modells, sonst Vorgabe; Modell nicht beim Anbieter → dessen erstes Modell; Kanal nicht beim Modell → erster Kanal.
  - `def model_by_key(key: str) -> CatalogModel` – unbekannt → `UserError("unknown model", "error.model")` (für das Absenden: nichts wird umgedeutet).
  - Funktionen lesen `PROVIDERS` zur Laufzeit (Tests patchen es).
- Produces (`tests/fake_models.py`): `SmallAdapter` (Familie `test-small`, Variante `""`, Kanal nur `standard`, 2 Referenzen, 40 Zeichen, 2 Bilder, Einstellung `style` `plain`/`fancy` Vorgabe `plain`, ein Payload `{"model": "test-small", "prompt": …, "style": …}` über `checked_options`) und `use_small_model(monkeypatch)`: registriert den Adapter und hängt `Provider("test", "Test Lab", (CatalogModel("test-small", "Small", "test-small", ""),))` an `PROVIDERS`.

- [ ] **Step 1: Tests schreiben:**
  - `test_openai_models_in_order`: Anbieter-Schlüssel `["openai"]`; Labels und Keys wie oben.
  - `test_every_catalog_model_has_an_adapter`: für jedes Modell `get_adapter(family)`, `variant in adapter.variants`, `capabilities` für jeden Kanal ohne Fehler.
  - `test_resolve_choice_defaults`: `resolve_choice("", "", "")` → `openai`, `gpt-image-2.6:sunburst`, `standard`.
  - `test_resolve_choice_repairs_model_and_channel`: `("openai","nope","adobe")` → 2.6 Sunburst, `adobe`; `("openai","gpt-image-2","x")` → `standard`; `("openai","gpt-image-2","beta")` → `beta`, `channels == ("standard","adobe","official","beta")`.
  - `test_resolve_choice_switching_provider_takes_its_first_model` (mit `use_small_model`): `("test","gpt-image-2","adobe")` → Modell `test-small`, Kanal `standard`.
  - `test_model_by_key_unknown`: `model_by_key("midjourney")` → `UserError` mit `key == "error.model"`.
- [ ] **Step 2:** `timeout 600 .venv/bin/pytest tests/test_catalog.py` → FAIL (Modul fehlt).
- [ ] **Step 3:** `catalog.py` und `tests/fake_models.py` umsetzen.
- [ ] **Step 4:** `timeout 600 .venv/bin/pytest` → grün.
- [ ] **Step 5: Commit** – `git commit -m "Add the provider and model catalog"`

### Task 3: Generieren-Seite mit Anbieter, Modell, Kanal

**Files:**
- Create: `src/visuail_atelier/web/templates/_model_fields.html`
- Modify: `src/visuail_atelier/web/generate.py`, `src/visuail_atelier/web/templates/generate.html`, `src/visuail_atelier/i18n/{en,de,tr}.json`
- Test: `tests/test_generate_web.py`

**Interfaces:**
- Consumes: Katalog (Task 2), Adapter (Task 1).
- Produces:
  - Formularfelder: `provider`, `model` (Katalog-Key), `channel` (bei nur einem Kanal `<input type="hidden">`), je Einstellung ein `<select name="<setting.name>">`, dazu wie bisher `aspect`, `tier`, `count` (`max` = `max_count`). `variant` entfällt.
  - `<div id="model-fields" class="fields" …>` umfasst Anbieter, Modell, Kanal, Infozeile, Seitenverhältnis, Größe, Einstellungen, Bilder (Reihenfolge wie Skizze in der Spec). Datenattribute: `data-max-references`, `data-max-prompt`, `data-count-text` (`generate.selected_count` mit `{count}`), `data-limit-text` (`generate.reference_limit`), `data-over-references-text` (`{max}`, `{extra}`), `data-over-prompt-text` (`{length}`, `{max}`).
  - Anbieter, Modell, Kanal: `hx-get="/projects/{name}/model-fields" hx-include="#model-fields" hx-target="#model-fields" hx-swap="outerHTML"`. Der Prompt liegt außerhalb von `#model-fields`.
  - `GET /projects/{name}/model-fields` → `_model_fields.html` über `resolve_choice`; Einstellungswerte bleiben, wenn gültig, sonst Vorgabe; Header `HX-Trigger: model-updated`.
  - Preis-`div`: `hx-trigger="load, change from:closest form, sizes-updated from:body, model-updated from:body"`.
  - Absenden: `job_request` über `model_by_key(values["model"])`, `adapter.capabilities(variant, channel)` (unbekannter Kanal → `error.model`); `options` nur aus den Einstellungen des Modells (fremde Felder werden ignoriert, ungültige Werte → `error.option`).
  - `ui.last_generation` speichert `provider`, `model`, `channel`, `aspect`, `tier`, `count` und die Einstellungen; beim Öffnen über `resolve_choice` (alte Einträge ohne `model` → Vorgabemodell).
  - i18n: neu `generate.provider` (en „Provider“, de „Anbieter“, tr „Sağlayıcı“), `generate.model` (en „Model“, de „Modell“, tr „Model“; ersetzt `generate.variant`), `generate.model_info` (en „up to {references} references · up to {count} images · prompt up to {prompt} characters“), `generate.over_references` (en „This model takes at most {max} references. Remove {extra}.“), `generate.over_prompt` (en „The prompt has {length} characters; this model takes at most {max}.“). Zahlen in der Infozeile ohne Tausendertrennung.

- [ ] **Step 1: Tests schreiben** (`form()` nutzt `provider="openai"`, `model="gpt-image-2.6:sunburst"` statt `variant`; `test_generate_remembers_last_settings` mit `model="gpt-image-2.6:flare"`):
  - `test_generate_page_offers_provider_model_channel`: `<select name="provider"` mit `OpenAI` gewählt; `<select name="model"` mit den fünf Labels in Katalog-Reihenfolge; Kanäle `standard`, `adobe`, `official`; Infozeile „up to 16 references“.
  - `test_model_fields_follow_the_model`: `GET …/model-fields?provider=openai&model=gpt-image-2.5:flare&channel=standard&quality=max&complexity=high` → `name="quality"` mit `max` gewählt, kein `name="complexity"`, Header `HX-Trigger == "model-updated"`; `model=gpt-image-2&channel=standard` → kein `name="quality"`, Kanaloption `beta`; `model=gpt-image-2&channel=adobe&quality=max` → `quality` mit `high` gewählt.
  - `test_model_fields_request_carries_no_prompt`: Selects tragen `hx-include="#model-fields"`; der Ausschnitt `#model-fields` enthält kein `name="prompt"`.
  - `test_single_channel_model_has_no_channel_select` (`use_small_model`): `model=test-small` → kein `<select name="channel"`, aber `<input type="hidden" name="channel" value="standard">`; `data-max-references="2"`.
  - `test_gpt2_standard_count_three_sends_three_tasks`: `generate(web, model="gpt-image-2", channel="standard", count="3", quality="max", complexity="high")` → `wait_final` completed; `len(web.reapi.submits) == 3`; jeder Payload ohne `quality`, `complexity`, `n`, mit `size "16:9"`, `resolution "2k"`; `job["model_id"] == "gpt-image-2"`; drei Ergebnisse.
  - `test_unknown_model_or_channel_refused`: `model="midjourney"` → 400, „Unknown model or channel“; `model="gpt-image-2", channel="cheap"` → 400; `web.reapi.submits == []`.
  - `test_setting_not_allowed_for_the_model_refused`: `model="gpt-image-2", channel="adobe", quality="max"` → 400, nichts gesendet.
  - `test_old_remembered_settings_open_the_default_model`: `set_setting("ui.last_generation", {"variant": "flare", "channel": "adobe", "aspect": "9:16", "tier": "QHD", "quality": "max", "complexity": "high", "count": "2"})` → 200, `gpt-image-2.6:sunburst` gewählt, `adobe` und `9:16` gewählt.
  - `test_estimate_follows_the_model`: Preisabfrage `model=gpt-image-2`, `channel=standard`, `count=2` → zwei `web.mcp.estimates` mit Modell `gpt-image-2`; Preis 20 Credits.
  - `test_price_refreshes_after_model_change`: Preis-`div` enthält `model-updated from:body`.
  - `test_provider_label_translated` (parametrisiert): de „Anbieter“, tr „Sağlayıcı“, en „Provider“.
- [ ] **Step 2:** `timeout 600 .venv/bin/pytest tests/test_generate_web.py` → FAIL.
- [ ] **Step 3:** Route, Vorlage, Formularlogik, Übersetzungen umsetzen.
- [ ] **Step 4:** `timeout 600 .venv/bin/pytest` → grün.
- [ ] **Step 5: Commit** – `git commit -m "Choose provider, model and channel on the generate page"`

### Task 4: Grenzen des Modells im Browser

**Files:**
- Modify: `src/visuail_atelier/web/static/references.js`, `src/visuail_atelier/web/templates/generate.html`, `src/visuail_atelier/web/static/app.css`
- Test: `tests/test_generate_web.py`; Browsertest im Scratch

**Interfaces:**
- Consumes: Datenattribute von `#model-fields` (Task 3).
- Verhalten: Bei Init und nach jedem Austausch von `#model-fields` übernimmt das Script `data-max-references` in `#selected-references[data-max]`, Zähltext, Grenztext, `maxlength` des Prompts. Mehr Referenzen als erlaubt: Kacheln ab Platz max+1 bekommen `over-limit`, `#reference-over` zeigt den Text mit `{max}`/`{extra}`; Prompt länger als erlaubt: `#prompt-over` mit `{length}`/`{max}` (auch beim Tippen). Solange eins davon gilt, ist der Absende-Knopf gesperrt (nur der vom Script gesperrte wird wieder freigegeben; ohne Schlüssel bleibt er gesperrt). Nichts wird entfernt oder gekürzt.

- [ ] **Step 1: Test schreiben** – `test_generate_page_has_limit_notes`: `id="reference-over"` und `id="prompt-over"` vorhanden und `hidden`; `#model-fields` mit `data-max-prompt="32000"` und `data-over-references-text` enthält `{extra}`.
- [ ] **Step 2:** Test → FAIL.
- [ ] **Step 3:** Script, Vorlage, CSS (`.ref-tile.over-limit` deutlich markiert) umsetzen.
- [ ] **Step 4:** `timeout 600 .venv/bin/pytest` → grün.
- [ ] **Step 5: Browsertest** (Chromium, Deutsch, Fake-reAPI; Testserver registriert zusätzlich `SmallAdapter` über `use_small_model`-Logik): Anbieterwechsel zeigt dessen Modelle; Testmodell ohne Kanal-Auswahl; 2.5 ohne Komplexität, GPT 2 Standard ohne Qualität; nach Modellwechsel neue Preisabfrage mit dem neuen Modell; 3 Referenzen gewählt → Testmodell: dritte markiert, Hinweis, Generieren gesperrt; eine entfernen → frei; Prompt über 40 Zeichen → Hinweis und gesperrt; zurück zu GPT → frei; GPT 2 Standard, 3 Bilder → Auftrag mit drei Ergebnissen; Wahl bleibt nach Neuladen; Referenzreihenfolge-Prüfung von 0.3.1 läuft weiter (`refs_check.js`); Handy-Breite ohne Überbreite (`phone_layout.js`). Screenshot.
- [ ] **Step 6: Commit** – `git commit -m "Apply the model's limits to references and prompt in the browser"`

### Task 5: Testaufträge bei reAPI (kostet Geld)

**Files:** `src/visuail_atelier/models/gpt_image.py` und Tests nur bei Abweichungen; `docs/concept.md` (§7: GPT Image 2.5, GPT Image 2)

- [ ] **Step 1:** Payloads ohne Referenzen mit den Adaptern bauen (16:9 Full HD, count 1, Vorgaben): GPT Image 2.5 Flare Standard; GPT Image 2 Standard; GPT Image 2 Official; GPT Image 2 Beta. Für jeden `estimate_cost` (kostenlos).
- [ ] **Step 2: STOPP** – dem Nutzer die vier Aufträge mit geschätzten Kosten nennen und auf „los“ warten. Ohne „los“ nichts senden.
- [ ] **Step 3:** Nach „los“: je Auftrag `submit_task`, dann `get_task` bis fertig; Bild in den Scratch laden; festhalten: gelieferte Pixelgröße, Format, `usage.credits`, Fehlermeldung.
- [ ] **Step 4:** Abweichungen einarbeiten, jeweils Test zuerst (RED→GREEN): andere Pixel je Stufe → `gpt2_resolution`; Größe bei 2.5 abgelehnt → eigene Größenregel; Kanal liefert nicht → aus `Gpt2Adapter.channels` entfernen und dem Nutzer sagen.
- [ ] **Step 5:** Ergebnisse in `docs/concept.md` §7 eintragen (Abschnitte GPT Image 2.5 und GPT Image 2: IDs, Felder, Größe je Stufe, Preise, Datum).
- [ ] **Step 6:** `timeout 600 .venv/bin/pytest` → grün; **Commit** – `git commit -m "Record GPT Image 2 and 2.5 test results"`

### Task 6: Doku und Version 0.4.0

**Files:** `README.md` (Generating: Anbieter → Modell → Kanal, Grenzen je Modell, Stufen 2–5 folgen), `CHANGELOG.md` (`## [0.4.0] - <Datum>`, Added/Changed), `src/visuail_atelier/__init__.py`, `tests/test_config.py`

- [ ] **Step 1:** `test_version_is_semver_and_current_release` erwartet `0.4.0` → FAIL.
- [ ] **Step 2:** Version, Changelog, README.
- [ ] **Step 3:** `timeout 600 .venv/bin/pytest` → grün.
- [ ] **Step 4: Commit** – `git commit -m "Document the model choice, set version 0.4.0"`
