"""Zero-Runtime NMS 5.50+ / 5.58+ utilities:
- Diff-to-Patch MXML -> minimal .EXML generator (preserving _index / _id attributes)
- Automatic directory routing (GLOBALS/*.GLOBAL.EXML vs root *.GLOBAL.MBIN)
- LocTable.MXML generator for multi-language translations
- HotReloadModGlobals toggle for live Alt+Tab reloading
"""

from __future__ import annotations

import copy
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Iterable


def route_nms_mod_path(rel_path: str) -> str:
    """Enforce NMS 5.50+ loose file placement rules:
    - *.GLOBAL.EXML -> GLOBALS/<Filename>.GLOBAL.EXML
    - *.GLOBAL.MBIN -> <Filename>.GLOBAL.MBIN (root)
    - LocTable.MXML -> LocTable.MXML (root)
    """
    norm = rel_path.replace("\\", "/").lstrip("/")
    name = Path(norm).name
    upper = name.upper()
    if upper.endswith(".GLOBAL.EXML"):
        return f"GLOBALS/{name}"
    if upper.endswith(".GLOBAL.MBIN"):
        return name
    if upper == "LOCTABLE.MXML":
        return "LocTable.MXML"
    return norm


def _node_key(elem: ET.Element, fallback_idx: int) -> tuple[str, str, str]:
    name = elem.attrib.get("name", "")
    idx = elem.attrib.get("_index", elem.attrib.get("_id", ""))
    val = elem.attrib.get("value", "")
    if idx:
        return (elem.tag, name, f"idx:{idx}")
    if name:
        return (elem.tag, name, f"pos:{fallback_idx}")
    return (elem.tag, val, f"pos:{fallback_idx}")


def _diff_element(orig: ET.Element, mod: ET.Element) -> ET.Element | None:
    """Recursively compute minimal EXML patch element from orig -> mod."""
    mod_children = list(mod)
    orig_children = list(orig)

    # Leaf node comparison
    if not mod_children and not orig_children:
        if orig.attrib.get("value") != mod.attrib.get("value") or orig.attrib != mod.attrib:
            return copy.deepcopy(mod)
        return None

    # Build lookup for original children
    orig_by_key: dict[tuple[str, str, str], ET.Element] = {}
    for i, oc in enumerate(orig_children):
        orig_by_key[_node_key(oc, i)] = oc

    patched_children: list[ET.Element] = []
    for i, mc in enumerate(mod_children):
        key = _node_key(mc, i)
        oc = orig_by_key.get(key)
        if oc is None:
            # Added node
            added = copy.deepcopy(mc)
            if "_index" not in added.attrib and i >= 0 and not mc.attrib.get("name"):
                added.set("_index", str(i))
            patched_children.append(added)
        else:
            sub = _diff_element(oc, mc)
            if sub is not None:
                patched_children.append(sub)

    if not patched_children and orig.attrib.get("value") == mod.attrib.get("value"):
        return None

    out = ET.Element(mod.tag, mod.attrib)
    for ch in patched_children:
        out.append(ch)
    return out


def generate_exml_patch(original_mxml: Path, modified_mxml: Path, out_exml: Path) -> dict:
    """Compare original MXML against modified MXML and write minimal NMS 5.58+ .EXML."""
    orig_tree = ET.parse(original_mxml)
    mod_tree = ET.parse(modified_mxml)
    orig_root = orig_tree.getroot()
    mod_root = mod_tree.getroot()

    patched_root = _diff_element(orig_root, mod_root)
    if patched_root is None:
        patched_root = ET.Element(mod_root.tag, mod_root.attrib)

    out_exml.parent.mkdir(parents=True, exist_ok=True)
    ET.indent(patched_root, space="  ")
    xml_bytes = ET.tostring(patched_root, encoding="utf-8", xml_declaration=True)
    out_exml.write_bytes(xml_bytes + b"\n")
    return {
        "ok": True,
        "out_exml": str(out_exml),
        "changed_nodes": len(list(patched_root)),
    }


def generate_loctable_mxml(entries: Iterable[dict[str, str]], out_path: Path) -> Path:
    """Generate native NMS 5.50+ LocTable.MXML at mod root.
    Each entry dict supports 'Id' and language keys (e.g. 'English', 'BrazilianPortuguese', 'Spanish').
    """
    langs = [
        "English", "French", "Italian", "German", "Spanish", "Russian",
        "Polish", "Dutch", "Portuguese", "LatinAmericanSpanish",
        "BrazilianPortuguese", "SimplifiedChinese", "TraditionalChinese",
        "Korean", "Japanese", "USEnglish",
    ]
    root = ET.Element("Data", {"template": "cTkLocalisationTable"})
    table_prop = ET.SubElement(root, "Property", {"name": "Table"})

    for item in entries:
        loc_id = str(item.get("Id") or item.get("id") or "").strip()
        if not loc_id:
            continue
        row = ET.SubElement(table_prop, "Property", {"name": "Table", "value": "TkLocalisationEntry", "_id": loc_id})
        ET.SubElement(row, "Property", {"name": "Id", "value": loc_id})
        default_text = item.get("English") or item.get("BrazilianPortuguese") or ""
        for lang in langs:
            txt = item.get(lang, default_text)
            lang_prop = ET.SubElement(row, "Property", {"name": lang, "value": "VariableSizeString"})
            ET.SubElement(lang_prop, "Property", {"name": "Value", "value": txt})

    out_path.parent.mkdir(parents=True, exist_ok=True)
    ET.indent(root, space="  ")
    out_path.write_bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n")
    return out_path


_ALIAS_TO_GLOBAL_CLASS = {
    "player": "cGcPlayerGlobals",
    "spaceship": "cGcSpaceshipGlobals",
    "building": "cGcBuildingGlobals",
    "ui": "cGcUIGlobals",
    "sky": "cGcSkyGlobals",
    "environment": "cGcEnvironmentGlobals",
    "env": "cGcEnvironmentGlobals",
    "audio": "cGcAudioGlobals",
    "camera": "cGcCameraGlobals",
    "gameplay": "cGcGameplayGlobals",
    "character": "cGcCharacterGlobals",
    "creature": "cGcCreatureGlobals",
    "vehicle": "cGcVehicleGlobals",
    "terrain": "cGcTerrainGlobals",
    "galaxy": "cGcGalaxyGlobals",
    "simulation": "cGcSimulationGlobals",
    "effects": "cGcEffectsGlobals",
    "graphics": "cGcGraphicsGlobals",
    "settlement": "cGcSettlementGlobals",
    "fleet": "cGcFleetGlobals",
    "freighterbase": "cGcFreighterBaseGlobals",
    "solargeneration": "cGcSolarGenerationGlobals",
    "atlas": "cGcAtlasGlobals",
    "aispaceship": "cGcAISpaceshipGlobals",
    "multiplayer": "cGcMultiplayerGlobals",
    "navigation": "cGcNavigationGlobals",
    "placement": "cGcPlacementGlobals",
    "robot": "cGcRobotGlobals",
    "fishing": "cGcFishingGlobals",
    "debug": "cGcDebugOptions",
}


def export_runtime_globals_to_exml(diffs: Iterable[dict], out_mod_dir: Path) -> dict:
    """Runtime-to-Static bridge: convert live OrionLuauGlobals diffs into Zero-Runtime GLOBALS/*.GLOBAL.EXML files."""
    grouped: dict[str, list[tuple[str, str]]] = {}
    for item in diffs:
        full_key = str(item.get("full_key") or item.get("key") or "")
        cls_name = str(item.get("class_name") or "")
        field = str(item.get("field") or "")
        val = item.get("current_val", item.get("current", item.get("value")))
        if val is None:
            continue
        if "." in full_key and (not cls_name or not field):
            alias, field = full_key.split(".", 1)
            cls_name = _ALIAS_TO_GLOBAL_CLASS.get(alias.lower(), f"cGc{alias.capitalize()}Globals")
        if not cls_name or not field:
            continue
        if isinstance(val, bool):
            val_str = "true" if val else "false"
        elif isinstance(val, float):
            val_str = f"{val:g}"
        else:
            val_str = str(val)
        grouped.setdefault(cls_name, []).append((field, val_str))

    globals_dir = out_mod_dir / "GLOBALS"
    globals_dir.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    for cls_name, props in grouped.items():
        bare = cls_name[1:] if cls_name.startswith("c") and len(cls_name) > 1 and cls_name[1].isupper() else cls_name
        file_stem = bare.upper()
        if file_stem.endswith("GLOBALS"):
            fname = f"{file_stem}.GLOBAL.EXML"
        else:
            fname = f"{file_stem}.EXML"
        root = ET.Element("Data", {"template": cls_name})
        for field_name, val_str in props:
            ET.SubElement(root, "Property", {"name": field_name, "value": val_str})
        ET.indent(root, space="  ")
        out_file = globals_dir / fname
        out_file.write_bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n")
        written.append(str(out_file))

    return {"ok": True, "out_dir": str(out_mod_dir), "files": written, "count": len(written)}


def validate_project_asset_refs(project_dir: Path, game_dir: Path | None = None) -> dict:
    """WolvenKit Depot-style validator: check MODELS/, TEXTURES/, AUDIO/ refs in project EXML/MXML files."""
    import json
    import re

    ref_pat = re.compile(r'((?:MODELS|TEXTURES|AUDIO)/[A-Za-z0-9_./\\-]+\.[A-Za-z0-9.]+)', re.IGNORECASE)
    pcbanks_set: set[str] = set()
    repo_root = Path(__file__).resolve().parent.parent.parent
    vfs_cache = repo_root / "runtime" / "cache" / "pcbanks_index.json"
    if vfs_cache.is_file():
        try:
            idx = json.loads(vfs_cache.read_text(encoding="utf-8"))
            if isinstance(idx, dict):
                pcbanks_set = {k.upper().replace("\\", "/") for k in idx.keys()}
        except Exception:
            pass

    checked = 0
    broken: list[dict[str, str]] = []
    for f in project_dir.rglob("*"):
        if not f.is_file() or f.suffix.lower() not in (".exml", ".mxml", ".xml", ".json", ".luau"):
            continue
        try:
            txt = f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for m in ref_pat.finditer(txt):
            vpath = m.group(1).replace("\\", "/").lstrip("/")
            checked += 1
            local_ok = (project_dir / vpath).exists() or (project_dir / "raw" / vpath).exists()
            vanilla_ok = vpath.upper() in pcbanks_set
            if not local_ok and not vanilla_ok:
                broken.append({
                    "source_file": str(f.relative_to(project_dir)),
                    "missing_ref": vpath,
                })
                if len(broken) >= 100:
                    break

    return {
        "ok": len(broken) == 0,
        "checked_refs": checked,
        "pcbanks_indexed": len(pcbanks_set),
        "broken_count": len(broken),
        "broken_refs": broken,
    }


def create_additive_item_template(project_dir: Path, item_id: str, display_name: str, description: str) -> dict:
    """ArchiveXL/TweakXL-style additive item + LocTable.MXML entry without overwriting vanilla tables."""
    clean_id = "".join(c.upper() if c.isalnum() else "_" for c in item_id).strip("_") or "ORION_CUSTOM_ITEM"
    name_loc_id = f"{clean_id}_NAME"
    desc_loc_id = f"{clean_id}_DESC"

    loc_path = project_dir / "LocTable.MXML"
    generate_loctable_mxml(
        [
            {"Id": name_loc_id, "English": display_name, "BrazilianPortuguese": display_name},
            {"Id": desc_loc_id, "English": description, "BrazilianPortuguese": description},
        ],
        loc_path,
    )

    exml_path = project_dir / "METADATA" / "REALITY" / "TABLES" / f"ADDITIVE_{clean_id}.EXML"
    exml_path.parent.mkdir(parents=True, exist_ok=True)
    exml_content = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<Data template="cGcProductTable">\n'
        '  <Property name="Table">\n'
        f'    <Property name="Table" value="GcProductData" _id="{clean_id}">\n'
        f'      <Property name="ID" value="{clean_id}" />\n'
        f'      <Property name="Name" value="{name_loc_id}" />\n'
        f'      <Property name="NameLower" value="{name_loc_id}" />\n'
        f'      <Property name="Description" value="{desc_loc_id}" />\n'
        '      <Property name="BaseValue" value="1500" />\n'
        '      <Property name="StackMultiplier" value="5" />\n'
        '    </Property>\n'
        '  </Property>\n'
        '</Data>\n'
    )
    exml_path.write_text(exml_content, encoding="utf-8")
    return {"ok": True, "item_id": clean_id, "exml": str(exml_path), "loctable": str(loc_path)}


def set_hot_reload_mod_globals(game_dir: Path, enabled: bool = True) -> dict:
    """Enable or disable NMS HotReloadModGlobals via a lightweight Zero-Runtime EXML patch."""
    patch_dir = game_dir / "GAMEDATA" / "MODS" / "OrionHotReload"
    exml_path = patch_dir / "GLOBALS" / "GCDEBUGOPTIONS.GLOBAL.EXML"
    if not enabled:
        if exml_path.exists():
            exml_path.unlink()
        return {"ok": True, "enabled": False, "path": str(exml_path)}

    exml_path.parent.mkdir(parents=True, exist_ok=True)
    content = (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<Data template="cGcDebugOptions">\n'
        '  <Property name="HotReloadModGlobals" value="true" />\n'
        '</Data>\n'
    )
    exml_path.write_text(content, encoding="utf-8")
    return {"ok": True, "enabled": True, "path": str(exml_path)}
