# Zweiter Dienst kie.ai – Konzept

Stand: 21.12.2026, Version 0.13.1. Status: Entwurf, nicht freigegeben, nichts gebaut.

Grundlage ist der Code im Repository. Das „Atelier-Umbau“-Konzept vom 21.12.2026 ist eingearbeitet; Abschnitt 9 zeigt,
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
┌ Dienst je Modell ─────────────────────────────────────────────────────┐
│ Standarddienst         (•) reAPI  ( ) kie.ai                          │
│ Nano Banana 3          [Standard ▾]                                   │
│ Z-Image Pro            nur reAPI                                      │
└───────────────────────────────────────────────────────────────────────┘
```

- „Verbindung testen“ zeigt das Guthaben und kostet nichts.
- Ein Schlüssel lässt sich nicht entfernen, solange Aufträge dieses Dienstes laufen (heutige Regel, je Dienst).

### Generieren

```
[Google · Nano Banana 3 ▾] [Dienst kie.ai ▾] [16:9 ▾] [Full HD ▾] …      ≈ $0.030
                            ├ reAPI    $…
                            └ kie.ai   $0.030
```

- Der Chip „Dienst“ steht neben dem Modell. Er zeigt nur Dienste, die das Modell haben und deren Schlüssel eingetragen ist.
- Vorauswahl: Einstellung für das Modell, sonst der Standarddienst aus den Einstellungen (reAPI oder kie.ai, anfangs reAPI).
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
| Wan 2.7 Image / Pro | 0,024 $ / 0,06 $ | Seitenverhältnis nur ohne Referenzen wählbar |
| Z-Image | 0,004 $ | – |
| Kling Image 4 | 2K 0,0565 $, 4K 0,085 $; je Referenz 0,0025 $ | Prompt bis 20.000 |

Bei GPT Image 2.6 zeigt das Preisfeld „Abrechnung nach Tokens“ statt einer Zahl: kie.ai nennt keine Tokenmenge je Größe
und Qualität. Den echten Betrag liefert `creditsConsumed` nach dem Auftrag.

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
- Schlüssel, Adresse, Standarddienst und Vorauswahl je Modell kommen in die vorhandene Tabelle `settings`.
- Laufende reAPI-Aufträge laufen nach dem Update weiter.
- Zurück auf 0.13.1 geht nur mit einer Sicherung von `atelier.db`. Das steht im CHANGELOG.
- `_meta`-JSON neuer Bilder: zusätzlich `service` und `cost_usd`. Vorhandene Dateien bleiben unverändert.

## 6. Sicherheit

- Der kie.ai-Schlüssel wird behandelt wie der von reAPI: maskiert angezeigt, nicht im Protokoll, Klartext in `atelier.db`.
- Die Basis-Adresse durchläuft dieselbe Prüfung (nur `https`, nicht ins eigene Netz).
- `.env` bekommt keine neuen Schlüssel-Einträge.

## 7. Bauschritte

1. Dienst-Schicht, Migration 7, Beträge in Dollar. reAPI verhält sich wie vorher.
2. kie.ai-Client und Einstellungen mit beiden Schlüsseln.
3. kie.ai-Zuordnung und Preise für alle 21 Modelle.
4. Chip „Dienst“, Vorauswahl je Modell, Guthaben, Kosten, Bilddetails.
5. Texte in drei Sprachen, README, CHANGELOG, Version 0.14.0.

Jeder Schritt mit Tests, die ganze Testsuite vor jedem Push.

## 8. Risiken

- Die Parameter stammen aus der Doku. Ohne Testaufträge ist kein kie.ai-Modell belegt.
- Ob kie.ai Bilder aus `webtemp` durch CrowdSec und Authelia abrufen kann, zeigt nur ein Auftrag auf dem eigenen Server.
- Sunburst: Das Umbau-Konzept nennt „nur 1K“, das Schema 1K, 2K und 4K. Ein Testbild entscheidet.
- Preise ändern sich. Die Tabelle kann zwischen zwei Versionen veraltet sein; abgerechnet wird nach `creditsConsumed`.

## 9. Abgleich mit dem Umbau-Konzept

| Punkt | Hier |
|---|---|
| Zwei Dienste, Vorauswahl je Modell, bei jedem Auftrag umstellbar | übernommen |
| Zuletzt benutzter Dienst je Modell bleibt erhalten | entfällt: ohne Einstellung gilt immer der Standarddienst |
| Schlüssel und Basis-Adresse je Dienst, Verbindungstest, Guthaben | übernommen |
| Kosten in Dollar | übernommen, in Mikro-Dollar: 7,38 Credits sind 0,0369 $, Zehntel-Cent sind zu grob |
| `reapi/` nach `services/reapi/` verschieben | entfällt: keine Wirkung für den Benutzer |
| Eigene Tabellen für Dienste und Vorauswahl | geändert: vorhandene Tabelle `settings` reicht |
| Modellbeschreibung und Dienst-Zuordnung trennen | geändert: eine Zuordnung je Dienst, weil sich die Grenzen je Dienst unterscheiden |
| Preisschätzung für Token-Modelle | geändert: keine Zahl, sondern Hinweis |
| Alle Bildmodelle bei kie.ai | berichtigt: 21 von 23 |
| Stufe `economy` | entfällt: eigenes Modell, nur 1K, ohne 3:4 |
| Upload über kie.ai | entfällt: `webtemp` reicht |
| Video-Modelle, Player, Frame extrahieren, Ordner `Shots/` | nicht enthalten: eigenes Konzept |

## 10. Offene Entscheidungen

1. Video: jetzt nicht (Vorschlag), oder als eigenes Konzept direkt danach.
2. Bezahlte Testaufträge mit kie.ai: Höchstbetrag, oder keine.
