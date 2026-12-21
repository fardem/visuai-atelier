# Zweiter Dienst kie.ai und Ordnerreihenfolge – Plan für 0.14.0

**Ziel:** kie.ai als zweiter Dienst neben reAPI, Dienst je Modellgruppe voreingestellt, eine Ordnerreihenfolge für alle
Seiten.

**Spezifikation:** `docs/superpowers/specs/2026-12-21-second-service-kie-design.md`, vom Nutzer am 21.12.2026 freigegeben
(Vorschläge 1 bis 11, Testaufträge bis zusammen 3 $). Ausführung in einem Zug.

## Vorgaben

- Ein Auftrag wird höchstens einmal gesendet und nie von selbst an den anderen Dienst gegeben.
- Beträge in der Datenbank: Mikro-Dollar. 1 reAPI-Credit = 1.000, 1 kie-Credit = 5.000.
- Der Dienst wird nicht nach dem letzten Auftrag vorausgewählt.
- Schlüssel erscheinen weder im Protokoll noch in Fehlermeldungen und gehen nur an die Basis-Adresse.
- Alle Texte in `en.json`, `de.json`, `tr.json`.

## Aufgaben

- [ ] **1. Dienst-Schicht.** `services.py`: `SERVICES`, `Service.micros(credits)`, `ServiceError`, `AccountError`,
  `SubmitOutcomeUnknown`, `TaskState(status, result_urls, credits, error)`, `FileDownloader`, `validate_service_url`.
  Migration 7: `jobs.service`, `estimated_cost`, `cost`; `job_tasks.task_id`, `service`, `cost`. `JobService.clients`
  je Dienst. Tests: Migration mit alten Zeilen, zwei Dienste mit gleicher Task-ID, Auftrag geht an den eigenen Client.
- [ ] **2. kie.ai-Client.** `kie/client.py`, `kie/account.py`, `kie/settings.py`. Tests: `code` im Body, 5xx ohne
  Umschlag beim Senden = unbekannt, alle `state`-Werte, 20 Aufgaben je 10 s, Schlüssel nicht an Ergebnis-Adressen.
- [ ] **3. Modelle und Preise.** `models/kie.py` für 21 Modelle, `kie/prices.py`. `get_adapter(family, service)`.
  `catalog.GROUPS` mit 8 Gruppen. Tests: Payload und Preis je Modell, Größenstufe je Zielgröße, fehlende Modelle.
- [ ] **4. Einstellungen.** Zwei Dienst-Karten, Schalter „aktiv“, Karte mit Standarddienst und Gruppen.
  Tests: Speichern, Test, Entfernen je Dienst, Schlüssel nicht im HTML.
- [ ] **5. Generieren, Aufträge, Kosten.** Dienst-Chip mit Preisen, Vorauswahl, Guthaben, Kostentabelle, Bilddetails.
  Tests: Vorauswahl folgt der Einstellung und nicht dem letzten Auftrag, Gruppenwechsel, abgeschalteter Dienst.
- [ ] **6. Ordner.** Vorlage `Referenzen`, `Shots`, `Assets`, `Images`; Einstellung `ui.folder_order` für Galerie, Bibliothek,
  Verschieben und Behalten. Tests: Reihenfolge an allen Stellen, altes Projekt mit `References`.
- [ ] **7. Echte Aufträge** bis zusammen 3 $: Größen und Parameter prüfen, Abweichungen in Adapter und Tests übernehmen.
- [ ] **8. Dokumentation.** README, DOCKERHUB, CHANGELOG, `docs/concept.md`, Version 0.14.0. Prüfung im Browser.

## Besonders prüfen

- Alter Browser-Entwurf ohne Feld „Dienst“ oder mit `estimated_credits`.
- Laufender reAPI-Auftrag während des Updates.
- Nur kie.ai-Schlüssel eingetragen und ein Modell gewählt, das es dort nicht gibt.
- Mehrere Bilder über kie.ai, von denen eines fehlschlägt.
- Projekt mit `References` und `Referenzen`.
