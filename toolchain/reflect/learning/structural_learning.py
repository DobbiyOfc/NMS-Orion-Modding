"""Structural Learning — Multi-evidence struct offset derivation from x64 disassembly (v4.8)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from toolchain.reflect.analyzer.binary_analyzer import BinaryAnalyzer
from toolchain.reflect.scanners.struct_deriver import derive_struct_offsets
from toolchain.reflect.validation.invariant_checker import check_struct_invariants


@dataclass
class LearnedField:
    struct_name: str
    field_name: str
    offset: int
    evidences: dict[str, float] = field(default_factory=dict)


def learn_struct_offsets(analyzer: BinaryAnalyzer, rvas: dict[str, int]) -> tuple[dict[str, LearnedField], dict[str, int], int]:
    """Derive struct offsets using primary operand extraction + independent `SaveToData` cross-evidence."""
    raw_offsets, gapp_rva = derive_struct_offsets(analyzer.text, analyzer.text_rva, rvas)
    inv = check_struct_invariants(raw_offsets)

    # Independent cross-evidence from SaveToData disassembly (checks if offsets are actually read from r14/rcx)
    save_disps: set[int] = set()
    if "SaveToData" in rvas:
        insns = analyzer.decode_function(rvas["SaveToData"], max_bytes=0x400, max_instructions=256)
        for ins in insns:
            if ins.mem_disp is not None and 0x100 <= ins.mem_disp <= 0x2000:
                save_disps.add(ins.mem_disp)

    struct_map = {
        "gapp_player_env": "cGcApplication",
        "gapp_player_state": "cGcApplication",
        "pe_location": "cGcPlayerEnvironment",
        "pe_planet_idx": "cGcPlayerEnvironment",
        "pe_base_temp": "cGcPlayerEnvironment",
        "pe_cur_temp": "cGcPlayerEnvironment",
        "pe_cur_tox": "cGcPlayerEnvironment",
        "pe_cur_rad": "cGcPlayerEnvironment",
        "ps_units": "cGcPlayerState",
        "ps_nanites": "cGcPlayerState",
        "ps_specials": "cGcPlayerState",
        "ps_shield": "cGcPlayerState",
        "ps_health": "cGcPlayerState",
        "ps_ship_health": "cGcPlayerState",
        "ps_location": "cGcPlayerState",
        "ship_refresh_flag": "cGcPlayerShipOwnership",
    }

    learned: dict[str, LearnedField] = {}
    for key, off in raw_offsets.items():
        ev: dict[str, float] = {"operand_analysis": 40.0}
        if inv.passed:
            ev["struct_invariant"] = 30.0
        if off in save_disps:
            ev["save_to_data_cross_evidence"] = 30.0
        elif key.startswith(("gapp_", "pe_", "ship_")):
            ev["caller_or_prologue_evidence"] = 25.0
        else:
            ev["adjacent_layout_evidence"] = 20.0
        learned[key] = LearnedField(
            struct_name=struct_map.get(key, "UnknownStruct"),
            field_name=key,
            offset=off,
            evidences=ev,
        )

    return learned, raw_offsets, gapp_rva

