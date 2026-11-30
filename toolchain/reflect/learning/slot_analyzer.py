"""Automated VTable Slot Analyzer, Inheritance Propagator & Confidence Engine (All 4 Techniques).

Executes all 4 offline slot resolution techniques over `raw_candidates.json`:
  1. MSVC RTTI Inheritance Propagation (`base_classes` -> derived class slots).
  2. RVA Deduplication (analyzes each unique `fn_rva` once + tail-call thunk following).
  3. Virtual Call-Site Context (`call [reg + slot*8]` inside 1,298 XRef anchor functions).
  4. Globals Singleton & Known Offset Cross-Referencing + Leaf Function Classification
     (`NoOpStub`, `ReturnTrue`, `ReturnConst`, `GetMemberPtr`, `Getter`, `Setter`,
      `Destructor`, `GetTypeName`, `UpdateLoop`, `UsesGlobals_*`, 2nd-level callees).

Usage:
  python -m orion_reflect.learning.slot_analyzer
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Optional

from iced_x86 import Decoder, Mnemonic, OpKind, Register

from toolchain.ui_tokens.config import ORION_ROOT, get_nms_exe_path
from toolchain.reflect.analyzer.binary_analyzer import BinaryAnalyzer
from toolchain.reflect.discover import OrionDiscover

RAW_CANDIDATES_PATH = ORION_ROOT / "toolchain" / "reflect" / "cache" / "raw_candidates.json"
NAMED_CANDIDATES_PATH = ORION_ROOT / "toolchain" / "reflect" / "cache" / "named_candidates.json"
REFLECT_CACHE_PATH = ORION_ROOT / "toolchain" / "reflect" / "cache" / "orion_reflect_cache.json"
GLOBALS_CACHE_PATH = ORION_ROOT / "toolchain" / "reflect" / "cache" / "orion_globals_cache.json"
XREF_FUNCTIONS_PATH = ORION_ROOT / "toolchain" / "reflect" / "cache" / "xref_functions.json"

_KNOWN_OFFSETS: dict[int, str] = {
    0x894: "Shield",
    0x898: "Health",
    0x89C: "Units",
    0x8A0: "Nanites",
    0x8A4: "Quicksilver",
}


def _extract_ascii_at(pe: Any, rva: int, max_len: int = 64) -> str:
    try:
        off = pe.get_offset_from_rva(rva)
        blob = pe.__data__[off : off + max_len]
        end = blob.find(b"\x00")
        if end < 3:
            return ""
        raw = blob[:end]
        if all(0x20 <= b < 0x7F for b in raw):
            return raw.decode("ascii")
    except Exception:
        pass
    return ""


def _sanitize_name(raw: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", raw).strip("_")
    cleaned = re.sub(r"_+", "_", cleaned)
    return cleaned[:48] if cleaned else ""


def collect_vcall_contexts(ba: BinaryAnalyzer, xref_path: Path = XREF_FUNCTIONS_PATH) -> dict[int, list[str]]:
    """Technique 3: Scan XRef anchor functions for `call qword ptr [reg + slot*8]` virtual dispatches."""
    slot_callers: dict[int, list[str]] = {}
    if not xref_path.exists():
        return slot_callers
    try:
        xdata = json.loads(xref_path.read_text(encoding="utf-8"))
    except Exception:
        return slot_callers

    for dom, flist in xdata.get("domains", {}).items():
        for fn in flist:
            rva = int(fn["rva"], 16)
            sz = min(int(fn.get("func_size", 0)) or 256, 1024)
            off = rva - ba.text_rva
            if off < 0 or off + 8 > len(ba.text):
                continue
            dec = Decoder(64, ba.text[off : off + sz], ip=ba.image_base + rva)
            for ins in dec:
                if ins.mnemonic == Mnemonic.CALL and ins.op0_kind == OpKind.MEMORY:
                    if ins.memory_base != Register.RIP and ins.memory_index == Register.NONE:
                        disp = int(ins.memory_displacement)
                        if 0 <= disp <= 0x78 and (disp % 8) == 0:
                            vslot = disp // 8
                            lbl = f"{dom}:{(fn.get('anchors') or [fn['name']])[0]}"
                            lst = slot_callers.setdefault(vslot, [])
                            if lbl not in lst and len(lst) < 6:
                                lst.append(lbl)
    return slot_callers


def analyze_slot_clues(
    ba: BinaryAnalyzer,
    discover: OrionDiscover,
    class_name: str,
    slot_idx: int,
    fn_rva: int,
    args: list[str],
    ret_type: str,
    known_rvas: dict[int, str],
    globals_rvas: Optional[dict[int, str]] = None,
) -> dict[str, Any]:
    """Extract factual clues and score `naming_confidence` for a single VTable slot."""
    fb = discover.function_at(fn_rva)
    func_size = fb.size if fb else 0
    read_len = min(func_size, 512) if func_size > 0 else 128

    off = fn_rva - ba.text_rva
    code = ba.text[off : off + read_len] if 0 <= off < len(ba.text) else b""
    if not code:
        return {
            "suggested_name": f"slot_{slot_idx}",
            "role": "unknown",
            "naming_confidence": 0,
            "tier": "UNKNOWN",
            "reasons": [],
            "strings": [],
            "offsets": [],
            "callees": [],
            "globals_used": [],
            "func_size": 0,
        }

    dec = Decoder(64, code, ip=ba.image_base + fn_rva)
    insns = []
    for ins in dec:
        if ins.mnemonic == Mnemonic.INT3 and insns:
            break
        insns.append(ins)
        if func_size == 0 and ins.mnemonic == Mnemonic.RET:
            break

    # Follow unconditional tail-call JMP thunk (`jmp target`) once if function is a 1-instruction thunk
    if len(insns) == 1 and insns[0].mnemonic == Mnemonic.JMP and insns[0].op0_kind == OpKind.NEAR_BRANCH64:
        tgt = int(insns[0].near_branch64) - ba.image_base
        toff = tgt - ba.text_rva
        if 0 <= toff < len(ba.text) - 32:
            tfb = discover.function_at(tgt)
            tlen = min(tfb.size, 512) if tfb else 128
            insns = []
            for ins in Decoder(64, ba.text[toff : toff + tlen], ip=ba.image_base + tgt):
                if ins.mnemonic == Mnemonic.INT3 and insns:
                    break
                insns.append(ins)
                if not tfb and ins.mnemonic == Mnemonic.RET:
                    break

    strings: list[str] = []
    offsets: list[int] = []
    callees: list[str] = []
    callee_rvas: list[int] = []
    globals_used: list[str] = []
    has_ret_zero = False
    calls_count = 0
    gmap = globals_rvas or {}

    for idx, ins in enumerate(insns):
        mnem = ins.mnemonic
        if mnem == Mnemonic.CALL:
            calls_count += 1
            if ins.op0_kind == OpKind.NEAR_BRANCH64:
                tgt_rva = int(ins.near_branch64) - ba.image_base
                callee_rvas.append(tgt_rva)
                if tgt_rva in known_rvas:
                    callees.append(known_rvas[tgt_rva])
        elif ins.ip_rel_memory_address:
            mrva = int(ins.ip_rel_memory_address) - ba.image_base
            if mrva in gmap and gmap[mrva] not in globals_used:
                globals_used.append(gmap[mrva])
            elif mrva in known_rvas and known_rvas[mrva] not in globals_used:
                globals_used.append(known_rvas[mrva])
            if mnem == Mnemonic.LEA:
                sval = _extract_ascii_at(ba.pe, mrva)
                if sval and sval not in strings:
                    strings.append(sval)
        elif mnem in (Mnemonic.XOR, Mnemonic.SUB) and ins.op_count == 2:
            if ins.op0_kind == OpKind.REGISTER and ins.op1_kind == OpKind.REGISTER:
                if ins.op0_register == ins.op1_register and ins.op0_register in (Register.RAX, Register.EAX, Register.AL):
                    if idx + 1 < len(insns) and insns[idx + 1].mnemonic == Mnemonic.RET:
                        has_ret_zero = True

        for op_i in range(ins.op_count):
            if ins.op_kind(op_i) == OpKind.MEMORY and ins.memory_base == Register.RCX:
                disp = int(ins.memory_displacement)
                if 0 < disp < 0x10000 and disp not in offsets:
                    offsets.append(disp)

    score = 0
    role = "action"
    suggested = f"slot_{slot_idx}"
    reasons: list[str] = []

    if len(insns) <= 2 and insns[-1].mnemonic == Mnemonic.RET and (len(insns) == 1 or has_ret_zero):
        role = "NoOpStub"
        suggested = f"NoOpStub_slot_{slot_idx}"
        score = 92
        reasons.append("trivial_ret_or_zero_stub")
    elif (
        len(insns) == 2
        and insns[0].mnemonic == Mnemonic.MOV
        and insns[1].mnemonic == Mnemonic.RET
        and insns[0].op0_kind == OpKind.REGISTER
        and insns[0].op0_register in (Register.AL, Register.EAX, Register.RAX)
        and insns[0].op1_kind in (OpKind.IMMEDIATE8, OpKind.IMMEDIATE32, OpKind.IMMEDIATE32TO64)
    ):
        imm = int(insns[0].immediate(1))
        role = "ConstGetter"
        suggested = "ReturnTrue" if imm == 1 else f"ReturnConst_0x{imm:X}"
        score = 90 if imm == 1 else 86
        reasons.append(f"leaf_return_const:0x{imm:X}")
    elif (
        len(insns) <= 3
        and insns[-1].mnemonic == Mnemonic.RET
        and insns[0].mnemonic == Mnemonic.LEA
        and insns[0].op0_register in (Register.RAX, Register.EAX)
        and len(offsets) == 1
    ):
        role = "MemberPtrGetter"
        suggested = f"GetMemberPtr_0x{offsets[0]:X}"
        score = 84
        reasons.append(f"leaf_member_ptr:0x{offsets[0]:X}")
    elif slot_idx == 0 and func_size in range(16, 140) and calls_count >= 1 and args in (["ptr"], ["ptr", "i64"]):
        role = "Destructor"
        suggested = f"Destroy_{class_name}"
        score = 85
        reasons.append("slot0_scalar_deleting_destructor_shape")
    elif len(insns) <= 5 and strings and ret_type == "i64":
        role = "GetClassName"
        suggested = "GetTypeName"
        score = 95
        reasons.append(f"returns_literal_string:{strings[0]}")
    elif args == ["ptr", "f32"] and calls_count >= 1:
        role = "UpdateLoop"
        suggested = f"Update_{class_name}"
        score = 78
        reasons.append("thiscall_float_dt_update_signature")
    elif len(insns) <= 5 and len(offsets) == 1 and calls_count == 0 and ret_type != "void":
        off_val = offsets[0]
        known_lbl = _KNOWN_OFFSETS.get(off_val)
        role = "Getter"
        if known_lbl:
            suggested = f"Get{known_lbl}"
            score = 90
            reasons.append(f"known_offset:0x{off_val:X}")
        else:
            suggested = f"GetField_0x{off_val:X}"
            score = 78
            reasons.append(f"direct_getter_0x{off_val:X}")
    elif len(insns) <= 4 and len(offsets) == 1 and calls_count == 0 and ret_type == "void":
        role = "Setter"
        suggested = f"SetField_0x{offsets[0]:X}"
        score = 76
        reasons.append(f"direct_setter_0x{offsets[0]:X}")
    elif strings:
        clean_s = _sanitize_name(strings[0].split("/")[-1].split(".")[0])
        if clean_s:
            suggested = f"On_{clean_s}"
            score = 74
            reasons.append(f"references_string:{strings[0][:40]}")

    if globals_used:
        score = min(100, max(score, 58) + 20)
        reasons.append(f"uses_globals:{','.join(globals_used[:2])}")
        if suggested.startswith("slot_"):
            suggested = f"Uses_{_sanitize_name(globals_used[0])}"

    if callees:
        score = min(100, max(score, 60) + 20)
        reasons.append(f"calls_known:{','.join(callees[:3])}")
        if suggested.startswith("slot_"):
            suggested = f"Call_{callees[0]}"
    elif not strings and callee_rvas:
        for crva in callee_rvas[:3]:
            coff = crva - ba.text_rva
            if 0 <= coff < len(ba.text) - 64:
                cdec = Decoder(64, ba.text[coff : coff + 96], ip=ba.image_base + crva)
                for cins in cdec:
                    if cins.mnemonic == Mnemonic.LEA and cins.ip_rel_memory_address:
                        srva2 = int(cins.ip_rel_memory_address) - ba.image_base
                        sval2 = _extract_ascii_at(ba.pe, srva2)
                        if sval2:
                            strings.append(f"via_callee:{sval2}")
                            clean2 = _sanitize_name(sval2.split("/")[-1].split(".")[0])
                            if clean2 and suggested.startswith("slot_"):
                                suggested = f"Sub_{clean2}"
                                score = max(score, 68)
                                reasons.append(f"2nd_level_callee_string:{sval2[:32]}")
                            break
            if strings:
                break

    tier = "VERIFIED_NAME" if score >= 90 else ("PROBABLE" if score >= 65 else "UNKNOWN")
    return {
        "suggested_name": suggested,
        "role": role,
        "naming_confidence": score,
        "tier": tier,
        "reasons": reasons,
        "strings": strings[:8],
        "offsets": [f"0x{o:X}" for o in offsets[:8]],
        "callees": callees[:5],
        "globals_used": globals_used[:4],
        "func_size": func_size,
    }


def run_slot_analyzer(
    exe_path: Optional[Path] = None,
    *,
    raw_path: Path = RAW_CANDIDATES_PATH,
    out_path: Path = NAMED_CANDIDATES_PATH,
) -> dict[str, Any]:
    """Run all 4 slot resolution techniques and emit `named_candidates.json`."""
    raw = json.loads(Path(raw_path).read_text(encoding="utf-8"))
    target_exe = Path(exe_path) if exe_path else get_nms_exe_path()
    ba = BinaryAnalyzer(target_exe)
    discover = OrionDiscover(target_exe)

    known_rvas: dict[int, str] = {}
    if REFLECT_CACHE_PATH.exists():
        rc = json.loads(REFLECT_CACHE_PATH.read_text(encoding="utf-8"))
        for k, v in rc.get("rvas", {}).items():
            known_rvas[int(v, 16)] = k

    globals_rvas: dict[int, str] = {}
    if GLOBALS_CACHE_PATH.exists():
        gc = json.loads(GLOBALS_CACHE_PATH.read_text(encoding="utf-8")).get("globals", {})
        for alias, gspec in gc.items():
            rva_hex = gspec.get("rva", "0x0")
            rva_val = int(rva_hex, 16)
            if rva_val > 0:
                globals_rvas[rva_val] = gspec.get("class_name", alias)

    # Technique 3: Virtual call-site contexts from XRef anchor functions
    vcall_contexts = collect_vcall_contexts(ba)

    # Technique 2: RVA deduplication cache
    rva_cache: dict[int, dict[str, Any]] = {}
    class_bases: dict[str, list[str]] = {}
    entries_by_class: dict[str, dict[int, dict[str, Any]]] = {}
    out_domains: dict[str, list[dict[str, Any]]] = {}

    for dom, dpayload in raw.get("domains", {}).items():
        for cname, cmeta in dpayload.get("classes", {}).items():
            class_bases[cname] = list(cmeta.get("base_classes", []))

        dom_list: list[dict[str, Any]] = []
        for fn in dpayload.get("functions", []):
            fn_rva = int(fn["rva"], 16)
            vslot = int(fn["vtable_slot"])
            cname = fn["class_name"]
            if fn_rva in rva_cache:
                clues = dict(rva_cache[fn_rva])
                if clues["suggested_name"].startswith("slot_"):
                    clues["suggested_name"] = f"slot_{vslot}"
                elif clues["suggested_name"].startswith("NoOpStub_slot_"):
                    clues["suggested_name"] = f"NoOpStub_slot_{vslot}"
            else:
                clues = analyze_slot_clues(
                    ba, discover, cname, vslot, fn_rva,
                    list(fn.get("args", [])), str(fn.get("return_type", "void")),
                    known_rvas, globals_rvas=globals_rvas,
                )
                rva_cache[fn_rva] = dict(clues)

            entry = {
                "class_name": cname,
                "vtable_slot": vslot,
                "rva": fn["rva"],
                "args": fn.get("args", []),
                "return_type": fn.get("return_type", "void"),
                **clues,
            }
            dom_list.append(entry)
            entries_by_class.setdefault(cname, {})[vslot] = entry
        out_domains[dom] = dom_list

    # Technique 1: Inheritance Propagation across base_classes -> derived classes
    for cname, bases in class_bases.items():
        c_slots = entries_by_class.get(cname, {})
        for vslot, entry in c_slots.items():
            if entry["tier"] != "UNKNOWN":
                continue
            for bname in bases:
                if bname == cname:
                    continue
                b_entry = entries_by_class.get(bname, {}).get(vslot)
                if b_entry and b_entry["tier"] in ("VERIFIED_NAME", "PROBABLE"):
                    entry["suggested_name"] = b_entry["suggested_name"]
                    entry["role"] = b_entry["role"]
                    entry["naming_confidence"] = max(72, int(b_entry["naming_confidence"]) - 5)
                    entry["tier"] = "PROBABLE"
                    entry["reasons"] = list(entry.get("reasons", [])) + [f"inherited_from:{bname}"]
                    break

    # Technique 3 fallback: attach virtual call-site context to remaining UNKNOWN slots
    for dom_list in out_domains.values():
        for entry in dom_list:
            if entry["tier"] == "UNKNOWN":
                ctxs = vcall_contexts.get(int(entry["vtable_slot"]), [])
                if ctxs:
                    entry["vcall_contexts"] = ctxs[:4]
                    entry["reasons"] = list(entry.get("reasons", [])) + [f"vcall_slot_used_by:{ctxs[0]}"]
                    entry["naming_confidence"] = max(int(entry["naming_confidence"]), 65)
                    entry["tier"] = "PROBABLE"
                    if entry["suggested_name"].startswith("slot_"):
                        entry["suggested_name"] = f"VCall_{_sanitize_name(ctxs[0].split(':')[-1])}_slot_{entry['vtable_slot']}"

    stats = {"total": 0, "unique_rvas": len(rva_cache), "VERIFIED_NAME": 0, "PROBABLE": 0, "UNKNOWN": 0}
    for dom_list in out_domains.values():
        for entry in dom_list:
            stats["total"] += 1
            stats[entry["tier"]] = stats.get(entry["tier"], 0) + 1

    payload = {
        "schema_version": "2.0.0",
        "pe_timestamp": raw.get("pe_timestamp", ""),
        "stats": stats,
        "domains": out_domains,
    }
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return payload


if __name__ == "__main__":
    res = run_slot_analyzer()
    st = res["stats"]
    print(
        f"[SlotAnalyzer v2] Total: {st['total']} (unique RVAs: {st['unique_rvas']}) | "
        f"VERIFIED_NAME: {st['VERIFIED_NAME']} | PROBABLE: {st['PROBABLE']} | UNKNOWN: {st['UNKNOWN']}"
    )
    print(f"  Saved: {NAMED_CANDIDATES_PATH}")


