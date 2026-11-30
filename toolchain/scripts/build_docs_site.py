"""Complete Roblox-Style 3-Column Developer Documentation Generator (`toolchain/scripts/build_docs_site.py`).

Generates `docs/site/index.html` for the Orion NLM Engine API Reference:
  - Compact left sidebar with `Search reference` + collapsible sections
  - Topbar with 1-click "Atualizar Engine API" button (talks to `docs_server.py` to run
    Autopilot, Globals, RTTI, XRefs, 14 Space POI Families, and rebuild the site live)
  - Overview tabs: Domains, Live Globals, RTTI Classes, XRef Functions, Space POIs (14),
    Snapshots, Events, Libraries
"""

from __future__ import annotations

import html
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from toolchain.reflect.symbols.pack_loader import SymbolPackLoader
from toolchain.reflect.scanners.space_poi_mapper import POI_CACHE_PATH, run_space_poi_mapper
from toolchain.ui_tokens.config import detect_nms_game_dir

SITE_OUT_PATH = ROOT / "docs" / "WebDocApi" / "index.html"
SITE_DATA_DIR = ROOT / "docs" / "WebDocApi" / "data"
CACHE_DIR = ROOT / "toolchain" / "reflect" / "cache"
RAW_CANDIDATES_PATH = CACHE_DIR / "raw_candidates.json"
NAMED_CANDIDATES_PATH = CACHE_DIR / "named_candidates.json"
XREF_FUNCTIONS_PATH = CACHE_DIR / "xref_functions.json"
REFLECT_CACHE_PATH = CACHE_DIR / "orion_reflect_cache.json"
MBIN_SCHEMAS_PATH = ROOT / "toolchain" / "mbin" / "cache" / "mbin_schemas.json"
TEXUI_CATALOG_PATH = ROOT / "toolchain" / "ui_tokens" / "texui_catalog.json"
DESIGN_TOKENS_PATH = ROOT / "toolchain" / "ui_tokens" / "nms_design_tokens.json"
DOCS_MD_DIR = ROOT / "docs"

EVENT_SCHEMAS_V2: dict[str, list[str]] = {
    "UI_OPEN": ["page", "category"],
    "UI_CLOSE": ["category", "page"],
    "UI_CHANGED": ["old_category", "new_category", "page"],
    "SHIP_CHANGED": ["units_spent", "ui_category"],
    "SHIP_PURCHASED": ["units_spent", "ui_category"],
    "WORLD_INTERACT": ["tag"],
    "UNITS_CHANGED": ["old", "new", "delta"],
    "NANITES_CHANGED": ["old", "new", "delta"],
    "LOCATION_CHANGED": ["old_code", "new_code", "location"],
    "STORM_STARTED": ["temp_c"],
    "STORM_ENDED": ["temp_c"],
    "PLANET_CHANGED": ["old_planet", "new_planet"],
    "GALAXY_CHANGED": ["old_galaxy", "new_galaxy"],
    "WORLD_LOADED": ["address", "galaxy", "planet_index"],
    "WORLD_UNLOADED": [],
    "DYN_HOOK": ["hook", "raw"],
    "ACTOR_SPAWNED": ["id", "role"],
    "ACTOR_DIED": ["id"],
}

CAPABILITY_BITS_V2: dict[str, int] = {
    "NGUI_NATIVE": 0,
    "INPUT_CURSOR": 1,
    "FRONTEND_UI_TRACKER": 2,
    "LIVE_ENVIRONMENT": 3,
    "LIVE_PLAYER_STATE": 4,
    "WORLD_INTERACT_E": 5,
    "SHIP_OWNERSHIP_EVENTS": 6,
    "WWISE_NATIVE_SFX": 7,
    "MINIAUDIO_CUSTOM_WAV": 8,
    "UNIVERSAL_MICROKERNEL": 9,
    "VULKAN_OVERLAY": 10,
    "SPATIAL_AUDIO_3D": 11,
}

CURATED_RECIPES: dict[str, list[dict[str, str]]] = {
    "player": [
        {"name": "player.heal", "params": "enabled=true, amount=100", "ret": "boolean", "desc": "Sets player health directly via orion.domains.recipe."},
        {"name": "player.recharge_shield", "params": "enabled=true, amount=100", "ret": "boolean", "desc": "Sets player shield directly."},
        {"name": "player.super_jetpack", "params": "enabled=true", "ret": "boolean", "desc": "Applies/restores super_jetpack live globals preset."},
        {"name": "player.run_speed", "params": "enabled=true, speed=16.0", "ret": "boolean", "desc": "Adjusts GroundRunSpeed in GcPlayerGlobals."},
    ],
    "ship": [
        {"name": "ship.boost_mode", "params": "enabled=true", "ret": "boolean", "desc": "Boosts LandingMaxSpeed and ShieldRechargeRate."},
        {"name": "ship.hover_takeoff", "params": "enabled=true, height=60.0", "ret": "boolean", "desc": "Adjusts HoverTakeoffHeight in GcSpaceshipGlobals."},
    ],
    "multitool": [
        {"name": "multitool.instant_scan", "params": "enabled=true", "ret": "boolean", "desc": "Reduces BinocTimeBeforeScan / BinocScanTime / BinocCreatureScanTime."},
        {"name": "multitool.no_tech_damage", "params": "enabled=true", "ret": "boolean", "desc": "Zeroes hard-mode technology damage percentages."},
    ],
    "combat": [
        {"name": "combat.peaceful_sentinels", "params": "enabled=true", "ret": "boolean", "desc": "Sets AggressiveSentinelProbability to 0.0."},
    ],
    "building": [
        {"name": "building.free_build", "params": "enabled=true", "ret": "boolean", "desc": "Applies free_build live globals preset."},
    ],
    "inventory": [
        {"name": "inventory.allow_sorting", "params": "enabled=true", "ret": "boolean", "desc": "Toggles AllowInventorySorting in GcUIGlobals."},
    ],
    "camera": [
        {"name": "camera.fov", "params": "enabled=true, fov=95.0", "ret": "boolean", "desc": "Adjusts FirstPersonFoV in GcCameraGlobals."},
    ],
}


def _categorize_struct(name: str) -> str:
    n = name.lower()
    if "global" in n:
        return "Globals"
    if "spacepoi" in n or "solarsystem" in n or "galaxy" in n or "star" in n or "asteroid" in n or "pulseencounter" in n:
        return "Space & POIs"
    if "spaceship" in n or "ship" in n or "freighter" in n or "frigate" in n or "fleet" in n or "squadron" in n:
        return "Ships & Fleet"
    if "player" in n or "jetpack" in n or "suit" in n or "character" in n or "vehicle" in n or "exocraft" in n:
        return "Player & Suit"
    if "product" in n or "substance" in n or "technology" in n or "recipe" in n or "inventory" in n or "trade" in n or "reality" in n or "reward" in n or "proceduraltech" in n:
        return "Items, Tech & Economy"
    if "planet" in n or "biome" in n or "weather" in n or "storm" in n or "sky" in n or "terrain" in n or "water" in n or "cloud" in n or "environment" in n:
        return "Planets & Weather"
    if "creature" in n or "fauna" in n or "pet" in n or "ecosystem" in n or "fish" in n:
        return "Creatures & Fauna"
    if "basebuilding" in n or "building" in n or "settlement" in n or "wire" in n or "power" in n:
        return "Base Building"
    if "mission" in n or "dialog" in n or "alien" in n or "puzzle" in n or "story" in n or "season" in n or "expedition" in n:
        return "Missions & Dialog"
    if "combat" in n or "sentinel" in n or "weapon" in n or "projectile" in n or "damage" in n or "pirate" in n or "hazard" in n:
        return "Combat & Sentinels"
    if "ui" in n or "hud" in n or "ngui" in n or "frontend" in n or "menu" in n or "icon" in n or "boot" in n:
        return "UI & HUD"
    if "audio" in n or "sound" in n or "wwise" in n or "music" in n:
        return "Audio"
    if "network" in n or "multiplayer" in n or "lobby" in n:
        return "Multiplayer"
    if name.startswith("cTk") or "scene" in n or "material" in n or "anim" in n or "mesh" in n or "texture" in n or "shader" in n or "model" in n or "light" in n:
        return "3D & Materials (Tk)"
    return "Other"


def _categorize_mbin_file(vpath: str) -> str:
    u = vpath.upper()
    if u.endswith(".GLOBAL.MBIN") or u.startswith("GLOBALS/"):
        return "Globals (.GLOBAL.MBIN)"
    if u.startswith("METADATA/REALITY/"):
        return "Reality & Tables"
    if u.startswith("METADATA/SIMULATION/SOLARSYSTEM/") or "SPACEPOI" in u:
        return "Simulation — Space & SolarSystem"
    if u.startswith("METADATA/SIMULATION/MISSIONS/"):
        return "Simulation — Missions"
    if u.startswith("METADATA/SIMULATION/ECOSYSTEM/"):
        return "Simulation — Ecosystem & Fauna"
    if u.startswith("METADATA/SIMULATION/"):
        return "Simulation — General"
    if u.startswith("METADATA/GAMESTATE/"):
        return "GameState & Base Building"
    if u.startswith("METADATA/UI/") or u.startswith("UI/HUD/"):
        return "UI & HUD"
    if u.startswith("UI/"):
        return "UI Pages & Components"
    if u.startswith("METADATA/INPUT/") or u.startswith("METADATA/AUDIO/") or u.startswith("AUDIO/"):
        return "Input & Audio"
    return "Other Metadata"


def _scan_pcbanks_mbin_files(struct_names_lower: dict[str, str]) -> dict[str, Any]:
    """Fast (<1s) index of data/global/UI .MBIN files from PCBANKS with auto struct-matching."""
    gdir = detect_nms_game_dir()
    if gdir is None:
        return {"total": 0, "categories": {}}
    pc = gdir / "GAMEDATA" / "PCBANKS"
    if not pc.exists():
        return {"total": 0, "categories": {}}
    try:
        from toolchain.orion_pak import OrionPak
    except Exception:
        return {"total": 0, "categories": {}}

    seen: set[str] = set()
    cats: dict[str, list[dict[str, str]]] = {}
    total = 0
    for pak_path in sorted(pc.glob("*.pak")):
        try:
            with OrionPak(pak_path) as pak:
                for fname in pak.filenames:
                    fl = fname.lower()
                    if not fl.endswith(".mbin"):
                        continue
                    if not (
                        fl.startswith(("metadata/", "globals/", "ui/"))
                        or fl.endswith(".global.mbin")
                    ):
                        continue
                    if fl.endswith((".scene.mbin", ".material.mbin", ".entity.mbin", ".descriptor.mbin", ".anim.mbin")):
                        continue
                    vpath = fname.replace("\\", "/").upper()
                    if vpath in seen:
                        continue
                    seen.add(vpath)
                    # Best-effort match filename stem -> cGc* / cTk* struct
                    stem = Path(fl).stem
                    if stem.endswith(".global"):
                        stem = stem[:-7]
                    stem_clean = stem.replace("nms_reality_", "").replace("_", "")
                    matched_struct = (
                        struct_names_lower.get("c" + stem_clean)
                        or struct_names_lower.get("cgc" + stem_clean)
                        or struct_names_lower.get("ctk" + stem_clean)
                        or ""
                    )
                    cat = _categorize_mbin_file(vpath)
                    cats.setdefault(cat, []).append({
                        "p": vpath,
                        "pak": pak_path.name,
                        "s": matched_struct,
                    })
                    total += 1
        except Exception:
            continue

    for cat in cats:
        cats[cat].sort(key=lambda x: x["p"])
    return {"total": total, "categories": dict(sorted(cats.items()))}


def build_docs_site(out_path: Path = SITE_OUT_PATH) -> Path:
    reg = SymbolPackLoader().load_registry()

    raw_data: dict[str, Any] = {}
    if RAW_CANDIDATES_PATH.exists():
        try:
            raw_data = json.loads(RAW_CANDIDATES_PATH.read_text(encoding="utf-8"))
        except Exception:
            raw_data = {}

    if not POI_CACHE_PATH.exists():
        poi_data = run_space_poi_mapper(out_path=POI_CACHE_PATH)
    else:
        try:
            poi_data = json.loads(POI_CACHE_PATH.read_text(encoding="utf-8"))
        except Exception:
            poi_data = run_space_poi_mapper(out_path=POI_CACHE_PATH)

    rtti_domains = raw_data.get("domains", {})
    total_rtti_classes = sum(len(d.get("classes", {})) for d in rtti_domains.values())
    total_rtti_methods = sum(len(d.get("functions", [])) for d in rtti_domains.values())
    total_globals_fields = sum(len(v) for v in reg.globals_fields.values())

    snapshots_data = {
        "player": {
            "title": "PlayerSnapshot (orion.player.get)",
            "breadcrumb": ["OrionLuauAPI", "Snapshots", "orion.player"],
            "desc": "Live player health, shield, ship health, currencies, location flags, and movement state.",
            "props": [
                {"name": "valid", "type": "boolean"},
                {"name": "health", "type": "number"},
                {"name": "shield", "type": "number"},
                {"name": "shipHealth", "type": "number"},
                {"name": "units", "type": "number"},
                {"name": "nanites", "type": "number"},
                {"name": "quicksilver", "type": "number"},
                {"name": "locationCode", "type": "number"},
                {"name": "location", "type": "string"},
                {"name": "isOnPlanet", "type": "boolean"},
                {"name": "isInSpace", "type": "boolean"},
                {"name": "movementState", "type": "string"},
            ],
            "methods": [
                {"name": "getCombat", "params": "", "ret": "CombatSnapshot", "desc": "Returns ground/space combat flags and sentinel wanted level."},
                {"name": "awardUnits", "params": "amount: number", "ret": "boolean", "desc": "Awards units via native cGcPlayerState::AwardUnits."},
                {"name": "awardNanites", "params": "amount: number", "ret": "boolean", "desc": "Awards nanites via native cGcPlayerState::AwardNanites."},
                {"name": "setHealth", "params": "value: number", "ret": "boolean", "desc": "Writes player health safely."},
                {"name": "setShield", "params": "value: number", "ret": "boolean", "desc": "Writes player shield safely."},
                {"name": "setQuicksilver", "params": "value: number", "ret": "boolean", "desc": "Writes player quicksilver safely."},
            ],
            "example": 'local orion = require("@orion/v1")\nlocal p = orion.player.get()\nif p.valid and p.isOnPlanet then\n    orion.runtime.log("INFO", "HP=" .. p.health .. " Nanites=" .. p.nanites)\nend',
        },
        "environment": {
            "title": "TelemetrySnapshot & Biome (orion.environment)",
            "breadcrumb": ["OrionLuauAPI", "Snapshots", "orion.environment"],
            "desc": "Real-time temperature, toxicity, radiation, storm status, and native biome detection.",
            "props": [
                {"name": "valid", "type": "boolean"},
                {"name": "temperature", "type": "number"},
                {"name": "baseTemperature", "type": "number"},
                {"name": "toxicity", "type": "number"},
                {"name": "radiation", "type": "number"},
                {"name": "isStorm", "type": "boolean"},
                {"name": "planetIndex", "type": "number"},
                {"name": "locationName", "type": "string"},
            ],
            "methods": [
                {"name": "getBiome", "params": "", "ret": "BiomeSnapshot", "desc": "Reads current planet GcBiomeType, subBiomeId, and isInfested."},
            ],
            "example": 'local env = orion.environment.get()\nlocal biome = orion.environment.getBiome()\nif env.isStorm then\n    orion.runtime.log("INFO", "Storm on " .. biome.biomeName)\nend',
        },
        "universe": {
            "title": "UniverseSnapshot (orion.universe)",
            "breadcrumb": ["OrionLuauAPI", "Snapshots", "orion.universe"],
            "desc": "Galactic coordinates, 12-glyph portal address, voxel coords, solar system & planet index.",
            "props": [
                {"name": "valid", "type": "boolean"},
                {"name": "galaxy", "type": "number"},
                {"name": "galaxyName", "type": "string"},
                {"name": "voxelX", "type": "number"},
                {"name": "voxelY", "type": "number"},
                {"name": "voxelZ", "type": "number"},
                {"name": "systemIndex", "type": "number"},
                {"name": "planetIndex", "type": "number"},
                {"name": "portalAddress", "type": "string"},
            ],
            "methods": [],
            "example": 'local u = orion.universe.get()\norion.runtime.log("INFO", u.galaxyName .. " @ " .. u.portalAddress)',
        },
        "world": {
            "title": "WorldSnapshot (orion.world)",
            "breadcrumb": ["OrionLuauAPI", "Snapshots", "orion.world"],
            "desc": "World load state, current system/planet/biome, and [E] interaction tokens.",
            "props": [
                {"name": "isLoaded", "type": "boolean"},
                {"name": "currentPlanet", "type": "number"},
                {"name": "currentSystem", "type": "string"},
                {"name": "currentGalaxy", "type": "number"},
                {"name": "currentGalaxyName", "type": "string"},
                {"name": "portalAddress", "type": "string"},
                {"name": "biomeName", "type": "string"},
            ],
            "methods": [
                {"name": "registerInteractToken", "params": "tag: string, token: string", "ret": "()", "desc": "Registers a world [E] interact trigger emitting WORLD_INTERACT."},
            ],
            "example": 'local w = orion.world.get()\nif w.isLoaded then\n    orion.world.registerInteractToken("MY_TERM", "ORION_TERM")\nend',
        },
        "ui": {
            "title": "Native NGUI & Overlay (orion.ui / orion.overlay)",
            "breadcrumb": ["OrionLuauAPI", "Snapshots", "orion.ui"],
            "desc": "Native NGUI layer manipulation + immediate-mode Vulkan 2D overlay.",
            "props": [
                {"name": "frontendState", "type": "number"},
                {"name": "activePage", "type": "string"},
            ],
            "methods": [
                {"name": "registerLayer", "params": "name, mbinPath, opts?", "ret": "boolean", "desc": "Registers a native NGUI layer."},
                {"name": "bindButton", "params": "layer, btnId, rect, cb", "ret": "()", "desc": "Binds a clickable hitbox callback."},
            ],
            "example": 'orion.ui.registerLayer("my_hud", "UI/MY_HUD.MBIN", { captureMouse = false })\norion.ui.setVisible("my_hud", true)',
        },
    }

    domains_data: dict[str, Any] = {}
    for dname, dspec in sorted(reg.domains.items()):
        methods = []
        for aname, aspec in sorted(dspec.actions.items()):
            sym = reg.get_function(aspec.function_name)
            if sym:
                arg_t = sym.args[1:] if (sym.args and sym.args[0] == "ptr") else sym.args
                params = ", ".join(f"arg{i}: {t}" for i, t in enumerate(arg_t))
                ret = sym.return_type
            else:
                params, ret = "...any", "boolean"
            fb = f" (Fallback: {aspec.fallback_struct}.{aspec.fallback_field})" if aspec.fallback_struct else ""
            methods.append({
                "name": aname,
                "params": params,
                "ret": ret,
                "kind": "Native Action",
                "desc": (aspec.description or f"Calls {aspec.function_name}") + fb,
            })
        for rec in CURATED_RECIPES.get(dname, []):
            methods.append({**rec, "kind": "Curated Recipe"})
        props = [
            {
                "name": fname,
                "type": fspec.struct_name,
                "desc": f"Field on `{fspec.struct_name}.{fspec.field_name}` (Canary bounds: min={fspec.min_value}, max={fspec.max_value})",
            }
            for fname, fspec in sorted(dspec.fields.items())
        ]
        sample_rec = CURATED_RECIPES.get(dname, [None])[0]
        sample_call = (
            f'orion.domains.recipe("{sample_rec["name"]}", true)'
            if sample_rec
            else f'orion.globals.search("{dname}", 10)'
        )
        domains_data[dname] = {
            "name": dname,
            "methods": methods,
            "props": props,
            "inherited": [
                {"from": "orion.domains / orion.globals", "items": ["list()", "recipe(name, enabled?, arg?)", "globals.get()", "globals.set()", "globals.restore()"]},
            ],
            "example": f'local orion = require("@orion/v1")\n{sample_call}',
        }

    globals_data: dict[str, Any] = {}
    for alias, fields in sorted(reg.globals_fields.items()):
        cls_name = reg.globals_classes.get(alias, f"Gc{alias.capitalize()}Globals")
        globals_data[alias] = {
            "alias": alias,
            "class_name": cls_name,
            "rva": f"0x{reg.globals_rvas.get(alias, 0):X}",
            "fields": [
                {
                    "name": fname,
                    "type": fmeta.field_type,
                    "offset": f"0x{fmeta.offset:X}",
                    "size": fmeta.size,
                    "conf": fmeta.confidence,
                }
                for fname, fmeta in sorted(fields.items())
            ],
        }

    named_lookup: dict[tuple[str, int], dict[str, Any]] = {}
    if NAMED_CANDIDATES_PATH.exists():
        try:
            ndata = json.loads(NAMED_CANDIDATES_PATH.read_text(encoding="utf-8"))
            for dom_list in ndata.get("domains", {}).values():
                for ne in dom_list:
                    named_lookup[(str(ne.get("class_name", "")), int(ne.get("vtable_slot", -1)))] = ne
        except Exception:
            named_lookup = {}

    rtti_data: dict[str, list[dict[str, Any]]] = {}
    for dom, dpayload in sorted(rtti_domains.items()):
        cls_list = []
        methods_map: dict[str, list[dict[str, Any]]] = {}
        for fn in dpayload.get("functions", []):
            cname = fn.get("class_name", "")
            vslot = int(fn.get("vtable_slot", 0))
            ne = named_lookup.get((cname, vslot), {})
            methods_map.setdefault(cname, []).append({
                "slot": vslot,
                "name": ne.get("suggested_name", f"slot_{vslot}"),
                "conf": ne.get("naming_confidence", 0),
                "tier": ne.get("tier", "UNKNOWN"),
                "rva": fn.get("rva", ""),
                "args": fn.get("args", []),
                "ret": fn.get("return_type", "void"),
                "kind": ne.get("role", fn.get("kind", "action")),
            })
        for cname, cmeta in sorted(dpayload.get("classes", {}).items()):
            cls_list.append({
                "class_name": cname,
                "domain": dom,
                "vtable_rva": cmeta.get("vtable_rva", ""),
                "slots": cmeta.get("slot_count", 0),
                "methods": methods_map.get(cname, []),
            })
        rtti_data[dom] = cls_list

    platform_data = {
        "native": {
            "title": "Microkernel & Unsafe (orion.unsafe / orion.delta)",
            "breadcrumb": ["OrionLuauAPI", "Libraries", "orion.unsafe"],
            "desc": "Opt-in universal Microkernel primitives in OrionCore.dll (AOB, Pointer Chains, SafeRead/Write, InvokeNative, DynamicHooks with VTable Guard, DynamicArrayPatcher).",
            "methods": [
                {"name": "unsafe.findAOB", "params": "pattern: string", "ret": "number", "desc": "Scans .text for a wildcard AOB pattern."},
                {"name": "unsafe.resolvePointerChain", "params": "baseAddr: number, offsets: { number }", "ret": "number?", "desc": "Safely walks multi-level pointer chains via PointerValidator."},
                {"name": "unsafe.safeReadInt32 / Float / U64 / Bytes", "params": "addr: number", "ret": "number? / string?", "desc": "SEH + VirtualQuery protected memory reads."},
                {"name": "unsafe.safeWriteBytes", "params": "addr: number, bytes: string", "ret": "boolean", "desc": "Protected memory write."},
                {"name": "unsafe.invokeNative", "params": "funcAddr, intArgs?, floatArgs?, mainThread?", "ret": "(number, number)", "desc": "Invokes any x64 NMS.exe function on the Main Thread."},
                {"name": "unsafe.installDynamicHook", "params": "name, rva, patchLen, ruleMode?, ruleInt?, ruleFloat?", "ret": "number", "desc": "Installs a dynamic hook (Observer, Cancel, Multiply)."},
                {"name": "unsafe.setDynamicHookVTableGuard", "params": "slotIdx, expectedVtableRva", "ret": "boolean", "desc": "Enables Dry-Run VTable Guard on a DynamicHook."},
                {"name": "delta.appendLiveArray", "params": "arrayHeaderAddr, entryBytes", "ret": "number", "desc": "Appends an entry to a live cTkDynamicArray in RAM."},
                {"name": "delta.restoreLiveArrays", "params": "", "ret": "number", "desc": "Restores all runtime-patched cTkDynamicArray headers."},
            ],
        },
        "events": {
            "title": "Event System 2.0 (orion.events)",
            "breadcrumb": ["OrionLuauAPI", "Libraries", "orion.events"],
            "desc": "Mutex-safe C++ ring queue + derived lifecycle state transitions, wildcard '*' listeners, predicate filtering, and 256-entry history.",
            "schemas": [{"name": k, "fields": list(v)} for k, v in sorted(EVENT_SCHEMAS_V2.items())],
            "capabilities": [{"name": k, "bit": v} for k, v in sorted(CAPABILITY_BITS_V2.items(), key=lambda kv: kv[1])],
        },
        "builders": {
            "title": "Offline Toolchain (MBIN / 3D PBR / Anim / Mod SDK)",
            "breadcrumb": ["OrionLuauAPI", "Libraries", "toolchain"],
            "desc": "Zero-overwrite offline builders in `toolchain/` for .MBIN deltas, 1:1 PBR 3D models, .ANIM.MBIN skeletal animations, HGPAK packing, and conflict merging.",
            "methods": [
                {"name": "orion build <mod_dir>", "params": "--out FILE --debug", "ret": ".orionmod", "desc": "Compiles .luau -> bytecode & packs closed SHA-256 .orionmod."},
                {"name": "orion build-data <manifest>", "params": "--out DIR --install --pak", "ret": "dict", "desc": "Builds declarative items, technologies, buildables, and animations."},
                {"name": "orion convert <model>", "params": "--id ID --out DIR", "ret": "dict", "desc": "Converts GLB/FBX/OBJ/STL to 1:1 NMS .SCENE/.GEOMETRY/.MATERIAL/.DDS."},
                {"name": "orion merge <mod_dirs...>", "params": "--out DIR --pak OUT", "ret": "report", "desc": "Merges multiple mods and resolves .MBIN conflicts automatically."},
                {"name": "orion inspect", "params": "--cmd '<cmd>'", "ret": "json", "desc": "Queries live_inspector.json or executes live console commands in-game."},
                {"name": "orion docs --serve", "params": "--port 8765", "ret": "server", "desc": "Starts the local Docs Site with 1-click Engine API Updater."},
            ],
        },
    }

    xref_domains: dict[str, list[dict[str, Any]]] = {}
    total_xref_funcs = 0
    if XREF_FUNCTIONS_PATH.exists():
        try:
            xdata = json.loads(XREF_FUNCTIONS_PATH.read_text(encoding="utf-8"))
            xref_domains = xdata.get("domains", {})
            total_xref_funcs = int(xdata.get("total_functions", sum(len(v) for v in xref_domains.values())))
        except Exception:
            xref_domains = {}

    build_id = html.escape(str(raw_data.get("pe_timestamp", "N/A")))
    if build_id == "N/A" and REFLECT_CACHE_PATH.exists():
        try:
            rc = json.loads(REFLECT_CACHE_PATH.read_text(encoding="utf-8"))
            build_id = html.escape(str(rc.get("timestamp_hex", "N/A")))
        except Exception:
            pass

    # ---- Universal NMS Modder Data Modules (written to docs/site/data/*.js for instant lazy loading) ----
    SITE_DATA_DIR.mkdir(parents=True, exist_ok=True)

    # 1. MBIN Schemas (2,900+ structs) & Enums (829+)
    mbin_type_names = {
        1: "bool", 2: "byte", 3: "Class", 4: "ClassPointer", 5: "Colour",
        7: "DynamicArray", 10: "DynamicString", 11: "Enum", 12: "Filename",
        13: "Float", 16: "TkID<128>", 17: "TkID<256>", 18: "LocID",
        21: "Int32", 22: "Int64", 23: "UInt32", 24: "UInt64", 26: "FixedArray",
        28: "String", 33: "Vector2f", 34: "Vector3f", 35: "Vector4f",
    }
    mbin_structs_index: list[dict[str, Any]] = []
    mbin_structs_full: dict[str, Any] = {}
    enums_full: dict[str, Any] = {}
    if MBIN_SCHEMAS_PATH.exists():
        try:
            sraw = json.loads(MBIN_SCHEMAS_PATH.read_text(encoding="utf-8"))
            cls_map = sraw.get("classes", sraw)
            for cname, cdata in sorted(cls_map.items()):
                members_out = []
                for m in cdata.get("members", []):
                    tcode = m.get("type", 0)
                    tname = m.get("class") or mbin_type_names.get(tcode, f"type_{tcode}")
                    if tcode == 7 and m.get("class"):
                        tname = f"DynamicArray<{m['class']}>"
                    elif tcode == 26 and m.get("count", 1) > 1:
                        tname = f"{tname}[{m['count']}]"
                    enum_map = m.get("enum")
                    members_out.append({
                        "n": m.get("name", ""),
                        "o": f"0x{int(m.get('offset', 0)):X}",
                        "s": int(m.get("size", 0)),
                        "c": int(m.get("count", 1)),
                        "t": tname,
                        "e": enum_map if enum_map else None,
                    })
                    if enum_map:
                        ekey = cname if len(cdata.get("members", [])) == 1 else f"{cname}.{m.get('name', '')}"
                        enums_full[ekey] = {
                            "owner": cname,
                            "field": m.get("name", ""),
                            "values": enum_map,
                        }
                mbin_structs_index.append({
                    "n": cname,
                    "s": int(cdata.get("size", 0)),
                    "m": len(members_out),
                    "c": _categorize_struct(cname),
                })
                mbin_structs_full[cname] = {
                    "size": int(cdata.get("size", 0)),
                    "hash": str(cdata.get("hash", "")),
                    "guid": str(cdata.get("guid", "")),
                    "members": members_out,
                }
        except Exception:
            pass

    (SITE_DATA_DIR / "mbin_schemas.js").write_text(
        "window.ORION_DATA_MBIN = " + json.dumps(mbin_structs_full, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )
    (SITE_DATA_DIR / "enums.js").write_text(
        "window.ORION_DATA_ENUMS = " + json.dumps(enums_full, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )

    # 2. UI Textures & Design Tokens (9,786 textures across 349 folders)
    ui_assets_data: dict[str, Any] = {"total_textures": 0, "buckets": {}, "tokens": {}}
    if TEXUI_CATALOG_PATH.exists():
        try:
            tc = json.loads(TEXUI_CATALOG_PATH.read_text(encoding="utf-8"))
            ui_assets_data["total_textures"] = int(tc.get("total_textures", 0))
            ui_assets_data["buckets"] = tc.get("buckets", {})
        except Exception:
            pass
    if DESIGN_TOKENS_PATH.exists():
        try:
            ui_assets_data["tokens"] = json.loads(DESIGN_TOKENS_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    (SITE_DATA_DIR / "ui_assets.js").write_text(
        "window.ORION_DATA_UI_ASSETS = " + json.dumps(ui_assets_data, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )

    # 3. Technical Guides (docs/01_*.md .. 21_*.md) tagged as universal vs orion
    universal_guide_prefixes = ("16_", "17_", "18_", "19_", "21_")
    guides_index: list[dict[str, Any]] = []
    guides_full: dict[str, dict[str, Any]] = {}
    for md_path in sorted(DOCS_MD_DIR.glob("[0-9][0-9]_*.md")):
        try:
            text = md_path.read_text(encoding="utf-8", errors="replace")
            first_line = next((ln.lstrip("# ").strip() for ln in text.splitlines() if ln.strip()), md_path.stem)
            gid = md_path.stem
            is_univ = gid.startswith(universal_guide_prefixes)
            guides_index.append({"id": gid, "title": first_line, "universal": is_univ})
            guides_full[gid] = {"id": gid, "title": first_line, "universal": is_univ, "markdown": text}
        except Exception:
            continue
    (SITE_DATA_DIR / "guides.js").write_text(
        "window.ORION_DATA_GUIDES = " + json.dumps(guides_full, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )

    # 4. Live PCBANKS MBIN File Directory (auto cross-linked to MBIN Structs)
    struct_names_lower = {k.lower(): k for k in mbin_structs_full.keys()}
    mbin_files_data = _scan_pcbanks_mbin_files(struct_names_lower)
    (SITE_DATA_DIR / "mbin_files.js").write_text(
        "window.ORION_DATA_MBIN_FILES = " + json.dumps(mbin_files_data, separators=(",", ":")) + ";\n",
        encoding="utf-8",
    )

    struct_cat_counts: dict[str, int] = {}
    for st in mbin_structs_index:
        struct_cat_counts[st["c"]] = struct_cat_counts.get(st["c"], 0) + 1

    payload = {
        "build_id": build_id,
        "stats": {
            "domains": len(domains_data),
            "globals_singletons": len(globals_data),
            "globals_fields": total_globals_fields,
            "rtti_classes": total_rtti_classes,
            "rtti_methods": total_rtti_methods,
            "xref_functions": total_xref_funcs,
            "poi_families": poi_data.get("total_families", 14),
            "poi_items": poi_data.get("total_items", 0),
            "mbin_structs": len(mbin_structs_index),
            "mbin_files": mbin_files_data.get("total", 0),
            "enums": len(enums_full),
            "ui_textures": ui_assets_data["total_textures"],
            "ui_folders": len(ui_assets_data["buckets"]),
            "guides": len(guides_index),
        },
        "snapshots": snapshots_data,
        "domains": domains_data,
        "globals": globals_data,
        "rtti": rtti_data,
        "xrefs": xref_domains,
        "pois": poi_data,
        "mbin_index": mbin_structs_index,
        "mbin_struct_cats": struct_cat_counts,
        "mbin_file_cats": {k: len(v) for k, v in mbin_files_data.get("categories", {}).items()},
        "enum_names": sorted(enums_full.keys()),
        "guides_index": guides_index,
        "platform": platform_data,
    }

    page_html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>OrionCore Engine API reference</title>
<style>
  :root {{
    --bg: #111214;
    --sidebar: #111214;
    --surface: #18191c;
    --surface-hover: #212227;
    --border: #2a2b30;
    --text: #f2f3f5;
    --muted: #9b9da6;
    --type: #7db4ff;
    --method: #b77cff;
    --prop: #56b6f7;
    --accent: #38d8ff;
    --ok: #4ade80;
    --warn: #facc15;
    --err: #f87171;
    --code-bg: #1e1f24;
  }}
  * {{
    box-sizing: border-box;
    scrollbar-width: thin;
    scrollbar-color: #383a42 #111214;
  }}
  body {{
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font-family: "Inter", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    font-size: 14px;
    line-height: 1.55;
  }}
  a {{ color: var(--type); text-decoration: none; }}
  a:hover {{ text-decoration: underline; }}
  code {{
    font-family: ui-monospace, "Cascadia Code", Consolas, monospace;
    background: var(--code-bg);
    border: 1px solid #303238;
    border-radius: 4px;
    padding: 1px 6px;
    font-size: 12.5px;
    color: #e4e5ea;
  }}
  pre {{
    background: #16171a;
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 14px 16px;
    overflow-x: auto;
    font-family: ui-monospace, "Cascadia Code", Consolas, monospace;
    font-size: 13px;
    line-height: 1.55;
    margin: 12px 0;
    color: #e4e5ea;
  }}
  .shell {{
    display: grid;
    grid-template-columns: 256px minmax(0, 1fr) 232px;
    min-height: 100vh;
  }}
  .left-nav {{
    border-right: 1px solid var(--border);
    padding: 14px 10px 24px;
    position: sticky;
    top: 0;
    height: 100vh;
    overflow-y: auto;
    background: var(--sidebar);
  }}
  .nav-back {{
    font-weight: 700;
    font-size: 14.5px;
    color: #fff;
    padding: 6px 10px 10px;
    cursor: pointer;
    display: flex;
    align-items: center;
    gap: 6px;
  }}
  .nav-search-wrap {{ position: relative; margin: 4px 6px 14px; }}
  .nav-search-icon {{
    position: absolute; left: 10px; top: 9px; width: 14px; height: 14px; color: var(--muted);
  }}
  .nav-search {{
    width: 100%; background: var(--surface); border: 1px solid var(--border);
    border-radius: 6px; padding: 7px 10px 7px 30px; color: var(--text); font-size: 13px; outline: none;
  }}
  .nav-search:focus {{ border-color: var(--type); }}
  .nav-section-lbl {{
    font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.06em;
    color: var(--muted); padding: 12px 10px 4px;
  }}
  .nav-row {{
    display: flex; align-items: center; justify-content: space-between;
    padding: 6px 10px; border-radius: 6px; cursor: pointer; color: #d4d6dc; font-size: 13.5px;
  }}
  .nav-row:hover {{ background: var(--surface-hover); color: #fff; }}
  .nav-row.active {{ background: #23252c; color: #fff; font-weight: 600; }}
  .nav-chev {{ color: var(--muted); font-size: 12px; }}
  .nav-sub-list {{ padding-left: 12px; margin: 2px 0 6px; border-left: 1px solid var(--border); margin-left: 14px; }}
  .nav-sub-item {{
    padding: 4px 10px; border-radius: 5px; cursor: pointer; font-size: 12.5px; color: var(--muted);
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }}
  .nav-sub-item:hover {{ background: var(--surface-hover); color: #fff; }}
  .nav-sub-item.active {{ background: #23252c; color: #fff; font-weight: 600; }}

  .center-col {{ min-width: 0; display: flex; flex-direction: column; }}
  .topbar {{
    height: 52px; border-bottom: 1px solid var(--border); padding: 0 28px;
    display: flex; align-items: center; justify-content: space-between; gap: 16px;
    position: sticky; top: 0; background: rgba(17, 18, 20, 0.92); backdrop-filter: blur(8px); z-index: 20;
  }}
  .breadcrumb {{ display: flex; align-items: center; gap: 6px; font-size: 13px; color: var(--muted); }}
  .breadcrumb .cur {{ color: #fff; font-weight: 500; }}
  .top-actions {{ display: flex; align-items: center; gap: 12px; font-size: 12.5px; color: var(--muted); }}

  .btn-update {{
    display: inline-flex; align-items: center; gap: 7px;
    background: linear-gradient(135deg, #2563eb, #7c3aed);
    color: #fff; border: 1px solid rgba(255,255,255,0.14);
    border-radius: 7px; padding: 6px 13px; font-size: 12.5px; font-weight: 600;
    cursor: pointer; transition: transform 0.12s, filter 0.15s;
  }}
  .btn-update:hover {{ filter: brightness(1.12); transform: translateY(-1px); }}
  .btn-update:disabled {{ opacity: 0.65; cursor: wait; transform: none; }}
  .spin {{ display: inline-block; animation: spin 1s linear infinite; }}
  @keyframes spin {{ from {{ transform: rotate(0deg); }} to {{ transform: rotate(360deg); }} }}

  .mode-switch {{
    display: inline-flex; align-items: center; background: #1a1c22;
    border: 1px solid var(--border); border-radius: 8px; padding: 3px; gap: 3px;
  }}
  .mode-btn {{
    border: none; background: transparent; color: var(--muted); font-size: 12px; font-weight: 600;
    padding: 5px 10px; border-radius: 6px; cursor: pointer; transition: all 0.15s;
  }}
  .mode-btn:hover {{ color: #fff; }}
  .mode-btn.active {{ background: #2a2e39; color: #fff; box-shadow: 0 1px 3px rgba(0,0,0,0.35); }}
  .mode-btn.active.nms {{ background: linear-gradient(135deg, #0ea5e9, #2563eb); color: #fff; }}
  .mode-btn.active.orion {{ background: linear-gradient(135deg, #7c3aed, #db2777); color: #fff; }}

  .main {{ padding: 28px 36px 64px; max-width: 980px; width: 100%; }}
  .page-title {{ margin: 0 0 8px; font-size: 28px; font-weight: 700; display: flex; align-items: center; gap: 10px; }}
  .page-desc {{ margin: 0 0 8px; font-size: 15px; color: #d4d6dc; }}
  .page-sub {{ margin: 0 0 18px; color: var(--muted); font-size: 13.5px; }}
  .divider {{ border: none; border-top: 1px solid var(--border); margin: 20px 0; }}
  .section-h {{ font-size: 19px; font-weight: 700; margin: 24px 0 10px; }}
  .sub-h {{ font-size: 14px; font-weight: 600; color: var(--muted); margin: 16px 0 8px; }}

  .u-tabs {{ display: flex; flex-wrap: wrap; gap: 4px; border-bottom: 1px solid var(--border); margin: 18px 0 16px; }}
  .u-tab {{
    padding: 8px 13px; cursor: pointer; font-size: 13.5px; color: var(--muted);
    border-bottom: 2px solid transparent; margin-bottom: -1px; font-weight: 500;
  }}
  .u-tab:hover {{ color: #fff; }}
  .u-tab.active {{ color: #fff; border-bottom-color: var(--type); font-weight: 600; }}

  .az-header {{
    display: flex; align-items: baseline; justify-content: space-between;
    border-bottom: 1px solid var(--border); padding: 14px 0 6px; margin-top: 10px;
  }}
  .az-letter {{ font-size: 17px; font-weight: 700; color: #fff; }}
  .az-count {{ font-size: 12px; color: var(--muted); }}
  .dir-grid {{
    display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; padding: 10px 0 6px;
  }}
  .dir-item {{
    display: flex; align-items: center; gap: 8px; padding: 7px 10px; border-radius: 6px;
    cursor: pointer; color: #e2e4ea; font-size: 13px; background: transparent;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }}
  .dir-item:hover {{ background: var(--surface-hover); color: #fff; }}

  .summary-box {{
    background: var(--surface); border: 1px solid var(--border); border-radius: 8px; overflow: hidden;
  }}
  .summary-row {{
    display: flex; align-items: center; gap: 8px; padding: 9px 14px;
    border-bottom: 1px solid var(--border); font-family: ui-monospace, Consolas, monospace; font-size: 12.8px;
    flex-wrap: wrap;
  }}
  .summary-row:last-child {{ border-bottom: none; }}
  .summary-row:hover {{ background: var(--surface-hover); }}
  .sig-name {{ color: #fff; font-weight: 600; cursor: pointer; }}
  .sig-type {{ color: var(--type); }}
  .sig-meta {{ margin-left: auto; font-size: 11.5px; color: var(--muted); font-family: inherit; }}

  .badge {{
    display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 600;
    background: #23252c; border: 1px solid #353844; color: #d4d6dc; font-family: inherit;
  }}
  .badge-ok {{ background: rgba(74,222,128,0.12); border-color: rgba(74,222,128,0.35); color: #4ade80; }}
  .badge-no {{ background: rgba(248,113,113,0.12); border-color: rgba(248,113,113,0.35); color: #f87171; }}
  .badge-cat {{ background: rgba(56,216,255,0.12); border-color: rgba(56,216,255,0.35); color: #38d8ff; }}
  .pill-bar {{ display: flex; flex-wrap: wrap; gap: 6px; margin: 10px 0 16px; }}
  .pill {{
    background: var(--surface); border: 1px solid var(--border); color: var(--muted);
    border-radius: 999px; padding: 4px 11px; font-size: 12px; font-weight: 500; cursor: pointer;
  }}
  .pill:hover {{ color: #fff; border-color: #4b4e59; }}
  .pill.active {{ background: rgba(56,216,255,0.15); border-color: var(--accent); color: #fff; font-weight: 600; }}
  .copy-btn {{
    background: #232630; border: 1px solid #383c4a; color: #d4d6dc; border-radius: 5px;
    padding: 2px 8px; font-size: 11px; font-weight: 600; cursor: pointer; font-family: inherit;
  }}
  .copy-btn:hover {{ background: #2f3444; color: #fff; border-color: var(--type); }}
  .toast {{
    position: fixed; bottom: 22px; right: 24px; background: #16a34a; color: #fff;
    padding: 8px 16px; border-radius: 8px; font-size: 13px; font-weight: 600;
    box-shadow: 0 8px 24px rgba(0,0,0,0.45); opacity: 0; pointer-events: none; transition: opacity 0.2s; z-index: 200;
  }}
  .toast.show {{ opacity: 1; }}

  .poi-card-grid {{
    display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin: 12px 0 22px;
  }}
  .poi-card {{
    background: var(--surface); border: 1px solid var(--border); border-radius: 8px;
    padding: 14px 16px; cursor: pointer; transition: border-color 0.15s, background 0.15s;
  }}
  .poi-card:hover {{ border-color: var(--type); background: var(--surface-hover); }}
  .poi-card-top {{ display: flex; align-items: center; justify-content: space-between; margin-bottom: 6px; }}
  .poi-card-title {{ font-weight: 700; font-size: 15px; color: #fff; }}
  .poi-card-desc {{ color: var(--muted); font-size: 12.5px; margin: 0 0 10px; }}
  .poi-card-meta {{ display: flex; flex-wrap: wrap; gap: 6px; }}

  details.inherited {{ border-bottom: 1px solid var(--border); padding: 9px 2px; }}
  details.inherited summary {{ cursor: pointer; color: #d4d6dc; font-size: 13.5px; font-weight: 500; }}
  .inherited-list {{ padding: 8px 0 4px 18px; display: flex; flex-wrap: wrap; gap: 8px; }}
  .detail-block {{ padding: 16px 0; border-bottom: 1px solid var(--border); }}
  .detail-sig {{ font-family: ui-monospace, Consolas, monospace; font-size: 13.5px; font-weight: 600; color: #fff; margin-bottom: 6px; }}
  .detail-desc {{ color: #d4d6dc; font-size: 13.5px; }}
  .notes-list {{ padding-left: 18px; color: #d4d6dc; }}
  .notes-list li {{ margin-bottom: 6px; }}

  .right-toc {{
    padding: 58px 18px 24px 12px; position: sticky; top: 0; height: 100vh; overflow-y: auto; font-size: 13px;
  }}
  .toc-head {{ font-weight: 600; color: var(--text); margin-bottom: 10px; padding-left: 8px; }}
  .toc-link {{
    display: flex; align-items: center; gap: 7px; padding: 5px 8px; color: var(--muted);
    border-radius: 5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  }}
  .toc-link:hover {{ background: #1c1d21; color: #fff; text-decoration: none; }}
  .toc-link.active {{ background: #1e1f24; color: #fff; font-weight: 500; }}
  .toc-sub {{ padding-left: 18px; font-size: 12.5px; }}

  /* Live Updater Modal */
  .modal-backdrop {{
    position: fixed; inset: 0; background: rgba(0,0,0,0.68); display: none;
    align-items: center; justify-content: center; z-index: 100; padding: 20px;
  }}
  .modal-backdrop.open {{ display: flex; }}
  .modal-box {{
    width: 100%; max-width: 680px; background: #16181d; border: 1px solid #303440;
    border-radius: 12px; padding: 20px 22px; box-shadow: 0 24px 64px rgba(0,0,0,0.6);
  }}
  .modal-head {{ display: flex; align-items: center; justify-content: space-between; margin-bottom: 12px; }}
  .modal-title {{ font-size: 17px; font-weight: 700; color: #fff; }}
  .modal-close {{ background: transparent; border: none; color: var(--muted); font-size: 20px; cursor: pointer; }}
  .modal-close:hover {{ color: #fff; }}
  .step-list {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; margin: 12px 0; }}
  .step-pill {{
    background: #1d2028; border: 1px solid #2d313d; border-radius: 7px; padding: 8px 11px;
    font-size: 12.5px; display: flex; align-items: center; justify-content: space-between;
  }}
  .step-pill.running {{ border-color: var(--type); color: #fff; }}
  .step-pill.done {{ border-color: rgba(74,222,128,0.45); color: var(--ok); }}
  .step-pill.error {{ border-color: rgba(248,113,113,0.45); color: var(--err); }}
  .log-box {{
    background: #0d0e11; border: 1px solid var(--border); border-radius: 7px;
    padding: 10px 12px; height: 220px; overflow-y: auto;
    font-family: ui-monospace, Consolas, monospace; font-size: 11.8px; color: #cbd5e1; white-space: pre-wrap;
  }}

  @media (max-width: 1120px) {{
    .shell {{ grid-template-columns: 236px minmax(0, 1fr); }}
    .right-toc {{ display: none; }}
  }}
  @media (max-width: 820px) {{
    .shell {{ grid-template-columns: 1fr; }}
    .left-nav {{ position: static; height: auto; }}
    .dir-grid, .poi-card-grid {{ grid-template-columns: 1fr; }}
  }}
</style>
</head>
<body>
<div class="shell">
  <aside id="left-nav" class="left-nav"></aside>
  <div class="center-col">
    <header class="topbar">
      <div id="breadcrumb" class="breadcrumb"></div>
      <div class="top-actions">
        <span class="badge" style="background:linear-gradient(135deg,#7c3aed,#db2777);color:#fff;border:none;padding:4px 10px;">OrionCore SDK</span>
        <span>Build <code>{build_id}</code></span>
        <button id="btn-update-engine" class="btn-update" onclick="triggerEngineUpdate()" title="Atualiza MBIN Schemas, Enums, Live Globals, RTTI, XRefs, 14 Space POI Families e recarrega o site">
          <span id="btn-update-icon">&#x21bb;</span>
          <span id="btn-update-label">Atualizar Dados</span>
        </button>
      </div>
    </header>
    <main id="main-content" class="main"></main>
  </div>
  <aside id="right-toc" class="right-toc"></aside>
</div>

<div id="update-modal" class="modal-backdrop">
  <div class="modal-box">
    <div class="modal-head">
      <div class="modal-title">OrionCore Engine API — Auto-Updater</div>
      <button class="modal-close" onclick="closeUpdateModal()">&times;</button>
    </div>
    <div id="update-status-msg" class="page-sub" style="margin-bottom:10px;">Pronto para atualizar XRefs, RTTI, Live Globals e 14 Space POI Families...</div>
    <div id="update-steps" class="step-list"></div>
    <div id="update-log" class="log-box"></div>
    <div style="display:flex;justify-content:flex-end;gap:10px;margin-top:12px;">
      <button id="btn-reload-site" class="btn-update" style="display:none;" onclick="location.reload()">Recarregar Site Atualizado</button>
      <button class="badge" style="cursor:pointer;padding:6px 14px;" onclick="closeUpdateModal()">Close</button>
    </div>
  </div>
</div>

<div id="copy-toast" class="toast">Copiado!</div>
<script>
const DOCS = {json.dumps(payload)};
let siteMode = 'orion';
let route = {{ kind: 'overview', tab: 'domains', id: '' }};
let expandedGroup = null;
let updatePollTimer = null;
let activeStructCat = 'All';
let activeFileCat = 'Globals (.GLOBAL.MBIN)';
let fileFilterQuery = '';
const _loadedModules = {{}};
const _structNameSet = new Set((DOCS.mbin_index || []).map(x => x.n));

function copyText(txt, label = 'Copiado!') {{
  navigator.clipboard.writeText(txt).then(() => {{
    const el = document.getElementById('copy-toast');
    if (!el) return;
    el.textContent = label;
    el.classList.add('show');
    setTimeout(() => el.classList.remove('show'), 1400);
  }}).catch(() => {{}});
}}

function makeOrionDeltaSnippet(vpath) {{
  return JSON.stringify({{
    format: "orion.mbin_delta.v1",
    target: vpath,
    mod_id: "my_orion_mod",
    ops: [{{ op: "set", path: "", values: {{ FieldName: "NewValue" }} }}]
  }}, null, 2);
}}

function renderTypeLink(typeStr) {{
  const s = String(typeStr || '');
  const m = s.match(/([cC](?:Gc|Tk)[A-Za-z0-9_]+)/);
  if (m && _structNameSet.has(m[1])) {{
    const target = m[1];
    return esc(s).replace(esc(target), `<a href="javascript:void(0)" onclick="go('mbin','${{target}}')" style="color:var(--type);text-decoration:underline;">${{esc(target)}}</a>`);
  }}
  return `<span class="sig-type">${{esc(s)}}</span>`;
}}

function setMode(m) {{
  siteMode = (m === 'orion') ? 'orion' : 'nms';
  try {{ localStorage.setItem('nms_docs_mode', siteMode); }} catch (e) {{}}
  document.title = siteMode === 'nms'
    ? "No Man's Sky — Engine & Data Reference"
    : 'Orion NLM SDK & Engine Reference';
  const defaultTab = siteMode === 'nms' ? 'mbin' : 'domains';
  if (siteMode === 'nms' && (['domain','snapshot','platform'].includes(route.kind) || ['domains','snapshots','events','libraries'].includes(route.tab))) {{
    route = {{ kind: 'overview', tab: defaultTab, id: '' }};
  }} else if (route.kind === 'overview') {{
    route.tab = defaultTab;
  }}
  expandedGroup = null;
  updateModeButtons();
  renderNav();
  renderPage();
}}

function updateModeButtons() {{
  const bNms = document.getElementById('mode-btn-nms');
  const bAtl = document.getElementById('mode-btn-orion');
  if (bNms) bNms.classList.toggle('active', siteMode === 'nms');
  if (bAtl) bAtl.classList.toggle('active', siteMode === 'orion');
}}

function ensureDataModule(modName, globalKey, cb) {{
  if (window[globalKey]) {{ cb(window[globalKey]); return; }}
  if (_loadedModules[modName]) {{
    _loadedModules[modName].push(cb);
    return;
  }}
  _loadedModules[modName] = [cb];
  const sc = document.createElement('script');
  sc.src = 'data/' + modName + '.js';
  sc.onload = () => {{
    const cbs = _loadedModules[modName] || [];
    _loadedModules[modName] = null;
    cbs.forEach(fn => fn(window[globalKey]));
  }};
  sc.onerror = () => {{
    _loadedModules[modName] = null;
    cb(null);
  }};
  document.head.appendChild(sc);
}}

const ICON_CUBE_METHOD = `<svg width="14" height="14" viewBox="0 0 16 16" fill="none"><path d="M8 1.5L13.5 4.7V11.3L8 14.5L2.5 11.3V4.7L8 1.5Z" stroke="#b77cff" stroke-width="1.4"/><path d="M8 8L13.5 4.7M8 8V14.5M8 8L2.5 4.7" stroke="#b77cff" stroke-width="1.2"/></svg>`;
const ICON_CUBE_PROP = `<svg width="14" height="14" viewBox="0 0 16 16" fill="none"><path d="M8 1.5L13.5 4.7V11.3L8 14.5L2.5 11.3V4.7L8 1.5Z" stroke="#56b6f7" stroke-width="1.4"/><path d="M8 8L13.5 4.7M8 8V14.5M8 8L2.5 4.7" stroke="#56b6f7" stroke-width="1.2"/></svg>`;
const ICON_POI = `<svg width="14" height="14" viewBox="0 0 16 16" fill="none"><circle cx="8" cy="8" r="5.5" stroke="#38d8ff" stroke-width="1.4"/><circle cx="8" cy="8" r="2" fill="#38d8ff"/></svg>`;
const ICON_DOT = `<svg width="12" height="12" viewBox="0 0 12 12" fill="#9b9da6"><circle cx="6" cy="6" r="2.2"/></svg>`;

function esc(s) {{
  return String(s ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
}}

function go(kind, id = '', tab = route.tab) {{
  route = {{ kind, id, tab }};
  renderNav();
  renderPage();
  window.scrollTo({{ top: 0, behavior: 'instant' }});
}}

function toggleGroup(g) {{
  expandedGroup = (expandedGroup === g) ? null : g;
  renderNav();
}}

function onSearch(val) {{
  const q = val.trim();
  if (q.length >= 2) {{
    route = {{ kind: 'search', id: q, tab: route.tab }};
    renderPage();
  }} else if (route.kind === 'search') {{
    go('overview', '', 'domains');
  }}
}}

function closeUpdateModal() {{
  document.getElementById('update-modal').classList.remove('open');
}}

async function triggerEngineUpdate() {{
  const modal = document.getElementById('update-modal');
  const msg = document.getElementById('update-status-msg');
  const logBox = document.getElementById('update-log');
  const btn = document.getElementById('btn-update-engine');
  const icon = document.getElementById('btn-update-icon');
  const reloadBtn = document.getElementById('btn-reload-site');

  modal.classList.add('open');
  reloadBtn.style.display = 'none';

  if (location.protocol === 'file:') {{
    msg.innerHTML = 'This page was opened via <code>file://</code>. To use the 1-click update button, open it from the local server by running <code>docs/WebDocApi/docs_site.bat</code> (or <code>orion docs --serve</code>).';
    logBox.textContent = 'Quick terminal command:\\n  docs\\\\WebDocApi\\\\docs_site.bat\\nor:\\n  .\\\\orion.bat docs --serve';
    return;
  }}

  btn.disabled = true;
  icon.classList.add('spin');
  msg.textContent = 'Starting update pipeline (Autopilot -> Globals -> RTTI -> XRefs -> 14 Space POI Families -> Rebuild Site)...';
  logBox.textContent = '';

  try {{
    const res = await fetch('/api/update-engine', {{ method: 'POST' }});
    const data = await res.json();
    if (!res.ok && !data.running) {{
      msg.textContent = 'Failed to start update: ' + (data.error || res.status);
      btn.disabled = false;
      icon.classList.remove('spin');
      return;
    }}
    pollUpdateStatus();
  }} catch (err) {{
    msg.innerHTML = 'Could not connect to local server (<code>/api/update-engine</code>). Run <code>docs_site.bat</code> to enable 1-click updates.';
    logBox.textContent = String(err);
    btn.disabled = false;
    icon.classList.remove('spin');
  }}
}}

async function pollUpdateStatus() {{
  if (updatePollTimer) clearTimeout(updatePollTimer);
  const msg = document.getElementById('update-status-msg');
  const stepsEl = document.getElementById('update-steps');
  const logBox = document.getElementById('update-log');
  const btn = document.getElementById('btn-update-engine');
  const icon = document.getElementById('btn-update-icon');
  const reloadBtn = document.getElementById('btn-reload-site');

  try {{
    const res = await fetch('/api/update-status');
    const st = await res.json();

    stepsEl.innerHTML = (st.steps || []).map(s => `
      <div class="step-pill ${{esc(s.status)}}">
        <span>${{esc(s.label)}}</span>
        <span style="font-size:11px;opacity:0.85;">${{esc(s.status.toUpperCase())}}</span>
      </div>
    `).join('');

    logBox.textContent = (st.logs || []).join('\\n');
    logBox.scrollTop = logBox.scrollHeight;

    if (st.state === 'running') {{
      msg.textContent = `Updating Engine API... (${{st.elapsed_sec || 0}}s) — ${{st.current_step || ''}}`;
      updatePollTimer = setTimeout(pollUpdateStatus, 700);
    }} else if (st.state === 'done') {{
      msg.innerHTML = `<span style="color:#4ade80;font-weight:600;">Update completed in ${{st.elapsed_sec || 0}}s!</span> Reloading...`;
      btn.disabled = false;
      icon.classList.remove('spin');
      reloadBtn.style.display = 'inline-flex';
      setTimeout(() => location.reload(), 1200);
    }} else if (st.state === 'error') {{
      msg.innerHTML = `<span style="color:#f87171;font-weight:600;">Update failed:</span> ${{esc(st.error || 'See log below')}}`;
      btn.disabled = false;
      icon.classList.remove('spin');
    }}
  }} catch (err) {{
    msg.textContent = 'Error checking status: ' + err;
    btn.disabled = false;
    icon.classList.remove('spin');
  }}
}}

function renderNav() {{
  const nav = document.getElementById('left-nav');
  const qVal = document.getElementById('nav-search-input')?.value || '';
  const isAct = (k, i = '') => (route.kind === k && String(route.id) === String(i)) ? 'active' : '';

  const subList = (grp, items, kind) => expandedGroup !== grp ? '' : `
    <div class="nav-sub-list">
      ${{items.map(it => `<div class="nav-sub-item ${{isAct(kind, it.id)}}" onclick="go('${{kind}}','${{it.id}}')">${{esc(it.label)}}</div>`).join('')}}
    </div>`;

  const domList = Object.keys(DOCS.domains).map(d => ({{ id: d, label: d }}));
  const snapList = Object.keys(DOCS.snapshots).map(s => ({{ id: s, label: 'orion.' + s }}));
  const globList = Object.keys(DOCS.globals).map(g => ({{ id: g, label: DOCS.globals[g].class_name }}));
  const rttiList = Object.keys(DOCS.rtti).map(r => ({{ id: r, label: `${{r}} (${{DOCS.rtti[r].length}})` }}));
  const poiList = (DOCS.pois?.families || []).map(p => ({{ id: String(p.index), label: `${{p.index}}: ${{p.name}}` }}));
  const libList = [
    {{ id: 'native', label: 'orion.unsafe / delta' }},
    {{ id: 'events', label: 'orion.events (2.0)' }},
    {{ id: 'builders', label: 'Offline Toolchain' }},
  ];

  const visibleGuides = siteMode === 'nms'
    ? (DOCS.guides_index || []).filter(g => g.universal)
    : (DOCS.guides_index || []);

  if (siteMode === 'nms') {{
    nav.innerHTML = `
      <div class="nav-back" onclick="go('overview','','mbin')">&#x2039; NMS Data Reference</div>
      <div class="nav-search-wrap">
        <svg class="nav-search-icon" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6"><circle cx="7" cy="7" r="4.8"/><path d="M10.8 10.8L14 14"/></svg>
        <input id="nav-search-input" class="nav-search" type="text" value="${{esc(qVal)}}" placeholder="Search structs, enums, POIs..." oninput="onSearch(this.value)" />
      </div>

      <div class="nav-section-lbl">Game Data &amp; Formats</div>
      <div class="nav-row ${{route.kind === 'overview' && route.tab === 'mbin_files' ? 'active' : ''}}" onclick="go('overview','','mbin_files')"><span>MBIN Files (${{DOCS.stats.mbin_files}})</span></div>
      <div class="nav-row ${{route.kind === 'overview' && route.tab === 'mbin' ? 'active' : ''}}" onclick="go('overview','','mbin')"><span>MBIN Schemas (${{DOCS.stats.mbin_structs}})</span></div>
      <div class="nav-row ${{route.kind === 'overview' && route.tab === 'enums' ? 'active' : ''}}" onclick="go('overview','','enums')"><span>Enums (${{DOCS.stats.enums}})</span></div>
      <div class="nav-row ${{route.kind === 'global' ? 'active' : ''}}" onclick="toggleGroup('globals')"><span>Globals (${{globList.length}})</span><span class="nav-chev">${{expandedGroup==='globals'?'&#x25BE;':'&#x203A;'}}</span></div>
      ${{subList('globals', globList, 'global')}}
      <div class="nav-row ${{route.kind === 'poi' ? 'active' : ''}}" onclick="toggleGroup('pois')"><span>Space POIs (${{poiList.length}})</span><span class="nav-chev">${{expandedGroup==='pois'?'&#x25BE;':'&#x203A;'}}</span></div>
      ${{subList('pois', poiList, 'poi')}}

      <div class="nav-section-lbl">Assets &amp; UI</div>
      <div class="nav-row ${{route.kind === 'overview' && route.tab === 'ui_assets' ? 'active' : ''}}" onclick="go('overview','','ui_assets')"><span>UI Textures (${{DOCS.stats.ui_textures}})</span></div>

      <div class="nav-section-lbl">Native Engine (RE)</div>
      <div class="nav-row ${{route.kind === 'rtti' ? 'active' : ''}}" onclick="toggleGroup('rtti')"><span>RTTI &amp; VTables (${{DOCS.stats.rtti_classes}})</span><span class="nav-chev">${{expandedGroup==='rtti'?'&#x25BE;':'&#x203A;'}}</span></div>
      ${{subList('rtti', rttiList, 'rtti')}}
      <div class="nav-row ${{route.kind === 'xref' || (route.kind==='overview' && route.tab==='xrefs') ? 'active' : ''}}" onclick="go('overview','','xrefs')"><span>XRef Functions (${{DOCS.stats.xref_functions}})</span></div>

      <div class="nav-section-lbl">Technical Specs</div>
      <div class="nav-row ${{route.kind === 'guide' || (route.kind==='overview' && route.tab==='guides') ? 'active' : ''}}" onclick="go('overview','','guides')"><span>Guides &amp; Algorithms (${{visibleGuides.length}})</span></div>
    `;
    return;
  }}

  nav.innerHTML = `
    <div class="nav-back" onclick="go('overview','','domains')">&#x2039; OrionCore SDK</div>
    <div class="nav-search-wrap">
      <svg class="nav-search-icon" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6"><circle cx="7" cy="7" r="4.8"/><path d="M10.8 10.8L14 14"/></svg>
      <input id="nav-search-input" class="nav-search" type="text" value="${{esc(qVal)}}" placeholder="Search reference" oninput="onSearch(this.value)" />
    </div>

    <div class="nav-section-lbl">Orion NLM SDK</div>
    <div class="nav-row ${{route.kind === 'overview' ? 'active' : ''}}" onclick="go('overview','','domains')"><span>Overview</span></div>
    <div class="nav-row ${{route.kind === 'domain' ? 'active' : ''}}" onclick="toggleGroup('domains')"><span>Domains (${{domList.length}})</span><span class="nav-chev">${{expandedGroup==='domains'?'&#x25BE;':'&#x203A;'}}</span></div>
    ${{subList('domains', domList, 'domain')}}
    <div class="nav-row ${{route.kind === 'snapshot' ? 'active' : ''}}" onclick="toggleGroup('snapshots')"><span>Snapshots (${{snapList.length}})</span><span class="nav-chev">${{expandedGroup==='snapshots'?'&#x25BE;':'&#x203A;'}}</span></div>
    ${{subList('snapshots', snapList, 'snapshot')}}
    <div class="nav-row ${{route.kind === 'platform' ? 'active' : ''}}" onclick="toggleGroup('libs')"><span>Libraries (${{libList.length}})</span><span class="nav-chev">${{expandedGroup==='libs'?'&#x25BE;':'&#x203A;'}}</span></div>
    ${{subList('libs', libList, 'platform')}}
    <div class="nav-row" onclick="go('overview','','events')"><span>Event Schemas (${{DOCS.platform.events.schemas.length}})</span></div>

    <div class="nav-section-lbl">Game Data &amp; Native Engine</div>
    <div class="nav-row ${{route.kind === 'mbin' || (route.kind==='overview' && route.tab==='mbin') ? 'active' : ''}}" onclick="go('overview','','mbin')"><span>MBIN Schemas (${{DOCS.stats.mbin_structs}})</span></div>
    <div class="nav-row ${{route.kind === 'enum' || (route.kind==='overview' && route.tab==='enums') ? 'active' : ''}}" onclick="go('overview','','enums')"><span>Enums (${{DOCS.stats.enums}})</span></div>
    <div class="nav-row ${{route.kind === 'global' ? 'active' : ''}}" onclick="toggleGroup('globals')"><span>Live Globals (${{globList.length}})</span><span class="nav-chev">${{expandedGroup==='globals'?'&#x25BE;':'&#x203A;'}}</span></div>
    ${{subList('globals', globList, 'global')}}
    <div class="nav-row ${{route.kind === 'rtti' ? 'active' : ''}}" onclick="toggleGroup('rtti')"><span>RTTI Classes (${{DOCS.stats.rtti_classes}})</span><span class="nav-chev">${{expandedGroup==='rtti'?'&#x25BE;':'&#x203A;'}}</span></div>
    ${{subList('rtti', rttiList, 'rtti')}}
    <div class="nav-row ${{route.kind === 'xref' ? 'active' : ''}}" onclick="go('overview','','xrefs')"><span>XRef Functions (${{DOCS.stats.xref_functions}})</span></div>
    <div class="nav-row ${{route.kind === 'poi' ? 'active' : ''}}" onclick="toggleGroup('pois')"><span>Space POIs (${{poiList.length}})</span><span class="nav-chev">${{expandedGroup==='pois'?'&#x25BE;':'&#x203A;'}}</span></div>
    ${{subList('pois', poiList, 'poi')}}
    <div class="nav-row ${{route.kind === 'overview' && route.tab === 'ui_assets' ? 'active' : ''}}" onclick="go('overview','','ui_assets')"><span>UI Textures (${{DOCS.stats.ui_textures}})</span></div>
    <div class="nav-row ${{route.kind === 'guide' || (route.kind==='overview' && route.tab==='guides') ? 'active' : ''}}" onclick="go('overview','','guides')"><span>Guides (${{visibleGuides.length}})</span></div>
  `;
}}

function setBread(parts) {{
  document.getElementById('breadcrumb').innerHTML = parts.map((p, idx) =>
    idx === parts.length - 1 ? `<span class="cur">${{esc(p)}}</span>` : `<span>${{esc(p)}}</span> <span>/</span>`
  ).join(' ');
}}

function setTOC(title, items) {{
  const toc = document.getElementById('right-toc');
  if (!items.length) {{ toc.innerHTML = ''; return; }}
  toc.innerHTML = `<div class="toc-head">${{esc(title)}}</div>` + items.map((it, i) =>
    `<a class="toc-link ${{it.sub ? 'toc-sub' : ''}} ${{i === 0 ? 'active' : ''}}" href="#${{it.id}}">${{it.icon || ''}}<span>${{esc(it.label)}}</span></a>`
  ).join('');
}}

function renderAZGrid(items, kindResolver) {{
  const groups = {{}};
  for (const it of items) {{
    const ch = (it.label[0] || '#').toUpperCase();
    (groups[ch] = groups[ch] || []).push(it);
  }}
  return Object.keys(groups).sort().map(letter => `
    <div id="az-${{letter}}" class="az-header">
      <span class="az-letter">${{letter}}</span>
      <span class="az-count">${{groups[letter].length}} Items</span>
    </div>
    <div class="dir-grid">
      ${{groups[letter].map(it => `<div class="dir-item" onclick="${{kindResolver(it)}}">${{it.icon || ICON_CUBE_PROP}}<span>${{esc(it.label)}}</span></div>`).join('')}}
    </div>
  `).join('');
}}

function renderPoiOverview() {{
  const pois = DOCS.pois || {{ families: [], categories: {{}} }};
  const cats = Object.keys(pois.categories || {{}});
  const byIdx = {{}};
  for (const f of (pois.families || [])) byIdx[f.index] = f;

  let out = `
    <div class="summary-box" style="margin-bottom:18px;">
      <div class="summary-row">
        ${{ICON_POI}}<span class="sig-name">Source</span>
        <span class="sig-type">${{esc(pois.source || 'canonical')}}</span>
        <span class="sig-meta">${{pois.total_families || 14}} POI Families · ${{pois.total_items || 0}} Table Items · Live MBIN: ${{pois.live_mbin_parsed ? 'YES' : 'Fallback Schema'}}</span>
      </div>
    </div>
  `;

  for (const cat of cats) {{
    const list = pois.categories[cat] || [];
    out += `
      <div id="poi-cat-${{cat.replace(/[^a-zA-Z0-9]/g,'-')}}" class="az-header">
        <span class="az-letter">${{esc(cat)}}</span>
        <span class="az-count">${{list.length}} Families</span>
      </div>
      <div class="poi-card-grid">
        ${{list.map(item => {{
          const f = byIdx[item.index];
          const ab = f.allowed_in_abandoned === null ? 'Schema' : (f.allowed_in_abandoned ? 'Abandoned: YES' : 'Abandoned: NO');
          const em = f.allowed_in_empty === null ? 'Schema' : (f.allowed_in_empty ? 'Empty: YES' : 'Empty: NO');
          return `
            <div class="poi-card" onclick="go('poi','${{f.index}}')">
              <div class="poi-card-top">
                <span class="poi-card-title">${{ICON_POI}} #${{f.index}} ${{esc(f.name)}}</span>
                <span class="badge badge-cat">${{f.total_items}} items</span>
              </div>
              <p class="poi-card-desc">${{esc(f.description)}}</p>
              <div class="poi-card-meta">
                <span class="badge ${{f.allowed_in_abandoned ? 'badge-ok' : (f.allowed_in_abandoned === false ? 'badge-no' : '')}}">${{ab}}</span>
                <span class="badge ${{f.allowed_in_empty ? 'badge-ok' : (f.allowed_in_empty === false ? 'badge-no' : '')}}">${{em}}</span>
              </div>
            </div>
          `;
        }}).join('')}}
      </div>
    `;
  }}
  return out;
}}

function renderPage() {{
  const main = document.getElementById('main-content');
  const {{ kind, id, tab }} = route;

  if (kind === 'overview') {{
    setBread(['Learn', 'Orion NLM API', 'Overview']);
    const tabDesc = {{
      domains: 'Categorized game domains with curated recipes (`orion.domains.recipe`) and Symbol Pack actions.',
      globals: 'Live Globals expose all 34 in-memory Gc*Globals singletons directly synced to NMS RAM (`orion.globals`).',
      rtti: 'RTTI Classes discovered from NMS.exe with VTable RVAs, inferred x64 signatures, and Active Slot Prober (`orion.rtti`).',
      xrefs: 'Non-virtual gameplay functions discovered via .rdata string XRefs and .pdata bounds.',
      pois: 'All 14 deterministic Space POI families (`cGcSpacePoiType` 0..13) mapped and categorized from `SPACEPOITABLE.MBIN`.',
      mbin_files: "Complete directory of No Man's Sky `.MBIN` data, global, and UI files grouped by subsystem, with `.pak` source, auto-linked struct schemas, and 1-click Orion MXML boilerplate.",
      mbin: "All 2,900+ native No Man's Sky MBIN structs grouped by subsystem (offsets, sizes, field types, hashes, clickable type cross-links).",
      enums: "All 829+ native C++ Enums extracted from NMS.exe (`cGcBiomeType`, `cGcAlienRace`, `cGcSpacePoiType`, etc.).",
      ui_assets: "9,786 vanilla NMS UI textures & icons across 349 folders + official Hello Games color/typography design tokens.",
      guides: "Complete OrionCore & No Man's Sky reverse-engineering technical guides (3D PBR, Bones/Animations, Space POIs, Shaders, Architecture).",
      snapshots: 'Typed snapshots across `orion.player`, `orion.environment`, `orion.universe`, `orion.world`, and `orion.ui`.',
      events: 'Event System 2.0 native + derived lifecycle events with wildcard `*`, predicates, and history.',
      libraries: 'Microkernel (`orion.unsafe`), DynamicArray patching (`orion.delta`), and offline toolchain builders.',
    }}[tab];

    let bodyHtml = '';
    if (tab === 'domains') {{
      const items = Object.keys(DOCS.domains).map(d => ({{ id: d, label: d, icon: ICON_CUBE_METHOD }}));
      bodyHtml = renderAZGrid(items, it => `go('domain','${{it.id}}')`);
    }} else if (tab === 'globals') {{
      const items = Object.keys(DOCS.globals).map(g => ({{ id: g, label: DOCS.globals[g].class_name, icon: ICON_CUBE_PROP }}));
      bodyHtml = renderAZGrid(items, it => `go('global','${{it.id}}')`);
    }} else if (tab === 'rtti') {{
      const items = [];
      for (const [dom, lst] of Object.entries(DOCS.rtti)) {{
        for (const c of lst) items.push({{ id: dom, label: c.class_name, icon: ICON_DOT }});
      }}
      items.sort((a, b) => a.label.localeCompare(b.label));
      bodyHtml = renderAZGrid(items, it => `go('rtti','${{it.id}}')`);
    }} else if (tab === 'xrefs') {{
      const items = [];
      for (const [dom, lst] of Object.entries(DOCS.xrefs || {{}})) {{
        for (const f of lst) items.push({{ id: dom, label: f.name, icon: ICON_CUBE_METHOD }});
      }}
      items.sort((a, b) => a.label.localeCompare(b.label));
      bodyHtml = renderAZGrid(items, it => `go('xref','${{it.id}}')`);
    }} else if (tab === 'pois') {{
      bodyHtml = renderPoiOverview();
    }} else if (tab === 'mbin_files') {{
      const catEntries = Object.entries(DOCS.mbin_file_cats || {{}});
      if (!DOCS.mbin_file_cats?.[activeFileCat] && catEntries.length) activeFileCat = catEntries[0][0];
      const pills = catEntries.map(([c, cnt]) => `<span class="pill ${{activeFileCat===c?'active':''}}" onclick="activeFileCat='${{c.replace(/'/g,"\\\\'")}}';renderPage()">${{esc(c)}} (${{cnt}})</span>`).join('');
      bodyHtml = `
        <div class="pill-bar">${{pills}}</div>
        <div style="margin-bottom:12px;">
          <input class="nav-search" style="max-width:420px;" type="text" value="${{esc(fileFilterQuery)}}" placeholder="Filtrar arquivos .MBIN nesta categoria..." oninput="fileFilterQuery=this.value;renderMbinFileRows()" />
        </div>
        <div id="mbin-files-root" class="summary-box"><div class="summary-row">Loading MBIN file directory...</div></div>
      `;
      setTimeout(() => ensureDataModule('mbin_files', 'ORION_DATA_MBIN_FILES', () => renderMbinFileRows()), 0);
    }} else if (tab === 'mbin') {{
      const catCounts = DOCS.mbin_struct_cats || {{}};
      const allCats = ['All', ...Object.keys(catCounts).sort()];
      const pills = allCats.map(c => {{
        const cnt = c === 'All' ? DOCS.stats.mbin_structs : (catCounts[c] || 0);
        return `<span class="pill ${{activeStructCat===c?'active':''}}" onclick="activeStructCat='${{c.replace(/'/g,"\\\\'")}}';renderPage()">${{esc(c)}} (${{cnt}})</span>`;
      }}).join('');
      const filtered = (DOCS.mbin_index || []).filter(x => activeStructCat === 'All' || x.c === activeStructCat);
      const items = filtered.map(x => ({{ id: x.n, label: x.n, icon: ICON_CUBE_PROP }}));
      bodyHtml = `<div class="pill-bar">${{pills}}</div>` + renderAZGrid(items, it => `go('mbin','${{it.id}}')`);
    }} else if (tab === 'enums') {{
      const items = (DOCS.enum_names || []).map(x => ({{ id: x, label: x, icon: ICON_DOT }}));
      bodyHtml = renderAZGrid(items, it => `go('enum','${{it.id}}')`);
    }} else if (tab === 'ui_assets') {{
      bodyHtml = '<div id="ui-assets-root" class="summary-box"><div class="summary-row">Loading 9,786 vanilla UI textures &amp; design tokens...</div></div>';
      setTimeout(() => ensureDataModule('ui_assets', 'ORION_DATA_UI_ASSETS', data => {{
        const root = document.getElementById('ui-assets-root');
        if (!root || !data) return;
        const cols = (data.tokens?.top_bg_colors || []).slice(0, 12).map(c => {{
          const hex = c.hex || c[0] || '#222';
          return `<span class="badge" style="display:inline-flex;align-items:center;gap:6px;"><span style="width:10px;height:10px;border-radius:2px;background:${{esc(hex)}};display:inline-block;"></span>${{esc(hex)}}</span>`;
        }}).join(' ');
        const rows = Object.entries(data.buckets || {{}}).slice(0, 120).map(([folder, info]) => `
          <div class="summary-row">
            ${{ICON_CUBE_PROP}}<span class="sig-name">${{esc(folder)}}</span>
            <span class="sig-meta">${{info.count || 0}} .DDS · e.g. <code>${{esc((info.samples||[])[0] || '')}}</code></span>
          </div>
        `).join('');
        root.innerHTML = (cols ? `<div class="summary-row" style="gap:8px;"><strong>Design Palette:</strong> ${{cols}}</div>` : '') + rows;
      }}), 0);
    }} else if (tab === 'guides') {{
      const glist = siteMode === 'nms' ? (DOCS.guides_index || []).filter(g => g.universal) : (DOCS.guides_index || []);
      bodyHtml = `<div class="summary-box">${{glist.map(g => `<div class="summary-row">${{ICON_CUBE_METHOD}}<span class="sig-name" onclick="go('guide','${{g.id}}')">${{esc(g.title)}}</span><span class="sig-meta">${{esc(g.id)}}.md</span></div>`).join('')}}</div>`;
    }} else if (tab === 'snapshots') {{
      const items = Object.keys(DOCS.snapshots).map(s => ({{ id: s, label: DOCS.snapshots[s].title, icon: ICON_CUBE_PROP }}));
      bodyHtml = renderAZGrid(items, it => `go('snapshot','${{it.id}}')`);
    }} else if (tab === 'events') {{
      const items = DOCS.platform.events.schemas.map(s => ({{ id: 'events', label: s.name, icon: ICON_CUBE_METHOD }}));
      bodyHtml = renderAZGrid(items, () => `go('platform','events')`);
    }} else if (tab === 'libraries') {{
      const items = [
        {{ id: 'native', label: 'Microkernel & Unsafe (orion.unsafe / delta)', icon: ICON_CUBE_METHOD }},
        {{ id: 'events', label: 'Event System 2.0 (orion.events)', icon: ICON_CUBE_METHOD }},
        {{ id: 'builders', label: 'Offline Toolchain (MBIN / 3D / SDK)', icon: ICON_CUBE_PROP }},
      ];
      bodyHtml = renderAZGrid(items, it => `go('platform','${{it.id}}')`);
    }}

    const isNms = (siteMode === 'nms');
    const gCount = isNms ? (DOCS.guides_index || []).filter(g => g.universal).length : DOCS.stats.guides;
    setBread(isNms ? ["No Man's Sky", 'Engine & Data Reference', 'Overview'] : ['Learn', 'Orion NLM SDK', 'Overview']);
    const tabsHtml = isNms ? `
        <div class="u-tab ${{tab==='mbin_files'?'active':''}}" onclick="go('overview','','mbin_files')">MBIN Files (${{DOCS.stats.mbin_files}})</div>
        <div class="u-tab ${{tab==='mbin'?'active':''}}" onclick="go('overview','','mbin')">MBIN Schemas (${{DOCS.stats.mbin_structs}})</div>
        <div class="u-tab ${{tab==='enums'?'active':''}}" onclick="go('overview','','enums')">Enums (${{DOCS.stats.enums}})</div>
        <div class="u-tab ${{tab==='globals'?'active':''}}" onclick="go('overview','','globals')">Globals (${{DOCS.stats.globals_singletons}})</div>
        <div class="u-tab ${{tab==='pois'?'active':''}}" onclick="go('overview','','pois')">Space POIs (${{DOCS.stats.poi_families}})</div>
        <div class="u-tab ${{tab==='ui_assets'?'active':''}}" onclick="go('overview','','ui_assets')">UI Textures (${{DOCS.stats.ui_textures}})</div>
        <div class="u-tab ${{tab==='rtti'?'active':''}}" onclick="go('overview','','rtti')">RTTI &amp; VTables (${{DOCS.stats.rtti_classes}})</div>
        <div class="u-tab ${{tab==='xrefs'?'active':''}}" onclick="go('overview','','xrefs')">XRef Functions (${{DOCS.stats.xref_functions}})</div>
        <div class="u-tab ${{tab==='guides'?'active':''}}" onclick="go('overview','','guides')">Specs &amp; Guides (${{gCount}})</div>
    ` : `
        <div class="u-tab ${{tab==='domains'?'active':''}}" onclick="go('overview','','domains')">Domains (${{DOCS.stats.domains}})</div>
        <div class="u-tab ${{tab==='globals'?'active':''}}" onclick="go('overview','','globals')">Live Globals (${{DOCS.stats.globals_singletons}})</div>
        <div class="u-tab ${{tab==='rtti'?'active':''}}" onclick="go('overview','','rtti')">RTTI Classes (${{DOCS.stats.rtti_classes}})</div>
        <div class="u-tab ${{tab==='xrefs'?'active':''}}" onclick="go('overview','','xrefs')">XRef Functions (${{DOCS.stats.xref_functions}})</div>
        <div class="u-tab ${{tab==='pois'?'active':''}}" onclick="go('overview','','pois')">Space POIs (${{DOCS.stats.poi_families}})</div>
        <div class="u-tab ${{tab==='mbin'?'active':''}}" onclick="go('overview','','mbin')">MBIN Schemas (${{DOCS.stats.mbin_structs}})</div>
        <div class="u-tab ${{tab==='enums'?'active':''}}" onclick="go('overview','','enums')">Enums (${{DOCS.stats.enums}})</div>
        <div class="u-tab ${{tab==='ui_assets'?'active':''}}" onclick="go('overview','','ui_assets')">UI Textures (${{DOCS.stats.ui_textures}})</div>
        <div class="u-tab ${{tab==='guides'?'active':''}}" onclick="go('overview','','guides')">Guides (${{gCount}})</div>
        <div class="u-tab ${{tab==='snapshots'?'active':''}}" onclick="go('overview','','snapshots')">Snapshots (5)</div>
        <div class="u-tab ${{tab==='events'?'active':''}}" onclick="go('overview','','events')">Events (${{DOCS.platform.events.schemas.length}})</div>
        <div class="u-tab ${{tab==='libraries'?'active':''}}" onclick="go('overview','','libraries')">Libraries (3)</div>
    `;
    main.innerHTML = isNms ? `
      <h1 class="page-title">No Man's Sky — Engine &amp; Data Reference</h1>
      <p class="page-desc">Universal modding reference extracted directly from <code>NMS.exe</code> and game <code>.PAK</code> archives — built for <strong>OrionMBIN / MXML</strong>, <strong>Luau</strong>, <strong>C++</strong>, <strong>3D/PBR</strong>, and <strong>UI</strong> modders.</p>
      <p class="page-sub">${{DOCS.stats.mbin_structs}} MBIN structs · ${{DOCS.stats.enums}} enums · ${{DOCS.stats.globals_singletons}} Globals (${{DOCS.stats.globals_fields}} fields) · ${{DOCS.stats.poi_families}} Space POI families (${{DOCS.stats.poi_items}} items) · ${{DOCS.stats.ui_textures}} UI textures · ${{DOCS.stats.rtti_classes}} RTTI classes · ${{DOCS.stats.xref_functions}} XRefs.</p>
      <div class="u-tabs">${{tabsHtml}}</div>
      <p class="page-sub">${{tabDesc}}</p>
      ${{bodyHtml}}
    ` : `
      <h1 class="page-title">Orion NLM SDK &amp; Engine Reference</h1>
      <p class="page-desc">Build high-performance, sandboxed No Man's Sky mods with the Orion NLM SDK (<code>@orion/v1</code>).</p>
      <p class="page-sub">Documents ${{DOCS.stats.domains}} domains, ${{DOCS.stats.globals_singletons}} Live Globals (${{DOCS.stats.globals_fields}} fields), ${{DOCS.stats.rtti_classes}} RTTI classes (${{DOCS.stats.rtti_methods}} VTables), ${{DOCS.stats.xref_functions}} XRef functions, ${{DOCS.stats.mbin_structs}} MBIN schemas, and all ${{DOCS.stats.poi_families}} Space POI families.</p>
      <div class="u-tabs">${{tabsHtml}}</div>
      <p class="page-sub">${{tabDesc}}</p>
      ${{bodyHtml}}
    `;
    setTOC('Overview', [{{ id: 'main-content', label: 'Directory' }}]);
    return;
  }}

  if (kind === 'poi') {{
    const f = (DOCS.pois?.families || []).find(x => String(x.index) === String(id));
    if (!f) {{ go('overview', '', 'pois'); return; }}
    setBread(['OrionCore API', 'Space POIs', f.category, f.name]);
    const genHtml = (f.generation_blocks || []).map(b => `
      <div class="summary-row">
        ${{ICON_POI}}<span class="sig-name">GenVersion ${{b.generation_version}}</span>
        <span class="sig-type">Weights: [${{(b.spawn_count_weights || []).join(', ')}}]</span>
        <span class="sig-meta">HiddenExtras: ${{b.num_forced_hidden_extras}} · Abandoned: ${{b.allowed_in_abandoned}} · Empty: ${{b.allowed_in_empty}}</span>
      </div>
    `).join('');
    const itemsHtml = (f.items || []).map(it => `
      <div class="summary-row">
        ${{ICON_CUBE_PROP}}<span class="sig-name">${{esc(it.id)}}</span>
        <span class="sig-type">${{esc(it.initial_discovery_level)}}</span>
        <span class="sig-meta">GenV ${{it.generation_version}} · Abandoned: ${{it.allowed_in_abandoned}} · Empty: ${{it.allowed_in_empty}}</span>
      </div>
    `).join('');
    main.innerHTML = `
      <h1 class="page-title">${{ICON_POI}} #${{f.index}} ${{esc(f.name)}}</h1>
      <p class="page-desc">${{esc(f.description)}}</p>
      <div style="display:flex;gap:8px;margin-bottom:14px;">
        <span class="badge badge-cat">${{esc(f.category)}}</span>
        <span class="badge">cGcSpacePoiType = ${{f.index}}</span>
        <span class="badge">${{f.total_items}} items in SPACEPOITABLE</span>
      </div>
      <hr class="divider" />
      <h2 id="spawn-data" class="section-h">GenerationData Spawn Rules</h2>
      <div class="summary-box">${{genHtml || '<div class="summary-row">Click "Atualizar Engine API" with NMS installed to extract live SpawnCountWeights from SPACEPOITABLE.MBIN.</div>'}}</div>
      <h2 id="poi-items" class="section-h">Table Items (${{f.total_items}})</h2>
      <div class="summary-box">${{itemsHtml || '<div class="summary-row">No live SPACEPOITABLE.MBIN items extracted yet.</div>'}}</div>
    `;
    setTOC(f.name, [{{ id: 'spawn-data', label: 'Spawn Rules' }}, {{ id: 'poi-items', label: 'Table Items' }}]);
    return;
  }}

  if (kind === 'mbin') {{
    setBread(['Universal NMS Data', 'MBIN Schemas', id]);
    main.innerHTML = `<h1 class="page-title">${{ICON_CUBE_PROP}} ${{esc(id)}}</h1><p class="page-sub">Loading MBIN struct schema...</p>`;
    ensureDataModule('mbin_schemas', 'ORION_DATA_MBIN', db => {{
      const st = db && db[id];
      if (!st) {{ main.innerHTML = `<h1 class="page-title">${{esc(id)}}</h1><p class="page-desc">Schema not found.</p>`; return; }}
      const rows = (st.members || []).map(m => `
        <div class="summary-row">
          ${{ICON_CUBE_PROP}}<span class="sig-name">${{esc(m.n)}}</span>: ${{renderTypeLink(m.t)}}
          <span class="sig-meta">offset ${{m.o}} · size ${{m.s}}B${{m.c > 1 ? ' · count ' + m.c : ''}}${{m.e ? ' · enum(' + Object.keys(m.e).length + ')' : ''}}</span>
        </div>
      `).join('');
      const sampleField = (st.members && st.members[0]) ? st.members[0].n : 'FieldName';
      main.innerHTML = `
        <h1 class="page-title">${{ICON_CUBE_PROP}} ${{esc(id)}}</h1>
        <p class="page-desc">Native NMS MBIN struct — usable in <strong>OrionMBIN / MXML</strong>, <strong>C++</strong>, <strong>Luau</strong>, and <strong>OrionCore</strong>.</p>
        <div style="display:flex;gap:8px;margin-bottom:14px;">
          <span class="badge badge-cat">Size: ${{st.size}} bytes (0x${{st.size.toString(16).toUpperCase()}})</span>
          <span class="badge">Fields: ${{(st.members||[]).length}}</span>
          <span class="badge">Hash: ${{esc(st.hash)}}</span>
        </div>
        <hr class="divider" />
        <h2 id="fields" class="section-h">Struct Layout (${{(st.members||[]).length}} fields)</h2>
        <div class="summary-box">${{rows || '<div class="summary-row">Empty struct.</div>'}}</div>
        <h2 id="mxml-snippet" class="section-h">MXML Snippet</h2>
        <pre>&lt;Data template="${{esc(id)}}"&gt;
  &lt;Property name="${{esc(sampleField)}}" value="..." /&gt;
&lt;/Data&gt;</pre>
      `;
      setTOC(id, [{{ id: 'fields', label: 'Struct Layout' }}, {{ id: 'mxml-snippet', label: 'MXML Snippet' }}]);
    }});
    return;
  }}

  if (kind === 'enum') {{
    setBread(['Universal NMS Data', 'Enums', id]);
    main.innerHTML = `<h1 class="page-title">${{ICON_DOT}} ${{esc(id)}}</h1><p class="page-sub">Loading enum values...</p>`;
    ensureDataModule('enums', 'ORION_DATA_ENUMS', db => {{
      const en = db && db[id];
      if (!en) {{ main.innerHTML = `<h1 class="page-title">${{esc(id)}}</h1><p class="page-desc">Enum not found.</p>`; return; }}
      const entries = Object.entries(en.values || {{}}).sort((a,b) => Number(a[0]) - Number(b[0]));
      main.innerHTML = `
        <h1 class="page-title">${{ICON_DOT}} ${{esc(id)}}</h1>
        <p class="page-desc">Native NMS Enum on <code>${{esc(en.owner)}}.${{esc(en.field)}}</code> (${{entries.length}} values).</p>
        <hr class="divider" />
        <div class="summary-box">
          ${{entries.map(([k,v]) => `<div class="summary-row"><span class="badge">${{esc(k)}}</span><span class="sig-name">${{esc(v)}}</span></div>`).join('')}}
        </div>
      `;
      setTOC(id, []);
    }});
    return;
  }}

  if (kind === 'guide') {{
    setBread(['Universal NMS Data', 'Guides', id]);
    main.innerHTML = `<h1 class="page-title">${{esc(id)}}</h1><p class="page-sub">Loading guide...</p>`;
    ensureDataModule('guides', 'ORION_DATA_GUIDES', db => {{
      const g = db && db[id];
      if (!g) {{ main.innerHTML = `<h1 class="page-title">${{esc(id)}}</h1><p class="page-desc">Guide not found.</p>`; return; }}
      main.innerHTML = `
        <h1 class="page-title">${{esc(g.title)}}</h1>
        <p class="page-sub">Source: <code>docs/${{esc(g.id)}}.md</code></p>
        <hr class="divider" />
        <pre style="white-space:pre-wrap;font-family:inherit;line-height:1.65;">${{esc(g.markdown)}}</pre>
      `;
      setTOC(g.title, []);
    }});
    return;
  }}

  if (kind === 'search') {{
    setBread(['Learn', 'OrionCore API', `Search: "${{id}}"`]);
    const q = id.toLowerCase();
    const domHits = [];
    for (const [d, dm] of Object.entries(DOCS.domains)) {{
      if (d.toLowerCase().includes(q)) domHits.push({{ d, m: null }});
      for (const m of dm.methods) if ((d + '.' + m.name).toLowerCase().includes(q)) domHits.push({{ d, m }});
    }}
    const globHits = [];
    for (const [g, gm] of Object.entries(DOCS.globals)) {{
      for (const f of gm.fields) if ((g + '.' + f.name + ' ' + gm.class_name).toLowerCase().includes(q)) globHits.push({{ g, cls: gm.class_name, f }});
    }}
    const rttiHits = [];
    for (const lst of Object.values(DOCS.rtti)) {{
      for (const c of lst) if (c.class_name.toLowerCase().includes(q)) rttiHits.push(c);
    }}
    const poiHits = (DOCS.pois?.families || []).filter(f =>
      (f.name + ' ' + f.category + ' ' + f.description).toLowerCase().includes(q)
    );
    const mbinHits = (DOCS.mbin_index || []).filter(x => x.n.toLowerCase().includes(q));
    const enumHits = (DOCS.enum_names || []).filter(x => x.toLowerCase().includes(q));
    main.innerHTML = `
      <h1 class="page-title">Search: "${{esc(id)}}"</h1>
      <p class="page-sub">${{mbinHits.length}} MBIN structs · ${{enumHits.length}} Enums · ${{domHits.length}} domains · ${{globHits.length}} Live Globals · ${{rttiHits.length}} RTTI · ${{poiHits.length}} Space POIs</p>
      <hr class="divider" />
      <h2 class="section-h">MBIN Structs</h2>
      <div class="summary-box">${{mbinHits.slice(0,30).map(x => `<div class="summary-row">${{ICON_CUBE_PROP}}<span class="sig-name" onclick="go('mbin','${{x.n}}')">${{esc(x.n)}}</span><span class="sig-meta">${{x.s}}B · ${{x.m}} fields</span></div>`).join('') || '<div class="summary-row">No MBIN matches.</div>'}}</div>
      <h2 class="section-h">Enums</h2>
      <div class="summary-box">${{enumHits.slice(0,30).map(x => `<div class="summary-row">${{ICON_DOT}}<span class="sig-name" onclick="go('enum','${{x}}')">${{esc(x)}}</span><span class="sig-meta">Enum</span></div>`).join('') || '<div class="summary-row">No Enum matches.</div>'}}</div>
      <h2 class="section-h">Space POI Families</h2>
      <div class="summary-box">${{poiHits.map(f => `<div class="summary-row">${{ICON_POI}}<span class="sig-name" onclick="go('poi','${{f.index}}')">#${{f.index}} ${{esc(f.name)}}</span><span class="sig-type">${{esc(f.category)}}</span><span class="sig-meta">${{f.total_items}} items</span></div>`).join('') || '<div class="summary-row">No POI matches.</div>'}}</div>
      <h2 class="section-h">Domains &amp; Methods</h2>
      <div class="summary-box">${{domHits.slice(0,30).map(h => h.m ? `<div class="summary-row">${{ICON_CUBE_METHOD}}<span class="sig-name" onclick="go('domain','${{h.d}}')">${{h.d}}.${{esc(h.m.name)}}</span>(${{esc(h.m.params)}}): <span class="sig-type">${{esc(h.m.ret)}}</span><span class="sig-meta">${{esc(h.m.kind)}}</span></div>` : `<div class="summary-row">${{ICON_CUBE_PROP}}<span class="sig-name" onclick="go('domain','${{h.d}}')">${{h.d}}</span><span class="sig-meta">Domain</span></div>`).join('') || '<div class="summary-row">No domain matches.</div>'}}</div>
      <h2 class="section-h">Live Globals</h2>
      <div class="summary-box">${{globHits.slice(0,40).map(h => `<div class="summary-row">${{ICON_CUBE_PROP}}<span class="sig-name" onclick="go('global','${{h.g}}')">orion.globals.${{h.g}}.${{esc(h.f.name)}}</span>: <span class="sig-type">${{esc(h.f.type)}}</span><span class="sig-meta">@ ${{h.f.offset}}</span></div>`).join('') || '<div class="summary-row">No Globals matches.</div>'}}</div>
      <h2 class="section-h">RTTI Classes</h2>
      <div class="summary-box">${{rttiHits.slice(0,30).map(c => `<div class="summary-row">${{ICON_DOT}}<span class="sig-name" onclick="go('rtti','${{c.domain}}')">${{esc(c.class_name)}}</span><span class="sig-meta">${{c.domain}} · ${{c.slots}} slots</span></div>`).join('') || '<div class="summary-row">No RTTI matches.</div>'}}</div>
    `;
    setTOC('Search', []);
    return;
  }}

  if (kind === 'domain') {{
    const dm = DOCS.domains[id];
    setBread(['OrionLuauAPI', 'Domains', id]);
    const propsHtml = dm.props.map(p => `<div class="summary-row">${{ICON_CUBE_PROP}}<span class="sig-name">${{esc(p.name)}}</span>: <span class="sig-type">${{esc(p.type)}}</span><span class="sig-meta">struct field</span></div>`).join('');
    const methHtml = dm.methods.map(m => `<div class="summary-row">${{ICON_CUBE_METHOD}}<span class="sig-name">${{esc(m.name)}}</span>(${{esc(m.params)}}): <span class="sig-type">${{esc(m.ret)}}</span><span class="sig-meta">${{esc(m.kind)}}</span></div>`).join('');
    main.innerHTML = `
      <h1 class="page-title">${{ICON_CUBE_METHOD}} ${{esc(id)}}</h1>
      <p class="page-desc">Categorized domain exposed via <code>orion.domains</code> and <code>orion.globals</code>.</p>
      <hr class="divider" />
      <h2 id="summary" class="section-h">Summary</h2>
      ${{dm.props.length ? `<h3 class="sub-h">Properties</h3><div class="summary-box">${{propsHtml}}</div>` : ''}}
      ${{dm.methods.length ? `<h3 class="sub-h">Methods &amp; Curated Recipes</h3><div class="summary-box">${{methHtml}}</div>` : '<div class="summary-box"><div class="summary-row">Ready for Symbol Pack actions/fields.</div></div>'}}
      <h2 id="example" class="section-h">Luau Example</h2>
      <pre>${{esc(dm.example)}}</pre>
    `;
    setTOC(id, [{{ id: 'summary', label: 'Summary' }}, {{ id: 'example', label: 'Luau Example' }}]);
    return;
  }}

  if (kind === 'global') {{
    const gm = DOCS.globals[id];
    const isNms = (siteMode === 'nms');
    setBread([isNms ? 'NMS Reference' : 'OrionLuauAPI', 'Globals', gm.class_name]);
    const rows = gm.fields.map(f => `<div class="summary-row">${{ICON_CUBE_PROP}}<span class="sig-name">${{esc(f.name)}}</span>: <span class="sig-type">${{esc(f.type)}}</span><span class="sig-meta">${{f.offset}} · ${{f.conf}}%</span></div>`).join('');
    const sampleField = gm.fields[0] ? gm.fields[0].name : 'FieldName';
    const exampleHtml = isNms ? `
      <h2 id="example" class="section-h">Orion Delta &amp; Native Memory Reference</h2>
      <pre>// Orion Delta (${{esc(gm.class_name.toUpperCase())}}.GLOBAL.MBIN)
{{
  "format": "orion.mbin_delta.v1",
  "target": "globals/${{esc(gm.class_name.toLowerCase())}}.global.mbin",
  "ops": [{{ "op": "set", "path": "", "values": {{ "${{esc(sampleField)}}": "NEW_VALUE" }} }}]
}}

// Native C++ / OrionReflect:
// Singleton Base = NMS.exe + ${{gm.rva}}
// ${{esc(sampleField)}} = *(Singleton Base + ${{gm.fields[0] ? gm.fields[0].offset : '0x0'}})</pre>
    ` : `
      <h2 id="example" class="section-h">Luau Example</h2>
      <pre>local orion = require("@orion/v1")
orion.globals.beginBatch()
local cur = orion.globals.get("${{esc(id)}}", "${{esc(sampleField)}}")
orion.globals.commitBatch()</pre>
    `;
    main.innerHTML = `
      <h1 class="page-title">${{ICON_CUBE_PROP}} ${{esc(gm.class_name)}}</h1>
      <p class="page-desc">In-memory global singleton at <code>NMS.exe + ${{gm.rva}}</code> (${{gm.fields.length}} verified fields, 1:1 with <code>${{esc(gm.class_name.toUpperCase())}}.GLOBAL.MBIN</code>).</p>
      <hr class="divider" />
      <h2 id="summary" class="section-h">Summary</h2>
      <h3 class="sub-h">Fields (${{gm.fields.length}})</h3>
      <div class="summary-box">${{rows || '<div class="summary-row">No scalar fields mapped.</div>'}}</div>
      ${{exampleHtml}}
    `;
    setTOC(gm.class_name, [{{ id: 'summary', label: 'Summary' }}, {{ id: 'example', label: 'Example' }}]);
    return;
  }}

  if (kind === 'snapshot') {{
    const sn = DOCS.snapshots[id];
    setBread(sn.breadcrumb);
    const propsHtml = sn.props.map(p => `<div class="summary-row">${{ICON_CUBE_PROP}}<span class="sig-name">${{esc(p.name)}}</span>: <span class="sig-type">${{esc(p.type)}}</span></div>`).join('');
    const methHtml = sn.methods.map(m => `<div class="summary-row">${{ICON_CUBE_METHOD}}<span class="sig-name">${{esc(m.name)}}</span>(${{esc(m.params)}}): <span class="sig-type">${{esc(m.ret)}}</span><span class="sig-meta">${{esc(m.desc)}}</span></div>`).join('');
    main.innerHTML = `
      <h1 class="page-title">${{ICON_CUBE_PROP}} ${{esc(sn.title)}}</h1>
      <p class="page-desc">${{esc(sn.desc)}}</p>
      <hr class="divider" />
      <h2 id="summary" class="section-h">Summary</h2>
      <h3 class="sub-h">Properties</h3>
      <div class="summary-box">${{propsHtml}}</div>
      ${{methHtml ? `<h3 class="sub-h">Methods</h3><div class="summary-box">${{methHtml}}</div>` : ''}}
      <h2 id="example" class="section-h">Luau Example</h2>
      <pre>${{esc(sn.example)}}</pre>
    `;
    setTOC(sn.title, [{{ id: 'summary', label: 'Summary' }}, {{ id: 'example', label: 'Luau Example' }}]);
    return;
  }}

  if (kind === 'rtti') {{
    const classes = DOCS.rtti[id] || [];
    setBread(['OrionLuauAPI', 'RTTI', id]);
    main.innerHTML = `
      <h1 class="page-title">${{ICON_DOT}} RTTI: ${{esc(id)}}</h1>
      <p class="page-desc">${{classes.length}} native C++ classes routed to <code>${{esc(id)}}</code>, accessible via <code>orion.rtti</code> &amp; <code>orion.prober</code>.</p>
      <hr class="divider" />
      ${{classes.map(c => `
        <div id="cls-${{c.class_name}}" class="detail-block">
          <div class="detail-sig">${{esc(c.class_name)}} <span class="sig-meta">VTable ${{c.vtable_rva}} · ${{c.slots}} slots</span></div>
          <div class="summary-box" style="margin-top:8px">
            ${{c.methods.map(m => `<div class="summary-row">${{ICON_CUBE_METHOD}}<span class="sig-name">${{esc(m.name || ('slot_' + m.slot))}}</span>(${{esc(m.args.join(', '))}}): <span class="sig-type">${{esc(m.ret)}}</span><span class="sig-meta">slot ${{m.slot}} · ${{m.rva}} · ${{m.kind}} · conf ${{m.conf || 0}}%</span></div>`).join('')}}
          </div>
        </div>
      `).join('')}}
    `;
    setTOC(id, classes.slice(0, 35).map(c => ({{ id: 'cls-' + c.class_name, label: c.class_name }})));
    return;
  }}

  if (kind === 'xref') {{
    const fns = (DOCS.xrefs || {{}})[id] || [];
    setBread(['OrionLuauAPI', 'XRef Functions', id]);
    main.innerHTML = `
      <h1 class="page-title">${{ICON_CUBE_METHOD}} XRef Functions: ${{esc(id)}}</h1>
      <p class="page-desc">${{fns.length}} non-virtual functions discovered via <code>.rdata</code> string XRefs in domain <code>${{esc(id)}}</code>.</p>
      <hr class="divider" />
      <div class="summary-box">
        ${{fns.map(f => `<div class="summary-row">${{ICON_CUBE_METHOD}}<span class="sig-name">${{esc(f.name)}}</span>(${{esc((f.args||[]).join(', '))}}): <span class="sig-type">${{esc(f.return_type)}}</span><span class="sig-meta">${{f.rva}} · conf ${{f.naming_confidence}}% · ${{esc((f.anchors||[])[0] || '')}}</span></div>`).join('')}}
      </div>
    `;
    setTOC(id, []);
    return;
  }}

  if (kind === 'platform') {{
    const pl = DOCS.platform[id];
    setBread(pl.breadcrumb);
    if (id === 'events') {{
      main.innerHTML = `
        <h1 class="page-title">${{ICON_CUBE_METHOD}} ${{esc(pl.title)}}</h1>
        <p class="page-desc">${{esc(pl.desc)}}</p>
        <hr class="divider" />
        <h2 id="schemas" class="section-h">Standardized Event Schemas (${{pl.schemas.length}})</h2>
        <div class="summary-box">${{pl.schemas.map(s => `<div class="summary-row">${{ICON_CUBE_METHOD}}<span class="sig-name">${{esc(s.name)}}</span><span class="sig-meta">${{esc(s.fields.join(', ') || 'no payload')}}</span></div>`).join('')}}</div>
        <h2 id="caps" class="section-h">Capability Bits</h2>
        <div class="summary-box">${{pl.capabilities.map(c => `<div class="summary-row">${{ICON_CUBE_PROP}}<span class="sig-name">${{esc(c.name)}}</span><span class="sig-meta">bit ${{c.bit}}</span></div>`).join('')}}</div>
      `;
      setTOC('Event System 2.0', [{{ id: 'schemas', label: 'Event Schemas' }}, {{ id: 'caps', label: 'Capabilities' }}]);
      return;
    }}
    main.innerHTML = `
      <h1 class="page-title">${{ICON_CUBE_METHOD}} ${{esc(pl.title)}}</h1>
      <p class="page-desc">${{esc(pl.desc)}}</p>
      <hr class="divider" />
      <h2 id="summary" class="section-h">Summary</h2>
      <h3 class="sub-h">Methods</h3>
      <div class="summary-box">${{pl.methods.map(m => `<div class="summary-row">${{ICON_CUBE_METHOD}}<span class="sig-name">${{esc(m.name)}}</span>(${{esc(m.params)}}): <span class="sig-type">${{esc(m.ret)}}</span><span class="sig-meta">${{esc(m.desc)}}</span></div>`).join('')}}</div>
    `;
    setTOC(pl.title, [{{ id: 'summary', label: 'Summary' }}]);
  }}
}}

function renderMbinFileRows() {{
  const root = document.getElementById('mbin-files-root');
  const db = window.ORION_DATA_MBIN_FILES;
  if (!root || !db) return;
  const list = (db.categories || {{}})[activeFileCat] || [];
  const q = fileFilterQuery.trim().toLowerCase();
  const hits = q ? list.filter(x => x.p.toLowerCase().includes(q) || (x.s || '').toLowerCase().includes(q)) : list;
  if (!hits.length) {{
    root.innerHTML = '<div class="summary-row">No .MBIN files found matching this filter.</div>';
    return;
  }}
  root.innerHTML = hits.slice(0, 200).map(x => `
    <div class="summary-row">
      ${{ICON_CUBE_PROP}}<span class="sig-name" style="font-size:12.2px;">${{esc(x.p)}}</span>
      ${{x.s ? `<span class="badge badge-cat" style="cursor:pointer;" onclick="go('mbin','${{x.s}}')">${{esc(x.s)}}</span>` : ''}}
      <span class="sig-meta" style="display:flex;align-items:center;gap:6px;">
        <span>${{esc(x.pak)}}</span>
        <button class="copy-btn" onclick="copyText('${{x.p}}','Path copiado!')">Copy Path</button>
        <button class="copy-btn" onclick="copyText(makeOrionDeltaSnippet('${{x.p}}'),'Orion Delta copiado!')">Copy Delta</button>
      </span>
    </div>
  `).join('') + (hits.length > 200 ? `<div class="summary-row" style="color:var(--muted);">Mostrando 200 de ${{hits.length}} arquivos — use o filtro acima para refinar.</div>` : '');
}}

updateModeButtons();
renderNav();
renderPage();
</script>
</body>
</html>
"""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(page_html, encoding="utf-8")
    return out_path


if __name__ == "__main__":
    p = build_docs_site()
    print(f"[DocsSite] Generated: {p} ({p.stat().st_size // 1024} KB)")
