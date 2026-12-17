# Referenz-Reihenfolge und Prompt-Feld – kurzer Entwurf

Stand: 17.12.2026 · Grundlage: Gespräch mit dem Nutzer, Code auf `main` (v0.2.1)

## Zweck

GPT Image 2.6 sieht von den Referenzen nur die Bilder in ihrer Reihenfolge, keine Dateinamen. Im Prompt spricht man sie als Bild 1, Bild 2 … an (OpenAI-Leitfaden: „Place the dog from the second image into the setting of image 1“). Heute ergibt sich die Reihenfolge aus der Position auf der Seite, nicht aus der Auswahl, und man sieht sie nirgends. Der Nutzer will sie selbst bestimmen und sehen.

## Ziele

- Klick auf ein Bild im Bestand hängt es an die Reihe „Ausgewählte Referenzen“ direkt unter dem Prompt an; die Reihenfolge der Klicks ist Bild 1, 2, 3 ….
- Der Bestand unten behält seine Reihenfolge; ausgewählte Bilder tragen dort ihre Nummer im Kreis.
- Reihenfolge ändern: in der Reihe ziehen (PC); Zahl antippen macht das Bild zu Bild 1; ◀ ▶ (Handy); ✕ oder erneuter Klick unten nimmt es heraus, die Nummern schließen sich.
- Höchstens 16 ausgewählt (der Bestand bleibt unbegrenzt); ab 16 ist im Bestand nichts mehr wählbar, ein Hinweis sagt warum.
- Genau diese Reihenfolge geht an reAPI; nach einem Fehler beim Absenden bleibt die Auswahl samt Reihenfolge stehen; der Preis aktualisiert sich bei jeder Änderung.
- Hinweis unter dem Prompt: im Prompt Bild 1, Bild 2 … in dieser Reihenfolge.
- Prompt-Feld wächst beim Schreiben mit, bis zur doppelten Grundhöhe, darüber scrollt es. Am Griff unten rechts lässt es sich von Hand größer oder kleiner ziehen; die gezogene Höhe wird zur neuen Grundhöhe und bleibt gespeichert.

## Nicht in diesem Schritt

- Ordner-Filter oder Suche im Bestand.
- Automatisch eingefügte Bildlegende im Prompt.
- Anzeige der nummerierten Referenzen auf der Statusseite.

## Bauweisen

1. **Eigenes kleines JavaScript (gewählt):** Reihe und Nummern im Browser, die Reihe trägt versteckte Felder `references` in ihrer Reihenfolge. Keine neue Abhängigkeit, schnell, am Handy mit ◀ ▶ bedienbar.
2. **Fertiger Sortier-Baustein (z. B. SortableJS):** verworfen, verstößt gegen „keine neuen Abhängigkeiten“.
3. **Jede Änderung über den Server (htmx):** verworfen, zu träge für Ziehen und Umsortieren.

## Entscheidungen des Umsetzers (bitte prüfen)

1. Die Höhe des Prompt-Felds wird **pro Browser** gespeichert (localStorage), nicht in der Datenbank: Handy und PC haben unterschiedliche Bildschirme.
2. Ohne JavaScript lassen sich keine Referenzen wählen (die übrige App braucht für Preis und Größen ohnehin JavaScript).
3. Die Reihenfolge wird auf dem Server nicht anders geprüft als heute: Pfade, Anzahl ≤ 16, Bilder vorhanden.

## Änderung (17.12.2026, nach 0.3.0)

Auf Wunsch des Nutzers entfallen die Pfeil-Schaltflächen ◀ ▶. Umsortiert wird nur durch Festhalten und Ziehen: mit der Maus sofort, am Touchscreen nach kurzem Halten (ein schnelles Wischen scrollt weiter die Seite). Umgesetzt mit Pointer Events statt HTML5-Drag-and-drop, damit Maus und Finger denselben Weg nehmen. Eine markierte Kachel lässt sich zusätzlich mit den Pfeiltasten verschieben, ohne sichtbare Symbole. Zahl antippen (Bild 1) und ✕ bleiben.
