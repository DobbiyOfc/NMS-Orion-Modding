"""AOB signature scanner and `.text` section hashing utilities."""

from __future__ import annotations

import re
from functools import lru_cache


def fnv1a_64(data: bytes) -> int:
    """Compute a deterministic 64-bit FNV-1a hash (matches native C++ runtime)."""
    h = 0xCBF29CE484222325
    prime = 0x100000001B3
    mask = 0xFFFFFFFFFFFFFFFF
    for b in data:
        h ^= b
        h = (h * prime) & mask
    return h


def parse_aob(signature: str) -> list[int | None]:
    """Parse a space-separated hex pattern with `?` / `??` wildcards."""
    return [None if tok in ("?", "??") else int(tok, 16) for tok in signature.split()]


@lru_cache(maxsize=256)
def _compile_aob_regex(signature: str) -> re.Pattern[bytes]:
    pat = parse_aob(signature)
    if not pat or pat[0] is None:
        raise ValueError(f"AOB signature must start with a concrete byte: {signature!r}")
    parts = [b"." if tok is None else re.escape(bytes([tok])) for tok in pat]
    # Use lookahead so overlapping matches are preserved just like pos + 1
    return re.compile(b"(?=(" + b"".join(parts) + b"))", re.DOTALL)


def scan_aob(text: bytes, text_rva: int, signature: str) -> list[int]:
    """Scan a PE `.text` buffer for all matching RVAs of an AOB signature."""
    rx = _compile_aob_regex(signature)
    return [text_rva + m.start() for m in rx.finditer(text)]
