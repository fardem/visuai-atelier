# Referenz-Reihenfolge und Prompt-Feld – Implementierungsplan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ausgewählte Referenzen reihen sich in Klickreihenfolge unter dem Prompt ein, sind umsortierbar und nummeriert (= Bild 1, 2 … an reAPI); das Prompt-Feld wächst bis zur doppelten Höhe mit und merkt sich eine von Hand gezogene Höhe.

**Architecture:** Der Server rendert die Reihe (Reihenfolge aus dem Formular) mit versteckten Feldern `references`; der Bestand hat nur noch unbenannte Häkchen. `web/static/references.js` (Ereignis-Delegation, damit es nach htmx-Austausch von `#generate-main` weiter läuft) baut die Reihe um, nummeriert, begrenzt auf 16 und löst `change` am Formular aus (Preis). Prompt-Höhe in `localStorage`.

**Tech Stack:** Jinja2, eigenes JavaScript ohne Paket, htmx 2 (vorhanden), pytest, Playwright (nur Browsertest in der Sandbox).

**Spec:** `docs/superpowers/specs/2026-12-17-reference-order-design.md`

## Global Constraints

- Code, Kommentare, Oberfläche auf Englisch; neue Texte in `i18n/en.json`, `de.json`, `tr.json` (gleiche Schlüssel).
- Keine neuen Abhängigkeiten; eigenes JavaScript nur in `web/static/references.js`.
- Höchstens `max_references` (16) ausgewählt; Server-Prüfung bleibt wie sie ist.
- Keine kostenpflichtigen reAPI-Aufrufe, auch nicht in Tests (Fake-Client wie bisher).
- Version `0.3.0` mit Abschnitt in `CHANGELOG.md`.
- `timeout 600 .venv/bin/pytest` am Ende jeder Task grün.

## Review Focus

1. Reihenfolge nach einem Fehler beim Absenden (z. B. leerer Prompt) → Reihe zeigt dieselbe Reihenfolge, versteckte Felder in derselben Reihenfolge (Test Task 1).
2. Nach dem htmx-Austausch von `#generate-main` funktionieren Klick, Ziehen und Nummern weiter, nichts doppelt gebunden (Browsertest Task 2).
3. Pfade mit Leerzeichen, `#`, `&`, Umlauten bleiben in Reihe und versteckten Feldern unverändert (Test Task 1, Browsertest Task 2).
4. Bei 16 Ausgewählten nimmt der Bestand nichts mehr an; Herausnehmen gibt ihn wieder frei (Browsertest Task 2).
5. Gespeicherte Prompt-Höhe nach Neuladen; Mitwachsen endet bei doppelter Grundhöhe (Browsertest Task 2).

---

### Task 1: Reihe unter dem Prompt (Server und Vorlage)

**Files:**
- Modify: `src/visuail_atelier/web/templates/generate.html`, `src/visuail_atelier/web/static/app.css`, `i18n/*.json`
- Test: `tests/test_generate_web.py`

**Interfaces:**
- Produces (HTML, von Task 2 genutzt): `<div id="selected-references" data-max="16">` direkt unter dem Prompt mit je Bild `<div class="ref-tile" draggable="true" data-path="…">` (darin `<input type="hidden" name="references" value="…">`, Bild, `<button class="ref-number" data-action="first">N</button>`, Knöpfe `data-action="left|right|remove"`), Zähler `#reference-count`, Hinweis `#reference-limit` (hidden), `<template id="ref-tile-template">` mit derselben Kachel leer; Bestand: `<input type="checkbox" class="ref-pick" value="…">` ohne `name`, Nummer `<span class="ref-badge">`.
- Neue i18n-Schlüssel: `generate.selected_references`, `generate.selected_count` (`{count}`, `{max}`), `generate.reference_order_hint`, `generate.reference_limit` (`{max}`), `generate.make_first`, `generate.move_left`, `generate.move_right`, `generate.remove_reference`; `generate.references_hint` → „click to add, up to {max}“ (de/tr entsprechend).

- [ ] **Step 1: Tests schreiben** – `test_selected_references_keep_their_order_after_an_error` (POST mit leerem Prompt und `references=[b, a]` → 400; in der Antwort steht der versteckte Wert `b` vor `a` und die Nummern 1, 2 in dieser Reihenfolge), `test_job_keeps_the_submitted_reference_order` (`[b, a]` → `job["references"] == [b, a]`), `test_reference_picker_has_no_named_checkboxes` (kein `name="references"` mit `type="checkbox"`; `class="ref-pick"` vorhanden), `test_odd_reference_paths_round_trip` (`References/F1 face #2 & ü.png` im versteckten Feld HTML-escaped und in `job["references"]` unverändert), `test_reference_order_hint_translated` (de/tr Text sichtbar).
- [ ] **Step 2:** `timeout 600 .venv/bin/pytest tests/test_generate_web.py -q` → FAIL.
- [ ] **Step 3:** Vorlage, CSS, Übersetzungen umsetzen.
- [ ] **Step 4:** `timeout 600 .venv/bin/pytest` → grün.
- [ ] **Step 5: Commit** – `git commit -m "Show selected references in order under the prompt"`

### Task 2: Auswahl, Umsortieren und Prompt-Höhe im Browser

**Files:**
- Create: `src/visuail_atelier/web/static/references.js`
- Modify: `generate.html` (Script-Tag außerhalb von `#generate-main`, Prompt `data-autogrow`), `app.css`
- Test: `tests/test_generate_web.py` (Script eingebunden, außerhalb `#generate-main`); Browsertest im Scratch

**Interfaces:**
- Consumes: HTML aus Task 1.
- Verhalten: Klick auf `.ref-pick` hängt an oder nimmt heraus; Ziehen (HTML5 drag & drop) in der Reihe; `first|left|right|remove`; nach jeder Änderung Nummern in Reihe und Bestand neu, Zähler, Grenze (Bestand-Häkchen `disabled` bei 16, Hinweis sichtbar), `form.dispatchEvent(new Event("change", {bubbles: true}))`. Prompt: Grundhöhe = gespeicherte Höhe (`localStorage["atelier.promptHeight"]`) oder Starthöhe; beim Tippen `clamp(scrollHeight, Grundhöhe, 2 × Grundhöhe)`; von Hand gezogene Höhe (Pointer-Ende, Höhe ≠ zuletzt gesetzte) wird gespeichert und neue Grundhöhe. Initialisierung bei `DOMContentLoaded` und `htmx:load`.

- [ ] **Step 1: Test schreiben** – `test_generate_page_loads_reference_script_outside_swapped_part` (Script `/static/references.js` steht nach dem Ende von `#generate-main`; Prompt hat `data-autogrow`).
- [ ] **Step 2:** Test → FAIL.
- [ ] **Step 3:** `references.js`, Vorlage, CSS umsetzen.
- [ ] **Step 4:** `timeout 600 .venv/bin/pytest` → grün.
- [ ] **Step 5: Browsertest** (Chromium, Deutsch, Fake-reAPI): Klickreihenfolge = Nummern; Ziehen; Zahl → Bild 1; ◀ ▶; ✕ und erneuter Klick; 16er-Grenze und Freigabe; Preisabfrage nach Änderung; Absenden mit leerem Prompt → Reihenfolge bleibt, danach Bedienung weiter möglich; Job mit Prompt → `references` in Anzeige-Reihenfolge; Prompt wächst bis doppelte Höhe; gezogene Höhe bleibt nach Neuladen. Screenshot.
- [ ] **Step 6: Commit** – `git commit -m "Order, reorder and limit references in the browser; grow the prompt field"`

### Task 3: Doku und Version 0.3.0

**Files:** `README.md` (Abschnitt Generating: Reihenfolge, Bild 1/2 im Prompt, Beispiel), `CHANGELOG.md` (`## [0.3.0] - <Datum>`), `src/visuail_atelier/__init__.py`, `tests/test_config.py`

- [ ] **Step 1:** `test_version_is_semver_and_current_release` erwartet `0.3.0` → FAIL.
- [ ] **Step 2:** Version, Changelog, README.
- [ ] **Step 3:** `timeout 600 .venv/bin/pytest` → grün.
- [ ] **Step 4: Commit** – `git commit -m "Document reference order, set version 0.3.0"`
