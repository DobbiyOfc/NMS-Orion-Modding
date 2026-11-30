"""Live Cel-Shading Shader Tuner (`toolchain/scripts/cel_live_tuner.py`).

Watches `sdk/projects/OrionCelShadingPro/cel_live.json` while No Man's Sky is running.
On every save:
  1. Patches all 8 NMS post-process `.frag` shaders with the new parameters.
  2. Compiles `.frag -> .spv` via `toolchain/shaders/glslang.exe` (~0.15s).
  3. Updates `<NMS>/GAMEDATA/MODS/OrionCelShadingPro/shaders/code/bin/pc/*.spv` so changes persist.
  4. Writes `runtime/telemetry/live_shaders/manifest.txt` (FNV-1a hash + .spv path) for live Vulkan pipeline hot-swap.

Usage:
  cel_live_tuner.bat
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from toolchain.ui_tokens.config import detect_nms_game_dir

GLSLANG = ROOT / "toolchain" / "shaders" / "glslang.exe"
PROJ_DIR = ROOT / "sdk" / "projects" / "OrionCelShadingPro"
CFG_PATH = PROJ_DIR / "cel_live.json"
SHADERS_DIR = PROJ_DIR / "shaders"
LIVE_DIR = ROOT / "runtime" / "telemetry" / "live_shaders"


def fnv1a_64(data: bytes) -> int:
    h = 0xCBF29CE484222325
    for b in data:
        h ^= b
        h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


def patch_glsl(src: str, cfg: dict) -> str:
    bands = float(cfg.get("bands", 5.0))
    smooth = float(cfg.get("smoothness", 0.085))
    toon_str = float(cfg.get("toon_strength", 0.58))
    sat = float(cfg.get("saturation", 1.14))
    halftone = float(cfg.get("halftone_strength", 0.12))
    thick = float(cfg.get("outline_thickness", 1.30))
    opacity = float(cfg.get("outline_opacity", 0.86))
    rim = float(cfg.get("rim_strength", 0.16))

    out = re.sub(
        r"_orionQuantizeToon\(luma,\s*[0-9.]+,\s*[0-9.]+\)",
        f"_orionQuantizeToon(luma, {bands:.3f}, {smooth:.4f})",
        src,
    )
    out = re.sub(
        r"mix\(1\.0,\s*qLuma\s*/\s*luma,\s*[0-9.]+\)",
        f"mix(1.0, qLuma / luma, {toon_str:.3f})",
        out,
    )
    out = re.sub(
        r"mix\(vec3\(postLuma\),\s*toon,\s*[0-9.]+\)",
        f"mix(vec3(postLuma), toon, {sat:.3f})",
        out,
    )
    out = re.sub(
        r"dotMask\s*\*\s*[0-9.]+\s*\*\s*shadowMask",
        f"dotMask * {halftone:.3f} * shadowMask",
        out,
    )
    out = re.sub(
        r"\(1\.0\s*/\s*vec2\(textureSize\(gBufferMap,\s*0\)\)\)\s*\*\s*[0-9.]+",
        f"(1.0 / vec2(textureSize(gBufferMap, 0))) * {thick:.3f}",
        out,
    )
    out = re.sub(
        r"rimMask\s*\*\s*[0-9.]+",
        f"rimMask * {rim:.3f}",
        out,
    )
    out = re.sub(
        r"mix\(toon,\s*inkColor,\s*inkMask\s*\*\s*[0-9.]+\)",
        f"mix(toon, inkColor, inkMask * {opacity:.3f})",
        out,
    )
    return out


def compile_and_deploy() -> None:
    cfg = json.loads(CFG_PATH.read_text(encoding="utf-8"))
    LIVE_DIR.mkdir(parents=True, exist_ok=True)
    nms_dir = detect_nms_game_dir()
    nms_spv_dir = (
        nms_dir / "GAMEDATA" / "MODS" / "OrionCelShadingPro" / "shaders" / "code" / "bin" / "pc"
        if nms_dir
        else None
    )

    t0 = time.perf_counter()
    manifest_lines: list[str] = []
    ok_count = 0

    for frag in sorted(SHADERS_DIR.glob("*_cel.frag")):
        base_name = frag.stem.replace("_cel", "") + ".spv"
        patched_src = patch_glsl(frag.read_text(encoding="utf-8"), cfg)
        tmp_frag = LIVE_DIR / frag.name
        out_spv = LIVE_DIR / base_name
        tmp_frag.write_text(patched_src, encoding="utf-8")

        res = subprocess.run(
            [str(GLSLANG), "-V", str(tmp_frag), "-o", str(out_spv)],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            print(f"[ERROR] {frag.name}: {res.stdout} {res.stderr}")
            continue

        # Record hash of existing installed shader (so VulkanHook can match the live pipeline)
        orig_hash = 0
        if nms_spv_dir and (nms_spv_dir / base_name).exists():
            orig_hash = fnv1a_64((nms_spv_dir / base_name).read_bytes())
            shutil.copy2(out_spv, nms_spv_dir / base_name)
        else:
            orig_hash = fnv1a_64(out_spv.read_bytes())

        manifest_lines.append(f"0x{orig_hash:016X} {out_spv}")
        ok_count += 1

    (LIVE_DIR / "manifest.txt").write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")
    ms = (time.perf_counter() - t0) * 1000.0
    print(
        f"[CelLiveTuner] Compiled {ok_count} shaders in {ms:.0f} ms "
        f"(bands={cfg.get('bands')}, outline={cfg.get('outline_thickness')}px @ {cfg.get('outline_opacity')}, "
        f"sat={cfg.get('saturation')}, halftone={cfg.get('halftone_strength')})"
    )


def main() -> int:
    print(f"[CelLiveTuner] Watching: {CFG_PATH}")
    print("[CelLiveTuner] Edit & save cel_live.json at any time to recompile & hot-swap shaders!")
    last_mtime = -1.0
    try:
        while True:
            if CFG_PATH.exists():
                m = CFG_PATH.stat().st_mtime
                if m != last_mtime:
                    last_mtime = m
                    try:
                        compile_and_deploy()
                    except Exception as exc:
                        print(f"[CelLiveTuner] Error: {exc}")
            time.sleep(0.3)
    except KeyboardInterrupt:
        print("\n[CelLiveTuner] Stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
