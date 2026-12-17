# Modellauswahl Stufe 3: ByteDance (Seedream) und MiniMax (H3)

Stand: 17.12.2026. Baut auf Stufe 1 und 2 auf (`2026-12-17-model-choice-design.md`, `2026-12-17-model-choice-stage-2-design.md`): Adapter je Modellfamilie mit `capabilities(variant, channel)`, Katalog Anbieter → Modell → Kanal, Pixelgrenze `max_pixels` mit der Markierung „hochgerechnet“, parallele Einzelaufträge mit Teilfehlern.

## Warum

Der Nutzer will je Einstellung das passende Modell wählen und Modelle vergleichen, ohne das Atelier zu verlassen. Stufe 3 der fünf bestätigten Stufen bringt ByteDance (alle Seedream-Modelle bei reAPI) und MiniMax (alle H3-Modelle).

## Ziele

- Zwei neue Anbieter mit sechs Modellen, je ein Kanal (kein Kanalfeld). Werte aus der reAPI-Doku vom 17.12.2026 (Modellseiten und API-Referenz):

| Anbieter | Modell | reAPI-ID | Größe | Referenzen | Prompt | Einstellung | Pixelgrenze |
|---|---|---|---|---|---|---|---|
| ByteDance | Seedream 5.5 | `doubao-seedream-5-5` | exakte Pixel, 921.600–8.294.400 px | bis 10 (`image`) | 32.000 (Annahme, Doku schweigt) | – | keine |
| ByteDance | Seedream 5.0 Pro | `doubao-seedream-5-0-pro` | exakte Pixel, 921.600–4.624.220 px | bis 10 (`image_urls`) | 32.000 | – | 4.624.220 |
| ByteDance | Seedream 5.0 Flash | `doubao-seedream-5-0-flash` | exakte Pixel, 921.600–4.624.220 px | bis 10 (`image_urls`) | 32.000 | – | 4.624.220 |
| ByteDance | Seedream 5.0 Lite | `doubao-seedream-5-0-lite` | Seitenverhältnis (`size`) + Stufe (`resolution` 2K/3K/4K) | bis 14 (`image_urls`) | 4.000 | – | keine |
| MiniMax | H3 | `minimax-h3-image` | exakte Pixel, 655.360–20.000.000 px | bis 16 (`images: [{image_url}]`) | 32.000 | Prompt-Verbesserung | keine |
| MiniMax | H3 Highspeed | `minimax-h3-image-highspeed` | wie H3 | bis 16 | 32.000 | Prompt-Verbesserung | keine |

- **Exakte Pixel, wo das Modell sie nimmt** (meine Wahl): `size: "BREITExHÖHE"` der Zielgröße; das Bild kommt dann ohne Zuschnitt zurück. Alle Seitenverhältnisse der Größentabelle liegen in den erlaubten Bereichen (Seedream 1:16–16:1, MiniMax 1:3–3:1; 21:9 ≈ 2,37).
  - **Unter dem Minimum** (XGA 1024×768 = 786.432 px bei Seedream): das Atelier fordert die kleinste Größe im selben Seitenverhältnis an, die das Minimum erreicht, und verkleinert danach auf die Zielgröße. Nichts wird hochgerechnet, keine Markierung.
  - **Über dem Maximum** (4K UHD bei 5.0 Pro und Flash): das Atelier fordert die größte Größe im selben Seitenverhältnis unter dem Maximum an und rechnet hoch; das Größenfeld zeigt „hochgerechnet“ (Pixelgrenze 4.624.220).
- **Seedream 5.0 Lite:** Seitenverhältnis in `size`, dazu die kleinste Stufe, die die Zielgröße abdeckt (wie Nano Banana). Pixel je Stufe laut Doku: 1:1 2K 2048×2048, 3K 3072×3072, 4K 4096×4096; 16:9 2K 2848×1600, 3K 4096×2304, 4K 5504×3040. 1K gibt es nicht. Preis gleich für alle Stufen.
- **Prompt-Verbesserung bei MiniMax (Nutzerwahl: Einstellung, Vorgabe an):** MiniMax schreibt den Prompt standardmäßig um. Einstellung „Prompt-Verbesserung“ mit an/aus, Vorgabe **an** (die Vorgabe des Modells); „aus“ schickt `disable_prompt_enhanced: true`, dann geht der Prompt wörtlich ans Modell. Das ist möglich, weil das Atelier immer exakte Pixel schickt. Die letzte Wahl merkt sich das Atelier wie jede Einstellung.
- **Mehrere Bilder:**
  - Seedream: ein Auftrag pro Bild, parallel, Preise addiert. 5.5, Pro und Flash kennen kein `n`; bei Lite würde `n > 1` eine zusammenhängende Bildserie erzeugen statt unabhängiger Varianten.
  - MiniMax: alle Bilder in einem Auftrag (`n` bis 10).
  - Höchstens 10 Bilder je Auftrag bei allen sechs.
- **Ausgabe:** PNG anfordern (`output_format: png`), Wasserzeichen aus (`watermark: false` bei Seedream, `aigc_watermark: false` bei MiniMax; ausdrücklich gesendet, auch wo es die Vorgabe ist). Das Original behält sein Format, im Eingang liegt PNG in exakter Zielgröße (wie bisher).
- **Referenzen:**
  - Lite nimmt nur JPEG und PNG (je ≤ 10 MB, ≤ 36 MP). WebP-Referenzen wandelt das Atelier bei der Übergabe in PNG um; die Adapter sagen, welche Formate sie nehmen.
  - Grenzen für die Dateigröße (größere werden wie bisher bei der Übergabe verkleinert): 5.5 und Flash 30 MB, Pro 10 MB (Doku schweigt, vorsichtig), Lite 10 MB, MiniMax 30 MB (erlaubt wären 64 MiB).
- **Kosten:** Seedream 5.0 Pro berechnet ein Bild auch, wenn die Inhaltssperre es blockiert (Fehler 80006); das Atelier zählt solche Credits schon mit (Teilfehler aus Stufe 2). MiniMax rechnet nach Tokens ab; die Schätzung vor dem Senden (ca. 31 bzw. 62 Credits) kann vom Endpreis abweichen, die Kosten zeigen den echten.

## Nicht in dieser Stufe

- Transparenter Hintergrund (`background`), Ebenen-Zerlegung (`layer_decomposition`), Serien bei Lite (`sequential_image_generation`), Inhaltsfilter aus (`content_filter: false`), Prompt-Optimierung „fast“ bei 5.0 Pro, `output_compression` bei MiniMax.
- Den von MiniMax umgeschriebenen Prompt (`revised_prompt`) anzeigen oder speichern: kann später kommen.
- Andere Modelle bei reAPI.

## Darf nicht passieren

- Ein Auftrag mit einer Pixelgröße außerhalb der Grenzen des Modells (Seedream 5.5 und Flash lehnen sie ab).
- Eine WebP-Referenz an Seedream 5.0 Lite.
- Mehrere Lite-Bilder als zusammenhängende Serie statt unabhängiger Varianten.
- Ein hochgerechnetes Bild ohne Kennzeichnung im Größenfeld; Referenzen still weggelassen oder Prompt still gekürzt (Regeln aus Stufe 1 und 2; Lite greift mit 4.000 Zeichen).

## Ansätze

- **Größe:**
  - **A – exakte Pixel, wo möglich (gewählt):** fünf der sechs Modelle nehmen Pixel; kein Zuschnitt, volle Auflösung, die Pixelgrenze ergibt sich aus der Doku.
  - **B – überall Seitenverhältnis + Stufe:** einheitlich, aber Seedream 5.5 kennt keine Seitenverhältnisse, und die Stufen liefern andere Pixel als die Zielgröße (Zuschnitt).
- **Mehrere Bilder bei Seedream:** parallel einzeln (gewählt) statt `n`, weil nur Lite `n` kennt und es dort eine Serie erzeugt.
- **Prompt-Verbesserung:** Einstellung mit Vorgabe an (Nutzerwahl); verworfen: Vorgabe aus, keine Einstellung.

## Testaufträge (kosten Geld, erst nach „los“)

Vor dem Senden nenne ich Liste und geschätzte Kosten; der Nutzer kann einzelne streichen. Alle 16:9 Full HD (1920×1080):

1. Seedream 5.5 – ca. 17 Credits
2. Seedream 5.0 Pro – ca. 32 Credits
3. Seedream 5.0 Flash – ca. 14 Credits
4. Seedream 5.0 Lite (Stufe 2K) – ca. 31 Credits
5. MiniMax H3, Prompt-Verbesserung an – ca. 31 Credits
6. MiniMax H3 Highspeed, Prompt-Verbesserung aus – ca. 62 Credits

Zusammen ca. 187 Credits (0,19 $). Geprüft werden Pixel, Format und echte Credits; die Ergebnisse kommen ins Konzept §7. Liefert ein Modell nicht, fliegt es aus dem Katalog und der Nutzer erfährt es.

## Reihenfolge

Bauen und mit dem nachgebauten reAPI testen (auch im Browser), dann die Testaufträge, dann Werte anpassen, dann Version **0.7.0** und auf main.

## Dem Bauenden überlassen

- Rundung der angepassten Pixelgrößen (unter dem Minimum, über dem Maximum): Vielfache von 16 o. ä., solange die Grenzen eingehalten werden.
- Pixel je Lite-Stufe für Seitenverhältnisse, die die Doku nicht nennt (Fläche der Stufe wie bei 1:1 annehmen).
- Texte der Einstellung in en/de/tr (de „Prompt-Verbesserung“).
