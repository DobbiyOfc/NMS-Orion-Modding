"""Validates derived struct offsets against structural invariants."""

from __future__ import annotations

from toolchain.reflect.validators.signature_validator import ValidationResult

REQUIRED_OFFSETS: tuple[str, ...] = (
    "gapp_player_env",
    "gapp_player_state",
    "pe_location",
    "ps_units",
    "ps_nanites",
    "ps_location",
)


def validate_offsets(offsets: dict[str, int]) -> ValidationResult:
    """Check presence and structural plausibility of derived offsets."""
    errors: list[str] = []
    warnings: list[str] = []

    for key in REQUIRED_OFFSETS:
        if key not in offsets or offsets[key] <= 0:
            errors.append(f"Missing or zero offset: {key}")

    if "ps_units" in offsets and "ps_nanites" in offsets:
        if offsets["ps_nanites"] - offsets["ps_units"] != 4:
            errors.append(
                f"Unexpected gap between ps_units (0x{offsets['ps_units']:X}) "
                f"and ps_nanites (0x{offsets['ps_nanites']:X}); expected 4 bytes"
            )

    if "ps_location" in offsets and "ps_units" in offsets:
        gap = offsets["ps_units"] - offsets["ps_location"]
        if gap < 0x18 or gap > 0x200:
            warnings.append(f"Unusual gap between ps_location and ps_units: 0x{gap:X}")

    return ValidationResult(valid=len(errors) == 0, errors=errors, warnings=warnings)

