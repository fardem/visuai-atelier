# Anmeldung härten und Zwei-Faktor-Anmeldung – Entwurf, Version 0.13.0

**Wunsch (Nutzer, 20.12.2026):** IPv6-Sperre und scrypt aus der Sicherheitsprüfung von 0.12.4. Dazu eine optionale Zwei-Faktor-Anmeldung, weil das Projekt auf GitHub öffentlich ist: „für jeden Ziffer ein Feld … springt es in den nächsten Feld … durch einfach Steuerung V füllt alle auf. Und wenn die Zahl richtig ist, sollte es einfach den Login fortführen“. Kriterion verlangt dort Enter; das soll hier nicht so sein.
Entscheidungen des Nutzers: alles zusammen als 0.13.0, scrypt N = 2^16, QR-Code mit segno, 10 Wiederherstellungscodes und Befehl `disable-2fa`, Entwurf wie in der Vorschau.

## Befund (0.12.4)

- `LoginThrottle` (`web/auth.py`) zählt Fehlversuche je Adresse aus `client_ip`. Ein IPv6-Anschluss hat ein ganzes /64-Netz und umgeht die Sperre durch Adresswechsel.
- `users.py` hasht mit scrypt N = 2^14, r = 8, p = 1 (16 MiB, 35 ms gemessen). Die Parameter stehen im Hash: `scrypt$N$r$p$salt$digest`.
- Es gibt einen Benutzer aus `/setup`; `UserStore` ist trotzdem für mehrere Benutzer gebaut.
- uvicorn läuft mit einem Prozess. Sperre und Einrichtungscode liegen schon im Speicher.

## Ansätze

- **Zweiter Faktor:** TOTP (RFC 6238), WebAuthn/Passkeys oder Code per E-Mail. Gewählt: TOTP. Jede Authenticator-App kann es, es braucht keinen Mailserver und keine Bibliothek für die Rechnung.
- **Zwischenschritt nach dem Passwort:** im Speicher mit eigenem Cookie, in der Datenbank, oder als signiertes Cookie. Gewählt: im Speicher wie die Sperre. Ein Neustart verlangt nur das Passwort noch einmal.
- **Eingabefelder:** sechs echte Felder oder ein Feld, das wie sechs aussieht. Gewählt: sechs Felder, wie gewünscht. Das Skript erzeugt sie aus einem normalen Feld; ohne Skript bleibt das normale Feld.

## Verhalten

### IPv6-Sperre

- Die Sperre zählt IPv6-Adressen je /64-Netz, IPv4 je Adresse. `::ffff:a.b.c.d` zählt als `a.b.c.d`.
- Log und Sitzungstabelle behalten die volle Adresse.

### scrypt

- Neue Hashes: N = 2^16, r = 8, p = 1 (64 MiB).
- Nach erfolgreichem Login wird ein Hash mit anderen Parametern neu berechnet und gespeichert. `password_changed_at` und Sitzungen bleiben.
- Höchstens 2 scrypt-Berechnungen gleichzeitig. Weitere warten.

### Zwei-Faktor: Einrichten (Einstellungen)

- Neue breite Karte „Zwei-Faktor-Anmeldung“ unter „Konto“, Gruppe „Verbindung und Konto“.
- Aus: ein Satz und „Einrichten“. „Einrichten“ legt einen neuen Schlüssel als vorläufig ab.
- Vorläufig: QR-Code (`otpauth://totp/…`, Aussteller „Visu.AI Atelier“), darunter der Schlüssel in Vierergruppen, Felder „Code aus der App“ und „Aktuelles Passwort“, „Einschalten“ und „Abbrechen“.
- „Einschalten“ prüft Passwort und Code. Danach: Schlüssel aktiv, 10 Wiederherstellungscodes werden einmal angezeigt, andere Sitzungen enden.
- Ein: Datum und Zahl der übrigen Wiederherstellungscodes, ein Passwortfeld mit „Neue Wiederherstellungscodes“ und „Ausschalten“ in einer Zeile.
- Falsches Passwort oder falscher Code zählen in die Login-Sperre.

### Zwei-Faktor: Anmeldung

- Passwort richtig und Zwei-Faktor ein: keine Sitzung, sondern Weiterleitung auf `/login/code`. Ein Cookie `atelier_login` (Pfad `/login`, 5 Minuten) verweist auf den Zwischenstand im Speicher.
- Die Seite zeigt sechs Felder. Eine Ziffer springt ins nächste Feld, Rücktaste im leeren Feld ins vorige, ←/→ wechseln. Einfügen und Autofill verteilen die Ziffern. Die sechste Ziffer schickt das Formular ab.
- Falscher Code: Meldung, Felder leer, Fokus im ersten Feld. Nach 5 falschen Codes oder 5 Minuten endet der Zwischenstand; die Anmeldeseite sagt warum.
- Ein Code gilt nur einmal: gespeichert wird der letzte angenommene 30-Sekunden-Schritt. Angenommen werden der aktuelle, der vorige und der nächste Schritt.
- „Wiederherstellungscode verwenden“ zeigt stattdessen ein Textfeld. Ein Wiederherstellungscode wird nach Gebrauch gelöscht.
- Fehlversuche zählen in die Login-Sperre und schreiben `login code failed ip=… user="…"`.
- Nach 10 falschen Codes je Benutzer in 15 Minuten lehnt der Code-Schritt diesen Benutzer ab, von jeder Adresse. Ergänzt nach dem Review: Nur wer das Passwort hat, kommt bis hierher; die Sperre je /64 allein ließe mit einem /48 zu viele Versuche zu. Ein Versuch wird vor der Prüfung gezählt.

### Befehl

- `python -m visuai_atelier.users disable-2fa <name>` schaltet die Zwei-Faktor-Anmeldung aus und löscht die Wiederherstellungscodes.

## Speicher

Migration 6: Spalten `totp_secret`, `totp_pending`, `totp_last_step`, `totp_enabled_at` in `users`; Tabelle `recovery_codes` mit dem SHA-256 je Code. Der TOTP-Schlüssel steht im Klartext wie der reAPI-Schlüssel; wer die Datenbank hat, braucht trotzdem das Passwort.

## Meine Entscheidungen (vom Nutzer nicht festgelegt)

Zwischenstand im Speicher. 5 Minuten und 5 Versuche. Bestätigen und Ausschalten verlangen das Passwort. Andere Sitzungen enden beim Einschalten. Wiederherstellungscodes im Format `XXXX-XXXX` aus dem Alphabet des Einrichtungscodes. In den Einstellungen ein normales Codefeld ohne automatisches Abschicken, weil dort zusätzlich das Passwort nötig ist. Höchstens 2 scrypt-Berechnungen gleichzeitig. Tests rechnen scrypt mit kleinerem N.
