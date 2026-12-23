# Sammelliste für 0.20.0

Stand: 23.12.2026. Es wird nur gesammelt. Gebaut wird erst nach Freigabe.

## Fehler

### 1. „Generieren“, Menü „Dienst“: Dienst ohne Schlüssel oder ausgeschaltet

- Heute: Der Dienst steht grau im Menü, statt des Preises steht dort „kein Schlüssel oder aus“.
- Gewünscht: entweder Preis und Hinweis, dass er aus ist, oder den Dienst dort nicht zeigen.
- Vorschlag: nicht zeigen. Er lässt sich dort nicht wählen.
- Stelle: `web/templates/_model_row.html`. `generate.js` liest die angebotenen Dienste aus den Einträgen des Menüs. `preset_values.js` und
  `entries.js` brauchen auch die ausgeblendeten.

### 2. „Generieren“, Menü „Dienst“: langer Text unter den Diensten

- Heute: fünf bis sechs Zeilen über Vorauswahl und Dauer einer Änderung (`generate.service_hint`).
- Gewünscht: Der Text ist an dieser Stelle zu lang und wird nicht gelesen.
- Vorschlag: streichen. Die README beschreibt das Verhalten.

### 3. Eingang: Dateiendung im Feld „Dateiname“

- Heute: Im Feld steht der ganze Name, zum Beispiel `name_v1.png`. Die Endung lässt sich ändern. Aus `name_v1.jpg` wird dann `name_v1.jpg.png`.
- Gewünscht: Im Feld steht nur der Name. Die Endung lässt sich nicht ändern.
- Stelle: `web/templates/inbox.html`, `web/templates/_keep_form.html`, `inbox.py` (`_with_extension`). Beim Umbenennen in der Großansicht der
  Galerie steht die Endung schon heute nicht im Feld.

## Änderungen

### 4. Projekt umbenennen

- Heute: Ein Projekt lässt sich anlegen, aber nicht umbenennen.
- Gewünscht: Der Projektname lässt sich ändern.
- Betroffen: der Ordner des Projekts und die Tabellen mit dem Projektnamen (Aufträge, Papierkorb, Presets, Bausteine, Rollen, Entwürfe).

### 5. „Generieren“, Menü „Dienst“: Grund statt Strich

- Heute: Ein Strich steht auch dann, wenn der Dienst die gewählte Auflösung oder Länge nicht hat, zum Beispiel Grok in 1080p bei reAPI.
- Gewünscht: Dort steht der Grund, zum Beispiel „kein 1080p“.
- Stelle: `web/generate.py` (`estimate_payloads` mit `exact`), `web/templates/_price.html`.

### 6. „Einstellungen“ und Galerie: Dateiarten je Ordner

- Heute: Hochladen lassen sich nur Bilder (PNG, JPEG, WebP) und Clips (MP4, MOV). Andere Dateien weist die App ab. Liegen sie schon auf der NAS
  im Ordner, zeigt die Galerie sie nicht.
- Gewünscht: Fast jede Datei lässt sich hochladen, auch Audio, Text, SRT, DOCX, SVG und ZIP. Der Projektordner ist zugleich der Projektordner
  für DaVinci und enthält deshalb auch solche Dateien.
- Gewünscht in den „Einstellungen“: Ein Ordner bekommt die Funktion „Dateiablage“ mit den Dateiarten, die er annimmt. Der Name des Ordners ist
  frei, „Assets“ ist schon vergeben, zum Beispiel „Extras“.

  | Dateiart | Dateien | Beim Öffnen |
  |---|---|---|
  | Bild | PNG, JPEG, WebP | Großansicht wie heute |
  | Video | MP4, MOV | Großansicht wie heute |
  | Audio | WAV, MP3, FLAC, M4A, AIFF | abspielen |
  | Textdateien | TXT, SRT, MD, PDF | einfache Ansicht, PDF im Browser |
  | Sonstige Dateien | jede Datei | ohne Ansicht nur herunterladen, zum Beispiel DOCX, SVG, ZIP |

- Ein Ordner nimmt nur die gewählten Dateiarten an. „Sonstige Dateien“ nimmt alles an.
- Stelle: `web/uploads.py` (`media_extension`), `web/gallery_actions.py` (`upload`), `gallery.py` (`is_media_name`), `fileops.py`
  (`_is_plain_image`), Karte mit Ordnervorlage und Reihenfolge der Ordner.
- Offen:
  - Ordner ohne „Dateiablage“? Vorschlag: Bild und Video in der Galerie wie heute.
  - Gilt die Auswahl auch beim Verschieben? Vorschlag: ja, mit Meldung.
  - Eine Datei liegt über die NAS im Ordner und passt nicht zur Auswahl? Vorschlag: trotzdem zeigen.
  - Gilt die Auswahl für Unterordner? Vorschlag: ja, wie die Reihenfolge der Ordner.
  - Reicht die Grenze `UPLOAD_MAX_MB` (200 MB je Upload, alle Dateien zusammen) für ZIP und lange WAV? Der Wert lässt sich in `.env` erhöhen.

### 7. Galerie: Ansicht „Dateiablage“

- Gewünscht: eine Ansicht wie der Block „Dateien“ in Kriterion. Sie gilt nur für Ordner mit der Funktion „Dateiablage“.
- Entschieden: keine Anbindung an Euro-Office oder einen anderen Document Server, keine Vorschau von DOCX.
- Vorlage: Kriterion 0.62.3, `manual-de.md`, Abschnitt „Tags, Dateien, Links“; `public/app.js` (`filePreview`), `attachments.js` (`setHeader`).
- Vorschlag, aus Kriterion übernehmen:
  - Umschalter „Kacheln“ und „Liste“. Die Kachel zeigt Vorschaubild oder Endung, darunter Name und Größe.
  - Die Liste hat die Spalten Name, Typ, Größe und Datum. Ein Klick auf die Spalte sortiert.
  - Ein Klick auf eine Datei öffnet die Ansicht, bei Dateien ohne Ansicht das Menü. Ein Klick lädt nie herunter.
  - Menü je Datei: Öffnen, Herunterladen, Umbenennen ohne Endung, Verschieben, Löschen.
- Vorschlag, nicht übernehmen: Wellenform und Pegel bei Audio, Proxys für Videos, Upload in Stücken, Bearbeiten und vorige Fassung.
- Zu beachten:
  - Der Typ richtet sich nach der Endung. Im Browser öffnen sich nur Dateiarten aus einer festen Liste, alles andere kommt als Download.
  - SVG kann Skripte enthalten und bleibt deshalb Download. Text, SRT und MD erscheinen als reiner Text, nie als HTML.
  - PDF öffnet in einem neuen Tab: `PAGE_HEADERS` in `web/deps.py` verbietet das Einbetten in die Seite.
  - AIFF spielt nur Safari ab, in den anderen Browsern bleibt das Herunterladen.
