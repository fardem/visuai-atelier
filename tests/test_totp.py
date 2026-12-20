import base64
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlsplit

import pytest

from visuai_atelier import totp

RFC_SECRET = base64.b32encode(b"12345678901234567890").decode()


def at(seconds: int) -> datetime:
    return datetime.fromtimestamp(seconds, UTC)


# RFC 6238 appendix B, SHA-1; the 8-digit values cut to their last 6 digits.
@pytest.mark.parametrize(
    ("seconds", "code"),
    [(59, "287082"), (1111111109, "081804"), (1111111111, "050471"), (1234567890, "005924"),
     (2000000000, "279037"), (20000000000, "353130")],
)
def test_rfc_6238_vectors(seconds, code):
    assert totp.code_at(RFC_SECRET, totp.step_of(at(seconds))) == code


def test_new_secret_is_base32_of_20_bytes():
    secret = totp.new_secret()
    assert len(secret) == 32 and "=" not in secret and len(base64.b32decode(secret)) == 20
    assert totp.new_secret() != secret


def test_matching_step_accepts_one_step_either_side():
    now = at(1234567890)
    step = totp.step_of(now)
    for offset in (-1, 0, 1):
        assert totp.matching_step(RFC_SECRET, totp.code_at(RFC_SECRET, step + offset), now, 0) == step + offset
    for offset in (-2, 2):
        assert totp.matching_step(RFC_SECRET, totp.code_at(RFC_SECRET, step + offset), now, 0) is None


def test_matching_step_refuses_a_used_step():
    now = at(1234567890)
    step = totp.step_of(now)
    code = totp.code_at(RFC_SECRET, step)
    assert totp.matching_step(RFC_SECRET, code, now, after_step=step - 1) == step
    assert totp.matching_step(RFC_SECRET, code, now, after_step=step) is None


@pytest.mark.parametrize("code", ["", "12345", "1234567", "abcdef", "٠٠٥٩٢٤", "00592４"])
def test_matching_step_refuses_malformed_codes(code):
    assert totp.matching_step(RFC_SECRET, code, at(1234567890), 0) is None


def test_matching_step_ignores_spaces():
    assert totp.matching_step(RFC_SECRET, " 005 924 ", at(1234567890), 0) == totp.step_of(at(1234567890))


def test_provisioning_uri():
    uri = urlsplit(totp.provisioning_uri("JBSWY3DPEHPK3PXP", "Faruk D"))
    assert (uri.scheme, uri.netloc) == ("otpauth", "totp")
    assert uri.path == "/Visu.AI%20Atelier:Faruk%20D"
    assert parse_qs(uri.query) == {"secret": ["JBSWY3DPEHPK3PXP"], "issuer": ["Visu.AI Atelier"]}


def test_qr_svg():
    svg = totp.qr_svg(totp.provisioning_uri("JBSWY3DPEHPK3PXP", "admin"))
    assert svg.startswith('<svg viewBox="0 0 ') and 'class="qr"' in svg and 'class="qr-modules"' in svg
    assert "<script" not in svg and "admin" not in svg
