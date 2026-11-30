"""Deterministic Semantic Fingerprinting for x64 Functions (v4.6).

Captures *what a function does* (CFG shape, return kind, memory read/write profile,
comparisons, SIMD/float usage, and normalized mnemonic multiset) so equivalent
functions can be ranked even when compiler register allocation or stack frames change.
"""

from __future__ import annotations

import math
from collections import Counter
from typing import Any

from toolchain.reflect.analyzer.cfg_analyzer import analyze_cfg
from toolchain.reflect.analyzer.disassembler import DecodedInstruction


def _infer_return_kind(instructions: list[DecodedInstruction]) -> str:
    """Heuristically classify return value register right before RET instructions."""
    for idx, ins in enumerate(instructions):
        if ins.is_ret and idx > 0:
            prev = instructions[idx - 1].text.lower()
            if " al," in prev or " al " in prev or prev.startswith(("set", "xor al", "mov al")):
                return "bool"
            if "xmm0" in prev:
                return "float"
            if " eax," in prev or " rax," in prev or "xor eax, eax" in prev:
                return "int_or_ptr"
    return "void_or_unknown"


def extract_semantic_fingerprint(func_rva: int, instructions: list[DecodedInstruction]) -> dict[str, Any]:
    """Compute a deterministic, JSON-serializable semantic fingerprint for a function."""
    _, cfg = analyze_cfg(func_rva, instructions)
    mnems = Counter(ins.mnemonic for ins in instructions)
    # Ignore pure stack-frame/NOP noise in behavioral histogram
    noisy = {"NOP", "INT3", "PUSH", "POP"}
    hist = {k: v for k, v in mnems.items() if k not in noisy}

    reads = sum(1 for i in instructions if i.reads_mem)
    writes = sum(1 for i in instructions if i.writes_mem)
    cmps = sum(1 for i in instructions if i.mnemonic in ("CMP", "TEST", "COMISS", "UCOMISS", "COMISD", "UCOMISD"))
    simds = sum(1 for i in instructions if any(x in i.mnemonic for x in ("SS", "SD", "PS", "PD", "XMM", "DQA", "DQU")))

    return {
        "block_count": cfg.block_count,
        "edge_count": cfg.edge_count,
        "cond_branch_count": cfg.cond_branch_count,
        "call_count": cfg.call_count,
        "loop_edge_count": cfg.loop_edge_count,
        "is_leaf": cfg.is_leaf,
        "return_kind": _infer_return_kind(instructions),
        "reads_mem": reads,
        "writes_mem": writes,
        "is_read_only": (writes == 0),
        "cmp_count": cmps,
        "simd_count": simds,
        "mnemonic_hist": hist,
    }


def _cosine_dict(a: dict[str, int], b: dict[str, int]) -> float:
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    dot = sum(a[k] * b.get(k, 0) for k in a)
    na = math.sqrt(sum(v * v for v in a.values()))
    nb = math.sqrt(sum(v * v for v in b.values()))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _ratio_sim(x: int | float, y: int | float) -> float:
    if x == y:
        return 1.0
    hi = max(abs(x), abs(y), 1.0)
    return max(0.0, 1.0 - abs(x - y) / hi)


def fingerprint_similarity(fp_a: dict[str, Any], fp_b: dict[str, Any]) -> float:
    """Compute a deterministic similarity score in `[0.0, 1.0]` between two fingerprints."""
    hist_sim = _cosine_dict(fp_a.get("mnemonic_hist", {}), fp_b.get("mnemonic_hist", {}))
    cfg_sim = (
        _ratio_sim(fp_a.get("block_count", 0), fp_b.get("block_count", 0))
        + _ratio_sim(fp_a.get("cond_branch_count", 0), fp_b.get("cond_branch_count", 0))
        + _ratio_sim(fp_a.get("call_count", 0), fp_b.get("call_count", 0))
    ) / 3.0
    mem_sim = (
        _ratio_sim(fp_a.get("reads_mem", 0), fp_b.get("reads_mem", 0))
        + _ratio_sim(fp_a.get("writes_mem", 0), fp_b.get("writes_mem", 0))
        + _ratio_sim(fp_a.get("cmp_count", 0), fp_b.get("cmp_count", 0))
    ) / 3.0
    flags_sim = (
        (1.0 if fp_a.get("is_leaf") == fp_b.get("is_leaf") else 0.0)
        + (1.0 if fp_a.get("is_read_only") == fp_b.get("is_read_only") else 0.0)
        + (1.0 if fp_a.get("return_kind") == fp_b.get("return_kind") else 0.4)
    ) / 3.0

    score = 0.45 * hist_sim + 0.25 * cfg_sim + 0.15 * mem_sim + 0.15 * flags_sim
    return round(min(1.0, max(0.0, score)), 4)

