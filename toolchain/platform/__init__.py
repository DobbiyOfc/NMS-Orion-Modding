"""Orion Platform v3 — Universal No Man's Sky Complex Modding SDK."""

from .orion_3d import Orion3D
from .data_patcher import OrionDataPatcher, BuildableMachineSpec, LocalizationEntry, ProductSpec
from .entities import OrionEntities, ConstructSpec, ConstructState
from .environment import OrionEnvironment, EnvironmentModifiers, PlanetEnvironmentSnapshot
from .inventory import OrionInventory, InventoryItem
from .loader import OrionContext, OrionEventBus, OrionLoader, OrionModPlugin
from .persist import OrionPersist
from .ui_kit import PALETTE, OrionScreenBuilder, Hitbox, build_platform_showcase_ui
from .universe import PlanetAddress
from .world_interact import OrionWorldInteract, BasePowerState, MachineDefinition

_LAZY_REFLECT_EXPORTS = {"OrionReflect", "classify_ui_page", "UI_PAGE_CLASSIFIERS"}


def __getattr__(name: str):
    if name in _LAZY_REFLECT_EXPORTS:
        from . import reflect as _reflect

        return getattr(_reflect, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

__all__ = [
    "Orion3D",
    "OrionContext",
    "OrionDataPatcher",
    "OrionEntities",
    "OrionEnvironment",
    "OrionEventBus",
    "OrionInventory",
    "OrionLoader",
    "OrionModPlugin",
    "OrionPersist",
    "OrionScreenBuilder",
    "OrionWorldInteract",
    "BasePowerState",
    "BuildableMachineSpec",
    "ConstructSpec",
    "ConstructState",
    "EnvironmentModifiers",
    "Hitbox",
    "InventoryItem",
    "LocalizationEntry",
    "MachineDefinition",
    "PALETTE",
    "PlanetAddress",
    "PlanetEnvironmentSnapshot",
    "ProductSpec",
    "build_platform_showcase_ui",
]
