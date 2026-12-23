# Sammelliste nach 0.19.0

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
