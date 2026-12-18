# Löschen in der Galerie Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Delete-Knopf in der Galerie, der Bilder in einen Papierkorb im Projekt legt, den die App nach `TRASH_DAYS` Tagen leert.

**Architecture:** `fileops.delete_images` verschiebt Bild und Beschreibung in `_trash/<Tag>/…` und setzt den Ergebnis-Eintrag auf `deleted` (Muster: `move_images`, Rückbau bei Fehlern). `maintenance.purge_trash` läuft in `housekeeping`. Route `POST /projects/{name}/gallery/delete`, Knöpfe in `gallery.html`, Rückfrage in `files.js`.

**Tech Stack:** Python 3.13, FastAPI, Jinja2, SQLite, pytest, Playwright (Scratch).

**Spec:** `docs/superpowers/specs/2026-12-18-gallery-delete-design.md`

## Global Constraints

- Oberfläche, Code, Commits Englisch; de und tr als Übersetzungen mit denselben Schlüsseln.
- Nichts überschreiben; Namen ohne Rücksicht auf Groß/Klein vergleichen (SMB).
- Keine Datenbank-Schemaänderung.
- Version `0.6.3`; `.env` und `docker-compose.yml` müssen nicht geändert werden.
- Tests: `timeout 600 .venv/bin/pytest`.

## Review Focus

1. Gleicher Name zweimal am selben Tag gelöscht → `F1.png` und `F1-2.png` im Papierkorb, nichts überschrieben.
2. Bild aus einem Unterordner (`Images/Szene 1/F1.png`) → `_trash/<Tag>/Images/Szene 1/F1.png`.
3. Beschreibung nicht lesbar oder fehlt → Bild wird trotzdem gelöscht.
4. Aufräumen fasst nur `JJJJ-MM-TT`-Ordner an, keine Verknüpfungen, nichts außerhalb von `_trash`.
5. Inbox und versteckte Ordner bleiben unlöschbar (403/404).

---

### Task 1: Papierkorb in fileops, Aufräumen, Einstellungen

**Files:** Modify `config.py`, `fileops.py`, `maintenance.py`, `.env.example`; Test `tests/test_config.py`, `tests/test_fileops.py`, `tests/test_maintenance.py`.

**Interfaces:**
- Produces: `Settings.folder_trash: str = "_trash"`, `Settings.trash_days: int = 30`; `DeleteReport(deleted: list[str], missing: list[str])`; `delete_images(settings, db, project_name, rel, names, now: datetime) -> DeleteReport`; `purge_trash(settings, now: datetime) -> int` (Anzahl entfernter Tagesordner); `housekeeping` liefert zusätzlich `"trash"`.

- [ ] Tests zuerst: Konfiguration (Vorgabe, versteckter Name Pflicht, verschieden von anderen Ordnern, Tage 1–3650); `delete_images` (Bild + Beschreibung in den Tagesordner, Ergebnis `deleted`, Unterordner, zweimal gleicher Name, fehlende/unlesbare Beschreibung, nichts gewählt, Inbox verweigert, fehlende Datei unter `missing`, Rückbau wenn die Beschreibung nicht folgen kann); `purge_trash` (alte Tagesordner weg, junge bleiben, fremde Namen und Verknüpfungen bleiben, mehrere Projekte).
- [ ] RED, dann umsetzen, GREEN, ganze Suite.
- [ ] Commit `Move deleted gallery images into a trash folder that empties itself`.

### Task 2: Knöpfe, Route, Texte, Doku, Version

**Files:** Modify `web/gallery_actions.py`, `web/pages.py` (Meldung `delete`), `web/templates/gallery.html`, `web/static/files.js`, `web/static/app.css`, `i18n/*.json`, `README.md`, `CHANGELOG.md`, `__init__.py`; Test `tests/test_gallery_actions.py`, `tests/test_gallery.py`, `tests/test_config.py`.

- [ ] Tests zuerst: Route löscht und leitet mit Meldung um (Anzahl, Ordner, Tage); ohne Auswahl Fehler; Inbox 403; Galerie zeigt Delete je Bild und Delete selected mit Rückfragetexten; Übersetzungen de/tr.
- [ ] RED, umsetzen, GREEN, ganze Suite, Browsertest im Scratch (Rückfrage abbrechen → bleibt; bestätigen → weg, Datei im Papierkorb; Mehrfachauswahl; Handy nicht zu breit).
- [ ] Commit `Add a delete button to the gallery, set version 0.6.3`; main per Fast-Forward; in den Arbeitszweig der Stufe 3 übernehmen.

---

## Erweiterung nach Kriterion (18.12.2026)

Task 2 oben ist als Zwischenstand committet (Knöpfe unter dem Bild); Task 5 ersetzt die Knöpfe durch Symbole.

### Task 3: Tabelle trash, Wiederherstellen, endgültig löschen

**Files:** `db.py` (Migration 2), `fileops.py`, `maintenance.py`; Tests `test_db.py`, `test_fileops.py`, `test_maintenance.py`.

**Interfaces:** `TrashItem(id, original_path, trash_path, deleted_at, days_left)`; `list_trash(settings, db, project_name, now) -> list[TrashItem]` (fehlende Dateien → Zeile weg); `restore_trashed(settings, db, project_name, trash_id) -> str` (neuer Pfad); `discard_trashed(settings, db, project_name, trash_id) -> None`; `delete_images` schreibt die Zeile; `purge_trash(settings, db, now) -> int`.

- [ ] Tests zuerst: Zeile beim Löschen; Wiederherstellen (alter Ort, Unterordner neu angelegt, Name belegt → `-2`, Beschreibung zurück mit neuem saved_path, Ergebnis wieder `saved`, Rückbau bei Fehler, fremdes Projekt/unbekannte Nummer → NotFound); endgültig löschen; Liste (neueste zuerst, Resttage, verschwundene Dateien fallen weg); Aufräumen nach Zeilen und Tagesordnern.
- [ ] Commit `Keep a list of deleted images, restore them or delete them for good`.

### Task 4: Seite Papierkorb

**Files:** `web/trash.py` (neu, Router), `main.py`, `templates/trash.html`, `templates/gallery.html` (Link mit Anzahl), `i18n/*.json`; Test `tests/test_trash_web.py`.

- [ ] Tests zuerst: Seite listet Kacheln mit Herkunft, Datum, Resttagen; leer → Hinweis; Wiederherstellen/endgültig löschen per POST mit Meldung; unbekannte Nummer 404; fremde Herkunft 403; Galerie verlinkt mit Anzahl; Übersetzungen.
- [ ] Commit `Add a trash page per project with restore and delete for good`.

### Task 5: Symbole über dem Bild, Rückfrage-Dialog

**Files:** `templates/gallery.html`, `_job_status.html`, `inbox.html`, `trash.html`, `templates/_icons.html` (neu), `base.html` (Dialog), `static/confirm.js` (neu), `static/files.js`, `static/app.css`, `i18n/*.json`; Tests `test_gallery*.py`, `test_generate_web.py`, `test_trash_web.py`.

- [ ] Tests zuerst: Symbole mit `aria-label`/`title`, Formular mit `data-confirm` und Knopftext; Dialog im Grundgerüst; bestehende Download-Tests auf Symbole umstellen.
- [ ] Commit `Show download, delete and restore as icons over the image, ask in a dialog`.

### Task 6: Doku, Version 0.6.3, Browsertest, main
