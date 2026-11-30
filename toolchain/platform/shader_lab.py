"""Phase 2: Deep Material Builder & SPIR-V / GLSL ShaderLab Pipeline.

Level 1: Full programmatic .MATERIAL.MBIN builder powered directly by OrionMBIN
         (supports all flags, samplers, float/uint uniforms, and presets).
Level 2: Direct inspection/extraction of NMSARC.Shaders.pak, SPIR-V header
         validation/hashing, and GLSL <-> SPIR-V compilation via Vulkan SDK
         tools (spirv-cross & glslangValidator) when present.
"""

from __future__ import annotations

import copy
import os
import shutil
import struct
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from toolchain.orion_pak import OrionPak

from toolchain.ui_tokens.config import ORION_ROOT, TELEMETRY_DIR, detect_nms_game_dir
from toolchain.mbin import MBINDocument, MBINHeader, SchemaRegistry, read_mbin, write_mbin

SPIRV_MAGIC = 0x07230203
DEFAULT_HOLOGRAM_MATERIAL = (
    "models/common/spacecraft/frigates/hologramfrigates/holoscience/trail_mat.material.mbin"
)


def fnv1a_64(data: bytes) -> int:
    """64-bit FNV-1a hash matching VulkanHook.h's SPIR-V module hash."""
    h = 0xCBF29CE484222325
    for b in data:
        h ^= b
        h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


@dataclass(frozen=True)
class SpirvInfo:
    valid: bool
    byte_length: int
    version_major: int
    version_minor: int
    generator: int
    bound: int
    fnv1a_hash: int


def inspect_spirv(data: bytes) -> SpirvInfo:
    """Validate and inspect a SPIR-V binary header (20 bytes)."""
    if len(data) < 20 or (len(data) % 4) != 0:
        return SpirvInfo(False, len(data), 0, 0, 0, 0, fnv1a_64(data))
    magic, version, gen, bound, _schema = struct.unpack_from("<5I", data, 0)
    if magic != SPIRV_MAGIC:
        return SpirvInfo(False, len(data), 0, 0, 0, 0, fnv1a_64(data))
    major = (version >> 16) & 0xFF
    minor = (version >> 8) & 0xFF
    return SpirvInfo(True, len(data), major, minor, gen, bound, fnv1a_64(data))


class MaterialBuilder:
    """Fluent, pure-Python `.MATERIAL.MBIN` generator powered by OrionMBIN."""

    def __init__(self, name: str, registry: Optional[SchemaRegistry] = None, doc: Optional[MBINDocument] = None) -> None:
        self.registry = registry or SchemaRegistry.load_or_extract()
        schema = self.registry.get_by_name("cTkMaterialData")
        if schema is None:
            raise KeyError("cTkMaterialData schema not found in SchemaRegistry")
        if doc is not None:
            self.doc = copy.deepcopy(doc)
            self.doc.data["Name"] = name
        else:
            self.doc = MBINDocument(
                template_name="cTkMaterialData",
                header=MBINHeader(name_hash=schema.name_hash, guid=schema.guid),
                data={
                    "Name": name,
                    "Metamaterial": "",
                    "Class": {"MaterialClass": "Opaque"},
                    "TransparencyLayerID": 0,
                    "CastShadow": True,
                    "DisableZTest": False,
                    "CreateFur": False,
                    "EnableLodFade": True,
                    "UseShaderMill": False,
                    "Link": "",
                    "Shader": "SHADERS/UBERSHADER.SHADER.BIN",
                    "Flags": [],
                    "FxFlags": [],
                    "Uniforms_Float": [
                        {
                            "Name": "gMaterialColourVec4",
                            "Values": {"X": 1.0, "Y": 1.0, "Z": 1.0, "W": 1.0},
                            "ExtendedValues": [],
                        },
                        {
                            "Name": "gMaterialParamsVec4",
                            "Values": {"X": 0.9, "Y": 0.5, "Z": 0.0, "W": 0.0},
                            "ExtendedValues": [],
                        },
                    ],
                    "Uniforms_UInt": [],
                    "Samplers": [],
                    "ShaderMillDataHash": 0,
                },
            )

    @classmethod
    def from_mbin(cls, path: Path | str, new_name: Optional[str] = None, registry: Optional[SchemaRegistry] = None) -> "MaterialBuilder":
        reg = registry or SchemaRegistry.load_or_extract()
        doc = read_mbin(path, reg)
        return cls(name=new_name or str(doc.data.get("Name", "CustomMat")), registry=reg, doc=doc)

    def set_class(self, material_class: str) -> "MaterialBuilder":
        self.doc.data["Class"] = {"MaterialClass": material_class}
        return self

    def set_shader(self, shader_vpath: str) -> "MaterialBuilder":
        self.doc.data["Shader"] = shader_vpath
        return self

    def set_cast_shadow(self, enabled: bool) -> "MaterialBuilder":
        self.doc.data["CastShadow"] = bool(enabled)
        return self

    def add_flag(self, flag_name: str) -> "MaterialBuilder":
        flags = self.doc.data.setdefault("Flags", [])
        if not any(f.get("MaterialFlag") == flag_name for f in flags):
            flags.append({"MaterialFlag": flag_name})
        return self

    def remove_flag(self, flag_name: str) -> "MaterialBuilder":
        self.doc.data["Flags"] = [f for f in self.doc.data.get("Flags", []) if f.get("MaterialFlag") != flag_name]
        return self

    def set_uniform_float(self, uniform_name: str, xyzw: tuple[float, float, float, float]) -> "MaterialBuilder":
        uniforms = self.doc.data.setdefault("Uniforms_Float", [])
        vec = {"X": float(xyzw[0]), "Y": float(xyzw[1]), "Z": float(xyzw[2]), "W": float(xyzw[3])}
        for u in uniforms:
            if u.get("Name") == uniform_name:
                u["Values"] = vec
                return self
        uniforms.append({"Name": uniform_name, "Values": vec, "ExtendedValues": []})
        return self

    def set_uniform_uint(self, uniform_name: str, xyzw: tuple[int, int, int, int]) -> "MaterialBuilder":
        uniforms = self.doc.data.setdefault("Uniforms_UInt", [])
        vec = {"X": int(xyzw[0]), "Y": int(xyzw[1]), "Z": int(xyzw[2]), "W": int(xyzw[3])}
        for u in uniforms:
            if u.get("Name") == uniform_name:
                u["Values"] = vec
                return self
        uniforms.append({"Name": uniform_name, "Values": vec, "ExtendedValues": []})
        return self

    def set_sampler(
        self,
        sampler_name: str,
        dds_vpath: str,
        is_srgb: bool = True,
        is_cube: bool = False,
        use_mipmaps: bool = True,
    ) -> "MaterialBuilder":
        samplers = self.doc.data.setdefault("Samplers", [])
        entry = {
            "Name": sampler_name,
            "Map": dds_vpath,
            "IsCube": is_cube,
            "UseCompression": True,
            "UseMipMaps": use_mipmaps,
            "IsSRGB": is_srgb,
            "MaterialAlternativeId": "",
            "TextureAddressMode": "Wrap",
            "TextureFilterMode": "Trilinear",
            "Anisotropy": 0,
        }
        for i, s in enumerate(samplers):
            if s.get("Name") == sampler_name:
                samplers[i] = {**s, **entry}
                return self
        samplers.append(entry)
        return self

    def preset_hologram(self, rgba: tuple[float, float, float, float] = (0.15, 0.85, 1.0, 0.85)) -> "MaterialBuilder":
        return (
            self.set_class("Additive")
            .set_cast_shadow(False)
            .add_flag("_F01_DIFFUSEMAP")
            .add_flag("_F07_UNLIT")
            .set_uniform_float("gMaterialColourVec4", rgba)
            .set_uniform_float("gMaterialParamsVec4", (0.9, 0.5, 0.0, 1.0))
        )

    def preset_energy_blade(self, rgba: tuple[float, float, float, float] = (0.1, 0.5, 1.0, 1.0), glow: float = 4.0) -> "MaterialBuilder":
        return (
            self.set_class("Additive")
            .set_cast_shadow(False)
            .add_flag("_F01_DIFFUSEMAP")
            .add_flag("_F07_UNLIT")
            .set_uniform_float("gMaterialColourVec4", rgba)
            .set_uniform_float("gMaterialParamsVec4", (0.0, 0.0, 0.0, glow))
        )

    def compile(self, out_path: Path | str) -> Path:
        return write_mbin(self.doc, out_path, self.registry)


class ShaderLab:
    """Inspects NMSARC.Shaders.pak and orchestrates SPIR-V <-> GLSL compilation."""

    def __init__(self, pcbanks_dir: Optional[Path] = None, work_dir: Optional[Path] = None) -> None:
        if pcbanks_dir is not None:
            self.pcbanks_dir = pcbanks_dir
        else:
            nms = detect_nms_game_dir()
            self.pcbanks_dir = (nms / "GAMEDATA" / "PCBANKS") if nms else Path()
        self.shaders_pak = self.pcbanks_dir / "NMSARC.Shaders.pak"
        self.work_dir = work_dir or (TELEMETRY_DIR / "shader_lab")
        self.work_dir.mkdir(parents=True, exist_ok=True)
        self.glslang = self._find_tool("glslangValidator") or self._find_tool("glslang")
        self.spirv_cross = self._find_tool("spirv-cross")

    @staticmethod
    def _find_tool(name: str) -> Optional[Path]:
        hit = shutil.which(name)
        if hit:
            return Path(hit)
        candidates = [
            ORION_ROOT / "tools" / "shaders" / f"{name}.exe",
            ORION_ROOT / "tools" / f"{name}.exe",
        ]
        vk_sdk = os.environ.get("VULKAN_SDK")
        if vk_sdk:
            candidates.append(Path(vk_sdk) / "Bin" / f"{name}.exe")
        for c in candidates:
            if c.exists():
                return c
        return None

    def capabilities(self) -> dict[str, Any]:
        return {
            "shaders_pak_exists": self.shaders_pak.exists(),
            "glslangValidator": str(self.glslang) if self.glslang else None,
            "spirv_cross": str(self.spirv_cross) if self.spirv_cross else None,
        }

    def list_shaders(self, pattern: str = "", limit: int = 50) -> list[str]:
        if not self.shaders_pak.exists():
            return []
        pat = pattern.lower()
        with OrionPak(self.shaders_pak) as pak:
            names = [n for n in pak.filenames if (not pat or pat in n.lower())]
        return names[:limit]

    def extract_shader(self, virtual_path: str, out_dir: Optional[Path] = None) -> Path:
        dest = out_dir or (self.work_dir / "extracted")
        dest.mkdir(parents=True, exist_ok=True)
        vlow = virtual_path.strip().lstrip("/\\").replace("\\", "/").lower()
        with OrionPak(self.shaders_pak) as pak:
            match = next((n for n in pak.filenames if n.lower() == vlow), None)
            if not match:
                raise FileNotFoundError(f"Shader not found in NMSARC.Shaders.pak: {virtual_path}")
            pak.extract([match], dest)
            return dest / match

    def find_embedded_spirv_chunks(self, shader_bin_path: Path | str) -> list[tuple[int, SpirvInfo]]:
        """Locate embedded SPIR-V modules inside an NMS .SHADER.BIN container."""
        raw = Path(shader_bin_path).read_bytes()
        magic_bytes = struct.pack("<I", SPIRV_MAGIC)
        found: list[tuple[int, SpirvInfo]] = []
        pos = 0
        while True:
            pos = raw.find(magic_bytes, pos)
            if pos == -1:
                break
            info = inspect_spirv(raw[pos : pos + 20])
            if info.valid and 1 <= info.version_major <= 2:
                found.append((pos, info))
            pos += 4
        return found

    def compile_glsl_to_spirv(self, glsl_path: Path | str, out_spv: Path | str, stage: Optional[str] = None) -> Path:
        if self.glslang is None:
            raise RuntimeError("glslangValidator not found. Install Vulkan SDK or place it in tools/shaders/.")
        out = Path(out_spv)
        out.parent.mkdir(parents=True, exist_ok=True)
        cmd = [str(self.glslang), "-V"]
        if stage:
            cmd.extend(["-S", stage])
        cmd.extend(["-o", str(out), str(glsl_path)])
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"GLSL compile failed:\n{res.stdout}\n{res.stderr}")
        return out

    def decompile_spirv_to_glsl(self, spv_path: Path | str, out_glsl: Path | str) -> Path:
        if self.spirv_cross is None:
            raise RuntimeError("spirv-cross not found. Install Vulkan SDK or place it in tools/shaders/.")
        out = Path(out_glsl)
        out.parent.mkdir(parents=True, exist_ok=True)
        res = subprocess.run(
            [str(self.spirv_cross), str(spv_path), "--output", str(out)],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f"SPIRV-Cross decompile failed:\n{res.stdout}\n{res.stderr}")
        return out

