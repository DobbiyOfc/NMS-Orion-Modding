"""Signature Evolution — Multi-version AOB fallback & candidate signature generation (v4.7)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from toolchain.reflect.discover import OrionDiscover
from toolchain.reflect.scanners.aob_scanner import scan_aob


@dataclass(frozen=True)
class SignatureMatch:
    rva: int
    pattern: str
    hit_count: int
    source: str  # "primary_aob" | "historical_aob" | "evolved_aob"


def try_known_signatures(
    text: bytes,
    text_rva: int,
    patterns: list[tuple[str, str]],
) -> Optional[SignatureMatch]:
    """Try ordered `(source, pattern)` candidates; return first unique 1-hit match."""
    for source, pat in patterns:
        if not pat:
            continue
        hits = scan_aob(text, text_rva, pat)
        if len(hits) == 1:
            return SignatureMatch(rva=hits[0], pattern=pat, hit_count=1, source=source)
    return None


def evolve_signature_for_rva(
    text: bytes,
    text_rva: int,
    func_rva: int,
    *,
    min_len: int = 20,
    max_len: int = 80,
) -> Optional[SignatureMatch]:
    """Generate a new auto-wildcarded 1-hit unique AOB starting at `func_rva`."""
    off = func_rva - text_rva
    if off < 0 or off + min_len > len(text):
        return None
    for length in range(min_len, max_len + 1, 4):
        if off + length > len(text):
            break
        tokens = OrionDiscover._wildcard_x64_prologue(text[off : off + length])
        while tokens and tokens[-1] == "?":
            tokens.pop()
        sig = " ".join(tokens)
        hits = scan_aob(text, text_rva, sig)
        if len(hits) == 1 and hits[0] == func_rva:
            return SignatureMatch(rva=func_rva, pattern=sig, hit_count=1, source="evolved_aob")
    return None

