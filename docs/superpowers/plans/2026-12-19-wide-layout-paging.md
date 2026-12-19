# Breite Seiten, Seiten blättern, Sortierung – Umsetzungsplan (0.12.1)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Ziel:** Generieren, Galerie und Einstellungen nutzen breite Bildschirme. Bibliothek und Galerie blättern auf dem Server mit 25/50/100 Bildern pro Seite, die Bibliothek bekommt eine Sortierung.

**Architektur:** Neues Modul `paging.py` rechnet Seiten. Die Bibliothek bekommt die Route `GET /projects/{name}/library`, die `aside.library` für Ansicht, Ordner, Filter, Sortierung und Seite ausgibt. `generate.js` lädt sie mit `fetch` und tauscht sie mit `htmx.swap`. Die Galerie filtert und blättert über Parameter derselben Seite. Der Filter tauscht `#gallery-results` per htmx aus.

**Technik:** FastAPI, Jinja2, htmx 2.0.11, Vanilla-JS, pytest, Playwright (nur zur Prüfung im Browser).

**Spec:** `docs/superpowers/specs/2026-12-19-wide-layout-paging-design.md`

## Globale Vorgaben

- Version **0.12.1** (`src/visuai_atelier/__init__.py`).
- Regeln aus `CLAUDE.md` §1–3: Code, Kommentare, Commits, README, CHANGELOG auf Englisch; Kommentare nur, wenn der Code eine Frage offenlässt.
- Texte der Oberfläche über `t()` in `en.json`, `de.json`, `tr.json` mit denselben Schlüsseln.
- Farben, Radien, Dauer nur als Variablen aus dem Token-Block von `app.css`.
- Seitengrößen `25, 50, 100`, Standard `50`. Einstellung `ui.page_size` gilt für Bibliothek und Galerie.
- Sortierungen wie `gallery.SORTS`: `newest`, `oldest`, `name`, `name_desc`. Bibliothek speichert `ui.library_sort`.
- „Zuletzt“: 60 neueste Bilder (`RECENT_LIMIT`), immer nach Datum, Chip „Sortieren“ ausgeblendet.
- Vor jedem Push: `timeout 600 .venv/bin/pytest`.

## Review Focus

1. Schnelles Tippen im Filter: Antworten kommen in anderer Reihenfolge zurück. Erwartet: Die letzte Eingabe gewinnt. → Task 3 (Zähler `librarySeq`), Galerie über `hx-sync="this:replace"` in Task 4; im Browser geprüft in Task 6.
2. Seite hinter dem Ende (`page=99`, nach Filter oder Löschen). Erwartet: die letzte Seite. → Tests in Task 1 und Task 2.
3. Unsinnige Parameter (`page=abc`, `size=7`, `sort=x`, `view=x`, unbekannter Ordner). Erwartet: Standardwerte, kein Fehler 500. → Test in Task 2, Task 4.
4. Gewählte Referenz liegt auf einer anderen Seite. Erwartet: Sie bleibt in der Zeile, Nummer und Häkchen stimmen nach jedem Seitenwechsel. → `refresh(false)` nach dem Tausch (Task 3), Browser in Task 6.
5. Galerie: Nach dem Filtern ist die Auswahl leer, „Alle auswählen“ funktioniert weiter. → Delegation in Task 4, Browser in Task 6.

---

### Task 1: Seitenrechnung `paging.py`

**Dateien:**
- Neu: `src/visuai_atelier/paging.py`, `src/visuai_atelier/web/templates/_pager.html`
- Ändern: `src/visuai_atelier/i18n/en.json`, `de.json`, `tr.json`
- Test: `tests/test_paging.py`

**Schnittstellen (Produziert):**
- `PAGE_SIZES = (25, 50, 100)`, `DEFAULT_PAGE_SIZE = 50`
- `page_size(value: object) -> int`: `25`, `"25"` → 25; alles außerhalb von `PAGE_SIZES` → 50.
- `@dataclass(frozen=True) class Page: number: int; size: int; total: int` mit Eigenschaften `pages` (mindestens 1), `start` (Index ab 0), `end` (exklusiv), `first` (1-basiert, 0 bei `total == 0`), `last`.
- `page_of(total: int, number: object, size: int) -> Page`: `number` keine Ziffernfolge oder < 1 → 1; > `pages` → `pages`.
- `page_numbers(page: Page) -> list[int | None]`: 1, letzte Seite, aktuelle ±1; `None` für eine Lücke; eine Lücke von genau einer Zahl wird mit der Zahl gefüllt.
- Makro `pager(page, url=None)` in `_pager.html`, eingebunden mit `{% from "_pager.html" import pager with context %}`. Mit `url`: Links `href="{{ url }}{{ n }}"`. Ohne: `<button type="button" data-page="n">`. Aktuelle Seite `aria-current="page"`. Vorher/Weiter mit `aria-label` aus `paging.previous`/`paging.next`, auf der ersten/letzten Seite `disabled` bzw. ohne `href`. Links davon `<span class="pager-range mono">` mit `paging.range`. Bei einer Seite nur die Spanne. `<nav class="pager" aria-label="{{ t('paging.label') }}">`.
- i18n: `paging.label` (Pages / Seiten / Sayfalar), `paging.size` (Per page / Pro Seite / Sayfa başına), `paging.range` („{start}–{end} of {total}“ / „{start}–{end} von {total}“ / „{total} içinden {start}–{end}“), `paging.previous` (Previous page / Vorherige Seite / Önceki sayfa), `paging.next` (Next page / Nächste Seite / Sonraki sayfa).

- [ ] **Schritt 1: Tests schreiben**

```python
def test_page_size_accepts_only_the_offered_sizes():
    assert [page_size(v) for v in (25, "25", "100", "7", None, "x")] == [25, 25, 100, 50, 50, 50]

def test_page_of_slices_and_clamps():
    page = page_of(120, "3", 50)
    assert (page.number, page.pages, page.start, page.end, page.first, page.last) == (3, 3, 100, 120, 101, 120)
    assert page_of(120, "99", 50).number == 3
    assert page_of(10, "abc", 25).number == 1 and page_of(10, "0", 25).number == 1
    empty = page_of(0, "1", 50)
    assert (empty.pages, empty.first, empty.last) == (1, 0, 0)

@pytest.mark.parametrize("current, pages, expected", [
    (1, 3, [1, 2, 3]), (5, 9, [1, None, 4, 5, 6, None, 9]), (1, 9, [1, 2, None, 9]),
    (4, 7, [1, 2, 3, 4, 5, 6, 7]), (9, 9, [1, None, 8, 9])])
def test_page_numbers(current, pages, expected):
    assert page_numbers(page_of(pages * 10, current, 10)) == expected
```

- [ ] **Schritt 2:** `.venv/bin/pytest tests/test_paging.py` → FAIL (Modul fehlt).
- [ ] **Schritt 3:** `paging.py`, `_pager.html`, i18n-Schlüssel anlegen.
- [ ] **Schritt 4:** `.venv/bin/pytest tests/test_paging.py tests/test_i18n.py` → PASS.
- [ ] **Schritt 5:** Commit „Add page arithmetic and the pager macro“.

### Task 2: Bibliothek auf dem Server

**Dateien:**
- Ändern: `src/visuai_atelier/gallery.py`, `src/visuai_atelier/library.py`, `src/visuai_atelier/web/generate.py`, `src/visuai_atelier/web/templates/_library.html`
- Test: `tests/test_library.py`, `tests/test_generate_web.py`, `tests/test_details_web.py`

**Schnittstellen:**
- Konsumiert: Task 1 (`page_of`, `page_size`, `PAGE_SIZES`, `pager`).
- Produziert:
  - `gallery.sorted_images[T: Sortable](images: Iterable[T], sort: str) -> list[T]` (bisher `_sorted_images`), `Sortable` als `Protocol` mit `name: str`, `mtime: float`.
  - `library.reference_library(settings, project, sort: str = SORTS[0])`: References-Gruppe vor Images-Gruppe, je Gruppe nach `sorted_images`.
  - `library.filter_library(images, folder: str, query: str) -> list[LibraryImage]`: `folder` exakt (leer = alle); `query` ohne Groß-/Kleinschreibung in `f"{name} {folder}"`.
  - `web.generate.library_context(request, name: str, project: Path, view: str, folder: str, query: str, number: object) -> dict` liest `ui.library_sort` und `ui.page_size`. Schlüssel: `library_view` (`refs`/`recent`, Unbekanntes → `refs`), `library_images` (Ausschnitt der Seite), `library_counts` (`{"refs": n, "recent": m}`, ungefiltert), `library_folders` (aus `refs`, ungefiltert), `library_folder` (unbekannt → `""`), `library_query`, `library_sort`, `sorts`, `library_page` (`Page`), `page_sizes`.
  - Route `GET /projects/{name}/library` mit `view`, `folder`, `q`, `sort`, `page`, `size`. Gültiges `sort` → `ui.library_sort`; gültiges `size` → `ui.page_size` (als int). Antwort: nur `_library.html`, `selected_references=[]`.
  - `_library.html`: `<aside class="library card" … data-url="/projects/{name}/library" data-page="{n}">`; Radios `library-view`, `library-folder`, `library-sort`, `library-size` jeweils mit `data-label` und `checked` nach Kontext; Chip Sortieren mit `hidden` bei `recent`; Suchfeld `id="library-search" name="q" value=…`; ein `<div class="library-grid">`; `library-empty`, wenn die Ansicht keine Bilder hat; `library-none` sichtbar, wenn der Filter nichts übrig lässt; danach `pager(library_page)`.
  - `generate_page` nutzt `library_context` mit `view="refs"`, `folder=""`, `query=""`, `number=1`.

- [ ] **Schritt 1: Tests schreiben** (Hilfsfunktion `library_part(web, **params)` holt die Route)

```python
# tests/test_library.py
def test_reference_library_sorts_within_each_group(settings): ...
    # References/b.png (300), References/a.png (100), Images/c.png (200), sort="name"
    # → ["References/a.png", "References/b.png", "Images/c.png"]
def test_filter_library_by_folder_and_text():
    # folder "References" exakt; query "SHOTS" findet Images/Shots/frame.png über den Ordner

# tests/test_generate_web.py
def test_library_route_returns_only_the_library(web):
    text = web.client.get("/projects/Film/library").text
    assert text.lstrip().startswith('<aside class="library') and 'data-path="References/sheet.png"' in text
def test_library_pages_with_the_chosen_size(web):
    # 30 Bilder in References (+ sheet.png = 31): size=25 → 25 Kacheln, page=2 → 6, "26–31 of 31"
    # ui.page_size == 25; ohne size wieder 25 Kacheln; page=99 → Seite 2
def test_library_sorts_and_keeps_the_sort(web):
    # sort=name → Reihenfolge nach Name; ui.library_sort == "name"; ohne sort bleibt name
def test_library_recent_ignores_the_sort(web):
    # view=recent&sort=name → neueste zuerst; Chip data-chip="library-sort" trägt hidden
def test_library_filter_folder_and_no_match(web):
    # q=FRAME findet frame.png; folder=Images/Shots → nur frame.png; folder=Nope → Radio "" checked
    # q=zzz → '<p class="library-none">' ohne hidden
def test_library_ignores_nonsense_parameters(web):
    # view=x&page=abc&size=7&sort=x → 200, Ansicht refs, Seite 1, 50 pro Seite
```

- [ ] **Schritt 2:** Tests laufen lassen → FAIL.
- [ ] **Schritt 3:** Implementieren wie oben. `test_library_tabs_and_tiles` und die zwei Tests in `test_details_web.py`, die `data-library="recent"` lesen, auf die Route mit `view=recent` umstellen.
- [ ] **Schritt 4:** `.venv/bin/pytest tests/test_library.py tests/test_generate_web.py tests/test_details_web.py tests/test_gallery_tree_web.py` → PASS.
- [ ] **Schritt 5:** Commit „Page, sort and filter the library on the server“.

### Task 3: `generate.js` lädt die Bibliothek

**Dateien:** Ändern `src/visuai_atelier/web/static/generate.js`

**Schnittstellen:**
- Konsumiert: Route und Markup aus Task 2 (`data-url`, `data-page`, Radios, `#library-search`, `[data-page]`).
- Produziert: `loadLibrary(page: number) -> Promise`, `reloadLibrary()` (lädt die aktuelle Seite).

- [ ] **Schritt 1:** `applyFilter`, `libraryState`, `restoreLibrary` entfernen. `loadLibrary` baut `view`, `folder`, `q`, `sort`, `size`, `page` aus den Feldern der Bibliothek, holt `data-url` per `fetch` (`credentials: "same-origin"`), verwirft die Antwort, wenn inzwischen eine neuere Anfrage läuft (`librarySeq`), und tauscht mit `htmx.swap(library(), html, { swapStyle: "outerHTML" })`. Fehler: Toast mit `data-request-failed` bzw. `data-no-connection` von `#toasts`.
- [ ] **Schritt 2:** Ereignisse: `change` auf `library-view`, `library-folder`, `library-sort`, `library-size` → `loadLibrary(1)` (Ordner zusätzlich `scheduleSave`); `input` im Suchfeld → nach `LIBRARY_DELAY_MS = 300` `loadLibrary(1)`; Klick auf `aside.library [data-page]` → `loadLibrary(n)`. `init()` ruft `applyFilter` nicht mehr auf. Fokus und Cursor im Suchfeld bleiben nach dem Tausch (htmx stellt Elemente mit `id` wieder her; sonst von Hand).
- [ ] **Schritt 3:** `.venv/bin/pytest tests/test_generate_web.py` → PASS. Prüfung im Browser folgt in Task 6.
- [ ] **Schritt 4:** Commit „Load library pages from the server“.

### Task 4: Galerie blättert und filtert auf dem Server

**Dateien:**
- Ändern: `src/visuai_atelier/gallery.py`, `src/visuai_atelier/web/pages.py`, `src/visuai_atelier/web/templates/gallery.html`, `src/visuai_atelier/web/static/files.js`
- Test: `tests/test_gallery.py`, `tests/test_gallery_tree_web.py`

**Schnittstellen:**
- Konsumiert: Task 1.
- Produziert:
  - `Section.total: int` (Anzahl nach Filter, vor dem Blättern), gesetzt in `list_tree`.
  - `filter_sections(sections, query: str) -> list[Section]`: Name enthält `query` ohne Groß-/Kleinschreibung; leere Abschnitte fallen weg; `total` neu.
  - `page_sections(sections, page: Page) -> list[Section]`: Ausschnitt über alle Abschnitte, `total` bleibt.
  - `gallery_page(..., size: str = "", page: str = "1", q: str = "")`; gültiges `size` → `ui.page_size`. `gallery_response(..., query: str = "", number: object = 1)` gibt `sections`, `has_images`, `page`, `page_sizes`, `page_size`, `query` an das Template.
  - Template: `here` hängt `&q=…` an, wenn ein Filter gesetzt ist. Suchfeld als `<form class="gallery-search" method="get" action="{{ gallery_url }}" role="search">` mit verstecktem `path`, `<input type="search" id="gallery-search" name="q">` und `hx-get`, `hx-trigger="input delay:300ms, submit"`, `hx-select="#gallery-results"`, `hx-target="#gallery-results"`, `hx-swap="outerHTML"`, `hx-select-oob="#sort-panel,#density-panel,#size-panel"`, `hx-push-url="true"`, `hx-sync="this:replace"`. Neuer Chip „Pro Seite“ (`#size-panel`, Links `here&size=n`). `<div id="gallery-results">` umschließt Abschnitte, `gallery-empty` (kein Bild im Ordner), `gallery-none` (Filter ohne Treffer, ohne `hidden`) und `pager(page, url=here ~ '&page=')`. Abschnittszahl aus `section.total`. `figcaption` mit `title="{{ image.name }}"`.
  - `files.js`: Filter im Browser entfällt. „Alle auswählen“ per Delegation am `.gallery`; nach `htmx:afterSettle` auf `#gallery-results` Labels einblenden und `showSelection()`. Nach Löschen in der Lightbox wird die Abschnittszahl um 1 gesenkt.

- [ ] **Schritt 1: Tests schreiben**

```python
def test_gallery_pages_with_the_chosen_size(web):
    # 30 Bilder in References: ?size=25 → 25 Häkchen, "1–25 of 30", Link "page=2"; page=2 → 5
    # ui.page_size == 25; page=99 → Seite 2
def test_section_keeps_its_total_across_pages(web):
    # References 20, References/Characters 10, size=25: Seite 1 zeigt Characters mit (10) und 5 Kacheln,
    # Seite 2 Characters mit (10) und 5 Kacheln
def test_gallery_filters_on_the_server(web):
    # q=c → nur Namen mit c; Sortier-Links tragen "q=c"; gallery-none hidden
    # q=zzz → gallery-none ohne hidden, gallery-empty hidden
def test_page_size_is_shared_with_the_library(web):
    # /projects/Film/library?size=25 → Galerie zeigt 25
def test_filter_and_page_sections(): # Einheitstest in tests/test_gallery.py
```

- [ ] **Schritt 2:** Tests laufen lassen → FAIL.
- [ ] **Schritt 3:** Implementieren.
- [ ] **Schritt 4:** `.venv/bin/pytest tests/test_gallery.py tests/test_gallery_tree_web.py tests/test_gallery_actions.py tests/test_trash_web.py` → PASS.
- [ ] **Schritt 5:** Commit „Page and filter the gallery on the server“.

### Task 5: Breite Seiten, größere Kacheln, Einstellungen in zwei Spalten

**Dateien:**
- Ändern: `src/visuai_atelier/web/static/app.css`, `src/visuai_atelier/web/templates/base.html`, `src/visuai_atelier/web/templates/settings.html`
- Test: `tests/test_layout_web.py`, `tests/test_settings_web.py`

**Werte:**
- `.content`, `.footer`: `max-width: 2560px`. `base.html`: `<main class="content{% block main_class %}{% endblock %}">`, Footer übernimmt `{{ self.main_class() }}`. `.is-narrow`: `max-width: 1400px`. Einstellungen setzen ` is-narrow`.
- Ab 1100 px: `.generate-grid { grid-template-columns: minmax(0, max(600px, 45%)) minmax(0, 1fr); }`.
- Ab 1100 px Breite und 700 px Höhe: `.job-body textarea { min-height: 40vh; }`.
- `.ref-tile, .ref-add`: 96 × 96 px (die Variante `.ref-strip.is-empty .ref-add` bleibt).
- `.library-grid`: `minmax(190px, 1fr)`.
- `:is(.library, .gallery-grid) .tile img { aspect-ratio: 4 / 3; }`.
- Galerie-Namen in beiden Ansichten einzeilig mit `text-overflow: ellipsis`.
- `.pager`: eine Zeile, Spanne links, Seitenknöpfe rechts, 30 px hoch, Farben aus Tokens, Hover 120–160 ms über `var(--transition)`.
- Einstellungen: `<div class="settings-column">` links (reapi, account, folder-template), rechts (server, handover-test), danach `#access-log` mit `.wide`. Ab 1100 px `grid-template-columns: repeat(2, minmax(0, 1fr))`, darunter eine Spalte. Spalte: `display: flex; flex-direction: column; gap: 1rem; min-width: 0`.

- [ ] **Schritt 1: Tests schreiben**

```python
def test_settings_page_is_narrow_and_others_are_wide(web_film):
    assert '<main class="content is-narrow">' in web_film.get("/settings").text
    assert '<main class="content">' in web_film.get("/projects/Film/generate").text
def test_settings_cards_stand_in_two_columns(...):
    # erste .settings-column: reapi < account < folder-template; zweite: server < handover-test;
    # access-log nach beiden Spalten
```

- [ ] **Schritt 2:** FAIL. **Schritt 3:** Umsetzen. **Schritt 4:** `.venv/bin/pytest tests/test_layout_web.py tests/test_settings_web.py tests/test_design_assets.py` → PASS.
- [ ] **Schritt 5:** Commit „Use wide screens and set the settings in two columns“.

### Task 6: Prüfung im Browser, Doku, Version

**Dateien:** `src/visuai_atelier/__init__.py`, `CHANGELOG.md`, `README.md` (Library and Large view, Gallery and files, Settings), `docs/screenshots/generate.webp`, `gallery.webp`, `settings.webp`

- [ ] **Schritt 1:** App mit Testprojekt (über 60 Bilder, Namen wie `oey_08_Start_v1_APPROVE.png`) starten, Playwright bei 1920 × 1080. Prüfen: Breiten wie im Spec, Name von 23 Zeichen ganz sichtbar, Filter behält Fokus, schnelles Tippen zeigt das letzte Ergebnis, Seitenwechsel behält gewählte Referenzen mit Nummern, Galerie-Filter mit Auswahl und „Alle auswählen“, Einstellungen ohne Loch. Dazu 1280 und 390 px Breite.
- [ ] **Schritt 2:** Version 0.12.1, CHANGELOG-Eintrag, README-Abschnitte anpassen, die drei Bildschirmfotos neu aufnehmen.
- [ ] **Schritt 3:** `timeout 600 .venv/bin/pytest` → alles grün; Ergebnis nennen.
- [ ] **Schritt 4:** Commit „Release 0.12.1“, Push auf `claude/gallant-keller-eh0cxv`.
