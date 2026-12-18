# Startseite und Galerie nach Ordnern (0.8.0)

Stand: 18.12.2026. Vom Nutzer freigegeben.

## Warum

Die App startet heute auf der Projektliste; der Nutzer will direkt dort weitermachen, wo er war. Die Galerie zeigt nur
einen Ordner; der Nutzer will alle Bilder auf einen Blick, nach Ordnern geordnet, mit wählbarer Sortierung.

## Was gebaut wird

- **Startseite:** `/` leitet auf die Generieren-Seite des zuletzt gewählten Projekts. Ohne gewähltes Projekt oder wenn
  sein Ordner fehlt: Projektliste. Die Projektliste hat die Adresse `/projects`; „Projekte“ im Menü und das Anlegen
  eines Projekts führen dorthin bzw. zur Generieren-Seite des neuen Projekts.
- **Galerie nach Ordnern:** alle Bilder unterhalb des angezeigten Ordners, in auf- und zuklappbaren Abschnitten je
  Ordner (Überschrift mit Pfad und Anzahl). Der angezeigte Ordner steht oben, die übrigen nach Pfad (ohne Unterschied
  der Groß-/Kleinschreibung). Ausgeblendet: versteckte Ordner (`_ . @ #`) und, außerhalb des Eingangs, der Eingang.
  Symbolische Links auf Ordner werden nicht verfolgt. Die Ordner-Kacheln zum Hineingehen bleiben.
- **Sortierung** innerhalb der Abschnitte: neueste zuerst (Vorgabe), älteste zuerst, Name A–Z, Name Z–A. Name sortiert
  natürlich („F2“ vor „F10“) ohne Unterschied der Groß-/Kleinschreibung. Die Wahl wird wie andere Einstellungen gemerkt
  (`ui.gallery_sort`). „Unsortiert“ entfällt (Rat angenommen: die Reihenfolge des Dateisystems ist auf dem NAS zufällig).
- **Aktionen:** Ankreuzen geht über Abschnitte hinweg. Die Häkchen tragen den Weg relativ zum angezeigten Ordner; der
  Server teilt die Auswahl nach Ordnern auf und ruft Verschieben bzw. Löschen je Ordner auf (dieselben Prüfungen wie
  bisher). Liegen Bilder schon im Zielordner, zählen sie als übersprungen; liegen alle dort, kommt die bisherige Meldung.
  „Alle auswählen“ je Abschnitt. Umbenennen, Löschen und Download je Bild wie bisher, mit dem Ordner des Abschnitts.

## Nicht

Keine Kategorien aus Dateinamen, keine Datenbankänderung, keine eigene Sortierung je Projekt.
