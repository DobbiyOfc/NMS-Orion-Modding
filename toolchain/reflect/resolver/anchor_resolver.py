"""Immutable Anchor Resolver — String XRef, RTTI, and Semantic Instruction Finders (v5.0).

Recovers core NMS.exe functions across multi-year compiler/engine changes when raw byte AOBs break,
using anchors that survive 4+ years of updates:
  - String XRef anchors (`MONEY_EVER`, `NANITES_EVER`, `cGcPlayerState::SaveToData`, `Positon X`, `LEAVE_PLANET`)
  - Semantic instruction patterns (`iced-x86` decoded leaf/saturating-add/flag checks)
  - RTTI class descriptor verification
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Optional

from toolchain.reflect.analyzer.binary_analyzer import BinaryAnalyzer
from toolchain.reflect.learning.semantic_fingerprint import extract_semantic_fingerprint, fingerprint_similarity
from toolchain.reflect.learning.signature_evolution import evolve_signature_for_rva
from toolchain.reflect.scanners.aob_scanner import scan_aob
from toolchain.reflect.scanners.operand_analyzer import derive_gapp_member_from_caller


@dataclass(frozen=True)
class AnchorMatch:
    symbol: str
    rva: int
    anchor_kind: str  # "string_xref" | "semantic_pattern" | "rtti_semantic" | "rtti_vtable" | "callgraph_anchor"
    anchor_detail: str
    evolved_aob: str
    semantic_similarity: float


# Immutable ASCII strings verified inside NMS.exe functions across years of updates
STRING_ANCHORS: dict[str, tuple[str, ...]] = {
    "AwardUnits": ("MONEY", "MONEY_EVER"),
    "AwardNanites": ("NANITES", "NANITES_EVER"),
    "SaveToData": ("cGcPlayerState::SaveToData",),
    "NGuiLoadFromMetadata": ("Positon X", "Positon Y"),
    "IsBlockedFromShipPurchase": ("LEAVE_PLANET",),
}


def find_rtti_vtable_rva(ba: BinaryAnalyzer, mangled_name: str) -> list[int]:
    """Find MSVC x64 vtable RVAs via RTTI TypeDescriptor -> CompleteObjectLocator -> vtable[-1]."""
    needle = mangled_name.encode("ascii") + b"\x00"
    sec_map = {
        s.Name.decode(errors="ignore").strip("\x00"): (int(s.VirtualAddress), s.get_data())
        for s in ba.pe.sections
    }
    rd_sva, rd = sec_map.get(".rdata", (0, b""))
    da_sva, da = sec_map.get(".data", (0, b""))
    if not rd:
        return []
    td_rvas: list[int] = []
    for sva, buf in ((da_sva, da), (rd_sva, rd)):
        p = buf.find(needle)
        if p >= 0x10:
            td_rvas.append(sva + p - 0x10)
    if not td_rvas:
        return []
    vtables: list[int] = []
    for td_rva in td_rvas:
        td_bytes = struct.pack("<I", td_rva)
        pos = 0
        while True:
            q = rd.find(td_bytes, pos)
            if q < 0:
                break
            pos = q + 4
            if q >= 0x0C:
                sig, off, cd = struct.unpack_from("<III", rd, q - 0x0C)
                if sig == 1 and off == 0 and cd == 0:
                    col_va = ba.image_base + rd_sva + (q - 0x0C)
                    vp = rd.find(struct.pack("<Q", col_va))
                    if vp >= 0:
                        vtables.append(rd_sva + vp + 8)
    return vtables


def _find_get_window_holder_rva(ba: BinaryAnalyzer) -> int:
    """Resolve GetWindowHolder via the immutable GLFW_CURSOR_DISABLED (0x34003) constant."""
    text = ba.text
    trva = ba.text_rva
    text_sz = len(text)
    search_start = text_sz // 3 if text_sz > 0x1000000 else 0
    hits = scan_aob(text[search_start:], trva + search_start, "41 B8 03 40 03 00")
    if not hits:
        return 0
    hit = hits[0]
    off = hit - trva
    for k in range(18, 56):
        if off + k + 5 <= text_sz and text[off + k] == 0xE8:
            rel = struct.unpack_from("<i", text, off + k + 1)[0]
            tgt = hit + k + 5 + rel
            if trva <= tgt < 0x500000:
                return tgt
    return 0


def _find_exact_rdata_string_rvas(ba: BinaryAnalyzer, needle_str: str) -> list[int]:
    """Find exact null-terminated ASCII string RVAs in `.rdata`."""
    if not ba.rdata:
        return []
    needle = b"\x00" + needle_str.encode("ascii") + b"\x00"
    hits: list[int] = []
    pos = 0
    while True:
        idx = ba.rdata.find(needle, pos)
        if idx < 0:
            break
        hits.append(ba.rdata_rva + idx + 1)
        pos = idx + 1
    return hits


def _find_lea_xref_funcs(ba: BinaryAnalyzer, target_rvas: list[int], *, limit: int = 32) -> list[int]:
    """Find `.pdata` function start RVAs containing `LEA reg, [rip + disp32]` to any target RVA."""
    if not target_rvas:
        return []
    target_set = set(target_rvas)
    text = ba.text
    text_rva = ba.text_rva
    n = len(text) - 7
    funcs: list[int] = []
    seen: set[int] = set()
    i = 0
    while i < n and len(funcs) < limit:
        idx = text.find(b"\x8D", i, n)
        if idx < 1:
            break
        rex = text[idx - 1]
        modrm = text[idx + 1]
        if rex in (0x48, 0x4C) and (modrm & 0xC7) == 0x05:
            disp = struct.unpack_from("<i", text, idx + 2)[0]
            instr_rva = text_rva + idx - 1
            if instr_rva + 7 + disp in target_set:
                fb, _ = ba.function_bounds(instr_rva)
                if fb not in seen:
                    seen.add(fb)
                    funcs.append(fb)
        i = idx + 1
    return funcs


def _find_is_on_planet_semantic(ba: BinaryAnalyzer) -> Optional[int]:
    """Find cGcPlayerEnvironment::IsOnPlanet across 2023-2026+ compiler/enum layouts."""
    # Pattern A (2026+): mov eax,[rcx+disp]; cmp eax,3; je; add eax,-4; cmp eax,4
    # Pattern B (2023-2025): mov eax,[rcx+disp]; sub eax,3; cmp eax,5; setbe al; ret
    for pat in (
        "8B 81 ? ? 00 00 83 F8 03 74 ? 83 C0 FC 83 F8 04",
        "8B 81 ? ? 00 00 83 E8 03 83 F8 ? 0F 96 C0 C3",
        "8B 81 ? ? 00 00 83 E8 03 83 F8 04",
        "8B 81 ? ? 00 00 83 C0 FD 83 F8 04",
        "83 F8 03 74 ? 83 C0 FC 83 F8 04",
    ):
        hits = scan_aob(ba.text, ba.text_rva, pat)
        if len(hits) == 1:
            rva = hits[0]
            off = rva - ba.text_rva
            if off >= 6 and ba.text[off - 6 : off - 4] == b"\x8B\x81":
                return rva - 6
            return rva
        if 1 < len(hits) <= 8:
            # Disambiguate using caller `mov rcx, [gApplication]; add rcx, <disp32>; call <rva>`
            for rva in hits:
                gapp, pe_off = derive_gapp_member_from_caller(ba.text, ba.text_rva, rva)
                if gapp and pe_off >= 0x10000:
                    return rva
    return None


def resolve_by_immutable_anchors(
    ba: BinaryAnalyzer,
    symbol: str,
    reference_fingerprint: Optional[dict] = None,
) -> Optional[AnchorMatch]:
    """Attempt compiler-resilient recovery using String XRefs, RTTI VTables, CallGraph & Semantic patterns."""
    # 1. Special semantic leaf finder for IsOnPlanet
    if symbol == "IsOnPlanet":
        rva = _find_is_on_planet_semantic(ba)
        if rva:
            ev = evolve_signature_for_rva(ba.text, ba.text_rva, rva, min_len=14, max_len=25)
            return AnchorMatch(
                symbol=symbol,
                rva=rva,
                anchor_kind="callgraph_anchor",
                anchor_detail="leaf_planet_enum_range_check",
                evolved_aob=ev.pattern if ev else "",
                semantic_similarity=0.96,
            )
        return None

    # 2. Focused currency AwardUnits / AwardNanites recovery (prefer small function accessing [rcx+disp])
    if symbol in ("AwardUnits", "AwardNanites"):
        needles = STRING_ANCHORS[symbol]
        for s in needles:
            s_rvas = _find_exact_rdata_string_rvas(ba, s)
            if not s_rvas:
                continue
            f_rvas = _find_lea_xref_funcs(ba, s_rvas, limit=24)
            # Filter to focused currency helper (size <= 450 bytes) that accesses [rcx+disp32] (44 8B 81)
            small_valid: list[int] = []
            for f in f_rvas:
                fb, fe = ba.function_bounds(f)
                fsize = fe - fb
                if 60 <= fsize <= 450:
                    fo = fb - ba.text_rva
                    if b"\x44\x8b\x81" in ba.text[fo : fo + 32]:
                        small_valid.append(fb)
            if small_valid:
                chosen = small_valid[0]
                ev = evolve_signature_for_rva(ba.text, ba.text_rva, chosen)
                return AnchorMatch(
                    symbol=symbol,
                    rva=chosen,
                    anchor_kind="string_xref",
                    anchor_detail=f"{s}+rcx_currency",
                    evolved_aob=ev.pattern if ev else "",
                    semantic_similarity=0.96,
                )

    # 3. General String XRef Anchor Resolution
    needles = STRING_ANCHORS.get(symbol)
    if needles:
        candidate_sets: list[set[int]] = []
        for s in needles:
            s_rvas = _find_exact_rdata_string_rvas(ba, s)
            if s_rvas:
                f_rvas = _find_lea_xref_funcs(ba, s_rvas, limit=40)
                if f_rvas:
                    candidate_sets.append(set(f_rvas))
        if candidate_sets:
            common = set.intersection(*candidate_sets) if len(candidate_sets) > 1 else candidate_sets[0]
            candidates = sorted(common) if common else sorted(candidate_sets[0])

            chosen_rva = 0
            best_sim = 0.90
            if len(candidates) == 1:
                chosen_rva = candidates[0]
                if reference_fingerprint:
                    insns = ba.decode_function(chosen_rva)
                    best_sim = fingerprint_similarity(reference_fingerprint, extract_semantic_fingerprint(chosen_rva, insns))
            elif reference_fingerprint:
                best_sim = -1.0
                for c in candidates:
                    insns = ba.decode_function(c)
                    if not insns:
                        continue
                    sim = fingerprint_similarity(reference_fingerprint, extract_semantic_fingerprint(c, insns))
                    if sim > best_sim:
                        best_sim = sim
                        chosen_rva = c
            else:
                chosen_rva = candidates[0]

            if chosen_rva:
                ev = evolve_signature_for_rva(ba.text, ba.text_rva, chosen_rva)
                return AnchorMatch(
                    symbol=symbol,
                    rva=chosen_rva,
                    anchor_kind="string_xref",
                    anchor_detail="+".join(needles),
                    evolved_aob=ev.pattern if ev else "",
                    semantic_similarity=max(0.85, best_sim) if len(candidates) == 1 else best_sim,
                )

    # 4. ShipOwnership_UpdateMeshRefresh: double-guard dirty flag (byte [rcx+off] == 0 && dword [rcx+off+4] != 0)
    if symbol == "ShipOwnership_UpdateMeshRefresh":
        for pat in (
            "45 33 E4 48 8B F1 44 38 A1 ? ? 00 00 0F 84",
            "45 33 E4 48 8B ? 44 38 ? ? ? 00 00 0F 84 ? ? ? ? 44 39",
            "45 33 ? 48 8B ? 44 38 ? ? ? 00 00 0F 84 ? ? ? ? 44 39",
        ):
            hits = scan_aob(ba.text, ba.text_rva, pat)
            if hits:
                # Prefer unique hit or hit in player/ship code region (< 0x900000)
                pick = hits[0] if len(hits) == 1 else next((h for h in hits if h < 0x900000), hits[0])
                fb, _ = ba.function_bounds(pick)
                ev = evolve_signature_for_rva(ba.text, ba.text_rva, fb)
                return AnchorMatch(
                    symbol=symbol,
                    rva=fb,
                    anchor_kind="callgraph_anchor",
                    anchor_detail="ship_dirty_flag_double_guard",
                    evolved_aob=ev.pattern if ev else "",
                    semantic_similarity=0.96,
                )

    # 5. SimpleInteract_DoAction: RTTI .?AVcGcSimpleInteractionComponent@@ vt[1] + local -1 init anchor!
    if symbol == "SimpleInteract_DoAction":
        vts = find_rtti_vtable_rva(ba, ".?AVcGcSimpleInteractionComponent@@")
        if vts:
            vt_raw = ba.pe.get_data(vts[0], 16)
            if len(vt_raw) >= 16:
                s1 = struct.unpack_from("<Q", vt_raw, 8)[0] - ba.image_base
                lo = max(0, (s1 - ba.text_rva) + 0x1000)
                hi = min(len(ba.text), (s1 - ba.text_rva) + 0x6000)
                hits = scan_aob(ba.text[lo:hi], ba.text_rva + lo, "48 C7 85 ? ? 00 00 FF FF FF FF")
                if hits:
                    fb, _ = ba.function_bounds(hits[0])
                    ev = evolve_signature_for_rva(ba.text, ba.text_rva, fb)
                    return AnchorMatch(
                        symbol=symbol,
                        rva=fb,
                        anchor_kind="rtti_vtable",
                        anchor_detail="cGcSimpleInteractionComponent_vt1+sentinel",
                        evolved_aob=ev.pattern if ev else "",
                        semantic_similarity=0.96,
                    )
        if reference_fingerprint:
            hits = scan_aob(ba.text, ba.text_rva, "48 8B C4 48 89 48 ? 55 41 56 48 8D A8")
            if hits:
                best_rva, best_sim = 0, -1.0
                for h in hits[:16]:
                    insns = ba.decode_function(h)
                    sim = fingerprint_similarity(reference_fingerprint, extract_semantic_fingerprint(h, insns))
                    if sim > best_sim:
                        best_sim, best_rva = sim, h
                if best_rva and best_sim >= 0.78:
                    ev = evolve_signature_for_rva(ba.text, ba.text_rva, best_rva)
                    return AnchorMatch(
                        symbol=symbol,
                        rva=best_rva,
                        anchor_kind="rtti_semantic",
                        anchor_detail="simple_interact_prologue+cfg",
                        evolved_aob=ev.pattern if ev else "",
                        semantic_similarity=best_sim,
                    )

    # 6. FrontendUpdateRender: Call-graph anchor immediately before `call GetWindowHolder`!
    if symbol == "FrontendUpdateRender":
        gwh = _find_get_window_holder_rva(ba)
        if gwh:
            for ci, _cf in ba.find_direct_callers(gwh, limit=32):
                off = ci - ba.text_rva
                if off >= 5 and ba.text[off - 5] == 0xE8:
                    rel = struct.unpack_from("<i", ba.text, off - 4)[0]
                    prev_tgt = (ci - 5) + 5 + rel
                    if prev_tgt > 0x400000 and b"\x48\x81\xc1" in ba.text[max(0, off - 24) : off - 5]:
                        ev = evolve_signature_for_rva(ba.text, ba.text_rva, prev_tgt)
                        return AnchorMatch(
                            symbol=symbol,
                            rva=prev_tgt,
                            anchor_kind="callgraph_anchor",
                            anchor_detail="main_loop_pre_GetWindowHolder",
                            evolved_aob=ev.pattern if ev else "",
                            semantic_similarity=0.97,
                        )
        if reference_fingerprint:
            hits = scan_aob(ba.text, ba.text_rva, "48 8B C4 48 89 58 ? 55 56 57 41 54 41 55 41 56 41 57")
            if hits:
                best_rva, best_sim = 0, -1.0
                for h in hits[:64]:
                    insns = ba.decode_function(h)
                    sim = fingerprint_similarity(reference_fingerprint, extract_semantic_fingerprint(h, insns))
                    if sim > best_sim:
                        best_sim, best_rva = sim, h
                if best_rva and best_sim >= 0.80:
                    ev = evolve_signature_for_rva(ba.text, ba.text_rva, best_rva)
                    return AnchorMatch(
                        symbol=symbol,
                        rva=best_rva,
                        anchor_kind="rtti_semantic",
                        anchor_detail="frontend_prologue+cfg",
                        evolved_aob=ev.pattern if ev else "",
                        semantic_similarity=best_sim,
                    )

    return None

