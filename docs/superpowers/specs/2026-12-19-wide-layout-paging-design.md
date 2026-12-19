# Breite Seiten, Seiten blättern, Sortierung – Entwurf (kurz), Version 0.12.1

**Wunsch (Nutzer, 19.12.2026), zu zwei Bildschirmfotos bei 1920 px:**
„Die Thumbnails unter dem Promptbox sind sehr klein und auf der rechten Seite nutzt nicht den Platz aus.“
„Der Titel oey_08_Start_v1_APPROVE sollte angezeigt werden können von der Länge. Längere gerne abgeschnitten.“
„Was passiert, wenn wir sehr viele Bilder haben? Einstellbarkeit ob 25, 50, 100. Und Sortierreihenfolge fehlt.“
„Wenn wir so viel Platz haben, dann sollte der Promptbox auch größer werden dürfen.“
„Bild 2 [Galerie] hat auch viel Platz, der nicht genutzt wird.“
Zur Frage, ob die Galerie auch blättert: „Galerie auch blättern“.
Zu den Einstellungen: „hier musst du auch Hand anlegen. Sieht merkwürdig sortiert aus.“

## Befund (0.12.0)

- `.content` und `.footer` sind auf 1400 px begrenzt (`app.css`). Bei 1920 px bleiben links und rechts je 260 px leer.
- Generieren: Die Karte ist höchstens 660 px breit (`.generate-grid`). Das Prompt-Feld hat 6 Zeilen.
- Die gewählten Referenzen unter dem Prompt sind 56 × 56 px groß.
- Bibliothek: Kacheln ab 138 px, darin passen etwa 17 Zeichen des Namens.
- Kachelbilder sind quadratisch (`aspect-ratio: 1`, `object-fit: contain`). Ein 16:9-Bild füllt 56 % der Fläche.
- Die Bibliothek gibt alle Bilder aus References und Images aus. „Zuletzt“ ist auf 60 begrenzt. Filter und Ordner arbeiten im Browser. Eine Sortierung fehlt.
- Die Galerie gibt alle Bilder des Ordners und seiner Unterordner aus. Sortierung und Ansicht gibt es, Seiten nicht.
- Galerie-Namen brechen mitten im Wort um („APPROVE.p / ng“).
- Einstellungen: Raster `auto-fill`, Zeilen aneinander ausgerichtet. Rechts bleibt unter „Test public link“ ein Loch von etwa 450 px.

## Ansätze für das Blättern

- **Im Browser blättern:** Der Server gibt weiter alle Kacheln aus, JavaScript zeigt eine Seite. Wenig Arbeit, aber bei Tausenden Bildern bleibt die Seite groß. Verworfen.
- **Auf dem Server blättern:** Filter, Ordner, Sortierung und Seite gehen als Parameter an den Server, der nur eine Seite ausgibt. Gewählt: Der Nutzer fragt ausdrücklich nach sehr vielen Bildern.
- **Endlos nachladen:** Nicht verlangt. Der Nutzer will 25/50/100 einstellen.

## Verhalten

### Seitenbreite

- `.content` und `.footer`: höchstens 2560 px statt 1400 px.
- Die Einstellungen bleiben bei 1400 px (Formulare werden bei voller Breite schlecht lesbar). Dafür bekommt `main` die Klasse `is-narrow`.

### Generieren (ab 1100 px Breite)

- Spalten: Karte `max(600px, 45 %)`, Bibliothek den Rest. Bei 1920 px etwa 840 und 1010 px.
- Prompt-Feld: mindestens 40 % der Fensterhöhe, sobald die Karte mitläuft (ab 700 px Höhe). Darunter wie bisher.
- Gewählte Referenzen: 96 × 96 px statt 56 × 56 px. Das Plus-Feld daneben ebenso.

### Kacheln in Bibliothek und Galerie

- Bibliothek: Kacheln ab 190 px. Galerie „Groß“ bleibt bei 200 px, „Klein“ bei 132 px.
- Der Name steht in einer Zeile, am Ende „…“. Der ganze Name steht im `title`.
- Bildfläche 4:3 statt quadratisch, weiter `contain`. 16:9 füllt 75 % statt 56 %.

### Bibliothek

- Neue Chips „Sortieren“ (Neueste zuerst, Älteste zuerst, Name A–Z, Name Z–A; Texte der Galerie) und „Pro Seite“ (25, 50, 100; Standard 50).
- Unter den Kacheln: „‹ 1 2 3 … 9 ›“ und „1–50 von 120“. Bei nur einer Seite steht nur die Anzahl.
- Neue Route `GET /projects/{name}/library` mit `view`, `folder`, `q`, `sort`, `page`, `size`. Sie gibt die ganze Bibliothek (`aside.library`) zurück.
- Filter (300 ms nach der letzten Eingabe), Ordner, Ansicht, Sortierung und Pro Seite laden Seite 1. Seitenzahlen laden ihre Seite.
- Gespeichert in der Datenbank: Sortierung `ui.library_sort`, Pro Seite `ui.page_size` (gilt auch in der Galerie).
- „Referenzen“: Bilder aus References vor Bildern aus Images, innerhalb jeder Gruppe nach der Sortierung.
- „Zuletzt“: die 60 neuesten Bilder, immer nach Datum. Der Chip „Sortieren“ ist dort ausgeblendet.
- Der Filter vergleicht ohne Groß- und Kleinschreibung mit Name und Ordner, wie bisher im Browser.
- Gewählte Referenzen bleiben in der Zeile unter dem Prompt, auch wenn ihre Kachel auf einer anderen Seite liegt. Nummern und Häkchen setzt `generate.js` nach jedem Laden.

### Galerie

- Neuer Chip „Pro Seite“ neben „Ansicht“, dieselbe Einstellung `ui.page_size`.
- Gezählt wird über alle Ordner-Abschnitte. Jeder Abschnitt nennt seine Gesamtzahl, auch wenn er über zwei Seiten geht.
- „Alle auswählen“ gilt für die Bilder der sichtbaren Seite.
- Der Filter geht an den Server (`q`). Die Ergebnisse werden ausgetauscht, das Feld behält den Fokus, die Adresse bekommt `q`.
- Seitenzahlen sind Links (`page`). Sortierung, Ansicht und Pro Seite behalten den Filter.
- Die Lightbox blättert innerhalb der sichtbaren Seite.

### Einstellungen

- Zwei feste Spalten ab 1100 px, jede stapelt ihre Karten ohne Ausrichtung an Zeilen.
- Links, was man ändert: reAPI, Konto, Ordnervorlage.
- Rechts, was man ansieht und testet: Server, Öffentlichen Link testen.
- Darunter in voller Breite: Letzte öffentliche Zugriffe.
- Unter 1100 px eine Spalte in derselben Reihenfolge.

## Nicht Teil davon

- Eingang, Aufträge, Kosten und Papierkorb bekommen keine Seiten.
- Keine Einstellung für die Kachelgröße der Bibliothek.
- Keine Änderung an der Größe der Vorschaubilder (384 px).

## Meine Entscheidungen (vom Nutzer nicht festgelegt)

Die Grenze von 2560 px, die Aufteilung 45/55 mit 600 px Mindestbreite, 40 % Fensterhöhe für den Prompt, 4:3 für Kachelbilder, 190 px Mindestbreite, Standard 50 pro Seite, eine gemeinsame Einstellung für Bibliothek und Galerie, „Zuletzt“ ohne Sortierung, die Aufteilung der Einstellungen und ihre Breite von 1400 px.
