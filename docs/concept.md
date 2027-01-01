# Visu.AI Atelier – Konzept

Arbeitstitel vorher: reAPI-Bildstudio.

Eigene Web-Oberfläche für Bild- und Videogenerierung über reAPI, kie.ai und BeatAPI. Grundlage für den Bau mit Claude Code. Stand: 26.12.2026.

Die Abschnitte 6, 7, 11 und 12 beschreiben reAPI. Was bei kie.ai anders ist, steht in Abschnitt 18, BeatAPI in Abschnitt 20. Video steht in Abschnitt 19.

Umfang: Startframes, Endframes, Figuren-Sheets, Referenzbilder und Clips.

Entscheidungen (17.12.2026):
- Name: **Visu.AI Atelier**.
  - Schriftzug in der Oberfläche: „Visu.AI Atelier“ (das I steht zugleich für das L), in Fließtext „VisuAI Atelier“.
  - Technisch: `visuai-atelier` für Repository und Docker-Image, `visuai_atelier` als Python-Paket.
- Docker-Container auf dem N100.
- Oberfläche mit eigener Anmeldung, Authelia davor.
- Referenzbilder für reAPI über einen öffentlichen Übergabeordner `webtemp` auf der NAS.
- Oberfläche auf Englisch, umschaltbar auf Deutsch und Türkisch.
- Preis und Guthaben von reAPI fragt die App direkt am MCP-Endpunkt ab (`estimate_cost`, `get_balance`), siehe Abschnitt 11.

Entscheidungen (21.12.2026):
- kie.ai ist der zweite Dienst neben reAPI. Der Dienst ist je Modellgruppe voreingestellt und auf „Generieren“ wechselbar.
- Beträge stehen in Dollar.
- Neue Projekte bekommen `Referenzen`, `Shots`, `Assets` und `Images`. Eine Ordnerreihenfolge gilt auf allen Seiten.
- Video kommt mit 0.15.0 dazu, dazu FLUX für Bild und Video. FLUX Kontext, Flex und Max sind nicht im Katalog.

Entscheidungen (22.12.2026):
- Die Einstellungen zeigen die Modellgruppen als Tags unter dem Dienst, zu dem sie gehören. Einen Standarddienst gibt es nicht mehr.
- Jeder Auftrag zeigt überall seinen Dienst und seine Bearbeitungszeit: vom Absenden, bis das Ergebnis auf dem Server liegt oder der Auftrag scheitert.
- Eine Karte „Dienste“ regelt Schlüssel, „Aktiv“ und Zuordnung. Die Karten je Dienst entfallen.
- Muse, Vidu und Grok kommen mit 0.18.0 dazu. Bei Grok gibt es bei reAPI nur `official`, bei Muse Video kommen Frames nur über reAPI.
- Presets und Bausteine stehen als Tags über der Bibliothek. Ein Preset ändert nie Prompt, Referenzen oder Rollen.
- Der getippte Prompt wird nie umgeschrieben. Rollen und Texte des Presets kommen beim Senden dazu.
- Der Entwurf auf „Generieren“ liegt je Benutzer, Projekt und Art auf dem Server, damit ein am PC begonnener Prompt am Handy weitergeht. Ist er an zwei Stellen geändert, wählt der Nutzer den Stand.

Entscheidungen (23.12.2026):
- BeatAPI ist der dritte Dienst. Kling Video, HappyWan und Veo sind dort voreingestellt, Gemini Omni 1.2 Flash bei kie.ai.
- Bei BeatAPI gilt der Festpreis (`standard`). `official` gibt es nur bei GPT Image 2.6 und Seedream 5.5. Seedance zum Festpreis (`-beta`) ist nicht im Katalog.
- Ein Absenden mit verlorener Antwort wird nur bei BeatAPI wiederholt, weil dort derselbe Schlüssel eine zweite Aufgabe ausschließt.
- Veo 3.1 Fast entfällt bei reAPI, weil der Dienst es ablehnt.

Entscheidungen (0.20.0, 25.12.2026):
- Ein Ordner kann eine Dateiablage sein. Sie nimmt gewählte Dateiarten auf, z. B. Audio, Textdateien oder jede Datei (Abschnitt 4).
- Projekte lassen sich in der App umbenennen, der Ordner auf der NAS wird mit umbenannt.
- Im Eingang steht der Dateiname ohne Endung. Die Endung lässt sich nicht ändern.
- Gemini Omni 1.2 Flash ist bei BeatAPI voreingestellt.
- Seedance gibt es bei reAPI und BeatAPI, nicht mehr bei kie.ai.
- FLUX 3.1 Image ersetzt FLUX 3 Image. FLUX 3 Video bleibt.
- GPT Image geht bei BeatAPI zum Festpreis als Seitenverhältnis und Stufe hinaus: bis HD in 1K, alles darüber in 4K.
- Bilder auf der NAS, deren Name mit `_`, `@` oder `#` beginnt, erscheinen in Galerie und Bibliothek.
- Schlüssel und Adressen der Dienste stehen nur in den Einstellungen der App, nicht mehr in der `.env`.

Entscheidungen (0.20.1, 01.01.2027):
- Veo 3.1 entfällt bei BeatAPI, weil der Dienst es nicht mehr anbietet. Veo ist bei kie.ai voreingestellt.
- Veo 3.1 Fast entfällt ganz. Frühere Aufträge öffnen mit Veo 3.1 Lite.
- Clips lassen sich mit Muse Video 2 verlängern, bei allen drei Diensten. Die App fügt Quelle und Fortsetzung nicht zusammen.
- Frames lassen sich aus Clips jeder Größe speichern. Die Grenze von 1080p war eine Vorgabe zur Qualität und sperrte Muse Video 2, das nur 720p liefert.

## 1. Ziel

- PNG in bester Qualität, exakt in der gewünschten Größe (z. B. 1920×1080).
- Mehrere Sheets und Frames als Referenzen hochladen oder aus dem Projektordner wählen.
- Seitenverhältnis und Auflösung per Auswahl statt Eintippen.
- Standardwerte und benannte Presets, die gespeichert bleiben.
- Ergebnisse landen in einem Eingangsordner, werden in der Oberfläche benannt und in den Projektordner gelegt.
- Ruhig: Hover und kurze Übergänge, keine verspielten Effekte.
- Oberfläche auf Englisch, umschaltbar auf Deutsch und Türkisch.

## 2. Der entscheidende Punkt: Referenzbilder brauchen eine öffentliche Adresse

- Die reAPI-API nimmt Bilder nur als öffentliche http(s)-Adresse an. Base64 und data:-URIs werden abgelehnt.
- Einen Upload-Endpunkt gibt es in der API nicht. Der Upload auf der reAPI-Webseite läuft intern über reAPIs eigenen Speicher und ist nicht Teil der API. reAPI empfiehlt selbst, Bilder vorher auf eigenen Speicher (R2, S3 o. ä.) zu legen.
- Das Bildstudio muss Referenzbilder also selbst für kurze Zeit öffentlich bereitstellen.
- Lösung: ein öffentlicher Übergabeordner `webtemp` auf der NAS (siehe Abschnitt 8). Die Bilder verlassen die NAS nur, wenn reAPI sie abruft.

## 3. Betrieb

### Docker-Container auf dem N100

- Läuft dauerhaft, es muss nichts gestartet werden.
- Erreichbar über eine eigene Subdomain hinter NPMplus (HTTPS).
- Die Oberfläche ist nur nach Anmeldung erreichbar (eigene Anmeldung, davor Authelia).
- Nur der Übergabeordner `/webtemp/` ist ohne Anmeldung erreichbar, und auch dort nur einzelne Dateien über ihren genauen Link.
- Der Arbeitsordner liegt auf der NAS. Windows bindet ihn als Netzlaufwerk ein, damit sind die Dateien direkt im Explorer und in DaVinci sichtbar.
- Desktop-Symbol: Die Seite in Edge oder Chrome als App installieren. Sie bekommt dann ein eigenes Fenster und ein Symbol auf dem Desktop.

### Bildübergabe

- Die Übergabe ist ein Modul (`handover/`), gebaut ist `webtemp` (Abschnitt 8).

## 4. Ordner

```
<Basisordner>/
  _webtemp/       temporäre öffentliche Kopien für die Dienste, werden automatisch gelöscht
  <Projekt>/
    Inbox/        neue Ergebnisse, noch nicht benannt
    Referenzen/   Start- und Endframes, Sheets, Referenzbilder
    Shots/        fertige Videodateien
    Assets/       Gegenstände, Locations, Schmuck
    Images/       aufgehobene Bilder, die keine Referenz sind, auch aus anderen Projekten
    Extras/       Beispiel für eine Dateiablage: Audio, Texte und andere Dateien
    _original/    unbearbeitete Originale vom Modell (vor Zuschnitt/Skalierung)
    _meta/        JSON pro Bild: Modell, Kanal, Prompt, Einstellungen, Referenzen, Dienst, Kosten, Task-ID, Datum
    _trash/       gelöschte Dateien, ein Ordner je Tag
```

- Den Basisordner in der `.env` festlegen (`HOST_BASE_DIR`, ohne Docker `BASE_DIR`), die Einstellungsseite zeigt ihn nur an.
- Projekte in der Oberfläche neu anlegen oder einen vorhandenen Ordner im Basisordner wählen, auch einen, der z. B. im Windows-Explorer angelegt wurde. Fehlende Unterordner legt die App beim Wählen an, vorhandene Dateien bleiben unberührt.
- Das Umbenennen eines Projekts ändert den Ordner auf der NAS und alle Einträge der Datenbank, oder nichts von beidem.
  - Die Datenbank ändert ihre Einträge in einer Transaktion. Der Ordner wird als letzter Schritt vor deren Abschluss umbenannt.
  - Der Vorgang ist vorher in der Datenbank vermerkt (`project_rename.pending`). Bricht er ab, beendet ihn die App beim Start oder beim stündlichen Aufräumen.
  - Solange im Projekt ein Auftrag läuft, wird das Umbenennen abgelehnt.
  - Die Tabelle `project_renames` hält die alten Namen. Alte Adressen führen damit zum neuen Namen.
- Weitere Unterordner frei ergänzbar (z. B. `Shots/S01`).
- Beim Anlegen eines Projekts legt die Option „Ordnervorlage anlegen“ (standardmäßig an) die Ordner der Vorlage an. Die Vorlage steht auf der Seite „Einstellungen“ als Karte „Ordnervorlage“: ein Pfad pro Zeile, dazu der Name des Referenzordners. Sie liegt in der Datenbank.
- Ein Projekt mit einem älteren Referenzordner (`FOLDER_REFERENCES`, z. B. `References`) nutzt ihn weiter.
- Der Reiter „Gewählt“ der Bibliothek zeigt die Referenzen der Karte in ihrer Reihenfolge, aus jedem Ordner und aus dem Eingang. `generate.js` schickt ihre Pfade mit; dafür wird kein Ordner zusätzlich gelesen.
- Wird eine Datei in der App umbenannt, innerhalb des Projekts verschoben oder aus dem Eingang gespeichert, folgen ihr die Referenzen in Entwürfen und Aufträgen. Die Tabelle `moved_files` hält die alten Pfade für offene Seiten. „fehlt“ steht an einer Referenz, die gelöscht, in ein anderes Projekt verschoben oder auf der NAS umbenannt oder verschoben wurde.
- Die Karte „Ordnerreihenfolge und Dateiablage“ ordnet die obersten Ordner für Galerie, Bibliothek, Verschieben und Eingang. Unterordner stehen nach Namen. Der Chip „Dateiablage“ wählt die Dateiarten. Beides gilt nach Ordnername in allen Projekten.

### Dateiablage

- Dateiarten nach Endung:
  - Bild: PNG, JPG, JPEG, WebP
  - Video: MP4, MOV
  - Audio: WAV, MP3, FLAC, M4A, AIFF, AIF
  - Textdateien: TXT, SRT, MD, PDF
  - Sonstige Dateien: jede Datei
- Hochladen, Verschieben und Speichern aus dem Eingang lehnen nicht gewählte Dateiarten ab. Beim Hochladen zählt bei Bild und Video der Inhalt, sonst die Endung.
- Angezeigt wird jede Datei im Ordner, auch eine nicht gewählte Dateiart. Ausgeblendet sind Dateien mit einem Punkt am Anfang, `Thumbs.db` und `desktop.ini`.
- Keine Dateiablage können sein: der Referenzordner, `Images/`, `Inbox/`, `_original/`, `_meta/` und `_trash/`.
- Im Browser öffnen sich nur die Endungen einer festen Liste (`INLINE_TYPES` in `web/pages.py`): Bild, Video, Audio und PDF. Alles andere ist ein Download, weil SVG und HTML Skripte enthalten können.
- TXT, SRT und MD zeigt die App als reinen Text, höchstens 200 KB. Den Zeichensatz bestimmt sie in dieser Reihenfolge: BOM (UTF-8 oder UTF-16), UTF-16 ohne BOM anhand der Nullbytes, UTF-8, Windows-1254, Windows-1252.

## 5. Ablauf in der Oberfläche

1. Projekt wählen.
2. Preset wählen. Es setzt Modell, Einstellungen und die Texte vor und nach dem Prompt.
3. Referenzen hinzufügen:
   - Hochladen per Drag & Drop, mehrere auf einmal, oder aus `Referenzen/` und `Images/` per Klick wählen.
   - Reihenfolge per Ziehen ändern.
   - Pro Bild eine kurze Rolle eintragen, z. B. „Figur F1 – Gesicht und Statur“, „Jacke F1-K1“, „Tasche G2“.
4. Prompt schreiben, Bausteine per Klick einfügen. Die App setzt die Rollen davor, je Bild eine Zeile „Image 1: …“ in der Schreibweise des Modells. Ein Klick auf den Zähler zeigt den ganzen gesendeten Text. Rollen werden am Bild bearbeitet und sind abschaltbar.
5. Der Preis wird angezeigt, dann „Generieren“.
6. Der Status läuft mit. Das Ergebnis erscheint im Eingang mit Vorschau. Das Ende meldet die App; ist sie nicht im Vordergrund, der Browser.
7. Pro Ergebnis gibt es drei Möglichkeiten:
   - **Speichern:** benennen (Vorschlag nach dem zuletzt gespeicherten Namen), Zielordner wählen, speichern.
   - **Verwerfen.**
   - **Als Referenz nutzen:** für den nächsten Schritt, also Bearbeitung in Etappen (z. B. erst Figur, Jacke und Tasche, dann die Uhr).

## 6. Seitenverhältnis und Auflösung

Auswahl per Liste: erst das Seitenverhältnis, dann die Größe. Die App rechnet die Erzeugungsgröße aus und liefert immer exakt die Zielgröße.

### GPT Image 2.6

Regeln laut reAPI: beide Kanten durch 16 teilbar, Seitenverhältnis zwischen 1:3 und 3:1, keine Kante über 3840 px, Pixelzahl zwischen 655.360 und 8.294.400.

| Format | Stufe | Zielgröße | GPT erzeugt | Nachbearbeitung |
|---|---|---|---|---|
| 16:9 | HD | 1280×720 | 1280×720 | keine |
| 16:9 | Full HD | 1920×1080 | 1920×1088 | 8 px Höhe mittig abschneiden |
| 16:9 | QHD | 2560×1440 | 2560×1440 | keine |
| 16:9 | 4K UHD | 3840×2160 | 3840×2160 | keine (Standard-Kanal rechnet 4K hoch) |
| 9:16 | HD | 720×1280 | 720×1280 | keine |
| 9:16 | Full HD | 1080×1920 | 1088×1920 | 8 px Breite mittig abschneiden |
| 9:16 | QHD | 1440×2560 | 1440×2560 | keine |
| 4:3 | XGA | 1024×768 | 1024×768 | keine |
| 4:3 | Full HD | 1440×1080 | 1440×1088 | 8 px Höhe mittig abschneiden |
| 4:3 | QXGA | 2048×1536 | 2048×1536 | keine |
| 3:4 | XGA | 768×1024 | 768×1024 | keine |
| 3:4 | Full HD | 1080×1440 | 1088×1440 | 8 px Breite mittig abschneiden |
| 1:1 | 1K | 1024×1024 | 1024×1024 | keine |
| 1:1 | 2K | 2048×2048 | 2048×2048 | keine |
| 21:9 | Full HD | 2560×1080 | 2560×1088 | 8 px Höhe mittig abschneiden |

Für Full HD die native Größe erzeugen, nicht 4K. Im Standard-Kanal ist 4K hochgerechnet.

### Nano Banana

- Nano Banana kennt keine Pixelgrößen, nur Stufen (1K, 2K, 4K, 8K) und Seitenverhältnisse.
- Die App wählt die kleinste Stufe, die die Zielgröße in beiden Kanten erreicht, und skaliert dann hochwertig (Lanczos) mit mittigem Zuschnitt auf die exakte Zielgröße.
- Die tatsächliche Größe aus der gelieferten Datei auslesen, nicht annehmen. reAPI dokumentiert keine Pixelgrößen je Stufe (Stand 17.12.2026).

### Ausgabe

- Immer als PNG speichern.
- GPT liefert standardmäßig PNG. Nano Banana 3 mit `output_format: png` anfordern.
- Modelle ohne Formatfeld (Nano Banana 2.1; Nano Banana Pro, derzeit nicht im Katalog): Falls JPEG kommt, als PNG speichern (einheitliches Format, kein Qualitätsgewinn).
  - Nano Banana 2.1 liefert laut Doku JPEG.
  - Nano Banana Pro: Das Doku-Beispiel zeigt PNG, ausdrücklich beschrieben ist es nicht.
- Das unbearbeitete Original in `_original/` behalten, damit man später anders zuschneiden kann. Es wird erst gelöscht, wenn die App das Bild endgültig löscht.

## 7. Modelle und Einstellungen

Feldnamen unterscheiden sich je Modell (z. B. `aspect_ratio` gegenüber `size`, `2k` gegenüber `2K`). Deshalb gibt es pro Modell einen eigenen Adapter.

Schemas am 17.12.2026 mit dem reAPI-MCP geprüft (`get_model_schema`). Die Schemas sind laut reAPI nur ein Teilvertrag: Bedingungen, Grenzen über mehrere Felder und Groß-/Kleinschreibung prüft erst die API. Ein abgelehnter Auftrag liefert HTTP 400 mit der genauen Ursache. `resolution` ist in allen Schemas ein freier Text ohne feste Werteliste. Laut Doku ist die Schreibweise bei Nano Banana 3, 2.1 und Pro egal (`4k` = `4K`).

Preise: Schätzung über reAPI vom 17.12.2026, mit `estimate_cost` gegengeprüft. 1 Credit = 0,001 $.

### GPT Image 2.6

- IDs: `gpt-image-2.6-sunburst`, `gpt-image-2.6-flare`. Kanäle:
  - ohne Zusatz = Standard (Pauschale pro Bild)
  - `-adobe` = nach Qualitätsstufe
  - `-official` = nach Tokens
- Sunburst ist für Details und Konsistenz über Bearbeitungen gedacht: Standard für Referenzen und Startframes. Flare ist schnell und gut bei Layouts.
- Sunburst und Flare haben dasselbe Schema.
- Felder:
  - `prompt` (Pflicht, bis 32.000 Zeichen)
  - `image_urls` (1–16, png/jpeg/webp, bis 50 MB; macht den Auftrag zur Bearbeitung)
  - `mask_url`: PNG, dessen transparenter Bereich neu erzeugt wird. Braucht `image_urls`, nicht zusammen mit `markup_url`.
  - `markup_url`: PNG mit eigenen Markierungen auf transparenter Ebene, gleich groß wie das erste Referenzbild. Braucht `image_urls`, nicht zusammen mit `mask_url`.
  - `size` (`auto` oder BREITExHÖHE)
  - `quality` (auto, low, medium, high, xhigh, max)
  - `complexity` (low, medium, high; Standard high)
  - `background` (auto, opaque, transparent; transparent nicht mit jpeg)
  - `output_format` (png, jpeg, gif, svg; Standard png)
  - `output_compression` (0–100, nur bei jpeg)
  - `n` (1–10, jedes Bild einzeln berechnet)
  - `moderation` (auto, low)
  - `frame_count` (2–16) und `frame_duration_ms` (ab 20): für animierte Ausgabe, im Atelier nicht genutzt
- Preise:
  - Standard: 0,010 $ pro Bild, unabhängig von Größe, Qualität und Referenzen.
  - Adobe: high 0,035 $.
  - Official: max bei 1920×1088 ca. 0,120 $.
- Vorgabe: Sunburst, Standard-Kanal, quality max, complexity high, png.

### GPT Image 2.5

- IDs: `gpt-image-2.5-sunburst`, `gpt-image-2.5-flare`, jeweils mit den Kanälen Standard, `-adobe`, `-official` wie bei 2.6.
- Felder wie bei 2.6, aber ohne `complexity`. `quality` auto, low, medium, high, xhigh, max. `n` 1–10. `size` als BREITExHÖHE.
- Größe: Das Atelier rechnet die Zielgröße wie bei 2.6 auf ein gültiges Maß um und schneidet danach exakt zu.
- Testauftrag 17.12.2026: Flare, Standard, 16:9 Full HD (angefragt 1920x1088, quality max): geliefert 1920×1088 PNG, 10 Credits.
- Preise: Standard 0,010 $ pro Bild; Adobe low/medium 0,015 $, high 0,035 $; Official nach Tokens (ab 0,002 $).
- Vorgabe beim Wechsel auf 2.5: quality max.

### GPT Image 2

- IDs: `gpt-image-2` (Standard), `gpt-image-2-adobe`, `gpt-image-2-official`, `gpt-image-2-beta`. Keine Varianten.
- Felder:
  - Standard und Beta: `prompt`, `image_urls`, `size` als Seitenverhältnis (1:1, 16:9, 9:16, 4:3, 3:4, 3:2, 2:3, 5:4, 4:5, 2:1, 1:2, 21:9, 9:21, 3:1, 1:3), `resolution` (1k, 2k, 4k). Kein `quality`. Standard kennt `n` nur als 1, Beta gar nicht: das Atelier schickt bei mehreren Bildern einen Auftrag pro Bild und rechnet die Preise zusammen.
  - Adobe und Official: zusätzlich `quality` (auto, low, medium, high; Vorgabe high) und `n` 1–10. Adobe kennt `output_format` (png, jpeg), Official nicht (liefert trotzdem png).
- Größe: Das Atelier wählt die kleinste Stufe, die die Zielgröße abdeckt, und schneidet danach exakt zu. Gemessen: `2k` bei 16:9 liefert 2736×1536 (Standard, Official) bzw. 2560×1440 (Beta). Also deckt `2k` eine lange Kante bis 2560 ab (Full HD, QHD, 21:9 Full HD, 1:1 2K); darüber `4k`, bis 1024 `1k`. `1k` und `4k` sind noch nicht gemessen.
- Testaufträge 17.12.2026 (16:9, `2k`, ohne Referenzen):

| Kanal | geliefert | Credits |
|---|---|---|
| Standard | 2736×1536 PNG | 10 |
| Official, quality low | 2736×1536 PNG | 6 |
| Beta | 2560×1440 PNG | 30 |

- Preise (Schätzung 17.12.2026, 16:9):
  - Standard 0,010 $ pro Bild, gleich für 1k, 2k, 4k.
  - Beta 0,030 $ pro Bild bei 2k.
  - Adobe low/medium 0,015 $, high 0,035 $.
  - Official nach Tokens: low 2k 0,006 $, high 1k 0,089 $, high 2k 0,181 $. Official mit high ist also deutlich teurer als die anderen Kanäle.
- Vorgabe beim Wechsel auf GPT Image 2: Standard-Kanal.

### Nano Banana 3

- IDs: `nano-banana-3` (Standard, pro Bild), `nano-banana-3-official` (nach Tokens).
- Felder:
  - `prompt` (laut Schema kein Pflichtfeld; bei `task: upscale` verboten, sonst HTTP 400)
  - `task` (generate, upscale, svg_layering)
  - `aspect_ratio` (1:1, 2:3, 3:2, 3:4, 4:3, 4:5, 5:4, 9:16, 16:9, 21:9, 1:4, 4:1, 1:8, 8:1, auto)
  - `resolution` (1k, 2k, 4k, 8k)
  - `image_urls` (bis 14, png/jpeg/webp/heic/heif)
  - `video_urls` (bis 10, im Atelier nicht genutzt)
  - `mask_url`
  - `background` (auto, opaque, transparent)
  - `output_format` (png, jpeg)
  - `thinking_level` (minimal, medium, high)
  - `google_search`, `google_image_search`
- Preise:
  - Standard: 0,023 $ für 1K bis 4K, 8K 0,029 $. Die Denkstufe kostet nichts extra.
  - Official: 4K mit Denkstufe high ca. 0,101 $.
- Vorgabe im Atelier (Stufe 2, 0.5.0): Standard-Kanal, Denkstufe high, `output_format: png`; Stufe = die kleinste, die die Zielgröße abdeckt.
- Testaufträge 17.12.2026 (16:9, `2k`, Denkstufe high, ohne Referenzen):

| Kanal | geliefert | Credits |
|---|---|---|
| Standard | 2688×1512 JPEG | 23 |
| Official | 2720×1530 JPEG | 46 |

- Trotz `output_format: png` kam JPEG. Das Original bleibt `.jpg`, der Eingang bekommt PNG in exakter Zielgröße.
- `2k` ist hier etwas kleiner als bei 2.1. Das Atelier rechnet für Nano Banana 3 mit 2688×1512 (≈ 4,06 MP) bei `2k`, `1k` ein Viertel, `4k` das Vierfache (nicht gemessen). Folge: 1:1 2K (2048×2048) nimmt `4k`; auf Standard kostet das gleich viel.

### Nano Banana Pro (bei reAPI: `gemini-3-pro-image-preview`)

- Derzeit nicht im Katalog.
- Felder:
  - `prompt` (Pflicht, bis 32.000 Zeichen)
  - `size` = Seitenverhältnis (1:1, 2:3, 3:2, 3:4, 4:3, 4:5, 5:4, 9:16, 16:9, 21:9), keine Pixelangabe
  - `resolution` (1K, 2K, 4K)
  - `image_urls` (bis 14)
  - `n` = 1
  - `official_fallback` (ja/nein; in der Doku nicht beschrieben, daher nicht nutzen)
- Mit Referenzen, aber ohne `size` übernimmt die Ausgabe die Auflösung des ersten Referenzbilds. Die App schickt `size` deshalb immer mit.
- Preise:
  - Standard: 2K 0,025 $, 4K 0,030 $.
  - Official: 2K 0,108 $.
- Der Name enthält „preview“. Das Modell steht in der Modellliste (`list_models`, 17.12.2026). Ob es per API wirklich liefert, zeigt erst ein Testauftrag.

### Nano Banana 2.1

- ID: `nano-banana-2.1`.
- Felder: `prompt` (Pflicht), `aspect_ratio` (dieselbe Liste wie Nano Banana 3), `resolution`, `image_urls` (bis 14), `thinking_level`, `google_search`, `google_image_search`, `video_urls` (im Atelier nicht genutzt).
- Kein `output_format`, kein `mask_url`, kein `background`. Liefert JPEG.
- Prompt bis 262.144 Zeichen, bis 14 Referenzen, ein Bild pro Auftrag. Kanäle Standard und `-official` (nach Tokens).
- Testaufträge 17.12.2026 (16:9, `2k`, Denkstufe high): Standard 2752×1536 JPEG, 25 Credits; Official 2752×1536 JPEG, 43 Credits.
- Größe: `2k` deckt bis ≈ 4,23 MP ab (Full HD, QHD, 21:9 Full HD, 1:1 2K); `1k` ≈ 1376×768, `4k` ≈ 5504×3072 (nicht gemessen).
- Preis: Standard 0,025 $ für 1k bis 4k, die Denkstufe kostet nichts extra; Official ca. 0,043–0,050 $ bei 2k.

### Nano Banana 2 Lite

- ID: `nano-banana-2-lite`, nur ein Kanal.
- Felder: `prompt` (Pflicht, bis 20.000 Zeichen), `image_urls` (bis 10), `aspect_ratio` (dieselbe Liste wie Nano Banana 3). Kein `resolution`, keine Denkstufe, kein `output_format`.
- Testauftrag 17.12.2026 (16:9): 1376×768 JPEG, 15 Credits.
- Größe: etwa 1K (≈ 1,06 MP). Größere Zielgrößen rechnet das Atelier hoch und markiert sie im Größenfeld mit „hochgerechnet“.
- Preis: 0,015 $ pro Bild.

### Seedream (ByteDance)

- IDs: `doubao-seedream-5-5`, `doubao-seedream-5-0-pro`, `doubao-seedream-5-0-flash`, `doubao-seedream-5-0-lite`. Je ein Kanal.
- Felder (Doku 17.12.2026):
  - `prompt` (bis 32.000 Zeichen, Lite 4.000)
  - `size`: 5.5, Pro und Flash als BREITExHÖHE, 921.600 bis 8.294.400 px (5.5) bzw. 4.624.220 px (Pro, Flash); Lite als Seitenverhältnis, dazu `resolution` (2K, 3K, 4K)
  - Referenzen: 5.5 in `image`, die anderen in `image_urls`; bis 10, Lite bis 14 und nur JPEG/PNG
  - `output_format`, `watermark`
  - Kein `n` bei 5.5, Pro und Flash; bei Lite ergibt `n` eine zusammenhängende Serie. Das Atelier schickt einen Auftrag pro Bild.
- Testaufträge 18.12.2026 (16:9 Full HD, PNG, Wasserzeichen aus):

| Modell | angefragt | geliefert | Credits |
|---|---|---|---|
| 5.5 | 1920x1080 | 1920×1080 PNG | 17 |
| 5.0 Pro | 1920x1080 | 1920×1080 PNG | 32 |
| 5.0 Flash, 1 Referenz | 1920x1080 | 1920×1080 PNG | 14 |
| 5.0 Lite | 16:9, `2K` | 2848×1600 PNG | 31 |

- Die Pixelgröße kommt exakt, PNG kommt als PNG, Lite `2K` bei 16:9 liefert die Pixel aus der Doku. Die Credits entsprechen der Schätzung; die Referenz kostet bei Flash nichts extra.
- 5.0 Pro berechnet ein Bild auch, wenn die Inhaltssperre es blockiert (Fehler 80006).

### MiniMax H3

- IDs: `minimax-h3-image`, `minimax-h3-image-highspeed`. Ein Kanal.
- Felder:
  - `prompt` (bis 32.000 Zeichen)
  - `size` als BREITExHÖHE, 655.360 bis 20.000.000 px (alternativ `aspect_ratio` + `area`, im Atelier nicht genutzt)
  - `images` als Liste `[{"image_url": …}]`, bis 16
  - `n` (1–10, alle Bilder in einem Auftrag)
  - `output_format` (Vorgabe jpeg, das Atelier schickt png), `aigc_watermark`, `disable_prompt_enhanced`
- Abrechnung nach Tokens. Highspeed kostet je Bild-Token das Doppelte von H3.
- Testaufträge 18.12.2026 (16:9 Full HD, PNG, Wasserzeichen aus):

| Modell | Prompt-Verbesserung | geliefert | Credits (Schätzung) |
|---|---|---|---|
| H3 | an | 1920×1080 PNG | 23 (31) |
| H3 Highspeed | aus | 1920×1080 PNG | 31 (62) |
| H3 Highspeed, 1 Referenz | aus | abgelehnt: Fehler 80007 „Check the prompt parameter“ | 0 |

- Prompt-Verbesserung an: MiniMax schreibt einen kurzen Prompt zu einer langen Bildbeschreibung aus (`revised_prompt` in `image_details`). Aus: der Prompt geht wörtlich ans Modell.
- Abschalten geht nur ohne Referenzbilder (Schema: „Generation only“). Das Atelier sperrt „off“ mit Referenzen vor dem Senden: kein Preis, beim Generieren eine Meldung, und unter der Einstellung steht ein Hinweis.
- Die Schätzung lag über dem echten Preis; die Kostenseite zeigt den echten.

### Qwen Image (Alibaba)

- IDs: `qwen-image-3.0-pro`, `qwen-image-3.0`, `qwen-image-2.1`, `qwen-image-2`. Je ein Kanal.
- Felder (Doku und Schemas 18.12.2026):
  - 3.0 und 3.0 Pro: `prompt` (bis 20.000 Zeichen), `size`, `image_urls` (bis 3, je bis 10 MB), `n` (bis 6), `prompt_extend`
  - 2.1: `prompt` (bis 5.000 Zeichen), `aspect_ratio`, `resolution` (1K, 2K), `image_urls` (bis 10; JPEG, PNG, WebP, je bis 30 MB und 25 MP), `output_format`, `enhance_prompt`. Kein `n`.
  - 2: `prompt` (bis 800 Zeichen), `image_size` (Seitenverhältnis), `image_url` (eine Referenz; keine Grenze dokumentiert, das Atelier nimmt bis 10 MB), `output_format`. Kein `n`. 21:9, 3:2 und 2:3 nur mit Referenz.
- Die Modellseite von 3.0 nennt für `size` nur Seitenverhältnisse. `"BREITE*HÖHE"` wird trotzdem genau geliefert: 262.144 bis 6.553.600 px, Kante bis 2560.
- Testaufträge 18.12.2026 (alle PNG):

| Auftrag | geliefert | Credits |
|---|---|---|
| 2, 16:9, ohne Referenz | 2688×1536 | 31 |
| 2, 16:9, 1 Referenz | 1920×1080 | 31 |
| 2.1, 16:9 `1K` | 1376×768 | 20 |
| 2.1, 16:9 `2K`, 2 Referenzen | 2752×1536 | 40 |
| 3.0, `size: "16:9"` + `1K` | 1280×720 | 24 |
| 3.0, `size: "1920*1080"` | 1920×1080 | 24 |
| 3.0, `size: "3840*2160"` | abgelehnt: Fehler 80007 „total pixels must be between 262144 and 6553600“ | 0 |
| 3.0 Pro, 16:9 `2K`, 1 Referenz | 2048×1152 | 72 |
| 3.0 Pro, `size: "2560*1440"`, 1 Referenz | 2560×1440 | 38 |

- Größe im Atelier:
  - 3.0 und 3.0 Pro: exakte Pixel, auch 21:9. 4K UHD geht als 2560×1440 hinaus und wird hochgerechnet.
  - 2.1: Seitenverhältnis und die kleinste Stufe, die die Zielgröße abdeckt (`1K` bis 1376×768, `2K` bis 2752×1536 Pixel).
  - 2: nur Seitenverhältnis. Ohne Referenz geht 21:9 als 16:9 hinaus; das Atelier schneidet auf die Zielgröße zu.
- Grenze für „hochgerechnet“: 3.0 6.553.600 Pixel, 2.1 4.227.072, 2 2.073.600 (der kleinere Messwert, mit Referenz).
- Prompt-Verbesserung: 3.0 und 3.0 Pro `prompt_extend` (Vorgabe aus), 2.1 `enhance_prompt` (Vorgabe an). Qwen 2 hat keine.
- Preise: 3.0 und 3.0 Pro berechnen 3 Credits je Referenz und Auftrag. 3.0 Pro kostet mit Pixelangabe 35 Credits (2560×1440), mit `2K` 69; das Atelier schickt deshalb Pixel.

### Wan 2.7 (Alibaba)

- IDs: `wan2.7-image-pro`, `wan2.7-image`. Je ein Kanal.
- Felder: `prompt` (bis 5.000 Zeichen), `size`, `image_urls` (bis 9), `n` (bis 4), `watermark`, `thinking_mode`.
- `size` als `"BREITE*HÖHE"` wird genau geliefert, auch wenn die Modellseite nur Seitenverhältnisse nennt. Grenzen: ab 786.432 px, bis 4.194.304 px; Pro ohne Referenzen bis 8.294.400 px.
- Für Referenzen ist keine Grenze dokumentiert; das Atelier nimmt bis 10 MB je Bild.
- Testaufträge 18.12.2026 (alle PNG mit Alphakanal):

| Auftrag | geliefert | Credits |
|---|---|---|
| 2.7, 16:9 `2k` | 2048×1152 | 25 |
| 2.7, 16:9 `1k`, 2 Referenzen | 1280×720 | 25 |
| 2.7, `size: "1920*1080"` / mit 1 Referenz / `"1024*768"` | genau so groß | je 25 |
| 2.7, `size: "3840*2160"` | abgelehnt: Fehler 80003 „exceeds the limit for t2i … 4194304 (2K)“ | 0 |
| 2.7 Pro, 16:9 + `resolution: "4k"` | 2048×1152 | 62 |
| 2.7 Pro, `size: "3840*2160"` | 3840×2160 | 62 |
| 2.7 Pro, 4K mit Referenz | abgelehnt: Fehler 20003 bzw. 80003 „i2i … 4194304 (2K)“ | 0 |

- Größe im Atelier: exakte Pixel, auch 21:9. 4K UHD geht bei Pro ohne Referenzen als 3840×2160 hinaus, sonst als 2720×1536 und wird hochgerechnet.
- Grenze für „hochgerechnet“: 4.194.304 Pixel bei beiden. 4K UHD ist deshalb auch bei Pro markiert, obwohl ohne Referenzen echtes 4K kommt.
- Denkmodus (`thinking_mode`, an/aus, Vorgabe an). Wirkt laut Doku nur ohne Referenzen.
- `watermark: false`. Das PNG mit Alphakanal speichert das Atelier wie jedes andere Ergebnis.

### Z-Image (Alibaba)

- IDs: `z-image-pro`, `z-image`. Je ein Kanal. Beide nehmen keine Referenzbilder.
- Felder:
  - Pro: `prompt` (keine Grenze dokumentiert; das Atelier nimmt bis 32.000 Zeichen), `width` und `height` (je 256 bis 2560), `prompt_extend`
  - Z-Image: `prompt` (bis 1.000 Zeichen), `aspect_ratio` (1:1, 4:3, 3:4, 16:9, 9:16)
  - Kein `n`: ein Auftrag je Bild.
- Testaufträge 18.12.2026 (PNG):

| Auftrag | geliefert | Credits |
|---|---|---|
| Z-Image, 16:9 | 1280×720 | 5 |
| Z-Image Pro, 1920×1080 | 1920×1080 | 20 |

- Größe im Atelier: Pro exakte Pixel mit Kante bis 2560; 4K UHD geht als 2560×1440 hinaus und wird hochgerechnet. Z-Image nur Seitenverhältnis; 21:9 geht als 16:9 hinaus und wird zugeschnitten.
- Grenze für „hochgerechnet“: Pro 6.553.600 Pixel, Z-Image 921.600 (1280×720).
- Prompt-Verbesserung bei Pro (`prompt_extend`, Vorgabe aus).
- Bei beiden zeigt die Bibliothek „Dieses Modell nimmt keine Referenzbilder.“ statt des Referenzlimits. Die Referenzzeile zeigt denselben Satz statt des Hinweises zur Auswahl. Gewählte Referenzen sperren „Generieren“ wie ein überschrittenes Limit; das Atelier entfernt keine.

### Kling Image 4 (Kuaishou)

- ID: `kling-image-4-0`, ein Kanal. `kling-image-4-0-long-image` ist nicht im Katalog.
- Felder:
  - `contents`: ein Eintrag `{"type": "prompt", "text": …}` (bis 21.000 Zeichen), je Referenz `{"type": "refer_image", "url": …}` (bis 10)
  - `settings.aspect_ratio`, `settings.resolution` (2k, 4k), `settings.n` (bis 9)
  - `options.watermark_info.enabled` (das Atelier schickt `false`)
- Referenzen: nur JPEG und PNG, je bis 30 MB, jede Seite ab 300 px, Seitenverhältnis 2:5 bis 5:2. WebP übergibt das Atelier als PNG. Seitenlänge und Seitenverhältnis prüft das Atelier nicht.
- Im Prompt versteht Kling `@Image1`; „image 1“ hat im Test ebenfalls gewirkt. Das Atelier schreibt den Prompt nicht um.
- Testaufträge 18.12.2026 (PNG mit Alphakanal):

| Auftrag | geliefert | Credits |
|---|---|---|
| 16:9 `2k` | 2720×1536 | 60 |
| 21:9 `4k`, 2 Referenzen | 6272×2651 | 96 |

- Größe im Atelier: Seitenverhältnis und `2k` bis 4.194.304 Pixel, darüber `4k`. Keine Größe ist „hochgerechnet“.
- Preise: 3 Credits je Referenz und Auftrag.
- Keine Einstellungen.

### Varianten

- GPT: über `n` (jedes Bild wird einzeln berechnet), außer GPT Image 2.5 `standard` sowie GPT Image 2 `standard` und `beta`. Dort geht ein Auftrag je Bild hinaus, weil der Kanal je Auftrag nur ein Bild liefert.
- Nano Banana: mehrere Aufträge parallel abschicken. Scheitert einer (z. B. Inhaltssperre), behält der Auftrag die übrigen Bilder und nennt, wie viele fehlen.
- Seedream: wie Nano Banana, ein Auftrag pro Bild.
- MiniMax: über `n`, alle Bilder in einem Auftrag.
- Qwen 3.0 und 3.0 Pro, Wan 2.7 und Kling: über `n` (Kling `settings.n`), alle Bilder in einem Auftrag.
- Qwen 2.1, Qwen 2, Z-Image und Z-Image Pro: wie Nano Banana, ein Auftrag pro Bild.

## 8. Übergabeordner `webtemp` (Modul `webtemp`)

### Ablauf

1. Beim Generieren kopiert die App die gewählten Referenzbilder nach `<Basisordner>/_webtemp/<token>/`, als `ref-01.<endung>`, `ref-02.<endung>` usw. Die Originale bleiben unverändert im Projekt.
2. Für jede Datei entsteht eine eigene Adresse: `https://<subdomain>/webtemp/<token>/ref-01.<endung>`. Bei 16 Referenzbildern also 16 Links.
3. Die App gibt diese Links an reAPI. reAPI ruft die Bilder ab.
4. Nach Ablauf der eingestellten Zeit löscht ein Hintergrundjob den Token-Ordner. Optional löscht die App ihn sofort, wenn der Auftrag fertig ist.

### Regeln

- Token: mindestens 128 Bit Zufall (z. B. `secrets.token_urlsafe(32)`), pro Auftrag neu.
- Lebensdauer in .env (`WEBTEMP_TTL_MINUTES`), Standard 60 Minuten.
- Der Pfad `/webtemp/` liefert nur genau die angefragte Datei per GET aus:
  - kein Verzeichnis-Listing, ohne Token kommt nur 404
  - keine Uploads über diesen Pfad
  - nur Bildformate (png, jpeg, webp)
- Alles andere auf der Subdomain nur nach Authelia-Anmeldung.
- Große Sheets vor dem Kopieren verkleinern oder komprimieren, falls sie über dem Modell-Limit liegen (GPT: 50 MB).
- Jeder Abruf wird protokolliert: Zeit, IP, Datei.

### Authelia

Eine Ausnahme nur für diesen Pfad. Beispiel, an die eigene Konfiguration anpassen:

```yaml
access_control:
  rules:
    - domain: 'bild.example.de'
      resources:
        - '^/webtemp/.*$'
      policy: bypass
    - domain: 'bild.example.de'
      policy: two_factor
```

Die Reihenfolge ist wichtig: Die Ausnahme muss vor der allgemeinen Regel stehen.

### Erster Test

1. Ein Bild in `webtemp` legen.
2. Den Link im privaten Browserfenster öffnen. Er muss ohne Anmeldung gehen.
3. Die Oberfläche im privaten Fenster öffnen. Sie muss die Authelia-Anmeldung zeigen.
4. Einen reAPI-Auftrag mit dem Link als Referenz schicken (ca. 0,01 $).
5. Prüfen, ob CrowdSec AppSec den Abruf durch reAPI blockiert.

## 9. Vorgaben und Presets

- Standardwerte pro Modell: Kanal, Qualität, Complexity bzw. Denkstufe, Format.
- Ein Preset speichert:
  - Name und Geltung (alle Projekte oder eines)
  - Modell, Kanal und Dienst
  - Format und Größe, bei Video Eingabe, Auflösung und Länge
  - Qualität und Denkstufe bzw. Complexity
  - Anzahl Varianten
  - Text vor und nach dem Prompt
- Beispiele:
  - „Figuren-Sheet“: GPT 2.6 Sunburst, 16:9 QHD, max, neutraler Hintergrund im Text nach dem Prompt.
  - „Startframe 16:9“: GPT 2.6 Sunburst, Full HD, max.
  - „Startframe 9:16“: GPT 2.6 Sunburst, Full HD hoch, max.
  - „Entwurf schnell“: GPT 2.6 Flare, Full HD.
- Presets lassen sich anlegen, duplizieren, umbenennen, sortieren und löschen. Die zuletzt benutzten Einstellungen bleiben erhalten.
- Prompt-Bausteine (z. B. der Stil-Anker aus dem Drehbuch) werden gespeichert und per Klick eingefügt oder herausgenommen.

## 10. Dateinamen

- Das Feld zeigt den Namen ohne Endung. Die Endung der Datei bleibt.
- Der Vorschlag folgt dem zuletzt gespeicherten Namen des Projekts: `boat_night_v2` → `boat_night_v3`, mit der nächsten freien Nummer im gewählten Ordner.
- Was hinter der Nummer steht, zählt als vergeben und wird nicht übernommen.
- Überschrieben wird nie. Ist ein Name vergeben, trägt die App den nächsten freien ein.

## 11. Kosten und Kontrolle

- Den Preis vor dem Senden anzeigen. Die App fragt ihn mit genau den Eingaben des Auftrags über das MCP-Tool `estimate_cost` ab. Bei Varianten (mehrere Aufträge oder `n`) wird der Gesamtpreis angezeigt.
- Das Menü „Dienst“ zeigt nur eingeschaltete Dienste mit Schlüssel. Statt eines Preises steht dort der Grund, wenn ein Dienst den Auftrag nicht machen kann, z. B. „kein 1080p“ oder „Referenzen: max. 10“.
- Jeder Dienst hat für die Preisabfrage eigene Threads, damit ein hängender Dienst die anderen nicht aufhält. Auf die Preise der nicht gewählten Dienste wartet die Seite höchstens 2 s.
- Die tatsächlichen Kosten aus `usage.credits` nach jedem Auftrag in die JSON-Datei schreiben.
- Guthaben anzeigen, über das MCP-Tool `get_balance`.
- Hintergrund: Die OpenAPI-Spezifikation enthält für Preis und Guthaben keinen REST-Endpunkt (Stand 17.12.2026). Deshalb bekommt die App einen kleinen MCP-Client, siehe Abschnitt 12.
- Kostenübersicht pro Projekt und über alle Projekte. Eine Zeile darunter zählt die Aufträge, deren Kosten nicht vollständig bekannt sind. Der Betrag dort ist nur die Schätzung für den fehlenden Teil.
- Den Button nach dem Klick sperren. Aufträge werden sofort berechnet und dürfen nicht doppelt rausgehen.
- Kein automatisches Wiederholen, außer bei BeatAPI (Abschnitt 20). Fehler mit Meldung anzeigen (z. B. Code 80006 = Inhaltsrichtlinie). `usage.credits` = 0 heißt: erstattet.
- Fehlgeschlagene Aufträge erstattet reAPI automatisch, außer ein Modell dokumentiert, dass eine blockierte Ausgabe trotzdem berechnet wird. Maßgeblich ist immer `usage.credits`.
- Bei Fehlern die `request_id` aus der Antwort anzeigen und ins Protokoll schreiben (für den reAPI-Support).
- reAPI-Credits verfallen nicht (laut reAPI-Doku).
- Ein Auftrag endet meist aus einem dieser Gründe als „Ergebnis unbekannt“ (`unknown`): Die Antwort ging beim Senden verloren, die App wurde beim Senden neu gestartet, der Dienst lehnt die Statusabfrage ab oder nach 30 Minuten (Clips: 2 Stunden) ist kein Endstatus da. Ein unerwarteter Fehler der App endet ebenso. Die App sendet einen solchen Auftrag nie erneut. Fertige Bilder bleiben. „Erneut prüfen“ holt nur die fehlenden und sendet nichts.
- Antwortet beim Senden ein Gateway mit einem Status ab 500, kann die Aufgabe trotzdem bestehen. Als Ablehnung zählt ein solcher Status nur, wenn er vom Dienst selbst kommt:
  - reAPI: mit fünfstelligem Fehlercode
  - kie.ai: nie
  - BeatAPI: mit `code` und `request_id`, außer bei 500
- Bei mehreren Bildern je Auftrag kann höchstens eines unbemerkt berechnet sein, nämlich das, bei dem das Senden abbrach. Die folgenden werden nicht gesendet.

### Tägliche Prüfung der Dienste

- Einmal am Tag (UTC) und nach jeder neuen Version, je Dienst mit Schlüssel und „Aktiv“. Den Lauf startet der erste Seitenaufruf nach dem Anmelden; er läuft im Hintergrund. Ohne Seitenaufruf fragt die App nichts ab. Nach einem Fehler folgt der nächste Versuch frühestens eine Stunde später. Kein Auftrag, keine Kosten.
- reAPI und BeatAPI: entfallene Modelle für Bild und Video, dazu je eingebautem Modell die geänderten Felder des Schemas. Der erste Lauf ist der Vergleichsstand. Neue Modelle meldet die App nur bei reAPI.
- kie.ai hat keine Modellliste. Fehlen alle Preiszeilen eines Modells, gilt es als entfallen.
- Für ein entfallenes Modell und für geänderte Felder warnt „Generieren“, Senden bleibt möglich. Die Warnung zu Feldern entfällt mit „Als gelesen markieren“. Ein neues optionales Feld wird nur in den Einstellungen gemeldet.
- kie.ai: die Preise in `kie/prices.py` gegen die öffentliche Preisliste. Ein geänderter Preis wird in der Datenbank gespeichert (`kie.prices`) und gilt ab der nächsten Schätzung. Nur gemeldet werden die Token-Preise von GPT Image 2.6, ein Preis über dem Dreifachen oder unter einem Drittel des bisher verwendeten und eine Zeile ohne eindeutigen Preis.
- BeatAPI: die Preise in `beatapi/prices.py` gegen die öffentliche Preisliste, mit denselben Regeln (`beatapi.prices`). Token-Preise werden hier übernommen.
- Wortlaut, Vorgabewerte und Reihenfolge in einem Schema zählen nicht. Aus einer Beschreibung zählen nur die Zahlen, weil manche Schemas ihre Grenzen nur dort nennen.
- Fehlt mehr als die Hälfte der bekannten Modelle, Schemas oder Preise, gilt die Antwort als Fehler. Ein einzelnes nicht lesbares Schema wird übergangen.
- Nicht gefunden werden: Grenzen, die ein Schema nicht nennt (Länge und Auflösung bei Kling 4.5 und PixVerse V7), Regeln zwischen Feldern und neue Modelle bei kie.ai und BeatAPI. Hat ein Dienst den letzten Auftrag abgelehnt, weil er das Modell nicht mehr anbietet, warnt „Generieren“.

## 12. reAPI – technische Eckdaten

- Authentifizierung: `Authorization: Bearer <REAPI_API_KEY>`.
- Bilder: `POST /v1/images/generations` liefert eine Task-ID.
- Basis-URL: `https://api.reapi.ai/v1` (bestätigt durch Quickstart, OpenAPI-Spezifikation und reAPI-Skill, 17.12.2026). Eine einzelne ältere Doku-Stelle nennt noch `reapi.ai/api/v1`.
- Status: `GET /v1/tasks/{id}`, laut reAPI alle 1–2 Sekunden abfragen. Status `processing`, `completed`, `failed`.
- Limits: 50 Anfragen pro Sekunde (Abfragen eingerechnet), 100 gleichzeitige Aufträge. Bei HTTP 429 `Retry-After` beachten, sonst exponentiell warten.
- Fehlercodes: `20003` ungültiger Parameterwert, `20004` Modell nicht unterstützt, `30001` Guthaben reicht nicht, `40001` Auftrag nicht gefunden, `50001`/`50002` Limit erreicht (HTTP 429).
- `Idempotency-Key` verhindert keine doppelten Aufträge. Jeder angenommene POST wird berechnet.
- MCP-Endpunkt für Preis, Guthaben, Modelle und Schemas: `https://api.reapi.ai/api/mcp`.
  - Streamable HTTP, zustandslos, genau eine JSON-RPC-Nachricht pro HTTP-Anfrage (keine Batches).
  - Gleicher Schlüssel wie die REST-API: `Authorization: Bearer <REAPI_API_KEY>`.
  - Die App ruft nur `estimate_cost`, `get_balance`, `list_models` und `get_model_schema` auf (`tools/call`). Aufträge laufen weiter über die REST-API, nicht über `submit_task`.
  - Ein einfacher HTTP-Client reicht, ein MCP-SDK ist nicht nötig. Er liest Antworten als JSON und als SSE. `initialize` sendet er nur, wenn der Server es verlangt.
  - Ist der MCP-Endpunkt nicht erreichbar, zeigt die App „Preis unbekannt“ statt eines geratenen Werts.
- Ergebnis: Bild-Adressen in `output.image_urls[]`, Kosten in `usage.credits`.
- Ergebnis-Links sind öffentlich und bleiben etwa 30 Tage. Deshalb sofort herunterladen, und nur von öffentlichen `https`-Adressen, auch nach einer Weiterleitung.
- Doku: https://reapi.ai/docs. Modellseiten: `https://reapi.ai/docs/<modell>`. Schemas und Preise: `https://reapi.ai/models/<slug>/llms.txt`.

## 13. Sprache

- **Oberfläche:** Grundsprache Englisch, umschaltbar auf Deutsch und Türkisch. Sprachdateien z. B. `i18n/en.json`, `de.json`, `tr.json`. Die gewählte Sprache bleibt gespeichert.
- **Code:** Bezeichner, Kommentare, Commit-Messages und README auf Englisch.
- **Bau mit Claude Code:** Die Unterhaltung läuft auf Deutsch.
- **Prompts an die Modelle:** so, wie eingegeben. Rollen stehen in der Schreibweise des Modells davor („Image 1: …“).

## 14. Technik

- Python mit FastAPI, Oberfläche aus Jinja-Vorlagen mit htmx und eigenem JavaScript, Pillow für Zuschnitt und Skalierung, PyAV für Einzelbilder und Daten der Clips, SQLite für Aufträge, Presets, Entwürfe und Einstellungen.
- Konfiguration über `.env`: `HOST_BASE_DIR`, `PUBLIC_BASE_URL`, `WEBTEMP_TTL_MINUTES`. Die Schlüssel und Adressen der Dienste stehen in den Einstellungen der App. Sie liegen im Klartext in der Datenbank, deshalb haben die Datenbank und ihre Kopien die Rechte 600.
- Domain, Pfade und Ordner kommen nur aus der Konfiguration, nichts davon steht fest im Code. So kann jeder das Projekt mit eigener Domain betreiben.
- Öffentliches Repository: Eine `.env.example` liegt im Repo. Die echte `.env` mit den Schlüsseln steht in `.gitignore` und wird nie eingecheckt.
- Eigene Anmeldung (vorerst ein Benutzer, Sitzungen 30 Tage); Authelia bleibt davor.
- Docker-Image mit docker-compose (Volume auf den NAS-Ordner). Für Entwicklung und Test zusätzlich lokal startbar.
- Vor einer Änderung der Datenbank legt die App eine Kopie an. Eine Datenbank einer neueren Version lehnt sie ab und nennt die Kopie, die zurückgelegt werden muss.
- Beim Beenden wartet die App bis zu 4 s auf offene Anfragen und bis zu 4 s auf Aufträge, zusammen höchstens 8 s. Das gilt nicht, solange eine Anfrage auf einen Thread wartet, z. B. auf den Preis eines hängenden Dienstes. Docker beendet den Container dann nach 10 s. Offene Aufträge fragt der nächste Start weiter ab.
- Web-Manifest, damit die Seite als App installiert werden kann.
- Dunkel und ruhig: Hover und kurze Übergänge, nichts Verspieltes.

## 15. Reihenfolge beim Bau

1. Grundgerüst: Einstellungen, Projekte, Ordner, Galerie, Sprachumschaltung, Übergabeordner `webtemp` mit automatischer Löschung.
2. GPT Image 2.6 Sunburst und Flare mit Referenzen, Größenauswahl samt Zuschnitt, Eingang (benennen, speichern), JSON, Kosten.
3. Presets, Standardwerte, Prompt-Bausteine, Rollen je Referenz.
4. Nano Banana 3 und 2.1.
5. Bearbeitung in Etappen („Als Referenz nutzen“).
6. Weitere Modelle (Wunsch vom 18.12.2026), erledigt am 18.12.2026: Alibaba (Qwen Image 3.0 Pro, 3.0, 2.1 und 2, Wan 2.7 Image Pro und Image, Z-Image Pro und Z-Image) und Kuaishou (Kling Image 4). Werte und Messungen in §7.

## 16. Offen

- Test: Kommt reAPI durch Authelia-Ausnahme und CrowdSec an die `webtemp`-Links?
- Welche Pixelgrößen gibt es je Stufe bei Nano Banana? `2k` ist gemessen (§7); `1k`, `4k` und `8k` dokumentiert reAPI nicht, nur mit Testaufträgen klärbar.
- Nur falls Nano Banana Pro (`gemini-3-pro-image-preview`) in den Katalog kommt (derzeit nicht): Liefert es per API wirklich Bilder, und in welchem Format (PNG oder JPEG)? Nur mit Testauftrag klärbar.

Erledigt (18.12.2026):
- Seedream 5.5, 5.0 Pro und Flash sowie MiniMax H3 liefern die angefragte Pixelgröße exakt, alle als PNG; Seedream 5.0 Lite `2K` bei 16:9 liefert 2848×1600 (§7).
- MiniMax: Die Prompt-Verbesserung lässt sich nur ohne Referenzbilder abschalten (§7).

Erledigt (17.12.2026):
- Basis-URL der API: `https://api.reapi.ai/v1`.
- Kostenschätzung per REST: gibt es nicht, nur per MCP (`estimate_cost`).
- Preis und Guthaben: Die App fragt beides direkt am MCP-Endpunkt ab (Abschnitte 11 und 12).
- Schreibweise von `resolution`: bei Nano Banana 3, 2.1 und Pro egal.
- `markup_url` (GPT): Markierungen auf transparenter Ebene für gezielte Bearbeitung (Abschnitt 7).
- `official_fallback` (Pro): nicht dokumentiert, wird nicht genutzt.
- Nano Banana 2.1 liefert JPEG.
- reAPI-Credits verfallen nicht.
- Ergebnis der MCP-Werkzeuge (geprüft über den MCP-Connector): `estimate_cost` liefert `{"credits": 10, "model": …, "usd": 0.01}` für `gpt-image-2.6-sunburst` 1920×1088; bei ungültiger Eingabe `credits: null` mit Hinweis. `get_balance` liefert `{"balance": <Credits>}`.
- Antwortformat der REST-API (OpenAPI): Auftrag anlegen liefert `id`; Status `processing`, `completed` oder `failed`; Bilder in `output.image_urls`, Kosten in `usage.credits`, Fehler unter `error` mit `code` und `message`.

### Nicht gebaut

- Freigabe: Die Datei bekommt `_APPROVED` im Namen (`boat_night_v2_APPROVED.png`), wird schreibgeschützt und nie überschrieben. Eine neue Version bekommt eine neue Nummer.
- Option „Beste Qualität“ bei Nano Banana: immer 4K erzeugen und herunterskalieren. Im Standard-Kanal kosten 1K bis 4K gleich viel.
- Ausweichlösungen für die Bildübergabe, falls ein Dienst nicht an `webtemp` kommt:
  - ImgBB: kostenloser API-Schlüssel, automatische Löschung von 60 Sekunden bis 180 Tagen, bis 32 MB pro Bild.
  - Cloudflare R2: signierte Links mit Ablaufzeit. Zahlungsmittel nötig, Freikontingent reicht.
- Masken (`mask_url`) und Markierungen (`markup_url`) für die Bearbeitung einzelner Bereiche (Abschnitt 7).
- Hochrechnen vorhandener Bilder mit Nano Banana 3: `task: upscale` vergrößert 1–14 Bilder auf 2K, 4K oder 8K.
- Hochrechnen von Clips aus Muse Video auf 1080p.
- Video- und Audio-Referenzen für Clips.
- Zielordner und Namensschema im Preset.

## 17. Quellen für den Bau mit Claude Code

### Von reAPI

- **reAPI-MCP in Claude Code einbinden** (Modelle, Schemas und Kostenschätzung direkt abrufbar):
  `claude mcp add --transport http reapi https://api.reapi.ai/api/mcp --header "Authorization: Bearer <REAPI_API_KEY>"`
  - Stand 17.12.2026: In den Cloud-Sitzungen von Claude Code ist der MCP bereits als Connector verbunden. Der Befehl wird nur für ein lokales Claude Code gebraucht. Den Schlüssel dort nur lokal eintragen, nie ins Repository.
- **Agent-Skill von reAPI:** `npx skills add https://reapi.ai` (Index: https://reapi.ai/.well-known/agent-skills/index.json)
  - Stand 17.12.2026: Liegt im Repository unter `.claude/skills/reapi-api/SKILL.md`, Prüfsumme gleich dem veröffentlichten Index.
- **OpenAPI-Spezifikation:** https://api.reapi.ai/openapi.json
- **Übersicht aller Modelle und Seiten:** https://reapi.ai/llms.txt
- **Komplette Doku in einer Datei:** https://reapi.ai/llms-full.txt
- **Pro Modell Parameter, Preise und Beispiele:** `https://reapi.ai/models/<slug>/llms.txt`
- **Jede Doku-Seite als Markdown:** `https://reapi.ai/docs/<seite>.md`, z. B. `/docs/api/tasks.md`
- **Leitfaden für Agenten:** https://reapi.ai/docs/api/agents
  - Limits: 50 Anfragen pro Sekunde, 100 gleichzeitige Aufträge. Bei HTTP 429 `Retry-After` beachten.
  - Aufträge sind nicht idempotent. Ist eine Antwort verloren gegangen, vor einem neuen Versuch erst Auftragsliste oder Guthaben prüfen.
- **Praxisbeispiel mit Referenzbildern:** https://reapi.ai/blog/product-photography-api-guide

### Andere Projekte auf GitHub

- `vivid-allusion/engine-reapi`: reAPI-Anbindung für Seedance, Modelle als TOML-Dateien beschrieben.
- `Hansora-ai/real-web`, Pull Request #363: reAPI-Anbindung mit Reservieren, Absenden und Erstattung bei Ablehnung.
- Beide sind auf Video ausgelegt. Sie taugen nur als Muster für Ablauf und Fehlerbehandlung.

### Verwechslungsgefahr

- reapi.com ist ein anderes Unternehmen (API-Testing).
- Die npm-Pakete `reapi` und `@reapi/...` stammen nicht erkennbar von reAPI.ai.
- Das in reAPIs Übersicht erwähnte JS-SDK `reapi-sdk` war auf npm nicht auffindbar. Für Python ist es ohnehin unnötig: Die API ist einfaches HTTP.

## 18. kie.ai

Entwurf und Abgleich: [docs/superpowers/specs/2026-12-21-second-service-kie-design.md](superpowers/specs/2026-12-21-second-service-kie-design.md).

### Technische Eckdaten

- Absenden: `POST https://api.kie.ai/api/v1/jobs/createTask` mit `model` und `input`. Status: `GET /api/v1/jobs/recordInfo?taskId=…`, alle 5 Sekunden. Guthaben: `GET /api/v1/chat/credit`.
- Fehler kommen auch mit HTTP 200; maßgeblich ist `code` im Antworttext.
- Limit: 20 neue Aufgaben je 10 Sekunden.
- 1 Credit = 0,005 $. Preise vor dem Senden stehen als Tabelle in `kie/prices.py`, geänderte übernimmt die tägliche Prüfung; abgerechnet wird nach `creditsConsumed`.
- Referenzen gehen wie bei reAPI als Links aus `webtemp` hinaus.

### Modelle

23 der 27 Bildmodelle und 10 der 14 Videomodelle, einzeln in der README unter „Models“. Bei den Bildmodellen fehlen FLUX 3.1 Image, MiniMax H3 Highspeed, Muse Image 2 und Z-Image Pro. Grenzen und Einstellungen zeigt die App unter „i“.

Testaufträge vom 21.12.2026 (39 Aufgaben, 236,16 Credits = 1,18 $). Alle Aufgaben kamen an, die Schätzung stimmte bis auf ±0,1 Credits bei GPT Image 2.6.

| Modell | angefragt | geliefert |
|---|---|---|
| GPT Image 2.6 | 16:9 1K / 2K / 4K | 1536×864 / 2048×1152 / 3840×2160 |
| GPT Image 2.5 | 16:9 1K / 2K | 1672×941 / 2736×1536 |
| GPT Image 2 | 9:16 1K / 16:9 2K / 1:1 2K | 941×1672 / 2560×1440 / 2048×2048 |
| Nano Banana 3 / 2.1 | 16:9 2K | 2720×1530 / 2752×1536 |
| Nano Banana 2 Lite | 16:9 | 1376×768 JPEG |
| Seedream 5.5 | 16:9 1.5K | 2048×1152 |
| Seedream 5.0 Pro / Flash / Lite | 16:9, Stufe für Full HD | 2720×1530 / 2816×1584 / 2848×1600 |
| MiniMax H3 | 1920×1080 | 1920×1080 |
| Qwen Image 3.0 / 2.1 / 2 | 16:9, Stufe für Full HD | 2688×1536 / 2752×1536 / 2688×1536 |
| Wan 2.7 / Pro | 16:9 2K / 4K | 2560×1440 / 3840×2160 |
| Z-Image | 16:9 | 1280×720 |
| Kling Image 4 | 16:9 2k | 2720×1536 |

- Wan 2.7 beachtet das Seitenverhältnis auch mit Referenzen, obwohl die Doku es ausschließt. Ohne die Angabe übernimmt das Bild die Form der Referenz.
- MiniMax H3 nimmt „Prompt-Verbesserung“ mit „off“ auch mit Referenzen.
- Kling Image 4 nutzt Referenzen ohne `@Image1` im Prompt.
- Qwen Image 2 nimmt die Referenz an (Testauftrag vom 25.12.2026).
- Offen: Kommt kie.ai durch CrowdSec und Authelia an die `webtemp`-Links? Das zeigt nur ein Auftrag mit Referenz auf dem eigenen Server.

## 19. Video und FLUX

Entwurf: [docs/superpowers/specs/2026-12-22-video-design.md](superpowers/specs/2026-12-22-video-design.md). Welcher Dienst welches Modell hat, steht in der README unter „Models“. Längen und Grenzen zeigt die App.

- Ergebnisse landen in `Inbox/`. Beim Speichern ist für Bilder der Referenzordner vorgeschlagen, für Clips `Shots`.
- Ein Frame aus einem Clip wird als PNG gespeichert: als nächster Startframe im Referenzordner, sonst in `Images/`. Das geht bei jeder Größe, das PNG hat die Größe des Clips.
- Die Länge ist auf 45 s begrenzt, auch bei Modellen, die mehr können.
- Zeitangaben im Prompt stellen die Länge ein. Bietet das Modell sie nicht an, gilt die nächstlängere. Eine von Hand gewählte Länge bleibt, bis sich die Zeitangaben ändern.
- Vor jedem Videoauftrag fragt ein Dialog mit dem Preis nach.
- „Clip verlängern“ in der Großansicht öffnet „Generieren“ mit dem Clip als Quelle. Er steht statt der Bilder in der Karte und geht wie sie als Link aus `webtemp` hinaus. Das Seitenverhältnis folgt der Quelle.

Testaufträge vom 21.12.2026, kürzeste Längen. Die Berechnung stimmt mit der Schätzung überein; Kling bei reAPI lag 2 Credits darunter.

| Modell | Dienst | angefragt | geliefert | Preis |
|---|---|---|---|---|
| FLUX 3 Image | reAPI | 16:9, `1k` | 1360×768 PNG | 0,047 $ |
| FLUX.2 Pro | reAPI | 1280×720 | 1280×720 PNG | 0,028 $ |
| FLUX.2 Pro | kie.ai | 16:9 1K | 1344×768 | 0,025 $ |
| FLUX 3 Klein | kie.ai | 16:9 1K | 1360×768 | 0,008 $ |
| Kling 4.5 Preview | reAPI | 480p, 3 s, Startframe | 848×480 mit Ton | 0,160 $ |
| Kling 4.5 Preview | kie.ai | 480p, 3 s, Start- und Endframe | 848×480 mit Ton | 0,132 $ |
| PixVerse V6 | reAPI | 360p, 1 s, nur Prompt | 640×360 | 0,019 $ |
| PixVerse V6 | kie.ai | 360p, 1 s, nur Prompt / Start- und Endframe | 640×360 | je 0,020 $ |
| HappyWan | reAPI | 480p, 2 s, Startframe / 1 Referenz | 854×480 | je 0,085 $ |
| HappyWan | kie.ai | 480p, 2 s, Startframe | 854×480 | 0,100 $ |
| PixVerse V7 | reAPI | 480p, 3 s, 1 Referenz | 854×480 | 0,098 $ |
| Seedance 2.5 pr | reAPI | 480p, 4 s, Startframe | 854×480 | 0,390 $ |
| FLUX 3 Video | reAPI | 720p, 5 s, Startframe | 1280×704 | 0,782 $ |
| Veo 3.1 Lite | kie.ai | 720p, 4 s, Startframe | 1280×720 mit Ton | 0,150 $ |

- Alle Clips kamen als MP4 mit H.264 und 24 Bildern je Sekunde.
- HappyWan bei reAPI nimmt Bilder nur über die Liste `media`. Die Felder `first_frame_url` und `reference_image_urls` aus der `llms.txt` nimmt die API ohne Fehler an und ignoriert sie.
- Ohne Testauftrag, nur nach Doku und Schema: PixVerse V7 bei kie.ai, HappyWan Prime, Seedance 2.6, Veo 3.1 bei reAPI, die Stufen mit H.265 bei HappyWan Prime und Seedance.
- Veo 3.1 bei reAPI liefert laut Doku ohne Ton. Veo 3.1 Quality ist ungetestet (4,95 $ je Clip); ein Test ist nicht geplant (Entscheidung vom 22.12.2026).

Testauftrag vom 25.12.2026: FLUX 3.1 Image bei reAPI, `size: "1920x1080"` mit `output_format: png`, lieferte 1920×1080 PNG für 0,047 $.

Testaufträge vom 22.12.2026 zu Muse, Vidu und Grok, zusammen 2,68 $. Die Berechnung entspricht der Schätzung.

| Modell | Dienst | angefragt | geliefert | Preis |
|---|---|---|---|---|
| Muse Image 2 | reAPI | 9:16 `1K`, nur Text / 1 Referenz | 720×1280 WebP | je 0,005 $ |
| Muse Image 2 | reAPI | `2K`: 4:3 nur Text / 16:9 mit 2 Referenzen | 2304×1728 / 2560×1440 WebP | je 0,008 $ |
| Muse Image 2 | reAPI | `1024x768` / `1920x1088` mit 1 Referenz | wie bestellt | 0,005 / 0,008 $ |
| Muse Video 2 | reAPI | 4 s, Start- und Endframe 9:16 / 2 Referenzen, 3:2 | 720×1280 / 960×640 mit Ton | je 0,044 $ |
| Muse Video 2 | kie.ai | 4 s, 2 Referenzen, 1:1 | 720×720 mit Ton | 0,120 $ |
| Vidu Q4 | reAPI | 540p, 3 s, 1 Referenz, 9:16, ohne Ton | 528×960 | 0,159 $ |
| Vidu Q4 | kie.ai | 540p, 3 s, Startframe 9:16 | 540×960 mit Ton | 0,108 $ |
| Vidu Q4 | kie.ai | 540p, 3 s, 2 Referenzen, 1:1, ohne Ton | 720×720 | 0,108 $ |
| Vidu Q4 | kie.ai | 3 s, Startframe 4:3, 1080p / 2K / 4K | 1664×1246 / 2216×1660 / 3324×2492 | 0,288 / 0,456 / 0,936 $ |
| Grok 1.5 `official` | reAPI | 480p, 6 s, Startframe 9:16, 16:9, ohne Ton | 384×736 mit Ton | 0,240 $ |
| Grok 1.5 | kie.ai | 480p, 1 s, nur Text, 3:2 | 672×448 | 0,012 $ |
| Grok 1.5 | kie.ai | 480p, 1 s, Startframe 9:16 | 384×736 | 0,012 $ |
| Grok 1.5 | kie.ai | 480p, Start- und Endframe, 1 s / 3 s | 416×752 | 0,012 / 0,036 $ |
| Grok 1.5 | kie.ai | 480p, 1 s, 1 Referenz 9:16, 16:9 | 416×752 | 0,012 $ |
| Grok 1.5 | kie.ai | 1080p, 1 s, 1 Bild 4:3 | 1664×1248 mit Ton | 0,040 $ |

- Vidu Q4 kommt in 2K und 4K als H.265 (Main 10, `hvc1`), in 1080p als H.264.
- Die Clips von Grok tragen das Titelbild als zweite Videospur (MJPEG).
- Grok bei kie.ai: `image_urls` ist entgegen der Doku kein Pflichtfeld und wirkt als Referenz, nicht als Startframe. Das Seitenverhältnis gilt nur ohne Bild. 1080p geht mit einem Bild, mit Start- und Endframe lehnt der Dienst es ab (Fehler 400, 0 Credits). In 1 s wird das Endframe nicht erreicht, in 3 s schon.
- Grok `official` bei reAPI: Die Form folgt dem Startframe, was `aspect_ratio` auch sagt; `audio: false` bleibt ohne Wirkung.
- Vidu Q4 bei reAPI: Ein einzelnes Bild in `image_urls` gilt als Startframe. Als Referenz braucht es in `image_with_roles` die Rolle `reference_image`.
- Ohne Testauftrag: Startframe von Vidu Q4 bei reAPI, Startframe allein und nur Text bei Muse Video 2, Grok in 720p.

Gemini Omni 1.2 Flash, Testaufträge vom 23.12.2026, je 3 s, mit Ton:

| Dienst | angefragt | geliefert | Preis |
|---|---|---|---|
| reAPI | 360p, 1 Bild in `image_urls`, ohne / mit `omni_reference_task_type: "reference"` | 640×360, Bild ist Startframe / Referenz | je 0,063 $ |
| kie.ai | 360p, Start- und Endframe 9:16, bestellt 16:9 | 640×360, Frames beschnitten | 0,060 $ |
| kie.ai | 1080p, 2 Referenzen, 9:16 | 1080×1920 | 0,150 $ |
| BeatAPI | 720p, 2 Referenzen, 9:16 | 720×1280 | 0,147 $ |

- Muse Video 2 bei reAPI: 4 s von 720p auf 1080p hochgerechnet kosten 0,017 $, die Kanten sind sichtbar schärfer.

### Clips verlängern

Testaufträge vom 01.01.2027 mit Muse Video 2, Quelle und Ergebnis je 4 s in 720p mit Ton, in 16:9 und 9:16.

| Dienst | Felder | geliefert | Preis |
|---|---|---|---|
| reAPI | `generation_type: extend`, `previous_video` | nur der neue Teil | 0,040 $ |
| kie.ai | `previous_video` | nur der neue Teil | 24 Credits, 0,120 $ |
| BeatAPI | `task_type: extend`, `reference_videos` | nur der neue Teil | 0,040 $ |

- Der erste Frame der Fortsetzung gleicht dem letzten der Quelle. Person, Kleidung, Raum und Licht blieben dabei gleich.
- reAPI ignoriert `previous_video` ohne Fehler, wenn der Prompt den Clip nicht als `@Video1` nennt, und liefert einen Clip ohne Bezug zur Quelle. Die App stellt deshalb einen Satz mit dem Namen voran.
- Größe der Quelle nach Doku: reAPI 40 MiB, BeatAPI 50 MB. kie.ai nennt keine Grenze.

## 20. BeatAPI

Entwurf: [docs/superpowers/specs/2026-12-23-0.19.0-design.md](superpowers/specs/2026-12-23-0.19.0-design.md).

### Technische Eckdaten

- Absenden: `POST https://api.beatapi.io/v1/images/tasks` und `/v1/videos/tasks`, `model` und Felder flach nebeneinander. Status: `GET /v1/tasks/{id}`, alle 5 Sekunden. Guthaben: `GET /v1/usage`.
- 1 Credit = 1 $. Preise vor dem Senden stehen in `beatapi/prices.py`, geänderte übernimmt die tägliche Prüfung; abgerechnet wird nach `usage.credits_settled`.
- Jedes Absenden trägt einen eigenen `Idempotency-Key`. Geht die Antwort verloren, fragt die App mit demselben Schlüssel und denselben Bytes bis zu 3 Minuten lang nach. Drei Anfragen mit demselben Schlüssel ergaben eine Aufgabe und eine Abbuchung (gemessen am 23.12.2026).
- Antwortet BeatAPI mit 500, kann die Aufgabe bestehen. Gespeichert werden unter dem Schlüssel nur Antworten mit 2xx, deshalb endet der Auftrag ohne Wiederholung als `unknown`.
- Limit: neue Aufgaben je Minute, gemessen 10. Darüber kommt 429 mit `Retry-After`, die App wartet so lange.
- Ergebnisse sind mindestens 72 Stunden abrufbar. Referenzen gehen als Links aus `webtemp` hinaus.

### Modelle

16 der 27 Bildmodelle und 9 der 14 Videomodelle. Welche es sind, steht in der README unter „Models“. Grenzen und Einstellungen zeigt die App unter „i“.

Testaufträge vom 23.12.2026. Die Abrechnung entspricht der Schätzung.

| Modell | angefragt | geliefert | Preis |
|---|---|---|---|
| GPT Image 2.5 Flare | 1920×1088 | 1920×1088 | 0,013 $ |
| GPT Image 2.6 Sunburst `official` | 1408×480, `max` | wie bestellt, 2.120 Tokens | 0,051 $ |
| Seedream 5.5 `official` | 16:9 1.5K | 2048×1152 | 0,015 $ |
| Muse Image 2 | 4:3 | 1792×1344 WebP | 0,008 $ |
| Muse Video 2 | 4 s, 11 Referenzen, ohne Ton | 720×720 | 0,040 $ |
| Grok 1.5 | 480p, 1 s, 2 Referenzen | 480×480 mit Ton | 0,025 $ |
| PixVerse V7 | 480p, 4 s, Referenzen | 480×854 mit Ton | 0,135 $ |
| HappyWan | 480p, 4 s, Start- und Endframe | 480×854 mit Ton | 0,141 $ |
| Kling 4.5 Preview | 480p, 4 s, Startframe 9:16 | 480×848 mit Ton | 0,196 $ |
| Veo 3.1 Fast | 720p, 8 s, 2 Referenzen | 720×1280 mit Ton | 0,300 $ |

- GPT Image zum Festpreis nimmt seit dem 25.12.2026 keine Pixelgrößen mehr an, nur Seitenverhältnis und Stufe, dazu höchstens 10 Referenzen. Testaufträge vom 25.12.2026 mit GPT Image 2.6 Sunburst in 16:9: `1K` lieferte 1672×941, `4K` 3840×2160 mit mehr Detail. `1K` reicht für HD, nicht für Full HD. `2K` kostet so viel wie `4K` und wird nicht gesendet.
- Kling 4.5 folgt ohne `aspect_ratio` der Form des Startframes. 480p geht nur mit `draft: true`. Referenzen (bis 9, im Prompt `@Image1`) gehen nicht zusammen mit Frames; ohne Testauftrag, nach Doku und Schema vom 01.01.2027.
- Ohne Testauftrag, nur nach Doku und Schema: GPT Image 2, GPT Image 2.5 Sunburst, GPT Image 2.6 Flare, Seedream 5.5 in `standard`, Nano Banana, MiniMax H3, Qwen Image 2.1, Kling Image 4, Seedream 5.0, Seedance, HappyWan Prime und die Stufen über 720p.
