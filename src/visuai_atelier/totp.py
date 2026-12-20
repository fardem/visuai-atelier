"""Time-based one-time codes (RFC 6238) for the two-factor sign-in.

SHA-1, 6 digits, 30 seconds: the values every authenticator app assumes when the QR code names none.
"""

import base64
import hashlib
import hmac
import secrets
import struct
from datetime import datetime
from urllib.parse import quote

import segno

PERIOD = 30
DIGITS = 6
ISSUER = "Visu.AI Atelier"


def new_secret() -> str:
    """20 random bytes in Base32; 20 bytes give 32 characters without padding."""
    return base64.b32encode(secrets.token_bytes(20)).decode()


def step_of(now: datetime) -> int:
    return int(now.timestamp()) // PERIOD


def code_at(secret: str, step: int) -> str:
    digest = hmac.new(base64.b32decode(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    value = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(value % 10**DIGITS).zfill(DIGITS)


def matching_step(secret: str, code: str, now: datetime, after_step: int) -> int | None:
    """The step `code` belongs to, if it is the current, the previous or the next one and later than `after_step`."""
    code = code.replace(" ", "")
    if len(code) != DIGITS or not (code.isascii() and code.isdecimal()):
        return None
    current = step_of(now)
    for step in (current - 1, current, current + 1):  # the phone's clock may be up to 30 s off
        if step > after_step and hmac.compare_digest(code_at(secret, step), code):
            return step
    return None


def provisioning_uri(secret: str, username: str) -> str:
    label = f"{quote(ISSUER, safe='')}:{quote(username, safe='')}"
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(ISSUER, safe='')}"


def qr_svg(text: str) -> str:
    """The QR code as inline SVG; app.css colours `.qr` and `.qr-modules`."""
    return segno.make(text, error="m").svg_inline(
        scale=1, dark="#000", light=None, svgclass="qr", lineclass="qr-modules", omitsize=True
    )
