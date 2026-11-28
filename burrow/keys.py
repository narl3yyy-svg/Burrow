"""WireGuard key handling: Curve25519 key pairs encoded as base64.

The ``cryptography`` package is used when it is installed (it is on every
Kubuntu desktop). A small RFC 7748 implementation is kept as a fallback so
Burrow never depends on ``wg`` or third-party Python packages.
"""

from __future__ import annotations

import base64
import binascii
import secrets

KEY_LEN = 32

try:  # pragma: no cover - exercised implicitly when the package exists
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
except ImportError:  # pragma: no cover
    X25519PrivateKey = None


# --------------------------------------------------------------------- RFC 7748
_P = 2**255 - 19
_A24 = 121665


def _x25519_pure(scalar: bytes, u: bytes) -> bytes:
    k = bytearray(scalar)
    k[0] &= 248
    k[31] &= 127
    k[31] |= 64
    k_int = int.from_bytes(k, "little")
    x1 = int.from_bytes(u, "little") & ((1 << 255) - 1)
    x2, z2, x3, z3, swap = 1, 0, x1, 1, 0
    for t in reversed(range(255)):
        bit = (k_int >> t) & 1
        swap ^= bit
        if swap:
            x2, x3, z2, z3 = x3, x2, z3, z2
        swap = bit
        a, b = (x2 + z2) % _P, (x2 - z2) % _P
        aa, bb = a * a % _P, b * b % _P
        e = (aa - bb) % _P
        c, d = (x3 + z3) % _P, (x3 - z3) % _P
        da, cb = d * a % _P, c * b % _P
        x3 = (da + cb) ** 2 % _P
        z3 = x1 * (da - cb) ** 2 % _P
        x2 = aa * bb % _P
        z2 = e * (aa + _A24 * e) % _P
    if swap:
        x2, z2 = x3, z3
    return (x2 * pow(z2, _P - 2, _P) % _P).to_bytes(32, "little")


_BASEPOINT = (9).to_bytes(32, "little")


# --------------------------------------------------------------------- public API
def decode_key(text: str) -> bytes | None:
    """Return the 32 raw bytes of a base64 WireGuard key, or None if invalid."""
    text = text.strip()
    if len(text) != 44 or not text.endswith("="):
        return None
    try:
        raw = base64.b64decode(text, validate=True)
    except (binascii.Error, ValueError):
        return None
    return raw if len(raw) == KEY_LEN else None


def is_valid_key(text: str) -> bool:
    return decode_key(text) is not None


def _encode(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def generate_private_key() -> str:
    raw = bytearray(secrets.token_bytes(KEY_LEN))
    raw[0] &= 248
    raw[31] &= 127
    raw[31] |= 64
    return _encode(bytes(raw))


def public_key(private_key: str) -> str | None:
    """Derive the public key for a base64 private key (None if invalid)."""
    raw = decode_key(private_key)
    if raw is None:
        return None
    if X25519PrivateKey is not None:
        pub = X25519PrivateKey.from_private_bytes(raw).public_key()
        return _encode(pub.public_bytes(Encoding.Raw, PublicFormat.Raw))
    return _encode(_x25519_pure(raw, _BASEPOINT))
