"""Structural Invariant Checker — Cross-validates derived offsets against known layout laws (v4.8)."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class InvariantReport:
    passed: bool
    checks_passed: list[str] = field(default_factory=list)
    violations: list[str] = field(default_factory=list)


def check_struct_invariants(offsets: dict[str, int]) -> InvariantReport:
    """Verify structural invariants across derived offsets; flag any contradiction."""
    passed: list[str] = []
    violations: list[str] = []

    def check(name: str, cond: bool, msg: str) -> None:
        if cond:
            passed.append(name)
        else:
            violations.append(msg)

    if "ps_units" in offsets and "ps_nanites" in offsets:
        check(
            "ps_units_nanites_adjacent",
            offsets["ps_nanites"] - offsets["ps_units"] == 4,
            f"Expected ps_nanites - ps_units == 4, got {offsets['ps_nanites'] - offsets['ps_units']}",
        )
    if "ps_nanites" in offsets and "ps_specials" in offsets:
        check(
            "ps_nanites_specials_adjacent",
            offsets["ps_specials"] - offsets["ps_nanites"] == 4,
            f"Expected ps_specials - ps_nanites == 4, got {offsets['ps_specials'] - offsets['ps_nanites']}",
        )
    if "ps_shield" in offsets and "ps_health" in offsets and "ps_ship_health" in offsets and "ps_units" in offsets:
        check(
            "ps_vitals_contiguous",
            offsets["ps_health"] - offsets["ps_shield"] == 4
            and offsets["ps_ship_health"] - offsets["ps_health"] == 4
            and offsets["ps_units"] - offsets["ps_ship_health"] == 4,
            "Player vitals (shield, health, ship_health, units) are not contiguous 4-byte fields",
        )
    if "ps_location" in offsets and "ps_units" in offsets:
        gap = offsets["ps_units"] - offsets["ps_location"]
        check(
            "ps_location_before_units",
            0x18 <= gap <= 0x200,
            f"Unexpected gap between ps_location and ps_units: 0x{gap:X}",
        )
    if "gapp_player_env" in offsets:
        check(
            "gapp_player_env_range",
            0x10000 <= offsets["gapp_player_env"] <= 0x2000000,
            f"gapp_player_env out of plausible range: 0x{offsets['gapp_player_env']:X}",
        )
    if "gapp_player_state" in offsets:
        check(
            "gapp_player_state_range",
            0x100 <= offsets["gapp_player_state"] <= 0x2000000,
            f"gapp_player_state out of plausible range: 0x{offsets['gapp_player_state']:X}",
        )

    return InvariantReport(passed=(len(violations) == 0), checks_passed=passed, violations=violations)
