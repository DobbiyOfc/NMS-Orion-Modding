"""Derives runtime struct offsets from resolved function RVAs (compiler-resilient via iced-x86)."""

from __future__ import annotations

from iced_x86 import Decoder, OpKind

from toolchain.reflect.scanners.operand_analyzer import derive_gapp_member_from_caller, read_u32_at_rva


def _first_rcx_mem_disp(text: bytes, text_rva: int, func_rva: int, *, min_off: int = 0x40, max_off: int = 0x20000) -> int:
    """Decode the first 24 instructions of `func_rva` and return the first plausible `[rcx+disp]` offset."""
    off = func_rva - text_rva
    if off < 0 or off + 64 > len(text):
        return 0
    dec = Decoder(64, text[off : off + 128], ip=func_rva)
    for idx, ins in enumerate(dec):
        if idx >= 24:
            break
        for op in range(ins.op_count):
            if ins.op_kind(op) == OpKind.MEMORY and not ins.is_ip_rel_memory_operand:
                disp = int(ins.memory_displacement)
                if min_off <= disp <= max_off:
                    return disp
    return 0


def derive_struct_offsets(text: bytes, text_rva: int, rvas: dict[str, int]) -> tuple[dict[str, int], int]:
    """Derive struct offsets and `gApplication` RVA from resolved function RVAs."""
    offsets: dict[str, int] = {}
    gapp_rva = 0

    if "IsOnPlanet" in rvas:
        fn_rva = rvas["IsOnPlanet"]
        pe_loc = _first_rcx_mem_disp(text, text_rva, fn_rva, min_off=0x40, max_off=0x2000) or read_u32_at_rva(text, text_rva, fn_rva + 2)
        offsets["pe_location"] = pe_loc
        gapp, pe_off = derive_gapp_member_from_caller(text, text_rva, fn_rva)
        if gapp:
            gapp_rva = gapp
        if pe_off:
            offsets["gapp_player_env"] = pe_off
            offsets["pe_planet_idx"] = 0x2BC
            offsets["pe_base_temp"] = 0x140
            offsets["pe_cur_temp"] = 0x610
            offsets["pe_cur_tox"] = 0x61C
            offsets["pe_cur_rad"] = 0x628

    if "AwardUnits" in rvas:
        u_off = _first_rcx_mem_disp(text, text_rva, rvas["AwardUnits"], min_off=0x100, max_off=0x4000)
        if u_off:
            offsets["ps_units"] = u_off
            offsets["ps_shield"] = u_off - 0x0C
            offsets["ps_health"] = u_off - 0x08
            offsets["ps_ship_health"] = u_off - 0x04
            offsets["ps_location"] = u_off - 0x54

    if "AwardNanites" in rvas:
        n_off = _first_rcx_mem_disp(text, text_rva, rvas["AwardNanites"], min_off=0x100, max_off=0x4000)
        if n_off:
            offsets["ps_nanites"] = n_off
            offsets["ps_specials"] = n_off + 4
        gapp2, ps_off = derive_gapp_member_from_caller(text, text_rva, rvas["AwardNanites"])
        if gapp2 and not gapp_rva:
            gapp_rva = gapp2
        if ps_off:
            offsets["gapp_player_state"] = ps_off

    if "ShipOwnership_UpdateMeshRefresh" in rvas:
        flag_off = _first_rcx_mem_disp(text, text_rva, rvas["ShipOwnership_UpdateMeshRefresh"], min_off=0x1000, max_off=0x40000)
        if flag_off:
            offsets["ship_refresh_flag"] = flag_off

    return offsets, gapp_rva

