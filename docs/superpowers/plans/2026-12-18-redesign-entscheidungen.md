# Redesign 0.9.0–0.11.0: Entscheidungen während der Umsetzung

Die Baupläne liefen in einem Zug, wie verlangt. Offene Punkte wurden dabei nicht zurückgefragt, sondern entschieden. Diese
Datei listet jede dieser Entscheidungen und die Punkte, die bewusst offen bleiben. Jede Zeile nennt, was es kostet,
falls die Entscheidung falsch war.

## Entscheidungen

### 0.9.0 Grundlage

| Nr. | Entscheidung | Kosten, falls falsch |
|---|---|---|
| R1 | Task 4 stellt jede Test-Stelle auf die Anmeldung um, auch die aus Task 1–3, nicht nur die Liste im Plan. | keine |
| R2 | Fehlertexte im Konto-Formular bekommen die Mindestlänge als Wert (`{min}`). | ein rohes `{min}` in einer Meldung |
| R3 | Ein falsches aktuelles Passwort im Passwort-Formular zählt zur Sperre je IP wie ein falscher Login. | ein Schlüssel, wenige Zeilen |
| R4 | Die langsamere Testsuite (scrypt) bleibt vorerst. | etwa 30 s je Lauf |
| R5 | Kacheln zeigen Bilder unbeschnitten auf der Bildfläche. | eine Zeile `object-fit` |
| R6 | Auf Wunsch: am Ende Screenshots und eine neue englische README. | – |
| R7 | Auf Wunsch: jede Aufgabe und jede Prüfung bekommt `CLAUDE.md` §1–3 als Regel; am Ende eine Textbereinigung. | – |
| R8 | Der Auftrag wird unter derselben Sperre angelegt wie der Schlüsseltausch in den Einstellungen (zuerst offen gelassen, nach der Prüfung geändert). | kurze Wartezeit beim Speichern |
| – | Die Tastatursteuerung der Chips prüft, ob `event.key` fehlt (Chrome-Autofill löst sonst einen Fehler aus); in derselben Korrekturrunde. | – |
| R9 | Das Feld für den reAPI-Schlüssel hat `autocomplete="new-password"`, damit der Browser dort nicht das Login-Passwort einsetzt. | keine |
| R10 | Ein unlesbares Guthaben zählt als MCP-Fehler; gespeichert bleibt gespeichert. | – |
| R11 | Kommentare nennen gekoppelte Stellen mit Datei und Name. | – |
| R12 | Eine Schlussprüfung über alle drei Stufen statt je Stufe. | Befunde später, aber vor dem Abschluss |

### 0.10.0 Generieren

| Nr. | Entscheidung | Kosten, falls falsch |
|---|---|---|
| R-A | Der Auftrag entsteht weiter in `create_job_with_key` unter der Sperre, für HTMX und ohne JavaScript. | eine wieder offene Wettlaufsituation |
| R-B | Task 3 passt jeden Test an, der die entfernten Dateien nennt, nicht nur die im Plan. | keine |
| – | Datum in den Details mit „UTC“; Reihenfolge der Jinja-Prüfung in derselben Korrekturrunde. | – |
| R-C | Großansicht: Herunterladen für jedes Bild, Löschen nur bei Projektbildern, in den Papierkorb mit Rückgängig. | – |
| – | Der README-Abschnitt „Library and lightbox“ bleibt bis zur neuen README. | ein Abschnitt |

### 0.11.0 Seiten

| Nr. | Entscheidung | Kosten, falls falsch |
|---|---|---|
| R-D | Jeder Schreibweg leert den Zwischenspeicher der Projektkarten; der Projekt-Chip bleibt auf derselben Seitenart. | Zahlen bis 60 s veraltet |
| R-E | Löschen gibt es je Ort einmal; die Antwort trägt die Papierkorb-IDs für Rückgängig. | ein Attribut |
| R-F | Verwerfen eines Eingangsbilds ist aus jeder Großansicht erlaubt. | ein Attribut auf der Auftragsseite |
| R-G | `/details` bekommt `from=`; der Download-Knopf im Detailbereich entfällt (er steht oben). | – |
| R-H | Task 6 Schritt 3 ist die Schlussprüfung über 0.9.0–0.11.0. | – |
| R-I | Testbefehl `timeout 600 .venv/bin/pytest`. | – |
| R-J | Zeile „Datei“: Auflösung · Format · Größe; Format aus Pillow, Größe 1024-basiert wie im Explorer. | – |
| R-K | Die Ordnervorlage nimmt die eingestellten Ordnernamen für References und Images. | – |
| R-L | Die Galerie ohne JavaScript bleibt eingeschränkt; nur das Senden muss ohne JavaScript gehen. | `<noscript>`-Formulare später |
| R-M | Auf der Eingangsseite verwirft nur der Detailbereich (mit Rückgängig); die Auftragsseite behält Löschen in der Großansicht. | ein Attribut |
| R-N | Der Hintergrund der Großansicht ist deckend. | ein CSS-Wert |
| R-O | Eingangsbilder dürfen Referenzen sein; die Großansicht bietet „Use as reference“ auch dort, nie im Papierkorb. | eine Bedingung |
| R-P | Die Dateigröße nutzt das Dezimalzeichen der Sprache (Komma in Deutsch und Türkisch). | ein Filter |
| R-Q | iPhone-Fotos (MPO) werden als JPEG angenommen und so angezeigt. | keine |
| R-R | Die Korrekturrunde nimmt auch Sicherheits-Header, die Prüfung auf Carrier-NAT-Adressen, den Schlüssel aus `repr`, eine gemeinsame Inbox-Prüfung, Aufräumen beim Upload-Fehler, CSS-Tokens, das Anheben aller Kacheln, Galerie-Zähler, natürliche Reihenfolge und übersetzte Optionsnamen. | eine größere Korrekturrunde |
| R-S | „(UTC)“ bei den heutigen Kosten, ein Kommentar in `db.py` und der Hinweis „Rechts anklicken“ gehen in die Textbereinigung; Messung der Ladezeit auf dem NAS durch dich; kein Browser-Test im Repository; unbenutzte Routen bleiben. | – |
| R-T | Formulare ohne JavaScript landen nach Sitzungsende weiter auf der Anmeldeseite; Skripte bekommen 401. | eine Bedingung in `auth._refuse` |
| R-U | Die vereinheitlichten Transparenzwerte der CSS-Tokens bleiben (Abweichung bis 21/255 an Rändern). | drei Token-Werte |
| R-V | Drei Text-Kleinigkeiten und die Groß-/Kleinschreibung der Inbox in `save_folders` gehen in die Textbereinigung. | – |

### Textbereinigung

| Nr. | Entscheidung | Kosten, falls falsch |
|---|---|---|
| R-W | Der Hinweis unter den Referenzen nennt die Bibliothek ohne „rechts“, weil sie auf dem Handy darunter steht. | zwei Texte in drei Sprachen |
| R-X | Türkisch einheitlich „Prompt“; im Deutschen Knöpfe im Infinitiv, Meldungen in der Du-Form. | einige Texte |
| R-Y | Eine zweite kurze Runde für die restlichen Kommentar-Kleinigkeiten. | ein Commit |

### README

| Nr. | Entscheidung | Kosten, falls falsch |
|---|---|---|
| R-Z | Die README nennt die Großansicht „Large view“ wie `en.json`. Die Einstellungsseite wird ganz aufgenommen, mit den Pfaden aus Docker (`/atelier/base`, `/atelier/data`). Alle Screenshots stammen aus einem Datenstand. | eine weitere Aufnahmerunde |
| R-AA | Die Korrekturrunde nimmt jeden Befund der Prüfung, auch die kleinen. Das Häkchen, das auf dem Handy in der kleinen Galerieansicht den Umbenennen-Knopf überdeckte, wird in einem eigenen Commit behoben. | eine etwas größere Runde |

### 0.12.0 Modelle (Alibaba, Kuaishou)

| Nr. | Entscheidung | Kosten, falls falsch |
|---|---|---|
| M1 | Die Upgrade-Anleitung von 0.8 steht als Abschnitt „Upgrading from 0.8“ in der README, auf Englisch. | eine deutsche Fassung fehlt |
| M2 | Nach sauberem Review und 1511 grünen Tests wird `main` auf den Branch vorgespult und gepusht, weil der Server aus `main` baut. | ein Revert |
| M3 | Der Hinweis in der Bibliothek erscheint auch bei Modellen ohne Referenzen (`generate.js`: `note.hidden = !full`). | eine Zeile |
| M4 | Eigene Texte für „nicht gewählt“ bei Modellen ohne Referenzen und Einzahl-Texte bei Modellen mit genau einer Referenz (Qwen Image 2). | einige Schlüssel mehr |
| M5 | Doku und Upgrade-Anleitung (Aufgaben 7 und 8) in einem Durchgang mit einem Review. | ein größeres Review |
| M6 | Bei Z-Image mit gewählten Referenzen bleiben beide Hinweise stehen, in der Bibliothek und in der Referenzzeile. | ein doppelter Satz auf dem Handy |
| M7 | Einstellungswerte bleiben beim Modellwechsel erhalten. Qwen Image 2.1 zeigt nach Qwen Image 3.0 Pro deshalb „off“. | einmal von Hand umstellen |
| M8 | Die Prompt-Verbesserung der Alibaba-Modelle heißt intern `prompt_extend`, die Oberfläche nennt sie weiter „Prompt enhancement“. Sonst kam „off“ zu MiniMax H3, das „off“ mit Referenzen ablehnt. | ein Schlüssel mehr |
| M9 | Die Referenzzeile zeigt bei Modellen ohne Referenzen „This model takes no reference images.“ | eine kleine Verzweigung |
| M10 | Kling: Kantenlänge ab 300 px und Seitenverhältnis 2:5 bis 5:2 der Referenzen werden nicht vorab geprüft. reAPI lehnt solche Aufträge mit eigener Meldung ab. | ein gescheiterter Auftrag |
| M11 | Der Rückweg auf 0.8.0 hat fertige Befehle und löscht `data` vor dem Zurückkopieren, wegen `atelier.db-wal` und `atelier.db-shm`. | vier Zeilen mehr |
| M12 | Gespeicherte Werte unter dem alten Namen `prompt_enhancement` werden nicht umbenannt. Nur Testdaten vor 0.12.0 hatten ihn. | ein Testauftrag scheitert mit `error.option` |

## Offen gelassen

Die Schlussprüfung hat jede zurückgestellte Kleinigkeit der drei Stufen einzeln bewertet. Was „vor dem Abschluss beheben“
hieß, ist behoben. Offen bleibt:

- **Messung:** Ladezeit von Generieren und Projekten auf dem echten NAS-Share. Beide Seiten lesen References, Images und
  Inbox bei jedem Aufruf.
- **Kein Browser-Test im Repository:** etwa 2300 Zeilen JavaScript sind nur durch Prüfskripte außerhalb des Repositorys
  geprüft.
- **Unbenutzte Routen:** `POST /projects/{name}/folders` und `POST /projects/select` haben keinen Aufrufer mehr.
- **Gleichzeitigkeit, praktisch ohne Folgen bei einem Benutzer:** Sperre je IP und `/setup` sind nicht atomar;
  `set_password` und `save_reapi_config` schreiben in mehreren Transaktionen.
- **Tests:** einzelne Lücken (gleitender Ablauf der Sitzung, Fehlerzweige von Wiederherstellen und Verwerfen, unbekannte
  `from=`-Werte).
- **Darstellung:** Modell-ID statt Katalogname in den Details (wie in Auftragsliste und Eingang); Tabbar-Höhe an drei
  Stellen; `.balance-label` auf dem Handy für Screenreader unsichtbar; Doppel-Drehsymbol in Badge und Toast möglich.
- **Kommentare:** `/* Prompt */` über `.job-body` in `app.css`; der RLock-Kommentar in `main.py` ist lang.
- **Schon in 0.8.0 so** (nicht Teil des Redesigns): Umbenennen und Löschen einer Kachel öffnen danach den Ordner des
  Abschnitts; `render()` liest die Projektliste bei jedem Fragment; `save_result` reserviert den Namen nicht; ein
  verworfenes Eingangsbild lässt sein Original in `_original/` und sein JSON in `_meta/` zurück; Hostnamen, die auf
  private Adressen zeigen, passieren die Prüfung der reAPI-Adresse.
- **0.12.0:** Türkischer Text `generate.reference_limit_one` („onu çıkarın“) von Muttersprachler prüfen lassen.
  Testlücken: Qwen Image 2.1 mit mehr als 10 Referenzen, Varianten `pro` bei Qwen 2.1 und 2, Referenzgrenzen im
  Wan-Test. Kleinigkeiten im Code: flache Kopie der Qwen-2.1-Aufträge (`image_urls` geteilt), Platzhalter `0` in der
  Z-Image-Basisklasse, `30 * 1024 * 1024` in `kling.py` statt `30 * MB`, feste Anbieterlisten in zwei Tests, doppelte
  Anbieter-ID `test` in `tests/fake_models.py`.
