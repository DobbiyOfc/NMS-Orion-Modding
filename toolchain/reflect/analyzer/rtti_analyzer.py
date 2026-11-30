"""Full MSVC x64 RTTI Chain Resolver (`TypeDescriptor -> CompleteObjectLocator -> VTable[0..N]`).

Resolves virtual method RVAs directly from MSVC x64 RTTI metadata in `.data`/`.rdata`,
surviving complete function rewrites and prologue changes across years of NMS updates.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Optional

from toolchain.reflect.analyzer.binary_analyzer import BinaryAnalyzer


@dataclass(frozen=True)
class RTTIVTableInfo:
    class_name: str
    type_descriptor_rva: int
    col_rva: int
    vtable_rva: int
    slots: list[int]  # Function RVAs at vtable[0..N]
    base_classes: tuple[str, ...] = ()


def _read_type_name(ba: BinaryAnalyzer, td_rva: int) -> str:
    try:
        off = ba.pe.get_offset_from_rva(td_rva + 16)
        blob = ba.pe.__data__[off : off + 96]
        end = blob.find(b"\x00")
        if end > 6:
            raw = blob[:end].decode("ascii", errors="ignore")
            if raw.startswith(".?AV") and raw.endswith("@@"):
                return raw[4:-2]
    except Exception:
        pass
    return ""


def _parse_base_classes(ba: BinaryAnalyzer, chd_rva: int) -> tuple[str, ...]:
    if not chd_rva or not ba.rdata:
        return ()
    off = chd_rva - ba.rdata_rva
    if off < 0 or off + 16 > len(ba.rdata):
        return ()
    _sig, _attr, num_bases, arr_rva = struct.unpack_from("<IIII", ba.rdata, off)
    if num_bases == 0 or num_bases > 64:
        return ()
    arr_off = arr_rva - ba.rdata_rva
    if arr_off < 0 or arr_off + num_bases * 4 > len(ba.rdata):
        return ()
    bases: list[str] = []
    for i in range(num_bases):
        bcd_rva = struct.unpack_from("<I", ba.rdata, arr_off + i * 4)[0]
        bcd_off = bcd_rva - ba.rdata_rva
        if 0 <= bcd_off <= len(ba.rdata) - 4:
            td_rva = struct.unpack_from("<I", ba.rdata, bcd_off)[0]
            name = _read_type_name(ba, td_rva)
            if name and name not in bases:
                bases.append(name)
    return tuple(bases)


def resolve_rtti_vtable(ba: BinaryAnalyzer, class_name: str, *, max_slots: int = 16) -> Optional[RTTIVTableInfo]:
    """Walk MSVC x64 RTTI (`TypeDescriptor` -> `CompleteObjectLocator` -> `VTable`) for `class_name`."""
    if not ba.rdata:
        return None

    mangled = f".?AV{class_name}@@".encode("ascii")
    td_rva = 0
    for sec in ba.pe.sections:
        sname = sec.Name.rstrip(b"\x00")
        if sname not in (b".data", b".rdata"):
            continue
        blob = sec.get_data()
        idx = blob.find(mangled)
        if idx >= 16:
            # TypeDescriptor: [+0x00 pVFTable (8B), +0x08 spare (8B), +0x10 name[]]
            td_rva = int(sec.VirtualAddress) + idx - 16
            break
    if not td_rva:
        return None

    # Locate RTTICompleteObjectLocator in .rdata:
    #   +0x00 signature (uint32 == 1 for x64)
    #   +0x04 offset (uint32 == 0 for primary vtable)
    #   +0x08 cdOffset (uint32)
    #   +0x0C pTypeDescriptor (int32 RVA == td_rva)
    #   +0x10 pClassDescriptor (int32 RVA)
    #   +0x14 pSelf (int32 RVA == col_rva)
    needle = struct.pack("<I", td_rva)
    col_rva = 0
    pos = 0
    rdata = ba.rdata
    rdata_rva = ba.rdata_rva
    while True:
        hit = rdata.find(needle, pos)
        if hit < 12:
            if hit < 0:
                break
            pos = hit + 1
            continue
        cand_col_off = hit - 12
        chd_rva = 0
        if cand_col_off + 24 <= len(rdata):
            sig, v_off, _cd, p_td, p_cd, p_self = struct.unpack_from("<IIIIII", rdata, cand_col_off)
            cand_col_rva = rdata_rva + cand_col_off
            if sig == 1 and v_off == 0 and p_td == td_rva and p_self == cand_col_rva:
                col_rva = cand_col_rva
                chd_rva = p_cd
                break
        pos = hit + 4

    if not col_rva:
        return None

    # Locate VTable: pointer `image_base + col_rva` sits at `vtable[-1]` (8 bytes before vtable[0])
    col_va_bytes = struct.pack("<Q", ba.image_base + col_rva)
    vt_meta_off = rdata.find(col_va_bytes)
    if vt_meta_off < 0:
        return None

    vt_off = vt_meta_off + 8
    vtable_rva = rdata_rva + vt_off
    text_lo = ba.text_rva
    text_hi = ba.text_rva + len(ba.text)
    slots: list[int] = []
    for k in range(max_slots):
        if vt_off + (k + 1) * 8 > len(rdata):
            break
        fn_va = struct.unpack_from("<Q", rdata, vt_off + k * 8)[0]
        fn_rva = fn_va - ba.image_base
        if text_lo <= fn_rva < text_hi:
            slots.append(int(fn_rva))
        else:
            break

    return RTTIVTableInfo(
        class_name=class_name,
        type_descriptor_rva=td_rva,
        col_rva=col_rva,
        vtable_rva=vtable_rva,
        slots=slots,
        base_classes=_parse_base_classes(ba, chd_rva),
    )

