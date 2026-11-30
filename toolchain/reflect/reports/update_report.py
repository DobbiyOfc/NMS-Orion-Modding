"""Update Autopilot Report Generator — Markdown & JSON compatibility reports (v5.0)."""

from __future__ import annotations

import datetime
import json
from pathlib import Path
from typing import Any

from toolchain.reflect.resolver.adaptive_resolver import AdaptiveResolutionResult


def build_domain_matrix(res: AdaptiveResolutionResult) -> dict[str, str]:
    """Compute per-domain compatibility status from resolved symbols and offsets."""
    syms = res.symbols
    offs = res.offset_confidences

    def sym_ok(name: str, *, require_hook: bool = False) -> bool:
        s = syms.get(name)
        if not s:
            return False
        return s.confidence.allow_hook if require_hook else s.confidence.allow_read

    def off_ok(name: str) -> bool:
        c = offs.get(name)
        return bool(c and c.allow_read)

    return {
        "Player State": "VERIFIED" if (sym_ok("gApplication") and off_ok("gapp_player_state") and off_ok("ps_units") and off_ok("ps_nanites")) else "NEEDS_INVESTIGATION",
        "Environment State": "VERIFIED" if (sym_ok("IsOnPlanet") and off_ok("gapp_player_env") and off_ok("pe_location")) else "NEEDS_INVESTIGATION",
        "Universe Address": "VERIFIED" if (off_ok("ps_location") and res.invariants_passed) else "NEEDS_INVESTIGATION",
        "UI Tracker": "VERIFIED" if (sym_ok("NGuiLoadFromMetadata", require_hook=True) and sym_ok("FrontendUpdateRender", require_hook=True)) else "DISABLED_SAFELY",
        "World Interact Hook": "VERIFIED" if sym_ok("SimpleInteract_DoAction", require_hook=True) else "DISABLED_SAFELY",
        "Ship Ownership Hook": "VERIFIED" if (sym_ok("ShipOwnership_UpdateMeshRefresh", require_hook=True) and off_ok("ship_refresh_flag")) else "DISABLED_SAFELY",
    }


def generate_update_report(
    res: AdaptiveResolutionResult,
    out_dir: Path,
    *,
    historical_diff: dict[str, Any] | None = None,
) -> tuple[Path, Path, dict[str, Any]]:
    """Write JSON and Markdown Update Autopilot reports."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    domains = build_domain_matrix(res)
    hooks_disabled = [
        s.name for s in res.symbols.values()
        if s.is_hook and not s.confidence.allow_hook
    ] + [name for name in res.unresolved_symbols]

    report_dict: dict[str, Any] = {
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "build_id": res.fingerprint.build_id,
        "pe_timestamp": res.fingerprint.pe_timestamp,
        "image_size": f"0x{res.fingerprint.image_size:X}",
        "text_hash": res.fingerprint.text_hash,
        "compatibility_pct": res.compatibility_pct,
        "domains": domains,
        "symbols_resolved": len(res.symbols),
        "symbols_unresolved": res.unresolved_symbols,
        "offsets_derived": len(res.offsets),
        "invariants_passed": res.invariants_passed,
        "invariant_violations": res.invariant_violations,
        "hooks_disabled_safely": sorted(set(hooks_disabled)),
        "historical_diff": historical_diff,
    }

    json_path = out_dir / "last_update_report.json"
    json_path.write_text(json.dumps(report_dict, indent=2), encoding="utf-8")

    lines = [
        f"# Orion Update Autopilot Report — `{res.fingerprint.build_id}`",
        "",
        f"- **Generated:** `{report_dict['generated_at']}`",
        f"- **PE Timestamp:** `{res.fingerprint.pe_timestamp}` | **Image Size:** `{report_dict['image_size']}` | **`.text` Hash:** `{res.fingerprint.text_hash}`",
        f"- **Overall Compatibility:** **{res.compatibility_pct}%**",
        "",
        "## Domain Status",
        "",
        "| Domain | Status |",
        "|---|---|",
    ]
    for dom, st in domains.items():
        lines.append(f"| {dom} | `{st}` |")

    lines += [
        "",
        "## Resolved Symbols & Confidence",
        "",
        "| Symbol | RVA | Source | Confidence | Tier | Hook Allowed |",
        "|---|---|---|---|---|---|",
    ]
    for sym in sorted(res.symbols.values(), key=lambda x: x.name):
        lines.append(
            f"| `{sym.name}` | `0x{sym.rva:X}` | `{sym.source}` | `{sym.confidence.score}` | `{sym.confidence.tier.value}` | `{sym.confidence.allow_hook}` |"
        )

    if res.unresolved_symbols:
        lines += ["", "## Unresolved Symbols (Require Investigation)", ""]
        for u in res.unresolved_symbols:
            lines.append(f"- `{u}`")

    md_path = out_dir / "last_update_report.md"
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return json_path, md_path, report_dict

