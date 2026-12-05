"""TOTP: own implementation of RFC 6238 (on top of HOTP, RFC 4226).

Taken over unchanged from the original Streamlit project, except that the QR code
is now an SVG data URL for the browser instead of PNG bytes.

Defaults that every common authenticator app understands (Ente Auth, 2FAS,
Google/Microsoft Authenticator): SHA-1, 6 digits, 30-second steps.
"""
import base64
import hashlib
import hmac
import io
import secrets
import struct
import time
from urllib.parse import quote, urlencode

import qrcode
import qrcode.image.svg

DIGITS = 6
PERIOD = 30   # seconds per time step
WINDOW = 1    # accept one step before and after (clock drift)
ISSUER = "MFA Service"


def new_secret() -> str:
    """160-bit random secret as Base32, as recommended by RFC 4226 (S-02)."""
    return base64.b32encode(secrets.token_bytes(20)).decode()


def _key(secret: str) -> bytes:
    s = secret.replace(" ", "").upper()
    return base64.b32decode(s + "=" * (-len(s) % 8))


def code_at(key: bytes, counter: int, digits: int = DIGITS, digest=hashlib.sha1) -> str:
    """HOTP value for one counter (RFC 4226, section 5.3)."""
    mac = hmac.new(key, struct.pack(">Q", counter), digest).digest()
    offset = mac[-1] & 0x0F
    number = struct.unpack(">I", mac[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10 ** digits).zfill(digits)


def matching_step(secret: str, entered: str, last_step: int | None, now: float | None = None) -> int | None:
    """Return the time step the code belongs to, or None.

    Steps at or before last_step are rejected, so a code works only once (S-03).
    All candidate steps are always compared, in constant time (S-04).
    """
    entered = entered.strip().replace(" ", "")
    if not (entered.isdigit() and len(entered) == DIGITS):
        return None
    current = int((time.time() if now is None else now) // PERIOD)
    key = _key(secret)
    found = None
    for step in range(current - WINDOW, current + WINDOW + 1):
        if hmac.compare_digest(code_at(key, step), entered) and (last_step is None or step > last_step):
            found = step
    return found


def provisioning_uri(secret: str, email: str) -> str:
    """otpauth:// address that the authenticator app reads from the QR code."""
    label = quote(f"{ISSUER}:{email}")
    query = urlencode({"secret": secret, "issuer": ISSUER, "algorithm": "SHA1",
                       "digits": DIGITS, "period": PERIOD})
    return f"otpauth://totp/{label}?{query}"


def qr_svg_data_url(uri: str) -> str:
    """QR code of the otpauth:// address as an SVG data URL (white background, so it
    can be scanned on the dark page). Same module size and border as the original."""
    buf = io.BytesIO()
    qrcode.make(uri, box_size=8, border=3, image_factory=qrcode.image.svg.SvgFillImage).save(buf)
    return "data:image/svg+xml;base64," + base64.b64encode(buf.getvalue()).decode()
