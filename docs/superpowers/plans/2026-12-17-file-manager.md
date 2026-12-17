# Dateiverwaltung in der Galerie – Implementierungsplan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Die Galerie bekommt in jedem Projektordner (außer `Inbox`) Ordner anlegen, Hochladen (auch per Drag & Drop), Verschieben (auch in ein anderes Projekt) und Umbenennen; erzeugte Bilder nehmen JSON und Datenbankeintrag mit.

**Architecture:** Die Dateioperationen liegen ohne Web-Bezug in `fileops.py` (testbar ohne Server), die Routen in `web/gallery_actions.py`, gemeinsamer Upload-Code in `web/uploads.py` (auch von der Generate-Seite genutzt). Jede Aktion ist ein POST, antwortet mit 303 zurück in denselben Ordner, die Meldung steht in Query-Parametern; Fehler rendern die Galerie mit Fehlerzeile und passendem Status.

**Tech Stack:** Python 3.13, FastAPI, Jinja2, htmx 2 (lokal), SQLite, Pillow, pytest, Playwright (nur Browsertest in der Sandbox).

**Spec:** `docs/superpowers/specs/2026-12-17-file-manager-design.md`

## Global Constraints

- Code, Kommentare, Bezeichner, Commit-Messages, README und Oberfläche auf Englisch; jeder neue Text in `i18n/en.json`, `de.json`, `tr.json` (gleiche Schlüssel, sonst schlägt `test_catalogs_have_same_keys` fehl).
- Keine neuen Abhängigkeiten (weder Python noch JavaScript); eigenes JavaScript nur in `web/static/files.js`.
- Nie überschreiben. Namen vergleichen ohne Groß-/Kleinschreibung (`str.casefold`).
- Versteckte Ordner (Anfang `_ . @ #`, `RESERVED_PREFIXES`) sind nie Quelle oder Ziel; `settings.folder_inbox` samt Unterordnern ist in der Galerie nur Ansicht.
- Upload-Regeln wie beim Referenz-Upload: `Content-Length` fehlt → 411, größer als `UPLOAD_MAX_MB` → 413, Inhalt PNG/JPEG/WebP (`imaging.image_extension`), alles oder nichts, bei Namensgleichheit `-2`, `-3` ….
- Jede Aktion ist ein POST (läuft durch die bestehende Same-Origin-Middleware).
- Keine kostenpflichtigen reAPI-Aufrufe, auch nicht in Tests.
- Neue Version `0.2.0` mit Abschnitt `## [0.2.0] - YYYY-MM-DD` in `CHANGELOG.md` (Task 6).
- Tests: `timeout 600 .venv/bin/pytest` muss am Ende jeder Task grün sein.

## Review Focus

1. Dateinamen mit Leerzeichen, Umlauten, `#`, `%`, `&` beim Verschieben, Umbenennen und in der Meldung nach der Weiterleitung → kommen unverändert an und werden korrekt angezeigt (Test in Task 5).
2. Ziel enthält denselben Namen in anderer Schreibweise (`f1_v1.PNG`) → übersprungen; reine Schreibweisen-Änderung beim Umbenennen klappt (Tests in Task 3).
3. Eine ausgewählte Datei ist zwischen Seitenaufruf und Absenden verschwunden (per SMB verschoben) → als „nicht gefunden“ gemeldet, die anderen werden verschoben (Test in Task 3).
4. Manipuliertes Formular mit Ziel `../Other`, `_meta`, `Inbox/x`, absolutem Pfad oder Namen mit `/` → nichts passiert, 400/404 (Tests in Task 2, 3 und 5).
5. Erzeugtes Bild zweimal über Projektgrenzen verschoben (A → B → A) → JSON folgt jedes Mal, die alte JSON passt nicht mehr fälschlich auf ein neues Bild am alten Pfad (Test in Task 3).

---

### Task 1: Gemeinsamer Upload- und Ohne-Überschreiben-Code

**Files:**
- Create: `src/visuail_atelier/fileops.py`
- Create: `src/visuail_atelier/web/uploads.py`
- Modify: `src/visuail_atelier/web/generate.py` (Referenz-Upload nutzt die neuen Module; `_upload_stem`, `_free_name`, `_move_without_overwrite`, `_stage_uploads`, `NAME_ATTEMPTS`, `UPLOAD_CHUNK` entfallen dort)
- Test: `tests/test_fileops.py` (neu), `tests/test_generate_web.py` (Race-Test patcht künftig `fileops.free_name`)

**Interfaces:**
- Produces (`fileops.py`): `NAME_ATTEMPTS = 100`; `free_name(folder: Path, stem: str, extension: str) -> Path`; `place_without_overwrite(temp: Path, folder: Path, stem: str, extension: str) -> Path` (reserviert den Namen per `open(target, "xb")`, dann `temp.replace(target)`; ruft `free_name` über den Modulnamen auf, damit Tests es ersetzen können).
- Produces (`web/uploads.py`): `UPLOAD_CHUNK = 1024 * 1024`; `upload_stem(filename: str, fallback: str) -> str`; `length_refusal(request: Request, limit: int) -> tuple[int, UserError] | None` (411 ohne Länge, 413 zu groß, sonst `None`); `async stage_uploads(request: Request, folder: Path, limit: int) -> list[tuple[Path, str, str]]` (Verhalten wie heute `_stage_uploads`).

- [ ] **Step 1: Tests schreiben**

```python
def test_free_name_skips_names_in_any_case(tmp_path):
    (tmp_path / "Sheet.PNG").write_bytes(b"x")
    assert free_name(tmp_path, "sheet", "png").name == "sheet-2.png"

def test_place_without_overwrite_takes_next_name_when_reserved_meanwhile(tmp_path, monkeypatch):
    (tmp_path / "a.png").write_bytes(b"old")
    temp = tmp_path / ".t.partial"; temp.write_bytes(b"new")
    real, calls = fileops.free_name, []

    def stale(folder, stem, extension):  # first answer is a name taken meanwhile
        calls.append(stem)
        return folder / "a.png" if len(calls) == 1 else real(folder, stem, extension)

    monkeypatch.setattr(fileops, "free_name", stale)
    assert place_without_overwrite(temp, tmp_path, "a", "png").name == "a-2.png"
    assert (tmp_path / "a.png").read_bytes() == b"old"

def test_upload_stem_falls_back_for_invalid_names():
    assert upload_stem("C:\\x\\F1 face.png", "image") == "F1 face"
    assert upload_stem("_secret.png", "image") == "image"
    assert upload_stem("CON.png", "reference") == "reference"
```

In `tests/test_generate_web.py::test_upload_never_overwrites_a_name_taken_meanwhile` `generate_module._free_name` durch `visuail_atelier.fileops.free_name` ersetzen.

- [ ] **Step 2: Tests laufen lassen** – `timeout 600 .venv/bin/pytest tests/test_fileops.py tests/test_generate_web.py -q` → FAIL (Modul `fileops` fehlt).
- [ ] **Step 3: Module anlegen, Code aus `generate.py` umziehen, `upload_references` darauf umstellen** (Fallback-Stem dort `"reference"`).
- [ ] **Step 4: Ganze Suite** – `timeout 600 .venv/bin/pytest` → alles grün, alle bisherigen Upload-Tests unverändert grün.
- [ ] **Step 5: Commit** – `git commit -m "Move upload and no-overwrite helpers into shared modules"`

---

### Task 2: Verwaltbare Ordner, Ordner anlegen, Zielliste

**Files:**
- Modify: `src/visuail_atelier/fileops.py`
- Test: `tests/test_fileops.py`

**Interfaces:**
- Consumes: `projects.resolve_inside`, `projects.validate_name`, `projects.RESERVED_PREFIXES`, `projects.NotFound`, `projects.InvalidName`, `errors.UserError`.
- Produces:
  - `managed_folder(settings: Settings, project: Path, rel: str) -> Path` – `rel` `""` ist die oberste Projektebene. `NotFound`, wenn der Ordner fehlt, außerhalb liegt, ein Teil mit `RESERVED_PREFIXES` beginnt, `rel` absolut ist oder `\` enthält. `UserError(..., "error.folder_readonly")`, wenn der erste Teil `settings.folder_inbox` ist (Vergleich `casefold`).
  - `create_folder(settings: Settings, project: Path, rel: str, name: str) -> str` – legt eine Ebene an, gibt den neuen relativen Pfad zurück. Ungültiger Name → `UserError(..., "folders.error.invalid_name")`; vorhanden (egal welche Schreibweise) → `UserError(..., "error.folder_exists", name=name)`.
  - `MAX_TARGET_FOLDERS = 500`; `target_folders(settings: Settings, project: Path) -> list[str]` – `""` zuerst, dann alle sichtbaren Ordner (beliebige Tiefe, je Ebene `casefold` sortiert, Tiefensuche), ohne `Inbox`-Zweig und versteckte, höchstens `MAX_TARGET_FOLDERS` Einträge.

- [ ] **Step 1: Tests schreiben**

```python
def test_managed_folder_allows_root_and_visible_folders(settings, project):
    assert managed_folder(settings, project, "") == project.resolve()
    assert managed_folder(settings, project, "References") == (project / "References").resolve()

@pytest.mark.parametrize("rel", ["../Other", "_meta", "References/_x", "/etc", "References\\a", "missing"])
def test_managed_folder_refuses_outside_hidden_and_missing(settings, project, rel):
    with pytest.raises(NotFound): managed_folder(settings, project, rel)

@pytest.mark.parametrize("rel", ["Inbox", "inbox", "Inbox/sub"])
def test_inbox_is_read_only(settings, project, rel):
    (project / "Inbox" / "sub").mkdir()
    with pytest.raises(UserError) as exc: managed_folder(settings, project, rel)
    assert exc.value.key == "error.folder_readonly"

def test_create_folder_one_level(settings, project):
    assert create_folder(settings, project, "References", "Faces") == "References/Faces"
    assert (project / "References" / "Faces").is_dir()

def test_create_folder_refuses_existing_in_any_case(settings, project):
    (project / "References" / "Faces").mkdir()
    with pytest.raises(UserError) as exc: create_folder(settings, project, "References", "faces")
    assert (exc.value.key, exc.value.params) == ("error.folder_exists", {"name": "faces"})

@pytest.mark.parametrize("name", ["_x", "a/b", "CON", " lead", ""])
def test_create_folder_refuses_invalid_names(settings, project, name): ...  # key "folders.error.invalid_name"

def test_target_folders_lists_root_first_without_inbox_and_hidden(settings, project):
    (project / "Images" / "Shots" / "S01").mkdir(parents=True)
    (project / "Inbox" / "x").mkdir()
    assert target_folders(settings, project) == ["", "Images", "Images/Shots", "Images/Shots/S01", "References"]
```

(`project` = Fixture mit `create_project(settings, "Film")`; `UserError` hat `.key` und `.params`.)

- [ ] **Step 2:** `timeout 600 .venv/bin/pytest tests/test_fileops.py -q` → FAIL (Funktionen fehlen).
- [ ] **Step 3: Funktionen in `fileops.py` umsetzen.**
- [ ] **Step 4:** `timeout 600 .venv/bin/pytest` → grün.
- [ ] **Step 5: Commit** – `git commit -m "Add managed folders, folder creation and target list"`

---

### Task 3: Verschieben und Umbenennen samt JSON und Datenbank

**Files:**
- Modify: `src/visuail_atelier/fileops.py`
- Modify: `src/visuail_atelier/inbox.py` (`_free_meta_path` wird öffentlich als `free_meta_path`, Aufrufer anpassen)
- Test: `tests/test_fileops.py`

**Interfaces:**
- Consumes: `managed_folder`, `place`-Muster aus Task 1, `inbox.free_meta_path(meta_dir: Path, stem: str, fallback: str) -> Path`, `meta.write_meta`, `db.Database.connect()`, `projects.project_dir`, `gallery.is_image_name`.
- Produces:
  - `@dataclass MoveReport: moved: list[str]; skipped: list[str]; missing: list[str]`
  - `move_images(settings, db, project_name: str, rel: str, names: list[str], target_project: str, target_rel: str) -> MoveReport`
  - `rename_image(settings, db, project_name: str, rel: str, name: str, new_stem: str) -> str` (neuer Dateiname)
- Regeln:
  - Quelle und Ziel über `managed_folder`; unbekanntes Zielprojekt → `NotFound`.
  - `names` leer → `UserError(..., "error.nothing_selected")`; Quelle == Ziel (gleicher aufgelöster Ordner) → `UserError(..., "error.same_folder")`.
  - Je Name: enthält `/` oder `\`, ist kein Bildname oder keine Datei im Quellordner → `missing`. Name im Ziel schon vorhanden (`casefold`) → `skipped`. Sonst Zielnamen per `open(..., "xb")` reservieren, `source.replace(target)` → `moved`.
  - Umbenennen: `validate_name(new_stem)` sonst `UserError(..., "error.file_name")`; Endung bleibt in ihrer Schreibweise; gleicher Name → unverändert zurück; anderer Eintrag mit gleichem Namen (`casefold`, die Datei selbst ausgenommen) → `UserError(..., "error.name_exists", name=<neuer Name>)`; Datei fehlt → `NotFound`. Reine Schreibweisen-Änderung über einen versteckten Zwischennamen (`.rename-<uuid>`), damit es auch auf SMB-Dateisystemen klappt.
  - Begleitdaten finden: zuerst `results` (Status `saved`, `saved_path == alter Pfad`, `jobs.project == project_name`) → Ergebnis-ID und `meta_path`; sonst `_meta/<Stem>.json`, wenn deren `saved_path == alter Pfad`.
  - Gleiches Projekt: JSON `saved_path` = neuer Pfad, Datei nach `free_meta_path(meta_dir, neuer Stem, alter Meta-Stem)` umbenennen (gleicher Stem → bleibt); Datenbank `saved_path`, `meta_path` nachführen.
  - Anderes Projekt: JSON-Kopie im Ziel-`_meta/` (Ordner anlegen falls fehlend) mit neuem `saved_path` und `moved_from = "<Quellprojekt>/<alter Pfad>"`; Quell-JSON verliert `saved_path` und bekommt `moved_to = "<Zielprojekt>/<neuer Pfad>"`; Datenbank `status = 'moved'`, `saved_path = NULL`.

- [ ] **Step 1: Tests schreiben** (Hilfsfunktion `saved_result(settings, db, project, rel)` legt Job, Ergebnis mit Status `saved` und `_meta/<stem>.json` an, wie `inbox.save_result` es hinterlässt)

```python
def test_move_plain_images_within_project(settings, db, project):
    report = move_images(settings, db, "Film", "References", ["a.png", "b.jpg"], "Film", "Images")
    assert (report.moved, report.skipped, report.missing) == (["a.png", "b.jpg"], [], [])

def test_move_skips_name_taken_in_any_case(...):   # Ziel hat "A.PNG" → skipped == ["a.png"], Quelle unverändert
def test_move_reports_vanished_and_bad_names(...):  # names ["gone.png", "../x.png", "notes.txt", "a.png"] → moved ["a.png"], missing die drei anderen
def test_move_refuses_same_folder_and_empty_selection(...)  # keys error.same_folder / error.nothing_selected
@pytest.mark.parametrize("target", ["../Other", "_meta", "Inbox", "/tmp"])
def test_move_refuses_bad_targets(settings, db, project, target): ...  # NotFound oder UserError, nichts bewegt
def test_move_to_unknown_project_is_not_found(...)

def test_move_saved_result_within_project_follows_json_and_db(settings, db, project):
    rid = saved_result(settings, db, project, "Images/F1_v1.png")
    move_images(settings, db, "Film", "Images", ["F1_v1.png"], "Film", "References")
    meta = json.loads((project / "_meta" / "F1_v1.json").read_text())
    assert meta["saved_path"] == "References/F1_v1.png"
    assert row(db, rid)["saved_path"] == "References/F1_v1.png"

def test_move_saved_result_to_other_project_copies_json(settings, db, project, other):
    rid = saved_result(settings, db, project, "Images/F1_v1.png")
    move_images(settings, db, "Film", "Images", ["F1_v1.png"], "Other", "Images")
    new = json.loads((other / "_meta" / "F1_v1.json").read_text())
    old = json.loads((project / "_meta" / "F1_v1.json").read_text())
    assert new["saved_path"] == "Images/F1_v1.png" and new["moved_from"] == "Film/Images/F1_v1.png"
    assert "saved_path" not in old and old["moved_to"] == "Other/Images/F1_v1.png"
    assert (row(db, rid)["status"], row(db, rid)["saved_path"]) == ("moved", None)

def test_json_follows_back_and_forth_and_old_json_does_not_match_new_file(settings, db, project, other):
    # A → B → A; danach neue Datei "Images/F1_v1.png" per Upload in A anlegen und umbenennen:
    # deren Umbenennung darf keine JSON anfassen.

def test_rename_keeps_extension_and_follows_json(...)        # "F1_v1.PNG" → rename "F1_final" → "F1_final.PNG", JSON "_meta/F1_final.json"
def test_rename_refuses_existing_name_in_any_case(...)       # key error.name_exists, params {"name": "b.png"}
def test_rename_only_case_works(...)                         # "f1.png" → "F1" → "F1.png", Inhalt gleich
@pytest.mark.parametrize("stem", ["_x", "a/b", "CON", ""])
def test_rename_refuses_invalid_names(...)                  # key error.file_name
```

- [ ] **Step 2:** `timeout 600 .venv/bin/pytest tests/test_fileops.py -q` → FAIL (Funktionen fehlen).
- [ ] **Step 3: `move_images`, `rename_image`, Begleitdaten-Logik umsetzen; `inbox._free_meta_path` → `free_meta_path`.**
- [ ] **Step 4:** `timeout 600 .venv/bin/pytest` → grün.
- [ ] **Step 5: Commit** – `git commit -m "Move and rename images with their meta file and history"`

---

### Task 4: Galerie-Seite mit Ordner anlegen und Hochladen

**Files:**
- Create: `src/visuail_atelier/web/gallery_actions.py` (Router), `src/visuail_atelier/web/static/files.js`
- Modify: `src/visuail_atelier/web/pages.py` (`gallery_page` → nutzt `gallery_response`), `src/visuail_atelier/web/templates/gallery.html`, `src/visuail_atelier/web/static/app.css`, `src/visuail_atelier/main.py` (Router einbinden), `i18n/en.json`, `de.json`, `tr.json`
- Test: `tests/test_gallery_actions.py` (neu)

**Interfaces:**
- Consumes: `fileops.managed_folder`, `create_folder`, `place_without_overwrite`; `web.uploads.length_refusal`, `stage_uploads`, `upload_stem`.
- Produces:
  - `pages.gallery_response(request, name: str, path: str, status_code: int = 200, error: UserError | None = None) -> HTMLResponse` – rendert `gallery.html` mit `view`, `crumbs`, `can_manage` (bool), `inbox_folder`, `notice` (aus Query-Parametern, siehe unten) und `error`.
  - `POST /projects/{name}/gallery/folder` (Form: `path`, `folder_name`) → 303 nach `/projects/{name}/gallery?path=<path>&done=folder&item=<neuer Ordner>`.
  - `POST /projects/{name}/gallery/upload?path=<rel>` (Multipart `files`) → 303 mit `done=upload&count=<n>`; Fallback-Stem `"image"`.
  - Fehler: `UserError` → Galerie mit Fehler; Status 409 für `error.folder_exists`/`error.name_exists`, 403 für `error.folder_readonly`, 411/413 aus `length_refusal`/Upload, sonst 400; `NotFound` → 404.
  - Query-Parameter der Galerie: `done` ∈ {`folder`, `upload`, `move`, `rename`}, `count: int`, `item: str`, `skipped: list[str]`, `missing: list[str]`, `to_project: str`, `to_path: str`.
- Oberfläche: in verwaltbaren Ordnern oben Formular „New folder“, Upload-Formular mit Dateiauswahl (`multiple`, `accept="image/png,image/jpeg,image/webp"`) und Ablagefläche `#drop-zone`; in `Inbox` stattdessen Hinweis mit Link zur Inbox-Seite. `files.js`: Ablegen füllt das Datei-Feld und sendet das Formular; ohne JavaScript funktioniert die Dateiauswahl.
- Neue i18n-Schlüssel: `files.new_folder`, `files.create_folder`, `files.upload`, `files.drop_hint`, `files.inbox_hint`, `files.done.folder`, `files.done.upload`, `error.folder_exists`, `error.folder_readonly`.

- [ ] **Step 1: Tests schreiben**

```python
def test_gallery_shows_actions_in_references_but_not_in_inbox(client_with_project):
    # GET ?path=References enthält 'action="/projects/Film/gallery/folder"' und 'id="drop-zone"'
    # GET ?path=Inbox enthält keines davon, aber den Link "/projects/Film/inbox"

def test_create_folder_redirects_with_notice(...)   # 303, Location enthält done=folder&item=Faces; Folgeseite zeigt Text aus files.done.folder
def test_create_existing_folder_is_409_with_message_in_german(...)  # Sprache de, Text aus de.json
def test_upload_into_subfolder(...)                 # zwei PNG nach References/Faces → Dateien da, count=2
def test_upload_into_inbox_is_403_and_keeps_nothing(...)
def test_upload_without_length_is_411_and_too_large_is_413(...)
def test_upload_not_image_keeps_nothing(...)        # alles-oder-nichts
def test_gallery_actions_refuse_foreign_origin(...) # Origin https://evil.example → 403, nichts angelegt
```

- [ ] **Step 2:** `timeout 600 .venv/bin/pytest tests/test_gallery_actions.py -q` → FAIL.
- [ ] **Step 3: Router, `gallery_response`, Template, `files.js`, CSS, Übersetzungen umsetzen; Router in `main.py` einbinden.**
- [ ] **Step 4:** `timeout 600 .venv/bin/pytest` → grün (inkl. `test_catalogs_have_same_keys`).
- [ ] **Step 5: Commit** – `git commit -m "Add folder creation and uploads to the gallery"`

---

### Task 5: Verschieben und Umbenennen in der Galerie

**Files:**
- Modify: `src/visuail_atelier/web/gallery_actions.py`, `templates/gallery.html`, Create: `templates/_target_options.html`, Modify: `static/files.js`, `static/app.css`, `i18n/*.json`
- Test: `tests/test_gallery_actions.py`, `tests/test_generate_web.py` (Status-Seite)

**Interfaces:**
- Consumes: `fileops.move_images`, `rename_image`, `target_folders`, `MoveReport`; `projects.list_projects`; `pages.gallery_response`.
- Produces:
  - `POST /projects/{name}/gallery/move` (Form: `path`, `names` mehrfach, `target_project`, `target_path`) → 303 mit `done=move&count=<moved>&skipped=…&missing=…&to_project=…&to_path=…` (Namenslisten höchstens 20 Einträge, Rest als Anzahl `more=<n>`).
  - `POST /projects/{name}/gallery/rename` (Form: `path`, `name`, `new_name`) → 303 mit `done=rename&item=<neuer Name>`.
  - `GET /gallery/targets?target_project=<name>` → `_target_options.html` (`<option>`-Liste aus `target_folders`, `""` als `files.top_level`); unbekanntes Projekt → 404.
- Oberfläche: Häkchen `<input type="checkbox" name="names" value="…" form="move-form">` je Bild, „Select all“ (`files.js`), Leiste unter dem Raster: Projekt-Auswahl (alle Projekte, aktuelles vorgewählt, `hx-get="/gallery/targets"`, `hx-target="#target-path"`), Ordner-Auswahl `#target-path`, Knopf. Je Bild `<details>` mit Umbenennen-Formular (Feld vorbelegt mit dem Stem). Nach `done=move` Link zum Zielordner.
- Neue i18n-Schlüssel: `files.select_all`, `files.move_to`, `files.move`, `files.top_level`, `files.rename`, `files.rename_button`, `files.done.move`, `files.done.skipped`, `files.done.missing`, `files.done.more`, `files.done.rename`, `files.open_target`, `error.nothing_selected`, `error.same_folder`, `error.name_exists`, `error.file_name`.

- [ ] **Step 1: Tests schreiben**

```python
def test_move_to_other_project_redirects_and_reports(...)   # 303; Folgeseite nennt 1 verschoben und Link /projects/Other/gallery?path=Images
def test_move_report_round_trips_odd_names(...)              # "F1 face #2 & 100%.png" übersprungen → Name erscheint unverändert (HTML-escaped) in der Meldung
def test_move_with_crafted_target_does_nothing(...)          # target_path "../Film" / "_meta" / "Inbox" → 404/403, Datei bleibt
def test_rename_redirects_and_shows_new_name(...)
def test_rename_conflict_is_409(...)
def test_targets_fragment_lists_folders_of_chosen_project(...)  # enthält <option value="Images/Shots">, nicht Inbox, nicht _meta
def test_job_status_page_hides_moved_results(web):           # Ergebnis gespeichert, dann in anderes Projekt verschoben → /jobs/<id>/status ohne Bild-Link
```

- [ ] **Step 2:** `timeout 600 .venv/bin/pytest tests/test_gallery_actions.py tests/test_generate_web.py -q` → FAIL.
- [ ] **Step 3: Routen, Fragment, Template-Teile, `files.js` („Select all“), CSS, Übersetzungen umsetzen.**
- [ ] **Step 4:** `timeout 600 .venv/bin/pytest` → grün.
- [ ] **Step 5: Commit** – `git commit -m "Move and rename images from the gallery"`

---

### Task 6: Browsertest, Doku, Version 0.2.0

**Files:**
- Modify: `README.md` (Abschnitt „Gallery and files“: Aktionen, Regeln, Inbox-Hinweis), `CHANGELOG.md` (`## [0.2.0] - <Datum>`, Added), `src/visuail_atelier/__init__.py` (`__version__ = "0.2.0"`), `tests/test_config.py` (Erwartung `0.2.0`)
- Scratch (nicht im Repo): Playwright-Skript gegen die Fake-reAPI-Instanz (`scratchpad/ui/serve.py`)

- [ ] **Step 1: Test anpassen** – `test_version_is_semver` erwartet `"0.2.0"` → `timeout 600 .venv/bin/pytest tests/test_config.py -q` → FAIL.
- [ ] **Step 2: Version, Changelog, README.**
- [ ] **Step 3:** `timeout 600 .venv/bin/pytest` → grün.
- [ ] **Step 4: Browsertest** (Chromium, Sprache Deutsch): Ordner anlegen; zwei Bilder per Ablegen (`DataTransfer`) hochladen; eines in ein zweites Projekt verschieben; Konfliktmeldung beim zweiten Verschieben; Umbenennen; in `Inbox` keine Aktionen. Erwartet: jede Meldung erscheint, Dateien liegen am erwarteten Ort, Screenshot der Galerie für den Nutzer.
- [ ] **Step 5: Docker-Smoke** – Image bauen, Container mit Testordnern starten, `/healthz` zeigt `"version":"0.2.0"`.
- [ ] **Step 6: Commit** – `git commit -m "Document file management, set version 0.2.0"`
