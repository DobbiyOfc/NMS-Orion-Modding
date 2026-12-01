"""Orion Update Autopilot — Zero-Recompile Adaptive Reflection & Cache Publisher (v5.0).

Usage:
  python -m orion_reflect.autopilot
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Optional

from toolchain.ui_tokens.config import ORION_ROOT, REFLECT_CACHE_PATH
from toolchain.reflect.analyzer.binary_analyzer import BinaryAnalyzer
from toolchain.reflect.knowledge.database import KnowledgeDatabase
from toolchain.reflect.learning.historical_comparison import diff_build_caches
from toolchain.reflect.reflect import OrionReflect, SCHEMA_VERSION
from toolchain.reflect.reports.update_report import generate_update_report
from toolchain.reflect.resolver.adaptive_resolver import AdaptiveResolutionResult, AdaptiveResolver

CURRENT_CACHE_DIR = ORION_ROOT / "toolchain" / "reflect" / "cache" / "current"
HISTORICAL_CACHE_DIR = ORION_ROOT / "toolchain" / "reflect" / "cache" / "historical"
REPORTS_DIR = ORION_ROOT / "toolchain" / "reflect" / "reports"


def write_native_ini_cache(res: AdaptiveResolutionResult, ini_path: Path) -> Path:
    """Write a flat, zero-dependency key=value cache consumed by OrionCore.dll v5.0."""
    lines = [
        f"schema_version={SCHEMA_VERSION}",
        f"build_id={res.fingerprint.build_id}",
        f"pe_timestamp={res.fingerprint.pe_timestamp}",
        f"image_size=0x{res.fingerprint.image_size:X}",
        f"text_hash={res.fingerprint.text_hash}",
    ]
    for sym in sorted(res.symbols.values(), key=lambda s: s.name):
        lines.append(f"rva.{sym.name}=0x{sym.rva:X}:{int(round(sym.confidence.score))}")
    for key, off in sorted(res.offsets.items()):
        conf = res.offset_confidences.get(key)
        score = int(round(conf.score)) if conf else 0
        lines.append(f"off.{key}=0x{off:X}:{score}")
    ini_path.parent.mkdir(parents=True, exist_ok=True)
    ini_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return ini_path


def run_autopilot(
    exe_path: Optional[Path] = None,
    *,
    db_path: Optional[Path] = None,
    current_dir: Path = CURRENT_CACHE_DIR,
    historical_dir: Path = HISTORICAL_CACHE_DIR,
    reports_dir: Path = REPORTS_DIR,
) -> dict[str, Any]:
    """Run full adaptive analysis, persist knowledge, update caches, and generate reports."""
    analyzer = BinaryAnalyzer(exe_path)
    db = KnowledgeDatabase(db_path) if db_path else KnowledgeDatabase()
    resolver = AdaptiveResolver(analyzer, db)
    res = resolver.resolve_all(persist_to_db=True)

    # Load previous current cache for historical diffing & SignatureGate verification
    current_json = Path(current_dir) / "orion_reflect_cache.json"
    prev_cache = json.loads(current_json.read_text(encoding="utf-8")) if current_json.exists() else None
    prev_sigs = prev_cache.get("rva_signatures", {}) if isinstance(prev_cache, dict) else {}

    # Run SignatureGate on all resolved symbols using iced-x86
    from toolchain.reflect.scanners.batch_discover import infer_x64_signature
    from toolchain.reflect.validation.signature_gate import diff_globals_caches, verify_signature_contract

    rva_signatures: dict[str, Any] = {}
    signature_checks: dict[str, Any] = {}
    rva_conf_dict = {k: v.confidence.to_dict() for k, v in sorted(res.symbols.items())}
    for sym_name, sym in sorted(res.symbols.items()):
        off = sym.rva - analyzer.text_rva
        if 0 <= off < len(analyzer.text):
            sig = infer_x64_signature(analyzer.text[off : off + 256], sym.rva)
            rva_signatures[sym_name] = sig
            prev_entry = prev_sigs.get(sym_name, {})
            chk = verify_signature_contract(
                sym_name,
                tuple(prev_entry.get("args", ())),
                tuple(sig.get("args", ())),
                prev_size=int(prev_entry.get("instr_count", 0)),
                curr_size=int(sig.get("instr_count", 0)),
            )
            signature_checks[sym_name] = {"passed": chk.passed, "reason": chk.reason}
            if not chk.passed and sym_name in rva_conf_dict:
                rva_conf_dict[sym_name]["score"] = min(float(rva_conf_dict[sym_name].get("score", 0.0)), 75.0)
                rva_conf_dict[sym_name]["allow_hook"] = False
                rva_conf_dict[sym_name]["tier"] = "EXPERIMENTAL"

    ui_cats = OrionReflect()._index_ui_categories()
    cache_payload: dict[str, Any] = {
        "schema_version": "5.0.0",
        "build_id": res.fingerprint.build_id,
        "exe_size": res.fingerprint.exe_size,
        "image_size": res.fingerprint.image_size,
        "timestamp_hex": res.fingerprint.pe_timestamp,
        "text_hash": res.fingerprint.text_hash,
        "compatibility_pct": res.compatibility_pct,
        "rvas": {k: f"0x{v.rva:X}" for k, v in sorted(res.symbols.items())},
        "rva_confidence": rva_conf_dict,
        "rva_signatures": rva_signatures,
        "signature_checks": signature_checks,
        "offsets": {k: f"0x{v:X}" for k, v in sorted(res.offsets.items())},
        "offset_confidence": {k: v.to_dict() for k, v in sorted(res.offset_confidences.items())},
        "ui_categories": ui_cats,
    }

    Path(current_dir).mkdir(parents=True, exist_ok=True)
    Path(historical_dir).mkdir(parents=True, exist_ok=True)

    current_json.write_text(json.dumps(cache_payload, indent=2), encoding="utf-8")
    # Keep v4.0 default cache path synchronized for backward compatibility
    REFLECT_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    REFLECT_CACHE_PATH.write_text(json.dumps(cache_payload, indent=2), encoding="utf-8")

    hist_json = Path(historical_dir) / f"{res.fingerprint.build_id}.json"
    hist_json.write_text(json.dumps(cache_payload, indent=2), encoding="utf-8")

    ini_path = write_native_ini_cache(res, Path(current_dir) / "orion_reflect_cache.ini")

    # Refresh Live Globals cache & regenerate IDE .pyi stubs + _generated_api.py on every autopilot run
    try:
        from toolchain.reflect.symbols.api_generator import generate_typed_api
        from toolchain.reflect.symbols.pack_loader import SymbolPackLoader
        from toolchain.reflect.symbols.stub_generator import generate_luau_struct_types, generate_pyi_stubs

        loader = SymbolPackLoader(cache_path=current_json)
        if analyzer.exe_path and Path(analyzer.exe_path).exists():
            loader.refresh_globals_cache(analyzer.exe_path)
        reg = loader.load_registry()
        generate_pyi_stubs(reg)
        generate_luau_struct_types()
        generate_typed_api(reg)
    except Exception as exc:
        import sys
        print(f"[OrionReflect] Warning: failed to regenerate typed API/stubs: {exc}", file=sys.stderr)

    hdiff = diff_build_caches(prev_cache, cache_payload) if prev_cache else None
    json_rep, md_rep, report = generate_update_report(res, Path(reports_dir), historical_diff=hdiff)
    return {
        "result": res,
        "report": report,
        "current_json": str(current_json),
        "current_ini": str(ini_path),
        "historical_json": str(hist_json),
        "report_json": str(json_rep),
        "report_md": str(md_rep),
    }


if __name__ == "__main__":
    out = run_autopilot()
    rep = out["report"]
    print(f"[Orion Update Autopilot v5.0] Build {rep['build_id']} ({rep['pe_timestamp']})")
    print(f"  Compatibility: {rep['compatibility_pct']}% | Symbols: {rep['symbols_resolved']} | Offsets: {rep['offsets_derived']} | Invariants: {rep['invariants_passed']}")
    for dom, st in rep["domains"].items():
        print(f"    - {dom:<22}: {st}")
    print(f"  Native cache: {out['current_ini']}")
    print(f"  Report:       {out['report_md']}")


