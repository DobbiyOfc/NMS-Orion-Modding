"""OrionReflect v4.0 — Offline Executable Analysis, Reflection & Validation Engine.

Analyzes No Man's Sky (`NMS.exe`), derives RVAs and struct offsets without hardcoded
addresses, computes PE compatibility fingerprints (timestamp, image size, `.text` hash),
indexes canonical UI page categories, and validates all invariants.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import pefile

from toolchain.ui_tokens.config import ORION_ROOT, RE_DB_PATH, REFLECT_CACHE_PATH, get_nms_exe_path
from toolchain.reflect.scanners.aob_scanner import fnv1a_64, scan_aob
from toolchain.reflect.scanners.struct_deriver import derive_struct_offsets
from toolchain.reflect.validators.offset_validator import validate_offsets
from toolchain.reflect.validators.signature_validator import ValidationResult, validate_signatures

ROOT = ORION_ROOT
DEFAULT_NMS_EXE = get_nms_exe_path()
CACHE_PATH = REFLECT_CACHE_PATH
SCHEMA_VERSION = "4.0.0"

# Canonical UI category classifiers (order matters: more specific rules first)
UI_PAGE_CLASSIFIERS: dict[str, tuple[str, ...]] = {
    "PORTAL": ("portal/portalpage", "ui/portalpage", "portal/displayuapage", "portal/popup_runes"),
    "SHIP_BUY": ("ui/buyscreen",),
    "SHIP_SWAP": ("ui/swappagenew", "ui/swappage"),
    "SHIP_BUILDER": ("ui/ship_builder_page",),
    "MULTITOOL_BUILDER": ("ui/multitool_builder_page",),
    "INVENTORY": ("ui/inventorypage", "switch_inventorypage"),
    "REFINER": ("ui/refinerpage",),
    "FOOD_UNIT": ("ui/foodunitpage",),
    "TECH_SHOP": ("ui/interactiontechshop", "ui/popup_buyselltech"),
    "SHOP": ("ui/tradepage", "ui/interactionshop", "ui/popup_buysell"),
    "TELEPORTER": ("ui/teleporterpage", "ui/interactionteleporternexuspage"),
    "DIALOG": ("ui/interactiondialogpage", "ui/interactionpage"),
    "SETTLEMENT": (
        "ui/settlement/settlementpage",
        "ui/interactionsettlementspage",
        "ui/settlement/settlementbuildingpage",
    ),
    "MISSION_BOARD": ("ui/missionboard/missionboardpage", "ui/nexusmissions/missionselectpage"),
    "MISSION_LOG": ("ui/missions/missionlogpage",),
    "DISCOVERY": ("ui/discoverypage",),
    "CATALOGUE": ("ui/cataloguepage", "ui/wikipage"),
    "CUSTOMISE": ("ui/customisecharacterpage",),
    "FRIGATE_RECRUIT": ("ui/frigaterecruitpage",),
    "SQUADRON_RECRUIT": ("ui/squadronrecruitpage", "ui/squadronpilotspage"),
    "FISHING": ("ui/fishingpage",),
    "FOSSIL_BUILDER": ("ui/fossilbuilderpage",),
    "BYTEBEAT": ("ui/bytebeat/bytebeatpage",),
    "MAINTENANCE": ("ui/maintenancepage",),
    "POWER_METER": ("ui/powermeterpage",),
}


def classify_ui_page(filename: str) -> str:
    """Classify any raw NMS NGui page filename into a canonical Orion UI category."""
    low = (filename or "").replace("\\", "/").lower()
    if not low:
        return "NONE"
    for cat, needles in UI_PAGE_CLASSIFIERS.items():
        if any(n in low for n in needles):
            return cat
    if "page" in low or "screen" in low:
        return "OTHER_UI"
    return "NONE"


@dataclass
class ReflectSnapshot:
    schema_version: str
    exe_size: int
    image_size: int
    timestamp_hex: str
    text_hash: str
    rvas: dict[str, int] = field(default_factory=dict)
    offsets: dict[str, int] = field(default_factory=dict)
    ui_categories: dict[str, list[str]] = field(default_factory=dict)
    hit_counts: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "exe_size": self.exe_size,
            "image_size": self.image_size,
            "timestamp_hex": self.timestamp_hex,
            "text_hash": self.text_hash,
            "rvas": {k: f"0x{v:X}" for k, v in self.rvas.items()},
            "offsets": {k: f"0x{v:X}" for k, v in self.offsets.items()},
            "ui_categories": self.ui_categories,
        }


class OrionReflect:
    """Offline dynamic AOB + instruction-operand reflection engine for NMS.exe."""

    AOB_SIGNATURES: dict[str, str] = {
        "IsOnPlanet": "8B 81 ? ? 00 00 83 F8 03 74 0B 83 C0 FC 83 F8 04 76 03 32 C0 C3 B0 01 C3",
        "AwardUnits": "48 89 5C 24 ? 57 48 83 EC ? 44 8B 81 ? ? ? ? 48 8B D9 66 0F 6F 05 ? ? ? ? 41 8B C0 F7 D0 48 C7 44 24 ? ? ? ? ? 3B D0 8B FA F3 0F 7F 44 24 ? 0F 42 C2 45 33 C9 44 03 C0 48 8D 54 24 ? 44 89 81 ? ? ? ? 48 8B 0D ? ? ? ? 48 81 C1 ? ? ? ? E8 ? ? ? ? 85 FF 7E ? 48 8B 0D",
        "AwardNanites": "48 89 5C 24 ? 57 48 83 EC ? 44 8B 81 ? ? ? ? 48 8B D9 66 0F 6F 05 ? ? ? ? 41 8B C0 F7 D0 48 C7 44 24 ? ? ? ? ? 3B D0 8B FA F3 0F 7F 44 24 ? 0F 42 C2 45 33 C9 44 03 C0 48 8D 54 24 ? 44 89 81 ? ? ? ? 48 8B 0D ? ? ? ? 48 81 C1 ? ? ? ? E8 ? ? ? ? 85 FF 7E ? 4C 8B 15",
        "IsBlockedFromShipPurchase": "48 89 5C 24 ? 48 89 74 24 ? 57 48 83 EC ? 8B 05 ? ? ? ? 48 8B F1 85 C0 74 ? 83 F8 ? 0F 85 ? ? ? ? 4C 8B 05",
        "SimpleInteract_DoAction": "48 8B C4 48 89 48 ? 55 41 56 48 8D A8 ? ? ? ? 48 81 EC ? ? ? ? 48 89 58 ? 4C 8B F1",
        "ShipOwnership_UpdateMeshRefresh": "48 89 5C 24 ? 48 89 74 24 ? 55 57 41 54 41 56 41 57 48 8D 6C 24 ? 48 81 EC ? ? ? ? 45 33 E4 48 8B F1 44 38 A1",
        "FrontendUpdateRender": "48 8B C4 48 89 58 ? 55 56 57 41 54 41 55 41 56 41 57 48 8D A8 ? ? ? ? 48 81 EC ? ? ? ? 44 0F 29 90",
        "NGuiLoadFromMetadata": "48 8B C4 53 48 81 EC ? ? ? ? 48 89 78 ? 4C 8B D2",
        "SaveToData": "48 8B C4 48 89 50 ? 48 89 48 ? 55 48 8D A8 ? ? ? ? 48 81 EC ? ? ? ? 48 89 58 ? 48 89 70 ? 48 8B F2",
    }

    def __init__(self, exe_path: Path = DEFAULT_NMS_EXE, cache_path: Path = CACHE_PATH) -> None:
        self.exe_path = Path(exe_path)
        self.cache_path = Path(cache_path)

    def _index_ui_categories(self) -> dict[str, list[str]]:
        cats: dict[str, list[str]] = {}
        if not RE_DB_PATH.exists():
            return cats
        conn = sqlite3.connect(str(RE_DB_PATH))
        try:
            rows = conn.execute(
                "SELECT filepath FROM pak_files WHERE UPPER(filepath) LIKE 'UI/%PAGE.MBIN' OR UPPER(filepath) LIKE 'UI/%SCREEN.MBIN' OR UPPER(filepath) LIKE 'UI/%SHOP%.MBIN' OR UPPER(filepath) LIKE 'UI/%BUYSELL%.MBIN'"
            ).fetchall()
        finally:
            conn.close()
        for (p,) in rows:
            cat = classify_ui_page(p)
            cats.setdefault(cat, []).append(p)
        for cat in cats:
            cats[cat].sort()
        return cats

    def reflect(self, save_cache: bool = True) -> ReflectSnapshot:
        """Analyze `NMS.exe`, derive all RVAs and offsets, and optionally persist cache."""
        pe = pefile.PE(str(self.exe_path), fast_load=True)
        text_sec = next(s for s in pe.sections if s.Name.startswith(b".text"))
        text = text_sec.get_data()
        text_rva = text_sec.VirtualAddress

        # Sampled 64-bit FNV-1a over .text (first 64KB + every 4096th byte, matching native C++ fast hash)
        sample = bytearray(text[:65536])
        sample.extend(text[65536::4096])
        text_hash = f"0x{fnv1a_64(bytes(sample)):016X}"

        snap = ReflectSnapshot(
            schema_version=SCHEMA_VERSION,
            exe_size=self.exe_path.stat().st_size,
            image_size=int(pe.OPTIONAL_HEADER.SizeOfImage),
            timestamp_hex=f"0x{pe.FILE_HEADER.TimeDateStamp:08X}",
            text_hash=text_hash,
        )

        for name, sig in self.AOB_SIGNATURES.items():
            hits = scan_aob(text, text_rva, sig)
            snap.hit_counts[name] = len(hits)
            if hits:
                snap.rvas[name] = hits[0]

        offsets, gapp_rva = derive_struct_offsets(text, text_rva, snap.rvas)
        snap.offsets.update(offsets)
        if gapp_rva:
            snap.rvas["gApplication"] = gapp_rva

        snap.ui_categories = self._index_ui_categories()

        if save_cache:
            self.cache_path.parent.mkdir(parents=True, exist_ok=True)
            self.cache_path.write_text(json.dumps(snap.to_dict(), indent=2), encoding="utf-8")
        return snap

    def validate(self, snap: ReflectSnapshot) -> tuple[ValidationResult, ValidationResult]:
        """Validate resolved signatures and derived offsets."""
        return validate_signatures(snap.rvas, snap.hit_counts), validate_offsets(snap.offsets)

    def load_cache(self) -> Optional[dict[str, Any]]:
        if not self.cache_path.exists():
            return None
        return json.loads(self.cache_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    reflector = OrionReflect()
    snapshot = reflector.reflect(save_cache=True)
    sig_res, off_res = reflector.validate(snapshot)
    print(f"[OrionReflect v{SCHEMA_VERSION}] NMS.exe {snapshot.timestamp_hex} (image=0x{snapshot.image_size:X}, text_hash={snapshot.text_hash})")
    print(f"  RVAs ({len(snapshot.rvas)}): signatures_valid={sig_res.valid} warnings={sig_res.warnings}")
    print(f"  Offsets ({len(snapshot.offsets)}): offsets_valid={off_res.valid} warnings={off_res.warnings}")
    print(f"  UI categories indexed: {len(snapshot.ui_categories)}")
    if not sig_res.valid or not off_res.valid:
        raise SystemExit(1)

