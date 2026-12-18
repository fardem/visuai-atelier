# Löschen in der Galerie – Entwurf (kurz)

**Wunsch (Nutzer, 17./18.12.2026):** „im galerie muss es auch ein löschen knopf geben..“, dann „Nicht endgültig. Ein Papierkorb der nach 30 Tagen automatisch löscht“.

## Ziel

Bilder in der Galerie löschen können, ohne dass ein Fehlgriff sofort endgültig ist. Gelöschtes verschwindet aus der App, bleibt 30 Tage auf dem NAS und wird dann von selbst entfernt.

## Ansätze

- **Endgültig mit Rückfrage:** am einfachsten, aber ein Fehlgriff ist verloren (bei Uploads gibt es keine Kopie; der SMB-Papierkorb greift bei Löschungen aus dem Container nicht). Verworfen.
- **Versteckter Papierkorb im Projekt, nach 30 Tagen automatisch geleert:** gewählt vom Nutzer.
- **Papierkorb als eigene Seite mit Wiederherstellen:** mehr Oberfläche; nicht verlangt. Später möglich.

## Verhalten

- Unter jedem Bild neben **Download** ein Knopf **Delete**; in der Leiste unten **Delete selected** für die angehakten Bilder (dieselben Häkchen wie beim Verschieben). Vor dem Löschen eine Rückfrage im Browser („Move F1.png to the trash?“, „Move 3 images to the trash?“).
- Gelöscht wird in einen Tagesordner im Projekt: `<Projekt>/_trash/2026-12-18/<Ordnerpfad>/<Datei>`. Der Ordnerpfad bleibt erhalten, damit man weiß, wohin es zurückgehört. Nichts wird überschrieben (`F1-2.png`, wie überall).
- Die Beschreibung (`_meta/<Name>.json`) geht mit, in `_trash/<Tag>/_meta/`, benannt nach dem Bild im Papierkorb. Ihr Inhalt bleibt unverändert (saved_path nennt weiter den alten Ort).
- Das Rohbild in `_original` bleibt, wie beim Verwerfen im Eingang.
- Der Ergebnis-Eintrag in der Datenbank bekommt den Status `deleted` (saved_path leer, meta_path zeigt in den Papierkorb). Die Auftragsseite zeigt das Bild dann nicht mehr. Keine Schemaänderung (Status ist freier Text).
- Die stündliche Aufräumrunde löscht in jedem Projekt Tagesordner unter `_trash`, die älter als `TRASH_DAYS` Tage sind (Ordnername `JJJJ-MM-TT`, UTC). Andere Dateien und Ordner im Papierkorb bleiben unberührt; Verknüpfungen werden nie verfolgt.
- Wiederherstellen: siehe „Papierkorb wie Kriterion“ unten; von Hand über die Freigabe geht es weiterhin.
- Inbox bleibt bei „Discard“. Ordner löschen gehört nicht dazu.

## Papierkorb wie Kriterion (Nutzer, 18.12.2026)

Nutzer: „Also kriterion hatt das anders gelöst.“, dann nach dem Vorschlag „Mit Symbolen die über das Bild erscheinen. Auch das download button.“

Vorbild Kriterion (`fardem/kriterion`, Code gelesen): Papierkorb in der App sichtbar, Liste der Löschungen der letzten 30 Tage mit Löschdatum und Resttagen, je Zeile „Wiederherstellen“ (an den alten Ort, fehlender Ordner wird neu angelegt) und „Endgültig löschen“; Löschungen stehen in der Datenbank; Aufräumen beim Start und stündlich; Rückfrage als eigener Dialog mit rotem Knopf und Fokus auf „Abbrechen“; Symbole oben rechts über dem Bild, mit Maus erst beim Darüberfahren, ohne Maus immer sichtbar; Papierkorb-Symbol wird beim Darüberfahren rot.

Für Visu.AI Atelier:

- **Tabelle `trash`** (neue Migration): je gelöschtem Bild Projekt, alter Pfad, Pfad im Papierkorb, Beschreibung vorher/im Papierkorb, Ergebnis-Eintrag, Löschzeit. Die Dateien bleiben in `_trash/<Tag>/…` auf dem NAS.
- **Seite Papierkorb** je Projekt (`/projects/<Projekt>/trash`), verlinkt in der Galerie mit Anzahl. Kacheln mit Vorschau, Name, Herkunftsordner, Löschdatum, verbleibende Tage; neueste zuerst. Einträge, deren Datei über die Freigabe entfernt wurde, fallen beim Anzeigen weg.
- **Wiederherstellen**: Bild zurück in seinen alten Ordner (fehlt er, wird er angelegt), alter Name, bei Belegung `-2`; Beschreibung zurück nach `_meta` (saved_path auf den neuen Namen); Ergebnis-Eintrag wieder `saved`. Rückbau bei Fehlern.
- **Endgültig löschen**: Bild und Beschreibung im Papierkorb entfernen, Zeile weg.
- **Aufräumen** stündlich und beim Start: Zeilen älter als `TRASH_DAYS` mit ihren Dateien, danach alte Tagesordner (fängt Reste ab).
- **Symbole über dem Bild** oben rechts, Kriterion-Stil: Galerie ↓ Herunterladen und Papierkorb; Auftragsseite und Eingang ↓ Herunterladen; Papierkorb-Seite ↺ Wiederherstellen und Papierkorb (endgültig). Mit Maus beim Darüberfahren oder Tastaturfokus sichtbar, ohne Maus (Handy) immer. Gefährliche Symbole werden beim Darüberfahren rot. Jedes Symbol hat Titel und Bildschirmleser-Text. „Delete selected“ bleibt als Knopf in der Leiste.
- **Rückfrage** als eigener Dialog (statt Browser-Fenster): Text, „Cancel“ mit Fokus, roter Knopf („Delete“ bzw. „Delete for good“). Enter oder Esc löschen nichts.

## Einstellungen (.env, optional)

- `FOLDER_TRASH=_trash` – ein Ordnername, muss mit `_` oder `.` beginnen (versteckt, nie in der Galerie), verschieden von den anderen Ordnern.
- `TRASH_DAYS=30` – 1 bis 3650.

## Meine Entscheidungen (vom Nutzer nicht festgelegt)

Tagesordner statt Datei-Zeitstempel (das Verschieben behält das alte Änderungsdatum; der Tagesordner zeigt auf dem NAS, wann gelöscht wurde). Rückfrage per Browser-Dialog. Version 0.6.3, direkt auf main, getrennt von Stufe 3.
