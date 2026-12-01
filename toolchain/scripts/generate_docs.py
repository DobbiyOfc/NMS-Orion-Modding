"""Generates an up-to-date native C-API export index into docs/APIs/EXPORTS_INDEX.md."""

from __future__ import annotations

from pathlib import Path
import sys

import pefile

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))


def generate() -> Path:
    dll_path = ROOT / "runtime" / "OrionCore.dll"
    pe = pefile.PE(str(dll_path), fast_load=True)
    pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_EXPORT"]])
    exports = sorted(e.name.decode("utf-8", errors="ignore") for e in pe.DIRECTORY_ENTRY_EXPORT.symbols if e.name)

    lines = [
        "# OrionCore — Auto-Generated Native C-API Exports Index",
        "",
        f"## Native C-API Exports ({len(exports)} total)",
        "",
    ]
    for name in exports:
        lines.append(f"- `{name}`")

    out = ROOT / "docs" / "APIs" / "EXPORTS_INDEX.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out


if __name__ == "__main__":
    p = generate()
    print(f"Generated {p}")
