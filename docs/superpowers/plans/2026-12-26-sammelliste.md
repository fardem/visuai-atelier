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

- Heute: Der letzte Frame eines Clips lässt sich als Startframe des nächsten nutzen. Bewegung und Ton gehen dabei nicht mit.
  Eine Verlängerung durch den Dienst bietet die App nicht an.
- Gewünscht (01.01.2027): Ein Clip von Muse Video 2 lässt sich fortsetzen, mit denselben Figuren und demselben Ort.
- Vorschlag: Knopf „Verlängern“ in der Großansicht des Clips. Er öffnet „Generieren“ mit dem Clip als Quelle, der Prompt beschreibt
  nur, was danach geschieht. Das Ergebnis kommt als eigener Auftrag in den Eingang.

Nach Doku und Schema vom 01.01.2027, ohne Testauftrag:

| Dienst | Felder bei Muse Video 2 | Preis |
|---|---|---|
| reAPI | `generation_type: extend`, `previous_video` (bis 40 MiB) | 0,01 $ je neuer Sekunde (Schätzung des Dienstes) |
| BeatAPI | `task_type: extend`, `reference_videos` | 0,01 $ je Sekunde |

- BeatAPI bietet `extend` auch bei Seedance 2.5, Seedance 2.6 und HappyWan an.

Offene Fragen:

- Enthält das Ergebnis nur den neuen Teil oder auch den Quellclip? Ein Testauftrag mit 4 s kostet rund 0,04 $.
- Dürfen bei der Verlängerung Referenzbilder der Figuren mitgesendet werden?
- Soll die App die Teile zu einem Clip zusammenfügen?
