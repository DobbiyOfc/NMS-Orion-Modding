"""80% Programmatic Batch Discovery Pipeline (`orion_reflect.scanners.batch_discover`).

Combines PE RTTI (`rtti_analyzer`), `iced-x86` register-liveness signature inference,
`.pdata` function bounds, and `GlobalsScanner` to emit a structured, factual
`raw_candidates.json` grouped by game domain — ready for 20% AI curation into
ergonomic `*.symbols.json` packs.

Usage:
  python -m orion_reflect.scanners.batch_discover
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Optional

from iced_x86 import Code, Decoder, Mnemonic, OpKind, Register

from toolchain.ui_tokens.config import ORION_ROOT, RE_DB_PATH, TELEMETRY_DIR, detect_nms_game_dir, get_nms_exe_path
from toolchain.reflect.analyzer.binary_analyzer import BinaryAnalyzer
from toolchain.reflect.analyzer.rtti_analyzer import resolve_rtti_vtable
from toolchain.reflect.scanners.aob_scanner import scan_aob
from toolchain.reflect.scanners.globals_scanner import DEFAULT_GLOBALS_CLASSES, DEFAULT_GLOBAL_FIELDS, GlobalsScanner

RAW_CANDIDATES_PATH = ORION_ROOT / "toolchain" / "reflect" / "cache" / "raw_candidates.json"
AUTO_GLOBALS_PACK_PATH = ORION_ROOT / "toolchain" / "reflect" / "symbols" / "auto_globals.symbols.json"
GLOBALS_CACHE_PATH = ORION_ROOT / "toolchain" / "reflect" / "cache" / "orion_globals_cache.json"

# Domain routing rules: (regex_pattern, domain_name)
DOMAIN_CLASS_RULES: tuple[tuple[str, str], ...] = (
    (r"^c?GcPlayer(State|Environment|Controller|Character|Stats|Spawn)?$", "player"),
    (r"Inventory|Container|ItemStore|Tech|Product|Substance", "inventory"),
    (r"Spaceship|ShipOwnership|PlayerShip|BuildableShip", "ship"),
    (r"Vehicle|Exocraft|Mech", "vehicle"),
    (r"Fishing|Bait|Fish", "fishing"),
    (r"Wanted|Sentinel|Weapon|Combat|Damage|Projectile|Pirate|Hazard", "combat"),
    (r"Fleet|Freighter|Frigate", "freighter"),
    (r"Settlement", "settlement"),
    (r"Multitool|Laser|TerrainEditor|Scanner", "multitool"),
    (r"Building|BaseBuilding|BasePower|Snap|Placement", "building"),
    (r"Creature|Entity|Npc|Spawn|Pet|Companion|Fiend|Robot", "entities"),
    (r"Mission|Quest|Milestone|Expedition|Season", "missions"),
    (r"Economy|Trade|Shop|Market|Price|Vendor", "economy"),
    (r"Frontend|NGui|UI|Menu|Hud|Dialog|Popup", "ui"),
    (r"Universe|Galaxy|SolarSystem|Planet|Portal|Terrain|Biome|Weather|Atmosphere|Sky|Water", "universe"),
    (r"Audio|Sound|Wwise|Music", "audio"),
    (r"Multiplayer|Network|Lobby|RichPresence", "multiplayer"),
    (r"Graphics|Camera|Effect|Shader|Render|Light", "rendering"),
)

# Seed RTTI class names per domain for fast targeted batch discovery
SEED_DOMAIN_CLASSES: dict[str, tuple[str, ...]] = {
    "player": ("cGcPlayerState", "cGcPlayerEnvironment", "cGcPlayer"),
    "inventory": ("cGcInventoryStore", "cGcInventoryContainer"),
    "ship": ("cGcPlayerShipOwnership", "cGcSpaceshipComponent"),
    "combat": ("cGcPlayerWanted", "cGcSentinelManager"),
    "freighter": ("cGcFleetManager", "cGcPlayerFreighterOwnership"),
    "settlement": ("cGcSettlementState",),
    "multitool": ("cGcPlayerWeapon",),
    "building": ("cGcBaseBuildingManager",),
    "entities": ("cGcCreatureManager",),
    "missions": ("cGcMissionManager",),
    "economy": ("cGcTradingManager",),
}

_INT_PARAM_REGS: dict[Register, int] = {
    Register.RCX: 0, Register.ECX: 0, Register.CX: 0, Register.CL: 0,
    Register.RDX: 1, Register.EDX: 1, Register.DX: 1, Register.DL: 1,
    Register.R8: 2, Register.R8D: 2, Register.R8W: 2, Register.R8L: 2,
    Register.R9: 3, Register.R9D: 3, Register.R9W: 3, Register.R9L: 3,
}
_FLT_PARAM_REGS: dict[Register, int] = {
    Register.XMM0: 0,
    Register.XMM1: 1,
    Register.XMM2: 2,
    Register.XMM3: 3,
}


def route_class_to_domain(class_name: str) -> str:
    for pattern, domain in DOMAIN_CLASS_RULES:
        if re.search(pattern, class_name, re.IGNORECASE):
            return domain
    return "misc"


def infer_x64_signature(code_bytes: bytes, rva: int) -> dict[str, Any]:
    """Infer x64 ABI argument slots, return kind, and function role via `iced-x86`."""
    if not code_bytes:
        return {"args": [], "return_type": "void", "kind": "unknown", "instr_count": 0}

    dec = Decoder(64, code_bytes[:256], ip=rva)
    written_int: set[int] = set()
    written_flt: set[int] = set()
    used_int: set[int] = set()
    used_flt: set[int] = set()
    reads_mem = False
    writes_mem = False
    writes_rax = False
    writes_xmm0 = False
    instr_count = 0

    for ins in dec:
        instr_count += 1
        mnem = ins.mnemonic
        op_count = ins.op_count

        # Check reads (operands 1..N, or operand 0 for cmp/test/push)
        for op_idx in range(op_count):
            kind = ins.op_kind(op_idx)
            is_read = op_idx > 0 or mnem in (Mnemonic.CMP, Mnemonic.TEST, Mnemonic.PUSH, Mnemonic.CALL, Mnemonic.JMP)
            if kind == OpKind.REGISTER and is_read:
                reg = ins.op_register(op_idx)
                if reg in _INT_PARAM_REGS:
                    slot = _INT_PARAM_REGS[reg]
                    if slot not in written_int:
                        used_int.add(slot)
                elif reg in _FLT_PARAM_REGS:
                    slot = _FLT_PARAM_REGS[reg]
                    if slot not in written_flt:
                        used_flt.add(slot)
            elif kind == OpKind.MEMORY:
                base_reg = ins.memory_base
                if base_reg in _INT_PARAM_REGS:
                    slot = _INT_PARAM_REGS[base_reg]
                    if slot not in written_int:
                        used_int.add(slot)
                if op_idx == 0 and mnem not in (Mnemonic.CMP, Mnemonic.TEST):
                    writes_mem = True
                else:
                    reads_mem = True

        # Track writes to op 0 (excluding cmp/test)
        if op_count >= 1 and ins.op_kind(0) == OpKind.REGISTER and mnem not in (Mnemonic.CMP, Mnemonic.TEST, Mnemonic.PUSH):
            wreg = ins.op_register(0)
            if wreg in _INT_PARAM_REGS:
                written_int.add(_INT_PARAM_REGS[wreg])
            if wreg in _FLT_PARAM_REGS:
                written_flt.add(_FLT_PARAM_REGS[wreg])
            if wreg in (Register.RAX, Register.EAX, Register.AL):
                writes_rax = True
            if wreg == Register.XMM0:
                writes_xmm0 = True

        if mnem in (Mnemonic.RET, Mnemonic.RETF):
            break

    max_slot = max(used_int | used_flt, default=-1)
    args: list[str] = []
    for idx in range(max_slot + 1):
        if idx in used_flt and idx not in used_int:
            args.append("f32")
        elif idx == 0:
            args.append("ptr")
        else:
            args.append("i64")

    ret_type = "f32" if writes_xmm0 else ("i64" if writes_rax else "void")
    if instr_count <= 6 and reads_mem and not writes_mem and ret_type != "void":
        role = "getter"
    elif instr_count <= 10 and writes_mem and not reads_mem:
        role = "setter"
    else:
        role = "action"

    return {
        "args": args,
        "return_type": ret_type,
        "kind": role,
        "instr_count": instr_count,
    }


def _auto_aob(ba: BinaryAnalyzer, rva: int, max_bytes: int = 24) -> str:
    """Generate a simple wildcarded AOB from the function prologue and verify 1-hit uniqueness."""
    off = rva - ba.text_rva
    if off < 0 or off + 16 > len(ba.text):
        return ""
    raw = ba.text[off : off + max_bytes]
    dec = Decoder(64, raw, ip=rva)
    tokens: list[str] = []
    pos = 0
    for ins in dec:
        ilen = ins.len
        chunk = raw[pos : pos + ilen]
        if not chunk:
            break
        # Wildcard RIP-relative or immediate 32-bit displacements
        has_disp = ins.memory_displ_size >= 4 or any(
            ins.op_kind(i) in (OpKind.NEAR_BRANCH32, OpKind.IMMEDIATE32, OpKind.IMMEDIATE32TO64)
            for i in range(ins.op_count)
        )
        if has_disp and ilen >= 5:
            for b in chunk[:-4]:
                tokens.append(f"{b:02X}")
            tokens.extend(["?", "?", "?", "?"])
        else:
            for b in chunk:
                tokens.append(f"{b:02X}")
        pos += ilen
        if len(tokens) >= 16:
            break
    pat = " ".join(tokens)
    if not pat or pat.startswith("?"):
        return ""
    hits = scan_aob(ba.text, ba.text_rva, pat)
    return pat if len(hits) == 1 else ""


def discover_all_rtti_classes(ba: BinaryAnalyzer) -> list[str]:
    """Extract all `cGc*` MSVC RTTI class names from `.rdata`/`.data`."""
    found: set[str] = set()
    for sec in ba.pe.sections:
        sname = sec.Name.rstrip(b"\x00")
        if sname not in (b".rdata", b".data"):
            continue
        blob = sec.get_data()
        for m in re.finditer(rb"\.\?AV(cGc[A-Za-z0-9_]+)@@", blob):
            found.add(m.group(1).decode("ascii"))
    return sorted(found)


def extract_globals_field_lists() -> dict[str, list[str]]:
    """Extract top-level scalar field names from `*Globals.GLOBAL.MBIN` via OrionMBIN + SchemaRegistry."""
    fields_by_alias: dict[str, list[str]] = {k: list(v) for k, v in DEFAULT_GLOBAL_FIELDS.items()}
    try:
        from toolchain.mbin import SchemaRegistry, read_mbin_bytes
        from toolchain.mbin.types import MetaType
        reg = SchemaRegistry.load_or_extract()
    except Exception:
        return fields_by_alias

    scalar_types = {
        MetaType.BOOL,
        MetaType.BYTE,
        MetaType.UINT8,
        MetaType.INT8,
        MetaType.INT16,
        MetaType.UINT16,
        MetaType.INT32,
        MetaType.UINT32,
        MetaType.INT64,
        MetaType.UINT64,
        MetaType.FLOAT,
        MetaType.DOUBLE,
        MetaType.ENUM,
        MetaType.FLAGS,
    }
    for cls_name, schema in reg.by_name.items():
        norm_cls = cls_name[1:] if cls_name.startswith("cGc") else cls_name
        if not norm_cls.startswith("Gc") or not norm_cls.endswith("Globals"):
            continue
        alias = norm_cls[2:-7].lower()
        flist = fields_by_alias.setdefault(alias, [])
        for m in schema.members:
            if m.mtype in scalar_types and m.name not in flist:
                flist.append(m.name)

    nms_dir = detect_nms_game_dir()
    if RE_DB_PATH.exists() and nms_dir:
        pcbanks = nms_dir / "GAMEDATA" / "PCBANKS"
        if pcbanks.exists():
            try:
                from toolchain.orion_pak import OrionPak

                db = sqlite3.connect(str(RE_DB_PATH))
                rows = db.execute(
                    "SELECT filepath, pak_name FROM pak_files WHERE lower(filepath) LIKE ? ORDER BY filepath",
                    ("%globals.global.mbin%",),
                ).fetchall()
                db.close()

                by_pak: dict[str, list[str]] = {}
                for fp, pak in rows:
                    by_pak.setdefault(pak, []).append(fp)

                for pak_name, fps in by_pak.items():
                    pak_path = pcbanks / pak_name
                    if not pak_path.exists():
                        continue
                    with OrionPak(pak_path) as pak:
                        for fp in fps:
                            try:
                                raw = pak.read_bytes(fp)
                                doc = read_mbin_bytes(raw, reg)
                                cls_name = doc.template_name
                                norm_cls = cls_name[1:] if cls_name.startswith("cGc") else cls_name
                                if not norm_cls.endswith("Globals"):
                                    continue
                                alias = norm_cls[2:-7].lower()
                                flist = fields_by_alias.setdefault(alias, [])
                                for k, v in doc.data.items():
                                    if not isinstance(v, (dict, list)) and k not in flist:
                                        flist.append(k)
                            except Exception:
                                continue
            except Exception:
                pass
    return fields_by_alias


def run_batch_discover(
    exe_path: Optional[Path] = None,
    *,
    out_path: Path = RAW_CANDIDATES_PATH,
    max_slots_per_class: int = 16,
    scan_globals: bool = True,
    with_aob: bool = False,
    all_rtti: bool = True,
) -> dict[str, Any]:
    """Run the 80% programmatic discovery pipeline on NMS.exe and write `raw_candidates.json`."""
    target_exe = Path(exe_path) if exe_path else get_nms_exe_path()
    ba = BinaryAnalyzer(target_exe)

    domains: dict[str, dict[str, Any]] = {}
    if all_rtti:
        class_pairs = [(route_class_to_domain(c), c) for c in discover_all_rtti_classes(ba)]
    else:
        class_pairs = [(dom, c) for dom, clist in SEED_DOMAIN_CLASSES.items() for c in clist]

    for dom, cls_name in class_pairs:
        vt = resolve_rtti_vtable(ba, cls_name, max_slots=max_slots_per_class)
        if vt is None or not vt.slots:
            continue
        dom_entry = domains.setdefault(dom, {"classes": {}, "functions": []})
        dom_entry["classes"][cls_name] = {
            "vtable_rva": f"0x{vt.vtable_rva:X}",
            "slot_count": len(vt.slots),
            "base_classes": list(vt.base_classes),
        }
        for slot_idx, fn_rva in enumerate(vt.slots):
            off = fn_rva - ba.text_rva
            code = ba.text[off : off + 256] if 0 <= off < len(ba.text) else b""
            sig = infer_x64_signature(code, fn_rva)
            aob = _auto_aob(ba, fn_rva) if with_aob else ""
            dom_entry["functions"].append({
                "name": f"{cls_name}_slot_{slot_idx}",
                "class_name": cls_name,
                "vtable_slot": slot_idx,
                "rva": f"0x{fn_rva:X}",
                "aob": aob,
                "unique_aob": bool(aob),
                **sig,
            })

    globals_out: dict[str, Any] = {}
    if scan_globals:
        field_lists = extract_globals_field_lists()
        gscanner = GlobalsScanner(target_exe)
        scanned = gscanner.scan_bulk(field_lists)
        globals_out = {k: v.to_dict() for k, v in scanned.items()}

        # Persist full globals cache + auto_globals.symbols.json + .pyi stubs
        GLOBALS_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        GLOBALS_CACHE_PATH.write_text(
            json.dumps({"exe_path": str(target_exe), "globals": globals_out}, indent=2),
            encoding="utf-8",
        )
        auto_pack = {
            "pack_id": "orion_auto_globals",
            "pack_version": "1.0.0",
            "description": "Auto-generated Live Globals Symbol Pack from NMS.exe + OrionMBIN",
            "globals": {
                alias: {
                    "class_name": spec["class_name"],
                    "fields": sorted(spec["fields"].keys()),
                }
                for alias, spec in sorted(globals_out.items())
            },
        }
        AUTO_GLOBALS_PACK_PATH.parent.mkdir(parents=True, exist_ok=True)
        AUTO_GLOBALS_PACK_PATH.write_text(json.dumps(auto_pack, indent=2), encoding="utf-8")

    fp = ba.fingerprint()
    payload: dict[str, Any] = {
        "schema_version": "1.0.0",
        "exe_path": str(target_exe),
        "pe_timestamp": fp.pe_timestamp,
        "text_hash": fp.text_hash,
        "domains": domains,
        "globals": globals_out,
    }
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Orion 80% Programmatic Batch Discovery")
    parser.add_argument("--with-aob", action="store_true", help="Generate 1-hit unique AOBs (slower)")
    args = parser.parse_args()
    res = run_batch_discover(with_aob=args.with_aob)
    total_cls = sum(len(d["classes"]) for d in res["domains"].values())
    total_fns = sum(len(d["functions"]) for d in res["domains"].values())
    total_gflds = sum(len(g["fields"]) for g in res["globals"].values())
    print(
        f"[BatchDiscover] Build {res['pe_timestamp']} | Domains: {len(res['domains'])} | "
        f"RTTI classes: {total_cls} | VTable methods: {total_fns} | "
        f"Globals: {len(res['globals'])} ({total_gflds} fields)"
    )
    print(f"  Saved: {RAW_CANDIDATES_PATH}")
    print(f"  Saved: {AUTO_GLOBALS_PACK_PATH}")


