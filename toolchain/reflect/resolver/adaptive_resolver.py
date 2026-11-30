"""Adaptive Resolver — Multi-stage Symbol, Semantic, and Offset Resolution Pipeline (v4.7–v4.8)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from toolchain.reflect.analyzer.binary_analyzer import BinaryAnalyzer, BinaryFingerprint
from toolchain.reflect.knowledge.database import KnowledgeDatabase
from toolchain.reflect.learning.semantic_fingerprint import extract_semantic_fingerprint, fingerprint_similarity
from toolchain.reflect.learning.signature_evolution import evolve_signature_for_rva, try_known_signatures
from toolchain.reflect.learning.structural_learning import learn_struct_offsets
from toolchain.reflect.reflect import OrionReflect
from toolchain.reflect.resolver.anchor_resolver import resolve_by_immutable_anchors
from toolchain.reflect.validation.confidence_engine import ConfidenceReport, evaluate_confidence
from toolchain.reflect.validation.invariant_checker import check_struct_invariants
from toolchain.reflect.validation.runtime_validator import validate_runtime_selftest

HOOK_SYMBOLS: set[str] = {
    "NGuiLoadFromMetadata",
    "FrontendUpdateRender",
    "SimpleInteract_DoAction",
    "ShipOwnership_UpdateMeshRefresh",
}


@dataclass
class ResolvedSymbol:
    name: str
    rva: int
    pattern: str
    source: str
    is_hook: bool
    confidence: ConfidenceReport
    semantic_similarity: Optional[float] = None


@dataclass
class AdaptiveResolutionResult:
    fingerprint: BinaryFingerprint
    symbols: dict[str, ResolvedSymbol] = field(default_factory=dict)
    offsets: dict[str, int] = field(default_factory=dict)
    offset_confidences: dict[str, ConfidenceReport] = field(default_factory=dict)
    unresolved_symbols: list[str] = field(default_factory=list)
    invariants_passed: bool = True
    invariant_violations: list[str] = field(default_factory=list)
    compatibility_pct: float = 0.0


class AdaptiveResolver:
    """Self-adaptive multi-stage symbol & struct offset resolver."""

    def __init__(
        self,
        analyzer: BinaryAnalyzer,
        db: Optional[KnowledgeDatabase] = None,
        primary_signatures: Optional[dict[str, str]] = None,
    ) -> None:
        self.analyzer = analyzer
        self.db = db or KnowledgeDatabase()
        self.primary_signatures = dict(primary_signatures or OrionReflect.AOB_SIGNATURES)

    def resolve_all(self, *, persist_to_db: bool = True) -> AdaptiveResolutionResult:
        fp = self.analyzer.fingerprint()
        res = AdaptiveResolutionResult(fingerprint=fp)
        rt_check = validate_runtime_selftest()
        rt_bonus = 15.0 if rt_check.get("all_confirmed") else 0.0

        if persist_to_db:
            self.db.upsert_build(fp.build_id, fp.pe_timestamp, fp.image_size, fp.text_hash, fp.exe_size)

        # Stage 1: Resolve all symbols via Primary + Historical AOBs
        resolved_rvas: dict[str, int] = {}
        for sym, primary_pat in self.primary_signatures.items():
            is_hook = sym in HOOK_SYMBOLS
            if persist_to_db:
                self.db.upsert_symbol(sym, is_hook=is_hook)

            candidates: list[tuple[str, str]] = [("primary_aob", primary_pat)]
            for hist in self.db.get_known_signatures(sym):
                if hist["pattern"] and hist["pattern"] != primary_pat:
                    candidates.append(("historical_aob", hist["pattern"]))

            match = try_known_signatures(self.analyzer.text, self.analyzer.text_rva, candidates)
            prev_sem = self.db.get_latest_fingerprint(sym)
            if match is None:
                # Stage 2: Immutable String XRef / RTTI / Semantic Anchor Recovery!
                anchor = resolve_by_immutable_anchors(self.analyzer, sym, reference_fingerprint=prev_sem)
                if anchor is None:
                    res.unresolved_symbols.append(sym)
                    continue
                insns = self.analyzer.decode_function(anchor.rva)
                cur_sem = extract_semantic_fingerprint(anchor.rva, insns)
                sem_sim = anchor.semantic_similarity
                evidences = {
                    "call_graph_context": 30.0 if anchor.anchor_kind in ("string_xref", "rtti_vtable", "callgraph_anchor") else 20.0,
                    "semantic_match": round(30.0 * sem_sim, 2),
                    "unique_aob": 25.0 if anchor.evolved_aob else 0.0,
                    "operand_analysis": 15.0,
                }
                if prev_sem is not None:
                    evidences["historical_continuity"] = 10.0
                if rt_bonus:
                    evidences["runtime_selftest"] = rt_bonus
                conf = evaluate_confidence(sym, evidences)
                resolved_rvas[sym] = anchor.rva
                res.symbols[sym] = ResolvedSymbol(
                    name=sym,
                    rva=anchor.rva,
                    pattern=anchor.evolved_aob,
                    source=f"anchor:{anchor.anchor_kind}",
                    is_hook=is_hook,
                    confidence=conf,
                    semantic_similarity=sem_sim,
                )
                if persist_to_db:
                    self.db.record_signature(
                        sym, fp.build_id, anchor.rva, anchor.evolved_aob,
                        confidence=conf.score, source=f"anchor:{anchor.anchor_kind}",
                    )
                    self.db.record_fingerprint(sym, fp.build_id, cur_sem)
                continue

            # Extract semantic fingerprint & compare against historical knowledge
            insns = self.analyzer.decode_function(match.rva)
            cur_sem = extract_semantic_fingerprint(match.rva, insns)
            sem_sim = fingerprint_similarity(prev_sem, cur_sem) if prev_sem else 1.0

            evidences: dict[str, float] = {}
            if match.source == "primary_aob":
                evidences["unique_aob"] = 45.0
            else:
                evidences["historical_aob"] = 40.0
            evidences["semantic_match"] = round(25.0 * sem_sim, 2)
            evidences["call_graph_context"] = 20.0 if (not is_hook or len(insns) >= 4) else 10.0
            if prev_sem is not None:
                evidences["historical_continuity"] = 10.0
            else:
                evidences["operand_analysis"] = 10.0
            if rt_bonus:
                evidences["runtime_selftest"] = rt_bonus

            conf = evaluate_confidence(sym, evidences)
            resolved_rvas[sym] = match.rva
            res.symbols[sym] = ResolvedSymbol(
                name=sym,
                rva=match.rva,
                pattern=match.pattern,
                source=match.source,
                is_hook=is_hook,
                confidence=conf,
                semantic_similarity=sem_sim,
            )
            if persist_to_db:
                self.db.record_signature(sym, fp.build_id, match.rva, match.pattern, confidence=conf.score, source=match.source)
                self.db.record_fingerprint(sym, fp.build_id, cur_sem)

        # Stage 2: Structural Learning + Invariant Validation
        learned_fields, raw_offsets, gapp_rva = learn_struct_offsets(self.analyzer, resolved_rvas)
        inv = check_struct_invariants(raw_offsets)
        res.invariants_passed = inv.passed
        res.invariant_violations = inv.violations
        res.offsets = dict(raw_offsets)

        if gapp_rva:
            gapp_conf = evaluate_confidence(
                "gApplication",
                {"operand_analysis": 50.0, "call_graph_context": 30.0, "struct_invariant": 20.0 if inv.passed else 0.0},
            )
            res.symbols["gApplication"] = ResolvedSymbol(
                name="gApplication",
                rva=gapp_rva,
                pattern="",
                source="caller_operand",
                is_hook=False,
                confidence=gapp_conf,
            )

        for key, lf in learned_fields.items():
            ev = dict(lf.evidences)
            if rt_bonus:
                ev["runtime_selftest"] = rt_bonus
            conf = evaluate_confidence(key, ev)
            res.offset_confidences[key] = conf
            if persist_to_db:
                self.db.record_struct_field(
                    lf.struct_name, lf.field_name, fp.build_id, lf.offset, confidence=conf.score, evidence=ev
                )

        total_expected = len(self.primary_signatures)
        verified_count = sum(
            1 for s in res.symbols.values()
            if s.name in self.primary_signatures and s.confidence.allow_read
        )
        res.compatibility_pct = round(100.0 * verified_count / max(1, total_expected), 1)
        if persist_to_db:
            self.db.record_validation_run(
                fp.build_id,
                res.compatibility_pct,
                {
                    "resolved": len(res.symbols),
                    "unresolved": res.unresolved_symbols,
                    "offsets": len(res.offsets),
                    "invariants_passed": res.invariants_passed,
                },
            )
        return res

    def recover_symbol_from_candidates(
        self,
        symbol_name: str,
        candidate_rvas: list[int],
        reference_fingerprint: dict[str, Any],
    ) -> Optional[ResolvedSymbol]:
        """Stage 3 semantic recovery: rank candidate RVAs against a stored semantic fingerprint and evolve AOB."""
        best_rva = 0
        best_sim = -1.0
        for rva in candidate_rvas:
            insns = self.analyzer.decode_function(rva)
            if not insns:
                continue
            sim = fingerprint_similarity(reference_fingerprint, extract_semantic_fingerprint(rva, insns))
            if sim > best_sim:
                best_sim = sim
                best_rva = rva

        if best_rva == 0 or best_sim < 0.70:
            return None

        evolved = evolve_signature_for_rva(self.analyzer.text, self.analyzer.text_rva, best_rva)
        ev: dict[str, float] = {
            "semantic_match": round(50.0 * best_sim, 2),
            "call_graph_context": 25.0,
        }
        if evolved is not None:
            ev["unique_aob"] = 20.0
        conf = evaluate_confidence(symbol_name, ev)
        return ResolvedSymbol(
            name=symbol_name,
            rva=best_rva,
            pattern=evolved.pattern if evolved else "",
            source="semantic_recovery",
            is_hook=(symbol_name in HOOK_SYMBOLS),
            confidence=conf,
            semantic_similarity=best_sim,
        )

