# Modellauswahl Stufe 2: Google (Nano Banana 3, 2.1, 2 Lite)

Stand: 17.12.2026. Baut auf Stufe 1 auf (`2026-12-17-model-choice-design.md`): Adapter je Modellfamilie mit `capabilities(variant, channel)`, Katalog Anbieter → Modell → Kanal, austauschbarer Felderblock, Grenzen im Browser.

## Warum

Der Nutzer will je Einstellung das passende Modell wählen und Modelle vergleichen, ohne das Atelier zu verlassen. Stufe 2 der fünf bestätigten Stufen bringt Google mit den drei gewählten Modellen.

## Ziele

- Anbieter **Google** mit drei Modellen:

| Modell | Kanäle | Größe | Referenzen | Prompt | Einstellung | Liefert |
|---|---|---|---|---|---|---|
| Nano Banana 3 | standard, official | Seitenverhältnis + Stufe 1k/2k/4k | bis 14 | bis 262.144 Zeichen | Denkstufe | PNG (`output_format: png`) |
| Nano Banana 2.1 | standard, official | Seitenverhältnis + Stufe 1k/2k/4k | bis 14 | bis 262.144 Zeichen | Denkstufe | JPEG |
| Nano Banana 2 Lite | nur einer (kein Kanalfeld) | nur Seitenverhältnis, etwa 1K | bis 10 | bis 20.000 Zeichen | keine | noch unbekannt |

- **Denkstufe** (`thinking_level`: minimal, medium, high). Vorgabe high (meine Wahl): auf standard ohne Aufpreis; auf official kostet sie Tokens, der Preis steht vor dem Senden da.
- **Stufe:** die kleinste, die die Zielgröße abdeckt, wie bei GPT Image 2. Annahme bis zum Testauftrag (Gemini-Größen bei 16:9): 1k ≈ 1376×768, 2k ≈ 2752×1536, 4k ≈ 5504×3072. Danach gilt das Gemessene.
- **Mehrere Bilder:** ein Auftrag pro Bild, parallel; Preise werden addiert (wie GPT Image 2 standard).
- **JPEG von 2.1:** das Original behält sein Format (`.jpg` in `_original/`), im Eingang liegt es als PNG in exakter Zielgröße. Das kann das Atelier schon.
- **Hochgerechnete Größen markieren (Nutzerwahl: Variante C, Ansatz A):** jedes Modell hat eine Pixelgrenze (größtes Bild, das es liefert; ohne Grenze, wenn alle Größen der Tabelle abgedeckt sind). Im Größenfeld steht bei jeder Größe darüber „· hochgerechnet“ (en „upscaled“, tr in der Übersetzung). Wählbar bleibt sie. Das gilt beim Öffnen, nach Modellwechsel und nach Wechsel des Seitenverhältnisses. In Stufe 2 betrifft das nur 2 Lite: Annahme bis zum Test etwa 1376×768 (≈ 1,06 MP), danach der gemessene Wert.

## Nicht in dieser Stufe

- Suche bei Google (`google_search`, `google_image_search`), transparenter Hintergrund, Masken, `task: upscale` und `svg_layering`, Video-Referenzen, Stufe 8k (keine Größe der Tabelle braucht sie).
- Option „Beste Qualität: immer 4k erzeugen“ (Konzept §6): auf standard gleicher Preis, kommt bei Bedarf später.
- Andere Google-Modelle bei reAPI (`gemini-*`, `imagen-4-0`): nicht gewählt.

## Darf nicht passieren

- Ein hochgerechnetes Bild ohne Kennzeichnung beim Wählen der Größe.
- Ein Auftrag mit Werten, die das Modell nicht kennt (der Server prüft wie in Stufe 1).
- Referenzen still weggelassen oder Prompt still gekürzt (Regeln aus Stufe 1; bei 2 Lite greifen sie zum ersten Mal: 10 Referenzen, 20.000 Zeichen).

## Ansätze für die Markierung

- **A – eine Pixelgrenze je Modell (gewählt):** eine Zahl in den Fähigkeiten des Modells. Da das Modell dasselbe Seitenverhältnis liefert wie angefragt, reicht der Vergleich der Pixelzahl. Einfach, bleibt auch in Stufe 3–5 eine Zahl pro Modell.
- **B – genaue Größentabelle je Modell und Seitenverhältnis:** genauer, könnte „liefert 1376×768“ anzeigen, aber die Testaufträge messen nur 16:9; der Rest bliebe geraten und die Tabelle wächst mit jedem Modell.
- **C – aus fertigen Aufträgen lernen:** Markierung erst nach dem ersten bezahlten Auftrag; verworfen.

## Testaufträge (kosten Geld, erst nach „los“)

Vor dem Senden nenne ich Liste und geschätzte Kosten; der Nutzer kann einzelne streichen.

1. Nano Banana 3 standard, 16:9 Full HD (2k), Denkstufe high – ca. 23 Credits
2. Nano Banana 2.1 standard, 16:9 Full HD (2k) – ca. 25 Credits (prüft JPEG und Pixel je Stufe)
3. Nano Banana 2 Lite, 16:9 – ca. 15 Credits (liefert die Pixelgrenze)
4. Nano Banana 3 official, 16:9 Full HD (2k), Denkstufe high – ca. 53 Credits
5. Nano Banana 2.1 official, 16:9 Full HD (2k) – ca. 50 Credits

Zusammen ca. 166 Credits (0,17 $). Ergebnisse (Pixel, Format, Credits) kommen ins Konzept §7 und in die Stufenwahl bzw. Pixelgrenze. Liefert ein Kanal nicht, fliegt er aus dem Katalog und der Nutzer erfährt es.

## Reihenfolge

Bauen und mit dem nachgebauten reAPI testen (auch im Browser), dann die Testaufträge, dann Werte anpassen, dann Version **0.5.0** und auf main.

## Dem Bauenden überlassen

- Grenze für die Dateigröße der Referenzen (die Doku nennt keine; vorsichtiger Wert).
- Texte der Markierung und der Denkstufe in en/de/tr (de „Denkstufe“, „hochgerechnet“).
- Ob die Pixelgrenze auch in der Infozeile erscheint.
