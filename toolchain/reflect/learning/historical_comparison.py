"""Cross-build historical comparison for RVAs and struct offsets."""

from __future__ import annotations

from typing import Any


def diff_build_caches(old_cache: dict[str, Any], new_cache: dict[str, Any]) -> dict[str, Any]:
    """Compare two reflection caches and summarize RVA/offset shifts."""
    old_rvas = old_cache.get("rvas", {})
    new_rvas = new_cache.get("rvas", {})
    old_offs = old_cache.get("offsets", {})
    new_offs = new_cache.get("offsets", {})

    rva_changes: dict[str, dict[str, Any]] = {}
    for sym in sorted(set(old_rvas) | set(new_rvas)):
        o = old_rvas.get(sym)
        n = new_rvas.get(sym)
        if o != n:
            rva_changes[sym] = {"old": o, "new": n}

    offset_changes: dict[str, dict[str, Any]] = {}
    for key in sorted(set(old_offs) | set(new_offs)):
        o = old_offs.get(key)
        n = new_offs.get(key)
        if o != n:
            delta = (int(n, 16) - int(o, 16)) if (o and n) else None
            offset_changes[key] = {
                "old": o,
                "new": n,
                "delta": f"{delta:+d} ({'+' if delta >= 0 else '-'}0x{abs(delta):X})" if delta is not None else None,
            }

    return {
        "old_timestamp": old_cache.get("timestamp_hex"),
        "new_timestamp": new_cache.get("timestamp_hex"),
        "rvas_unchanged": len(set(old_rvas) & set(new_rvas)) - len([k for k in rva_changes if k in old_rvas and k in new_rvas]),
        "rva_changes": rva_changes,
        "offset_changes": offset_changes,
    }
