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
