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
- Wiederherstellen: von Hand über die Windows-Freigabe (Datei zurückschieben). Meldung nach dem Löschen nennt Ordner und Frist.
- Inbox bleibt bei „Discard“. Ordner löschen gehört nicht dazu.

## Einstellungen (.env, optional)

- `FOLDER_TRASH=_trash` – ein Ordnername, muss mit `_` oder `.` beginnen (versteckt, nie in der Galerie), verschieden von den anderen Ordnern.
- `TRASH_DAYS=30` – 1 bis 3650.

## Meine Entscheidungen (vom Nutzer nicht festgelegt)

Tagesordner statt Datei-Zeitstempel (das Verschieben behält das alte Änderungsdatum; der Tagesordner zeigt auf dem NAS, wann gelöscht wurde). Rückfrage per Browser-Dialog. Version 0.6.3, direkt auf main, getrennt von Stufe 3.
