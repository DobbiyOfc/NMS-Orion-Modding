"""Space POI 14-Family Mapper & Categorizer (`toolchain/reflect/scanners/space_poi_mapper.py`).

Extracts `SPACEPOITABLE.MBIN` from the installed No Man's Sky `.pak` archives (via `OrionPak`
and `toolchain.mbin`) and maps + categorizes all 14 `cGcSpacePoiType` families (0..13) into
`toolchain/reflect/cache/space_poi_families.json` for the OrionCore Engine API Reference site.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parent.parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from toolchain.ui_tokens.config import detect_nms_game_dir

POI_CACHE_PATH = ROOT / "toolchain" / "reflect" / "cache" / "space_poi_families.json"

# Canonical 14 Space POI Families (cGcSpacePoiType 0..13) with gameplay categories & descriptions
POI_FAMILIES_CATALOG: list[dict[str, Any]] = [
    {
        "index": 0,
        "name": "AsteroidBelt",
        "category": "Resource & Extraction",
        "description": "Dense procedural asteroid clusters, rich ore fields, and mining zones in deep space.",
    },
    {
        "index": 1,
        "name": "Hulk",
        "category": "Derelicts & Wrecks",
        "description": "Destroyed starship or freighter hulks drifting in space with salvageable cargo pods.",
    },
    {
        "index": 2,
        "name": "Outpost",
        "category": "Stations, Outposts & Bases",
        "description": "Operational orbital outposts, trade relays, and small inhabited space structures.",
    },
    {
        "index": 3,
        "name": "OutpostSlime",
        "category": "Stations, Outposts & Bases",
        "description": "Infested/corrupted orbital outposts overrun by biological horrors and living slime.",
    },
    {
        "index": 4,
        "name": "Star",
        "category": "Cosmic & Living Anomalies",
        "description": "Stellar anomalies, solar phenomena, and exotic star-adjacent space encounters.",
    },
    {
        "index": 5,
        "name": "BasePlatform",
        "category": "Stations, Outposts & Bases",
        "description": "Orbital landing platforms and modular space base structures.",
    },
    {
        "index": 6,
        "name": "AbandonedFreighter",
        "category": "Derelicts & Wrecks",
        "description": "Abandoned capital freighters floating in the system, offering salvage or hazards.",
    },
    {
        "index": 7,
        "name": "SpaceWhale",
        "category": "Cosmic & Living Anomalies",
        "description": "Living organic frigates and cosmic leviathans roaming solar systems.",
    },
    {
        "index": 8,
        "name": "Flavour",
        "category": "Cosmic & Living Anomalies",
        "description": "Ambient lore, monuments, and atmospheric deep-space curiosities.",
    },
    {
        "index": 9,
        "name": "Derelict",
        "category": "Derelicts & Wrecks",
        "description": "Boardable or scannable derelict vessels with procedural interior encounters.",
    },
    {
        "index": 10,
        "name": "WasteSite",
        "category": "Resource & Extraction",
        "description": "Orbital debris dumps, hazardous scrap fields, and industrial waste pockets.",
    },
    {
        "index": 11,
        "name": "IceField",
        "category": "Resource & Extraction",
        "description": "Cryogenic ice-asteroid belts and frozen crystal fields.",
    },
    {
        "index": 12,
        "name": "BasePlatform_Ice",
        "category": "Stations, Outposts & Bases",
        "description": "Frozen/cryogenic orbital base platforms anchored near ice fields.",
    },
    {
        "index": 13,
        "name": "AbandonedBase",
        "category": "Stations, Outposts & Bases",
        "description": "Decommissioned orbital bases and forsaken space stations.",
    },
]

DISCOVERY_LEVEL_NAMES = {
    0: "Hidden",
    1: "Undiscovered",
    2: "Discovered",
    3: "Completed",
}


def _extract_space_poi_mbin_bytes(game_dir: Optional[Path]) -> tuple[Optional[bytes], str]:
    """Locate and read SPACEPOITABLE.MBIN from NMS PCBANKS."""
    if game_dir is None:
        return None, ""
    pcbanks = game_dir / "GAMEDATA" / "PCBANKS"
    if not pcbanks.exists():
        return None, ""
    try:
        from toolchain.orion_pak import OrionPak
    except Exception:
        return None, ""

    # Check Metadata paks first for speed
    paks = sorted(pcbanks.glob("NMSARC.Metadata*.pak")) + sorted(pcbanks.glob("*.pak"))
    seen: set[Path] = set()
    for pak_path in paks:
        if pak_path in seen:
            continue
        seen.add(pak_path)
        try:
            with OrionPak(pak_path) as pak:
                for fname in pak.filenames:
                    if fname.lower().endswith("spacepoitable.mbin"):
                        raw = pak.read_bytes(fname)
                        if raw:
                            return raw, f"{pak_path.name}::{fname}"
        except Exception:
            continue
    return None, ""


def _parse_space_poi_table(mbin_bytes: bytes) -> Optional[dict[str, Any]]:
    """Decode SPACEPOITABLE.MBIN using toolchain.mbin into a plain dict."""
    try:
        from toolchain.mbin import SchemaRegistry, read_mbin
    except Exception:
        return None

    with tempfile.NamedTemporaryFile(suffix=".MBIN", delete=False) as tf:
        tf.write(mbin_bytes)
        tmp_path = Path(tf.name)
    try:
        reg = SchemaRegistry.load_or_extract()
        doc = read_mbin(tmp_path, reg)
        root = getattr(doc, "data", getattr(doc, "root", doc))
        return root if isinstance(root, dict) else None
    except Exception:
        return None
    finally:
        tmp_path.unlink(missing_ok=True)


def _norm_enum_val(val: Any, fallback: int = -1) -> int:
    if isinstance(val, int):
        return val
    if isinstance(val, dict):
        for k in ("SpacePoiType", "SpacePoiDiscoveryLevel", "value", "Value"):
            if k in val:
                return _norm_enum_val(val[k], fallback)
    if isinstance(val, str):
        for fam in POI_FAMILIES_CATALOG:
            if fam["name"].lower() == val.lower():
                return fam["index"]
        for k, name in DISCOVERY_LEVEL_NAMES.items():
            if name.lower() == val.lower():
                return k
        try:
            return int(val)
        except Exception:
            return fallback
    return fallback


def run_space_poi_mapper(
    game_dir: Optional[Path] = None,
    out_path: Path = POI_CACHE_PATH,
) -> dict[str, Any]:
    """Extract, map, and categorize all 14 Space POI families into JSON."""
    gdir = game_dir or detect_nms_game_dir()
    mbin_bytes, source_ref = _extract_space_poi_mbin_bytes(gdir)
    parsed = _parse_space_poi_table(mbin_bytes) if mbin_bytes else None

    families: list[dict[str, Any]] = []
    by_idx: dict[int, dict[str, Any]] = {}
    for base in POI_FAMILIES_CATALOG:
        entry = {
            **base,
            "generation_blocks": [],
            "items": [],
            "allowed_in_abandoned": None,
            "allowed_in_empty": None,
            "total_items": 0,
        }
        families.append(entry)
        by_idx[base["index"]] = entry

    gen_versions: list[int] = []
    total_items_parsed = 0

    if isinstance(parsed, dict):
        gen_data_list = parsed.get("GenerationData") or []
        for gd in gen_data_list:
            if not isinstance(gd, dict):
                continue
            gver = int(gd.get("GenerationVersion", 0))
            gen_versions.append(gver)
            spawn_data = gd.get("SpawnData") or []
            if isinstance(spawn_data, dict):
                # Keyed by enum name or index
                for k, sd in spawn_data.items():
                    idx = _norm_enum_val(k, -1)
                    if idx in by_idx and isinstance(sd, dict):
                        _attach_spawn_block(by_idx[idx], gver, sd)
            elif isinstance(spawn_data, list):
                for idx, sd in enumerate(spawn_data):
                    if idx in by_idx and isinstance(sd, dict):
                        _attach_spawn_block(by_idx[idx], gver, sd)

        items_list = parsed.get("Items") or []
        for it in items_list:
            if not isinstance(it, dict):
                continue
            t_idx = _norm_enum_val(it.get("Type"), -1)
            if t_idx not in by_idx:
                continue
            d_lvl = _norm_enum_val(it.get("InitialDiscoveryLevel"), 0)
            rec = {
                "id": str(it.get("Id", "")),
                "generation_version": int(it.get("GenerationVersion", 0)),
                "initial_discovery_level": DISCOVERY_LEVEL_NAMES.get(d_lvl, str(d_lvl)),
                "allowed_in_abandoned": bool(it.get("AllowedInAbandonedSystem", False)),
                "allowed_in_empty": bool(it.get("AllowedInEmptySystem", False)),
            }
            by_idx[t_idx]["items"].append(rec)
            total_items_parsed += 1

    categories: dict[str, list[dict[str, Any]]] = {}
    for fam in families:
        fam["total_items"] = len(fam["items"])
        categories.setdefault(fam["category"], []).append(
            {"index": fam["index"], "name": fam["name"], "total_items": fam["total_items"]}
        )

    payload = {
        "schema_version": "1.0.0",
        "source": source_ref or "canonical_schema_fallback",
        "live_mbin_parsed": parsed is not None,
        "total_families": len(families),
        "total_items": total_items_parsed,
        "generation_versions": sorted(set(gen_versions)),
        "categories": categories,
        "families": families,
        "native_pipeline": {
            "table_struct": "cGcSpacePoiTable (0x50 bytes, [gManager + 0x128])",
            "spawn_cap": 32,
            "functions": [
                {"va": "0x141357500", "role": "Solar system generator entry (UA pack -> system properties)"},
                {"va": "0x141357BD0", "role": "Wrapper fetching cGcSpacePoiTable* and copying POI arrays"},
                {"va": "0x141357DB0", "role": "Core Space POI generator (Mix64 + Hash128to64 + MWC PRNG)"},
                {"va": "0x14170E660", "role": "Item selector filtering cGcSpacePoiTable::Items"},
                {"va": "0x1416876F0", "role": "Spatial placement & spawner (min(count, 32) cap)"},
            ],
        },
    }

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return payload


def _attach_spawn_block(fam_entry: dict[str, Any], gver: int, sd: dict[str, Any]) -> None:
    weights_raw = sd.get("SpawnCountWeights") or []
    weights = [int(w) for w in weights_raw if isinstance(w, (int, float))]
    allow_ab = bool(sd.get("AllowedInAbandonedSystem", False))
    allow_em = bool(sd.get("AllowedInEmptySystem", False))
    fam_entry["generation_blocks"].append({
        "generation_version": gver,
        "spawn_count_weights": weights,
        "num_forced_hidden_extras": int(sd.get("NumForcedHiddenExtras", 0)),
        "allowed_in_abandoned": allow_ab,
        "allowed_in_empty": allow_em,
        "max_dist_planet_atmo": float(sd.get("MaxDistanceFromPlanetAtmosphere", 0.0)),
        "min_dist_station": float(sd.get("MinDistanceFromSpaceStation", 0.0)),
        "max_dist_station": float(sd.get("MaxDistanceFromSpaceStation", 0.0)),
    })
    if fam_entry["allowed_in_abandoned"] is None:
        fam_entry["allowed_in_abandoned"] = allow_ab
    else:
        fam_entry["allowed_in_abandoned"] = fam_entry["allowed_in_abandoned"] or allow_ab
    if fam_entry["allowed_in_empty"] is None:
        fam_entry["allowed_in_empty"] = allow_em
    else:
        fam_entry["allowed_in_empty"] = fam_entry["allowed_in_empty"] or allow_em


if __name__ == "__main__":
    res = run_space_poi_mapper()
    print(
        f"[SpacePOIMapper] Mapped {res['total_families']} POI families "
        f"({res['total_items']} items, live_mbin={res['live_mbin_parsed']}) -> {POI_CACHE_PATH}"
    )
