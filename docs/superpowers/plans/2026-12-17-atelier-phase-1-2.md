# Visu.AI.l Atelier – Bauabschnitte 1 und 2: Implementierungsplan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ein selbst gehostetes Web-Atelier, das in Abschnitt 1 Projekte, Galerie, Sprachumschaltung und den öffentlichen Übergabeordner `webtemp` bereitstellt und in Abschnitt 2 Bilder mit GPT Image 2.6 (Sunburst, Flare) samt Referenzen erzeugt, exakt zuschneidet, im Eingang benennt und speichert.

**Architecture:** Eine FastAPI-Anwendung mit serverseitig gerenderten Jinja2-Seiten (htmx ab Abschnitt 2), SQLite für Einstellungen, Verlauf und Protokoll, Dateien auf der NAS. Bildübergabe und Modelle sind austauschbare Module hinter festen Schnittstellen (`ImageHandover`, `ModelAdapter`). reAPI wird über REST angesprochen; Preis und Guthaben über den MCP-Endpunkt.

**Tech Stack:** Python 3.13, FastAPI, Uvicorn, Jinja2, pydantic-settings, httpx, Pillow, SQLite (stdlib `sqlite3`), htmx (lokal ausgeliefert), pytest. Docker (`python:3.13-slim`) mit docker-compose.

**Spec:** `docs/concept.md`

## Technikwahl (Begründung)

- **FastAPI statt Flask:** Das Atelier muss nebenher reAPI-Aufträge abfragen und den `webtemp`-Ordner aufräumen. FastAPI bringt dafür `lifespan` und asynchrone Hintergrundaufgaben mit, Flask bräuchte eigene Threads. Dazu kommen Pydantic für Konfiguration und Adapter-Daten und `TestClient` für Tests ohne laufenden Server.
- **Jinja2 + htmx statt Single-Page-App:** schlicht, kein Build-Schritt, kein Node im Container. htmx wird als Datei mitgeliefert (kein CDN), damit die Seite hinter Authelia ohne fremde Server läuft.
- **stdlib `sqlite3` statt ORM:** wenige Tabellen, ein Nutzer. Migrationen über `PRAGMA user_version`.
- **SQLite liegt in `DATA_DIR` (lokaler Docker-Volume auf dem N100), nicht auf der NAS:** SQLite über SMB/NFS hat unzuverlässige Sperren. Die Bilder und die JSON-Dateien in `_meta/` liegen auf der NAS und bleiben die dauerhafte Ablage; die Datenbank ist Verlauf und Index.
- **httpx** für REST und MCP (testbar mit `MockTransport`, kein echter Netzverkehr in Tests).

## Projektstruktur

```
visuail-atelier/
  pyproject.toml              Paket, Abhängigkeiten, pytest-Konfiguration
  Dockerfile
  docker-compose.yml
  .env.example                alle Variablen mit Beispielwerten, keine Schlüssel
  .gitignore / .dockerignore
  README.md
  src/visuail_atelier/
    __init__.py
    main.py                   create_app(), lifespan (Migration, Purge-Schleife, Job-Wiederaufnahme)
    config.py                 Settings aus .env
    clock.py                  Clock-Typ und utcnow() (in Tests austauschbar)
    db.py                     Database, Migrationen
    i18n.py                   Kataloge laden, übersetzen
    i18n/en.json de.json tr.json
    projects.py               Projekte, Unterordner, sichere Pfadauflösung
    gallery.py                Ordneransicht, Vorschaubilder
    handover/
      __init__.py             ImageHandover, Publication, create_handover()
      webtemp.py              WebtempHandover
    web/
      deps.py                 FastAPI-Abhängigkeiten (Settings, DB, Übersetzer)
      pages.py                Projekte, Galerie, Einstellungen, Sprache
      webtemp_routes.py       öffentliche Route /webtemp/… und Zugriffsprotokoll
      generate.py             (Abschnitt 2) Generieren, Preis, Status
      inbox.py                (Abschnitt 2) Eingang, Speichern, Verwerfen, Kosten
      templates/              base.html, projects.html, gallery.html, settings.html, generate.html, …
      static/                 app.css, manifest.webmanifest, icon-192.png, icon-512.png, htmx.min.js
    imaging.py                (2) fit_exact, save_png, shrink_to_limit
    models/
      __init__.py             (2) ModelAdapter, GenerationSpec, Registry
      sizes.py                (2) Tabelle Seitenverhältnis/Stufe aus Konzept §6
      gpt_image.py            (2) GPT-Image-2.6-Adapter
    reapi/
      client.py               (2) REST: submit, get_task, download
      mcp.py                  (2) MCP: estimate_cost, get_balance
    jobs.py                   (2) Auftragsablauf
    inbox.py                  (2) Namensvorschlag, Speichern, Verwerfen
    meta.py                   (2) JSON-Begleitdatei
  tests/
    conftest.py               tmp BASE_DIR/DATA_DIR, Settings, TestClient, feste Uhr
    test_config.py test_db.py test_i18n.py test_projects.py test_gallery.py
    test_webtemp_service.py test_webtemp_http.py
    test_imaging.py test_gpt_adapter.py test_reapi_client.py test_mcp.py
    test_jobs.py test_inbox.py test_generate_web.py
```

## Konfiguration (.env)

Pflicht, ohne Standardwert im Code: `BASE_DIR`, `DATA_DIR`, `PUBLIC_BASE_URL`. Ab Abschnitt 2 Pflicht beim Generieren: `REAPI_API_KEY`, `REAPI_BASE_URL`, `REAPI_MCP_URL`.

Mit Standardwert aus dem Konzept, per .env überschreibbar: `WEBTEMP_TTL_MINUTES=60`, `WEBTEMP_DIRNAME=_webtemp`, `WEBTEMP_DELETE_ON_COMPLETE=true`, `HANDOVER_BACKEND=webtemp`, `FOLDER_INBOX=Eingang`, `FOLDER_REFERENCES=Referenzen`, `FOLDER_IMAGES=Bilder`, `FOLDER_ORIGINAL=_original`, `FOLDER_META=_meta`, `DEFAULT_LANGUAGE=en`.

Nur für docker-compose (nicht in `Settings`): `HOST_BASE_DIR`, `HOST_DATA_DIR`, `APP_PUBLISH` (z. B. `127.0.0.1:8080`), `PUID`, `PGID`, `FORWARDED_ALLOW_IPS` (IP von NPMplus, damit die echte Client-IP im Protokoll landet).

## Datenmodell (SQLite)

Migration 1 (Abschnitt 1):

```sql
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);          -- JSON-Werte: ui.language, ui.current_project, …
CREATE TABLE webtemp_tokens (
  token TEXT PRIMARY KEY, job_id TEXT, file_count INTEGER NOT NULL,
  created_at TEXT NOT NULL, expires_at TEXT NOT NULL, deleted_at TEXT);
CREATE TABLE webtemp_access (
  id INTEGER PRIMARY KEY, ts TEXT NOT NULL, ip TEXT, token_prefix TEXT,
  filename TEXT, status INTEGER NOT NULL, user_agent TEXT);
```

Migration 2 (Abschnitt 2, Verlauf):

```sql
CREATE TABLE jobs (
  id TEXT PRIMARY KEY, client_token TEXT NOT NULL UNIQUE, project TEXT NOT NULL,
  family TEXT NOT NULL, model_id TEXT NOT NULL, channel TEXT NOT NULL,
  prompt TEXT NOT NULL, references_json TEXT NOT NULL, options_json TEXT NOT NULL,
  target_width INTEGER NOT NULL, target_height INTEGER NOT NULL, count INTEGER NOT NULL,
  status TEXT NOT NULL,            -- queued|publishing|submitting|processing|downloading|completed|failed|unknown
  estimated_credits INTEGER, credits INTEGER,
  error_code INTEGER, error_message TEXT, request_id TEXT,
  created_at TEXT NOT NULL, finished_at TEXT);
CREATE TABLE job_tasks (
  job_id TEXT NOT NULL REFERENCES jobs(id), reapi_task_id TEXT NOT NULL UNIQUE,
  payload_json TEXT NOT NULL, status TEXT NOT NULL, credits INTEGER,
  error_code INTEGER, error_message TEXT, request_id TEXT);
CREATE TABLE results (
  id TEXT PRIMARY KEY, job_id TEXT NOT NULL REFERENCES jobs(id), idx INTEGER NOT NULL,
  original_path TEXT NOT NULL, inbox_path TEXT, saved_path TEXT, meta_path TEXT NOT NULL,
  width INTEGER NOT NULL, height INTEGER NOT NULL,
  status TEXT NOT NULL,            -- inbox|saved|discarded
  created_at TEXT NOT NULL);
```

Migration 3 (Abschnitt 3, nicht in diesem Plan gebaut, hier festgelegt):

```sql
CREATE TABLE presets (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, is_default INTEGER NOT NULL DEFAULT 0,
  family TEXT NOT NULL, variant TEXT NOT NULL, channel TEXT NOT NULL,
  aspect TEXT NOT NULL, tier TEXT NOT NULL, options_json TEXT NOT NULL, count INTEGER NOT NULL,
  prompt_prefix TEXT NOT NULL DEFAULT '', prompt_suffix TEXT NOT NULL DEFAULT '',
  target_folder TEXT NOT NULL, name_pattern TEXT NOT NULL,
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE prompt_snippets (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, text TEXT NOT NULL);
```

„Zuletzt benutzte Einstellungen“ (Konzept §9) liegen als JSON unter `settings.key = 'ui.last_generation'`. Projekte haben keine Tabelle: Die Ordner in `BASE_DIR` sind die Quelle.

## Schnittstelle Bildübergabe

```python
@dataclass(frozen=True)
class Publication:
    handle: str                 # webtemp: Token; imgbb: Lösch-IDs; r2: Objekt-Präfix
    urls: tuple[str, ...]       # gleiche Reihenfolge wie die übergebenen Dateien
    expires_at: datetime

class ImageHandover(Protocol):
    name: str
    def publish(self, files: Sequence[Path], *, job_id: str | None = None,
                max_bytes: int | None = None) -> Publication: ...
    def release(self, handle: str) -> None: ...
    def purge_expired(self) -> int: ...

def create_handover(settings: Settings, db: Database, clock: Clock) -> ImageHandover
```

`create_handover` liefert für `webtemp` den `WebtempHandover`. Für `imgbb` und `r2` wirft es `HandoverNotAvailable("… is not implemented yet")`, die App startet dann nicht. Später kommt je Modul eine Datei in `handover/` dazu, sonst ändert sich nichts.

## Aufbau der Modell-Adapter

```python
@dataclass(frozen=True)
class SizeOption: aspect: str; tier: str; width: int; height: int

@dataclass(frozen=True)
class GenerationSpec:
    family: str; variant: str; channel: str; prompt: str
    reference_urls: tuple[str, ...]; target: SizeOption
    options: Mapping[str, Any]; count: int

class ModelAdapter(Protocol):
    family: str
    variants: tuple[str, ...]
    channels: tuple[str, ...]
    max_references: int
    max_reference_bytes: int
    def model_id(self, variant: str, channel: str) -> str: ...
    def default_options(self) -> dict[str, Any]: ...
    def build_payloads(self, spec: GenerationSpec) -> list[dict[str, Any]]: ...   # ein Eintrag = ein reAPI-Auftrag
```

GPT gibt einen Auftrag mit `n=count` zurück, Nano Banana (Abschnitt 4) `count` gleiche Aufträge. Den exakten Zuschnitt macht immer `imaging.fit_exact` auf der tatsächlich gelieferten Datei, unabhängig vom Modell. Registry: `get_adapter(family: str) -> ModelAdapter`.

## Global Constraints

- Mit dem Nutzer Deutsch; Code, Kommentare, Bezeichner, Commit-Messages, README und Oberfläche Englisch; Übersetzungen `en`, `de`, `tr`.
- Keine kostenpflichtigen reAPI-Aufträge (`submit_task`, `POST /images/generations`) ohne ausdrückliches „los“ des Nutzers. Tests nutzen nie das echte Netz.
- Domain, Pfade und Schlüssel nur aus der `.env`. Im Repository nur `.env.example`; `.env` steht in `.gitignore`.
- Token: mindestens 128 Bit Zufall, `secrets.token_urlsafe(32)`, pro Auftrag neu.
- `webtemp`-Lebensdauer Standard 60 Minuten.
- `/webtemp/` liefert nur genau die angefragte Datei per GET (HEAD erlaubt): kein Listing, ohne gültigen Token 404, keine Uploads, nur png/jpeg/webp.
- Jeder Abruf von `/webtemp/` wird protokolliert: Zeit, IP, Datei.
- Ausgabe immer PNG; unbearbeitetes Original in `_original/`.
- Kein automatisches Wiederholen von Aufträgen; der Generieren-Knopf wird nach dem Klick gesperrt.
- Oberfläche dunkel und ruhig, keine Animationen, keine Maus-Effekte.
- Status alle 2 Sekunden abfragen (reAPI: 1–2 s).

## Review Focus

1. **Neustart des Containers mit lebenden Tokens:** Abgelaufene Token-Ordner werden beim Start gelöscht, auch Ordner ohne Datenbankeintrag (verwaiste). Test in Task 6 (`test_purge_removes_orphan_dirs_older_than_ttl`) und Task 7 (`test_startup_purges_expired`).
2. **Pfadangriffe:** `..`, kodierte Schrägstriche, absolute Pfade und Symlinks in Projektnamen, Galeriepfaden und `webtemp`-Dateinamen enden in 404 bzw. 400. Tests in Task 4 und Task 7.
3. **Unter Windows/SMB ungültige Namen** (`CON`, `a:b`, Punkt oder Leerzeichen am Ende) werden beim Anlegen abgelehnt, damit der Ordner im Explorer und in DaVinci sichtbar bleibt. Test in Task 4.
4. **`BASE_DIR` nicht eingebunden oder nicht beschreibbar** (NAS nicht gemountet): Die App startet nicht und nennt den Pfad. Test in Task 1.
5. **Doppelter Klick, Neuladen oder abgebrochene Antwort beim Generieren:** Genau ein reAPI-Auftrag; bei unklarem Ausgang Status `unknown` ohne Wiederholung. Tests in Task 13.

---

# Abschnitt 1

### Task 1: Grundgerüst und Konfiguration

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `.env.example`, `src/visuail_atelier/__init__.py`, `src/visuail_atelier/config.py`, `src/visuail_atelier/clock.py`, `src/visuail_atelier/main.py`, `tests/conftest.py`, `tests/test_config.py`

**Interfaces:**
- Produces: `Settings` (Felder wie im Abschnitt „Konfiguration“, Pfade als `Path`, `public_base_url: str` ohne abschließenden `/`, `reapi_api_key: SecretStr | None`), `load_settings() -> Settings`, `Clock = Callable[[], datetime]` und `utcnow() -> datetime` (UTC, zeitzonenbewusst) in `clock.py`, `create_app(settings: Settings | None = None, clock: Clock = utcnow) -> FastAPI`, Route `GET /healthz -> {"status": "ok"}`. Fixtures in `conftest.py`: `settings` (tmp `BASE_DIR`/`DATA_DIR`), `clock` (`FakeClock` mit `advance(**timedelta_kwargs)`), `client` (`TestClient(create_app(settings, clock))`).

- [ ] **Step 1: Tests schreiben**

```python
def test_missing_base_dir_fails(monkeypatch): ...            # ValidationError nennt "BASE_DIR"
def test_base_dir_must_exist(tmp_path): ...                  # Fehlermeldung enthält den Pfad
def test_base_dir_must_be_writable(tmp_path): ...            # chmod 0o500 -> Fehler (skip als root)
def test_public_base_url_strips_trailing_slash(tmp_path): ...  # "https://a.example/" -> "https://a.example"
def test_defaults_from_concept(tmp_path): ...                # ttl == 60, folder_inbox == "Eingang", handover_backend == "webtemp"
def test_api_key_not_in_repr(tmp_path): ...                  # "secret123" not in repr(settings)
def test_healthz(client): ...                                # 200, {"status": "ok"}
```

- [ ] **Step 2:** `pytest tests/test_config.py -v` → FAIL (Modul fehlt)
- [ ] **Step 3:** `config.py` mit `pydantic-settings` (`env_file=".env"`), Validatoren für Existenz/Schreibrecht (`os.access(path, os.W_OK)`); `main.py` mit `create_app`; `pyproject.toml` (src-Layout, Abhängigkeiten aus Tech Stack, `[project.optional-dependencies] dev = ["pytest"]`); `.gitignore` enthält `.env`, `__pycache__/`, `.venv/`, `*.db`; `.env.example` mit allen Variablen und Platzhalter-Domain `atelier.example.com`.
- [ ] **Step 4:** `pip install -e .[dev] && pytest -v` → PASS
- [ ] **Step 5:** Commit `Add project skeleton and configuration`

### Task 2: Datenbank und Migrationen

**Files:**
- Create: `src/visuail_atelier/db.py`, `tests/test_db.py`
- Modify: `src/visuail_atelier/main.py` (Migration im `lifespan`)

**Interfaces:**
- Produces: `class Database(path: Path)` mit `connect() -> contextmanager[sqlite3.Connection]` (WAL, `foreign_keys=ON`, `row_factory=sqlite3.Row`, Commit am Ende), `migrate() -> int` (neue `user_version`), `get_setting(key, default=None) -> Any`, `set_setting(key, value) -> None` (JSON). `MIGRATIONS: list[str]`, Migration 1 wie im Datenmodell. Datei: `DATA_DIR/atelier.db`.

- [ ] **Step 1: Tests:** `test_migrate_creates_tables` (Tabellen `settings`, `webtemp_tokens`, `webtemp_access` vorhanden), `test_migrate_is_idempotent` (zweimal → `user_version == len(MIGRATIONS)`), `test_setting_roundtrip` (`{"a": 1}` zurück), `test_missing_setting_returns_default`.
- [ ] **Step 2:** FAIL prüfen
- [ ] **Step 3:** implementieren
- [ ] **Step 4:** `pytest -v` → PASS
- [ ] **Step 5:** Commit `Add SQLite database with migrations`

### Task 3: Sprachumschaltung, Grundlayout, Web-Manifest

**Files:**
- Create: `src/visuail_atelier/i18n.py`, `src/visuail_atelier/i18n/{en,de,tr}.json`, `src/visuail_atelier/web/deps.py`, `src/visuail_atelier/web/pages.py`, `src/visuail_atelier/web/templates/base.html`, `src/visuail_atelier/web/static/{app.css,manifest.webmanifest,icon-192.png,icon-512.png}`, `tests/test_i18n.py`

**Interfaces:**
- Produces: `SUPPORTED_LANGUAGES = ("en", "de", "tr")`, `class Translator(catalog_dir: Path)` mit `t(lang: str, key: str, **params) -> str` (Fallback: Sprache → `en` → Schlüssel). Jinja-Global `t(key, **params)` mit aktueller Sprache aus `settings`-Tabelle `ui.language` (sonst `DEFAULT_LANGUAGE`). Route `POST /language` (Formfeld `lang`) → speichert, Redirect 303 auf `Referer` (nur gleiche Herkunft) oder `/`.

- [ ] **Step 1: Tests:** `test_catalogs_have_same_keys` (Schlüsselmengen en == de == tr), `test_fallback_to_english` (Schlüssel nur in en), `test_unknown_key_returns_key`, `test_params_are_formatted` (`"{n} files"`), `test_language_switch_persists` (POST `de` → GET `/` enthält `<html lang="de">`, auch nach neuem `TestClient`), `test_invalid_language_rejected` (`xx` → 400), `test_manifest_served` (`/static/manifest.webmanifest` 200, `display: standalone`).
- [ ] **Step 2:** FAIL prüfen
- [ ] **Step 3:** implementieren. `app.css`: dunkle Farben, Systemschrift, `*{transition:none!important;animation:none!important}`. Icons einmalig mit Pillow erzeugen (dunkle Fläche, Schriftzug „A“), als PNG einchecken.
- [ ] **Step 4:** PASS
- [ ] **Step 5:** Commit `Add i18n with language switch and base layout`

### Task 4: Projekte und Ordner

**Files:**
- Create: `src/visuail_atelier/projects.py`, `src/visuail_atelier/web/templates/projects.html`, `tests/test_projects.py`
- Modify: `src/visuail_atelier/web/pages.py`, `src/visuail_atelier/i18n/*.json`

**Interfaces:**
- Produces: `class InvalidName(ValueError)`, `class NotFound(LookupError)`, `validate_name(name: str) -> str`, `list_projects(settings) -> list[str]` (Ordner in `BASE_DIR`, ohne `_`/`.` am Anfang, sortiert), `create_project(settings, name) -> Path` (legt `FOLDER_INBOX`, `FOLDER_REFERENCES`, `FOLDER_IMAGES`, `FOLDER_ORIGINAL`, `FOLDER_META` an; existiert → `FileExistsError`), `ensure_structure(settings, name) -> Path` (legt fehlende Standard-Unterordner in einem vorhandenen Ordner an, vorhandene Dateien bleiben unberührt), `create_subfolder(project_dir: Path, rel: str) -> Path` (jedes Segment validiert, z. B. `Shots/S01`), `resolve_inside(root: Path, rel: str) -> Path` (nach `resolve()` muss `is_relative_to(root.resolve())` gelten, sonst `NotFound`). Routen: `GET /` (Liste aller Projektordner + Formular „New project“), `POST /projects` (anlegen und wählen), `POST /projects/{name}/folders`, `POST /projects/{name}/select` (ruft `ensure_structure`, setzt `ui.current_project`). Projektauswahl zusätzlich als Liste in der Kopfzeile jeder Seite.

- [ ] **Step 1: Tests:** `test_create_project_creates_subfolders`, `test_duplicate_project_rejected`, `test_folder_created_outside_app_is_listed` (Ordner per `mkdir` in `BASE_DIR` → erscheint in `list_projects`), `test_select_existing_folder_adds_missing_subfolders` (nur `Bilder/` mit einer Datei vorhanden → nach Auswahl alle fünf Unterordner da, Datei unverändert), `test_select_unknown_project_404`, `test_current_project_persists` (nach Auswahl neuer `TestClient` → gleiches Projekt aktiv), `test_invalid_names_rejected` parametrisiert mit `["", "..", "_x", ".x", "a/b", "a\\b", "a:b", "CON", "lpt1", "name.", "name ", "x"*65, "a\x00b"]`, `test_valid_names` (`"Film 01"`, `"F1-K1"`), `test_list_excludes_underscore_dirs` (`_webtemp` fehlt), `test_subfolder_nested` (`Shots/S01` angelegt), `test_resolve_inside_rejects_escape` parametrisiert mit `["../x", "/etc/passwd", "a/../../x"]` und Symlink nach außen, `test_create_project_via_web` (POST → 303, Ordner existiert).
- [ ] **Step 2:** FAIL prüfen
- [ ] **Step 3:** implementieren; Name-Regel: 1–64 Zeichen, keine `<>:"/\|?*` und Steuerzeichen, kein Punkt/Leerzeichen am Ende, nicht `_`/`.` am Anfang, keine reservierten Windows-Namen (`CON PRN AUX NUL COM1–9 LPT1–9`, ohne Groß-/Kleinschreibung).
- [ ] **Step 4:** PASS
- [ ] **Step 5:** Commit `Add projects and folder management`

### Task 5: Galerie

**Files:**
- Create: `src/visuail_atelier/gallery.py`, `src/visuail_atelier/web/templates/gallery.html`, `tests/test_gallery.py`
- Modify: `src/visuail_atelier/web/pages.py`

**Interfaces:**
- Consumes: `resolve_inside`, `NotFound` (Task 4)
- Produces: `IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}`, `@dataclass ImageEntry(name: str, rel_path: str, size_bytes: int, mtime: float)`, `@dataclass FolderView(rel: str, subfolders: list[str], images: list[ImageEntry])`, `list_folder(project_dir: Path, rel: str) -> FolderView` (neueste zuerst, `_`-Ordner nicht als Unterordner), `thumbnail(data_dir: Path, file: Path, max_edge: int = 384) -> Path` (Cache `DATA_DIR/thumbs/<sha1(path|mtime_ns|size)>.webp`). Routen: `GET /projects/{name}/gallery?path=…`, `GET /files/{name}/{path:path}` (nur `IMAGE_EXTS`), `GET /thumbs/{name}/{path:path}`.

- [ ] **Step 1: Tests:** `test_lists_only_images` (`.txt` fehlt), `test_newest_first`, `test_subfolders_listed`, `test_thumbnail_max_edge` (2000×1000 → 384×192), `test_thumbnail_cached` (zweiter Aufruf ändert `mtime` des Cache nicht), `test_file_route_rejects_traversal` (`/files/P/..%2F..%2Fsecret.png` → 404), `test_file_route_rejects_non_image` (404), `test_gallery_page_renders` (200, Dateiname im HTML).
- [ ] **Step 2:** FAIL prüfen
- [ ] **Step 3:** implementieren (Pillow `thumbnail()` mit LANCZOS)
- [ ] **Step 4:** PASS
- [ ] **Step 5:** Commit `Add gallery with cached thumbnails`

### Task 6: Bildübergabe-Schnittstelle und webtemp-Dienst

**Files:**
- Create: `src/visuail_atelier/handover/__init__.py`, `src/visuail_atelier/handover/webtemp.py`, `tests/test_webtemp_service.py`

**Interfaces:**
- Consumes: `Database` (Task 2), `Settings`, `Clock` (Task 1)
- Produces: `Publication`, `ImageHandover`, `HandoverNotAvailable`, `create_handover(settings, db, clock) -> ImageHandover` wie oben. `class WebtempHandover` mit zusätzlich `resolve(token: str, filename: str) -> Path | None`. `TOKEN_RE = r"^[A-Za-z0-9_-]{43}$"`, `FILENAME_RE = r"^ref-\d{2}\.(png|jpg|webp)$"`. Dateien heißen im Token-Ordner `ref-01.png`, `ref-02.jpg` … (keine Projekt- oder Originalnamen nach außen). URL: `f"{public_base_url}/webtemp/{token}/{name}"`.

- [ ] **Step 1: Tests (vom Nutzer gefordert und Review Focus):**

```python
def test_token_has_at_least_128_bits(handover, png):      # len(token) >= 43, re.fullmatch(TOKEN_RE), 6 Bit/Zeichen -> >= 256 Bit
def test_tokens_unique_per_publish(handover, png):        # 2x publish -> verschiedene Tokens
def test_publish_copies_files_in_order(handover, png, jpg):  # urls[0] endet auf ref-01.png, urls[1] auf ref-02.jpg; Original unverändert
def test_publish_rejects_non_image_formats(handover, tmp_path):  # .txt, .gif, .svg, und .png mit Textinhalt -> ValueError; kein Token-Ordner bleibt übrig
def test_resolve_valid(handover, png):                    # Pfad zur Kopie
def test_resolve_wrong_token_or_name(handover, png):      # falscher Token, "ref-01.txt", "../x" -> None
def test_resolve_after_expiry_returns_none(handover, clock, png):  # Uhr +61 min -> None, auch wenn Ordner noch da
def test_purge_deletes_expired_keeps_live(handover, clock, png):   # zwei Tokens, einer abgelaufen -> genau einer gelöscht, Rückgabe 1
def test_purge_removes_orphan_dirs_older_than_ttl(handover, clock, settings):  # Ordner ohne DB-Eintrag, mtime alt -> gelöscht; junger verwaister bleibt
def test_release_deletes_immediately(handover, png):      # Ordner weg, resolve -> None
def test_create_handover_rejects_unbuilt_backends(settings): # imgbb, r2 -> HandoverNotAvailable
```

- [ ] **Step 2:** FAIL prüfen
- [ ] **Step 3:** implementieren; Format per `Image.open(path).format in {"PNG", "JPEG", "WEBP"}` prüfen (nicht nur Endung); `max_bytes` wird hier nur durchgereicht und in Task 9 umgesetzt.
- [ ] **Step 4:** PASS
- [ ] **Step 5:** Commit `Add handover interface and webtemp service`

### Task 7: Öffentliche webtemp-Route, Protokoll, Aufräum-Schleife, Einstellungsseite

**Files:**
- Create: `src/visuail_atelier/web/webtemp_routes.py`, `src/visuail_atelier/web/templates/settings.html`, `tests/test_webtemp_http.py`
- Modify: `src/visuail_atelier/main.py` (Router, Middleware, Purge beim Start und alle 60 s), `src/visuail_atelier/web/pages.py` (`GET /settings`, `POST /settings/webtemp-test`)

**Interfaces:**
- Consumes: `WebtempHandover.resolve`, `purge_expired`, `publish` (Task 6)
- Produces: `GET`/`HEAD /webtemp/{token}/{filename}`. Antwort 200 mit `Content-Type` nach Endung, `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`. Jeder andere Fall: 404 mit gleichem, leerem Text. Middleware schreibt für jeden Pfad mit Präfix `/webtemp` eine Zeile in `webtemp_access` (`ts`, `ip=request.client.host`, `token_prefix=token[:8]`, `filename`, `status`, `user_agent[:200]`) und loggt über `logging.getLogger("visuail_atelier.webtemp")`. Einstellungsseite: Konfiguration nur lesend (Schlüssel maskiert), Knopf „Create test link“ (Bild aus einem Projekt wählen → Link mit Ablaufzeit anzeigen; für „Erster Test“ in Konzept §8), die letzten 50 Abrufe.

- [ ] **Step 1: Tests (vom Nutzer gefordert und Review Focus):**

```python
def test_serves_published_file(client, published):        # 200, Bytes identisch, content-type image/png, cache-control no-store
def test_head_allowed(client, published):                 # HEAD -> 200, leerer Body
def test_no_directory_listing(client, published):         # /webtemp, /webtemp/, /webtemp/{token}, /webtemp/{token}/ -> 404
def test_unknown_token_404(client):
def test_expired_token_404(client, published, clock):     # Uhr +61 min -> 404
def test_traversal_404(client, published):                # /webtemp/{token}/..%2F..%2F.env, /webtemp/{token}/%2e%2e/x -> 404
def test_non_image_in_token_dir_404(client, published):   # notes.txt manuell in Token-Ordner gelegt -> 404
def test_no_uploads(client, published):                   # POST/PUT -> 405, kein neues File im Token-Ordner
def test_access_logged(client, published, db):            # Treffer und 404 erzeugen je eine Zeile mit ip, filename, status
def test_startup_purges_expired(settings, clock):         # abgelaufener Token vor Start -> nach TestClient-Start gelöscht
def test_settings_page_masks_key(client):                 # Schlüssel nicht im HTML
def test_webtemp_test_link(client, project_with_png):     # POST -> HTML enthält PUBLIC_BASE_URL/webtemp/
```

- [ ] **Step 2:** FAIL prüfen
- [ ] **Step 3:** implementieren; Purge-Schleife als `asyncio`-Task im `lifespan`, beim Beenden abgebrochen.
- [ ] **Step 4:** `pytest -v` → alle PASS
- [ ] **Step 5:** Commit `Add public webtemp route with access log and purge loop`

### Task 8: Docker, docker-compose, README

**Files:**
- Create: `Dockerfile`, `docker-compose.yml`, `.dockerignore`, `README.md` (ersetzt den bisherigen)
- Modify: `.env.example`

**Interfaces:**
- Produces: Image `visuail-atelier`, Port 8000 im Container, `HEALTHCHECK` auf `/healthz`, Start: `uvicorn visuail_atelier.main:create_app --factory --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips "$FORWARDED_ALLOW_IPS"`. Compose: `env_file: .env`, `user: "${PUID}:${PGID}"`, Volumes `${HOST_BASE_DIR}:/atelier/base` und `${HOST_DATA_DIR}:/atelier/data`, `ports: ["${APP_PUBLISH}:8000"]`, `restart: unless-stopped`.

- [ ] **Step 1:** Dockerfile (`python:3.13-slim`, `pip install --no-cache-dir .`, läuft ohne root), compose, `.dockerignore` (`.env`, `.git`, `tests`, `.venv`)
- [ ] **Step 2:** `docker compose config` → ohne Fehler
- [ ] **Step 3:** `docker build -t visuail-atelier .` → erfolgreich; Container mit temporären Ordnern starten, `curl -fsS localhost:8080/healthz` → `{"status":"ok"}`; Test-Link über die Einstellungsseite erzeugen und per `curl` abrufen → 200; ohne Token → 404.
- [ ] **Step 4:** README: lokal starten, Docker-Betrieb, `.env`-Variablen, NPMplus + Authelia-Regel (aus Konzept §8, Reihenfolge beachten), `FORWARDED_ALLOW_IPS`, Port nur an `127.0.0.1` oder das Proxy-Netz binden (sonst ist die Oberfläche ohne Authelia erreichbar), „First test“ aus Konzept §8.
- [ ] **Step 5:** Commit `Add Docker image, compose file and README`

**Prüfung durch den Nutzer nach Abschnitt 1:** Container auf dem N100 starten, Projekt anlegen, Bilder in `Referenzen/` legen und in der Galerie sehen, Sprache umschalten, auf der Einstellungsseite einen Test-Link erzeugen und Konzept §8 „Erster Test“ Schritte 1–3 und 5 durchgehen (Schritt 4 kostet Geld und kommt in Abschnitt 2).

---

# Abschnitt 2

### Task 9: Bildbearbeitung

**Files:**
- Create: `src/visuail_atelier/imaging.py`, `tests/test_imaging.py`
- Modify: `src/visuail_atelier/handover/webtemp.py` (`max_bytes` → `shrink_to_limit`)

**Interfaces:**
- Produces: `fit_exact(img: Image.Image, width: int, height: int) -> Image.Image` (Faktor `max(width/w, height/h)`; bei Faktor ≠ 1 LANCZOS-Skalierung so, dass beide Kanten ≥ Ziel; dann mittiger Zuschnitt mit Versatz `(W-width)//2`), `save_png(img, path: Path) -> None` (RGBA behalten wenn Alpha, sonst RGB; ICC-Profil übernehmen), `shrink_to_limit(src: Path, dst: Path, max_bytes: int) -> Path` (unter Limit: Kopie; sonst PNG mit `optimize=True`, danach schrittweise ×0,85 verkleinern bis unter Limit).

- [ ] **Step 1: Tests:** `test_crop_1920x1088_to_1080` (Streifenbild: oberste und unterste 4 Zeilen entfallen, Größe 1920×1080), `test_crop_1088x1920_to_1080_width`, `test_scale_4096x2304_to_1920x1080`, `test_square_to_16_9_center_crop`, `test_identity_when_exact`, `test_jpeg_saved_as_png_rgb`, `test_alpha_kept`, `test_shrink_to_limit_below_max`, `test_webtemp_publish_shrinks_large_file` (max_bytes klein → Kopie ≤ max_bytes, Original unverändert).
- [ ] **Step 2–4:** FAIL → implementieren → PASS
- [ ] **Step 5:** Commit `Add exact-size cropping and size limiting`

### Task 10: Größentabelle und GPT-Image-2.6-Adapter

**Files:**
- Create: `src/visuail_atelier/models/__init__.py`, `src/visuail_atelier/models/sizes.py`, `src/visuail_atelier/models/gpt_image.py`, `tests/test_gpt_adapter.py`

**Interfaces:**
- Produces: `SizeOption`, `SIZE_OPTIONS` (die 15 Zeilen aus Konzept §6, Stufennamen wie dort: `HD`, `Full HD`, `QHD`, `4K UHD`, `XGA`, `QXGA`, `1K`, `2K`), `aspects() -> list[str]`, `tiers(aspect: str) -> list[SizeOption]`, `find_size(aspect: str, tier: str) -> SizeOption`. `GenerationSpec`, `ModelAdapter`, `get_adapter(family: str) -> ModelAdapter`. `gpt_render_size(width: int, height: int) -> tuple[int, int]` (beide Kanten auf Vielfaches von 16 aufrunden; Regeln: Seitenverhältnis 1:3–3:1, Kante ≤ 3840, Pixel 655.360–8.294.400, sonst `ValueError`). `GptImageAdapter`: `family = "gpt-image-2.6"`, `variants = ("sunburst", "flare")`, `channels = ("standard", "adobe", "official")`, `max_references = 16`, `max_reference_bytes = 50 * 1024 * 1024`, Standard: `quality="max"`, `complexity="high"`, `output_format="png"`.

- [ ] **Step 1: Tests:**

```python
@pytest.mark.parametrize("w,h,rw,rh", [(1920,1080,1920,1088),(1080,1920,1088,1920),(1440,1080,1440,1088),
    (1080,1440,1088,1440),(2560,1080,2560,1088),(3840,2160,3840,2160),(1280,720,1280,720),(1024,1024,1024,1024)])
def test_render_size(w, h, rw, rh): ...
def test_every_size_option_is_renderable(): ...           # alle SIZE_OPTIONS ohne ValueError
def test_render_size_rules(): ...                          # (4000,2000), (512,512), (3840,1000) -> ValueError
def test_model_ids(): ...                                  # sunburst/standard -> "gpt-image-2.6-sunburst"; flare/official -> "gpt-image-2.6-flare-official"
def test_payload_without_references(): ...                 # kein "image_urls"; size "1920x1088"; n == count
def test_payload_with_references_keeps_order(): ...
def test_too_many_references(): ...                        # 17 -> ValueError
def test_payload_keys_match_schema(): ...                  # Schlüssel ⊆ Schema-Properties aus Konzept §7 (als Konstante im Test)
def test_prompt_length_limit(): ...                        # 32001 Zeichen -> ValueError
```

- [ ] **Step 2–4:** FAIL → implementieren → PASS
- [ ] **Step 5:** Commit `Add size table and GPT Image 2.6 adapter`

### Task 11: reAPI-REST-Client

**Files:**
- Create: `src/visuail_atelier/reapi/__init__.py`, `src/visuail_atelier/reapi/client.py`, `tests/test_reapi_client.py`

**Interfaces:**
- Produces: `class ReapiError(Exception)` mit `http_status: int`, `code: int | None`, `message: str`, `request_id: str | None`, `retry_after: float | None`. `class SubmitOutcomeUnknown(Exception)` (Anfrage gesendet, Antwort verloren). `@dataclass TaskState(status: str, image_urls: list[str], credits: int | None, error: ReapiError | None)`. `class ReapiClient(base_url: str, api_key: SecretStr, transport: httpx.BaseTransport | None = None)` mit `submit_image(payload: dict) -> str`, `get_task(task_id: str) -> TaskState`, `download(url: str, dest: Path) -> Path`. Fehlerformat laut Doku: `{"error": {"code", "message", "request_id"}}`.

- [ ] **Step 1: Tests (alle mit `httpx.MockTransport`):** `test_submit_returns_task_id`, `test_submit_sends_bearer`, `test_submit_400_parsed` (code 20003, request_id), `test_submit_402_insufficient` (30001), `test_submit_429_not_retried` (genau 1 Anfrage, `retry_after` gesetzt), `test_submit_timeout_is_unknown` (`httpx.ReadTimeout` → `SubmitOutcomeUnknown`), `test_submit_connect_error_is_reapi_error` (Verbindung nie aufgebaut → normaler Fehler, sicher nicht gesendet), `test_get_task_completed`, `test_get_task_failed_has_error`, `test_get_task_429_waits_and_retries` (lesend, max. 3 Versuche), `test_download_streams_to_file`.
- [ ] **Step 2–4:** FAIL → implementieren → PASS
- [ ] **Step 5:** Commit `Add reAPI REST client`

### Task 12: MCP-Client für Preis und Guthaben

**Files:**
- Create: `src/visuail_atelier/reapi/mcp.py`, `tests/test_mcp.py`

**Interfaces:**
- Produces: `class McpError(Exception)`, `class ReapiMcp(url: str, api_key: SecretStr, transport: httpx.BaseTransport | None = None)` mit `estimate_cost(model: str, input: dict) -> int | None` und `get_balance() -> int`. Anfrage: `POST url`, JSON-RPC 2.0 `tools/call`, Header `Accept: application/json, text/event-stream`. Antwort als JSON oder SSE (`data:`-Zeile mit passender `id`); Ergebnis aus `result.structuredContent` oder JSON in `result.content[0].text`. Verlangt der Server ein `initialize`, einmal `initialize` senden und wiederholen.

- [ ] **Step 1: Tests:** `test_estimate_json_response` (credits 10), `test_estimate_sse_response`, `test_estimate_null_credits` (→ None), `test_balance`, `test_jsonrpc_error_raises`, `test_initialize_then_retry`, `test_single_message_per_request` (kein Batch-Array).
- [ ] **Step 2–4:** FAIL → implementieren → PASS
- [ ] **Step 5:** Kostenloser Live-Test nur mit Schlüssel des Nutzers: `python -m visuail_atelier.reapi.mcp` gibt Guthaben und Schätzung für `gpt-image-2.6-sunburst` 1920x1088 aus. Ergebnis (JSON oder SSE, `initialize` nötig) im Konzept §16 als erledigt eintragen.
- [ ] **Step 6:** Commit `Add MCP client for price estimate and balance`

### Task 13: Aufträge (Verlauf und Ablauf)

**Files:**
- Create: `src/visuail_atelier/jobs.py`, `src/visuail_atelier/meta.py`, `tests/test_jobs.py`
- Modify: `src/visuail_atelier/db.py` (Migration 2), `src/visuail_atelier/main.py` (Wiederaufnahme beim Start)

**Interfaces:**
- Consumes: `ImageHandover` (6), `fit_exact`, `save_png`, `shrink_to_limit` (9), `get_adapter`, `GenerationSpec` (10), `ReapiClient`, `SubmitOutcomeUnknown`, `ReapiError` (11)
- Produces: `@dataclass JobRequest(project: str, family: str, variant: str, channel: str, prompt: str, references: list[str] (projektrelativ), aspect: str, tier: str, options: dict, count: int, estimated_credits: int | None)`. `class JobService(settings, db, handover, client, clock, poll_interval: float = 2.0)` mit `create_job(req: JobRequest, client_token: str) -> str` (gleicher `client_token` → bestehende Job-ID, kein zweiter Auftrag), `run_job(job_id: str) -> None` (Ablauf queued → publishing → submitting → processing → downloading → completed/failed/unknown), `resume_pending() -> None` (beim Start: `processing` mit Task-ID weiter abfragen; `submitting` ohne Task-ID → `unknown`), `get_job(job_id) -> dict`. `write_meta(path: Path, data: dict) -> None`. Dateinamen: Original `_original/<job8>_<idx>.<ext>`, Eingang `Eingang/<job8>_<idx>.png`, Meta `_meta/<job8>_<idx>.json` mit Modell-ID, Kanal, Prompt, Optionen, Referenzen (Projektpfade), Ziel- und Erzeugungsgröße, geschätzte und tatsächliche Credits, Task-ID, Zeitpunkte.

- [ ] **Step 1: Tests (mit `FakeClient`, `FakeHandover`, Uhr):**

```python
def test_happy_path_creates_inbox_original_meta(...)   # Eingang 1920x1080 PNG, _original 1920x1088, Meta mit credits und task_id
def test_same_client_token_submits_once(...)            # 2x create_job + run_job -> FakeClient.submits == 1
def test_failed_task_records_error(...)                 # status failed, error_code, request_id, keine Eingangsdatei
def test_unknown_submit_outcome_not_retried(...)        # SubmitOutcomeUnknown -> status unknown, submits == 1
def test_resume_polls_without_resubmit(...)             # processing + task id -> resume_pending -> completed, submits == 0
def test_submitting_without_task_id_becomes_unknown(...)
def test_n2_creates_two_results(...)
def test_references_published_and_released(...)         # publish mit max_bytes 50 MiB; release nach Abschluss wenn WEBTEMP_DELETE_ON_COMPLETE
def test_no_auto_retry_on_429(...)                      # ReapiError 429 beim Submit -> failed, submits == 1
```

- [ ] **Step 2–4:** FAIL → implementieren (Ablauf in eigenem Thread per `asyncio.to_thread`) → PASS
- [ ] **Step 5:** Commit `Add job service with history and safe submission`

### Task 14: Eingang – Namensvorschlag, Speichern, Verwerfen

**Files:**
- Create: `src/visuail_atelier/inbox.py`, `tests/test_inbox.py`

**Interfaces:**
- Consumes: `results`-Tabelle (13), `resolve_inside` (4)
- Produces: `DEFAULT_NAME_PATTERN = "{id}_v{n}"`, `validate_asset_id(asset_id: str) -> str` (z. B. `F1`, `F1-K1`, `R2-A`, `G2`, `S01`; Buchstaben, Ziffern, `-`, `_`), `suggest_name(target_dir: Path, asset_id: str, pattern: str = DEFAULT_NAME_PATTERN) -> str` (nächste freie Version; `_APPROVED`-Dateien zählen mit), `save_result(settings, db, result_id: str, target_rel: str, filename: str) -> Path` (verschiebt PNG aus dem Eingang, benennt Meta-JSON mit; existiert Ziel → `FileExistsError`, nie überschreiben), `discard_result(settings, db, result_id: str) -> None` (Eingangsdatei löschen, `_original` und Meta bleiben, Status `discarded`).

- [ ] **Step 1: Tests:** `test_suggest_v1_when_empty` (`F1-K1_v1.png`), `test_suggest_skips_existing_and_approved` (`v1`, `v2_APPROVED` vorhanden → `v3`), `test_save_moves_png_and_meta`, `test_save_refuses_overwrite`, `test_save_rejects_traversal_target`, `test_discard_keeps_original_and_meta`, `test_invalid_asset_ids` (`""`, `"a/b"`, `"x:y"`).
- [ ] **Step 2–4:** FAIL → implementieren → PASS
- [ ] **Step 5:** Commit `Add inbox naming, saving and discarding`

### Task 15: Oberfläche Generieren, Eingang, Preis, Guthaben, Kosten

**Files:**
- Create: `src/visuail_atelier/web/generate.py`, `src/visuail_atelier/web/inbox.py`, Templates `generate.html`, `job_status.html`, `inbox.html`, `costs.html`, `src/visuail_atelier/web/static/htmx.min.js`, `tests/test_generate_web.py`
- Modify: `base.html` (Guthaben in der Kopfzeile), `i18n/*.json`, `main.py`

**Interfaces:**
- Consumes: `JobService` (13), `ReapiMcp` (12), `GptImageAdapter`, `SIZE_OPTIONS` (10), `save_result`, `discard_result`, `suggest_name` (14), Galerie (5)
- Produces: `GET /projects/{name}/generate` (Formular mit verstecktem `client_token = uuid4()`), `GET /sizes?aspect=…` (htmx: Stufen), `POST /projects/{name}/estimate` (htmx: Preis = MCP-Schätzung; bei Fehler Text „Price unknown“), `POST /projects/{name}/generate` (→ Job anlegen und starten, Redirect auf Status), `GET /jobs/{id}/status` (htmx-Abfrage alle 2 s bis Endstatus; zeigt Fehlercode, Meldung, `request_id`), `POST /projects/{name}/references` (Upload mehrerer Dateien nach `Referenzen/`, nur png/jpeg/webp, kein Überschreiben: Suffix `-2`, `-3`), `GET /projects/{name}/inbox`, `POST /results/{id}/save`, `POST /results/{id}/discard`, `GET /projects/{name}/costs` (Summe Credits je Modell/Kanal/Monat), Guthaben in der Kopfzeile (60 s zwischengespeichert, bei Fehler „—“). Generieren-Knopf mit `hx-disabled-elt="this"`; „zuletzt benutzt“ in `ui.last_generation`.

- [ ] **Step 1: Tests (FakeJobService, FakeMcp):** `test_generate_twice_same_token_one_job`, `test_estimate_shows_price`, `test_estimate_failure_shows_unknown`, `test_upload_saves_into_references`, `test_upload_rejects_non_image`, `test_upload_does_not_overwrite`, `test_status_shows_error_with_request_id`, `test_save_form_prefills_suggestion`, `test_costs_sum_per_model`, `test_balance_failure_shows_dash`, `test_ui_strings_translated` (Seite in `de` enthält deutsche Beschriftung des Knopfs).
- [ ] **Step 2–4:** FAIL → implementieren → PASS
- [ ] **Step 5:** README ergänzen (Generieren, Eingang, Kosten); Commit `Add generation, inbox and cost pages`

**Prüfung durch den Nutzer nach Abschnitt 2:** Preis und Guthaben erscheinen (kostenlos). Danach – nur nach „los“ – ein Auftrag `gpt-image-2.6-sunburst`, Full HD 16:9, eine Referenz aus `Referenzen/` (0,01 $): Ergebnis 1920×1080 im Eingang, 1920×1088 in `_original/`, Meta-JSON mit `credits`, `webtemp`-Abruf durch reAPI im Protokoll sichtbar (deckt Konzept §8 Schritt 4 ab). Speichern als `F1_v1.png` in `Bilder/`.
