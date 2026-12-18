# Neues Design, Anmeldung und reAPI-Einstellungen (0.9.0 bis 0.11.0)

Stand: 18.12.2026. Entwurf, wartet auf Freigabe.

Entwürfe in [`2026-12-18-redesign/`](2026-12-18-redesign/): `farbe.png` (Farbe), `logo.png`, `logo-b.svg`, `logo-c.svg`
(Logo), `generieren.png` und `entwurf-generieren.html` (Generieren-Seite), `referenzleiste.png` (Referenzreihe in vier
Zuständen), `handy-und-bausteine.png` (Handy und Bausteine). Die großen aufgeklappten Menüs unter dem Seitenentwurf
zeigen nur, was ein Chip beim Anklicken öffnet; sie sind kein Teil der Seite.

## Warum

Der Nutzer hat die App parallel von Google AI Studio umbauen lassen (`fardem/visuai-atelier-gem`) und findet deren
Aussehen und Ablauf besser. Er will Googles Aussehen ganz und den Ablauf weitgehend übernehmen, und zwar in unserer
Version („wie wir unsere Version aufhübschen“), wo möglich besser als Google. Dazu kommen eine eigene Anmeldung
(vorerst ein Benutzer) und die reAPI-Werte in den Einstellungen statt in `.env`: Schlüssel und Adressen ändern sich,
mit dem Server haben sie nichts zu tun.

**Von Google übernehmen:** dunkle Flächen in klaren Stufen, die drei Schriften, Hover-Zustände, Projektkarten mit
Mosaik und Zahlen, Kopfleiste mit Projektwechsel und Eingangs-Zähler, Generieren zweispaltig mit Bibliothek
(Referenzen / Zuletzt, Suche, Ordnerfilter, Hochladen per Ziehen), „Als Referenz nutzen“, Großansicht mit Bilddetails,
Galerie mit Ordnerbaum, Brotkrumen, Suche, Ansichtsgröße und Ziehen auf Ordner, Meldungen nach Aktionen, Aufträge und
Kosten als Reiter, leere Zustände, Ordnervorlage für neue Projekte, Einstellungskarten.

**Nicht übernehmen** (geprüft):
- Googles Code: TypeScript-Neubau ohne einen Test; der Docker-Build ist kaputt (das Dockerfile baut noch Python aus
  `src/`, das es nicht mehr gibt); Port fest 3000.
- Fehlende Sicherheitsnetze: keine Prüfung der NAS-Markerdatei, stilles Ausweichen in einen Temp-Ordner, keine
  Wiederaufnahme laufender Aufträge nach Neustart, verschluckte Fehler im Datenspeicher.
- Anmeldung: Der erste Besucher setzt das Passwort; jeder Neustart meldet ab; Abmelden und Passwortwechsel beenden
  andere Sitzungen nicht; `X-Forwarded-For` wird jedem geglaubt, die Sperre nach Fehlversuchen ist dadurch umgehbar.
- Speichern der reAPI-Einstellungen bricht laufende Aufträge ab.
- Schriften vom Google-CDN (Datenschutz).
- Oberfläche: Generieren-Einstellungen über viele Zeilen, der Knopf liegt bei 1440 × 900 unter dem sichtbaren
  Bereich; auf dem Handy überlappt die Kopfleiste und die Auswahlleiste verdeckt ein Drittel des Bildschirms; der
  Projektname liegt über dem Mosaik; „Prompt + Setup übernehmen“ erscheint auch ohne Daten und trägt die Werte in der
  Adresse (lange Prompts werden zu lang für den Proxy).

## Ziele

- Googles Aussehen mit Gelb statt Orange, eigenem Logo und Favicon, auf allen Seiten, Desktop und Handy.
- Generieren auf einen Blick: Modell, Prompt, Referenzen, Format, Preis und Knopf ohne Scrollen bei 1440 × 900.
- Eine eigene Anmeldung, die auch ohne vorgeschalteten Schutz trägt.
- reAPI-Schlüssel und -Adressen in den Einstellungen, wirksam ohne Neustart.
- Was heute geht, geht danach auch: Aufträge überleben Neustarts, Papierkorb, Markerprüfung, Übergabe über `/webtemp`,
  drei Sprachen, alle bestehenden Tests grün.

## Nicht-Ziele

Helles Design; mehrere Benutzer in der Oberfläche (die Tabellen sind vorbereitet); Rollen; Zwei-Faktor; Anmeldung über
Authelia-Kopfzeilen; gespeicherte Einstellungssätze (im Konzept für später); neue Modelle; Änderungen an der Übergabe
über `/webtemp` und an der Ordnerstruktur bestehender Projekte.

## Anti-Ziele (gescheitert, auch wenn es läuft)

- Verspielte Effekte: nichts folgt dem Mauszeiger, nichts läuft in Schleife oder buhlt um Aufmerksamkeit.
- Orange im Atelier (das gehört zu Kriterion).
- Einstellungen, die mehr Platz brauchen als nötig; ein Generieren-Knopf unter der Falz.
- Speichern in den Einstellungen bricht Aufträge ab; ein Neustart meldet ab.
- `/webtemp` hinter der Anmeldung (reAPI käme nicht mehr an die Referenzen).
- Der Browser lädt etwas von fremden Servern (Schriften, Skripte).

## Ansätze

1. **Googles Aussehen und Ablauf auf unsere Python-App übertragen – gewählt.** FastAPI, Jinja, HTMX, SQLite und die
   Tests bleiben; Oberfläche und Abläufe werden nach Googles Vorbild neu gebaut, Googles Code nehmen wir nicht. Die
   Sicherheitsnetze bleiben, Googles Fehler beheben wir unterwegs. Das ist der Auftrag: unsere Version aufhübschen.
2. **Googles TypeScript-App übernehmen – verworfen:** keine Tests, kaputter Build, fehlende Sicherheitsnetze,
   schwache Anmeldung; fast alles, was wir haben, müsste dort nachgebaut werden.
3. **Nur das CSS tauschen – verworfen:** sähe aus wie Google, aber ohne Bibliothek, Chips, Großansicht, Anmeldung und
   Einstellungen; zu wenig für den Auftrag.

## Vom Nutzer entschieden

- Googles Aussehen ganz übernehmen und wo möglich verbessern. Hover und kurze Übergänge sind erwünscht, nur verspielte,
  nervige Effekte nicht; so war „keine Animationen und Maus-Effekte“ im Konzept gemeint.
- Gelb statt Orange; ein eigenes Logo, das auch als Favicon taugt: Logo B „V.“.
- Der Lichtschein von Logo C kommt als Hintergrund auf die Anmeldeseite.
- Ablauf weitgehend von Google übernehmen.
- Eigene Anmeldung, vorerst ein Benutzer. Authelia bleibt vorerst davor; eine normale Anmeldung mit Name und Passwort
  reicht, ohne Zwei-Faktor.
- Server-Werte bleiben in `.env`; reAPI-Schlüssel, Basis-Adresse und MCP-Adresse kommen in die Einstellungen.
- Generieren: Einstellungen schmal, Zusammengehöriges in einer Zeile, über Klapp-Auswahl; der Knopf direkt unter Prompt
  und Referenzen; die Modellwahl (Anbieter, Modell) kompakt und schnell umschaltbar.
- Referenzen: rechts die Bilder aus dem Referenzordner; angeklickte reihen sich links unter dem Prompt ein und lassen
  sich wie bisher verschieben; ein aus dem Windows-Explorer fallen gelassenes Bild wird direkt in den Referenzordner
  hochgeladen.

## Teil A – Gestaltung

### Farben und Formen

| Zweck | Wert |
|---|---|
| Hintergrund / Fläche / erhöht / Hover | `#0a0b0e` / `#111318` / `#171a21` / `#1e222b` |
| Bildfläche hinter Bildern | `#050608` |
| Linien fein / kräftig | `#232732` / `#323846` |
| Text / zweitrangig / gedämpft | `#f1f3f5` / `#c1c7d0` / `#8b93a1` |
| Gelb / Hover / weiche Fläche / Fokusring / Schrift auf Gelb | `#fbbf24` / `#fcd34d` / `rgba(251,191,36,.14)` / `rgba(251,191,36,.45)` / `#0a0b0e` |
| Fertig / Fehler | `#10b981` / `#ef4444`, je mit weicher Fläche (14 %) |
| Radien | 6 / 10 / 14 px |

Gelb nur für Wichtiges: Hauptknopf, Auswahl, Zähler, aktiver Zustand, Fokus. „Läuft“ ist grau mit kleinem
Drehsymbol. Oben auf jeder Seite ein schwacher, ruhender gelber Lichtschein (radialer Verlauf).

### Schrift

Bricolage Grotesque für Überschriften und Schriftzug, Plus Jakarta Sans für Text, JetBrains Mono für Zahlen, Preise,
Pixelmaße und Zähler. Selbst gehostet unter `static/fonts/` als woff2, nur benutzte Schnitte, Zeichensätze latin und
latin-ext (Türkisch: ğ, ş, ı, İ), `font-display: swap`, die Lizenztexte (SIL OFL 1.1) daneben.

### Logo und Favicon

Gewählt ist **B „V.“** (`logo-b.svg`): gelbe Kachel, dunkles V, Punkt wie in „Visu.AI“; ruhig und bei 16 px noch
scharf. C (`logo-c.svg`, V als Lichtkegel) ist stimmungsvoller, verliert klein aber seine Feinheiten; sein Lichtschein
dient als Hintergrund der Anmeldeseite. Dateien: `favicon.svg`, `favicon.ico` (16 und 32 px), `apple-touch-icon.png`
(180 px); im Kopf das Zeichen mit Schriftzug „Visu.AI Atelier“, der Punkt gelb.

### Bewegung

Hover und Zustandswechsel in 120–160 ms (Farbe, Rahmen; Kacheln heben sich um 2 px); Klappfelder und Großansicht
blenden kurz ein. Bei `prefers-reduced-motion: reduce` keine Bewegung. Einzige Schleife: das Drehsymbol laufender
Aufträge.

### Bausteine – überall gleich

- **Hauptknopf:** gelb mit dunkler Schrift, Hover heller; höchstens einer je Bereich.
- **Nebenknopf:** Fläche mit feiner Linie; Hover erhöht mit kräftiger Linie.
- **Auswahl-Chip:** kleines Etikett, Wert, ▾ („Format 16:9 ▾“). Ein Klick klappt ein Feld mit anklickbaren Werten auf
  (Formen, Zahlen, Listen mit Hinweisen), ein Klick wählt und schließt. Tastatur: Enter/Leertaste öffnen, Pfeile
  wählen, Esc schließt; auf dem geschlossenen, fokussierten Chip schalten ↑/↓ direkt zum vorigen/nächsten Wert. Im
  Klappfeld stecken echte Formularfelder (Radio-Knöpfe); JavaScript öffnet und schließt nur.
- **Umschalter** (Segmente) nur für Ansichten: Referenzen | Zuletzt, Aufträge | Kosten.
- **Kachel:** Bild auf Bildfläche, Radius 10; Hover hebt an und zeigt Werkzeuge; gewählt mit gelbem Rahmen und Nummer
  oder Häkchen; sichtbarer Fokus.
- **Zähler:** kleine gelbe Pille (Eingang, Auswahl).
- **Karte:** Fläche, feine Linie, Radius 14.
- **Meldung:** unten rechts (Handy: über der unteren Leiste), 4 s; nach Löschen und Verwerfen mit „Rückgängig“.
- **Dialog:** für Bestätigungen und kleine Formulare (neues Projekt, neuer Ordner).
- **Leerer Zustand:** Symbol, ein Satz, eine Aktion.
- Symbole als Inline-SVG wie heute (`_icons.html`), Linienstil; fehlende im selben Stil ergänzen.
- `[hidden]` verbirgt immer (bei Google hob `.btn { display: inline-flex }` es auf).

### Rahmen der Seiten

- **Desktop:** Kopfleiste mit Logo, Projekt-Chip (Projekte, „Alle Projekte“, „Neues Projekt“), Navigation Projekte ·
  Generieren · Eingang (Zähler) · Galerie · Aufträge mit markiertem aktivem Punkt; rechts Guthaben (Credits und $),
  Sprache als Kürzel-Chip („DE ▾“), Einstellungen, Abmelden.
- **Handy (unter 640 px):** oben Logo-Zeichen, Projekt-Chip, Guthaben; unten eine feste Leiste Projekte · Generieren ·
  Eingang (Zähler) · Galerie · Mehr (Aufträge, Kosten, Papierkorb, Einstellungen, Sprache, Abmelden), mit Abstand für
  die iPhone-Ränder. Nichts überlappt, keine Leiste verdeckt Inhalt.

## Teil B – Seiten

### Generieren (Entwurf `generieren.png`)

Ab etwa 1100 px zwei Spalten: links die Auftragskarte, rechts die Bibliothek; schmaler eine Spalte, die Bibliothek
unter der Karte. Im Seitenkopf Projektname und der letzte Auftrag („fertig · vor 4 Min · 2 im Eingang“, verlinkt,
aktualisiert sich, solange er läuft).

**Auftragskarte** – ein Formular in vier Zonen:
1. **Modell-Zeile:** ein Chip „OpenAI · GPT Image 2 · standard“. Sein Klappfeld zeigt drei Spalten Anbieter | Modell |
   Kanal und darunter die Grenzen des Modells („bis 16 Referenzen · bis 10 Bilder · Prompt bis 32 000 Zeichen“, aus
   `max_references`, `max_count`, `max_prompt_chars`). Daneben nur die Optionen dieses Modells als Chips (GPT Image:
   Qualität, Komplexität; Nano Banana: Denken; MiniMax: Prompt-Verbesserung; Seedream: keine) und ein (i) mit den
   Grenzen. Wechselt das Modell, wechseln die Chips (wie heute über `/projects/{name}/model-fields`).
2. **Prompt:** wächst mit dem Text, ab etwa 12 Zeilen scrollt er. Darunter rechts „412 / 32 000“ in Mono; über der
   Grenze rot, Generieren gesperrt.
3. **Referenzreihe** (Entwurf `referenzleiste.png`): unsere bisherige Reihe mit 56-px-Kacheln. Reihenfolge = Nummer =
   Reihenfolge an reAPI. Angeklickte Bilder aus der Bibliothek hängen sich hinten an; Ziehen sortiert um (Maus direkt,
   Touch nach kurzem Halten wie heute); Nummer antippen macht das Bild zu Bild 1; ✕ entfernt; ←/→ verschieben die
   fokussierte Kachel. Am Ende eine „+“-Kachel (Dateiauswahl) und der Zähler „3/16“. Leer: gestrichelte Fläche
   „Referenzen rechts anklicken oder Bilder hierher ziehen · Dateien wählen“. Die Reihe nimmt Dateien aus dem
   Explorer an: beim Darüberziehen „Loslassen lädt nach References/“, dann Hochladen nach `References/` und hinten
   anhängen. Was über die Grenze des Modells ginge, wird hochgeladen, aber nicht gewählt, mit Hinweis. Fehlt eine
   gewählte Referenz inzwischen (verschoben, gelöscht), zeigt ihre Kachel „fehlt“, und Generieren bittet, sie zu
   entfernen.
4. **Bild-Zeile:** Chips Format (sechs Seitenverhältnisse als Formen), Größe (Liste mit Pixelmaßen und dem Hinweis
   „hochgerechnet“ wie heute), Anzahl (Zahlen 1 bis zum Maximum des Modells); rechts der Preis „≈ 45 Credits ·
   $0.045“ mit „2 × 1920 × 1080“ darunter (aktualisiert wie heute über `/estimate`) und der gelbe Knopf
   **Generieren**, auch mit Strg/⌘ + Enter. Auf schmalen Bildschirmen bricht die Zeile um, der Knopf wird breit.

Ohne reAPI-Schlüssel ist Generieren gesperrt, mit Hinweis und Link zu den Einstellungen.

**Nach dem Generieren** bleibt die Seite stehen, statt wie heute zur Auftragsseite zu springen: Meldung „Auftrag
gestartet“ mit Link, der Seitenkopf zeigt den Fortschritt, Prompt und Referenzen bleiben für den nächsten Versuch.

**Entwurf je Projekt:** Prompt, Referenzen und Chip-Werte merkt der Browser je Projekt (lokaler Speicher) und stellt
sie beim Öffnen wieder her; ein ✕ am Prompt leert den Entwurf. Ohne Entwurf gelten wie heute die zuletzt benutzten
Einstellungen (`ui.last_generation`).

**Bibliothek** (rechte Karte):
- Umschalter **Referenzen n** | **Zuletzt n**. Referenzen: alle Bilder aus `References/` und `Images/` samt
  Unterordnern (wie heute wählbar), `References/` zuerst, sonst neueste zuerst. Zuletzt: die neuesten Bilder des
  Projekts aus allen Ordnern einschließlich Eingang (bis 60), damit ein frisches Ergebnis gleich Referenz werden kann.
- Suche (Dateiname und Ordner, filtert beim Tippen), Chip „Ordner: Alle ▾“ (Ordnerbaum mit Zahlen, Wahl je Projekt
  gemerkt), Nebenknopf „Hochladen“. Hochladen und Ziehen aus dem Explorer auf die Bibliothek laden nach `References/`.
- Kacheln mit Bild, Dateiname und Ordner. Klick wählt oder wählt ab; gewählt gelb mit derselben Nummer wie in der
  Reihe; Hover hebt an und zeigt ⤢ (Großansicht, ohne zu wählen). Ist die Grenze erreicht, sind ungewählte Kacheln
  gedämpft, mit Hinweis. Vorschaubilder laden erst beim Sichtbarwerden.

**Sprünge von außen:** `?ref=<Pfad>` („Als Referenz nutzen“) hängt das Bild an den Entwurf an, der Prompt bleibt.
`?from=<Auftrag>` („Nochmal mit diesen Einstellungen“) lädt Prompt, Modell, Kanal, Optionen, Format, Größe, Anzahl und
Referenzen dieses Auftrags vom Server und ersetzt den Entwurf (Meldung mit „Rückgängig“); nicht mehr vorhandene
Referenzen fallen mit Hinweis weg.

### Projekte

Karten im Raster: Mosaik der vier neuesten Bilder (bei weniger passt es sich an, ohne Bilder das Logo-Zeichen),
darunter Name, „128 Bilder · 2 im Eingang“ und letzte Aktivität. Das aktuelle Projekt trägt eine kleine gelbe Marke im
Kartenfuß; nichts liegt über dem Mosaik. Klick öffnet Generieren des Projekts. Reihenfolge nach Name wie heute. Der
Hauptknopf „Neues Projekt“ öffnet einen Dialog mit Name und „Ordnervorlage anlegen“ (vorausgewählt, Liste sichtbar),
danach Generieren des neuen Projekts. Die Seite lädt auch mit vielen Projekten auf dem NAS zügig; Zahlen und Mosaik
dürfen zwischengespeichert werden.

**Ordnervorlage:** in den Einstellungen änderbar, ein Pfad je Zeile, geprüft wie das Anlegen von Ordnern. Googles
Ordner lagen in der Projektwurzel und wären bei uns außerhalb der Bibliothek; Vorgabe deshalb in unserer Struktur:
`References/Characters`, `References/Locations`, `References/Sheets`, `Images/Startframes`, `Images/Scenes/Intro`,
`Images/Scenes/Verse_1`, `Images/Scenes/Chorus`.

### Galerie

- Links (ab 1024 px) der Ordnerbaum mit Zahlen, auf- und zuklappbar, der aktuelle Ordner markiert; unten Eingang und
  Papierkorb mit Zahlen. Bilder auf einen Ordner im Baum ziehen verschiebt sie. Auf dem Handy wird der Baum zum Chip
  „Ordner ▾“.
- Oben Brotkrumen, darunter die Unterordner als Chips (sie ersetzen die Ordner-Kacheln aus 0.8.0); Suche; Chips
  Sortieren (die vier Sortierungen aus 0.8.0) und Ansicht (groß/klein); Nebenknöpfe Hochladen (in den angezeigten
  Ordner, auch per Ziehen aus dem Explorer) und Neuer Ordner.
- Inhalt wie in 0.8.0: Abschnitte je Ordner, aufklappbar, mit Pfad und Anzahl.
- Kachel: Klick öffnet die Großansicht; Hover zeigt Häkchen und Werkzeuge (Umbenennen, Herunterladen, Löschen). Ist
  etwas gewählt, wählt ein Klick.
- Die Auswahlleiste unten erscheint erst ab einem gewählten Bild: „3 ausgewählt · Verschieben nach ▾ · Als Referenz
  nutzen · Löschen · ✕“.

### Eingang

Ergebnisse als Kacheln, gruppiert je Auftrag (Kopf: Modell, Format, Zeit, Anfang des Prompts), neueste zuerst.
Behalten öffnet ein kleines Feld mit Asset-ID, Zielordner und Dateinamen-Vorschlag wie heute (vorbelegt wie heute);
Verwerfen geht sofort in den Papierkorb, mit „Rückgängig“. Mehrfachauswahl zum Verwerfen. In der Großansicht des
Eingangs stehen Behalten und Verwerfen im Detailbereich; danach erscheint das nächste Bild, so geht man schnell durch.

### Aufträge und Kosten

Ein Navigationspunkt „Aufträge“ mit Umschalter Aufträge | Kosten; die Adressen bleiben. Aufträge als Zeilen: Status,
Zeit, Modell, Anzahl, Anfang des Prompts, Credits; laufende oben, live. Auftragsseite: Status und Fortschritt, ganzer
Prompt, Einstellungen als Chips (nur lesen), Referenzen, Ergebnisse als Kacheln, Knöpfe „Nochmal mit diesen
Einstellungen“ und „Erneut prüfen“ (wie heute). Kosten: Karten heute / 30 Tage / gesamt (Credits und $) über den
bisherigen Tabellen.

### Papierkorb

Kacheln mit ursprünglichem Ort, Löschdatum und „wird in n Tagen endgültig gelöscht“; Wiederherstellen, Endgültig
löschen (mit Bestätigung). Erreichbar über den Ordnerbaum der Galerie und „Mehr“.

### Großansicht

Eine für alle Seiten. Bild groß, ←/→ blättern, Esc schließt; daneben Details: Name, Ordner, Maße, Datum und, wenn
Metadaten da sind, Prompt, Modell, Einstellungen, Referenzen, Credits, Link zum Auftrag. Aktionen: Als Referenz
nutzen, Nochmal mit diesen Einstellungen (nur mit Metadaten), Herunterladen, Löschen; im Eingang Behalten und
Verwerfen.

### Einstellungen

Karten: **reAPI** (Teil C) · **Konto** (Benutzername, Passwort ändern, „Überall abmelden“) · **Ordnervorlage** ·
**Übergabe testen** (wie heute) · **Server**, nur lesen: die Werte aus `.env` wie heute ohne die reAPI-Zeilen, dazu
die Version · **Zugriffsprotokoll** der Übergabe (wie heute).

### Anmeldung

Kleine Karte in der Mitte, dahinter der Lichtschein; Logo, Benutzername, Passwort, gelber Knopf „Anmelden“. Die
Fehlermeldung verrät nicht, ob der Name stimmt. Dazu die Seite zum ersten Einrichten (Teil D).

## Teil C – reAPI in den Einstellungen

- **Ort:** Tabelle `settings` der SQLite-Datenbank in `DATA_DIR`: `reapi.api_key`, `reapi.base_url`, `reapi.mcp_url`.
  Der Schlüssel liegt wie bisher im Klartext, nur in der Datenbank statt in `.env`; Sicherungen von `DATA_DIR`
  enthalten ihn.
- **Übernahme aus `.env`:** Fehlt ein Eintrag in der Datenbank und steht der Wert in `.env`, übernimmt der Start ihn
  einmal (mit Logzeile). Danach liest die App `REAPI_*` nicht mehr. Ein in der App entfernter Schlüssel wird als leerer
  Wert gespeichert und darum nicht erneut übernommen. Stehen noch `REAPI_*` in `.env`, bittet die Einstellungsseite,
  sie dort zu löschen.
- **Anzeige:** der Schlüssel nur maskiert (letzte vier Zeichen), nie ganz zurück an den Browser; „Ersetzen“
  (Passwortfeld) und „Entfernen“. Die Adressen als Felder, vorbelegt mit den offiziellen Werten; „Standard“ setzt sie
  zurück.
- **Prüfung beim Speichern:** Adressen nur `https`, keine lokalen oder privaten Adressen (Schlüssel und Anfragen
  sollen nicht ins eigene Netz gehen).
- **Verbindung testen:** fragt mit den Werten im Formular, auch ungespeichert, kostenlos das Guthaben ab und zeigt es
  oder den Fehler. Nach dem Speichern eines neuen Schlüssels läuft der Test von selbst; ein Fehlschlag verhindert das
  Speichern nicht, wird aber deutlich gezeigt.
- **Wirkung ohne Neustart:** Nach dem Speichern nutzt jeder weitere Aufruf die neuen Werte, auch das Abfragen
  laufender Aufträge, wie nach einem Neustart. Kein Auftrag wird abgebrochen. Laufen Aufträge, warnt die Seite vor dem
  Speichern: Ein Schlüssel eines anderen reAPI-Kontos findet sie nicht mehr. Der Zwischenspeicher fürs Guthaben wird
  geleert. Wird ein Schlüssel nachgetragen, geht Generieren sofort.
- **Kommandozeile:** `python -m visuai_atelier.reapi.mcp` liest die Werte aus der Datenbank.
- `.env.example` verliert den reAPI-Block; README und Konzept nennen den neuen Ort. Die Übergabe-Werte (`WEBTEMP_*`,
  `PUBLIC_BASE_URL`) bleiben in `.env`, weil sie zum Server gehören (das Konzept wollte die Lebensdauer der Übergabe in
  den Einstellungen; das entfällt nach der Regel des Nutzers).

## Teil D – Anmeldung

- **Tabellen** (neue Migration): `users` (Name eindeutig ohne Unterschied der Groß-/Kleinschreibung, Passwort-Hash mit
  scrypt aus der Standardbibliothek) und `sessions` (nur der SHA-256 des Tokens, Benutzer, angelegt, zuletzt benutzt,
  Ablauf). Für mehrere Benutzer vorbereitet; die Oberfläche kennt vorerst einen.
- **Erster Start:** Solange kein Benutzer existiert, führt jede Seite zu `/setup`. Die App schreibt bei jedem Start
  einen Einmal-Code ins Log (`docker compose logs atelier`); `/setup` verlangt Code, Benutzername und zweimal das
  Passwort. So kann nicht der erste Besucher das Konto übernehmen.
- **Sitzung:** Cookie mit 32 zufälligen Bytes, `HttpOnly`, `SameSite=Lax`, `Secure` bei https; gilt 30 Tage ab der
  letzten Nutzung und übersteht Neustarts. Abmelden beendet die Sitzung wirklich; ein Passwortwechsel (mit altem
  Passwort) beendet alle anderen Sitzungen, „Überall abmelden“ alle. Abgelaufene Sitzungen räumt die vorhandene
  Hausarbeit weg.
- **Passwort:** mindestens 10 Zeichen.
- **Schutz vor Raten:** je Client-IP höchstens 10 Fehlversuche in 15 Minuten (über alle Benutzernamen), danach 429
  mit Wartezeit. Bewusst kein Zähler je Benutzername: Sonst könnte jeder, der `/login` erreicht, den Besitzer
  aussperren. Die IP liefert uvicorn über `FORWARDED_ALLOW_IPS` (wie heute). Das heißt: Aus dem Internet zählt die
  echte Adresse, Geräte im eigenen Netz gelten wie heute als vertrauenswürdig und könnten eine Adresse vortäuschen;
  das README sagt das. Die Vorgaben für Port und vertrauenswürdige Netze bleiben (Authelia steht davor). Jeder
  Fehlversuch schreibt eine Logzeile in festem Format (`login failed ip=… user="…"`), im README beschrieben, damit
  CrowdSec sie auswerten kann.
- **Ohne Anmeldung erreichbar:** `/login`, `/setup`, `/healthz`, `/static/*`, `/webtemp/*`, die Favicons. Sonst leiten
  Seitenaufrufe zu `/login?next=…` (nur eigene Pfade); HTMX-Anfragen bekommen 401 mit `HX-Redirect`. Die Prüfung
  gleicher Herkunft (`same_origin_middleware`) bleibt.
- **Passwort vergessen:** `docker compose exec -it atelier python -m visuai_atelier.users reset-password <name>` fragt
  zweimal das neue Passwort ab und beendet alle Sitzungen dieses Benutzers.
- **Authelia** bleibt vorerst davor (Entscheidung des Nutzers); die App braucht dafür nichts. Die Anmeldung ist
  trotzdem so gebaut, dass sie allein trägt. Fällt Authelia später weg, ist Zwei-Faktor (TOTP) der nächste sinnvolle
  Schritt. Mit Authelia meldet man sich zweimal an, die App aber nur alle 30 Tage je Gerät.
- Anzupassen: der Kommentar „The app has no login of its own“ in `docker-compose.example.yml`, der Sicherheitsteil im
  README und im Konzept „Die Anmeldung übernimmt Authelia …“ sowie die Zeile zu Animationen und Maus-Effekten.

## Stufen

Jede Stufe mit Tests, Texten in en/de/tr, README, CHANGELOG und eigener Version.

- **0.9.0 Fundament:** Farben, Schriften, Logo und Favicons; Kopfleiste und Handy-Leiste; Bausteine (Knöpfe, Chips mit
  Klappfeld, Kacheln, Meldungen, Dialog); alle bestehenden Seiten im neuen Look mit bisherigem Aufbau; Anmeldung mit
  Einrichten und Zurücksetzen; neue Einstellungsseite mit reAPI, Konto, Server, Übergabe und Protokoll.
- **0.10.0 Generieren:** Auftragskarte mit Chips, Referenzreihe mit Hochladen per Ziehen, Bibliothek, Entwurf je
  Projekt, Bleiben nach dem Senden, `?ref=` und `?from=`, „Nochmal“ auf der Auftragsseite, Großansicht in der
  Bibliothek.
- **0.11.0 Rest:** Projektkarten, Dialog „Neues Projekt“ mit Ordnervorlage; Galerie mit Baum, Unterordner-Chips,
  Auswahlleiste und Ziehen auf Ordner; Eingang; Aufträge und Kosten; Papierkorb; Großansicht überall mit Details und
  Aktionen.

## Meine Entscheidungen (zum Prüfen)

1. Nach „Generieren“ bleibt die Seite stehen, statt zur Auftragsseite zu springen.
2. Entwurf (Prompt, Referenzen, Einstellungen) je Projekt im Browser.
3. Bibliothek: „Referenzen“ zeigt `References/` und `Images/` wie heute, `References/` zuerst; „Zuletzt“ enthält den
   Eingang.
4. Uploads auf der Generieren-Seite gehen nach `References/`; über der Modellgrenze hochgeladen, aber nicht gewählt.
5. ↑/↓ auf einem fokussierten Chip schaltet direkt um.
6. Geänderte reAPI-Werte gelten sofort für alle Aufrufe, auch für laufende Aufträge; nichts wird abgebrochen.
7. reAPI-Adressen nur https, keine privaten Adressen.
8. Passwort ab 10 Zeichen, Sitzung 30 Tage ab letzter Nutzung, höchstens 10 Fehlversuche je IP in 15 Minuten, kein
   Zähler je Benutzername; das eigene Netz bleibt vertrauenswürdig wie heute.
9. Ordnervorlage beim Anlegen vorausgewählt, in `References/` und `Images/` einsortiert, änderbar.
10. Galerie: Unterordner-Chips und Baum ersetzen die Ordner-Kacheln aus 0.8.0.
11. Eingang je Auftrag gruppiert; in seiner Großansicht geht es nach Behalten oder Verwerfen zum nächsten Bild.
12. Projekte weiter nach Name sortiert.

## Dem Bauenden überlassen

Technik der Klappfelder und des Ziehens, Hash-Parameter, Aufräumen der Sitzungen, Zwischenspeicher für die
Projektkarten, Filtern im Browser oder auf dem Server, genaue Umbruchpunkte, Dateinamen und Aufteilung von CSS und
JavaScript – solange die Anti-Ziele gelten und die bestehenden Tests grün bleiben.
