"""x64 Disassembler abstraction backed by `iced-x86`."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from iced_x86 import Decoder, FlowControl, Formatter, FormatterSyntax, Mnemonic, OpKind


@dataclass(frozen=True)
class DecodedInstruction:
    rva: int
    length: int
    mnemonic: str
    text: str
    is_call: bool
    is_branch: bool
    is_cond_branch: bool
    is_ret: bool
    branch_target: Optional[int]
    mem_disp: Optional[int]
    is_rip_relative: bool
    writes_mem: bool
    reads_mem: bool


_FORMATTER = Formatter(FormatterSyntax.INTEL)


def decode_buffer(data: bytes, start_rva: int, *, max_instructions: int = 512) -> list[DecodedInstruction]:
    """Decode an x64 machine-code buffer into normalized instructions."""
    decoder = Decoder(64, data, ip=start_rva)
    out: list[DecodedInstruction] = []
    for ins in decoder:
        if len(out) >= max_instructions:
            break
        fc = ins.flow_control
        is_call = fc in (FlowControl.CALL, FlowControl.INDIRECT_CALL)
        is_cond = fc == FlowControl.CONDITIONAL_BRANCH
        is_branch = is_cond or fc in (FlowControl.UNCONDITIONAL_BRANCH, FlowControl.INDIRECT_BRANCH)
        is_ret = fc == FlowControl.RETURN

        branch_target: Optional[int] = None
        if is_call or is_branch:
            if ins.near_branch_target:
                branch_target = int(ins.near_branch_target)

        is_rip = ins.is_ip_rel_memory_operand
        mem_disp: Optional[int] = None
        reads_mem = False
        writes_mem = False
        if is_rip:
            mem_disp = int(ins.ip_rel_memory_address)
            reads_mem = True
        else:
            for op_idx in range(ins.op_count):
                if ins.op_kind(op_idx) == OpKind.MEMORY:
                    mem_disp = int(ins.memory_displacement)
                    if op_idx == 0 and ins.mnemonic not in (Mnemonic.CMP, Mnemonic.TEST, Mnemonic.LEA, Mnemonic.PREFETCHT0):
                        writes_mem = True
                    else:
                        reads_mem = True
                    break

        mnem_name = str(ins.mnemonic).split(".")[-1]
        out.append(
            DecodedInstruction(
                rva=int(ins.ip),
                length=int(ins.len),
                mnemonic=mnem_name,
                text=_FORMATTER.format(ins),
                is_call=is_call,
                is_branch=is_branch,
                is_cond_branch=is_cond,
                is_ret=is_ret,
                branch_target=branch_target,
                mem_disp=mem_disp,
                is_rip_relative=is_rip,
                writes_mem=writes_mem,
                reads_mem=reads_mem,
            )
        )
        if is_ret and len(out) > 1 and not any(x.branch_target and x.branch_target > int(ins.ip) for x in out):
            # Stop cleanly at terminal ret for leaf functions
            break
    return out
