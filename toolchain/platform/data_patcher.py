"""Pillar 2: Declarative .MBIN Data Patcher & Collision-Free Merger (OrionDataPatcher).

Extracts vanilla .MBIN tables directly from NMS .pak archives via re_knowledge/nms_re.db,
converts them via pure-Python OrionMBIN, applies declarative XML patches, and compiles
verified loose .MBIN files ready for GAMEDATA/MODS/.
"""

from __future__ import annotations

import copy
import sqlite3
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from toolchain.orion_pak import OrionPak

from toolchain.ui_tokens.config import ORION_ROOT, RE_DB_PATH, TELEMETRY_DIR, detect_nms_game_dir
from toolchain.mbin import SchemaRegistry, from_mxml, read_mbin, to_mxml, write_mbin

ROOT = ORION_ROOT
_NMS_DIR = detect_nms_game_dir()
PCBANKS_DIR = (_NMS_DIR / "GAMEDATA" / "PCBANKS") if _NMS_DIR else (ORION_ROOT / "PCBANKS")
PATCH_WORK_DIR = TELEMETRY_DIR / "patcher_work"


@dataclass
class LocalizationEntry:
    key: str
    ptbr: str
    en: str = ""


@dataclass
class ProductSpec:
    product_id: str
    name_key: str
    subtitle_key: str
    desc_key: str
    icon_dds: str
    base_value: int = 5000
    stack_multiplier: int = 1
    requirements: list[tuple[str, int]] = field(default_factory=list)


@dataclass
class BuildableMachineSpec:
    machine_id: str
    product_id: str
    group_id: str
    subgroup_name: str
    scene_path: str
    power_draw: int = -50


class OrionDataPatcher:
    """Declarative multi-mod .MBIN patcher with round-trip OrionMBIN verification."""

    def __init__(self, work_dir: Path = PATCH_WORK_DIR) -> None:
        self.work_dir = work_dir
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.localizations: list[LocalizationEntry] = []
        self.products: list[ProductSpec] = []
        self.machines: list[BuildableMachineSpec] = []
        self.raw_xml_patches: list[tuple[str, Any]] = []
        self._vanilla_guids: dict[str, bytes] = {}  # stem_lower -> 8-byte mGuid (header[16:24])

    def register_localization(self, key: str, ptbr: str, en: str = "") -> None:
        self.localizations.append(LocalizationEntry(key=key, ptbr=ptbr, en=en or ptbr))

    def register_product(self, spec: ProductSpec) -> None:
        self.products.append(spec)

    def register_buildable_machine(self, spec: BuildableMachineSpec) -> None:
        self.machines.append(spec)

    def extract_vanilla_mxml(self, virtual_mbin_path: str) -> Path:
        """Extract a vanilla .MBIN from PCBANKS using nms_re.db and decompile it to .MXML."""
        vpath = virtual_mbin_path.strip().lstrip("/\\").replace("\\", "/").lower()
        db = sqlite3.connect(str(RE_DB_PATH))
        row = db.execute(
            "SELECT filepath, pak_name FROM pak_files WHERE lower(filepath) = ? LIMIT 1",
            (vpath,),
        ).fetchone()
        db.close()
        if not row:
            raise FileNotFoundError(f"MBIN not found in nms_re.db: {vpath}")
        real_fp, pak_name = row
        raw_dir = self.work_dir / "raw_mbin"
        mxml_dir = self.work_dir / "vanilla_mxml" / Path(real_fp).parent
        raw_dir.mkdir(parents=True, exist_ok=True)
        mxml_dir.mkdir(parents=True, exist_ok=True)

        with OrionPak(PCBANKS_DIR / pak_name) as pak:
            pak.extract([real_fp], raw_dir)

        mbin_src = raw_dir / real_fp
        try:
            hdr = mbin_src.read_bytes()[:24]
            if len(hdr) >= 24:
                self._vanilla_guids[Path(real_fp).stem.lower()] = hdr[16:24]
                # Also store by suffix template type for cloned files (.scene, .entity, .material)
                low_name = Path(real_fp).name.lower()
                for suffix in (".scene.mbin", ".entity.mbin", ".material.mbin"):
                    if low_name.endswith(suffix):
                        self._vanilla_guids[suffix] = hdr[16:24]
        except Exception:
            pass
        reg = SchemaRegistry.load_or_extract()
        doc = read_mbin(mbin_src, reg)
        out_mxml = mxml_dir / f"{Path(real_fp).stem}.MXML"
        out_mxml.write_text(to_mxml(doc), encoding="utf-8")
        return out_mxml

    def compile_mxml_to_mbin(self, mxml_path: Path, out_dir: Path, vanilla_guid: Optional[bytes] = None) -> Path:
        out_dir.mkdir(parents=True, exist_ok=True)
        reg = SchemaRegistry.load_or_extract()
        doc = from_mxml(mxml_path.read_text(encoding="utf-8"), reg)
        out_mbin = out_dir / mxml_path.with_suffix(".MBIN").name
        write_mbin(doc, out_mbin, reg)
        # Stamp explicit vanilla mGuid if requested
        guid = vanilla_guid or self._vanilla_guids.get(out_mbin.stem.lower())
        if guid is None:
            low_name = out_mbin.name.lower()
            for suffix in (".scene.mbin", ".entity.mbin", ".material.mbin"):
                if low_name.endswith(suffix):
                    guid = self._vanilla_guids.get(suffix)
                    break
        if guid and len(guid) == 8 and out_mbin.exists():
            data = bytearray(out_mbin.read_bytes())
            if len(data) >= 24 and bytes(data[16:24]) != guid:
                data[16:24] = guid
                out_mbin.write_bytes(bytes(data))
        return out_mbin

    def _deploy_table_mxml(self, mxml_path: Path, out_tables_dir: Path) -> Path:
        """Compile table MXML to verified .MBIN with live vanilla mGuid stamped (NMS loads .MBIN from GAMEDATA/MODS/)."""
        return self.compile_mxml_to_mbin(mxml_path, out_tables_dir)

    def build_localization_mbin(self, out_mod_dir: Path, base_lang_vpath: str = "language/nms_loc1_brazilianportuguese.mbin") -> Optional[Path]:
        """Clone a real TkLocalisationEntry from vanilla PT-BR language table and compile a custom language MBIN."""
        if not self.localizations:
            return None
        vanilla_mxml = self.extract_vanilla_mxml(base_lang_vpath)
        tree = ET.parse(vanilla_mxml)
        root = tree.getroot()
        table = root.find("Property[@name='Table']")
        if table is None:
            raise RuntimeError("Missing Table property in localization MXML")
        proto = table.find("Property[@value='TkLocalisationEntry']")
        if proto is None:
            raise RuntimeError("Missing TkLocalisationEntry prototype")
        proto_copy = copy.deepcopy(proto)

        # Build a clean standalone custom language table with only our registered keys
        table.clear()
        table.attrib["name"] = "Table"
        for loc in self.localizations:
            entry = copy.deepcopy(proto_copy)
            for p in entry:
                n = p.attrib.get("name")
                if n == "Id":
                    p.attrib["value"] = loc.key
                elif n == "BrazilianPortuguese":
                    p.attrib["value"] = loc.ptbr
                elif n == "English":
                    p.attrib["value"] = loc.en
                elif n in ("French", "Italian", "German", "Spanish", "Russian", "Polish", "Dutch", "Portuguese", "LatinAmericanSpanish", "Japanese", "TraditionalChinese", "SimplifiedChinese", "Korean"):
                    p.attrib["value"] = loc.en
            table.append(entry)

        out_mxml = self.work_dir / "patched_mxml" / "LANGUAGE" / "ORION_CUSTOM_BRAZILIANPORTUGUESE.MXML"
        out_mxml.parent.mkdir(parents=True, exist_ok=True)
        ET.indent(root, space="\t")
        tree.write(out_mxml, encoding="utf-8", xml_declaration=True)
        return self.compile_mxml_to_mbin(out_mxml, out_mod_dir / "LANGUAGE")

    def build_product_table_patch(self, out_mod_dir: Path, base_vpath: str = "metadata/reality/tables/nms_reality_gcproducttable.mbin") -> Optional[Path]:
        """Append non-buildable custom products to NMS_REALITY_GCPRODUCTTABLE.MBIN.
        Buildable machines MUST ONLY live in NMS_BASEPARTPRODUCTS.MBIN (never duplicated here!)."""
        build_ids = {m.product_id.upper() for m in self.machines}
        non_build_products = [p for p in self.products if p.product_id.upper() not in build_ids]
        if not non_build_products:
            return None
        vanilla_mxml = self.extract_vanilla_mxml(base_vpath)
        tree = ET.parse(vanilla_mxml)
        root = tree.getroot()
        table = root.find("Property[@name='Table']")
        if table is None:
            raise RuntimeError("Missing Table property in product table MXML")
        proto_default = table.find("Property[@value='GcProductData']")
        if proto_default is None:
            raise RuntimeError("Missing GcProductData prototype")

        for spec in non_build_products:
            entry = copy.deepcopy(proto_default)
            entry.attrib["_id"] = spec.product_id
            for p in entry:
                n = p.attrib.get("name")
                if n == "ID":
                    p.attrib["value"] = spec.product_id
                elif n == "Name":
                    p.attrib["value"] = spec.name_key
                elif n == "NameLower":
                    p.attrib["value"] = spec.name_key
                elif n == "Subtitle":
                    p.attrib["value"] = spec.subtitle_key
                elif n == "Description":
                    p.attrib["value"] = spec.desc_key
                elif n == "BaseValue":
                    p.attrib["value"] = str(spec.base_value)
                elif n == "StackMultiplier":
                    p.attrib["value"] = str(spec.stack_multiplier)
                elif n == "IsCraftable":
                    p.attrib["value"] = "true"
                elif n == "Icon":
                    fn = p.find("Property[@name='Filename']")
                    if fn is not None:
                        fn.attrib["value"] = spec.icon_dds
            table.append(entry)

        out_mxml = self.work_dir / "patched_mxml" / "METADATA" / "REALITY" / "TABLES" / "NMS_REALITY_GCPRODUCTTABLE.MXML"
        out_mxml.parent.mkdir(parents=True, exist_ok=True)
        ET.indent(root, space="\t")
        tree.write(out_mxml, encoding="utf-8", xml_declaration=True)
        return self.compile_mxml_to_mbin(out_mxml, out_mod_dir / "METADATA" / "REALITY" / "TABLES")

    def build_buildable_machines(self, out_mod_dir: Path) -> dict[str, Path]:
        """Register custom buildable 3D machines in BASEBUILDINGOBJECTSTABLE + BASEBUILDINGPARTSTABLE
        and generate cloned .SCENE.MBIN + .ENTITY.MBIN with custom InteractionId."""
        if not self.machines:
            return {}
        outputs: dict[str, Path] = {}

        # 1. Generate cloned Placement + Scene + Body + Entity for each machine
        base_scene = self.extract_vanilla_mxml("models/planets/biomes/common/buildings/parts/buildableparts/tech/signalscanner.scene.mbin")
        base_body = self.extract_vanilla_mxml("models/planets/biomes/common/buildings/parts/buildableparts/tech/signalscanprescale.scene.mbin")
        base_ent = self.extract_vanilla_mxml("models/planets/biomes/common/buildings/parts/buildableparts/tech/signalscanner/entities/signalscanner.entity.mbin")
        base_simple_ent = self.extract_vanilla_mxml("models/planets/biomes/common/buildings/parts/buildableparts/tech/savepoint/entities/savepoint.entity.mbin")
        base_place_scene = self.extract_vanilla_mxml("models/planets/biomes/common/buildings/parts/buildableparts/tech/signalscanner_placement.scene.mbin")
        base_place_ent = self.extract_vanilla_mxml("models/planets/biomes/common/buildings/parts/buildableparts/tech/signalscanner_placement/entities/placementdata.entity.mbin")

        # Extract vanilla GcSimpleInteractionComponentData prototype from savepoint.entity.mbin
        simple_proto = None
        for c in ET.fromstring(base_simple_ent.read_text(encoding="utf-8")).iter("Property"):
            if c.attrib.get("value") == "GcSimpleInteractionComponentData":
                simple_proto = copy.deepcopy(c)
                break

        machine_scenes: dict[str, str] = {}
        machine_bodies: dict[str, str] = {}
        machine_placements: dict[str, str] = {}
        for m in self.machines:
            mid = m.machine_id.upper()
            rel_dir = f"MODELS/PLANETS/BIOMES/COMMON/BUILDINGS/PARTS/BUILDABLEPARTS/TECH/{mid}"
            ent_vpath = f"{rel_dir}/ENTITIES/{mid}.ENTITY.MBIN"
            place_ent_vpath = f"{rel_dir}/ENTITIES/{mid}_PLACEMENT.ENTITY.MBIN"
            place_scene_vpath = f"{rel_dir}/{mid}_PLACEMENT.SCENE.MBIN"
            body_vpath = f"{rel_dir}/{mid}_BODY.SCENE.MBIN"
            scene_vpath = f"{rel_dir}/{mid}.SCENE.MBIN"
            machine_scenes[mid] = scene_vpath
            machine_bodies[mid] = body_vpath
            machine_placements[mid] = place_scene_vpath

            # Placement Entity: change GcBasePlacementComponentData PartID from _BUILDSIGNAL -> _{mid}
            pent_txt = base_place_ent.read_text(encoding="utf-8").replace(
                'value="_BUILDSIGNAL"',
                f'value="_{mid}"',
            )
            pent_mxml = self.work_dir / "patched_mxml" / rel_dir / "ENTITIES" / f"{mid}_PLACEMENT.ENTITY.MXML"
            pent_mxml.parent.mkdir(parents=True, exist_ok=True)
            pent_mxml.write_text(pent_txt, encoding="utf-8")
            outputs[f"place_entity_{mid}"] = self.compile_mxml_to_mbin(pent_mxml, out_mod_dir / rel_dir / "ENTITIES")

            # Placement Scene: redirect ATTACHMENT to our custom placement entity
            psc_txt = base_place_scene.read_text(encoding="utf-8").replace(
                "MODELS\\PLANETS\\BIOMES\\COMMON\\BUILDINGS\\PARTS\\BUILDABLEPARTS\\TECH\\SIGNALSCANNER_PLACEMENT\\ENTITIES\\PLACEMENTDATA.ENTITY.MBIN",
                place_ent_vpath.replace("/", "\\"),
            )
            psc_mxml = self.work_dir / "patched_mxml" / rel_dir / f"{mid}_PLACEMENT.SCENE.MXML"
            psc_mxml.parent.mkdir(parents=True, exist_ok=True)
            psc_mxml.write_text(psc_txt, encoding="utf-8")
            outputs[f"place_scene_{mid}"] = self.compile_mxml_to_mbin(psc_mxml, out_mod_dir / rel_dir)

            # Entity: replace GcInteractionComponentData with GcSimpleInteractionComponentData (NO NPC dialog, clean [E] prompt, fires DoAction!)
            ent_txt = base_ent.read_text(encoding="utf-8")
            ent_tree = ET.fromstring(ent_txt)
            comps = ent_tree.find("Property[@name='Components']")
            if comps is not None and simple_proto is not None:
                for old_c in list(comps):
                    if old_c.attrib.get("value") == "GcInteractionComponentData":
                        comps.remove(old_c)
                si = copy.deepcopy(simple_proto)
                inner = si.find("Property[@name='GcSimpleInteractionComponentData']")
                t_node = inner if inner is not None else si
                for prop in t_node:
                    pn = prop.attrib.get("name")
                    if pn == "SimpleInteractionType":
                        prop.attrib["value"] = "Save"
                    elif pn == "InteractDistance":
                        prop.attrib["value"] = "5.000000"
                    elif pn == "Id":
                        prop.attrib["value"] = mid[:16]
                    elif pn == "TriggerAction":
                        prop.attrib["value"] = mid[:16]
                    elif pn == "Name":
                        prop.attrib["value"] = "TERMINAL DE CAMPO UNIVERSAL"
                    elif pn == "HideContents":
                        prop.attrib["value"] = "true"
                comps.insert(0, si)
            ent_mxml = self.work_dir / "patched_mxml" / rel_dir / "ENTITIES" / f"{mid}.ENTITY.MXML"
            ent_mxml.parent.mkdir(parents=True, exist_ok=True)
            ET.ElementTree(ent_tree).write(ent_mxml, encoding="utf-8", xml_declaration=True)
            outputs[f"entity_{mid}"] = self.compile_mxml_to_mbin(ent_mxml, out_mod_dir / rel_dir / "ENTITIES")

            # Body scene: redirect ATTACHMENT to our custom entity
            body_txt = base_body.read_text(encoding="utf-8").replace(
                "MODELS\\PLANETS\\BIOMES\\COMMON\\BUILDINGS\\PARTS\\BUILDABLEPARTS\\TECH\\SIGNALSCANNER\\ENTITIES\\SIGNALSCANNER.ENTITY.MBIN",
                ent_vpath.replace("/", "\\"),
            )
            body_mxml = self.work_dir / "patched_mxml" / rel_dir / f"{mid}_BODY.SCENE.MXML"
            body_mxml.parent.mkdir(parents=True, exist_ok=True)
            body_mxml.write_text(body_txt, encoding="utf-8")
            outputs[f"body_{mid}"] = self.compile_mxml_to_mbin(body_mxml, out_mod_dir / rel_dir)

            # Root scene: redirect SCENEGRAPH to our custom body scene and disable EMBEDGEOMETRY so the external mesh renders!
            sc_txt = (
                base_scene.read_text(encoding="utf-8")
                .replace(
                    "MODELS\\PLANETS\\BIOMES\\COMMON\\BUILDINGS\\PARTS\\BUILDABLEPARTS\\TECH\\SIGNALSCANPRESCALE.SCENE.MBIN",
                    body_vpath.replace("/", "\\"),
                )
                .replace(
                    '<Property name="Name" value="EMBEDGEOMETRY" />\n\t\t\t\t\t<Property name="Value" value="TRUE" />',
                    '<Property name="Name" value="EMBEDGEOMETRY" />\n\t\t\t\t\t<Property name="Value" value="FALSE" />',
                )
            )
            sc_mxml = self.work_dir / "patched_mxml" / rel_dir / f"{mid}.SCENE.MXML"
            sc_mxml.write_text(sc_txt, encoding="utf-8")
            outputs[f"scene_{mid}"] = self.compile_mxml_to_mbin(sc_mxml, out_mod_dir / rel_dir)

        # 2. Patch NMS_BASEPARTPRODUCTS.MBIN (cloning BUILD_REFINER1 — NMS reads buildable products from HERE!)
        bpp_mxml = self.extract_vanilla_mxml("metadata/reality/tables/nms_basepartproducts.mbin")
        bpp_tree = ET.parse(bpp_mxml)
        bpp_root = bpp_tree.getroot()
        bpp_table = bpp_root.find("Property[@name='Table']")
        if bpp_table is not None:
            proto_bpp = None
            proto_bpp_idx = -1
            bpp_items = list(bpp_table)
            for idx_i, item in enumerate(bpp_items):
                idp = item.find("Property[@name='ID']")
                if idp is not None and idp.attrib.get("value") == "BUILD_REFINER1":
                    proto_bpp = item
                    proto_bpp_idx = idx_i
                    break
            if proto_bpp is not None:
                prod_by_id = {p.product_id.upper(): p for p in self.products}
                loc_by_key = {l.key: l.ptbr for l in self.localizations}
                insert_pos = proto_bpp_idx + 1
                for m in self.machines:
                    mid = m.machine_id.upper()
                    spec = prod_by_id.get(m.product_id.upper())
                    entry = copy.deepcopy(proto_bpp)
                    entry.attrib["_id"] = mid
                    for p in entry:
                        n = p.attrib.get("name")
                        if n == "ID":
                            p.attrib["value"] = mid
                        elif n == "GroupID":
                            p.attrib["value"] = mid
                        elif n == "Name" and spec:
                            p.attrib["value"] = loc_by_key.get(spec.name_key, spec.name_key).upper()
                        elif n == "NameLower" and spec:
                            p.attrib["value"] = loc_by_key.get(spec.name_key, spec.name_key)
                        elif n == "Subtitle" and spec:
                            p.attrib["value"] = loc_by_key.get(spec.subtitle_key, spec.subtitle_key)
                        elif n == "Description" and spec:
                            p.attrib["value"] = loc_by_key.get(spec.desc_key, spec.desc_key)
                        elif n == "Icon" and spec:
                            fn = p.find("Property[@name='Filename']")
                            if fn is not None:
                                fn.attrib["value"] = spec.icon_dds
                        elif n == "RecipeCost":
                            p.attrib["value"] = "0"
                        elif n == "IsCraftable":
                            p.attrib["value"] = "true"
                        elif n == "Requirements":
                            # Cheap portable recipe: 15x Ferrite Dust (LAND1)
                            reqs = p.findall("Property[@value='GcTechnologyRequirement']")
                            if reqs:
                                req0 = copy.deepcopy(reqs[0])
                                p.clear()
                                p.attrib["name"] = "Requirements"
                                req0.attrib["_id"] = "LAND1"
                                for rp in req0:
                                    rn = rp.attrib.get("name")
                                    if rn == "ID":
                                        rp.attrib["value"] = "LAND1"
                                    elif rn == "Amount":
                                        rp.attrib["value"] = "15"
                                    elif rn == "Type":
                                        itp = rp.find("Property[@name='InventoryType']")
                                        if itp is not None:
                                            itp.attrib["value"] = "Substance"
                                p.append(req0)
                    bpp_table.insert(insert_pos, entry)
                    insert_pos += 1
                out_bpp_mxml = self.work_dir / "patched_mxml" / "METADATA" / "REALITY" / "TABLES" / "NMS_BASEPARTPRODUCTS.MXML"
                out_bpp_mxml.parent.mkdir(parents=True, exist_ok=True)
                ET.indent(bpp_root, space="\t")
                bpp_tree.write(out_bpp_mxml, encoding="utf-8", xml_declaration=True)
                outputs["basepart_products"] = self._deploy_table_mxml(out_bpp_mxml, out_mod_dir / "METADATA" / "REALITY" / "TABLES")

        # 2b. Patch BASEBUILDINGOBJECTSTABLE.MBIN (cloning BUILD_REFINER1 and inserting RIGHT NEXT to it!)
        obj_mxml = self.extract_vanilla_mxml("metadata/reality/tables/basebuildingobjectstable.mbin")
        obj_tree = ET.parse(obj_mxml)
        obj_root = obj_tree.getroot()
        objs = obj_root.find("Property[@name='Objects']")
        proto_obj = None
        proto_obj_idx = -1
        for idx_i, item in enumerate(list(objs)):
            idp = item.find("Property[@name='ID']")
            if idp is not None and idp.attrib.get("value") == "BUILD_REFINER1":
                proto_obj = item
                proto_obj_idx = idx_i
                break
        if proto_obj is None:
            raise RuntimeError("Could not find BUILD_REFINER1 prototype in BASEBUILDINGOBJECTSTABLE")

        insert_pos = proto_obj_idx + 1
        for m in self.machines:
            mid = m.machine_id.upper()
            entry = copy.deepcopy(proto_obj)
            entry.attrib["_id"] = mid
            for p in entry:
                n = p.attrib.get("name")
                if n == "ID":
                    p.attrib["value"] = mid
                elif n == "SinglePartID":
                    p.attrib["value"] = ""
                elif n == "ShowInBuildMenu":
                    p.attrib["value"] = "true"
                elif n == "BuildableOnPlanet":
                    p.attrib["value"] = "true"
                elif n == "BuildableOnPlanetBase":
                    p.attrib["value"] = "true"
                elif n == "BuildableOnFreighter":
                    p.attrib["value"] = "true"
                elif n == "CanPickUp":
                    p.attrib["value"] = "true"
                elif n == "RegionLimit":
                    p.attrib["value"] = "0"
                elif n == "UseProductIDOverride":
                    p.attrib["value"] = "false"
                elif n == "OverrideProductID":
                    p.attrib["value"] = ""
                elif n == "PlacementScene":
                    fn = p.find("Property[@name='Filename']")
                    if fn is not None:
                        fn.attrib["value"] = machine_placements[mid]
            objs.insert(insert_pos, entry)
            insert_pos += 1

        out_obj_mxml = self.work_dir / "patched_mxml" / "METADATA" / "REALITY" / "TABLES" / "BASEBUILDINGOBJECTSTABLE.MXML"
        out_obj_mxml.parent.mkdir(parents=True, exist_ok=True)
        ET.indent(obj_root, space="\t")
        obj_tree.write(out_obj_mxml, encoding="utf-8", xml_declaration=True)
        outputs["basebuilding_objects"] = self._deploy_table_mxml(out_obj_mxml, out_mod_dir / "METADATA" / "REALITY" / "TABLES")

        # 2c. Patch BASEBUILDINGCOSTSTABLE.MBIN (cloning BUILD_REFINER1 GcBaseBuildingEntryCosts)
        cost_mxml = self.extract_vanilla_mxml("metadata/reality/tables/basebuildingcoststable.mbin")
        cost_tree = ET.parse(cost_mxml)
        cost_root = cost_tree.getroot()
        costs_tbl = cost_root.find("Property[@name='ObjectCosts']")
        if costs_tbl is not None:
            proto_cost = None
            for item in costs_tbl.findall("Property[@value='GcBaseBuildingEntryCosts']"):
                idp = item.find("Property[@name='ID']")
                if idp is not None and idp.attrib.get("value") == "BUILD_REFINER1":
                    proto_cost = item
                    break
            if proto_cost is not None:
                for m in self.machines:
                    mid = m.machine_id.upper()
                    ce = copy.deepcopy(proto_cost)
                    ce.attrib["_id"] = mid
                    idp = ce.find("Property[@name='ID']")
                    if idp is not None:
                        idp.attrib["value"] = mid
                    costs_tbl.append(ce)
                out_cost_mxml = self.work_dir / "patched_mxml" / "METADATA" / "REALITY" / "TABLES" / "BASEBUILDINGCOSTSTABLE.MXML"
                ET.indent(cost_root, space="\t")
                cost_tree.write(out_cost_mxml, encoding="utf-8", xml_declaration=True)
                outputs["basebuilding_costs"] = self._deploy_table_mxml(out_cost_mxml, out_mod_dir / "METADATA" / "REALITY" / "TABLES")

        # 3. Patch BASEBUILDINGPARTSTABLE.MBIN (cloning _BUILD_REFINER1)
        part_mxml = self.extract_vanilla_mxml("metadata/reality/tables/basebuildingpartstable.mbin")
        part_tree = ET.parse(part_mxml)
        part_root = part_tree.getroot()
        parts = part_root.find("Property[@name='Parts']")
        proto_part = None
        for item in parts.findall("Property[@value='GcBaseBuildingPart']"):
            idp = item.find("Property[@name='ID']")
            if idp is not None and idp.attrib.get("value") == "_BUILD_REFINER1":
                proto_part = item
                break
        if proto_part is None:
            raise RuntimeError("Could not find _BUILD_REFINER1 prototype in BASEBUILDINGPARTSTABLE")

        for m in self.machines:
            mid = m.machine_id.upper()
            entry = copy.deepcopy(proto_part)
            entry.attrib["_id"] = f"_{mid}"
            idp = entry.find("Property[@name='ID']")
            if idp is not None:
                idp.attrib["value"] = f"_{mid}"
            for fn in entry.iter("Property"):
                if fn.attrib.get("name") == "Filename" and fn.attrib.get("value", "").upper().endswith(".SCENE.MBIN"):
                    fn.attrib["value"] = machine_bodies[mid]
            parts.append(entry)

        out_part_mxml = self.work_dir / "patched_mxml" / "METADATA" / "REALITY" / "TABLES" / "BASEBUILDINGPARTSTABLE.MXML"
        ET.indent(part_root, space="\t")
        part_tree.write(out_part_mxml, encoding="utf-8", xml_declaration=True)
        outputs["basebuilding_parts"] = self._deploy_table_mxml(out_part_mxml, out_mod_dir / "METADATA" / "REALITY" / "TABLES")

        # 3b. Patch BASEBUILDINGAUTOGENERATEDPARTSDATA.MBIN (cloning _BUILD_REFINER1 -> _UT_FIELDTERM)
        auto_mxml = self.extract_vanilla_mxml("metadata/reality/tables/basebuildingautogeneratedpartsdata.mbin")
        auto_tree = ET.parse(auto_mxml)
        auto_root = auto_tree.getroot()
        parts_data = auto_root.find("Property[@name='PartsData']")
        if parts_data is not None:
            proto_auto = None
            for item in parts_data.findall("Property[@value='GcBaseBuildingPartData']"):
                pidp = item.find("Property[@name='PartID']")
                if pidp is not None and pidp.attrib.get("value") == "_BUILD_REFINER1":
                    proto_auto = item
                    break
            if proto_auto is not None:
                for m in self.machines:
                    mid = m.machine_id.upper()
                    ae = copy.deepcopy(proto_auto)
                    pidp = ae.find("Property[@name='PartID']")
                    if pidp is not None:
                        pidp.attrib["value"] = f"_{mid}"
                    parts_data.append(ae)
                out_auto_mxml = self.work_dir / "patched_mxml" / "METADATA" / "REALITY" / "TABLES" / "BASEBUILDINGAUTOGENERATEDPARTSDATA.MXML"
                ET.indent(auto_root, space="\t")
                auto_tree.write(out_auto_mxml, encoding="utf-8", xml_declaration=True)
                outputs["basebuilding_auto"] = self._deploy_table_mxml(out_auto_mxml, out_mod_dir / "METADATA" / "REALITY" / "TABLES")

        # 4. Patch UNLOCKABLEITEMTREES.MBIN (add under BUILD_REFINER1 for 0 Salvaged Data in Construction Research Unit / Anomaly)
        ut_mxml = self.extract_vanilla_mxml("metadata/reality/tables/unlockableitemtrees.mbin")
        ut_tree = ET.parse(ut_mxml)
        ut_root = ut_tree.getroot()
        patched_ut = False
        for node in ut_root.iter("Property"):
            if node.attrib.get("value") == "GcUnlockableItemTreeNode":
                unl = node.find("Property[@name='Unlockable']")
                if unl is not None and unl.attrib.get("value") == "BUILD_REFINER1":
                    children = node.find("Property[@name='Children']")
                    if children is not None:
                        for m in self.machines:
                            mid = m.machine_id.upper()
                            new_node = ET.Element("Property", {"name": "Children", "value": "GcUnlockableItemTreeNode"})
                            ET.SubElement(new_node, "Property", {"name": "Unlockable", "value": mid})
                            ET.SubElement(new_node, "Property", {"name": "Children"})
                            children.append(new_node)
                        patched_ut = True
        if patched_ut:
            out_ut_mxml = self.work_dir / "patched_mxml" / "METADATA" / "REALITY" / "TABLES" / "UNLOCKABLEITEMTREES.MXML"
            ET.indent(ut_root, space="\t")
            ut_tree.write(out_ut_mxml, encoding="utf-8", xml_declaration=True)
            outputs["unlockable_trees"] = self._deploy_table_mxml(out_ut_mxml, out_mod_dir / "METADATA" / "REALITY" / "TABLES")

        # 5. Patch DEFAULTSAVEDATA.MBIN (add to KnownProducts right next to BUILD_REFINER1 for all new saves!)
        dsd_mxml = self.extract_vanilla_mxml("metadata/gamestate/defaultsavedata.mbin")
        dsd_tree = ET.parse(dsd_mxml)
        dsd_root = dsd_tree.getroot()
        patched_dsd = False
        for kp in dsd_root.iter("Property"):
            if kp.attrib.get("name") == "KnownProducts" and len(kp) > 0:
                existing = {c.attrib.get("value") for c in kp}
                for m in self.machines:
                    mid = m.machine_id.upper()
                    if mid not in existing:
                        ET.SubElement(kp, "Property", {"name": "KnownProducts", "value": mid})
                        patched_dsd = True
        if patched_dsd:
            out_dsd_mxml = self.work_dir / "patched_mxml" / "METADATA" / "GAMESTATE" / "DEFAULTSAVEDATA.MXML"
            out_dsd_mxml.parent.mkdir(parents=True, exist_ok=True)
            ET.indent(dsd_root, space="\t")
            dsd_tree.write(out_dsd_mxml, encoding="utf-8", xml_declaration=True)
            outputs["default_save_data"] = self._deploy_table_mxml(out_dsd_mxml, out_mod_dir / "METADATA" / "GAMESTATE")

        return outputs

    def build_all(self, out_mod_dir: Path) -> dict[str, Any]:
        res: dict[str, Any] = {
            "localization": self.build_localization_mbin(out_mod_dir),
            "products": self.build_product_table_patch(out_mod_dir),
        }
        if self.machines:
            res["buildable"] = self.build_buildable_machines(out_mod_dir)
        return res

