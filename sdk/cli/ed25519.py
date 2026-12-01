"""Minimal pure-Python RFC 8032 Ed25519 implementation (zero external dependencies)."""

from __future__ import annotations

import hashlib
import secrets

_Q = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493


def _inv(z: int) -> int:
    return pow(z, _Q - 2, _Q)


_D = (-121665 * _inv(121666)) % _Q
_I = pow(2, (_Q - 1) // 4, _Q)


def _xrecover(y: int) -> int:
    xx = (y * y - 1) * _inv(_D * y * y + 1)
    x = pow(xx, (_Q + 3) // 8, _Q)
    if (x * x - xx) % _Q != 0:
        x = (x * _I) % _Q
    if x % 2 != 0:
        x = _Q - x
    return x


_BY = (4 * _inv(5)) % _Q
_BX = _xrecover(_BY)
_B = (_BX % _Q, _BY % _Q, 1, (_BX * _BY) % _Q)


def _edwards_add(p: tuple[int, int, int, int], q: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    x1, y1, z1, t1 = p
    x2, y2, z2, t2 = q
    a = ((y1 - x1) * (y2 - x2)) % _Q
    b = ((y1 + x1) * (y2 + x2)) % _Q
    c = (2 * _D * t1 * t2) % _Q
    d = (2 * z1 * z2) % _Q
    e = b - a
    f = d - c
    g = d + c
    h = b + a
    return ((e * f) % _Q, (g * h) % _Q, (f * g) % _Q, (e * h) % _Q)


def _scalarmult(p: tuple[int, int, int, int], e: int) -> tuple[int, int, int, int]:
    res = (0, 1, 1, 0)
    acc = p
    while e > 0:
        if e & 1:
            res = _edwards_add(res, acc)
        acc = _edwards_add(acc, acc)
        e >>= 1
    return res


def _encodepoint(p: tuple[int, int, int, int]) -> bytes:
    x, y, z, _ = p
    zi = _inv(z)
    xp = (x * zi) % _Q
    yp = (y * zi) % _Q
    bits = yp | ((xp & 1) << 255)
    return bits.to_bytes(32, "little")


def _decodepoint(s: bytes) -> tuple[int, int, int, int]:
    if len(s) != 32:
        raise ValueError("Invalid Ed25519 point length")
    unclamped = int.from_bytes(s, "little")
    y = unclamped & ((1 << 255) - 1)
    x_sign = unclamped >> 255
    if y >= _Q:
        raise ValueError("Invalid Ed25519 y coordinate")
    xx = (y * y - 1) * _inv(_D * y * y + 1) % _Q
    x = pow(xx, (_Q + 3) // 8, _Q)
    if (x * x - xx) % _Q != 0:
        x = (x * _I) % _Q
    if (x * x - xx) % _Q != 0:
        raise ValueError("Point not on Ed25519 curve")
    if (x & 1) != x_sign:
        x = _Q - x
    if x == 0 and x_sign == 1:
        raise ValueError("Invalid Ed25519 point encoding")
    return (x, y, 1, (x * y) % _Q)


def _h(data: bytes) -> bytes:
    return hashlib.sha512(data).digest()


def _clamp_scalar(digest: bytes) -> int:
    a = bytearray(digest[:32])
    a[0] &= 248
    a[31] &= 127
    a[31] |= 64
    return int.from_bytes(a, "little")


def generate_keypair() -> tuple[bytes, bytes]:
    """Return (private_seed_32b, public_key_32b)."""
    sk = secrets.token_bytes(32)
    pk = public_key_from_seed(sk)
    return sk, pk


def public_key_from_seed(sk: bytes) -> bytes:
    if len(sk) != 32:
        raise ValueError("Ed25519 private seed must be 32 bytes")
    a = _clamp_scalar(_h(sk))
    return _encodepoint(_scalarmult(_B, a))


def sign(sk: bytes, msg: bytes) -> bytes:
    if len(sk) != 32:
        raise ValueError("Ed25519 private seed must be 32 bytes")
    digest = _h(sk)
    a = _clamp_scalar(digest)
    prefix = digest[32:64]
    pk = _encodepoint(_scalarmult(_B, a))
    r = int.from_bytes(_h(prefix + msg), "little") % _L
    r_pt = _encodepoint(_scalarmult(_B, r))
    k = int.from_bytes(_h(r_pt + pk + msg), "little") % _L
    s = (r + k * a) % _L
    return r_pt + s.to_bytes(32, "little")


def verify(pk: bytes, msg: bytes, sig: bytes) -> bool:
    if len(pk) != 32 or len(sig) != 64:
        return False
    try:
        a_pt = _decodepoint(pk)
        r_pt = _decodepoint(sig[:32])
    except ValueError:
        return False
    s = int.from_bytes(sig[32:], "little")
    if s >= _L:
        return False
    k = int.from_bytes(_h(sig[:32] + pk + msg), "little") % _L
    lhs = _scalarmult(_B, s)
    rhs = _edwards_add(r_pt, _scalarmult(a_pt, k))
    return _encodepoint(lhs) == _encodepoint(rhs)
