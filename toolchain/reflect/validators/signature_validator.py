"""Validates AOB signature uniqueness and required symbol coverage."""

from __future__ import annotations

from dataclasses import dataclass, field


REQUIRED_SYMBOLS: tuple[str, ...] = (
    "IsOnPlanet",
    "AwardUnits",
    "AwardNanites",
    "SimpleInteract_DoAction",
    "ShipOwnership_UpdateMeshRefresh",
    "FrontendUpdateRender",
    "NGuiLoadFromMetadata",
    "gApplication",
)


@dataclass
class ValidationResult:
    valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def validate_signatures(rvas: dict[str, int], hit_counts: dict[str, int] | None = None) -> ValidationResult:
    """Validate that all required symbols resolved uniquely."""
    errors: list[str] = []
    warnings: list[str] = []

    for sym in REQUIRED_SYMBOLS:
        if sym not in rvas or rvas[sym] <= 0:
            errors.append(f"Missing required symbol RVA: {sym}")

    if hit_counts:
        for sym, count in hit_counts.items():
            if count == 0:
                errors.append(f"Signature {sym} returned 0 hits")
            elif count > 1:
                warnings.append(f"Signature {sym} returned {count} hits (expected 1)")

    return ValidationResult(valid=len(errors) == 0, errors=errors, warnings=warnings)
