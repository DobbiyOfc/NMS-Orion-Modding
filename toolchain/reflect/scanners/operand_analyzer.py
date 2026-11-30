"""x64 instruction operand extraction helpers powered by `iced-x86` (compiler-resilient)."""

from __future__ import annotations

import struct

from iced_x86 import Decoder, Mnemonic, OpKind, Register


def read_u32_at_rva(text: bytes, text_rva: int, rva: int) -> int:
    """Read an unsigned 32-bit immediate/displacement from `.text` at an RVA."""
    off = rva - text_rva
    if off < 0 or off + 4 > len(text):
        raise ValueError(f"RVA 0x{rva:X} out of .text bounds")
    return struct.unpack_from("<I", text, off)[0]


def _analyze_callsite_window(text: bytes, text_rva: int, call_idx: int) -> tuple[int, int]:
    """Decode instructions leading up to `E8` at `call_idx` and track `rcx = [rip+gApp] + member_off`.

    Survives compiler instruction scheduling (interleaved `mov edx, ...`, `xor r8d, r8d`, etc.).
    """
    # Fast path: exact 14-byte sequence (mov rcx, [rip+gApp]; add rcx, off; call)
    if (
        call_idx >= 14
        and text[call_idx - 7 : call_idx - 4] == b"\x48\x81\xC1"
        and text[call_idx - 14 : call_idx - 11] == b"\x48\x8B\x0D"
    ):
        gdisp = struct.unpack_from("<i", text, call_idx - 11)[0]
        gapp_rva = (text_rva + call_idx - 7) + gdisp
        member_off = struct.unpack_from("<I", text, call_idx - 4)[0]
        return gapp_rva, member_off

    # Compiler-resilient iced-x86 window scan (try several alignment starts within -48..-12 bytes)
    for back in (36, 32, 28, 24, 44):
        start = call_idx - back
        if start < 0:
            continue
        window = text[start:call_idx]
        dec = Decoder(64, window, ip=text_rva + start)
        reg_gapp: dict[int, int] = {}
        rcx_gapp = 0
        rcx_off = 0
        reached_end = False
        for ins in dec:
            if ins.ip + ins.len == text_rva + call_idx:
                reached_end = True
            mnem = ins.mnemonic
            if mnem == Mnemonic.MOV and ins.op_count == 2:
                if ins.op_kind(0) == OpKind.REGISTER and ins.is_ip_rel_memory_operand:
                    r0 = ins.op_register(0)
                    reg_gapp[r0] = int(ins.ip_rel_memory_address)
                    if r0 == Register.RCX:
                        rcx_gapp = reg_gapp[r0]
                        rcx_off = 0
                elif ins.op_kind(0) == OpKind.REGISTER and ins.op_kind(1) == OpKind.REGISTER:
                    r0, r1 = ins.op_register(0), ins.op_register(1)
                    if r1 in reg_gapp:
                        reg_gapp[r0] = reg_gapp[r1]
                        if r0 == Register.RCX:
                            rcx_gapp = reg_gapp[r1]
                            rcx_off = 0
            elif mnem == Mnemonic.ADD and ins.op_count == 2:
                if ins.op_kind(0) == OpKind.REGISTER and ins.op_register(0) == Register.RCX and ins.op_kind(1) in (OpKind.IMMEDIATE8TO64, OpKind.IMMEDIATE32TO64, OpKind.IMMEDIATE32):
                    if rcx_gapp:
                        rcx_off += int(ins.immediate(1)) & 0xFFFFFFFF
            elif mnem == Mnemonic.LEA and ins.op_count == 2:
                if ins.op_kind(0) == OpKind.REGISTER and ins.op_register(0) == Register.RCX and ins.op_kind(1) == OpKind.MEMORY:
                    base_r = ins.memory_base
                    if base_r in reg_gapp:
                        rcx_gapp = reg_gapp[base_r]
                        rcx_off = int(ins.memory_displacement)
        if reached_end and rcx_gapp and 0x100 <= rcx_off <= 0x2000000:
            return rcx_gapp, rcx_off
    return 0, 0


def derive_gapp_member_from_caller(text: bytes, text_rva: int, target_rva: int) -> tuple[int, int]:
    """Locate `rcx = [rip+gApp] + member_off; ...; call target_rva` in `.text`.

    Returns `(gApplication_rva, member_offset)` or `(0, 0)` if not found.
    """
    pos = 14
    limit = len(text) - 5
    while pos < limit:
        idx = text.find(b"\xE8", pos, limit)
        if idx < 0:
            break
        rel = struct.unpack_from("<i", text, idx + 1)[0]
        if text_rva + idx + 5 + rel == target_rva:
            gapp, off = _analyze_callsite_window(text, text_rva, idx)
            if gapp and off:
                return gapp, off
        pos = idx + 1
    return 0, 0
