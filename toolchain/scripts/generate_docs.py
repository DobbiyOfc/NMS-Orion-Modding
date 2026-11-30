"""Generates an up-to-date API export & event schema index into docs/api/EXPORTS_INDEX.md."""

from __future__ import annotations

from pathlib import Path
import sys

import pefile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from orion_core.python.models.events import EVENT_SCHEMAS
from orion_core.python.models.capabilities import CAPABILITY_BITS


def generate() -> Path:
    pe = pefile.PE(str(ROOT / "orion_core" / "OrionCore.dll"), fast_load=True)
    pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_EXPORT"]])
    exports = sorted(e.name.decode("utf-8", errors="ignore") for e in pe.DIRECTORY_ENTRY_EXPORT.symbols if e.name)

    lines = [
        "# OrionCore v4.0 — Auto-Generated Exports & Event Schemas Index",
        "",
        f"## Native C-API Exports ({len(exports)} total)",
        "",
    ]
    for name in exports:
        lines.append(f"- `{name}`")

    lines += ["", "## Standardized Event Schemas", "", "| Event | Required Data Fields |", "|---|---|"]
    for ev, fields in sorted(EVENT_SCHEMAS.items()):
        fstr = ", ".join(f"`{f}`" for f in fields) if fields else "_none_"
        lines.append(f"| `{ev}` | {fstr} |")

    lines += ["", "## Capability Bitmask", "", "| Capability | Bit |", "|---|---|"]
    for cap, bit in CAPABILITY_BITS.items():
        lines.append(f"| `{cap}` | `{bit}` |")

    out = ROOT / "docs" / "api" / "EXPORTS_INDEX.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[generate_docs] Wrote {out}")
    return out


if __name__ == "__main__":
    generate()

