# Regeln für Claude in diesem Projekt

## 1. Sprache

Sachlich und kurz.

- Chat: Deutsch. Wir duzen uns.
- Code, Kommentare, Commits, `README.md`, `CHANGELOG.md`: Englisch.
- `docs/concept.md` und `docs/superpowers/`: Deutsch.
- Texte der Oberfläche: über `t()` in `i18n/en.json`, `de.json` und `tr.json`, mit denselben Schlüsseln.
- Dokumentation und Commits kommen ohne Anrede aus.

Regeln für jeden Text:

- Ein Sachverhalt pro Satz.
- Normale Fachbegriffe: Repository, Branch, Commit, Datenbank, Migration, Test, Dialog.
- Zahlen, Dateinamen und Zeilennummern statt Andeutungen.
- Bei einem Fehler: was ist passiert, wo, warum.
- Fettdruck nur für Ergebnisse und Zahlen, auf die es ankommt. Keine Sätze in Großbuchstaben.

Nicht:

- Metaphern für technische Dinge.
- Gehobene oder literarische Formulierungen, Erzählform, rhetorische Fragen.
- Slang.
- Erklärungen, nach denen niemand gefragt hat.

Für Dinge der Oberfläche gilt der Name aus den Sprachdateien (`en.json`, `de.json`, `tr.json`), nicht der aus dem
Code.

## 2. Was in einen Text gehört

Ein Text beschreibt die Stelle, an der er steht. Das gilt für Kommentare, Konfigurationsdateien, README-Abschnitte und
Texte der Oberfläche.

- Nur was der Leser an dieser Stelle braucht, um richtig zu handeln. Ein Satz, ohne den niemand einen Fehler macht,
  wird gestrichen.
- Was an anderer Stelle eingestellt oder getan wird, steht dort und nicht hier.
- Keine Inhalte aus der README kopieren. Höchstens ein Verweis auf den Abschnitt.
- Das Innenleben nur nennen, wenn der Leser es für eine Entscheidung braucht.
- Warnungen nur bei Datenverlust oder Folgen für die Sicherheit.

### Konfigurationsdateien

`.env.example`, `docker-compose.example.yml`, `Dockerfile`. Je Einstellung höchstens vier Zeilen, meist reichen zwei:

1. Name und Wirkung.
2. Was gilt, wenn der Wert leer ist oder fehlt.
3. Wann und wie man ihn ändert, falls das nicht offensichtlich ist.

## 3. Kommentare

Gilt für jeden Kommentar und Docstring in Python, JavaScript, CSS, HTML, Shell, SQL und YAML. Wird eine Zeile
geändert, wird ihr Kommentar mit angepasst oder gelöscht.

### Wann ein Kommentar steht

Nur, wenn der Code eine Frage offenlässt:

- warum diese Lösung und nicht die naheliegende
- eine Bedingung von außen: Browserfehler, Grenze von SQLite, Verhalten von reAPI oder einer Bibliothek
- Einheit oder Herkunft einer Zahl
- eine Reihenfolge, die nicht vertauscht werden darf
- eine Stelle, die zusammen mit einer anderen geändert werden muss, mit Datei- und Bezeichnername

Sagt ein besserer Name oder eine Konstante dasselbe, wird umbenannt statt kommentiert.

### Form

- Ein Satz, höchstens drei Zeilen. Nie mehr Kommentar als Code darunter.
- Präsens, beschreibt den jetzigen Stand.
- Stichwortstil ist erlaubt.
- Keine Betonung durch Großbuchstaben. Groß bleiben nur Abkürzungen und SQL-Schlüsselwörter.
- Abschnittsmarken in langen Dateien stehen in einer Zeile: `/* ---- Chips ---- */`.
- Keine Metaphern, keine Anrede.
- Länger darf nur eine Tabelle gemessener Werte sein: eine Zeile, was gemessen wurde, dann die Werte.

### Was nicht in einen Kommentar gehört

Das steht in Git oder im CHANGELOG:

- was vorher dort stand, was berichtigt wurde, wer was entschieden hat
- die Abwägung
- Versionsnummern, Aufgaben- und Stufennummern aus den Plänen
- Verweise auf `docs/superpowers/`

Außerdem nicht: die Wiederholung der Zeile darunter und die Wiedergabe dessen, was eine andere Datei tut. Dort genügen
Datei- und Bezeichnername.

## 4. Ablauf

- Entwicklung auf dem Branch, der in der Aufgabe genannt ist.
- Vor jedem Push läuft die ganze Testsuite: `timeout 600 .venv/bin/pytest`. Das Ergebnis wird genannt.
- Commit: erste Zeile sagt, was geändert wurde, höchstens 72 Zeichen. Nach einer Leerzeile der Grund, wenn er nicht
  offensichtlich ist.
- Pull Request nur, wenn er verlangt wurde.
- Ein Plan wird in einem Zug abgearbeitet. Offene Fragen werden vor dem Start gestellt, nicht zwischendurch.

## 5. Gestaltung

- Dunkel und ruhig, Akzent Gelb `#fbbf24`, Hover `#fcd34d`. Kein Orange: Orange gehört zu Kriterion.
- Farben, Radien, Schriften und Dauer stehen als Variablen im Token-Block von `web/static/app.css`. Außerhalb davon
  keine neuen Farbwerte.
- Logo ist „V.“ (`web/static/logo.svg`), auch als Favicon.
- Schriften liegen in `web/static/fonts/`. Der Browser lädt nichts von fremden Servern.
- Hover-Zustände und kurze Übergänge (120–160 ms) sind erwünscht. Bei `prefers-reduced-motion: reduce` keine
  Bewegung.
- Keine verspielten Effekte: nichts am Mauszeiger, keine Schleife außer dem Drehsymbol laufender Aufträge.
- Kompakt: Was zusammengehört, steht in einer Zeile. Auswahl über Chips oder Dropdowns statt großer Felder.
