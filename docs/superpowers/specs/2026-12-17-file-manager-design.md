# Dateiverwaltung in der Galerie – Entwurf

Stand: 17.12.2026 · Grundlage: Gespräch mit dem Nutzer, `docs/concept.md`, Code auf `main` (v0.1.0)

## Zweck

Die Galerie wird zur Dateiverwaltung „wie ein FTP-Programm mit Oberfläche“: In jedem Ordner eines Projekts sollen Unterordner angelegt, Bilder hochgeladen, verschoben (auch in ein anderes Projekt) und umbenannt werden können – direkt im Browser, auch unterwegs über die Domain, wo kein SMB-Zugriff auf die NAS besteht. Heute geht Hochladen nur auf der Generate-Seite nach `References`, Ordner anlegen nur auf der Projektseite, Verschieben nur über „Save“ im Eingang.

## Ziele

- Ordner anlegen im geöffneten Ordner.
- Bilder hochladen in den geöffneten Ordner: mehrere auf einmal, per Dateiauswahl oder Drag & Drop.
- Bilder verschieben: innerhalb eines Projekts und in ein anderes Projekt, mehrere auf einmal.
- Ein Bild umbenennen.
- Erzeugte Bilder behalten ihre Begleitdaten (JSON in `_meta/`, Eintrag in der Datenbank).

## Nicht in diesem Schritt

- Löschen (Bilder oder Ordner).
- Ordner umbenennen oder verschieben (alle Pfade darin müssten in Datenbank und JSON mitgezogen werden; die Standardordner aus der `.env` dürfen sich ohnehin nicht ändern).
- Verschieben per Ziehen und Ablegen (kann später auf diese Bauweise aufgesetzt werden).
- Kopieren.
- Aktionen im Ordner `Inbox` (dafür gibt es die Inbox-Seite).

## Was auf keinen Fall passieren darf

- Eine Datei wird überschrieben oder geht verloren.
- Ein erzeugtes Bild verliert seine JSON-Datei (Prompt, Einstellungen, Kosten, Task-ID).
- Kosten landen im falschen Projekt.
- Ein Zugriff reicht aus dem Projektordner hinaus oder in versteckte Ordner (`_original`, `_meta`, `_webtemp`, alles mit `_ . @ #` am Anfang).

## Rahmen

- Bestehender Aufbau: FastAPI, Jinja2, htmx, kein neues JavaScript-Paket, kein Build-Schritt.
- Alle Texte in Englisch, Deutsch, Türkisch.
- Bedienbar am Handy.
- Die NAS wird auch per SMB von Windows benutzt: Namen gelten als gleich, wenn sie sich nur in Groß-/Kleinschreibung unterscheiden (wie schon beim Speichern im Eingang).
- Alle Projekte liegen in `BASE_DIR` auf demselben Dateisystem, Verschieben ist also ein Umbenennen ohne Kopieren.
- Bestehende Regeln gelten weiter: Namensprüfung (`validate_name`), Pfade nur innerhalb des Projekts (`resolve_inside`), Herkunftsprüfung bei jeder Änderung (Same-Origin-Middleware), Upload-Grenze `UPLOAD_MAX_MB`, Formate PNG/JPEG/WebP nach Inhalt geprüft.

## Bauweisen

1. **Wie die übrigen Seiten (gewählt):** Formulare mit htmx wie Generate und Inbox; Auswahl per Häkchen, Ziel per Auswahlliste; Drag & Drop nur fürs Hochladen mit wenigen Zeilen eigenem JavaScript. Kein neues Paket, gleiche Sicherheitsprüfungen und Optik, drei Sprachen, gut testbar, handytauglich. Nachteil: Verschieben per Auswahl statt Ziehen.
2. **Fertiger Dateimanager** (z. B. elFinder, Uppy): sofort FTP-Optik, aber große fremde Pakete, eigene Schnittstelle gegen Pfadausbrüche abzusichern, fremde Optik, Sprachumschaltung schwer. Verworfen.
3. **Eigenes Ziehen und Ablegen zum Verschieben:** am nächsten am FTP-Gefühl, aber viel eigenes JavaScript und am Handy schlecht. Verworfen für jetzt, später auf Weg 1 aufsetzbar.

Der Nutzer hat Weg 1 gewählt.

## Die Seite

```
Film 01 / References / Characters                  [Neuer Ordner: ______ (Anlegen)]
                                                   [Dateien wählen… (Hochladen)]
  ── Dateien hierher ziehen zum Hochladen ──
Ordner:  [Faces]  [Props]
☐ Alle auswählen
┌────────┐ ┌────────┐ ┌────────┐
│ ☐      │ │ ☑      │ │ ☑      │
│  F1    │ │  F2    │ │  K1    │
│ F1.png │ │ F2.png │ │ K1.png │
│ [Umbenennen]        …        │
└────────┘ └────────┘ └────────┘
Ausgewählte verschieben nach  [Projekt ▾]  [Ordner ▾]  (Verschieben)
```

- Gilt für das Projekt selbst (oberste Ebene) und jeden sichtbaren Ordner darin – außer `Inbox` und seinen Unterordnern. Dort zeigt die Galerie nur an und verweist auf die Inbox-Seite.
- Nach jeder Aktion bleibt man im selben Ordner; oben steht eine kurze Meldung.

## Ordner anlegen

- Ein Namensfeld, legt **eine** Ebene im geöffneten Ordner an.
- Namensregeln wie bisher (`validate_name`).
- Gibt es den Namen schon (Groß-/Kleinschreibung egal), wird nichts angelegt und das gemeldet.
- Das Formular auf der Projektseite bleibt.

## Hochladen

- In den geöffneten Ordner, mehrere Dateien auf einmal, per Dateiauswahl oder durch Ablegen auf der Seite.
- Genau die Regeln des heutigen Referenz-Uploads (`web/generate.py`): Größe vorab per `Content-Length` geprüft (411/413), alles oder nichts (ist eine Datei kein PNG/JPEG/WebP, wird keine behalten), Dateinamen bereinigt, bei gleichem Namen `-2`, `-3` … statt Überschreiben, Name atomar reserviert.
- Der Upload auf der Generate-Seite bleibt und nutzt denselben Code.

## Verschieben

- Bilder im geöffneten Ordner per Häkchen auswählen, „Alle auswählen“.
- Ziel: Projekt (alle Projekte, das aktuelle vorgewählt) und Ordner (sichtbare Ordner des gewählten Projekts samt oberster Ebene, ohne `Inbox` und versteckte; die Liste lädt beim Projektwechsel nach).
- Je Datei: Gibt es den Namen im Ziel schon (Groß-/Kleinschreibung egal), wird sie übersprungen. Sonst wird sie ohne Überschreiben verschoben (Zielname exklusiv reservieren, dann ersetzen – wie beim Upload).
- Ziel gleich Quelle: nichts zu tun, wird gemeldet.
- Meldung danach, z. B. „3 verschoben“ oder „2 verschoben. Übersprungen, weil im Ziel schon vorhanden: F1_v1.png“, mit Link zum Zielordner.
- Eine Datei, die zwischendurch verschwunden ist (z. B. per SMB verschoben), wird als „nicht gefunden“ gemeldet; die übrigen laufen weiter.

## Umbenennen

- Je Bild: neuer Name ohne Endung, die Endung bleibt.
- Namensregeln wie bisher; gibt es den Namen im Ordner schon (Groß-/Kleinschreibung egal), wird abgelehnt und gemeldet. Nur die Schreibweise ändern (`f1` → `F1`) ist erlaubt.

## Erzeugte Bilder: JSON und Datenbank

Bilder, die die App erzeugt und im Eingang gespeichert hat, haben einen Eintrag in `results` (Status `saved`, `saved_path`) und eine JSON-Datei in `_meta/`. Erkannt werden sie über `results.saved_path` und `jobs.project`; die JSON über `results.meta_path`. Ein Bild ohne Eintrag (etwa aus einem anderen Projekt hierher verschoben) gehört zu `_meta/<Bildname>.json`, wenn deren `saved_path` auf genau dieses Bild zeigt.

- **Innerhalb eines Projekts (Verschieben oder Umbenennen):** `saved_path` in Datenbank und JSON wird nachgeführt; die JSON-Datei wird wie beim Speichern im Eingang nach dem neuen Bildnamen benannt (`_meta/<name>.json`, bei Kollision die bestehende Ausweichregel), `meta_path` nachgeführt.
- **In ein anderes Projekt:** Das Bild wandert. Die JSON-Datei wird **kopiert** nach `_meta/` des Zielprojekts (gleiche Namensregel), dort mit neuem `saved_path` und `moved_from: "<altes Projekt>/<alter Pfad>"`. Die JSON im alten Projekt bleibt und bekommt `moved_to: "<neues Projekt>/<neuer Pfad>"`. In der Datenbank bekommt das Ergebnis den Status `moved`, `saved_path` wird leer. So bleiben Verlauf und Kosten beim Projekt, in dem sie entstanden sind; `_original/` bleibt ebenfalls dort.
- Fehlt die JSON-Datei, wird nur das Bild verschoben und die Datenbank nachgeführt.
- Bilder ohne Eintrag (hochgeladen, per SMB abgelegt) werden einfach verschoben.
- Die Status-Seite eines Auftrags lässt verschobene Ergebnisse weg, so wie heute schon verworfene – kein toter Link. Wohin es ging, steht in der JSON des alten Projekts (`moved_to`).

## Sicherheit

- Jede Aktion ist ein POST und läuft durch die bestehende Herkunftsprüfung.
- Quelle und Ziel werden über `resolve_inside` im jeweiligen Projekt aufgelöst; das Zielprojekt muss ein gültiges Projekt sein.
- Weder Quelle noch Ziel dürfen `Inbox` (samt Unterordnern) oder ein versteckter Ordner sein.
- Übergeben werden Dateinamen im geöffneten Ordner, keine beliebigen Pfade; Namen mit `/` oder `\` werden abgelehnt.

## Meine Entscheidungen (bitte prüfen)

1. In `Inbox` keine Aktionen in der Galerie; Ergebnisse speicherst du über die Inbox-Seite.
2. Hochladen und Ordner anlegen auch auf oberster Projektebene erlaubt.
3. Namensvergleich ohne Groß-/Kleinschreibung (wegen Windows/SMB).
4. Beim Verschieben ins andere Projekt bleiben Kosten und Verlauf beim alten Projekt; die JSON wird kopiert, nicht verschoben.
5. Konflikte beim Verschieben werden übersprungen und gemeldet, nicht automatisch umbenannt (sonst bricht das Namensschema `F1_v1`).
6. Das Ordner-Formular auf der Projektseite bleibt zusätzlich.
7. Die Status-Seite eines Auftrags zeigt verschobene Ergebnisse nicht mehr an (wie verworfene).

## Dem Umsetzer überlassen

- Genaue Adressen der Aktionen, ob nach einer Aktion per Weiterleitung mit Meldungsparametern oder als htmx-Fragment geantwortet wird.
- Wie die Ordnerliste beim Projektwechsel nachlädt; Obergrenze der Liste bei sehr vielen Ordnern.
- Aufteilung in Module (Dateioperationen getrennt von den Routen), CSS.

## Prüfen

- Tests für die Dateioperationen (anlegen, hochladen, verschieben inkl. Projektwechsel, umbenennen, Konflikte, Pfadausbrüche, versteckte Ordner, `Inbox`, JSON und Datenbank).
- Tests für die Routen (Statuscodes, Meldungen in drei Sprachen, Herkunftsprüfung).
- Browsertest: Upload per Ablegen, Verschieben in ein anderes Projekt, Umbenennen, Konfliktmeldung.
