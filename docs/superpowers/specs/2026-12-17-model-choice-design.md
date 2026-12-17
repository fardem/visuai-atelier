# Modellauswahl: Anbieter → Modell → Kanal (Stufe 1: Grundlage + OpenAI)

Stand: 17.12.2026. Gilt für Stufe 1; die Stufen 2–5 bauen darauf auf und bekommen je einen kurzen eigenen Entwurf.

## Warum

Bisher kann das Atelier nur GPT Image 2.6 (Sunburst, Flare). Der Nutzer will je Einstellung das passende Modell wählen und Modelle vergleichen, ohne das Atelier zu verlassen. Gewählt hat er:

- OpenAI: GPT Image (alle)
- Google: Nano Banana 3, 2.1, 2 Lite
- ByteDance: Seedream (alle)
- Alibaba: Qwen, Wan, Z-Image (alle)
- Kuaishou: Kling Image 4.0
- MiniMax: H3 Image (alle)

Die Auswahl soll gestuft sein: **Anbieter → Modell → Kanal** (Wunsch des Nutzers).

Bezeichnung des ersten Felds: nicht „Marke“ (Nutzer). Oberfläche: en „Provider“, de „Anbieter“, tr „Sağlayıcı“; im Code `provider`.

## Stufen (vom Nutzer bestätigt)

1. **Grundlage + OpenAI:** gestufte Auswahl, Felder und Grenzen je Modell, alle GPT-Modelle.
2. **Google:** Nano Banana 3, 2.1, 2 Lite.
3. **ByteDance + MiniMax:** Seedream 5.5, 5.0 Pro/Flash/Lite; MiniMax H3, H3 Highspeed.
4. **Alibaba:** Qwen Image 3.0 (Pro), 2.1, 2; Wan 2.7 Image (Pro); Z-Image (Pro).
5. **Kuaishou:** Kling Image 4.0.

Jede Stufe ist für sich nutzbar und kommt einzeln auf main.

## Ziele (Stufe 1)

- Auf Generieren drei Auswahlfelder: **Anbieter**, **Modell**, **Kanal**. Der Kanal erscheint nur, wenn das Modell mehr als einen hat.
- Die Einstellungsfelder darunter passen zum gewählten Modell und Kanal (z. B. „Komplexität“ nur bei GPT 2.6, „Qualität“ mit den Stufen, die der Kanal kennt).
- Grenzen je Modell gelten in Oberfläche und Server: Zahl der Referenzen, Prompt-Länge, Zahl der Bilder.
- Die Größenauswahl (Seitenverhältnis + Größe, z. B. 16:9 Full HD) bleibt wie sie ist. Jedes Modell bekommt die passende Anfrage, das Ergebnis wird wie heute exakt auf die Zielgröße gebracht (`fit_exact`).
- Preis wie bisher über `estimate_cost`, nach jedem Wechsel neu.
- Die letzte Wahl (Anbieter, Modell, Kanal, Einstellungen) bleibt gespeichert.
- Alle GPT-Modelle von reAPI:
  - GPT Image 2.6 Sunburst, Flare – Kanäle Standard, Adobe, Official (wie bisher)
  - GPT Image 2.5 Sunburst, Flare – Kanäle Standard, Adobe, Official
  - GPT Image 2 – Kanäle Standard, Adobe, Official, Beta

## Nicht-Ziele

- Modelle der Stufen 2–5 (nur die Grundlage muss sie tragen können).
- Midjourney, Kling Long Image (für Produktseiten und Webdesigns, nicht für Filmbilder), Face/Head Swap.
- Masken, Markup, Upscale, animierte Ausgabe, Presets (Konzept Phase 3).

## Was auf keinen Fall passieren darf

- Ein bezahlter Auftrag mit Werten, die das Modell nicht kennt, weil Oberfläche und Server auseinanderlaufen. Der Server prüft jede Anfrage gegen die Fähigkeiten des Modells, bevor etwas gesendet wird.
- Referenzen, die still weggelassen werden, oder ein Prompt, der still gekürzt wird.
- Alte Aufträge (Familie `gpt-image-2.6`) lassen sich nicht mehr anzeigen, neu prüfen oder nach einem Neustart fortsetzen.

## So sieht es aus

```
Prompt [..........................................]
Ausgewählte Referenzen · 3 von 16   (Reihe wie bisher)

Anbieter [OpenAI ▾]   Modell [GPT Image 2.6 Sunburst ▾]   Kanal [standard ▾]
bis 16 Referenzen · bis 10 Bilder · Prompt bis 32.000 Zeichen
Seitenverhältnis [16:9 ▾]  Größe [Full HD · 1920×1080 ▾]
Qualität [max ▾]  Komplexität [high ▾]  Bilder [1]
```

- Wechsel des Anbieters: das Modellfeld zeigt nur dessen Modelle, das erste ist gewählt, beim Kanal der erste (Standard).
- Wechsel von Modell oder Kanal: Einstellungsfelder, Infozeile und Grenzen wechseln mit; Werte, die das neue Modell auch kennt, bleiben stehen, sonst gilt dessen Vorgabe.
- Bei GPT Image 2 Standard steht statt „Qualität“ nichts (das Feld gibt es dort nicht).

## Mehr Referenzen gewählt, als das neue Modell nimmt

Die Auswahl bleibt erhalten (nichts wird still entfernt). Die Reihe markiert die überzähligen Kacheln, ein Hinweis sagt „Dieses Modell nimmt höchstens N Referenzen. Nimm M heraus.“, und Generieren ist gesperrt, bis es passt. Der Server lehnt zu viele ohnehin ab (`error.too_many_references`). In Stufe 1 haben alle GPT-Modelle 16; die Regel greift ab Stufe 2.

## Prompt länger als das neue Modell erlaubt

Das Feld behält den Text; ein Hinweis nennt Länge und Grenze, Generieren ist gesperrt, bis es passt. Der Server lehnt ab (`error.prompt_too_long`). In Stufe 1 haben alle GPT-Modelle 32.000; die Regel greift ab Stufe 2/4.

## Ansätze

1. **Ein Baustein (Adapter) pro Modellfamilie mit einer Tabelle der Fähigkeiten je Modell und Kanal (gewählt).** Passt zum bestehenden Aufbau (`models/`, `get_adapter`), jede Familie wird genau getestet, Zielgröße/Zuschnitt/PNG bleiben verlässlich. Kosten: pro Familie eigener Code.
2. **Formular automatisch aus den reAPI-Schemas (`get_model_schema`).** Deckt alle Modelle auf einmal ab, aber die Schemas sind laut reAPI nur ein Teilvertrag, Größenregeln und Ausgabeformate stehen nicht drin. Exakte Zielgröße und verlässliche Preise wären nicht möglich. Verworfen.
3. **Ein großes Auswahlfeld mit allen Modellen (Gruppen je Anbieter).** Einfacher, aber nicht die gewünschte Stufung. Verworfen.

## Bauweise (Entscheidungen)

- **Katalog:** eine Tabelle im Code: Anbieter → Modelle → Kanäle. Jeder Eintrag nennt Familie, Variante, Kanal, reAPI-Modell-ID und Fähigkeiten:
  - Größenart: `pixels` (BREITExHÖHE), `ratio_tier` (Seitenverhältnis + Stufe 1k/2k/4k) oder `ratio` (nur Seitenverhältnis); erlaubte Seitenverhältnisse und Stufen
  - höchste Zahl Referenzen, höchste Prompt-Länge
  - Zahl der Bilder: in einem Auftrag (`n` bis …) oder als parallele Einzelaufträge
  - Einstellungen mit erlaubten Werten und Vorgaben (z. B. `quality`, `complexity`)
- **Familien in Stufe 1:** `gpt-image-2.6` (bleibt, damit alte Aufträge weiter funktionieren), `gpt-image-2.5`, `gpt-image-2`. Varianten `sunburst`/`flare` bei 2.6 und 2.5; GPT Image 2 hat keine Variante.
- **Keine Datenbankänderung:** Aufträge speichern schon Familie, Variante, Kanal und Modell-ID. Der Anbieter ergibt sich aus der Familie. Modelle ohne Variante (GPT Image 2) speichern eine leere Variante (die Spalte ist `NOT NULL`).
- **Oberfläche:** Anbieter, Modell und Kanal holen bei Änderung per htmx den modellabhängigen Teil des Formulars neu (Felder, Infozeile, Grenzen). Der Preis rechnet danach neu. Das Referenz-Script übernimmt die Grenzen aus dem neuen Teil (Zahl der Referenzen, Prompt-Länge).
- **Größe je Familie:**
  - GPT 2.6 und 2.5: Pixel, beide Kanten auf Vielfache von 16 aufgerundet (wie heute); ob 2.5 dieselben Grenzen hat, klärt der Testauftrag.
  - GPT Image 2: Seitenverhältnis der Zielgröße (alle Verhältnisse der Größentabelle sind erlaubt) und die kleinste Stufe, deren Ausgabe die Zielgröße abdeckt. Welche Pixel 1k/2k/4k liefern, klärt der Testauftrag; bis dahin gilt die Annahme lange Kante ≈ 1024/2048/4096.
  - Danach immer `fit_exact` auf die Zielgröße, wie heute.
- **Zahl der Bilder:** GPT 2.6/2.5 und GPT 2 Adobe/Official per `n`; GPT 2 Standard und Beta als parallele Einzelaufträge (Schema: `n` nur 1 bzw. nicht vorhanden). Das Auftragssystem kann mehrere Teilaufträge schon.
- **Einstellungen je Kanal (laut Schema 17.12.2026):**
  - 2.6 alle Kanäle: quality auto…max, complexity low/medium/high
  - 2.5 alle Kanäle: quality auto…max, keine complexity
  - GPT 2 Adobe/Official: quality auto/low/medium/high
  - GPT 2 Standard/Beta: keine quality
  - Format: immer PNG speichern (wie heute); wo das Modell `output_format` kennt, `png` anfordern.
- **Gespeicherte Wahl:** `ui.last_generation` bekommt Anbieter/Modell/Kanal dazu. Gibt es das gespeicherte Modell nicht mehr, gilt die Vorgabe (GPT Image 2.6 Sunburst, Standard).
- **Vorgabe** bleibt GPT Image 2.6 Sunburst, Standard, quality max, complexity high.

## Preise (reAPI-Seiten, 17.12.2026)

- GPT Image 2.6: Standard 0,010 $ pro Bild, Adobe high 0,035 $, Official nach Tokens (Full HD max ca. 0,12 $).
- GPT Image 2.5: Standard 0,010 $ pro Bild unabhängig von der Qualität; Adobe low/medium 0,015 $, sonst 0,035 $; Official „ab 0,002 $“ (Rest nicht angegeben).
- GPT Image 2: Standard 0,010 $ für 1k/2k/4k; Adobe low/medium 0,015 $, auto/high 0,035 $; Official und Beta nicht angegeben.

## Testaufträge (kosten Geld, erst nach „los“)

Vorher kostenlos mit `estimate_cost` geschätzt und dem Nutzer genannt. Vorschlag:

1. GPT Image 2.5 Flare, Standard, 16:9 Full HD (prüft Pixelregeln von 2.5)
2. GPT Image 2, Standard, 16:9 Full HD (prüft, welche Pixel 2k liefert)
3. GPT Image 2, Official, 16:9 Full HD (Preis und Größe)
4. GPT Image 2, Beta, 16:9 Full HD (ob der Kanal liefert)

Erwartet zusammen deutlich unter 1 $. Ergebnisse (gelieferte Größe, Format, tatsächliche Credits) kommen ins Konzept und in die Katalogtabelle.

Reihenfolge: bauen und mit dem nachgebauten reAPI testen, dann die Testaufträge, dann Tabelle anpassen, erst danach auf main. Liefert ein Kanal im Test nicht (z. B. Beta), fliegt er aus dem Katalog und der Nutzer erfährt es.

## Für die Stufen 2–5 schon mitgedacht

Die Grundlage muss tragen: Seitenverhältnis + Stufe (Nano Banana, Kling, Qwen 2.1), nur Seitenverhältnis (Nano Banana 2 Lite, Z-Image, Qwen 2), Referenzen von 16 bis 0, Prompt-Grenzen bis hinunter zu 800 Zeichen, parallele Einzelaufträge, JPEG-Ausgabe (wird als PNG gespeichert, Konzept §6), Modelle ohne passendes Seitenverhältnis (nächstes nehmen, dann zuschneiden), eigene Einstellungen (Denkstufe), Referenzen mit Namen (Kling @name).

## Dem Bauenden überlassen

- Form der Katalogtabelle und Namen der Felder im Formular.
- Wie das Referenz-Script die neuen Grenzen erfährt (z. B. Datenattribute am ausgetauschten Teil).
- Texte der Hinweise in en/de/tr.
- Version: 0.4.0.
