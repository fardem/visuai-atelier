# Sammelliste nach 0.20.0

Stand: 01.01.2027. Ideen für später, ohne feste Version. Gebaut wird erst nach Freigabe.

## Neue Funktionen

### 1. Kling 4.5: 480p-Entwurf in 1080p fertigstellen

- Heute: 480p und 1080p sind getrennte Aufträge. Derselbe Prompt liefert in 1080p einen anderen Clip als in 480p.
- Gewünscht: Ein 480p-Clip von Kling 4.5 lässt sich in denselben Clip in 1080p umrechnen, mit gleichem Bildaufbau, gleicher
  Bewegung und gleichem Ton.
- Vorschlag: Knopf „In 1080p fertigstellen“ mit Preis und Bestätigung am 480p-Clip, in der Großansicht und auf der Seite des
  Auftrags. Das Ergebnis kommt als eigener Auftrag in den Eingang.
- Nutzen: Mehrere Versuche in 480p und nur der beste in 1080p kosten weniger als mehrere Versuche in 1080p. Bei einem einzigen
  Versuch ist der direkte Weg billiger, weil der Entwurf dazukommt.

Alle drei Dienste bieten es an (Doku und Schema vom 26.12.2026, ohne Testauftrag). Die Umrechnung kostet so viel wie ein direkter
Clip in 1080p mit derselben Länge.

| Dienst | Feld | Frist nach dem Entwurf | 5 s in 480p | 5 s in 1080p |
|---|---|---|---|---|
| reAPI | `draft_id` | 14 Tage | 0,266 $ | 0,996 $ |
| kie.ai | Modell `kling-4.5-preview/draft-to-video` mit `draft_task_id` | 14 Tage | 0,295 $ | 1,105 $ |
| BeatAPI | `draft_task_id` | 7 Tage | 0,245 $ | 0,788 $ |

- kie.ai nimmt nur Entwürfe an, die mit `draft: true` bestellt wurden. Die App sendet das Feld dort nicht
  (`KieKling45Adapter`), bei BeatAPI schon (`BeatKling45Adapter`).
- Prompt, Bilder, Länge und Seitenverhältnis übernimmt der Dienst vom Entwurf. Die Felder dürfen nicht mitgesendet werden.
- Die Umrechnung geht nur bei dem Dienst, der den Entwurf gemacht hat. Die Nummer steht in `job_tasks.task_id`.

Offene Fragen:

- Was zeigt der Knopf nach Ablauf der Frist: ausgeblendet oder grau mit Grund?
- Soll er auch an einem Clip in der Galerie stehen, der schon umbenannt oder verschoben ist?
- Ein Testauftrag vor dem Bauen kostet rund 0,76 $ bei reAPI (3 s) oder 0,83 $ bei BeatAPI (4 s, kürzer geht dort nicht).

### 2. Projekt samt Dateien löschen

- Heute: Ein Projekt lässt sich anlegen und umbenennen, aber nicht löschen. Es geht nur auf der NAS. Die Kosten bleiben danach
  unter „Alle Projekte“ stehen.
- Gewünscht: Ein Projekt lässt sich in der App löschen, mit allen Dateien.
- Vorschlag: Papierkorb-Symbol neben dem Stift auf der Projektkarte. Der Dialog nennt Anzahl und Größe der Dateien und verlangt
  den Projektnamen als Eingabe. Läuft im Projekt ein Auftrag, ist das Löschen gesperrt, wie beim Umbenennen.
- Vorschlag: Der Ordner wird zuerst nach `_trash/` in `BASE_DIR` verschoben und nach `TRASH_DAYS` Tagen endgültig gelöscht. So
  lässt sich ein versehentlich gelöschtes Projekt zurückholen.
- Betroffen: der Ordner auf der NAS samt Eingang, `_original/`, `_meta/` und Papierkorb des Projekts, die Tabellen mit dem
  Projektnamen, das ausgewählte Projekt in der Kopfzeile und offene Seiten in anderen Tabs.

Offene Fragen:

- Erst in den Papierkorb oder sofort endgültig? Empfehlung: Papierkorb.
- Bleiben die Kosten des Projekts in „Alle Projekte“? Empfehlung: ja, das Geld ist ausgegeben.
- Was geschieht mit Dateien, die nicht aus der App stammen? Sie liegen im selben Ordner und gehen mit. Der Dialog sollte das sagen.

### 3. Clip verlängern

Gebaut in 0.20.1 für Muse Video 2 bei allen drei Diensten. Ergebnisse der Testaufträge: `docs/concept.md`, „Clips verlängern“.

Offen für später:

- BeatAPI bietet `extend` auch bei Seedance 2.5, Seedance 2.6 und HappyWan an, ohne Testauftrag.
- Referenzbilder der Figuren bei der Verlängerung mitsenden, ohne Testauftrag.
- Die Teile in der App zu einem Clip zusammenfügen.

## Neue Modelle

### 4. Qwen Image 3.5

- Heute: Die tägliche Prüfung in den Einstellungen meldet `qwen-image-3.5` als neues Modell, das nicht in dieser Version ist.
- Gewünscht (01.01.2027): Das Modell lässt sich in „Generieren“ wählen.
- Vorschlag: als Bildmodell von Alibaba neben Qwen Image 3.0, bei allen drei Diensten, mit Einträgen in den Preislisten von
  kie.ai und BeatAPI.

Nach Doku, Schema und Schätzung vom 01.01.2027, ohne Testauftrag:

| Dienst | Modell | Größe | 1K | 2K | je Referenz |
|---|---|---|---|---|---|
| reAPI | `qwen-image-3.5` | genaue Pixel | 0,010 $ | 0,020 $ | 0,006 $ |
| kie.ai | `qwen3-5/text-to-image`, `qwen3-5/image-to-image` | genaue Pixel | 0,012 $ | 0,024 $ | 0,008 $ |
| BeatAPI | `qwen-image-3.5` | Seitenverhältnis und Stufe | 0,012 $ | 0,024 $ | 0,008 $ |

- Bis 10 Referenzen. Qwen Image 3.0 nimmt bei reAPI höchstens 3.
- reAPI und kie.ai erlauben bis 4,19 Megapixel. Full HD zählt als 1K, bei kie.ai gilt 1K bis 2,25 Megapixel. 4K UHD wäre
  hochgerechnet.
- reAPI und kie.ai machen bis 6 Bilder je Auftrag, BeatAPI eins.
- Neu gegenüber 3.0: `consistent_edit` lässt beim Bearbeiten alles außerhalb der Änderung gleich und braucht ein Bild. Ein
  transparenter Hintergrund geht über `force_rgba`, bei BeatAPI `background: transparent`. Beides zusammen geht nicht.

Offene Fragen:

- Soll „Nur die Änderung bearbeiten“ (`consistent_edit`) als Einstellung in die Modellzeile? Empfehlung: ja.
- Soll der transparente Hintergrund dazu? Empfehlung: erst einmal nicht, kein anderes Modell der App bietet ihn.
- Welche Pixelgrößen liefert BeatAPI je Stufe? Das zeigt ein Testauftrag.
- Testaufträge vor dem Bauen, je Dienst einer ohne und einer mit Referenz in Full HD: rund 0,09 $.

## Änderungen

### 5. Generieren: Prompt und Bilder getrennt leeren

- Heute: ✕ im Prompt-Feld („Prompt und Referenzen leeren“) nimmt den Prompt und alle gewählten Bilder zusammen weg. Ein Bild
  lässt sich nur einzeln über seine Kachel abwählen.
- Gewünscht: ✕ im Prompt-Feld leert nur den Prompt, die Bilder bleiben. Ein eigenes ✕ nimmt alle Bilder weg, der Prompt bleibt.
- Vorschlag: Das ✕ für die Bilder steht rechts in der Bilderreihe beim Zähler (`2/16`) und nur, wenn Bilder gewählt sind.
- Entschieden: Die Rollen gehen mit den Bildern. Beide ✕ bieten „Rückgängig“ an, jedes nur für seinen Teil.
- Stelle: `clear-draft` in `web/templates/generate.html` und `web/static/generate.js`, die Texte `generate.clear_draft` und
  `generate.draft_cleared` in drei Sprachen, README unter Generate.
- Gilt für Bild und Video, bei Video auch für Start- und Endbild.

### 6. Suchfeld der Bibliothek: Suchwort mit ✕ löschen

- Heute: Das Feld „Filtern …“ hat kein eigenes ✕. Chrome zeigt eins vom Browser, aber nur, solange das Feld aktiv ist oder die
  Maus darüber steht.
- Gewünscht: Ein ✕ im Feld löscht das Suchwort.
- Vorschlag: Das ✕ steht rechts im Feld, sobald Text darin ist, in jedem Browser und auf dem Telefon. Ein Klick leert das Feld,
  lädt die Liste ohne Filter und lässt den Cursor im Feld. Das ✕ vom Browser wird ausgeblendet.
- Entschieden: Dasselbe ✕ bekommen das Suchfeld der Galerie und der Filter in den Listen der Presets und Bausteine.
- Stelle: `#library-search` in `web/templates/_library.html`, `#gallery-search` in `gallery.html`, `.list-filter` in
  `_shelf.html`.

## Fehler

### 7. Generieren: Text vor und nach dem Prompt lässt sich nicht entfernen

- Heute: Der Text eines Presets bleibt im Formular stehen, wenn das Preset gelöscht wird. Er wird weiter mit jedem Auftrag
  gesendet, auch nach dem Neuladen und auf anderen Geräten, weil er im Entwurf des Projekts liegt.
- Heute: Ohne Preset gibt es keinen Knopf, der ihn entfernt. „Weglassen“ streicht ihn nur durch, ein geleertes Feld gilt
  ebenfalls als weggelassen (`closeLine` in `web/static/prompt_card.js`), und ✕ im Prompt-Feld lässt ihn stehen.
- Gewünscht: Der Text lässt sich ganz entfernen.
- Vorschlag: Ist kein Preset gewählt, heißt der Knopf „Entfernen“ statt „Weglassen“. Er nimmt die Zeile weg und bietet
  „Rückgängig“ an. Ein geleertes Feld verschwindet dann ebenfalls.
- Vorschlag: Wird das gewählte Preset gelöscht, gehen seine unveränderten Texte aus dem Formular mit. „Rückgängig“ bringt beides
  zurück.
- Umweg in 0.20.0: Text anklicken, leeren und die Seite neu laden, solange der Cursor noch im Feld steht.
