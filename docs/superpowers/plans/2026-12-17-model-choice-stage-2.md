# Modellauswahl Stufe 2 (Google: Nano Banana 3, 2.1, 2 Lite) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Anbieter Google mit Nano Banana 3, 2.1 und 2 Lite wählbar; Größen, die ein Modell hochrechnen muss, sind im Größenfeld markiert.

**Architecture:** Ein neuer Adapter-Modul `models/nano_banana.py` nach dem Muster von GPT Image 2 (Seitenverhältnis + Stufe, ein Auftrag pro Bild). `Capabilities` bekommt eine Pixelgrenze `max_pixels`; das Größenfeld (im Felderblock und aus `/sizes`) markiert Größen darüber. Der Katalog bekommt den Anbieter Google.

**Tech Stack:** Python 3.13, FastAPI, Jinja2, htmx 2, SQLite, pytest, Playwright (Browsertest im Scratch).

**Spec:** `docs/superpowers/specs/2026-12-17-model-choice-stage-2-design.md` (baut auf `2026-12-17-model-choice-design.md` auf)

## Global Constraints

- Code, Bezeichner, Kommentare, Commit-Messages, Oberfläche auf Englisch; de und tr als Übersetzungen; en/de/tr haben dieselben Schlüssel.
- Keine kostenpflichtigen reAPI-Aufträge ohne ausdrückliches „los“ des Nutzers. `get_model_schema`, `estimate_cost`, Doku: jederzeit.
- Keine Datenbankänderung. Bestehende Familien (`gpt-image-2.6`, `gpt-image-2.5`, `gpt-image-2`) bleiben unverändert.
- Denkstufe (`thinking_level`: minimal, medium, high), Vorgabe high.
- Markierung im Größenfeld: en „upscaled“, de „hochgerechnet“; die Größe bleibt wählbar.
- Annahme bis zu den Testaufträgen (16:9): 1k ≈ 1376×768, 2k ≈ 2752×1536, 4k ≈ 5504×3072; 2 Lite ≈ 1376×768.
- Version danach: `0.5.0`. Auf main erst nach den Testaufträgen.
- Tests: `timeout 600 .venv/bin/pytest` (addopts enthalten schon `-q`).

## Review Focus

1. Einer von mehreren parallelen Einzelaufträgen scheitert (z. B. Google-Inhaltssperre) → der Auftrag behält die gelieferten Bilder und sagt, wie viele fehlen (Test Task 2).
2. Wechsel des Seitenverhältnisses bei gewähltem 2 Lite → die Markierung folgt dem neuen Seitenverhältnis (Test Task 3).
3. JPEG-Ergebnis (2.1) → Original bleibt `.jpg`, Eingang ist PNG in exakter Zielgröße (Test Task 1).
4. 2 Lite mit 11 Referenzen oder 20.001 Zeichen → Server lehnt ab, Browser markiert und sperrt (Tests Task 1, Browsertest Task 3).
5. GPT-Modelle zeigen nie „upscaled“; eine gespeicherte GPT-Wahl öffnet unverändert (Test Task 3).

---

### Task 1: Nano-Banana-Adapter und Pixelgrenze

**Files:**
- Create: `src/visuail_atelier/models/nano_banana.py`
- Modify: `src/visuail_atelier/models/__init__.py`
- Test: `tests/test_nano_banana.py` (neu), `tests/test_jobs.py`

**Interfaces:**
- Produces:
  - `Capabilities.max_pixels: int | None = None` (neues letztes Feld; `None` = keine Grenze).
  - In `nano_banana.py`: `NB_RATIOS` (1:1, 1:4, 1:8, 2:3, 3:2, 3:4, 4:1, 4:3, 4:5, 5:4, 8:1, 9:16, 16:9, 21:9), `TIER_PIXELS = {"1k": 1376 * 768, "2k": 2752 * 1536, "4k": 5504 * 3072}`, `LITE_PIXELS = 1376 * 768`, `MAX_REFERENCE_BYTES = 20 * 1024 * 1024`, `THINKING = Setting("thinking_level", ("minimal", "medium", "high"), "high")`, `nano_resolution(target: SizeOption) -> str` (kleinste Stufe mit `TIER_PIXELS[tier] >= target.width * target.height`, sonst „4k“).
  - `NanoBanana3Adapter` (family `nano-banana-3`), `NanoBanana21Adapter` (`nano-banana-2.1`): variants `("",)`, channels `("standard", "official")`, model_id `<family>` bzw. `<family>-official`; Fähigkeiten: 14 Referenzen, 262.144 Zeichen, 10 Bilder, `(THINKING,)`, `max_pixels=None`.
  - `NanoBanana2LiteAdapter` (`nano-banana-2-lite`): channels `("standard",)`; 10 Referenzen, 20.000 Zeichen, 10 Bilder, keine Einstellungen, `max_pixels=LITE_PIXELS`.
  - Payload je Bild (count Kopien): 3: `{model, prompt, aspect_ratio, resolution, thinking_level, output_format: "png", image_urls?}`; 2.1: wie 3 ohne `output_format`; 2 Lite: `{model, prompt, aspect_ratio, image_urls?}`. Prüfung über `checked_options`; Seitenverhältnis nicht in `NB_RATIOS` → `ValueError`.
  - Alle drei in `ADAPTERS` registriert; `max_reference_bytes = MAX_REFERENCE_BYTES` (Doku nennt keine Grenze; vorsichtiger Wert, größere Referenzen verkleinert die Übergabe schon heute).

- [ ] **Step 1: Tests schreiben** (`tests/test_nano_banana.py`):
  - `test_model_ids`: 3 standard → `nano-banana-3`, official → `nano-banana-3-official`; 2.1 ebenso; 2 Lite standard → `nano-banana-2-lite`; 2 Lite `official` → `UserError` mit Schlüssel `error.model`.
  - `test_capabilities`: 3 und 2.1 (beide Kanäle): `max_references == 14`, `max_prompt_chars == 262_144`, `max_count == 10`, Einstellungen `["thinking_level"]` mit Vorgabe `high`, `max_pixels is None`; 2 Lite: 10, 20_000, 10, keine Einstellungen, `max_pixels == 1376 * 768`.
  - `test_nano_resolution` (parametrisiert): 16:9 HD → 1k; 1:1 1K → 1k; 4:3 XGA → 1k; 16:9 Full HD → 2k; 16:9 QHD → 2k; 1:1 2K → 2k; 21:9 Full HD → 2k; 16:9 4K UHD → 4k.
  - `test_nb3_payloads`: count 2, zwei Referenz-URLs, Vorgaben → zwei gleiche Payloads `{"model": "nano-banana-3", "prompt": …, "aspect_ratio": "16:9", "resolution": "2k", "thinking_level": "high", "output_format": "png", "image_urls": [...]}`.
  - `test_nb21_payload`: `options={"thinking_level": "medium"}`, Kanal official → ein Payload mit `model "nano-banana-2.1-official"`, `thinking_level "medium"`, ohne `output_format`.
  - `test_lite_payloads`: count 3, ohne Referenzen → drei Payloads mit genau den Schlüsseln `model, prompt, aspect_ratio`.
  - `test_lite_limits`: 11 Referenzen → `error.too_many_references` (`max=10`); 20.001 Zeichen → `error.prompt_too_long`; `options={"thinking_level": "high"}` → `error.option`.
  - `test_reference_size_limit`: alle drei `max_reference_bytes == 20 * 1024 * 1024`.
  - In `tests/test_jobs.py`: `test_jpeg_result_keeps_original_and_inbox_is_png` – ein FakeClient, dessen `download` JPEG schreibt (2752×1536), Auftrag 16:9 Full HD → `_original/…jpg` vorhanden und JPEG, Eingang PNG 1920×1080. (Hält bestehendes Verhalten fest; darf sofort grün sein.)
- [ ] **Step 2:** `timeout 600 .venv/bin/pytest tests/test_nano_banana.py` → FAIL (Modul fehlt).
- [ ] **Step 3:** `max_pixels` in `Capabilities`, Modul `nano_banana.py`, Registrierung umsetzen.
- [ ] **Step 4:** `timeout 600 .venv/bin/pytest` → grün.
- [ ] **Step 5: Commit** – `git commit -m "Add Nano Banana 3, 2.1 and 2 Lite adapters"`

### Task 2: Teilweise gescheiterte Einzelaufträge benennen

**Files:**
- Modify: `src/visuail_atelier/jobs.py`
- Test: `tests/test_jobs.py`

**Interfaces:**
- Verhalten: Liefert mindestens ein Einzelauftrag Bilder, aber nicht alle, endet der Auftrag `completed` mit den gelieferten Bildern; `error_code`/`error_message`/`request_id` kommen vom ersten gescheiterten Einzelauftrag, und die Meldung beginnt mit „{failed} of {total} images failed“ (englisch, wie die übrigen Auftragsmeldungen). Die Statusseite zeigt das schon heute an, sobald `error_message` gesetzt ist. Credits: Summe der bekannten.

- [ ] **Step 1: Test schreiben** – `test_partly_failed_tasks_keep_delivered_images`: drei Payloads (FakeClient mit Zuständen `completed`, `TaskState("failed", error=ReapiError(…))` mit Code `80006` und „content blocked“, `completed`), Auftrag endet `completed`, zwei Ergebnisse, `error_code == "80006"`, `error_message` beginnt mit `"1 of 3 images failed"`.
- [ ] **Step 2:** Test → FAIL.
- [ ] **Step 3:** In `JobService._continue` umsetzen (nur der Zweig „einige fertig, nicht alle“).
- [ ] **Step 4:** `timeout 600 .venv/bin/pytest` → grün.
- [ ] **Step 5: Commit** – `git commit -m "Say how many images of a job failed"`

### Task 3: Anbieter Google und markierte Größen auf der Generieren-Seite

**Files:**
- Modify: `src/visuail_atelier/models/catalog.py`, `src/visuail_atelier/web/generate.py`, `src/visuail_atelier/web/templates/_tiers.html`, `src/visuail_atelier/web/templates/_model_fields.html`, `src/visuail_atelier/i18n/{en,de,tr}.json`
- Test: `tests/test_catalog.py`, `tests/test_generate_web.py`; Browsertest im Scratch

**Interfaces:**
- Consumes: Adapter und `max_pixels` aus Task 1.
- Produces:
  - Katalog: nach OpenAI `Provider("google", "Google", (Nano Banana 3 = "nano-banana-3", Nano Banana 2.1 = "nano-banana-2.1", Nano Banana 2 Lite = "nano-banana-2-lite"))`.
  - `_tiers.html` bekommt `max_pixels`; Optionen mit `width * height > max_pixels` erhalten am Ende ` · {{ t('generate.upscaled') }}`. `model_fields_context` liefert `max_pixels` mit.
  - `/sizes`: `size_options(request, aspect, tier="", provider="", model="", channel="")`; `max_pixels` über `resolve_choice(provider, model, channel)`. Das Seitenverhältnis-Feld schickt dafür `hx-include="#model-fields"`.
  - i18n: `generate.thinking_level` (en „Thinking“, de „Denkstufe“, tr „Düşünme düzeyi“), `generate.upscaled` (en „upscaled“, de „hochgerechnet“, tr „büyütülmüş“).

- [ ] **Step 1: Tests schreiben:**
  - `tests/test_catalog.py`: `test_openai_models_in_order` → Anbieter `["openai", "google"]`; neu `test_google_models_in_order`: Label „Google“, Modelle `[("nano-banana-3", "Nano Banana 3"), ("nano-banana-2.1", "Nano Banana 2.1"), ("nano-banana-2-lite", "Nano Banana 2 Lite")]`.
  - `tests/test_generate_web.py`:
    - `test_google_offers_three_models`: `model_fields(provider="google", model="", channel="")` → Modelloptionen wie oben, Kanäle `standard`, `official`, `selected(page, "thinking_level") == "high"`, „up to 14 references“, kein „upscaled“.
    - `test_lite_marks_upscaled_sizes`: `model_fields(provider="google", model="nano-banana-2-lite", aspect="16:9")` → kein `<select name="channel"`; Option „HD · 1280×720“ ohne Markierung; „Full HD · 1920×1080 · upscaled“, „QHD · 2560×1440 · upscaled“, „4K UHD · 3840×2160 · upscaled“.
    - `test_sizes_endpoint_marks_for_the_model`: `GET /sizes?aspect=1:1&provider=google&model=nano-banana-2-lite&channel=standard` → „1K · 1024×1024“ ohne, „2K · 2048×2048 · upscaled“ mit Markierung; `GET /sizes?aspect=1:1` → kein „upscaled“.
    - `test_aspect_select_sends_the_model`: `<select name="aspect"` trägt `hx-include="#model-fields"`.
    - `test_gpt_sizes_not_marked`: Generieren-Seite mit Vorgabemodell und mit gespeicherter Wahl `gpt-image-2` → kein „upscaled“.
    - `test_nb3_count_two_sends_two_tasks`: `generate(web, provider="google", model="nano-banana-3", channel="standard", thinking_level="high", count="2")` → `completed`, 2 Submits mit `aspect_ratio "16:9"`, `resolution "2k"`, `thinking_level "high"`, `output_format "png"`; `model_id "nano-banana-3"`.
    - `test_estimate_sums_google_tasks`: Preisabfrage `model="nano-banana-2.1"`, `count="3"` → drei Schätzungen mit Modell `nano-banana-2.1`, „30“ im Preis.
    - `test_upscaled_label_translated` (parametrisiert): de „hochgerechnet“, tr „büyütülmüş“ (2 Lite, 16:9).
    - (`test_every_model_setting_has_a_label` deckt `thinking_level` ab und wird bis Step 3 rot.)
- [ ] **Step 2:** `timeout 600 .venv/bin/pytest tests/test_catalog.py tests/test_generate_web.py` → FAIL.
- [ ] **Step 3:** Katalog, Route, Vorlagen, Übersetzungen umsetzen.
- [ ] **Step 4:** `timeout 600 .venv/bin/pytest` → grün.
- [ ] **Step 5: Browsertest** (Chromium, Deutsch, Fake-reAPI mit Preis je Modell; Server wie `serve_models.py` aus Stufe 1, 18 Referenzen): Anbieter Google zeigt drei Modelle; 2 Lite ohne Kanalfeld, Denkstufe fehlt, Full HD als „hochgerechnet“ markiert; Seitenverhältnis 1:1 → „2K · 2048×2048 · hochgerechnet“, „1K“ ohne; Wechsel zu Nano Banana 3 → keine Markierung, Denkstufe „high“; 11 Referenzen + 2 Lite → elfte markiert, Hinweis, Generieren gesperrt; Prompt mit 20.001 Zeichen eingefügt → Hinweis, ganz erhalten; Nano Banana 3, 2 Bilder → Auftrag mit zwei Ergebnissen; Wahl bleibt nach Neuladen; `models_check.js` (Stufe 1), `refs_check.js`, `phone_layout.js` laufen weiter. Screenshot.
- [ ] **Step 6: Commit** – `git commit -m "Offer Google models and mark upscaled sizes"`

### Task 4: Testaufträge bei reAPI (kostet Geld)

**Files:** `src/visuail_atelier/models/nano_banana.py` und Tests nur bei Abweichungen; `docs/concept.md` (§7: Nano Banana 3, 2.1, neu 2 Lite)

- [ ] **Step 1:** Payloads ohne Referenzen mit den Adaptern bauen (16:9 Full HD, count 1, Vorgaben): Nano Banana 3 standard; 2.1 standard; 2 Lite; 3 official; 2.1 official. Für jeden `estimate_cost` (kostenlos).
- [ ] **Step 2: STOPP** – dem Nutzer die fünf Aufträge mit geschätzten Kosten nennen (einzelne streichbar) und auf „los“ warten. Ohne „los“ nichts senden.
- [ ] **Step 3:** Nach „los“: je Auftrag `submit_task`, dann `get_task` bis fertig; Bild in den Scratch laden; festhalten: gelieferte Pixelgröße, Format, `usage.credits`, Fehlermeldung; Probe mit `fit_exact` auf 1920×1080.
- [ ] **Step 4:** Abweichungen einarbeiten, jeweils Test zuerst (RED→GREEN): 2k-Pixel anders → `TIER_PIXELS["2k"]` = gemessene Fläche, 1k und 4k im selben Verhältnis (Fläche ÷ 4 bzw. × 4), solange nicht gemessen; 2 Lite → `LITE_PIXELS` = gemessene Fläche; Kanal liefert nicht → aus `channels` entfernen und dem Nutzer sagen.
- [ ] **Step 5:** Ergebnisse in `docs/concept.md` §7 eintragen (Nano Banana 3 und 2.1 aktualisieren, Abschnitt Nano Banana 2 Lite neu: IDs, Felder, Größe, Preise, Datum).
- [ ] **Step 6:** `timeout 600 .venv/bin/pytest` → grün; **Commit** – `git commit -m "Record Nano Banana test results"`

### Task 5: Doku und Version 0.5.0

**Files:** `README.md` (Modelltabelle um Google ergänzen, Markierung „upscaled“ erklären), `CHANGELOG.md` (`## [0.5.0] - <Datum>`, Added/Changed), `src/visuail_atelier/__init__.py`, `tests/test_config.py`

- [ ] **Step 1:** `test_version_is_semver_and_current_release` erwartet `0.5.0` → FAIL.
- [ ] **Step 2:** Version, Changelog, README.
- [ ] **Step 3:** `timeout 600 .venv/bin/pytest` → grün.
- [ ] **Step 4: Commit** – `git commit -m "Document the Google models, set version 0.5.0"`
