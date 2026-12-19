# Umbenennen in der großen Ansicht, Ordnerliste bei „Keep“ – Umsetzungsplan (Teil von 0.12.1)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Ziel:** Bilder in der großen Ansicht umbenennen; bei „Keep“ zeigt ein Klick ins Ordnerfeld alle Ordner.

**Architektur:** `_details.html` bekommt ein Umbenennen-Formular, das `lightbox.js` per `fetch` an die bestehende Rename-Route schickt (JSON-Antwort). Seiten reagieren auf `lightbox:renamed`. Die Ordnerliste ist eine kleine Combobox in `ui.js`, die ihre Einträge aus der vorhandenen `<datalist>` liest.

**Technik:** FastAPI, Jinja2, htmx 2.0.11, Vanilla-JS, pytest, Playwright zur Prüfung.

**Spec:** `docs/superpowers/specs/2026-12-19-rename-and-keep-folder-design.md`

## Globale Vorgaben

- Regeln aus `CLAUDE.md` §1–5. Texte über `t()`; vorhandene Schlüssel `files.rename`, `files.rename_button`, `dialog.cancel`, `files.new_name`.
- Version bleibt 0.12.1; der CHANGELOG-Eintrag 0.12.1 bekommt die Punkte dazu.
- Vor dem Push: `timeout 600 .venv/bin/pytest`.

## Review Focus

1. Esc im Umbenennen-Feld oder in der Ordnerliste schließt die große Ansicht oder das Keep-Panel nicht. → Browser in Task 3.
2. Vergebener Name, ungültiger Name, Name mit gleicher Endung (`F1.png`). → Tests in Task 1.
3. Umbenennen einer gewählten Referenz auf „Generieren“: Die Zeile behält Platz und Nummer. → Browser in Task 3.
4. Enter in der Ordnerliste übernimmt den Ordner und schickt das Keep-Formular nicht ab. → Browser in Task 3.
5. Bild im Eingang oder Papierkorb: kein Stift. → Test in Task 1.

---

### Task 1: Umbenennen in der großen Ansicht

**Dateien:** `web/gallery_actions.py`, `web/pages.py` (Route `details`), `web/templates/_details.html`, `web/static/lightbox.js`, `files.js`, `generate.js`, `job.js`, `app.css`; Tests in `tests/test_gallery_actions.py`, `tests/test_details_web.py`.

**Schnittstellen:**
- Rename-Route: mit `Accept: application/json` → `{"name": new_name, "path": new_rel}`; Fehler über `_refusal` (`{"error": …}`).
- `details`: neuer Kontext `can_rename: bool` (nicht Papierkorb, `managed_folder` für `info.folder` ohne Fehler).
- `_details.html`: `<dd class="details-name">` mit `<span>`, Knopf `data-rename-open`, Formular `form.rename-inline[hidden]` (`action` = Rename-Route, Felder `path`, `name`, `new_name` mit dem Namen ohne Endung, `maxlength="64"`), `p.rename-error[hidden]`.
- `lightbox.js`: Ereignis `lightbox:renamed` mit `detail = { old, path, src }`.

- [ ] Tests: JSON-Antwort, Fehler 409 bei vergebenem Namen als JSON, Stift bei Galeriebild, kein Stift bei `from=trash` und bei einem Bild im Eingang, Formular-Felder.
- [ ] FAIL sehen, umsetzen, PASS. Commit „Rename an image in the large view“.

### Task 2: Ordnerliste bei „Keep“

**Dateien:** `web/templates/_keep_form.html`, `web/static/ui.js`, `app.css`; Test in `tests/test_inbox.py` oder dem Test, der das Keep-Formular prüft.

- `_keep_form.html`: `list=` → `data-combobox="{{ folders_list }}"`.
- `ui.js`: Panel `div.chip-panel.combo-panel` nach dem Feld, Einträge als `<button type="button" role="option">`, aktueller Wert `aria-selected="true"`. Öffnen bei `focus` und `click`, filtern bei `input`, schließen bei `blur` (nach Klick), Esc, Auswahl. Tasten in einem Listener in der Capture-Phase, damit `inbox.js` und der Dialog Esc nicht erhalten.

- [ ] Test: Feld trägt `data-combobox`, kein `list=`, die `datalist` hat alle Ordner.
- [ ] FAIL sehen, umsetzen, PASS. Commit „Show all folders when the Keep folder field is clicked“.

### Task 3: Prüfung im Browser, Doku

- [ ] Playwright: Umbenennen in Galerie und Bibliothek (gewählte Referenz), Esc-Verhalten, Fehlermeldung; Keep-Liste in Eingang und großer Ansicht, Enter, Esc, Klick.
- [ ] CHANGELOG 0.12.1 und README (Gallery and files, Inbox) ergänzen.
- [ ] Ganze Suite, Commit, Push.
