# Modellauswahl Stufe 4 – Alibaba und Kuaishou Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Neun neue Modelle im Katalog: Alibaba (Qwen Image 3.0 Pro, 3.0, 2.1, 2, Wan 2.7 Image Pro, Wan 2.7 Image,
Z-Image Pro, Z-Image) und Kuaishou (Kling Image 4), Version 0.12.0.

**Architecture:** Je Modellfamilie ein Adapter nach dem Muster von `models/minimax.py` und `models/seedream.py`, in
`models/__init__.py` registriert. Drei kleine Größenhelfer in `models/sizes.py`. Einstellungen bekommen einen
optionalen Hinweis; Modelle ohne Referenzen (`max_references == 0`) bekommen eigene Texte auf der Seite „Generate“.

**Tech Stack:** Python 3.13, FastAPI, Jinja2, HTMX, pytest (wie bisher).

**Spec:** `docs/superpowers/specs/2026-12-18-model-choice-stage-4-design.md` (Tabelle „Ziele“, Messwerte, „Regeln“).

**Ausführung:** in einem Zug, ohne Zwischenstopps; Kleinigkeiten entscheidet der Ausführende und nennt sie im Bericht.

## Global Constraints

- `CLAUDE.md` §1–5 gelten: Code, Kommentare, Commits Englisch; Texte der Oberfläche nur über `t()` mit denselben
  Schlüsseln in `en.json`, `de.json`, `tr.json`; Kommentare nur, wo der Code eine Frage offenlässt (Messdatum und
  Herkunft einer Zahl gehören dazu), höchstens drei Zeilen, ohne Versions- oder Aufgabennummern.
- Werte der Modelle genau wie in der Spec-Tabelle und den Regeln; Messwerte vom 18.12.2026 als Herkunft im Kommentar.
- Pixelangaben an Qwen 3.0 und Wan 2.7 als `"BREITE*HÖHE"` (mit Stern, gemessen).
- Kein Auftrag außerhalb der Grenzen eines Modells; kein hochgerechnetes Bild ohne Markierung; Referenzen und Prompt
  werden nie still weggelassen oder gekürzt.
- Testbefehl: `timeout 600 .venv/bin/pytest` (pyproject setzt `-q`).
- Keine echten reAPI-Aufträge in Tests oder Prüfungen; die Messungen sind gemacht.
- Version `0.12.0` erst in Task 7.

## Review Focus

1. Referenzen gewählt, dann Wechsel auf Z-Image → Hinweis „This model takes no reference images. Remove {extra}.“,
   Generate gesperrt, nichts entfernt (Task 1, Seitentest und Browserprüfung in Task 7).
2. Wan 2.7 Pro, 4K UHD, mit Referenz → `size` höchstens 4.194.304 Pixel (`"2720*1536"`), ohne Referenz
   `"3840*2160"` (Task 3).
3. Qwen 2, 21:9, ohne Referenz → `image_size: "16:9"`; mit Referenz `"21:9"` (Task 2).
4. Qwen 3.0, 4K UHD → `"2560*1440"`, nicht `"3408*1920"` (Kante ≤ 2560, Task 2).
5. Kling mit einer WebP-Referenz → Adapter verlangt PNG/JPEG (`reference_formats`), die Übergabe wandelt um (Task 5).

---

### Task 1: Grundlagen – Hinweis je Einstellung, Modelle ohne Referenzen, Größenhelfer

**Files:**
- Modify: `src/visuai_atelier/models/__init__.py` (`Setting`, `checked_options`)
- Modify: `src/visuai_atelier/models/minimax.py` (`PROMPT_ENHANCEMENT` bekommt seinen Hinweis)
- Modify: `src/visuai_atelier/models/sizes.py`
- Modify: `src/visuai_atelier/web/templates/_model_row.html`, `src/visuai_atelier/web/templates/_library.html`
- Modify: `src/visuai_atelier/i18n/en.json`, `de.json`, `tr.json`
- Modify: `tests/fake_models.py`
- Test: `tests/test_sizes.py` (neu, für die drei Helfer), `tests/test_minimax.py`, `tests/test_generate_web.py`

**Interfaces:**
- Produces:
  - `Setting(name: str, values: tuple[str, ...], default: str, hint: str = "")` – `hint` ist ein i18n-Schlüssel, leer
    heißt kein Hinweis.
  - `fit_edges(width: int, height: int, max_edge: int) -> tuple[int, int]` in `sizes.py`: unverändert, wenn beide
    Kanten ≤ `max_edge`; sonst im selben Verhältnis so verkleinert, dass die längere Kante `max_edge` ist (gerundet).
  - `closest_ratio(aspect: str, accepted: Sequence[str]) -> str`: `aspect`, wenn enthalten; sonst das Verhältnis aus
    `accepted`, dessen Zahlenwert (Breite/Höhe) logarithmisch am nächsten liegt.
  - `smallest_tier(target: SizeOption, tier_pixels: Mapping[str, int]) -> str`: erste Stufe (Reihenfolge des
    Mappings), deren Pixel ≥ Zielpixel; sonst die letzte.
  - `tests/fake_models.py`: `NoReferenceAdapter` (Familie `test-norefs`, `max_references=0`) und
    `use_no_reference_model(monkeypatch)` (Anbieter „Test Lab“, Modell „No refs“), nach dem Muster von `SmallAdapter`.
  - i18n-Schlüssel (alle drei Sprachen):

| Schlüssel | en | de | tr |
|---|---|---|---|
| `generate.prompt_enhancement_hint_plain` | “off” keeps your prompt word for word. | „off“ übernimmt den Prompt wörtlich. | “off” promptu aynen kullanır. |
| `generate.thinking_mode` | Thinking mode | Denkmodus | Düşünme modu |
| `generate.thinking_hint` | Only without reference images. | Wirkt nur ohne Referenzbilder. | Yalnızca referans görsel olmadan etkilidir. |
| `generate.no_references` | This model takes no reference images. | Dieses Modell nimmt keine Referenzbilder. | Bu model referans görsel almaz. |
| `generate.over_no_references` | This model takes no reference images. Remove {extra}. | Dieses Modell nimmt keine Referenzbilder. Nimm {extra} heraus. | Bu model referans görsel almaz. {extra} tanesini çıkarın. |
| `generate.model_info_no_references` | no references · up to {count} images · prompt up to {prompt} characters | keine Referenzen · bis {count} Bilder · Prompt bis {prompt} Zeichen | referans yok · en fazla {count} görsel · prompt en fazla {prompt} karakter |
| `error.no_references` | This model takes no reference images. | Dieses Modell nimmt keine Referenzbilder. | Bu model referans görsel almaz. |

- [ ] **Step 1: Failing tests**

```python
# sizes
assert fit_edges(3840, 2160, 2560) == (2560, 1440)
assert fit_edges(2560, 1080, 2560) == (2560, 1080)
assert fit_edges(1440, 2560, 2048) == (1152, 2048)
assert closest_ratio("21:9", ("1:1", "4:3", "3:4", "16:9", "9:16")) == "16:9"
assert closest_ratio("16:9", ("1:1", "16:9")) == "16:9"
assert smallest_tier(find_size("16:9", "HD"), {"1K": 1376 * 768, "2K": 2752 * 1536}) == "1K"
assert smallest_tier(find_size("16:9", "4K UHD"), {"1K": 1376 * 768, "2K": 2752 * 1536}) == "2K"

# checked_options
def test_checked_options_refuses_references_for_a_model_without_references(): ...
    # max_references=0 and one URL → UserError key "error.no_references"

# MiniMax keeps its own hint
assert PROMPT_ENHANCEMENT.hint == "generate.prompt_enhancement_hint"

# Generate page with use_no_reference_model
def test_model_without_references_shows_its_own_texts(web, monkeypatch):
    # #model-row: data-max-references="0", data-limit-text == t("generate.no_references"),
    # data-over-references-text == t("generate.over_no_references", extra="{extra}"),
    # the limits note uses generate.model_info_no_references; .library-full text is generate.no_references
def test_setting_hint_comes_from_the_setting(web, monkeypatch):
    # a fake setting with hint="generate.thinking_hint" shows that text in its chip panel; a setting without hint shows none
```

- [ ] **Step 2: Run** `timeout 600 .venv/bin/pytest tests/test_sizes.py tests/test_minimax.py tests/test_generate_web.py -k "fit_edges or closest_ratio or smallest_tier or no_reference or hint"` – Expected: FAIL (names missing).

- [ ] **Step 3: Implement**
  - `Setting.hint`; `PROMPT_ENHANCEMENT` in `minimax.py` gets `hint="generate.prompt_enhancement_hint"`.
  - `checked_options`: with `max_references == 0` and references → `UserError(..., "error.no_references")` before the
    existing count check.
  - `_model_row.html`: the chip panel shows `t(setting.hint)` when `setting.hint` (replaces the check on the name
    `prompt_enhancement`); with `caps.max_references == 0` the three data texts and the limits note use the
    `no_references` keys. `_library.html` `.library-full` likewise.
  - `generate.js` needs no change if `fill()` leaves a text without `{max}` intact; check it.
  - The three size helpers in `sizes.py`.

- [ ] **Step 4: Run** the same command – Expected: PASS. Then `timeout 600 .venv/bin/pytest` – all pass.

- [ ] **Step 5: Commit** `Add setting hints, texts for models without references and size helpers`

---

### Task 2: Qwen Image 3.0 / Pro, 2.1 und 2

**Files:**
- Create: `src/visuai_atelier/models/qwen.py`
- Modify: `src/visuai_atelier/models/__init__.py` (import, `ADAPTERS`)
- Test: `tests/test_qwen.py`

**Interfaces:**
- Consumes: `Setting(..., hint=)`, `fit_edges`, `fit_pixel_range`, `closest_ratio`, `smallest_tier` (Task 1).
- Produces: `Qwen3Adapter` (family `qwen-image-3.0`, variants `("", "pro")`), `Qwen21Adapter` (`qwen-image-2.1`),
  `Qwen2Adapter` (`qwen-image-2`); each `channels = ("standard",)`; model id = family, with variant `pro` →
  `qwen-image-3.0-pro`. Module constant `PROMPT_ENHANCEMENT_OFF = Setting("prompt_enhancement", ("on", "off"), "off",
  hint="generate.prompt_enhancement_hint_plain")` and `PROMPT_ENHANCEMENT_ON` (same, default `"on"`), reused by Task 4.

Values (spec table): Qwen 3.0/Pro 3 references, prompt 20.000, count 6, `max_pixels` 6.553.600, references ≤ 10 MB;
Qwen 2.1 10 references, prompt 5.000, count 10, `max_pixels` 4.227.072, references ≤ 30 MB and ≤ 25.000.000 px;
Qwen 2 1 reference, prompt 800, count 10, `max_pixels` 2.073.600, references ≤ 10 MB. `reference_formats` None.

- [ ] **Step 1: Failing tests** (spec helper like `tests/test_minimax.py`; URLs as there)

```python
def test_qwen3_payload_exact_pixels_one_task():
    # variant "pro", 16:9 Full HD, 2 refs, count 3, options {}
    assert payloads == [{"model": "qwen-image-3.0-pro", "prompt": PROMPT, "size": "1920*1080", "n": 3,
                         "prompt_extend": False, "image_urls": list(URLS)}]
def test_qwen3_caps_4k_to_2560_edges():           # 4K UHD → "size": "2560*1440"
def test_qwen3_without_references_has_no_image_urls():
def test_qwen3_prompt_enhancement_on():           # options {"prompt_enhancement": "on"} → "prompt_extend": True
def test_qwen21_one_task_per_image_with_level():
    # 16:9 Full HD, count 2, 1 ref → 2 payloads, each {"model": "qwen-image-2.1", "prompt": PROMPT,
    #   "aspect_ratio": "16:9", "resolution": "2K", "output_format": "png", "enhance_prompt": True, "image_urls": [URLS[0]]}
def test_qwen21_hd_takes_1k():                    # 16:9 HD → "resolution": "1K"
def test_qwen21_keeps_21_9():                     # 21:9 → "aspect_ratio": "21:9"
def test_qwen2_payload_with_reference():
    # 21:9, 1 ref → {"model": "qwen-image-2", "prompt": PROMPT, "image_size": "21:9", "output_format": "png",
    #   "image_url": URLS[0]}
def test_qwen2_21_9_without_reference_asks_16_9():  # "image_size": "16:9", no "image_url" key
def test_qwen2_two_references_refused():          # UserError "error.too_many_references"
@pytest.mark.parametrize  # capabilities per family/variant: (max_references, max_prompt_chars, max_count, settings, max_pixels)
```

- [ ] **Step 2: Run** `timeout 600 .venv/bin/pytest tests/test_qwen.py` – Expected: FAIL (module missing).

- [ ] **Step 3: Implement** `qwen.py`: model id check like `MiniMaxH3Adapter.model_id`; `checked_options` first.
  Qwen 3.0 size: `fit_edges(w, h, 2560)` then `fit_pixel_range(..., 262_144, 6_553_600)`. Qwen 2.1 levels
  `{"1K": 1376 * 768, "2K": 2752 * 1536}` (measured at 16:9). Qwen 2 ratios: with reference
  `("1:1", "2:3", "3:2", "3:4", "4:3", "9:16", "16:9", "21:9")`, without `("1:1", "3:4", "4:3", "9:16", "16:9")`.
  Register the three adapters in `models/__init__.py`.

- [ ] **Step 4: Run** `timeout 600 .venv/bin/pytest tests/test_qwen.py` – PASS.

- [ ] **Step 5: Commit** `Add Qwen Image 3.0, 2.1 and 2 adapters`

---

### Task 3: Wan 2.7 Image / Pro

**Files:**
- Create: `src/visuai_atelier/models/wan.py`
- Modify: `src/visuai_atelier/models/__init__.py`
- Test: `tests/test_wan.py`

**Interfaces:**
- Consumes: `Setting(..., hint=)`, `fit_pixel_range` (Task 1 and existing).
- Produces: `WanAdapter` (family `wan2.7-image`, variants `("", "pro")`, channels `("standard",)`), model ids
  `wan2.7-image` / `wan2.7-image-pro`. `THINKING_MODE = Setting("thinking_mode", ("on", "off"), "on",
  hint="generate.thinking_hint")`.

Values: 9 references (≤ 10 MB), prompt 5.000, count 4, `max_pixels` 4.194.304 for both variants. Request size via
`fit_pixel_range(w, h, 786_432, limit)` with limit 8.294.400 for `pro` without references, else 4.194.304.

- [ ] **Step 1: Failing tests**

```python
def test_wan_payload():
    # "", 16:9 Full HD, 2 refs, count 2 → [{"model": "wan2.7-image", "prompt": PROMPT, "size": "1920*1080", "n": 2,
    #   "watermark": False, "thinking_mode": True, "image_urls": list(URLS)}]
def test_wan_pro_4k_without_references():   # → "size": "3840*2160"
def test_wan_pro_4k_with_reference_stays_at_2k_pixels():   # → "size": "2720*1536"
def test_wan_standard_4k():                 # → "size": "2720*1536"
def test_wan_xga_unchanged():               # 4:3 XGA → "size": "1024*768"
def test_wan_thinking_off():                # → "thinking_mode": False
def test_wan_capabilities():                # (9, 5000, 4, (THINKING_MODE,), 4_194_304) for "" and "pro"
```

- [ ] **Step 2: Run** `timeout 600 .venv/bin/pytest tests/test_wan.py` – FAIL.
- [ ] **Step 3: Implement** `wan.py`, register it.
- [ ] **Step 4: Run** – PASS.
- [ ] **Step 5: Commit** `Add Wan 2.7 Image adapter`

---

### Task 4: Z-Image / Z-Image Pro

**Files:**
- Create: `src/visuai_atelier/models/z_image.py`
- Modify: `src/visuai_atelier/models/__init__.py`
- Test: `tests/test_z_image.py`

**Interfaces:**
- Consumes: `closest_ratio`, `fit_edges` (Task 1), `PROMPT_ENHANCEMENT_OFF` (Task 2).
- Produces: `ZImageAdapter` (family `z-image`), `ZImageProAdapter` (family `z-image-pro`); variants `("",)`, channels
  `("standard",)`, `max_references = 0` in their capabilities.

Values: Z-Image prompt 1.000, count 10, no settings, `max_pixels` 921.600, ratios `("1:1", "4:3", "3:4", "16:9",
"9:16")`. Z-Image Pro prompt 32.000, count 10, `(PROMPT_ENHANCEMENT_OFF,)`, `max_pixels` 6.553.600, edges ≤ 2560.
One task per image for both.

- [ ] **Step 1: Failing tests**

```python
def test_z_image_one_task_per_image():      # 16:9, count 2 → 2 × {"model": "z-image", "prompt": PROMPT, "aspect_ratio": "16:9"}
def test_z_image_21_9_asks_16_9():
def test_z_image_pro_exact_pixels():        # Full HD → {"model": "z-image-pro", "prompt": PROMPT, "width": 1920, "height": 1080, "prompt_extend": False}
def test_z_image_pro_4k_capped():           # 4K UHD → width 2560, height 1440
def test_z_image_refuses_references():      # one URL → UserError "error.no_references", both families
def test_z_image_capabilities():            # (0, 1000, 10, (), 921_600) and (0, 32_000, 10, (PROMPT_ENHANCEMENT_OFF,), 6_553_600)
```

- [ ] **Step 2–4:** run `timeout 600 .venv/bin/pytest tests/test_z_image.py` (FAIL), implement and register, run (PASS).
- [ ] **Step 5: Commit** `Add Z-Image and Z-Image Pro adapters`

---

### Task 5: Kling Image 4

**Files:**
- Create: `src/visuai_atelier/models/kling.py`
- Modify: `src/visuai_atelier/models/__init__.py`
- Test: `tests/test_kling.py`

**Interfaces:**
- Consumes: `smallest_tier` (Task 1).
- Produces: `KlingImage4Adapter` (family `kling-image-4-0`, variants `("",)`, channels `("standard",)`),
  `reference_formats = ("png", "jpg")`, `max_reference_bytes = 30 MB`.

Values: 10 references, prompt 21.000, count 9, no settings, `max_pixels` None. Levels `{"2k": 4_194_304,
"4k": 16_777_216}`. All six aspect ratios of the size table are accepted as they are.

- [ ] **Step 1: Failing tests**

```python
def test_kling_payload():
    # 16:9 QHD, 2 refs, count 3 → [{"model": "kling-image-4-0",
    #   "contents": [{"type": "prompt", "text": PROMPT}, {"type": "refer_image", "url": URLS[0]},
    #                {"type": "refer_image", "url": URLS[1]}],
    #   "settings": {"resolution": "2k", "aspect_ratio": "16:9", "n": 3},
    #   "options": {"watermark_info": {"enabled": False}}}]
def test_kling_4k_uhd_takes_4k():
def test_kling_1_1_2k_takes_2k():
def test_kling_21_9():                       # "aspect_ratio": "21:9"
def test_kling_takes_png_and_jpeg_references_only():   # adapter.reference_formats == ("png", "jpg")
def test_kling_capabilities():               # (10, 21_000, 9, (), None)
```

- [ ] **Step 2–4:** run `timeout 600 .venv/bin/pytest tests/test_kling.py` (FAIL), implement and register, run (PASS).
- [ ] **Step 5: Commit** `Add Kling Image 4 adapter`

---

### Task 6: Katalog – Alibaba und Kuaishou

**Files:**
- Modify: `src/visuai_atelier/models/catalog.py`
- Test: `tests/test_catalog.py`, `tests/test_generate_web.py`

**Interfaces:**
- Consumes: the adapters of Tasks 2–5.
- Produces: `PROVIDERS` gains, after MiniMax:

```python
Provider("alibaba", "Alibaba", (
    _model("Qwen Image 3.0 Pro", "qwen-image-3.0", "pro"),
    _model("Qwen Image 3.0", "qwen-image-3.0"),
    _model("Qwen Image 2.1", "qwen-image-2.1"),
    _model("Qwen Image 2", "qwen-image-2"),
    _model("Wan 2.7 Image Pro", "wan2.7-image", "pro"),
    _model("Wan 2.7 Image", "wan2.7-image"),
    _model("Z-Image Pro", "z-image-pro"),
    _model("Z-Image", "z-image"),
)),
Provider("kuaishou", "Kuaishou", (_model("Kling Image 4", "kling-image-4-0"),)),
```

- [ ] **Step 1: Failing tests**
  - `test_alibaba_models_in_order` and `test_kuaishou_models_in_order` like `test_minimax_models_in_order`
    (keys `qwen-image-3.0:pro`, `qwen-image-3.0`, …, `kling-image-4-0`).
  - `test_every_catalog_model_has_an_adapter` already covers the new ones.
  - In `tests/test_generate_web.py`, following the existing tests that send a job through the fake reAPI client:
    `test_new_models_send_their_payload` parametrized over the nine model keys: a job with prompt, 16:9 Full HD and
    no references is created and the submitted payload has the right `model` id; for Kling the prompt sits in
    `contents[0]["text"]`.
  - `test_switching_to_z_image_with_references_blocks_generate`: model fields for `z-image` with one selected
    reference show `generate.over_no_references`.
- [ ] **Step 2: Run** `timeout 600 .venv/bin/pytest tests/test_catalog.py tests/test_generate_web.py -k "alibaba or kuaishou or new_models or z_image"` – FAIL.
- [ ] **Step 3: Implement** the two providers.
- [ ] **Step 4: Run** the same – PASS; then `timeout 600 .venv/bin/pytest` – all pass.
- [ ] **Step 5: Commit** `Offer the Alibaba and Kuaishou models`

---

### Task 7: Doku, Version 0.12.0, Prüfung im Browser

**Files:**
- Modify: `docs/concept.md` (§7: Abschnitte „Qwen Image (Alibaba)“, „Wan 2.7 (Alibaba)“, „Z-Image (Alibaba)“,
  „Kling Image 4 (Kuaishou)“ mit den Werten und Messwerten der Spec; §15 Punkt zu Alibaba/Kuaishou als erledigt)
- Modify: `README.md` (Abschnitt „Models“: Tabelle um neun Zeilen; „Every model takes up to 10 images per job“
  durch die tatsächlichen Höchstzahlen ersetzen; Zeilen zu Pixel/Stufe/Seitenverhältnis, „upscaled“, Thinking mode,
  Prompt enhancement, Modelle ohne Referenzen, Kling nur PNG/JPEG)
- Modify: `CHANGELOG.md` (`## [0.12.0] - 2026-12-18`, Added: die neun Modelle mit Anbieter; Changed: Hinweis je
  Einstellung)
- Modify: `src/visuai_atelier/__init__.py` (`__version__ = "0.12.0"`)

- [ ] **Step 1:** Write the docs (English README/CHANGELOG, German concept, CLAUDE.md §1–2).
- [ ] **Step 2:** Browser check in scratch with the fake server (`serve_fake.py`, sample data, port of your choice):
  Generate page, model chip → Alibaba and Kuaishou with their models; Qwen 3.0 shows Prompt enhancement (off) with
  the plain hint; Wan shows Thinking mode (on) with its hint; Z-Image with two references selected shows the
  no-references note and Generate stays disabled; Kling shows no setting chips; the size list marks 4K UHD
  “upscaled” for Qwen 3.0, Wan, Z-Image Pro and not for Kling; phone width 390 px for one of them. Screenshots in
  scratch, results in the report.
- [ ] **Step 3: Run** `timeout 600 .venv/bin/pytest` – all pass.
- [ ] **Step 4: Commit** `Document the Alibaba and Kling models, version 0.12.0`
