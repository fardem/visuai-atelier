# Modellauswahl Stufe 3 (ByteDance Seedream, MiniMax H3) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Anbieter ByteDance (Seedream 5.5, 5.0 Pro, 5.0 Flash, 5.0 Lite) und MiniMax (H3, H3 Highspeed) wählbar, mit exakten Pixelgrößen wo möglich und der Einstellung „Prompt-Verbesserung“ bei MiniMax.

**Architecture:** Zwei neue Adapter-Module `models/seedream.py` und `models/minimax.py` nach dem Muster von GPT Image 2.6 (exakte Pixel) und Nano Banana (Seitenverhältnis + Stufe, ein Auftrag pro Bild). Eine Hilfsfunktion in `models/sizes.py` hält Pixelgrößen in den Grenzen eines Modells. Adapter sagen, welche Referenzformate sie nehmen; die Übergabe wandelt andere in PNG.

**Tech Stack:** Python 3.13, FastAPI, Jinja2, htmx 2, SQLite, Pillow, pytest, Playwright (Browsertest im Scratch).

**Spec:** `docs/superpowers/specs/2026-12-17-model-choice-stage-3-design.md` (baut auf Stufe 1 und 2 auf)

## Global Constraints

- Code, Bezeichner, Kommentare, Commit-Messages, Oberfläche auf Englisch; de und tr als Übersetzungen; en/de/tr haben dieselben Schlüssel.
- Keine kostenpflichtigen reAPI-Aufträge ohne ausdrückliches „los“ des Nutzers. `get_model_schema`, `estimate_cost`, Doku: jederzeit.
- Keine Datenbankänderung. Bestehende Familien (GPT, Nano Banana) bleiben unverändert.
- Jedes neue Modell hat genau einen Kanal `standard` (kein Kanalfeld).
- Seedream: exakte Pixel 921.600 bis 8.294.400 (5.5) bzw. 4.624.220 (5.0 Pro, Flash); Lite Seitenverhältnis + `resolution` 2K/3K/4K. MiniMax: exakte Pixel 655.360 bis 20.000.000.
- Prompt-Verbesserung: Einstellung `prompt_enhancement` mit `on`/`off`, Vorgabe `on`; Werte erscheinen roh wie bei Qualität. Label en „Prompt enhancement“, de „Prompt-Verbesserung“, tr „İstem iyileştirme“.
- Immer `output_format: "png"`; Wasserzeichen aus (`watermark: false` Seedream, `aigc_watermark: false` MiniMax).
- Version danach: `0.7.0`. Auf main erst nach den Testaufträgen.
- Tests: `timeout 600 .venv/bin/pytest` (addopts enthalten schon `-q`).

## Review Focus

1. XGA (1024×768) bei Seedream → angefragt wird 1120×832, im Eingang liegt exakt 1024×768 (Test Task 1).
2. WebP-Referenz bei Seedream 5.0 Lite → als PNG übergeben, auch wenn sie dabei verkleinert werden muss (Tests Task 3).
3. MiniMax mit 3 Bildern und Prompt-Verbesserung aus → ein Auftrag mit `n: 3` und `disable_prompt_enhanced: true` (Tests Task 2 und 4).
4. Wechsel von MiniMax (Prompt-Verbesserung aus) zu Seedream → die fremde Einstellung wird ignoriert, kein Fehler (Test Task 4).
5. 4K UHD bei 5.0 Pro und Flash ist markiert, bei 5.5, Lite und MiniMax nicht; GPT und Google bleiben unverändert (Test Task 4).

---

### Task 1: Pixelgrößen und Seedream-Adapter

**Files:**
- Modify: `src/visuai_atelier/models/sizes.py`, `src/visuai_atelier/models/__init__.py`
- Create: `src/visuai_atelier/models/seedream.py`
- Test: `tests/test_seedream.py` (neu)

**Interfaces:**
- Produces: `fit_pixel_range(width: int, height: int, min_pixels: int, max_pixels: int) -> tuple[int, int]` in `sizes.py`: Zielgröße unverändert, wenn die Pixelzahl in den Grenzen liegt; sonst im selben Seitenverhältnis skaliert und beide Kanten auf Vielfache von 16 gerundet (unter dem Minimum aufwärts, über dem Maximum abwärts), sodass die Grenze sicher eingehalten wird.
- Produces in `seedream.py`: `SEEDREAM_MIN_PIXELS = 921_600`, `SEEDREAM_55_MAX_PIXELS = 8_294_400`, `SEEDREAM_50_MAX_PIXELS = 4_624_220`, `LITE_TIER_PIXELS = {"2K": 2048 * 2048, "3K": 3072 * 3072, "4K": 4096 * 4096}`, `lite_resolution(target: SizeOption) -> str` (kleinste Stufe mit Fläche ≥ Ziel, sonst "4K"); Klassen `Seedream55Adapter` (`doubao-seedream-5-5`), `Seedream50ProAdapter` (`doubao-seedream-5-0-pro`), `Seedream50FlashAdapter` (`doubao-seedream-5-0-flash`), `Seedream50LiteAdapter` (`doubao-seedream-5-0-lite`); je `variants = ("",)`, `channels = ("standard",)`, `model_id` = Familie, Klassenattribut `reference_formats: tuple[str, ...] | None` (None; Lite `("png", "jpg")`).

- [ ] **Step 1: Tests schreiben** in `tests/test_seedream.py`:

```python
def test_fit_pixel_range_keeps_sizes_inside():
    assert fit_pixel_range(1920, 1080, 921_600, 4_624_220) == (1920, 1080)

def test_fit_pixel_range_scales_small_sizes_up():
    assert fit_pixel_range(1024, 768, 921_600, 4_624_220) == (1120, 832)
    assert fit_pixel_range(768, 1024, 921_600, 4_624_220) == (832, 1120)

def test_fit_pixel_range_scales_large_sizes_down():
    assert fit_pixel_range(3840, 2160, 921_600, 4_624_220) == (2864, 1600)
    assert fit_pixel_range(3840, 2160, 921_600, 8_294_400) == (3840, 2160)
```

Weitere Tests (Namen und Kernaussagen):
- `test_seedream_model_ids`: für alle vier Familien `model_id("", "standard") == family`; `model_id("", "official")` → `UserError`.
- `test_seedream_capabilities`: 5.5 `(10, 32_000, 10, (), None)`; Pro und Flash `(10, 32_000, 10, (), 4_624_220)`; Lite `(14, 4_000, 10, (), None)` als (max_references, max_prompt_chars, max_count, settings, max_pixels).
- `test_seedream_55_payload`: 16:9 Full HD, 2 Referenzen, count 2 → zwei gleiche Payloads `{"model": "doubao-seedream-5-5", "prompt": …, "size": "1920x1080", "output_format": "png", "watermark": False, "image": [u1, u2]}`.
- `test_seedream_pro_and_flash_payload`: gleiche Form mit `image_urls` statt `image`; kein `aspect_ratio`, kein `n`.
- `test_seedream_xga_asks_for_minimum` (Review Focus 1): Pro, 4:3 XGA → `"size": "1120x832"`.
- `test_seedream_50_4k_uhd_asks_for_maximum`: Pro und Flash 4K UHD → `"2864x1600"`; 5.5 4K UHD → `"3840x2160"`.
- `test_lite_resolution`: 16:9 HD, Full HD, QHD → `"2K"`; 4K UHD → `"3K"`; 1:1 2K → `"2K"`.
- `test_lite_payload`: count 3 → drei Payloads `{"model": "doubao-seedream-5-0-lite", "prompt": …, "size": "16:9", "resolution": "2K", "output_format": "png", "watermark": False, "image_urls": […]}`, kein `n`.
- `test_lite_limits`: 15 Referenzen → `UserError` `error.too_many_references`; 4.001 Zeichen → `error.prompt_too_long`.
- `test_seedream_reference_limits`: `max_reference_bytes` 30 MB (5.5, Flash), 10 MB (Pro, Lite); `reference_formats` Lite `("png", "jpg")`, die anderen `None`.

- [ ] **Step 2:** `timeout 600 .venv/bin/pytest tests/test_seedream.py` → FAIL (ImportError).
- [ ] **Step 3:** `fit_pixel_range` in `sizes.py`, `seedream.py` mit den vier Adaptern, Registrierung in `models/__init__.py` (Import und `ADAPTERS.update` wie bei Nano Banana). Exakte Pixel: `fit_pixel_range(target.width, target.height, SEEDREAM_MIN_PIXELS, max)`; mehrere Bilder = Kopien der Payload (ein Auftrag pro Bild).
- [ ] **Step 4:** `timeout 600 .venv/bin/pytest` → alles grün.
- [ ] **Step 5: Commit** – `git commit -m "Add the Seedream adapters with exact pixel sizes"`

### Task 2: MiniMax-H3-Adapter mit Prompt-Verbesserung

**Files:**
- Create: `src/visuai_atelier/models/minimax.py`
- Modify: `src/visuai_atelier/models/__init__.py`, `src/visuai_atelier/i18n/{en,de,tr}.json`
- Test: `tests/test_minimax.py` (neu)

**Interfaces:**
- Consumes: `fit_pixel_range` (Task 1).
- Produces: `PROMPT_ENHANCEMENT = Setting("prompt_enhancement", ("on", "off"), "on")`, `MINIMAX_MIN_PIXELS = 655_360`, `MINIMAX_MAX_PIXELS = 20_000_000`, Klasse `MiniMaxH3Adapter` (`family = "minimax-h3-image"`, `variants = ("", "highspeed")`, `channels = ("standard",)`, `max_reference_bytes = 30 MB`, `reference_formats = None`); `model_id` hängt die Variante an (`minimax-h3-image-highspeed`). i18n-Schlüssel `generate.prompt_enhancement`.

- [ ] **Step 1: Tests schreiben** (Namen und Kernaussagen):
- `test_minimax_model_ids`: `("", "standard")` → `"minimax-h3-image"`, `("highspeed", "standard")` → `"minimax-h3-image-highspeed"`; unbekannte Variante oder Kanal → `UserError`.
- `test_minimax_capabilities`: beide Varianten `(16, 32_000, 10, (PROMPT_ENHANCEMENT,), None)`.
- `test_minimax_payload_one_task_for_all_images`: 16:9 Full HD, count 3, 2 Referenzen → genau eine Payload `{"model": "minimax-h3-image", "prompt": …, "size": "1920x1080", "n": 3, "output_format": "png", "aigc_watermark": False, "disable_prompt_enhanced": False, "images": [{"image_url": u1}, {"image_url": u2}]}`.
- `test_minimax_prompt_enhancement_off` (Review Focus 3): Option `off` → `"disable_prompt_enhanced": True`; der Schlüssel `prompt_enhancement` steht nicht in der Payload.
- `test_minimax_without_references_sends_no_images`: kein Schlüssel `images`.
- `test_minimax_xga_is_sent_exactly`: 4:3 XGA → `"size": "1024x768"` (über dem Minimum 655.360).
- `test_prompt_enhancement_label`: en „Prompt enhancement“, de „Prompt-Verbesserung“, tr „İstem iyileştirme“ (über den Übersetzer, wie die bestehenden Label-Tests).

- [ ] **Step 2:** `timeout 600 .venv/bin/pytest tests/test_minimax.py` → FAIL.
- [ ] **Step 3:** `minimax.py`, Registrierung, i18n-Schlüssel in allen drei Sprachen.
- [ ] **Step 4:** `timeout 600 .venv/bin/pytest` → grün (auch `test_every_model_setting_has_a_label`).
- [ ] **Step 5: Commit** – `git commit -m "Add the MiniMax H3 adapter with the prompt enhancement setting"`

### Task 3: Referenzformate je Modell (WebP → PNG)

**Files:**
- Modify: `src/visuai_atelier/imaging.py`, `src/visuai_atelier/handover/__init__.py`, `src/visuai_atelier/handover/webtemp.py`, `src/visuai_atelier/models/__init__.py` (Protokoll), `src/visuai_atelier/models/gpt_image.py`, `src/visuai_atelier/models/nano_banana.py`, `src/visuai_atelier/jobs.py`
- Test: `tests/test_webtemp_service.py`, `tests/test_imaging.py`, `tests/test_jobs.py`, `tests/fake_models.py`

**Interfaces:**
- Consumes: `reference_formats` der Adapter (Task 1 und 2).
- Produces: `png_within_limit(src: Path, dst: Path, max_bytes: int | None) -> Path` in `imaging.py` (schreibt immer PNG, EXIF-gedreht, bei Bedarf verkleinert bis `max_bytes`; `shrink_to_limit` nutzt es für zu große Dateien). `publish(files, *, job_id=None, max_bytes=None, formats: Collection[str] | None = None) -> Publication` im Protokoll und in `WebtempHandover`: eine Datei, deren Endung (`png`/`jpg`/`webp` aus `image_extension`) nicht in `formats` steht, wird als `ref-NN.png` geschrieben. `ModelAdapter.reference_formats: tuple[str, ...] | None`; GPT, Nano Banana und `SmallAdapter` setzen `None`. `JobService` übergibt `formats=adapter.reference_formats`.

- [ ] **Step 1: Tests schreiben** (Namen und Kernaussagen; WebP-Datei im Test mit Pillow erzeugen):
- `test_publish_converts_formats_the_model_does_not_take` (Review Focus 2): WebP 64×48, `formats=("png", "jpg")` → Name `ref-01.png`, Datei ist PNG, 64×48.
- `test_publish_keeps_allowed_formats`: JPEG mit `formats=("png", "jpg")` → `ref-01.jpg`, Bytes gleich.
- `test_publish_without_formats_keeps_webp`: `formats=None` → `ref-01.webp`.
- `test_converted_reference_respects_max_bytes` (Review Focus 2): WebP mit Rauschen, `formats=("png", "jpg")`, `max_bytes` klein → PNG ≤ `max_bytes`.
- `test_job_passes_reference_formats` (`tests/test_jobs.py`): der Fake-Handover merkt sich `formats`; ein Lite-Auftrag mit Referenz übergibt `("png", "jpg")`, ein GPT-2.6-Auftrag `None`.

- [ ] **Step 2:** Tests laufen lassen → FAIL (unerwartetes Argument `formats`).
- [ ] **Step 3:** `png_within_limit`, `formats` in Protokoll und `WebtempHandover.publish`, Attribut an allen Adaptern, `JobService` übergibt es, Fake-Handover in `tests/test_jobs.py` nimmt `formats`.
- [ ] **Step 4:** `timeout 600 .venv/bin/pytest` → grün.
- [ ] **Step 5: Commit** – `git commit -m "Convert references to PNG for models that do not take their format"`

### Task 4: Anbieter ByteDance und MiniMax auf der Generieren-Seite

**Files:**
- Modify: `src/visuai_atelier/models/catalog.py`
- Test: `tests/test_catalog.py`, `tests/test_generate_web.py`; Browsertest im Scratch (`stage3_check.js` nach dem Muster von `google_check.js`, `phone_layout.js`)

**Interfaces:**
- Consumes: die Familien aus Task 1 und 2.
- Produces: `Provider("bytedance", "ByteDance", …)` mit Schlüsseln/Labels `doubao-seedream-5-5` „Seedream 5.5“, `doubao-seedream-5-0-pro` „Seedream 5.0 Pro“, `doubao-seedream-5-0-flash` „Seedream 5.0 Flash“, `doubao-seedream-5-0-lite` „Seedream 5.0 Lite“; `Provider("minimax", "MiniMax", …)` mit `minimax-h3-image` „MiniMax H3“ und `minimax-h3-image:highspeed` „MiniMax H3 Highspeed“. Reihenfolge der Anbieter: openai, google, bytedance, minimax.

- [ ] **Step 1: Tests schreiben** (Namen und Kernaussagen):
- `test_catalog.py`: Anbieterliste `["openai", "google", "bytedance", "minimax"]`; `test_bytedance_models_in_order`, `test_minimax_models_in_order` mit den Schlüsseln und Labels oben.
- `test_generate_web.py`:
  - Anbieter-Optionen im Feld erweitert (bestehenden Test anpassen).
  - `test_bytedance_offers_four_models`, `test_minimax_offers_two_models`; kein Kanalfeld bei diesen Modellen.
  - `test_pro_and_flash_mark_4k_uhd` (Review Focus 5): Felderblock 16:9 bei Pro und Flash → „4K UHD · 3840×2160 · upscaled“, QHD ohne Markierung; bei 5.5, Lite und MiniMax keine Markierung.
  - `test_minimax_shows_prompt_enhancement_on`: Feld `prompt_enhancement` mit `on` gewählt.
  - `test_minimax_three_images_one_task` (Review Focus 3): Preisabfrage mit count 3 und `prompt_enhancement=off` → genau eine Schätzung, Eingabe mit `n: 3` und `disable_prompt_enhanced: True`.
  - `test_seedream_three_images_three_tasks`: Preisabfrage Flash mit count 3 → drei Schätzungen.
  - `test_foreign_setting_ignored_after_switch` (Review Focus 4): Preisabfrage mit Seedream 5.5 und zusätzlich `prompt_enhancement=off` im Formular → 200, Eingabe ohne `disable_prompt_enhanced`.
- [ ] **Step 2:** Tests laufen lassen → FAIL.
- [ ] **Step 3:** Katalog erweitern.
- [ ] **Step 4:** `timeout 600 .venv/bin/pytest` → grün. Browsertest im Scratch gegen einen Fake-Server mit Preisen für die sechs Modelle: Anbieter und Modelle wählbar, Markierung bei Pro/Flash, Prompt-Verbesserung bei MiniMax, Lite mit 15 Referenzen und 4.001 Zeichen markiert und gesperrt; dazu `phone_layout.js` (keine Seite zu breit) und `models_check.js` (Anbieterliste erweitert).
- [ ] **Step 5: Commit** – `git commit -m "Offer the ByteDance and MiniMax models on the Generate page"`

### Task 5: Testaufträge bei reAPI (kostet Geld)

**Files:** `docs/concept.md` §7 (Ergebnisse), ggf. `models/seedream.py`, `models/minimax.py` mit Tests

- [ ] **Step 1:** Liste und Schätzungen nennen (Spec: sechs Aufträge, 16:9 Full HD, ca. 187 Credits) und auf „los“ warten. Ohne „los“ endet die Stufe hier nicht: Task 6 wartet.
- [ ] **Step 2:** Nach „los“ die sechs Aufträge über reAPI senden (Prompt neutral, ohne Referenzen bei 5.5, Pro, Lite, H3; je eine öffentliche Referenz bei Flash und H3 Highspeed, wenn eine im Scratch bereitliegt, sonst ohne). Je Auftrag messen: gelieferte Pixel, Format, `usage.credits`, bei MiniMax der umgeschriebene Prompt.
- [ ] **Step 3:** Weicht etwas von der Annahme ab (Pixelgröße nicht exakt, Lite-Stufe anders, MiniMax deutlich teurer), Werte mit Test anpassen und als Ruling ins Ledger. Ergebnisse ins Konzept §7.
- [ ] **Step 4:** `timeout 600 .venv/bin/pytest` → grün. **Commit** – `git commit -m "Record the Seedream and MiniMax test job results"`

### Task 6: Doku und Version 0.7.0

**Files:** `README.md` (Modelltabelle um ByteDance und MiniMax, Prompt-Verbesserung, Pro berechnet blockierte Bilder, XGA bei Seedream), `CHANGELOG.md` (`## [0.7.0] - <Datum>`, Added/Changed), `src/visuai_atelier/__init__.py`, `tests/test_config.py`

- [ ] **Step 1:** `test_version_is_semver_and_current_release` erwartet `0.7.0` → FAIL.
- [ ] **Step 2:** Version, Changelog, README.
- [ ] **Step 3:** `timeout 600 .venv/bin/pytest` → grün.
- [ ] **Step 4: Commit** – `git commit -m "Document the ByteDance and MiniMax models, set version 0.7.0"`
