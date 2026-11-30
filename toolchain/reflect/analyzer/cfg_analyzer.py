"""Deterministic Control Flow Graph (CFG) analyzer for x64 functions."""

from __future__ import annotations

from dataclasses import dataclass, field

from toolchain.reflect.analyzer.disassembler import DecodedInstruction


@dataclass
class BasicBlock:
    start_rva: int
    end_rva: int
    instructions: list[DecodedInstruction] = field(default_factory=list)
    successors: list[int] = field(default_factory=list)


@dataclass(frozen=True)
class CFGSummary:
    func_rva: int
    block_count: int
    edge_count: int
    instruction_count: int
    cond_branch_count: int
    call_count: int
    ret_count: int
    loop_edge_count: int
    is_leaf: bool


def analyze_cfg(func_rva: int, instructions: list[DecodedInstruction]) -> tuple[list[BasicBlock], CFGSummary]:
    """Build basic blocks and compute structural CFG metrics for a decoded function."""
    if not instructions:
        return [], CFGSummary(func_rva, 0, 0, 0, 0, 0, 0, 0, True)

    valid_rvas = {ins.rva for ins in instructions}
    leaders: set[int] = {instructions[0].rva}

    for idx, ins in enumerate(instructions):
        if ins.is_branch or ins.is_ret:
            if ins.branch_target in valid_rvas:
                leaders.add(ins.branch_target)  # type: ignore[arg-type]
            if idx + 1 < len(instructions):
                leaders.add(instructions[idx + 1].rva)

    sorted_leaders = sorted(leaders)
    blocks: list[BasicBlock] = []
    block_by_start: dict[int, BasicBlock] = {}
    cur_block: BasicBlock | None = None

    for ins in instructions:
        if ins.rva in leaders or cur_block is None:
            cur_block = BasicBlock(start_rva=ins.rva, end_rva=ins.rva + ins.length)
            blocks.append(cur_block)
            block_by_start[ins.rva] = cur_block
        cur_block.instructions.append(ins)
        cur_block.end_rva = ins.rva + ins.length

    edge_count = 0
    loop_edges = 0
    for b_idx, blk in enumerate(blocks):
        last = blk.instructions[-1]
        if last.is_branch and last.branch_target in block_by_start:
            blk.successors.append(last.branch_target)
            edge_count += 1
            if last.branch_target <= blk.start_rva:
                loop_edges += 1
        if (last.is_cond_branch or (not last.is_branch and not last.is_ret)) and b_idx + 1 < len(blocks):
            nxt = blocks[b_idx + 1].start_rva
            if nxt not in blk.successors:
                blk.successors.append(nxt)
                edge_count += 1

    calls = sum(1 for i in instructions if i.is_call)
    conds = sum(1 for i in instructions if i.is_cond_branch)
    rets = sum(1 for i in instructions if i.is_ret)
    summary = CFGSummary(
        func_rva=func_rva,
        block_count=len(blocks),
        edge_count=edge_count,
        instruction_count=len(instructions),
        cond_branch_count=conds,
        call_count=calls,
        ret_count=rets,
        loop_edge_count=loop_edges,
        is_leaf=(calls == 0),
    )
    return blocks, summary

