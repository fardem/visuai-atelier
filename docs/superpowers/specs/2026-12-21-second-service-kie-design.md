# Zweiter Dienst kie.ai – Konzept

Stand: 21.12.2026. Status: freigegeben und mit Version 0.14.0 umgesetzt. Abschnitt 2 beschreibt den Stand davor (0.13.1).

Grundlage ist der Code im Repository. Das „Atelier-Umbau“-Konzept vom 21.12.2026 ist eingearbeitet; Abschnitt 10 zeigt,
was daraus übernommen, geändert oder weggelassen wird.

## 1. Ziel

- Das Atelier bleibt, wie es ist. kie.ai kommt als zweiter Dienst neben reAPI dazu.
- Beide Schlüssel sind in den Einstellungen eintragbar. Ein Schlüssel genügt zum Generieren.
- Vor jedem Auftrag ist sichtbar und wählbar, welcher Dienst ihn ausführt und was er kostet.

Begriffe: Hersteller (`Provider` im Code, z. B. Google), Dienst (neu: reAPI oder kie.ai), Kanal (nur reAPI:
`standard`, `adobe`, `official`, `beta`).

## 2. Heutiger Stand

| Bereich | Stelle | Stand |
|---|---|---|
| Schlüssel | `reapi/settings.py`, Tabelle `settings` | ein Schlüssel und zwei Adressen, im Klartext in `atelier.db` |
| Absenden, Status, Download | `reapi/client.py` | nur reAPI |
| Preis, Guthaben | `reapi/mcp.py` | nur reAPI, in Credits (1 Credit = 0,001 $) |
| Aufträge | `jobs.py` | ein Client für alle Aufträge |
| Modelle | `models/*.py`, `models/catalog.py` | 23 Bildmodelle von 6 Herstellern, Aufträge im reAPI-Format |
| Datenbank | `db.py`, Migration 6 | `job_tasks.reapi_task_id`, Kosten als ganze Credits |
| Übergabe der Referenzen | `handover/webtemp.py` | öffentliche Links, für beide Dienste brauchbar |
| Video | – | nicht vorhanden, `docs/concept.md` schließt es aus |

## 3. Bedienung

### Einstellungen, Gruppe „Verbindung“

```
┌ reAPI ───────────────────────────┐  ┌ kie.ai ──────────────────────────┐
│ Schlüssel        ••••1234  [Entf.]│  │ Schlüssel        Kein Schlüssel  │
│ Neuer Schlüssel  [            ]   │  │ Neuer Schlüssel  [            ]  │
│ Basis-Adresse    [            ]   │  │ Basis-Adresse    [            ]  │
│ MCP-Adresse      [            ]   │  │                                  │
│ [Speichern] [Verbindung testen]   │  │ [Speichern] [Verbindung testen]  │
└──────────────────────────────────┘  └──────────────────────────────────┘
┌ Dienst je Gruppe ─────────────────────────────────────────────────────┐
│ Standarddienst         (•) reAPI  ( ) kie.ai                          │
│ Nano Banana            [Standard ▾]                                   │
│ Z-Image                [kie.ai ▾]   Z-Image Pro: nur reAPI            │
└───────────────────────────────────────────────────────────────────────┘
```

- Gruppen: GPT Image, Nano Banana, Seedream, MiniMax H3, Qwen Image, Wan Image, Z-Image, Kling Image.
- „Verbindung testen“ zeigt das Guthaben und kostet nichts.
- Ein Schlüssel lässt sich nicht entfernen, solange Aufträge dieses Dienstes laufen (heutige Regel, je Dienst).

### Generieren

```
[Google · Nano Banana 3 ▾] [Dienst kie.ai ▾] [16:9 ▾] [Full HD ▾] …      ≈ $0.030
                            ├ reAPI    $…
                            └ kie.ai   $0.030
```

- Der Chip „Dienst“ steht neben dem Modell. Er zeigt nur Dienste, die das Modell haben und deren Schlüssel eingetragen ist.
- Vorauswahl: Einstellung der Modellgruppe, sonst der Standarddienst aus den Einstellungen (reAPI oder kie.ai, anfangs reAPI).
- Hat der vorausgewählte Dienst das Modell nicht oder keinen Schlüssel, gilt der andere.
- Ein Wechsel beim Generieren gilt für diesen Entwurf und ändert die Einstellung nicht.
- Ein Wechsel lädt Felder, Grenzen und Preis neu. Kanäle erscheinen nur bei reAPI.
- Prompt und Referenzen bleiben beim Wechsel erhalten. Was über einer Grenze liegt, wird markiert wie heute beim
  Modellwechsel.
- Ein fehlgeschlagener Auftrag geht nie von selbst an den anderen Dienst.

### Aufträge, Kosten, Kopfzeile

- Beträge stehen überall in Dollar. Credits entfallen in der Anzeige, weil ein Credit je Dienst einen anderen Wert hat.
- Auftragsliste, Auftragsseite, Bilddetails und Kostentabelle nennen den Dienst.
- Die Kopfzeile zeigt das Guthaben jedes eingerichteten Dienstes.

## 4. Modelle bei kie.ai

21 der 23 Modelle sind verfügbar. **Z-Image Pro** und **MiniMax H3 Highspeed** fehlen in der Doku und bleiben nur bei
reAPI. Preise je Bild aus der öffentlichen Preisliste vom 21.12.2026:

| Modell | Preis je Bild | Abweichung von reAPI |
|---|---|---|
| GPT Image 2.6 Sunburst, Flare | nach Tokens | Größe als Stufe 1K/2K/4K statt in Pixeln |
| GPT Image 2.5 Sunburst, Flare | 1K 0,03 $, 2K 0,05 $, 4K 0,08 $ | keine Qualitätswahl, Prompt bis 20.000 |
| GPT Image 2 | 1K 0,03 $, 2K 0,05 $, 4K 0,08 $ | keine Qualitätswahl, Prompt bis 20.000 |
| Nano Banana 3 | 1K 0,02 $, 2K 0,03 $, 4K 0,045 $ | keine Denkstufe, Prompt bis 20.000 |
| Nano Banana 2.1 | 1K 0,02 $, 2K 0,03 $, 4K 0,045 $ | keine Denkstufe, 10 statt 14 Referenzen, Prompt bis 20.000 |
| Nano Banana 2 Lite | 0,02 $ | – |
| Seedream 5.5 | 1K 0,018 $, 2K 0,0315 $, 3K 0,071 $; je Referenz 0,0072 $ | Prompt bis 5.000 |
| Seedream 5.0 Pro | 1K 0,035 $, 2K 0,07 $; ab der 2. Referenz je 0,0025 $ | Prompt bis 5.000 |
| Seedream 5.0 Flash | 0,0162 $ | Prompt bis 5.000 |
| Seedream 5.0 Lite | 0,0275 $ | Prompt bis 2.995 |
| MiniMax H3 | bis 4,5 MP 0,009 $, darüber 0,0275 $; je Referenz 0,0025 $ | Prompt bis 5.000 |
| Qwen Image 3.0 Pro | 1K 0,032 $, 2K 0,06 $; je Referenz 0,0025 $ | Größe als Stufe, Prompt bis 5.000 |
| Qwen Image 3.0 | 0,024 $; je Referenz 0,0025 $ | Größe als Stufe, Prompt bis 5.000 |
| Qwen Image 2.1 | 1K 0,02 $, 2K 0,04 $ | – |
| Qwen Image 2 | 0,028 $ | 3 statt 1 Referenz, ohne Referenz Prompt bis 5.000 |
| Wan 2.7 Image / Pro | 0,024 $ / 0,06 $ | – |
| Z-Image | 0,004 $ | – |
| Kling Image 4 | 2K 0,0565 $, 4K 0,085 $; je Referenz 0,0025 $ | Prompt bis 20.000 |

GPT Image 2.6 rechnet kie.ai nach Tokens ab. Die Modellseite nennt Richtwerte je Qualität und Größe, das Atelier zeigt
sie als Schätzung. Den echten Betrag liefert `creditsConsumed` nach dem Auftrag. Richtwerte bei 1:1:

| Qualität | 1K | 2K | 4K |
|---|---|---|---|
| low | 0,022 $ | 0,045 $ | 0,075 $ |
| medium | 0,039 $ | 0,080 $ | 0,132 $ |
| high | 0,047 $ | 0,096 $ | 0,160 $ |
| xhigh | 0,084 $ | 0,171 $ | 0,285 $ |
| max | 0,190 $ | 0,385 $ | 0,640 $ |

Dazu etwa 0,011 $ je Referenz. Bei reAPI kostet der Kanal `standard` 0,010 $ je Bild in jeder Größe und Qualität
(Stand 17.12.2026). Im Atelier ist `max` vorbelegt.

### Bedienung je Dienst

reAPI behält alle heutigen Möglichkeiten: Kanäle, Qualität, Komplexität, Denkstufe, Prompt-Erweiterung, Anzahl,
Referenzen mit Reihenfolge, Preis vor dem Senden, erneutes Prüfen, Wiederholen.

kie.ai bekommt dieselben, soweit das Modell sie dort hat. Bei kie.ai nicht vorhanden:

- Kanäle
- Qualität bei GPT Image 2.5 und 2
- Denkstufe bei Nano Banana 3 und 2.1
- Denkmodus bei Wan mit Referenzen

`webtemp` gilt für beide Dienste: gleiche öffentliche Links, gleiche Laufzeit, gleiches Löschen nach dem Auftrag.

## 5. Technischer Aufbau

- `reapi/` bleibt an seinem Platz. `kie/` kommt daneben: Client, Einstellungen, Preistabelle.
- Neue Datei `services.py`: Liste der Dienste, gemeinsame Fehlerklasse, `TaskState`, `SubmitOutcomeUnknown`.
- `jobs.py` nimmt für jeden Auftrag den Client seines Dienstes. Ablauf und Regeln bleiben: einmal absenden, nie automatisch
  wiederholen, nach einem Neustart nur weiter abfragen.
- `models/*.py` bleiben die reAPI-Zuordnung. `models/kie.py` enthält die kie.ai-Zuordnung derselben Modelle mit eigenen
  Grenzen. `get_adapter` bekommt den Dienst als zweiten Wert.
- Die Preistabelle steht mit Datum im Code und wird mit einer neuen Version aktualisiert. Unbekannter Preis: „Preis unbekannt“.

### kie.ai-Client

| Aufgabe | Aufruf |
|---|---|
| Absenden | `POST /api/v1/jobs/createTask` mit `model` und `input` |
| Status | `GET /api/v1/jobs/recordInfo?taskId=…`, alle 5 s |
| Guthaben, Verbindungstest | `GET /api/v1/chat/credit` |

- Fehler kommen als HTTP 200 mit `code` ungleich 200. Der Client wertet `code` aus.
- `state`: `waiting`, `queuing`, `generating` laufen; `success` und `fail` sind Endzustände.
- Ein Bild je Aufgabe, außer Wan (bis 4) und Kling (bis 9). Mehrere Bilder werden mehrere Aufgaben, wie heute bei Nano Banana.
- Der Client hält die Grenze von 20 neuen Aufgaben je 10 s selbst ein.
- Geht die Antwort beim Absenden verloren, endet der Auftrag als „unbekannt“, wie bei reAPI.
- Der Schlüssel geht nur an die Basis-Adresse, nie an die Adressen der Ergebnisbilder.

### Datenbank, Migration 7

- `jobs`: neue Spalte `service`, bestehende Zeilen `reapi`. `estimated_credits` und `credits` werden zu Beträgen in
  Mikro-Dollar (1 reAPI-Credit = 1.000, 1 kie-Credit = 5.000).
- `job_tasks`: `reapi_task_id` wird `task_id`, eindeutig zusammen mit `service`.
- Schlüssel, Adresse, Standarddienst und Vorauswahl je Gruppe kommen in die vorhandene Tabelle `settings`.
- Laufende reAPI-Aufträge laufen nach dem Update weiter.
- Zurück auf 0.13.1 geht nur mit einer Sicherung von `atelier.db`. Das steht im CHANGELOG.
- `_meta`-JSON neuer Bilder: zusätzlich `service` und `cost_usd`. Vorhandene Dateien bleiben unverändert.

## 6. Ordner

### Heute

- Jedes Projekt bekommt `Inbox`, `References`, `Images`, `_original` und `_meta`. Die Namen stehen in `.env`.
- Die Karte „Ordnervorlage“ legt weitere Ordner für neue Projekte fest.
- Die Karte „Bibliothek auf Generieren“ ordnet Ordner durch Ziehen. Das wirkt nur auf Generieren. Galerie, Verschieben
  und Behalten sortieren nach Namen.

### Künftig

```
<Projektname>/
  Referenzen/   Start- und Endframes
  Shots/        fertige Videodateien
  Assets/       Gegenstände, Locations, Schmuck
  Images/       aufgehobene Bilder, die keine Referenz sind, auch aus anderen Projekten
```

- `Inbox` bleibt: Erzeugte Bilder landen dort und werden behalten oder verworfen. Behaltene gehen ohne andere Wahl nach
  `Images`.
- Diese vier Ordner sind die neue Vorgabe der Ordnervorlage. Sie bleibt in den Einstellungen änderbar.
- Die Reihenfolge aus der Karte gilt überall: Ordnerbaum und Abschnitte der Galerie, Bibliothek auf Generieren,
  Zielordner beim Verschieben und beim Behalten. Die Karte heißt dann „Ordnerreihenfolge“.
- Das Häkchen in der Karte entscheidet weiterhin nur, ob ein Ordner in der Bibliothek auf Generieren erscheint.
- Ordner, die nicht in der Karte stehen, folgen danach mit Namen sortiert. Unterordner bleiben nach Namen sortiert.
- Vorhandene Projekte behalten ihre Ordner und Dateien. Ein Projekt mit `References` nutzt diesen Ordner weiter und
  bekommt kein zweites `Referenzen`.
- `Shots` wird angelegt. Videos zeigt das Atelier erst mit der Video-Phase an.

## 7. Sicherheit

- Der kie.ai-Schlüssel wird behandelt wie der von reAPI: maskiert angezeigt, nicht im Protokoll, Klartext in `atelier.db`.
- Die Basis-Adresse durchläuft dieselbe Prüfung (nur `https`, nicht ins eigene Netz).
- `.env` bekommt keine neuen Schlüssel-Einträge.

## 8. Bauschritte

1. Dienst-Schicht, Migration 7, Beträge in Dollar. reAPI verhält sich wie vorher.
2. kie.ai-Client und Einstellungen mit beiden Schlüsseln.
3. kie.ai-Zuordnung und Preise für alle 21 Modelle.
4. Chip „Dienst“, Vorauswahl je Gruppe, Guthaben, Kosten, Bilddetails.
5. Ordnervorlage und gemeinsame Ordnerreihenfolge.
6. Texte in drei Sprachen, README, CHANGELOG, Version 0.14.0.

Jeder Schritt mit Tests, die ganze Testsuite vor jedem Push.

## 9. Risiken

- Die Parameter stammen aus der Doku und aus Testaufträgen vom 21.12.2026. Gemessene Größen stehen in `docs/concept.md`, Abschnitt 18.
- Ob kie.ai Bilder aus `webtemp` durch CrowdSec und Authelia abrufen kann, zeigt nur ein Auftrag auf dem eigenen Server.
- Preise ändern sich. Die Tabelle kann zwischen zwei Versionen veraltet sein; abgerechnet wird nach `creditsConsumed`.

## 10. Abgleich mit dem Umbau-Konzept

| Punkt | Hier |
|---|---|
| Zwei Dienste, Vorauswahl, bei jedem Auftrag umstellbar | übernommen, Vorauswahl je Modellgruppe |
| Zuletzt benutzter Dienst je Modell bleibt erhalten | entfällt: ohne Einstellung gilt immer der Standarddienst |
| Schlüssel und Basis-Adresse je Dienst, Verbindungstest, Guthaben | übernommen |
| Kosten in Dollar | übernommen, in Mikro-Dollar: 7,38 Credits sind 0,0369 $, Zehntel-Cent sind zu grob |
| `reapi/` nach `services/reapi/` verschieben | entfällt: keine Wirkung für den Benutzer |
| Eigene Tabellen für Dienste und Vorauswahl | geändert: vorhandene Tabelle `settings` reicht |
| Modellbeschreibung und Dienst-Zuordnung trennen | geändert: eine Zuordnung je Dienst, weil sich die Grenzen je Dienst unterscheiden |
| Preisschätzung für Token-Modelle | übernommen: Richtwerte der kie.ai-Seite |
| Sunburst bei kie.ai nur 1K | berichtigt: 1K, 2K und 4K |
| Alle Bildmodelle bei kie.ai | berichtigt: 21 von 23 |
| Stufe `economy` | entfällt: eigenes Modell, nur 1K, ohne 3:4 |
| Upload über kie.ai | entfällt: `webtemp` reicht |
| Video-Modelle, Player, Frame extrahieren, Ordner `Shots/` | nächste Umbauphase; der Ordner `Shots/` wird schon angelegt |

## 11. Freigegebene Vorschläge

1. Schalter „aktiv“ je Dienst: abschalten, ohne den Schlüssel zu löschen.
2. Fehlt dem voreingestellten Dienst das Modell oder der Schlüssel, oder ist er abgeschaltet, gilt der andere.
3. Guthaben je Dienst in der Kopfzeile und auf der Kostenseite.
4. Beträge nur in Dollar, keine Credits mehr in der Anzeige.
5. Gruppe GPT Image ab Werk auf reAPI, alle anderen Gruppen auf „Standard“.
6. Stufe `economy` von kie.ai nicht anbieten.
7. Vorhandene Projekte behalten ihre Ordner, `References` wird nicht umbenannt.
8. Die Reihenfolge gilt für die obersten Ordner, Unterordner bleiben nach Namen sortiert.
9. Alle 21 kie.ai-Modelle auf einmal, Version 0.14.0.
10. Technik: `reapi/` bleibt am Platz, `kie/` daneben; Einstellungen in der vorhandenen Tabelle `settings`; Grenzen je
    Dienst; `result_urls` für die spätere Video-Phase; Status bei kie.ai alle 5 s.
11. Bezahlte Testaufträge bis zusammen 3 $.
