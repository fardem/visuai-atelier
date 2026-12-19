# Umbenennen in der großen Ansicht, Ordnerliste bei „Keep“ – Entwurf (kurz), Teil von 0.12.1

**Wunsch (Nutzer, 19.12.2026):** „name auch in groß ändern können.“
„wenn ich im inbox auf keep drücke kann ich ja ändern. dann aber möchte ich nur auf den feld wo der ordner angezeigt wird klicken und dann sollen die anderen ordner direkt anwählbar sein statt dass ich erst anfange zu tippen“.
Zum Vorschlag unten: „Ja in 0.12.1“.

## Befund (0.12.0)

- Umbenennen gibt es nur über das Stift-Symbol auf der Galerie-Kachel und den Dialog „Rename“ (`POST /projects/{name}/gallery/rename`, danach Weiterleitung auf die Galerie).
- Die große Ansicht (`lightbox.js`, Details aus `_details.html`) zeigt den Namen nur an.
- Das Ordnerfeld bei „Keep“ ist ein `<input list=…>` mit `<datalist>`. Der Browser zeigt die Liste erst beim Tippen und filtert sie nach dem Feldinhalt. Steht schon ein Ordner im Feld, sieht man nur diesen.
- `save_result` legt einen eingetippten neuen Ordner an.

## Ansätze

- **Ordnerfeld:** `<select>` mit allen Ordnern (kein neuer Ordner mehr möglich), Chip mit Liste plus Eintrag „Neuer Ordner …“ (zwei Schritte für einen neuen Ordner), oder **Eingabefeld mit eigener Liste**, die beim Klick alle Ordner zeigt und beim Tippen filtert. Gewählt: das Eingabefeld mit eigener Liste. Klick genügt, Tippen bleibt möglich.
- **Umbenennen:** eigener Dialog über der großen Ansicht oder **Feld an Ort und Stelle im Detailbereich**. Gewählt: an Ort und Stelle, ohne zweite Ebene.

## Verhalten

### Umbenennen in der großen Ansicht

- Angeboten, wenn das Bild in einem Ordner liegt, den die Galerie verwaltet: nicht im Eingang, nicht im Papierkorb, nicht in versteckten Ordnern. Das betrifft Galerie, Bibliothek auf „Generieren“ und Auftragsseite.
- Neben dem Namen im Detailbereich steht ein Stift-Symbol (Titel „Rename“). Ein Klick zeigt ein Feld mit dem Namen ohne Endung, „Rename“ und „Cancel“. Der Text im Feld ist markiert.
- Enter oder „Rename“ speichert, Esc oder „Cancel“ bricht ab. Esc schließt dabei nicht die große Ansicht.
- Es gelten die Regeln von `rename_image`: Die Endung bleibt, Namensregeln wie bei Ordnern, ein vergebener Name wird abgelehnt. Die Meldung steht unter dem Feld.
- Die Route `POST /projects/{name}/gallery/rename` antwortet bei `Accept: application/json` mit `{"name": …, "path": …}`, bei Fehlern mit `{"error": …}` und dem Status wie heute.
- Nach dem Speichern bleibt die große Ansicht auf dem Bild. Bild, Download und Details nennen den neuen Namen. Ereignis `lightbox:renamed` mit `old` und `path`.
- Galerie: `#gallery-results` wird neu geladen. Generieren: Die Bibliothek wird neu geladen; eine gewählte Referenz mit dem alten Pfad bekommt den neuen und behält ihren Platz. Auftragsseite: `#job-status` wird neu geladen, wie nach „Undo“.

### Ordnerliste bei „Keep“

- Das Feld behält `name="target"` und die Vorschläge für den Dateinamen. Statt `list=` trägt es `data-combobox="<id der datalist>"`. Die Ordner stehen weiter in der `<datalist>`.
- Klick oder Fokus öffnet eine Liste aller Ordner im Stil der Chip-Panels. Der Ordner im Feld ist markiert.
- Tippen filtert die Liste (Teilstring, ohne Groß-/Kleinschreibung). Ein neuer Pfad bleibt möglich.
- ↓/↑ wählen, Enter übernimmt, Esc schließt nur die Liste. Ein Klick auf einen Ordner übernimmt ihn und löst die Vorschlagsabfrage aus (`input`-Ereignis).
- Gilt überall, wo `_keep_form.html` steht: Eingangsseite und große Ansicht eines Bildes aus dem Eingang. Der Code steht in `ui.js`, das jede Seite lädt.

## Meine Entscheidungen (vom Nutzer nicht festgelegt)

Feld an Ort und Stelle statt Dialog. Eingabefeld mit eigener Liste statt `<select>`. Umbenennen in jedem verwalteten Ordner, unabhängig von der Seite. Nach dem Umbenennen werden die Kacheln der Seite neu geladen statt einzeln angepasst.
