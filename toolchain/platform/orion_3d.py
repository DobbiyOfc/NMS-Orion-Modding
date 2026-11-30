"""Pilar 8: 3D Hologram Material Pipeline & Shader PAK Inspector (Orion3D).

Provides:
- Direct inspection of NMSARC.Shaders.pak (Vulkan SPIR-V shaders)
- Programmatic cloning & tinting of vanilla .MATERIAL.MBIN hologram materials
  (compiled and verified via OrionMBIN)
- Documented integration helpers for RENDERFRONT / cGcModelView 3D UI previews.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Optional

from toolchain.orion_pak import OrionPak

from .data_patcher import OrionDataPatcher, PCBANKS_DIR

SHADERS_PAK = PCBANKS_DIR / "NMSARC.Shaders.pak"
DEFAULT_HOLOGRAM_MATERIAL = (
    "models/common/spacecraft/frigates/hologramfrigates/holoscience/trail_mat.material.mbin"
)


class Orion3D:
    """Manages hologram .MATERIAL.MBIN generation and shader archive inspection."""

    def __init__(self, patcher: Optional[OrionDataPatcher] = None) -> None:
        self.patcher = patcher or OrionDataPatcher()

    def inspect_shaders_pak(self, limit: int = 20) -> dict[str, object]:
        if not SHADERS_PAK.exists():
            return {"exists": False, "count": 0, "sample": []}
        with OrionPak(SHADERS_PAK) as pak:
            names = list(pak.filenames)
        return {
            "exists": True,
            "pak_size_mb": round(SHADERS_PAK.stat().st_size / (1024 * 1024), 2),
            "count": len(names),
            "sample": names[:limit],
        }

    def create_hologram_material(
        self,
        out_dir: Path,
        material_name: str,
        tint_rgba: tuple[float, float, float, float] = (0.15, 0.85, 1.0, 0.85),
        base_material_vpath: str = DEFAULT_HOLOGRAM_MATERIAL,
    ) -> Path:
        """Clone a vanilla hologram .MATERIAL.MBIN, customize tint/emissive uniforms, and compile via OrionMBIN."""
        vanilla_mxml = self.patcher.extract_vanilla_mxml(base_material_vpath)
        tree = ET.parse(vanilla_mxml)
        root = tree.getroot()

        name_prop = root.find("Property[@name='Name']")
        if name_prop is not None:
            name_prop.attrib["value"] = material_name

        # Update gMaterialColourVec4 uniform if present
        for uniform in root.iter("Property"):
            if uniform.attrib.get("value") == "TkMaterialUniform_Float":
                uname = uniform.find("Property[@name='Name']")
                if uname is not None and uname.attrib.get("value") == "gMaterialColourVec4":
                    vals = uniform.find("Property[@name='Values']")
                    if vals is not None:
                        for k, v in zip(("X", "Y", "Z", "W"), tint_rgba):
                            p = vals.find(f"Property[@name='{k}']")
                            if p is not None:
                                p.attrib["value"] = f"{v:.6f}"

        out_mxml = self.patcher.work_dir / "patched_mxml" / "MATERIALS" / f"{material_name.upper()}.MATERIAL.MXML"
        out_mxml.parent.mkdir(parents=True, exist_ok=True)
        ET.indent(root, space="\t")
        tree.write(out_mxml, encoding="utf-8", xml_declaration=True)
        return self.patcher.compile_mxml_to_mbin(out_mxml, out_dir)
