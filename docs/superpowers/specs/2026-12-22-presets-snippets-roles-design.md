# Presets, Bausteine, Rollen – Konzept für 0.16.0

Stand: 22.12.2026, Code von 0.15.2. Status: freigegeben am 22.12.2026, Variante B.

Grundlagen: `docs/concept.md` Abschnitte 5 und 9, `docs/superpowers/plans/2026-12-22-phasen-0.15.1-bis-0.17.0.md`,
Herstellerangaben zu den Modellen vom 22.12.2026. Maße stammen aus einem anklickbaren Entwurf mit dem CSS der App.

## 1. Ziel

- Wiederkehrende Einstellungen haben einen Namen und sind mit einem Klick gesetzt.
- Wiederkehrende Textstücke kommen per Klick in den Prompt.
- Jede Referenz hat eine kurze Rolle. Das Modell bekommt sie in seiner Schreibweise.
- Vor dem Senden ist sichtbar, was gesendet wird.
- Der Hinweis zu H.265 erscheint nur, wenn er zutrifft.

Nicht in 0.16.0: Zielordner und Namensschema im Preset, Standard-Preset, mitgelieferte Presets, Entwürfe auf dem Server
(0.17.0), Umschreiben des getippten Prompts.

Nicht verhandelbar:

- Ohne Rolle und ohne Text davor und danach ist der gesendete Text Zeichen für Zeichen der getippte.
- „Generieren“ steht bei 1240 × 800, 1440 × 900 und 1680 × 920 ohne Scrollen im Fenster, auch mit 16 Referenzen.
- Ein Preset ändert nie Prompt, Referenzen oder Rollen.
- Ein Preset überschreibt keinen von Hand geänderten Wert und wechselt keinen Dienst ohne Meldung.

## 2. Geprüfte Varianten

| | Presets | Bausteine | Vorteil | Nachteil |
|---|---|---|---|---|
| A | Tags im Seitenkopf | Tags unter dem Prompt | Bibliothek verliert keinen Platz | Ab etwa 6 Einträgen stehen die übrigen unter „Alle“ |
| **B** | Tags über der Bibliothek | Tags über der Bibliothek | Mehr Einträge sichtbar, Prompt 29 px höher | Bibliothek beginnt 43 bis 153 px tiefer, je nach Fensterbreite, Sprache und Zahl der Einträge |
| C | Auswahlfeld im Seitenkopf | Auswahlfeld unter dem Prompt | ruhigste Ansicht | zwei Klicks je Wechsel |

Gewählt: **B** (22.12.2026).

## 3. Begriffe

| Deutsch | Englisch | Türkisch | Code |
|---|---|---|---|
| Preset | Preset | Ön ayar | `preset` |
| Baustein | Snippet | Metin parçası | `snippet` |
| Rolle | Role | Rol | `role` |
| Vor dem Prompt | Before the prompt | Prompt'tan önce | `prompt_before` |
| Nach dem Prompt | After the prompt | Prompt'tan sonra | `prompt_after` |
| Rollen mitsenden | Send roles | Rolleri gönder | `send_roles` |

Der Code nennt heute den Dienst einer Modellgruppe „preset“ (`service_choice.py`, `models/catalog.py`). Er heißt künftig
`assigned_service`.

## 4. Anordnung

```
Generieren · Music Video  [Bild|Video]                        Letzter Auftrag: Fertig · …
┌ Modell ▾  Dienst ▾  Qualität ▾  Komplexität ▾    i ┐  ┌ Presets    (Startframe 16:9 ▾) (Startframe 9:16) …  ✎ + ┐
│ Vor dem Prompt  Photorealistic cinematic film st…  │  │ Bausteine  (Stil-Anker) (Kamera fest) (Kein Text) …  ✎ + │
│ Wide shot, winter night at the lake …           ✕  │  ├──────────────────────────────────────────────────────────┤
│                                                    │  │ Referenzen 18 | Zuletzt 21   Filtern…   Ordner ▾  …      │
│ Nach dem Prompt  No text, no logo.    609 / 32 000 │  │ ┌────┐ ┌────┐ ┌────┐ ┌────┐                              │
│ [Image 1] [Image 2] [Image 3]  [ + ]               │  │ └────┘ └────┘ └────┘ └────┘                              │
│  red boat  figure F1  light only                   │  │                                                          │
│ …hierher ziehen        ☑ Rollen mitsenden     3/16 │  │                                                          │
│ 16:9 ▾  Full HD ▾  Bilder 1 ▾   ≈ $…  [Generieren] │  │                                   Pro Seite ▾  1–18 / 18 │
└────────────────────────────────────────────────────┘  └──────────────────────────────────────────────────────────┘
```

### Ab 1100 px Fensterbreite

- Der Bereich mit beiden Zeilen steht über der Bibliothek und bleibt beim Scrollen der Bibliothek stehen.
- Je Zeile höchstens zwei Reihen Tags. Passen nicht alle, fallen Tags am Ende weg und der Stift wird zu „Alle n“. Das
  gewählte Preset ist immer sichtbar; wäre es verdeckt, steht es am Ende der zweiten Reihe.
- „Pro Seite“ steht unten neben der Seitenzahl, und „Neueste zuerst“ steht ohne das Wort „Sortieren“. Ab etwa 1440 px
  passt der Kopf der Bibliothek damit in eine Zeile, bei 1240 px bleibt er zweizeilig.
- Beim Ziehen der Trennlinie und bei geänderter Fensterbreite wird neu verteilt.

### Unter 1100 px

- Presets: eine Reihe im Seitenkopf neben „Bild | Video“. Bausteine: eine Reihe unter dem Prompt, links vom Zähler.
- Es sind so viele Tags sichtbar, wie passen. Der Rest steht unter „Alle n“.

### Modellzeile am Handy

- Das „i“ mit den Grenzen des Modells steht unter 640 px Breite rechts oben in der ersten Zeile, neben dem Modell. Es
  kostet nie eine eigene Zeile und liegt nie über einem Chip. Heute rutscht es bei GPT Image in eine dritte Zeile.
- Der Name des Herstellers entfällt dort im Chip, wie heute bei schmaler Karte am PC. Er steht in der Auswahl.
- Ab 640 px bleibt die Zeile, wie sie ist.

### Höhe der Karte

- Die Karte bleibt so hoch wie heute mit Referenzen. Die neuen Zeilen nehmen dem Textfeld Platz weg.
- Das Textfeld ist mindestens 150 px hoch. Es wächst mit dem Text bis 12 Zeilen, solange „Generieren“ im Fenster bleibt.
- Reicht das nicht, scrollt der Bereich der Referenzen in sich, auch beim Ziehen am Rand. Unter 640 px Breite wächst
  stattdessen die Karte.
- Eine von Hand gezogene Höhe gilt, soweit „Generieren“ im Fenster bleibt. Gespeichert wird sie nur nach einem Ziehen am
  Griff des Feldes.
- Am Handy ist das Textfeld mindestens 140 px hoch. Solange es den Fokus hat, ist es so hoch wie sein Text, höchstens 12
  Zeilen.
- Die Karte verschiebt sich nie zwischen Drücken und Loslassen. Ein Feld, das beim Verlassen kleiner wird, wartet, bis
  die Maustaste oder der Finger oben ist. Sonst trifft der Klick auf „Generieren“ daneben.

### Leerer Zustand

Ohne Einträge steht je ein Tag „+ Preset anlegen“ und „+ Baustein anlegen“. Mitgelieferte Einträge gibt es nicht.

## 5. Presets

### Inhalt

- Name, Modell, Kanal, Einstellungen des Modells, Dienst, Text vor und nach dem Prompt, „Gilt für“.
- Bild: Format, Größe, Anzahl. Video: Eingabe (Frames oder Referenzen), Format, Auflösung, Länge.
- Bild und Video haben getrennte Listen.

### Anwenden

- Ein Klick auf einen Tag setzt alle Werte des Presets, auch Anzahl und Länge.
- Werte, beide Texte und der gelbe Tag wechseln zusammen, sobald die Antwort des Servers da ist. Bis dahin sind
  „Generieren“ und Strg+Enter gesperrt. Schlägt die Anfrage fehl, bleibt alles wie vor dem Klick, und eine Meldung nennt
  den Grund.
- Verwirft der Klick Werte oder Texte, die nicht aus dem gewählten Preset stammen, steht eine Meldung mit „Rückgängig“.
  Ist kein Preset gewählt, steht sie immer, wenn sich etwas ändert. Sie verschwindet, sobald danach ein Wert geändert
  wird.
- „Rückgängig“ stellt Werte, Texte, Dienst, Länge und die vorige Wahl her. Prompt, Referenzen und Rollen bleiben, wie
  sie sind. Schlägt die Anfrage fehl, steht die Meldung mit „Rückgängig“ wieder da.
- Der gewählte Tag ist gelb gefüllt. Er bleibt nach dem Senden und nach einem Neuladen der Seite gewählt. Ohne Entwurf,
  zum Beispiel in einem neuen Projekt, ist keiner gewählt.
- „Nochmal mit diesen Einstellungen“ und das Löschen des gewählten Presets heben nur die Wahl auf. Das Formular bleibt;
  ein Dienst, den das gelöschte Preset gesetzt hat, gilt danach als von Hand gewählt.
- Eine Einstellung, die im Preset fehlt, bekommt die Vorgabe des Modells, nie den Wert aus dem Formular.
- Meldungen mit „Rückgängig“ zu Presets und Bausteinen bleiben 10 Sekunden stehen.

### Abweichung

- Weicht ein Wert ab, ist der Rand des Tags gestrichelt und der abweichende Chip zeigt seinen Wert gelb. Der Titel am
  Chip nennt den Wert des Presets. Verglichen werden Werte: Wird der alte Wert wieder gewählt, ist nichts mehr geändert.
- Ändert sich die Länge, weil Bilder dazukommen oder wegfallen, ist auch das eine Abweichung.
- Keine Abweichung sind: eine Länge aus dem Prompt, ein Format, das mit Startframe nicht gilt, eine Einstellung, die das
  Modell beim gewählten Dienst nicht hat, und der Dienst bei „Wie in den Einstellungen“.
- Der erste Kanal eines Modells gilt bei jedem Dienst als gleich, auch wenn er anders heißt (Seedance 2.5: `pr` bei
  reAPI, `standard` bei kie.ai).
- Ein Tag behält Platz und Breite, wenn er gewählt oder geändert wird.

### Menü am gewählten Tag

Klick auf den gewählten Tag öffnet:

- den Unterschied, zum Beispiel „Geändert: Qualität max → high“
- „Preset aktualisieren“, „Als neues Preset speichern …“, „Zurücksetzen“ (nur bei einem Unterschied)
- „Bearbeiten …“

„Preset aktualisieren“ übernimmt geänderte Werte und geänderte Texte. Im Preset bleiben:

- ein Text, der nur weggelassen ist
- die Länge, wenn die angezeigte aus dem Prompt kommt
- „Wie in den Einstellungen“, auch wenn gerade ein Dienst von Hand gewählt ist, und ein fester Dienst, für den
  ersatzweise der andere läuft
- Einstellungen, die der gewählte Dienst nicht zeigt, solange das Modell dasselbe ist

„Durch die jetzigen ersetzen“ im Dialog folgt denselben Regeln.

### Liste

- Stift oder „Alle n“ öffnet sie. Je Eintrag: Name, darunter Modell, Format, Größe und Einstellungen, rechts Griff und
  Stift. Ein fester Dienst und „nur dieses Projekt“ stehen dabei.
- Ab 12 Einträgen steht oben ein Filterfeld. Ohne Treffer steht „Keine Treffer“.
- „Neues Preset aus den jetzigen Einstellungen …“ steht fest am unteren Rand.
- Die Liste ist so hoch wie der freie Platz und öffnet nach oben, wenn dort mehr ist.

### Reihenfolge

- Ziehen in der Zeile und in der Liste, mit dem Finger nach kurzem Halten. Tastatur in der Liste: Alt und ↑ oder ↓.
- Ein Klick mit wenigen Pixeln Bewegung bleibt ein Klick. Am Rand der Liste scrollt sie beim Ziehen mit.
- Die sichtbaren Einträge tauschen ihre Plätze untereinander. Einträge anderer Projekte behalten ihren.

### Dialog

- Felder: Name, Vor dem Prompt, Nach dem Prompt, Werte (eine Zeile mit „Durch die jetzigen ersetzen“), Dienst, Gilt für.
- Knöpfe: „Löschen“, „Duplizieren“, „Abbrechen“, „Speichern“. Beim Anlegen fehlen die ersten beiden.
- Der Name darf unter den Einträgen, die zusammen sichtbar sind, nur einmal vorkommen; Groß- und Kleinschreibung zählt
  nicht. Bei Fehlern bleibt der Dialog offen, und das Feld ist markiert.
- „Duplizieren“ öffnet den Dialog mit „<Name> Kopie“.
- „Löschen“ wirkt sofort, „Rückgängig“ holt den Eintrag mit Platz und Text zurück. „Preset aktualisieren“ ebenso;
  spätere Änderungen am Formular bleiben dabei.
- Wird das gewählte Preset bearbeitet, übernimmt das Formular Texte und Dienst nur dort, wo es noch die alten zeigt.
- Ein aus den jetzigen Einstellungen angelegtes Preset ist danach gewählt, das Formular ändert sich nicht. Gespeichert
  wird, was gesendet würde: die angezeigte Länge, auch wenn sie aus dem Prompt kommt, und kein weggelassener Text.
- Ein Duplikat übernimmt alle Werte seiner Vorlage, auch die Länge, und wird nicht gewählt.

### Gilt für

- „Alle Projekte“ (vorgewählt) oder „Nur <Projekt>“. Gilt für Presets und Bausteine.
- Gibt es das Projekt eines Eintrags nicht mehr, steht er in jeder Liste unter „Ohne Projekt“, aber nicht als Tag. Im
  Dialog wird er neu zugeordnet.

### Dienst

- „Wie in den Einstellungen“ (vorgewählt), „Immer reAPI“, „Immer kie.ai“. Es stehen nur Dienste zur Wahl, die das Modell
  haben. Wird aus einem Preset mit festem Dienst ein neues gespeichert, ist dieser vorgewählt, nach einer Wahl von Hand
  der gewählte.
- Ein Kanal außer dem ersten existiert nur bei reAPI. Dann ist „Immer reAPI“ vorgewählt.
- „Wie in den Einstellungen“ lässt einen von Hand gewählten Dienst stehen, solange die Modellgruppe dieselbe bleibt.
  Einen Dienst, der vom vorigen Preset oder aus einem früheren Auftrag stammt, ersetzt es durch den zugeordneten.
- Wechselt durch ein Preset der Dienst, nennt die Meldung beide, auch wenn der neue aus den Einstellungen kommt.
- Der feste Dienst eines Presets gilt, solange Preset und Modellgruppe dieselben bleiben, auch nach dem Neuladen der
  Seite.
- Kommen mit einem anderen Dienst Kanal oder Einstellungen zurück, die der vorige nicht hatte, bekommen sie den Wert des
  gewählten Presets, sonst die Vorgabe. Wird kie.ai fester Dienst eines Presets, gilt der erste Kanal.
- Ein von Hand gewählter Dienst gilt wie heute bis zum Neuladen. Danach gilt der feste Dienst des Presets, sonst der aus
  den Einstellungen. Der Hinweis am Chip „Dienst“ sagt das.

## 6. Text vor und nach dem Prompt

- Das Preset füllt zwei Zeilen: „Vor dem Prompt“ über dem Textfeld, „Nach dem Prompt“ darunter. Ein leerer Text hat
  keine Zeile.
- Die Zeile zeigt den Anfang des Textes. Ein Klick öffnet sie an Ort und Stelle zum Bearbeiten, höchstens sechs Zeilen
  hoch.
- „Weglassen“ nimmt den Text aus dem Auftrag. Die Zeile bleibt durchgestrichen stehen und bietet „Wieder einsetzen“ an.
  Ein leer gemachter Text gilt als weggelassen.
- Ein weggelassener Text bleibt es auch nach dem Senden, bis er wieder eingesetzt oder ein Preset gewählt wird.
- Beides ändert nur das Formular, nicht das Preset. Es zählt als Abweichung, und die Zeile ist gelb beschriftet.
- „Prompt und Referenzen leeren“ lässt diese Zeilen und die Chips stehen.
- In den letzten benutzten Einstellungen stehen diese Texte nie. Sonst käme der Stil eines Films in ein anderes Projekt.

## 7. Bausteine

- Name, Text, „Gilt für“. Eine Liste für Bild und Video.
- Ein Klick fügt den Text an der Schreibmarke ein, sonst am Ende. Steht die Schreibmarke in einem Wort, kommt er
  dahinter. Fehlende Leerzeichen oder Umbrüche werden ergänzt. Strg+Z macht es rückgängig, der Fokus bleibt im Prompt.
- Steht der Text wörtlich im Prompt, ist der Tag gelb gefüllt. Ein weiterer Klick nimmt ihn heraus und zeigt
  „Rückgängig“.
- Ein Treffer zählt nur an Wortgrenzen und nicht innerhalb eines längeren Bausteins, der auch im Prompt steht.
- Steht der Text schon vor oder nach dem Prompt, ist nur der Rand gelb. Der Klick fügt dann nichts ein; die Meldung
  nennt die Stelle und bietet „Trotzdem einfügen“ an.
- „+“ übernimmt markierten Text aus dem Prompt in den Dialog.
- Steht der alte Text eines bearbeiteten Bausteins im Prompt, bleibt der Prompt, wie er ist. Die Meldung nach dem
  Speichern bietet „Im Prompt ersetzen“ an.
- Liste, Dialog, Reihenfolge, Löschen und Namen wie bei den Presets.

## 8. Rollen

- Ab 640 px Fensterbreite ist eine Referenz 110 bis 144 px breit (heute 96 px), so viele je Reihe wie passen. Das Bild
  ist ungeschnitten in einem Rahmen von 16:9, darunter steht die Rolle.
- Die Rolle ist ein Textfeld mit zwei bis vier Zeilen. Sie wandert beim Sortieren und Umbenennen mit. Bei abgeschalteten
  Rollen und bei Frames entfällt nur das Textfeld.
- Enter geht zur nächsten Rolle und sendet nichts. Beim Markieren im Feld wird das Bild nicht gezogen.
- Die Marke am Bild zeigt den Namen, unter dem das Modell es kennt. Er richtet sich nach Modell und Dienst:

| Modell | Name | Zeile im gesendeten Text |
|---|---|---|
| Vorgabe, dazu HappyWan bei reAPI | `Image 1` | `Image 1: red boat, shape and colour` |
| Seedance 2.5 und 2.6, beide Dienste | `@Image 1` | `@Image 1: …` |
| HappyWan bei kie.ai | `Image1` | `Image1: …` |
| Kling Image 4 bei reAPI | `@Image1` | `@Image1: …` |
| Kling Image 4 bei kie.ai | `@image_1` | `@image_1: …` |
| PixVerse V7 | `@Image1` | `@Image1 is …` (nach dem Namen muss ein Leerzeichen stehen) |
| MiniMax H3 | `<Picture 1>` | `<Picture 1>: …` |

- Der Platzhalter des leeren Prompts und der Hinweis an den Referenzen nennen dieselbe Schreibweise.
- Leere Rollen fallen weg, die Nummern der übrigen bleiben. Sind alle leer, wird nichts ergänzt.
- „Rollen mitsenden“ schaltet sie ab, die Texte bleiben erhalten.
- Start- und Endframe und Modelle ohne Referenzen haben keine Rollen. Die Texte sind wieder da, sobald Referenzen
  gelten.

### Gemerkte Rollen

- Die App merkt sich je Bild die Rolle, die zuletzt mitgesendet wurde, und setzt sie beim nächsten Auswählen ein.
- Vergessen wird sie nur, wenn der Nutzer das gefüllte Feld leert und so sendet. Das Formular merkt sich dafür, dass das
  Feld geleert wurde, auch nach dem Neuladen und nach einer Ablehnung.
- Start- und Endframe, abgeschaltete Rollen und Felder, die nach „Nochmal …“ leer sind, ändern nichts. Eine nach
  „Nochmal …“ mitgesendete Rolle wird gemerkt wie jede andere.
- Eine getippte, noch nicht gesendete Rolle geht vor der gemerkten. Sie bleibt im Entwurf, auch wenn ihr Bild aus der
  Reihe genommen wird, bis zum Senden oder „Prompt und Referenzen leeren“. „Rückgängig“ danach bringt auch die Rollen
  zurück.
- Umbenennen, Verschieben (auch in ein anderes Projekt) und „Behalten“ im Eingang nehmen die Rolle mit und ersetzen, was
  am neuen Pfad gemerkt war.
- Löschen lässt sie stehen und legt sie zum Bild in den Papierkorb. Wiederherstellen gibt sie dem Bild auch unter einem
  neuen Namen zurück. Eine neue Datei mit demselben Pfad bekommt sie ebenfalls, sichtbar im Feld.

### Handy

- Drei Bilder je Reihe, die Rolle in einer gekürzten Zeile darunter.
- Antippen öffnet das Feld in voller Breite unter den Bildern.
- „Dateien wählen“ steht in der Zeile von „Rollen mitsenden“.
- „Generieren“ endet bei 390 × 844 px mit drei Referenzen und beiden Textzeilen bei 775 px und steht damit über der
  unteren Leiste. Ab vier Referenzen wächst die Karte wie heute.

## 9. Gesendeter Text

- Reihenfolge: Rollen (eine Zeile je Bild), Vor dem Prompt, Prompt, Nach dem Prompt. Dazwischen je eine Leerzeile.
- Der getippte Prompt wird nie umgeschrieben. Rollen werden nur am Bild bearbeitet.
- Der Zähler zählt den ganzen gesendeten Text. Ein Klick zeigt ihn nach Teilen.
- Ist er zu lang, nennt die Meldung die Gesamtlänge, den Anteil aus Rollen und Preset und die Grenze. „Generieren“ ist
  gesperrt.
- Ein leerer Prompt wird abgelehnt, auch wenn Rollen oder Texte vorhanden sind.
- Der Text selbst ändert den Preis nicht. Ändert sich durch einen Text die Länge des Clips, wird der Preis wie heute neu
  abgefragt.

## 10. Video

- **Länge:** Zeitangaben im Prompt gehen vor, dann die im Text danach, dann die im Text davor, dann die Länge des
  Presets. Rollen werden dafür nie gelesen. Eine kürzere Zeitangabe gilt nach 0,6 Sekunden ohne Eingabe, damit die
  Länge beim Tippen nicht springt. Fallen die Zeitangaben weg, gilt nach derselben Pause wieder die Länge des Presets,
  ohne Preset bleibt die Länge. Eine Länge von Hand bleibt, bis sich die Zeitangaben ändern oder ein
  Preset gewählt wird. Ein früherer Auftrag und ein Entwurf bringen ihre eigene Länge mit; weicht sie von den
  Zeitangaben ab, gilt sie als von Hand gewählt.
- **H.265:** Der Dialog entfällt. Kommt die gewählte Auflösung als H.265 und kann der Browser es nicht, steht unter dem
  Prompt „Dieser Browser spielt H.265 nicht ab.“ Das gilt auch, wenn der Wert aus einem Preset, einem Entwurf oder einem
  Auftrag kommt. Die Zeile sperrt nichts. Die Angabe „H.265“ in der Auswahl und die Meldung der Großansicht bleiben.

## 11. Grenzfälle

| Fall | Verhalten |
|---|---|
| Modell des Presets gibt es nicht mehr | Der Tag ist durchgestrichen und setzt nichts. Sein Menü nennt den Grund und bietet „Bearbeiten …“ und „Löschen“ |
| Wert wird nicht mehr angeboten | Das Preset wird gesetzt, eine Meldung nennt gewünschten und gesetzten Wert, der Chip ist gelb |
| Fester Dienst ohne Schlüssel oder abgeschaltet | Der andere Dienst wird benutzt, die Meldung nennt beide |
| Kein anderer Dienst hat das Modell | Wie heute: „Generieren“ ist gesperrt |
| Zu viele Referenzen nach einem Preset | Wie heute: Sie bleiben, sind markiert, „Generieren“ ist gesperrt. Rollen bleiben an den Bildern |
| Eintrag in einem anderen Tab geändert, Dialog offen | „Speichern“ wird abgelehnt. Der Hinweis steht im Dialog, das Getippte bleibt, zur Wahl stehen „Überschreiben“ und „Neu laden“ |
| Eintrag in einem anderen Tab geändert, „Preset aktualisieren“ | Wird abgelehnt. „Neu laden“ in der Meldung lädt nur die Tags, das Formular bleibt |
| Gewähltes Preset seit dem letzten Entwurf geändert | Das Formular bleibt, wie es war. Eine Meldung bietet „Neu anwenden“ an |
| Eintrag in einem anderen Tab gelöscht | Beim Anwenden steht eine Meldung, der Tag verschwindet |
| Ablehnung durch den Server (400, 409) | Das Formular zeigt genau, was gesendet wurde: Prompt, Texte, Rollen, Schalter, Preset, Dienst und eine Länge von Hand. Ausnahme ist ein Dienst, der keine Aufträge mehr annimmt |
| Ohne JavaScript | Presets, Bausteine und Rollen fehlen. Ein Formular mit den heutigen Feldern sendet den heutigen Text |

## 12. Übrige Seiten

- **Auftragsliste und Eingang** zeigen den getippten Prompt.
- **Auftragsseite:** getippter Prompt mit „Kopieren“, darunter „Vor dem Prompt“ und „Nach dem Prompt“, die Rolle neben
  jeder Referenz. „Gesendeten Text kopieren“ steht nur da, wenn der gesendete Text abweicht.
- **Großansicht:** gesendeter Text wie heute, die Rolle an der Vorschau der Referenz.
- **„Nochmal mit diesen Einstellungen“** stellt Prompt, Rollen, Schalter und beide Texte genau so her, wie sie gesendet
  wurden, auch wenn sie leer waren. Gemerkte Rollen werden dabei nicht eingesetzt. Fehlt eine Referenz, entfällt ihre
  Rolle mit; die Meldung nennt das Bild.
- **Fehler aus 0.15:** Bei einem in ein anderes Projekt verschobenen Bild führt „Nochmal …“ zu 404, ebenso der Link auf
  1080p. Beide entfallen dort. „Auftrag“ bleibt.

## 13. Daten

Migration 9. Vorhandene Zeilen bleiben unverändert.

| Tabelle | Spalten |
|---|---|
| `presets` | `id` (AUTOINCREMENT), `kind`, `name`, `project` ('' = alle), `position`, `values_json`, `service` ('' = wie in den Einstellungen), `prompt_before`, `prompt_after`, `version`, `deleted_at` |
| `snippets` | `id` (AUTOINCREMENT), `name`, `text`, `project`, `position`, `version`, `deleted_at` |
| `reference_roles` | `project`, `path` (zusammen Schlüssel), `role` |
| `trash`, neu | `role`, darf NULL sein |
| `jobs`, neu | `typed_prompt`, `prompt_before`, `prompt_after`, `roles_json`, alle dürfen NULL sein |

- `values_json` enthält das Modell ohne Hersteller, die Werte nach Namen der Felder und keinen Preis. Der erste Kanal
  steht als leerer Wert.
- `version` steigt bei jeder Änderung und erkennt Änderungen aus einem anderen Tab.
- Gelöschte Einträge bekommen `deleted_at` und werden nach einem Tag beim Aufräumen entfernt.
- `jobs.prompt` bleibt der gesendete Text. NULL in den neuen Spalten heißt: Auftrag vor 0.16.0.
- `roles_json` enthält den Schalter und die Rollen in der Reihenfolge der Referenzen.
- Die Meta-Datei behält `prompt` als gesendeten Text. Neu und nur bei Benutzung: `typed_prompt`, `prompt_before`,
  `prompt_after`, `reference_roles`.
- Grenzen: Name 60 Zeichen, Rolle 300, Text davor, danach und Baustein je 4.000. Der Server prüft sie.
- Entwurf im Browser: Die heutigen Schlüssel bleiben, dazu kommen Preset mit `version` und dem Dienst, den es gesetzt
  hat, Texte, Rollen der Bilder in der Reihe, getippte Rollen der übrigen und der Schalter. Ein von Hand gewählter
  Dienst steht wie heute nicht darin. Ein Entwurf aus 0.15 wird ohne Verlust geladen.

## 14. Aufbau

- `prompt_text.py` setzt den gesendeten Text zusammen, eine Funktion, aufgerufen nur beim Annehmen des Formulars.
  Prüfung, Doppelprüfung, Payload und Meta-Datei benutzen danach denselben Text.
- `static/prompt_text.js` tut dasselbe für Zähler und Ansicht. Beide laufen in den Tests gegen dieselbe Liste von
  Beispielen.
- `presets.py` hält Presets und Bausteine, `web/presets.py` die Routen, `static/entries.js` Tags, Listen und Dialoge.
- Ein Preset wird mit derselben Funktion angewendet, die `/model-fields` benutzt. Der Server leitet den Hersteller aus
  dem Modell ab, setzt die Werte und meldet, was er ersetzen musste. Die Länge vergleicht und meldet die Seite, weil nur
  sie die Zahl der Bilder und die Zeitangaben kennt.
- Die Schreibweise der Referenzen steht in den Fähigkeiten der Modelle, auch bei Bildmodellen, und ersetzt `mention`.
- Das Formular unterscheidet, woher der Dienst stammt: Einstellungen, von Hand, Preset oder früherer Auftrag.
- Rollen und Texte sind eigene Felder des Auftrags, keine Einstellungen des Modells. Jede Referenz sendet genau eine
  Rolle, auch eine leere.
- Dialoge stehen außerhalb der Auftragskarte. Neue Knöpfe in der Karte sind nie der Knopf zum Senden.
- Der Bereich der Tags steht außerhalb von `aside.library`, weil dieses Element beim Blättern und Sortieren ersetzt
  wird.

## 15. Tests

- **Text:** Beispiele für Python und JavaScript aus einer Datei: leere Teile, eine leere Rolle in der Mitte, jede
  Schreibweise, Zeilenumbrüche, Zeichen außerhalb von ASCII.
- **Auftrag:** leerer Prompt mit Text davor, Grenze mit zusammengesetztem Text, gleiche Formularkennung mit anderer
  Rolle (409), Anzahl der Rollen ungleich der Referenzen, Formular ohne die neuen Felder.
- **Presets:** fehlende Einstellung bekommt die Vorgabe, erster Kanal bei beiden Diensten, Modell eines anderen
  Herstellers als der Vorgabe, „Preset aktualisieren“ mit weggelassenem Text und von Hand gewähltem Dienst, anlegen,
  ändern, duplizieren, löschen und zurückholen, Reihenfolge mit Projekten, doppelte Namen, Änderung aus einem anderen
  Tab, fehlendes Modell, nicht angebotener Wert, fester Dienst ohne Schlüssel.
- **Gemerkte Rollen:** senden, leeren, Startframe, abgeschaltet, umbenennen, verschieben, behalten, löschen und unter
  neuem Namen wiederherstellen.
- **Nochmal:** alter Auftrag, fehlende Referenz in der Mitte, abgeschaltete Rollen, Bild in einem anderen Projekt.
- **Migration:** Datenbank von 0.15.2 mit Aufträgen.
- **Browser:** Preset anwenden und Rückgängig, Abweichung und Rückkehr, Baustein mit Strg+Z, Rolle beim Sortieren und
  Umbenennen, Enter in der Rolle, Länge aus dem Text danach, Reihenfolge durch Ziehen, „Generieren“ im Fenster bei drei
  Größen mit 0, 3 und 16 Referenzen, gesperrt während ein Preset geladen wird, Handy ohne seitliches Scrollen und mit
  dem „i“ in der ersten Zeile bei jedem Modell und jeder Sprache, Klick auf „Generieren“ mit offenem Rollenfeld.

## 16. Entscheidungen ohne Rückfrage

Vom Nutzer bestätigt ist die Variante B. Die folgenden Punkte sind Empfehlungen, die mit der Freigabe gelten:

1. „Gilt für“ je Eintrag, vorgewählt „Alle Projekte“.
2. Zielordner und Namensschema stehen nicht im Preset.
3. Kein Standard-Preset.
4. Rollen stehen als eine Zeile je Bild im Text, nicht als Liste mit Kommas wie in `docs/concept.md`. Rollen enthalten
   selbst Kommas.
5. Im Englischen heißen Bausteine „Snippets“.
6. „Pro Seite“ steht in der Bibliothek unten neben der Seitenzahl.
7. Der Fehler mit dem 404 wird mit behoben.

Wunsch des Nutzers vom 22.12.2026: Das „i“ kostet am Handy keine eigene Zeile (Abschnitt 4).

## 17. Offen nach dem Bau

- Die Schreibweisen stammen aus der Doku der Hersteller und Dienste. Kein Auftrag hat sie geprüft. Für Veo 3.1 und für
  Seedance bei kie.ai nennt die Doku keine. Ein Probeauftrag je Modell, das der Nutzer verwendet, zeigt die Wirkung.
- Safari auf dem iPhone ist hier nicht prüfbar.
