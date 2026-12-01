"""Comprehensive End-to-End Verification Suite for Orion Platform v3 (All 8 Pillars)."""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import pefile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from toolchain.platform import (
    Orion3D,
    OrionDataPatcher,
    OrionEntities,
    OrionEnvironment,
    OrionInventory,
    OrionLoader,
    OrionModPlugin,
    OrionPersist,
    OrionWorldInteract,
    ConstructState,
    EnvironmentModifiers,
    MachineDefinition,
    PlanetAddress,
    PlanetEnvironmentSnapshot,
    ProductSpec,
    build_platform_showcase_ui,
)
from toolchain.ui_tokens.ui_previewer import render_mxml_preview


def test_p0_orion_core_dll_exports() -> None:
    dll = ROOT / "runtime" / "OrionCore.dll"
    assert dll.exists(), "OrionCore.dll missing"
    pe = pefile.PE(str(dll), fast_load=True)
    pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_EXPORT"]])
    exports = {s.name.decode() for s in pe.DIRECTORY_ENTRY_EXPORT.symbols if s.name}
    required = {
        "Orion_Init", "Orion_Shutdown", "Orion_RegisterNativeLayer", "Orion_SetLayerVisible",
        "Orion_SetLayerText", "Orion_RegisterHotkey", "Orion_ConsumeHotkey",
        "Orion_RegisterButton", "Orion_ConsumeButtonClicks", "Orion_PlaySound", "Orion_StopSound",
        "Orion_AttachLayerToFrontendPage", "Orion_SetElementVisible", "Orion_SetElementWidthPct",
        "Orion_SetElementPosPct", "Orion_PlayNativeSFX", "Orion_GetFrontendState", "Orion_GetActiveFrontendPage",
    }
    missing = required - exports
    assert not missing, f"Missing DLL exports: {missing}"
    print(f"[PASS] OrionCore.dll v3 exports verified ({len(exports)} total)")


def test_p1_p5_loader_universe_persist_inventory(tmp: Path) -> None:
    db_file = tmp / "slot_test.db"
    persist = OrionPersist(save_slot=99, db_path=db_file)
    inv = OrionInventory(mock_items={"CARBON": 500, "NITROGEN": 250, "FERRITE": 400})
    loader = OrionLoader(persist=persist, inventory=inv)

    events: list[str] = []

    class DemoPlugin(OrionModPlugin):
        mod_id = "demo_mod"
        def on_boot(self, ctx): events.append("boot")
        def on_planet_enter(self, ctx, planet): events.append(f"enter:{planet.planet_id}")
        def on_planet_exit(self, ctx, planet): events.append(f"exit:{planet.planet_id}")
        def on_tick(self, ctx, dt): events.append(f"tick:{dt:.1f}")

    loader.register_plugin(DemoPlugin())
    loader.boot()
    p1 = PlanetAddress(galaxy=0, voxel_x=12, voxel_y=-4, voxel_z=88, solar_system=0x14A, planet_index=2)
    p2 = PlanetAddress(galaxy=0, voxel_x=12, voxel_y=-4, voxel_z=88, solar_system=0x14A, planet_index=3)
    loader.set_planet(p1)
    loader.tick(0.5)
    loader.set_planet(p2)
    assert events == ["boot", f"enter:{p1.planet_id}", "tick:0.5", f"exit:{p1.planet_id}", f"enter:{p2.planet_id}"]

    # Test real resource deduction & project offline catch-up
    assert inv.consume_items({"CARBON": 100, "NITROGEN": 50})
    assert inv.get_item_count("CARBON") == 400
    inv.give_item("OXYGEN", 120)
    assert inv.get_item_count("OXYGEN") == 120

    persist.upsert_project("prj_1", "planetary_eng", p1.planet_id, "AtmosphericPurification", "Active", 20.0, 0.0, 2.0)
    completed = persist.advance_active_projects("planetary_eng", p1.planet_id, delta_sec=50.0)
    assert len(completed) == 1 and completed[0]["state"] == "Completed" and completed[0]["progress"] == 100.0
    persist.close()
    print("[PASS] Pilar 1 & 5: OrionLoader, UniverseAddress, SQLite Persist + Offline Catch-Up, OrionInventory")


def test_p2_p3_data_patcher_and_world_interact(tmp: Path) -> None:
    patcher = OrionDataPatcher(work_dir=tmp / "patcher")
    patcher.register_localization("ORION_PLANETARY_CORE_NAME", "Núcleo Planetário", "Planetary Core")
    patcher.register_localization("ORION_GENESIS_CORE_NAME", "Núcleo Genesis", "Genesis Core")
    patcher.register_product(ProductSpec(
        product_id="ORION_GENCORE",
        name_key="ORION_GENESIS_CORE_NAME",
        subtitle_key="ORION_GENESIS_CORE_NAME",
        desc_key="ORION_GENESIS_CORE_NAME",
        icon_dds="TEXTURES/UI/FRONTEND/ICONS/CURRENCY.NANITES.DDS",
        base_value=25000,
    ))
    out_mod = tmp / "out_mod"
    built = patcher.build_all(out_mod)
    assert built["localization"] and built["localization"].exists() and built["localization"].stat().st_size > 100
    assert built["products"] and built["products"].exists() and built["products"].stat().st_size > 10000

    # Test Pilar 3: World machines, base power, and E-key interaction routing
    persist = OrionPersist(save_slot=98, db_path=tmp / "world.db")
    world = OrionWorldInteract(persist)
    interacted: list[str] = []
    world.register_machine_type(MachineDefinition(
        machine_type="PlanetaryCore",
        display_name="Planetary Core",
        interaction_id="ORION_INT_PCORE",
        power_draw_kp=120.0,
        on_interact=lambda m: interacted.append(m["machine_uuid"]),
    ))
    world.set_planet_power_supply("G0_P1", 300.0)
    muuid = world.place_machine("planetary_eng", "PlanetaryCore", "G0_P1", (10.0, 2.0, -5.0))
    pwr = world.get_planet_power_state("planetary_eng", "G0_P1")
    assert pwr.is_powered and pwr.net_kp == 180.0
    hit = world.handle_interaction("planetary_eng", "ORION_INT_PCORE", "G0_P1", (10.2, 2.0, -4.9))
    assert hit is not None and hit["machine_uuid"] == muuid and interacted == [muuid]
    persist.close()
    print(f"[PASS] Pilar 2 & 3: OrionDataPatcher real MBIN round-trip (loc={built['localization'].stat().st_size}B, prod={built['products'].stat().st_size}B) + OrionWorldInteract")


def test_p4_ui_kit_and_preview(tmp: Path) -> None:
    mxml_path, mbin_path = build_platform_showcase_ui(tmp / "ui_out")
    assert mxml_path.exists() and mbin_path.exists() and mbin_path.stat().st_size > 2000
    preview_png = tmp / "orion_showcase_preview.png"
    render_mxml_preview(mxml_path, preview_png)
    assert preview_png.exists() and preview_png.stat().st_size > 10000
    print(f"[PASS] Pilar 4: OrionUI v2 compiled ({mbin_path.stat().st_size}B) & rendered showcase PNG ({preview_png.stat().st_size}B)")


def test_p6_p7_environment_and_entities(tmp: Path) -> None:
    persist = OrionPersist(save_slot=97, db_path=tmp / "sim.db")
    env = OrionEnvironment(persist)
    env.set_simulated_baseline("G0_TOXIC", PlanetEnvironmentSnapshot(
        temperature_c=-65.0, toxicity=80.0, radiation=10.0, atmosphere_density=0.7, weather_stability=0.2, storm_active=True
    ))
    env.set_modifiers("planetary_eng", "G0_TOXIC", EnvironmentModifiers(
        temp_offset_c=85.0, toxicity_reduction=0.75, storm_suppression=0.95, atmosphere_delta=0.3
    ))
    eff = env.apply_live_overrides("planetary_eng", "G0_TOXIC")
    assert eff.temperature_c == 20.0 and eff.toxicity == 20.0 and eff.storm_active is False and eff.atmosphere_density == 1.0

    # Test Pilar 7: Artificial Megafauna FSM + Energy + Anti-Duplication
    ents = OrionEntities(persist)
    mined = []
    ents.register_job_handler("mine_copper", lambda spec, dt: mined.append(dt))
    c = ents.create_construct("megafauna", "Excavator", "0xABCD1234", "G0_TOXIC", (0.0, 0.0, 0.0), scale=2.5, max_energy=100.0)
    ents.command(c.entity_uuid, ConstructState.FOLLOWING)
    ents.tick_entity(c.entity_uuid, dt=2.0, player_pos=(30.0, 0.0, 0.0))
    assert c.pos[0] > 10.0
    ents.command(c.entity_uuid, ConstructState.WORKING, job="mine_copper")
    ents.tick_entity(c.entity_uuid, dt=75.0)  # Drains energy below 15 -> next tick auto-returns!
    ents.tick_entity(c.entity_uuid, dt=1.0)
    assert c.state == ConstructState.RETURNING and len(mined) == 1
    # Travel home -> Charging -> back to Working
    for _ in range(10):
        ents.tick_entity(c.entity_uuid, dt=2.0)
    assert c.state in (ConstructState.CHARGING, ConstructState.WORKING)
    # Reload check: zero duplication!
    restored = ents.restore_planet_entities("megafauna", "G0_TOXIC")
    assert len(restored) == 1 and restored[0].entity_uuid == c.entity_uuid
    persist.close()
    print("[PASS] Pilar 6 & 7: OrionEnvironment terraforming overrides + OrionEntities FSM & anti-duplication")


def test_p8_orion_3d(tmp: Path) -> None:
    patcher = OrionDataPatcher(work_dir=tmp / "p3d")
    a3d = Orion3D(patcher)
    info = a3d.inspect_shaders_pak(limit=5)
    assert info["exists"] and info["count"] > 0
    holo_mbin = a3d.create_hologram_material(tmp / "p3d_out", "ORION_HOLO_CYAN", tint_rgba=(0.1, 0.9, 1.0, 0.85))
    assert holo_mbin.exists() and holo_mbin.stat().st_size > 200
    print(f"[PASS] Pilar 8: Orion3D shaders_pak={info['count']} entries ({info['pak_size_mb']} MB), hologram MATERIAL.MBIN compiled ({holo_mbin.stat().st_size}B)")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="orion_v3_test_") as td:
        tmp = Path(td)
        test_p0_orion_core_dll_exports()
        test_p1_p5_loader_universe_persist_inventory(tmp)
        test_p2_p3_data_patcher_and_world_interact(tmp)
        test_p4_ui_kit_and_preview(tmp)
        test_p6_p7_environment_and_entities(tmp)
        test_p8_orion_3d(tmp)
    print("\nALL 8 PILLARS PASSED END-TO-END VERIFICATION!")
    return 0


class TestOrionPlatformSuite(unittest.TestCase):
    def test_all_platform_pillars(self) -> None:
        from toolchain.ui_tokens.config import RE_DB_PATH, detect_nms_game_dir

        with tempfile.TemporaryDirectory(prefix="orion_v3_test_") as td:
            tmp = Path(td)
            test_p0_orion_core_dll_exports()
            test_p1_p5_loader_universe_persist_inventory(tmp)
            if RE_DB_PATH.exists():
                test_p2_p3_data_patcher_and_world_interact(tmp)
            test_p4_ui_kit_and_preview(tmp)
            test_p6_p7_environment_and_entities(tmp)
            if detect_nms_game_dir() is not None and RE_DB_PATH.exists():
                test_p8_orion_3d(tmp)


if __name__ == "__main__":
    raise SystemExit(main())


