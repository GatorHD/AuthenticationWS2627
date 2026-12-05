"""RFC 6238 test vectors and replay protection (taken over from the original project)."""
import base64

import pytest

from app import totp

RFC_KEY = b"12345678901234567890"  # SHA-1 key from RFC 6238, Appendix B


@pytest.mark.parametrize(("unix_time", "expected"), [
    (59, "94287082"),
    (1111111109, "07081804"),
    (1111111111, "14050471"),
    (1234567890, "89005924"),
    (2000000000, "69279037"),
    (20000000000, "65353130"),
])
def test_rfc6238_vectors(unix_time, expected):
    assert totp.code_at(RFC_KEY, unix_time // 30, digits=8) == expected


def test_matching_step_window_and_replay():
    secret = base64.b32encode(RFC_KEY).decode()
    now = 1111111111
    step = now // 30
    code = totp.code_at(RFC_KEY, step)
    assert totp.matching_step(secret, code, None, now) == step
    assert totp.matching_step(secret, code, None, now + 30) == step    # one step late: ok
    assert totp.matching_step(secret, code, None, now + 90) is None    # too late
    assert totp.matching_step(secret, code, step, now) is None         # replay
    assert totp.matching_step(secret, "12345", None, now) is None      # wrong length


def test_provisioning_uri():
    uri = totp.provisioning_uri("ABC", "alice@mfa.local")
    assert uri.startswith("otpauth://totp/MFA%20Service%3Aalice%40mfa.local?")
    assert "secret=ABC" in uri


def test_qr_code_is_an_svg_data_url():
    assert totp.qr_svg_data_url("otpauth://totp/x?secret=ABC").startswith("data:image/svg+xml;base64,")
