# Anmeldung härten und Zwei-Faktor-Anmeldung – Plan, Version 0.13.0

> **Für Ausführende:** superpowers:executing-plans, Aufgabe für Aufgabe, test-first.

**Ziel:** IPv6-Sperre je /64, scrypt N = 2^16 mit Neuberechnung, optionale Zwei-Faktor-Anmeldung (TOTP) mit sechs Ziffernfeldern.

**Spec:** `docs/superpowers/specs/2026-12-20-login-hardening-two-factor-design.md`

## Globale Vorgaben

- CLAUDE.md gilt: Texte über `t()` in en/de/tr mit denselben Schlüsseln, Farben nur als Token in `app.css`, Kommentare nach Abschnitt 3.
- Neue Abhängigkeit nur `segno>=1.6`.
- Testsuite: `timeout 600 .venv/bin/pytest`.

## Review-Schwerpunkte

1. Doppeltes Absenden der sechsten Ziffer (Autofill plus Tastendruck) darf keinen zweiten Fehlversuch zählen.
2. Ein Code darf nach erfolgreicher Anmeldung nicht ein zweites Mal gelten, auch nicht im selben 30-Sekunden-Schritt.
3. Das Cookie `atelier_login` darf ohne richtiges Passwort nie entstehen und nach Ablauf nichts mehr öffnen.
4. Die Einstellungsseite darf Wiederherstellungscodes nur direkt nach dem Erzeugen zeigen.
5. Ein Benutzer ohne Zwei-Faktor meldet sich an wie bisher.

---

### Aufgabe 1: Sperre je /64

**Dateien:** `web/auth.py`, `tests/test_auth_web.py`

- `throttle_key(ip: str) -> str`: IPv6 → `"<netz>/64"`, IPv4-gemappt → IPv4, sonst unverändert (`"unknown"`, `"testclient"`).
- `LoginThrottle.wait_for` und `record_failure` rechnen mit `throttle_key`.
- Tests: `test_throttle_key_groups_ipv6_by_64`, `test_throttle_counts_one_ipv6_network_together`, `test_throttle_keeps_ipv4_addresses_apart`.

### Aufgabe 2: scrypt

**Dateien:** `users.py`, `tests/conftest.py`, `tests/test_users.py`, `pyproject.toml` (Marker)

- `SCRYPT_N = 2**16`; `maxmem` aus N und r; `_SCRYPT_SLOTS = threading.BoundedSemaphore(2)` um `hashlib.scrypt`.
- `needs_rehash(stored: str) -> bool`; `authenticate` speichert nach Erfolg einen neuen Hash, wenn nötig.
- conftest: autouse-Fixture setzt `users.SCRYPT_N = 2**10`, außer bei Marker `real_scrypt`.
- Tests: `test_new_hashes_use_n_2_16` (real_scrypt), `test_login_rehashes_an_old_hash`, `test_rehash_keeps_sessions_and_change_date`, `test_scrypt_runs_at_most_two_at_once`.

### Aufgabe 3: TOTP-Rechnung

**Dateien:** neu `totp.py`, `tests/test_totp.py`, `pyproject.toml` (segno)

- `PERIOD = 30`, `DIGITS = 6`; `new_secret() -> str` (20 Byte, Base32 ohne `=`), `code_at(secret, step) -> str`, `step_of(now) -> int`, `matching_step(secret, code, now, after_step) -> int | None` (Schritte −1, 0, +1, nur > `after_step`), `provisioning_uri(secret, username) -> str`, `qr_svg(uri) -> str`.
- Tests: Testvektoren aus RFC 6238 Anhang B (SHA-1, 8 Ziffern auf 6 gekürzt), Fenster, Wiederholung, URI, SVG.

### Aufgabe 4: Speicher und Befehl

**Dateien:** `db.py` (Migration 6), `users.py`, `tests/test_users.py`, `tests/test_db.py`

- `UserStore`: `two_factor(user_id) -> TwoFactor` (enabled_at, pending, recovery_left), `start_two_factor`, `cancel_two_factor_setup`, `enable_two_factor(user_id, code) -> list[str] | None`, `new_recovery_codes(user_id) -> list[str]`, `disable_two_factor`, `has_two_factor`, `check_second_factor(user_id, code) -> bool`.
- CLI `disable-2fa <name>`.
- Tests: Ablauf Einschalten, falscher Code, Wiederholung abgelehnt, Wiederherstellungscode einmal, Ausschalten, CLI.

### Aufgabe 5: Anmeldeschritt

**Dateien:** neu `web/two_factor.py`, `web/auth.py`, `main.py`, neu `templates/login_code.html`, `templates/login.html`, `templates/_auth_layout.html`, neu `static/otp.js`, `static/app.css`, i18n, neu `tests/test_two_factor_web.py`

- `PendingLogins` (5 Minuten, 5 Versuche), Cookie `atelier_login`, `GET/POST /login/code`, `?recovery=1`.
- `POST /login` leitet bei Zwei-Faktor auf `/login/code`. `/login?code=expired|attempts` zeigt die Meldung.
- Tests: ohne Zwei-Faktor wie bisher, mit Zwei-Faktor kein Sitzungscookie vor dem Code, richtiger Code meldet an und behält `next`, falscher Code, 5 Versuche, Ablauf, Wiederherstellungscode, Sperre, Log-Zeile.

### Aufgabe 6: Einstellungen

**Dateien:** `web/two_factor.py`, `web/settings_page.py`, `templates/settings.html`, `static/settings.js`, `static/app.css`, i18n, `tests/test_two_factor_web.py`

- Routen `POST /account/two-factor/start|cancel|enable|recovery-codes|disable`.
- Karte `#two-factor` in drei Zuständen; Codes nur in der Antwort auf `enable` und `recovery-codes`.
- Tests je Route, Sperre, Codes erscheinen nicht auf `GET /settings`.

### Aufgabe 7: Abschluss

- Browser-Prüfung (Playwright): Einrichten mit QR, Anmeldung mit Tippen, Einfügen, falschem Code, Wiederherstellungscode; 390 und 1920 Pixel.
- README (Settings, Sign-in, First user and forgotten password), CHANGELOG 0.13.0, Version 0.13.0.
- Ganze Suite, Review des ganzen Branches, Push.
