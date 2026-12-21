# Video – Konzept

Stand: 22.12.2026, Version 0.14.0. Status: Entwurf, nicht freigegeben, nichts gebaut.

Grundlagen: der Code im Repository, die Konzepte „reAPI-Studio – Anforderungen“ (17.12.2026) und „Atelier-Umbau“
(21.12.2026), die Doku und Preislisten beider Dienste vom 21.12.2026. Für Video gibt es noch keine Testaufträge aus dem
Atelier; Kling 4.5 bei kie.ai ist aus dem Atelier-Umbau mit einem Auftrag belegt (480p, 3 s, 0,132 $).

## 1. Ziel

- Start- und Endframe aus dem Projekt wählen, Clip erzeugen, ansehen, behalten.
- Aus einem Clip einen Frame ziehen und als nächsten Startframe benutzen.
- Fertige Clips liegen in `Shots/` und sind sofort in DaVinci nutzbar.
- Bilder funktionieren weiter wie bisher.

## 2. Bedienung

### Generieren

```
[ Bild | Video ]
[Kling 4.5 Preview ▾] [Dienst kie.ai ▾]                               (i)
Prompt …
[Startframe]  [Endframe]        oder        [Referenzen 1 2 3 +]
[1080p ▾] [5 s ▾] [Ton an ▾] [16:9 ▾]                ≈ $0.885  [Generieren]
```

- Ein Umschalter „Bild | Video“ auf der vorhandenen Seite. Bibliothek, Prompt, Dienst-Chip und Preis bleiben gleich.
- Je Projekt gibt es einen Entwurf für Bild und einen für Video.
- Statt der nummerierten Referenzreihe stehen zwei Plätze: Startframe und Endframe. Kein Frame: Text zu Video.
- Modelle mit Referenzmodus bekommen den Schalter „Frames | Referenzen“. Beides zusammen nimmt kein Modell an.
- Es erscheinen nur Felder, die das Modell beim gewählten Dienst hat. Beispiel: kein Endframe bei PixVerse V7.
- Mit Startframe entfällt das Seitenverhältnis, wenn der Clip dem Bild folgt.
- Vor dem Senden fragt ein Dialog mit Modell, Länge, Auflösung und Preis nach. Ein Clip kostet bis zum Hundertfachen
  eines Bildes.
- Ein Clip je Auftrag.

### Eingang, Galerie, Player

- Clips landen wie Bilder im Eingang. „Behalten“ schlägt den Ordner `Shots` und den Namen `S03_v1.mp4` vor.
- Clips stehen in Galerie, Eingang, Papierkorb und Auftragsseite als Kachel mit Vorschaubild, Länge und Abspielzeichen.
- Verschieben, Umbenennen, Löschen und Herunterladen gelten auch für Clips.
- Die Großansicht spielt den Clip ab, mit Tasten für einen Frame vor und zurück.
- „Wiederholen“ füllt das Formular wie bei Bildern. Bei einem 480p-Clip gibt es zusätzlich „In 1080p neu erzeugen“, mit
  dem Hinweis, dass dabei ein neuer Clip entsteht.

### Frame entnehmen

- Zwei Aktionen im Player: „Diesen Frame speichern“ und „Letzten Frame speichern“.
- Ergebnis: PNG in voller Auflösung in `Images/`, dazu ein JSON mit Quellclip und Zeitpunkt.
- Danach steht „Als Startframe verwenden“ bereit. Der Klick öffnet Generieren im Videomodus.
- Nur aus Clips ab 1080p. Bei kleineren Clips sind die Aktionen gesperrt, mit Grund.

## 3. Modelle

Alle Modelle gibt es bei beiden Diensten. Preise in Dollar für einen Clip in 1080p ohne Videoreferenz:

| Modell | Länge | Auflösung | Endframe | Bildreferenzen | Ton | reAPI | kie.ai |
|---|---|---|---|---|---|---|---|
| Kling 4.5 Preview | 3–45 s | 480p, 1080p | ja | – | immer an | 5 s: 1,00 | 5 s: 0,89 |
| PixVerse V7 | 3–60 s | 480p bis 2K | nein | bis 30, mit `@Name` | an/aus | 5 s: 0,64 | 5 s: 0,71 |
| PixVerse V6 | 1–15 s | 360p bis 1080p | ja | – | an/aus | 5 s: 0,37 | 5 s: 0,36 |
| HappyWan | 2–45 s | 480p bis 1080p | ja | bis 50 | an/aus | 5 s: 0,85 | 5 s: 1,00 |
| HappyWan Prime | 2–45 s | 480p bis 4K | ja | bis 50 | an/aus | 5 s: 1,33 | 5 s: 1,40 |
| Seedance 2.5 | 4–30 s | 480p bis 4K | ja | bis 30 | an/aus | 5 s: 2,56 | 5 s: 3,95 |
| Veo 3.1 Lite | 4, 6, 8 s | 720p bis 4K | ja | bis 3 | immer an | 8 s: 0,50 | 8 s: 0,18 |
| Veo 3.1 Fast, Quality | 4, 6, 8 s | 720p bis 4K | ja | bis 3 | immer an | 8 s: 0,83 / 5,12 | nicht in der Preisliste |

- PixVerse V6 kommt dazu, weil V7 keinen Endframe hat. Bei kie.ai ist das der Modus „Transition“.
- Seedance 2.5 statt 2.6: 2.6 liefert 1080p in H.265 mit 10 Bit, das spielt nicht jeder Browser ab. Bei 2.5 betrifft das
  laut Doku nur 4K.
- Seedance 2.5 hat bei reAPI drei Kanäle: `pr` (Tabelle), `eco` (5 s: 1,74 $, ab 720p) und `face`.
- Bei Kling und HappyWan sendet das Atelier die Länge immer mit. Ohne Angabe wählt das Modell sie selbst, bei Kling bis
  30 s, und berechnet sie.
- Grenzen und Preise prüft der Bau erneut an Doku und Testaufträgen.

Vorauswahl des Dienstes: Die Karte „Dienst je Modellgruppe“ bekommt fünf Gruppen dazu: Kling Video, PixVerse, HappyWan,
Seedance, Veo. Ab Werk stehen sie auf „Standard“.

## 4. Technik

- **ffmpeg:** als Python-Paket `av` (PyAV, BSD-Lizenz, 28 MB, für amd64 und arm64). Es liest Länge, Auflösung und
  einzelne Frames. Das Debian-Paket `ffmpeg` ist nicht nötig.
- **Modelle:** eigene Adapter für Video neben denen für Bild, je Dienst einer. `GenerationSpec` bekommt ein Gegenstück mit
  Startframe, Endframe, Referenzen, Länge, Auflösung und Ton.
- **reAPI:** `POST /v1/videos/generations`, Ergebnis in `output.video_urls`. Status, Preis und Guthaben wie bei Bild.
- **kie.ai:** derselbe Aufruf wie bei Bild. Preise je Sekunde kommen in `kie/prices.py`.
- **Aufträge:** Ablauf und Regeln bleiben: einmal senden, nie automatisch wiederholen, nach einem Neustart weiter abfragen.
  Die Wartezeit steigt für Video von 30 Minuten auf 2 Stunden.
- **Dateien:** Das Atelier speichert den Clip unverändert, ohne Umrechnen. Eine Kopie in `_original/` entfällt, sie wäre
  dieselbe Datei. Die Grenze je Download steigt für Video von 200 MB auf 2 GB.
- **Datenbank, Migration 8:** `jobs` bekommt Art (Bild oder Video), Länge, Auflösung und Ton; vorhandene Zeilen werden Bild.
- **Vorschaubilder:** Frame aus dem Clip, im vorhandenen Thumbnail-Speicher.
- **Player:** `<video>` des Browsers. Springen im Clip funktioniert mit der vorhandenen Dateiausgabe.
- **`webtemp`:** unverändert, weil nur Bilder hinausgehen.

## 5. Nicht in dieser Phase

- Video und Ton als Referenz, Clips verlängern oder bearbeiten. Dafür müsste `webtemp` auch Videos ausliefern, und die
  Sekunden der Referenz kosten extra.
- Hochskalieren, Lippensynchronisation, Motion Control.
- Schneiden und Zusammenfügen. Das bleibt in DaVinci.
- Vorlagen, Prompt-Grundgerüst, Freigabe mit Schreibschutz, Sequenzliste. Sie gelten auch für Bilder und sind eine eigene
  Phase.

## 6. Bauschritte

1. Clips in Galerie, Eingang, Papierkorb und Großansicht: Vorschaubild, Player, Dateiaktionen.
2. Migration 8, Videoaufträge, reAPI- und kie.ai-Aufruf.
3. Umschalter „Bild | Video“, Start- und Endframe, Kling 4.5 und PixVerse V7.
4. Frame entnehmen und als Startframe verwenden.
5. PixVerse V6, HappyWan, Seedance 2.5, Veo 3.1, Bildreferenzen.
6. Testaufträge, Texte in drei Sprachen, README, CHANGELOG, Version 0.15.0.

## 7. Risiken

- Kosten: Ein Versehen kostet bei Video schnell mehrere Dollar. Dagegen stehen der Dialog und die feste Länge.
- 4K-Clips in H.265 zeigt nicht jeder Browser an. Dann bleibt das Vorschaubild, Herunterladen geht. Umrechnen auf dem N100
  ist nicht vorgesehen.
- Speicherplatz: Clips sind deutlich größer als Bilder, auch im Papierkorb (30 Tage).
- Kling 4.5 ist eine Vorschauversion. Modellname und Preis können sich ändern.

## 8. Vorschläge zur Freigabe

1. Umschalter „Bild | Video“ auf Generieren statt einer eigenen Seite.
2. Clips gehen erst in den Eingang, „Behalten“ schlägt `Shots` vor. Die Anforderungen vom 17.12. sahen `Shots` direkt vor.
3. Rückfrage mit Preis vor jedem Videoauftrag.
4. Modelle wie in Abschnitt 3, alle in Version 0.15.0.
5. PixVerse V6 zusätzlich, für Start- und Endframe.
6. Seedance 2.5, nicht 2.6.
7. Vorgabe: Kling 4.5, 480p, 5 s. 1080p wird bewusst gewählt.
8. Frames nur aus Clips ab 1080p, Ablage in `Images/`.
9. Bildreferenzen jetzt, Video- und Tonreferenzen später.
10. Vorlagen und Prompt-Grundgerüst als eigene Phase danach.
11. Bezahlte Testaufträge bis zusammen 10 $.
