# Modellauswahl Stufe 4: Alibaba (Qwen, Wan, Z-Image) und Kuaishou (Kling)

Stand: 18.12.2026. Baut auf Stufe 1–3 auf (`2026-12-17-model-choice-design.md`, `…-stage-2-design.md`,
`…-stage-3-design.md`): Adapter je Modellfamilie mit `capabilities(variant, channel)`, Katalog Anbieter → Modell →
Kanal, Pixelgrenze `max_pixels` mit der Markierung „hochgerechnet“, parallele Einzelaufträge mit Teilfehlern.

## Warum

Der Nutzer will die Alibaba-Modelle und Kling Image 4 im Atelier nutzen und mit den vorhandenen vergleichen. Er hat
die Modelle am 18.12.2026 genannt und den Entwurf in der Unterhaltung freigegeben („Ja, so bauen, Testaufträge sind
erlaubt“).

## Ziele

- Zwei neue Anbieter mit neun Modellen, je ein Kanal (`standard`, kein Kanalfeld):
  - **Alibaba:** Qwen Image 3.0 Pro, Qwen Image 3.0, Qwen Image 2.1, Qwen Image 2, Wan 2.7 Image Pro, Wan 2.7 Image,
    Z-Image Pro, Z-Image.
  - **Kuaishou:** Kling Image 4.
- Werte aus den reAPI-Seiten `https://reapi.ai/docs/<slug>.md` (gelesen 18.12.2026), den Eingabeschemas des
  reAPI-MCP und 23 Testaufträgen vom 18.12.2026 (710 Credits). Wo Doku und Messung sich widersprechen, gilt die Messung.

| Modell | reAPI-ID | Größe im Auftrag | Referenzen | Prompt | Bilder | Einstellung | Pixelgrenze |
|---|---|---|---|---|---|---|---|
| Qwen Image 3.0 Pro | `qwen-image-3.0-pro` | exakte Pixel `size: "B*H"`, 262.144–6.553.600 px, Kante ≤ 2560 | bis 3 (`image_urls`) | 20.000 | `n` bis 6, ein Auftrag | Prompt-Verbesserung | 6.553.600 |
| Qwen Image 3.0 | `qwen-image-3.0` | wie Pro | bis 3 | 20.000 | `n` bis 6 | Prompt-Verbesserung | 6.553.600 |
| Qwen Image 2.1 | `qwen-image-2.1` | `aspect_ratio` + `resolution` 1K/2K | bis 10 (`image_urls`) | 5.000 | 1 je Auftrag, parallel | Prompt-Verbesserung | 4.227.072 |
| Qwen Image 2 | `qwen-image-2` | `image_size` (Seitenverhältnis) | 1 (`image_url`) | 800 | 1 je Auftrag, parallel | – | 2.073.600 |
| Wan 2.7 Image Pro | `wan2.7-image-pro` | exakte Pixel `size: "B*H"`, bis 8.294.400 px ohne Referenzen, bis 4.194.304 px mit | bis 9 (`image_urls`) | 5.000 | `n` bis 4 | Thinking | 4.194.304 (siehe unten) |
| Wan 2.7 Image | `wan2.7-image` | exakte Pixel, bis 4.194.304 px | bis 9 | 5.000 | `n` bis 4 | Thinking | 4.194.304 |
| Z-Image Pro | `z-image-pro` | `width`/`height` je 256–2560 | keine | 32.000 (keine Grenze dokumentiert) | 1 je Auftrag, parallel | Prompt-Verbesserung | 6.553.600 |
| Z-Image | `z-image` | `aspect_ratio` (1:1, 4:3, 3:4, 16:9, 9:16) | keine | 1.000 | 1 je Auftrag, parallel | – | 921.600 |
| Kling Image 4 | `kling-image-4-0` | `settings.aspect_ratio` + `settings.resolution` 2k/4k | bis 10 (`contents`, `refer_image`) | 21.000 | `settings.n` bis 9 | – | keine |

### Messwerte (18.12.2026, alle PNG)

| Auftrag | Ergebnis | Credits |
|---|---|---|
| Z-Image, 16:9 | 1280×720 | 5 |
| Z-Image Pro, 1920×1080 | 1920×1080 | 20 |
| Qwen 2, 16:9, ohne Referenz | 2688×1536 | 31 |
| Qwen 2, 16:9, 1 Referenz | 1920×1080 | 31 |
| Qwen 2.1, 16:9 1K | 1376×768 | 20 |
| Qwen 2.1, 16:9 2K, 2 Referenzen | 2752×1536 | 40 |
| Qwen 3.0, `size: "16:9"` + 1K | 1280×720 | 24 |
| Qwen 3.0, `size: "1920*1080"` | 1920×1080 | 24 |
| Qwen 3.0, `size: "3840*2160"` | abgelehnt, 80007 „total pixels must be between 262144 and 6553600“ | 0 |
| Qwen 3.0 Pro, 16:9 2K, 1 Referenz | 2048×1152 | 72 |
| Qwen 3.0 Pro, `size: "2560*1440"`, 1 Referenz | 2560×1440 | 38 |
| Wan 2.7, 16:9 2k | 2048×1152, RGBA | 25 |
| Wan 2.7, 16:9 1k, 2 Referenzen | 1280×720, RGBA | 25 |
| Wan 2.7, `size: "1920*1080"` / mit 1 Referenz / `"1024*768"` | genau so groß, RGBA | je 25 |
| Wan 2.7, `size: "3840*2160"` | abgelehnt, 80003 „exceeds the limit for t2i … 4194304 (2K)“ | 0 |
| Wan 2.7 Pro, 16:9 + `resolution: "4k"` | 2048×1152 (nicht 4K) | 62 |
| Wan 2.7 Pro, `size: "3840*2160"` | 3840×2160 | 62 |
| Wan 2.7 Pro, 4K mit Referenz | abgelehnt, 20003 bzw. 80003 „i2i … 4194304 (2K)“ | 0 |
| Kling 4, 16:9 2k | 2720×1536, RGBA | 60 |
| Kling 4, 21:9 4k, 2 Referenzen | 6272×2651, RGBA | 96 |

### Regeln

- **Exakte Pixel, wo das Modell sie nimmt:** Qwen 3.0/Pro, Wan 2.7/Pro und Z-Image Pro bekommen die Zielgröße in
  Pixeln (Qwen und Wan `"BREITE*HÖHE"`, gemessen; Z-Image Pro `width`/`height`). Das gilt auch für 21:9.
  Liegt die Zielgröße über der Grenze, fordert das Atelier die größte Größe im selben Seitenverhältnis unter der Grenze
  an und rechnet hoch (wie Stufe 3, `fit_pixel_range`); Kanten über 2560 werden bei Qwen und Z-Image Pro ebenfalls
  verkleinert. Betroffen ist nur 4K UHD.
- **Seitenverhältnis plus Stufe** bei Qwen 2.1 und Kling: die kleinste Stufe, die die Zielgröße abdeckt (wie Nano
  Banana). Qwen 2.1: 1K = 1376×768, 2K = 2752×1536 Pixel (bei 16:9 gemessen). Kling: 2k bis 4.194.304 Pixel, sonst 4k.
- **Nur Seitenverhältnis** bei Qwen 2 und Z-Image. Fehlt das Verhältnis der Zielgröße, geht das nächstliegende an
  das Modell (21:9 → 16:9), und das Atelier schneidet wie bisher auf die Zielgröße zu. Qwen 2 nimmt 21:9, 2:3 und 3:2
  nur mit Referenz; ohne Referenz gilt die Ersatzregel.
- **Pixelgrenze für die Markierung „hochgerechnet“:** der kleinste gemessene Wert, damit kein hochgerechnetes Bild
  unmarkiert bleibt.
  - Qwen 2 liefert mit Referenz 1920×1080, ohne 2688×1536: Grenze 2.073.600.
  - Wan 2.7 Pro liefert 4K nur ohne Referenzen: Grenze 4.194.304, 4K UHD ist also markiert, auch wenn ohne Referenz
    echtes 4K kommt.
  - Z-Image: 921.600 (1280×720 bei 16:9).
- **Einstellungen** (Vorgabe in Klammern, gemerkt wie jede Einstellung):
  - Prompt-Verbesserung (bestehende Einstellung `prompt_enhancement`, an/aus): Qwen 3.0/Pro (aus; `prompt_extend`),
    Qwen 2.1 (an; `enhance_prompt`), Z-Image Pro (aus; `prompt_extend`).
  - Thinking an/aus bei Wan 2.7/Pro (an; `thinking_mode`). Wirkt laut Doku nur ohne Referenzen.
- **Mehrere Bilder:** Qwen 3.0 (`n` ≤ 6), Wan (`n` ≤ 4) und Kling (`settings.n` ≤ 9) in einem Auftrag; Qwen 2.1,
  Qwen 2, Z-Image und Z-Image Pro ein Auftrag je Bild, parallel. Höchstzahl je Modell wie in der Tabelle, sonst 10.
- **Ausgabe:** PNG anfordern, wo es ein Feld gibt (Qwen 2.1, Qwen 2); Wasserzeichen aus (`watermark: false` bei Wan,
  `options.watermark_info.enabled: false` bei Kling). Wan und Kling liefern RGBA-PNG; das Atelier speichert sie wie
  jedes andere Ergebnis.
- **Referenzen:**
  - Z-Image und Z-Image Pro nehmen keine. Das Atelier zeigt bei diesen Modellen „Dieses Modell nimmt keine
    Referenzbilder.“ statt des Referenzlimits; gewählte Referenzen sperren das Senden wie ein überschrittenes Limit.
  - Kling nimmt nur JPEG und PNG (WebP wird bei der Übergabe PNG, wie bei Seedream 5.0 Lite), je ≤ 30 MB, jede Seite
    ≥ 300 px, Verhältnis 2:5 bis 5:2. Qwen 2.1: JPEG/PNG/WebP ≤ 30 MB und 25 MP. Qwen 3.0: ≤ 10 MB.
    Wan und Qwen 2: keine Grenzen dokumentiert, das Atelier nimmt 10 MB.
  - Kling versteht im Prompt `@Image1`; „image 1“ hat im Test ebenfalls gewirkt. Der Prompt wird nicht umgeschrieben.
- **Kosten:** Preise vor dem Senden kommen wie bisher von `estimate_cost`. Qwen 3.0 und Kling berechnen 3 Credits je
  Referenz und Auftrag. Qwen 3.0 Pro kostet mit Pixelangabe 35 Credits (gemessen bei 2560×1440), mit `resolution: 2K`
  69: darum Pixel.

## Nicht in dieser Stufe

- Negativ-Prompt (Qwen 3.0, Wan), Seed, transparenter Hintergrund und Maske (Qwen 2.1), `prompt_extend_mode`,
  Wan-Farbpalette, -Regionen (`bbox_list`) und -Serien (`enable_sequential`), Kling-Serien (`result_type: series`),
  Kling-Namen für Referenzen (`id`), Kling Image 4 Long Image.
- Den Prompt für Kling auf `@Image1` umschreiben.

## Darf nicht passieren

- Ein Auftrag außerhalb der Grenzen eines Modells (Pixel, Kanten, Seitenverhältnisse, Referenzzahl, Promptlänge).
- 4K bei Wan 2.7 Pro mit Referenzen (wird abgelehnt) oder `resolution: "4k"` statt Pixeln (liefert nur 2K).
- Eine Referenz an Z-Image oder Z-Image Pro; eine WebP-Referenz an Kling.
- Ein hochgerechnetes Bild ohne Markierung; Referenzen still weggelassen; Prompt still gekürzt.

## Ansätze

- **Größe:**
  - **A – exakte Pixel, wo das Modell sie nimmt (gewählt):** Qwen 3.0 und Wan nehmen sie, obwohl die Modellseiten nur
    Seitenverhältnisse nennen; gemessen genau, auch 21:9, bei Qwen 3.0 Pro billiger.
  - **B – überall Seitenverhältnis + Stufe** (so dem Nutzer vorgeschlagen, vor den Messungen): einheitlich, aber Zuschnitt,
    kein 21:9 bei Qwen 3.0 und Wan, und Wan Pro liefert mit `4k` nur 2K.
- **Mehrere Bilder:** `n` dort, wo das Modell es kennt (ein Auftrag, eine Referenzgebühr), sonst parallel einzeln.
- **Modelle ohne Referenzen:** aufnehmen (der Nutzer hat sie genannt) und die Referenzen sperren, statt sie still
  wegzulassen.

## Für den Bau offen

- Modulaufteilung (z. B. `qwen.py`, `wan.py`, `z_image.py`, `kling.py`), Namen der Einstellung „Thinking“ an/aus.
- Wie die Oberfläche „keine Referenzbilder“ zeigt (Bibliothek, Referenzzeile, Info `i`).
- Konzept §7 (Abschnitte je Modell), README „Models“, CHANGELOG, Version 0.12.0.
