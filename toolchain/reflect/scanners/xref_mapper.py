"""Single-Pass Non-Virtual Function Mapper via `.rdata` String XRefs (`orion_reflect.scanners.xref_mapper`).

Discovers non-virtual gameplay functions across all domains in `NMS.exe` by
scanning `.text` once for `LEA reg, [rip+disp32]` instructions pointing to
meaningful `.rdata` strings (class names, reward types, UI paths, gameplay anchors),
resolving exact `.pdata` function boundaries and `iced-x86` x64 signatures.

Usage:
  python -m orion_reflect.scanners.xref_mapper
"""

from __future__ import annotations

import json
import re
import struct
from pathlib import Path
from typing import Any, Optional

from toolchain.ui_tokens.config import ORION_ROOT, get_nms_exe_path
from toolchain.reflect.analyzer.binary_analyzer import BinaryAnalyzer
from toolchain.reflect.discover import OrionDiscover
from toolchain.reflect.scanners.batch_discover import infer_x64_signature, route_class_to_domain

XREF_FUNCTIONS_PATH = ORION_ROOT / "toolchain" / "reflect" / "cache" / "xref_functions.json"

_ANCHOR_RE = re.compile(
    rb"\x00(c?Gc(?:Reward|Player|Spaceship|Ship|Inventory|Fleet|Freighter|Settlement|"
    rb"Sentinel|Wanted|Weapon|Multitool|Creature|Building|Mission|Trade|Economy|"
    rb"Fishing|Vehicle|Weather|Hazard|Biome|Portal|Frontend)[A-Za-z0-9_]{2,56})(?=\x00)"
)


def run_xref_mapper(
    exe_path: Optional[Path] = None,
    *,
    out_path: Path = XREF_FUNCTIONS_PATH,
    max_per_domain: int = 120,
) -> dict[str, Any]:
    """Single-pass scan of `.rdata` anchors + `.text` LEA XRefs -> categorized non-virtual functions."""
    target_exe = Path(exe_path) if exe_path else get_nms_exe_path()
    ba = BinaryAnalyzer(target_exe)
    discover = OrionDiscover(target_exe)

    # 1. Index meaningful .rdata anchor strings
    str_rva_to_name: dict[int, str] = {}
    for sec in ba.pe.sections:
        sname = sec.Name.rstrip(b"\x00")
        if sname not in (b".rdata", b".data"):
            continue
        sva = int(sec.VirtualAddress)
        raw = sec.get_data()
        for m in _ANCHOR_RE.finditer(raw):
            str_rva_to_name[sva + m.start(1)] = m.group(1).decode("ascii", errors="ignore")

    # 2. Single-pass scan of .text for RIP-relative LEA (48 8D / 4C 8D with ModRM mod=00 rm=101)
    text = ba.text
    t_rva = ba.text_rva
    fn_hits: dict[int, list[str]] = {}
    n = len(text)
    idx = 0
    while True:
        pos = text.find(b"\x8d", idx)
        if pos < 1 or pos + 6 > n:
            break
        idx = pos + 1
        rex = text[pos - 1]
        if rex not in (0x48, 0x4C):
            continue
        modrm = text[pos + 1]
        if (modrm & 0xC7) != 0x05:  # mod=00, rm=101 -> [rip + disp32]
            continue
        disp = struct.unpack_from("<i", text, pos + 2)[0]
        target_rva = t_rva + pos + 6 + disp
        sname = str_rva_to_name.get(target_rva)
        if not sname:
            continue
        fb = discover.function_at(t_rva + pos - 1)
        if fb is None:
            continue
        fn_hits.setdefault(fb.begin_rva, []).append(sname)

    # 3. Classify & infer x64 signatures
    domains: dict[str, list[dict[str, Any]]] = {}
    for fn_rva, anchors in sorted(fn_hits.items()):
        primary = anchors[0]
        dom = route_class_to_domain(primary)
        if dom == "misc":
            # Secondary routing by keyword
            low = primary.lower()
            if "reward" in low:
                dom = "economy"
            elif "weather" in low or "storm" in low or "hazard" in low:
                dom = "hazards"
        dlist = domains.setdefault(dom, [])
        if len(dlist) >= max_per_domain:
            continue
        off = fn_rva - t_rva
        sig = infer_x64_signature(text[off : off + 256], fn_rva)
        fb = discover.function_at(fn_rva)
        dlist.append({
            "name": f"Fn_{primary}_{fn_rva:X}",
            "rva": f"0x{fn_rva:X}",
            "func_size": fb.size if fb else 0,
            "anchors": sorted(set(anchors))[:6],
            "naming_confidence": 82,
            "tier": "PROBABLE",
            **sig,
        })

    fp = ba.fingerprint()
    payload = {
        "schema_version": "1.0.0",
        "pe_timestamp": fp.pe_timestamp,
        "total_anchors": len(str_rva_to_name),
        "total_functions": sum(len(v) for v in domains.values()),
        "domains": domains,
    }
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


if __name__ == "__main__":
    res = run_xref_mapper()
    print(
        f"[XRefMapper] Anchors: {res['total_anchors']} | Domains: {len(res['domains'])} | "
        f"Non-virtual functions: {res['total_functions']}"
    )
    print(f"  Saved: {XREF_FUNCTIONS_PATH}")


