"""Deep Offline Mapper for No Man's Sky UI Ecosystem (Build 185034).

Produces machine-readable catalogs of:
1. All UI .MBIN templates across NMS .pak archives (re_knowledge/ui_mbin_catalog.json)
2. All 9,725 official .DDS textures in NMSARC.TexUI.pak (orion_core/texui_catalog.json)
3. Binary UI Engine RVAs, vtable methods, drag-drop/frontend/refiner hooks, and Wwise UI SFX names
   (re_knowledge/ui_binary_map.json)
"""

from __future__ import annotations

import json
import re
import sqlite3
import struct
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import pefile
from toolchain.orion_pak import OrionPak
from iced_x86 import Decoder, Formatter, FormatterSyntax, Mnemonic

from toolchain.ui_tokens.config import ORION_ROOT, RE_DB_PATH, detect_nms_game_dir, get_nms_exe_path

ROOT = ORION_ROOT
_NMS_DIR = detect_nms_game_dir()
NMS_EXE = get_nms_exe_path()
TEXUI_PAK = (_NMS_DIR / "GAMEDATA" / "PCBANKS" / "NMSARC.TexUI.pak") if _NMS_DIR else (ORION_ROOT / "PCBANKS" / "NMSARC.TexUI.pak")
DB_PATH = RE_DB_PATH


def catalog_ui_mbins() -> dict[str, Any]:
    db = sqlite3.connect(str(DB_PATH))
    rows = db.execute(
        "SELECT filepath, pak_name FROM pak_files WHERE filepath LIKE 'ui/%' ORDER BY filepath"
    ).fetchall()
    cats: dict[str, list[str]] = defaultdict(list)
    for fp, _ in rows:
        parts = fp.split("/")
        cat = parts[1] if len(parts) > 2 else "root"
        cats[cat].append(fp)

    refiner_related = [
        fp for fp, _ in rows
        if any(k in fp for k in ("refin", "process", "slot", "craft", "bar", "scroll", "slider", "cursor", "popup", "dialog", "button"))
    ]
    out = {
        "total_ui_files": len(rows),
        "categories": {
            k: {"count": len(v), "files": v[:30]}
            for k, v in sorted(cats.items(), key=lambda kv: -len(kv[1]))
        },
        "key_widgets_and_screens": {
            "refiner_processor": [fp for fp, _ in rows if "refin" in fp or "process" in fp or "cook" in fp or "maint" in fp],
            "slots_and_inventory": [fp for fp, _ in rows if "slot" in fp or "inventory" in fp],
            "buttons_and_controls": [fp for fp, _ in rows if any(w in fp for w in ("button", "slider", "scroll", "checkbox", "toggle", "dropdown"))],
            "popups_and_dialogs": [fp for fp, _ in rows if any(w in fp for w in ("popup", "dialog", "modal", "confirm"))],
            "hud_screens": [fp for fp, _ in rows if fp.startswith("ui/hud/")],
        },
        "refiner_related_count": len(refiner_related),
    }
    (ROOT / "re_knowledge" / "ui_mbin_catalog.json").write_text(
        json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return out


def catalog_texui() -> dict[str, Any]:
    buckets: dict[str, list[str]] = defaultdict(list)
    with OrionPak(TEXUI_PAK) as pak:
        for fn in sorted(pak.filenames):
            low = fn.lower().replace("\\", "/")
            parts = low.split("/")
            bucket = "/".join(parts[:4]) if len(parts) >= 4 else "/".join(parts[:-1])
            buckets[bucket].append(low)

    out = {
        "total_textures": sum(len(v) for v in buckets.values()),
        "buckets": {
            k: {"count": len(v), "samples": v[:12]}
            for k, v in sorted(buckets.items(), key=lambda kv: -len(kv[1]))
        },
    }
    (ROOT / "orion_core" / "texui_catalog.json").write_text(
        json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return out


def scan_binary_ui_engine() -> dict[str, Any]:
    pe = pefile.PE(str(NMS_EXE), fast_load=True)
    data = pe.__data__
    base = pe.OPTIONAL_HEADER.ImageBase

    def find_pat(pat: str) -> list[str]:
        rx = b"".join(b"." if x in ("?", ".") else re.escape(bytes([int(x, 16)])) for x in pat.split())
        return [hex(pe.get_rva_from_offset(m.start())) for m in re.finditer(rx, data, re.DOTALL)]

    # Verify patterns from our reverse-engineering across UI, Frontend, Inventory, Audio
    patterns = {
        "cGcNGuiLayer::cGcNGuiLayer": "48 89 5C 24 ? 48 89 6C 24 ? 48 89 74 24 ? 57 48 83 EC ? 48 8B F9 E8",
        "cGcNGuiLayer::LoadFromMetadata": "48 8B C4 53 48 81 EC ? ? ? ? 48 89 78 ? 4C 8B D2",
        "cGcNGuiLayer::FindElementRecursive": "40 55 57 41 57 48 83 EC ? 4C 8B 89",
        "cGcNGuiElement::Render": "4C 8B DC 53 48 81 EC ? ? ? ? 49 89 6B ? 48 8B D9",
        "cGcNGuiElement::GetPosition": "48 83 EC ? 48 8B 41 ? 45 85 C0",
        "cGcNGuiElement::SetPosition": "48 83 EC ? 4C 8B 59 ? 4C 8B D1",
        "cTkHashedNGuiElement": "4C 8B D9 45 8B D0",
        "cTkNGui::DoElement": "48 8B C4 48 89 58 ? 48 89 70 ? 48 89 78 ? 55 41 54 41 55 41 56 41 57 48 81 EC ? ? ? ? 0F 29 70 ? 0F 29 78 ? 48 8D A8 ? ? ? ? 48 83 E5 ? F3 0F 10 0D",
        "cGcNGuiText::EditElement": "48 8B C4 48 89 58 ? 48 89 70 ? 48 89 78 ? 55 41 54 41 55 41 56 41 57 48 81 EC ? ? ? ? 0F 29 70 ? 48 8D A8 ? ? ? ? 48 83 E5 ? 48 8B 01",
        "cGcFrontendManager::UpdateRender": "48 8B C4 48 89 58 ? 55 56 57 41 54 41 55 41 56 41 57 48 8D A8 ? ? ? ? 48 81 EC ? ? ? ? 44 0F 29 90",
        "cGcFrontendManager::Activate": "40 55 56 57 41 57 48 8B EC",
        "cGcFrontendManager::QueueFrontendPage": "48 63 81 ? ? ? ? 48 03 C0 83 BC C1 ? ? ? ? ? 75 ? 89 94 C1",
        "cGcFrontendManager::ShowMessageBox": "48 89 5C 24 ? 48 89 74 24 ? 57 48 83 EC ? 66 C7 41",
        "cGcFrontendManager::LoadPage": "48 8B C4 53 48 81 EC ? ? ? ? 48 89 68 ? 48 8B D9 8B 89",
    }
    matched = {k: find_pat(v)[:5] for k, v in patterns.items()}

    # Dump cGcNGuiLayer vtable (0x4B10980) first 16 slots + size/prologue info
    vtable_off = pe.get_offset_from_rva(0x4B10980)
    vtable_ptrs = struct.unpack_from("<16Q", data, vtable_off)
    vtable_info = [{"slot": i, "offset": f"+0x{i*8:X}", "rva": hex(p - base)} for i, p in enumerate(vtable_ptrs)]

    # Scan for official Wwise UI audio event strings (UI_*, Play_UI_*, Frontend_*)
    ui_sfx = sorted(set(
        m.group(0).decode("ascii", errors="ignore")
        for m in re.finditer(rb"\b(?:UI|Play_UI|FE|Menu)_[A-Za-z0-9_]{3,48}\b", data)
    ))

    # Scan for Refiner / Inventory UI strings in binary
    refiner_strings = sorted(set(
        m.group(0).decode("ascii", errors="ignore")
        for m in re.finditer(rb"UI/[A-Za-z0-9_/\\.-]*(?:REFIN|PROCESS|MAINT|INVENT|SLOT|POPUP)[A-Za-z0-9_/\\.-]*", data, re.IGNORECASE)
    ))

    out = {
        "verified_patterns": matched,
        "cGcNGuiLayer_vtable_rva": "0x4B10980",
        "cGcNGuiLayer_vtable_slots": vtable_info,
        "ui_audio_event_strings_count": len(ui_sfx),
        "ui_audio_event_samples": ui_sfx[:40],
        "refiner_inventory_ui_strings": refiner_strings[:40],
    }
    (ROOT / "re_knowledge" / "ui_binary_map.json").write_text(
        json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return out


def main() -> int:
    ui_cat = catalog_ui_mbins()
    print(f"[1/3] UI MBINs cataloged: {ui_cat['total_ui_files']} files across {len(ui_cat['categories'])} categories")
    print("  Refiner/Processor MBINs:", ui_cat["key_widgets_and_screens"]["refiner_processor"][:12])
    print("  Slot/Inventory MBINs:", ui_cat["key_widgets_and_screens"]["slots_and_inventory"][:12])
    print("  Buttons/Controls MBINs:", ui_cat["key_widgets_and_screens"]["buttons_and_controls"][:12])

    tex_cat = catalog_texui()
    print(f"[2/3] TexUI cataloged: {tex_cat['total_textures']} DDS textures across {len(tex_cat['buckets'])} buckets")

    bin_map = scan_binary_ui_engine()
    print(f"[3/3] Binary UI map complete: {bin_map['ui_audio_event_strings_count']} UI SFX strings found")
    for k, v in bin_map["verified_patterns"].items():
        print(f"  {k}: {len(v)} hits {v[:2]}")
    print("  Refiner/Inv strings in NMS.exe:", bin_map["refiner_inventory_ui_strings"][:12])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
