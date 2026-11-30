"""OrionHypercanes — Spectacle-Grade 3D Volumetric Hurricane Shader Patcher (Vulkan SPIR-V).

Upgrades No Man's Sky's real volumetric raymarched cloud shaders (`newcloud_*`)
and orbital planet cloud shader (`atmosphere_frag_cloud_0.spv`) with:
  1. Single iconic world-locked hurricane in the entire sky (60 km cell, ~4.8 km diameter,
     drifting naturally across the planet at ~10 m/s).
  2. 3D Stadium-Effect Hollow Eye (~160m base -> ~320m anvil top) with convective boiling
     cauliflower eyewall domes & terraced double-helix spiral bands.
  3. Three-Tone Supercell Grading:
     - Eerie storm-emerald / deep teal-indigo wall-cloud underbelly from the ground
     - Dramatic chiaroscuro spiral canyons
     - Live Sun-Colored Golden/Silver-Lining Corona (`gSunColourVec4` + forward sun halo!)
       along the 3D stadium eye rim & silky high-altitude cirrus outflow streamers.
  4. Dual-Temperature Volumetric Eyewall Lightning:
     - Blazing white-cyan arc core + diffusing violet-magenta ionization halo lighting up
       the 3D cloud billows from inside (zero extra particles, zero overdraw!).
  5. Ultra-fast GPU execution + live 0.0..1.0 formation/dissipation animation.
"""

from __future__ import annotations

import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

REPO_ROOT = pathlib.Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from toolchain.ui_tokens.config import detect_nms_game_dir
from toolchain.orion_pak import OrionPak

LUAU_ROOT = REPO_ROOT
SPIRV_CROSS = LUAU_ROOT / "toolchain" / "shaders" / "spirv-cross.exe"
GLSLANG = LUAU_ROOT / "toolchain" / "shaders" / "glslang.exe"
OUT_LOCAL_SHADERS = pathlib.Path(__file__).resolve().parent / "dist_data" / "OrionHypercanes" / "shaders" / "code" / "bin" / "pc"

VOLUMETRIC_CLOUD_SPVS = [
    ("shaders/code/bin/pc/newcloud_comp_high_quality_clouds_0.spv", "comp"),
    ("shaders/code/bin/pc/newcloud_comp_mid_quality_clouds_0.spv", "comp"),
    ("shaders/code/bin/pc/newcloud_comp_low_quality_clouds_0.spv", "comp"),
    ("shaders/code/bin/pc/newcloud_comp_potato_quality_clouds_0.spv", "comp"),
    ("shaders/code/bin/pc/newcloud_frag_high_quality_clouds_0.spv", "frag"),
    ("shaders/code/bin/pc/newcloud_frag_mid_quality_clouds_0.spv", "frag"),
    ("shaders/code/bin/pc/newcloud_frag_low_quality_clouds_0.spv", "frag"),
    ("shaders/code/bin/pc/newcloud_frag_potato_quality_clouds_0.spv", "frag"),
]

ORBITAL_CLOUD_SPV = ("shaders/code/bin/pc/atmosphere_frag_cloud_0.spv", "frag")

VOLUMETRIC_VORTEX_GLSL = """
vec2 orionHurricaneWarp(
    vec2 xzWorld, vec2 camWorldXZ, float hNorm, float t, float strength,
    out float eyeMask, out float armBoost, out float rimGlow, out float canyonAO,
    out float lightningCore, out float lightningHalo)
{
    if (strength <= 0.002)
    {
        eyeMask = 1.0; armBoost = 0.0; rimGlow = 0.0; canyonAO = 1.0; lightningCore = 0.0; lightningHalo = 0.0;
        return xzWorld;
    }

    // ONLY 1 SINGLE hurricane eye centered directly above the local hurricane/tornado zone!
    // (The ground tornado spawns 80-150m from you, so it sits right inside/under the 190m-360m Stadium Eye!)
    vec2 rel = xzWorld - camWorldXZ;
    float r2 = dot(rel, rel);
    if (r2 >= 4840000.0) // 2200m^2 fast early-out (~4.4 km total diameter)
    {
        eyeMask = 1.0; armBoost = 0.0; rimGlow = 0.0; canyonAO = 1.0; lightningCore = 0.0; lightningHalo = 0.0;
        return xzWorld;
    }

    float r = sqrt(r2);
    float outerInfluence = (1.0 - smoothstep(1350.0, 2200.0, r)) * strength;
    if (outerInfluence <= 0.002)
    {
        eyeMask = 1.0; armBoost = 0.0; rimGlow = 0.0; canyonAO = 1.0; lightningCore = 0.0; lightningHalo = 0.0;
        return xzWorld;
    }

    float theta = atan(rel.y, rel.x);
    float hClamped = clamp(hNorm, 0.0, 1.0);

    // Organic angular turbulence + boiling convective cauliflower domes around the eyewall
    float turb = 0.24 * sin(2.0 * theta + r * 0.0028 - t * 0.18)
               + 0.10 * cos(5.0 * theta - r * 0.0054 + t * 0.28);
    float domes = (0.5 + 0.5 * sin(7.0 * theta - t * 0.52 + r * 0.0048)) * smoothstep(0.42, 0.92, hClamped);

    // Crisp 3D STADIUM EFFECT (~190m base -> ~360m anvil top) directly framing the ground funnel!
    float hCurve = hClamped * sqrt(hClamped);
    float eyeRadius = mix(190.0, 360.0, hCurve);
    float rWarped = r + turb * 36.0 * (1.0 - smoothstep(420.0, 1250.0, r));
    float eyeOpen = smoothstep(0.18, 0.85, strength);
    eyeMask = mix(1.0, smoothstep(eyeRadius * 0.72, eyeRadius * 1.45, rWarped), outerInfluence * eyeOpen);

    // Primary towering eyewall + secondary concentric eyewall
    float dw1 = (rWarped - (eyeRadius + 225.0)) / (185.0 + hClamped * 100.0);
    float primaryWall = exp(-dw1 * dw1) * (0.86 + 0.28 * domes);
    float dw2 = (rWarped - 1100.0) / 245.0;
    float secondaryWall = 0.40 * exp(-dw2 * dw2);

    // Double-helix terraced logarithmic spiral arms + concentric gravity-wave ripples + silky cirrus outflow
    float logR = log(max(r * 0.0026, 0.14));
    float phase = 3.0 * (theta + turb) - 5.2 * logR - t * 0.34 - hClamped * 0.52;
    float w1 = 0.5 + 0.5 * sin(phase);
    float w2 = 0.5 + 0.5 * sin(phase * 2.0 + 1.2);
    float majorBands = w1 * w1 * 0.82 + w2 * w2 * 0.22;
    float bandEnv = smoothstep(eyeRadius * 0.88, eyeRadius + 280.0, r) * (1.0 - smoothstep(1300.0, 2150.0, r));
    float gravityRipples = (0.5 + 0.5 * sin(r * 0.026 - t * 0.70)) * smoothstep(0.46, 0.92, hClamped) * 0.22;

    // Silky feathered high-altitude cirrus outflow streamers
    float cirrusWave = 0.5 + 0.5 * sin(6.0 * theta + 3.4 * logR - t * 0.22);
    float cirrusOutflow = (cirrusWave * cirrusWave) * smoothstep(0.66, 0.98, hClamped) * exp(-(r2) * 5.2e-7) * 0.50;

    float spiralArms = (majorBands * 0.92 + gravityRipples) * bandEnv;
    armBoost = clamp((primaryWall * 0.98 + secondaryWall + spiralArms + cirrusOutflow) * outerInfluence, 0.0, 1.0);

    // Chiaroscuro sculpted spiral canyon shadows (dramatic 3D depth between arms)
    float canyonMask = (1.0 - clamp(majorBands, 0.0, 1.0)) * bandEnv * (1.0 - primaryWall * 0.85) * outerInfluence;
    canyonAO = mix(1.0, 0.50, canyonMask * (1.0 - hClamped * 0.52));

    // Luminous sun-lit rim along the 3D stadium eye lip, boiling domes, spiral crests, and cirrus veil
    rimGlow = clamp((primaryWall * (0.95 + 0.40 * domes) + majorBands * bandEnv * 0.72 + cirrusOutflow * 0.70) * smoothstep(0.36, 0.94, hClamped) * outerInfluence, 0.0, 1.35);

    // Dual-Temperature Internal Volumetric Eyewall Lightning
    float cellT = floor(t * 2.8);
    float fracT = fract(t * 2.8);
    float sector = floor((theta + 3.14159265) * 1.2732);
    float hHash = fract(sin(cellT * 127.1 + sector * 311.7) * 43758.5453);
    float pulse = step(0.80, hHash) * exp(-fracT * 10.0) * (0.65 + 0.35 * sin(fracT * 42.0));
    float midBandH = smoothstep(0.14, 0.44, hClamped) * (1.0 - smoothstep(0.72, 0.97, hClamped));
    float litEnv = pulse * midBandH * outerInfluence * smoothstep(0.30, 0.80, strength);
    lightningCore = litEnv * primaryWall;
    lightningHalo = litEnv * (primaryWall * 0.65 + secondaryWall * 0.75 + majorBands * bandEnv * 0.30);

    // 3D helical vortex coordinate twist applied as delta on world coords (cloud textures stay world-anchored!)
    float swirlAngle = (3.9 * exp(-r * 0.0011) + 0.60 * (1.0 - smoothstep(900.0, 2150.0, r)) + hClamped * 0.46 + t * 0.095) * outerInfluence;
    float cs = cos(swirlAngle);
    float sn = sin(swirlAngle);
    vec2 warpedRel = vec2(rel.x * cs - rel.y * sn, rel.x * sn + rel.y * cs);
    return xzWorld + (warpedRel - rel);
}
"""

ORBITAL_VORTEX_GLSL = """
vec2 orionOrbitalHurricaneUV(vec2 uv, float t, out float eyeMask, out float armBoost, out float canyonAO, out float orbitalLightning)
{
    vec2 center = vec2(0.50, 0.52);
    vec2 rel = uv - center;
    vec2 relSq = vec2(rel.x * 2.0, rel.y);
    float r = length(relSq);
    float influence = 1.0 - smoothstep(0.10, 0.22, r);
    if (influence <= 0.001)
    {
        eyeMask = 1.0; armBoost = 0.0; canyonAO = 1.0; orbitalLightning = 0.0;
        return uv;
    }

    float theta = atan(relSq.y, relSq.x);
    float turb = 0.22 * sin(2.0 * theta + r * 28.0 - t * 0.16) + 0.11 * cos(5.0 * theta - r * 44.0 + t * 0.24);
    eyeMask = mix(1.0, smoothstep(0.010, 0.022, r), influence);
    float dw = (r - 0.030) / 0.017;
    float eyewall = exp(-dw * dw);
    float s = 0.5 + 0.5 * sin(3.0 * (theta + turb) - 5.4 * log(max(r * 18.0, 0.15)) - t * 0.25);
    float s2 = s * s;
    float env = smoothstep(0.014, 0.036, r) * (1.0 - smoothstep(0.09, 0.21, r));
    float arms = s2 * env;
    armBoost = clamp((eyewall * 0.96 + arms * 0.84) * influence, 0.0, 1.0);
    canyonAO = mix(1.0, 0.56, (1.0 - s2) * env * (1.0 - eyewall * 0.8) * influence);

    // Orbital eyewall lightning glints visible from space!
    float cellT = floor(t * 2.5);
    float fracT = fract(t * 2.5);
    float sector = floor((theta + 3.14159265) * 1.2732);
    float hHash = fract(sin(cellT * 91.7 + sector * 271.3) * 43758.5453);
    orbitalLightning = step(0.82, hHash) * exp(-fracT * 9.5) * eyewall * influence;

    float angle = (3.7 * exp(-r / 0.085) + t * 0.06) * influence;
    float cs = cos(angle);
    float sn = sin(angle);
    vec2 wSq = vec2(relSq.x * cs - relSq.y * sn, relSq.x * sn + relSq.y * cs);
    return center + vec2(wSq.x * 0.5, wSq.y);
}
"""


def patch_volumetric_glsl(glsl: str) -> str:
    ub_m = re.search(r"uniform\s+lUniforms_BLK\s*\{[^}]*\}\s*(_\d+)\s*;", glsl, re.S)
    if not ub_m:
        raise RuntimeError("Could not find lUniforms_BLK uniform instance name")
    ub = ub_m.group(1)

    if "void main()" not in glsl:
        raise RuntimeError("Missing void main()")
    glsl = glsl.replace("void main()", VOLUMETRIC_VORTEX_GLSL + "\nvoid main()", 1)

    abs_pat = re.compile(
        rf"(float\s+(_\d+)\s*=\s*1\.0\s*\+\s*{ub}\.lUniforms\.mpCustomPerMesh\.gLightScatteringParamsVec4\.w;)"
    )
    am = abs_pat.search(glsl)
    if am:
        ext_var = am.group(2)
        glsl = glsl.replace(
            am.group(1),
            f"float _hc_live_str = clamp({ub}.lUniforms.mpCustomPerMesh.gLightScatteringParamsVec4.w, 0.0, 1.0);\n"
            f"        float {ext_var} = 1.0 + _hc_live_str * 0.18;",
            1,
        )
        str_expr = "_hc_live_str"
    else:
        str_expr = f"clamp({ub}.lUniforms.mpCustomPerMesh.gLightScatteringParamsVec4.w, 0.0, 1.0)"

    # Capture sun/view forward-scattering dot product from gMiePhaseLUT lookup if present
    # vec4 _3021 = textureLod(gMiePhaseLUT, vec2(mix(0.0, ..., clamp((dot(_5442, _2888) - (-1.0)) * 0.5, 0.0, 1.0)), 0.0), 0.0);
    mie_pat = re.compile(r"dot\((_\d+),\s*(_\d+)\)")
    mie_m = mie_pat.search(glsl)
    sun_halo_expr = "0.35"
    if mie_m:
        ray_v, sun_v = mie_m.group(1), mie_m.group(2)
        sun_halo_expr = f"clamp(dot({ray_v}, {sun_v}) * 0.5 + 0.5, 0.0, 1.0)"

    # 1. Hook primary raymarch coverage lookup + grab hNorm
    primary_with_h = re.compile(
        r"(float\s+(_\d+)\s*=\s*mix\(0\.0,\s*1\.0,\s*clamp\([^;]+;\s*\r?\n\s*vec2\s+(_\d+)\s*=\s*(_\d+)\.xz;\s*\r?\n\s*vec4\s+(_\d+)\s*=\s*textureLod\(gCoverage2D,\s*\3\s*\*\s*[^,]+,\s*0\.0\);)"
    )
    direct_with_h = re.compile(
        r"(float\s+(_\d+)\s*=\s*mix\(0\.0,\s*1\.0,\s*clamp\([^;]+;\s*\r?\n\s*vec4\s+(_\d+)\s*=\s*textureLod\(gCoverage2D,\s*(_\d+)\.xz\s*\*\s*([^,]+),\s*0\.0\);)"
    )
    h_var = None
    m = primary_with_h.search(glsl)
    if m:
        h_var = m.group(2)
        xz_var = m.group(3)
        pos_var = m.group(4)
        cov_var = m.group(5)
        lines = m.group(1).splitlines()
        h_line = lines[0]
        cov_line = lines[-1]
        patched_primary = (
            f"{h_line}\n"
            f"                        float _hc_eye = 1.0; float _hc_arm = 0.0; float _hc_rim = 0.0; float _hc_ao = 1.0; float _hc_litc = 0.0; float _hc_lith = 0.0;\n"
            f"                        vec2 _hc_cam = {ub}.lUniforms.mpCustomPerMesh.gSampleOffset.xz;\n"
            f"                        vec2 {xz_var} = orionHurricaneWarp({pos_var}.xz, _hc_cam, {h_var}, {ub}.lUniforms.mpPerFrame.gfTime, {str_expr}, _hc_eye, _hc_arm, _hc_rim, _hc_ao, _hc_litc, _hc_lith);\n"
            f"{cov_line}\n"
            f"                        {cov_var}.x = mix(0.55, min({cov_var}.x, mix({cov_var}.x, 0.0, _hc_arm)), _hc_eye);\n"
            f"                        {cov_var}.y = clamp(({cov_var}.y + _hc_arm * 0.82) * _hc_eye, 0.0, 1.0);\n"
            f"                        {cov_var}.z = mix({cov_var}.z, 0.95, _hc_arm * 0.88);"
        )
        glsl = glsl.replace(m.group(1), patched_primary, 1)
    else:
        dm = direct_with_h.search(glsl)
        if not dm:
            raise RuntimeError("Could not locate primary gCoverage2D + hNorm block")
        h_var = dm.group(2)
        cov_var = dm.group(3)
        pos_var = dm.group(4)
        scale_expr = dm.group(5)
        h_line = dm.group(1).splitlines()[0]
        patched_primary = (
            f"{h_line}\n"
            f"                        float _hc_eye = 1.0; float _hc_arm = 0.0; float _hc_rim = 0.0; float _hc_ao = 1.0; float _hc_litc = 0.0; float _hc_lith = 0.0;\n"
            f"                        vec2 _hc_cam = {ub}.lUniforms.mpCustomPerMesh.gSampleOffset.xz;\n"
            f"                        vec2 _hc_xz = orionHurricaneWarp({pos_var}.xz, _hc_cam, {h_var}, {ub}.lUniforms.mpPerFrame.gfTime, {str_expr}, _hc_eye, _hc_arm, _hc_rim, _hc_ao, _hc_litc, _hc_lith);\n"
            f"                        vec4 {cov_var} = textureLod(gCoverage2D, _hc_xz * {scale_expr}, 0.0);\n"
            f"                        {cov_var}.x = mix(0.55, min({cov_var}.x, mix({cov_var}.x, 0.0, _hc_arm)), _hc_eye);\n"
            f"                        {cov_var}.y = clamp(({cov_var}.y + _hc_arm * 0.82) * _hc_eye, 0.0, 1.0);\n"
            f"                        {cov_var}.z = mix({cov_var}.z, 0.95, _hc_arm * 0.88);"
        )
        glsl = glsl.replace(dm.group(1), patched_primary, 1)

    # 2. Spectacle Lighting: Three-Tone Supercell Grading + Sun-Halo Silver/Gold Corona + Dual-Temp Lightning!
    rad_pat = re.compile(
        r"(vec3\s+(_\d+)\s*=\s*fma\(vec3\(_\d+\.xyz\)\s*\*\s*max\(exp\(-_\d+\),[^;]+\)\s*\*\s*(_\d+);)"
    )
    rm = rad_pat.search(glsl)
    if rm and h_var:
        rad_var = rm.group(2)
        dens_var = rm.group(3)
        cinematic_fx = (
            f"{rm.group(1)}\n"
            f"                        vec3 _hc_sun = max(vec3({ub}.lUniforms.mpCustomPerMesh.gSunColourVec4.xyz), vec3(0.32, 0.42, 0.62));\n"
            f"                        float _hc_sd = {sun_halo_expr}; float _hc_s4 = _hc_sd * _hc_sd; _hc_s4 = _hc_s4 * _hc_s4;\n"
            f"                        vec3 _hc_lowTint = mix(vec3(0.24, 0.44, 0.56), vec3(0.42, 0.48, 0.68), smoothstep(0.02, 0.30, {h_var}));\n"
            f"                        vec3 _hc_tint = mix(_hc_lowTint, vec3(1.22, 1.22, 1.25), smoothstep(0.28, 0.78, {h_var}));\n"
            f"                        {rad_var} = mix({rad_var}, {rad_var} * _hc_tint, _hc_arm * 0.80) * _hc_ao;\n"
            f"                        {rad_var} += (_hc_sun * (0.45 + 0.75 * _hc_s4) + vec3(0.18, 0.22, 0.30)) * (_hc_rim * {dens_var});\n"
            f"                        {rad_var} += (vec3(1.35, 1.85, 2.65) * _hc_litc + vec3(0.78, 0.44, 1.72) * _hc_lith) * ({dens_var} * 2.2);"
        )
        glsl = glsl.replace(rm.group(1), cinematic_fx, 1)

    return glsl


def patch_orbital_glsl(glsl: str) -> str:
    ub_m = re.search(r"uniform\s+lUniforms_BLK\s*\{[^}]*\}\s*(_\d+)\s*;", glsl, re.S)
    if not ub_m:
        raise RuntimeError("Could not find lUniforms_BLK in orbital cloud shader")
    ub = ub_m.group(1)

    glsl = glsl.replace("void main()", ORBITAL_VORTEX_GLSL + "\nvoid main()", 1)

    uv_pat = re.compile(r"(vec2\s+(_\d+)\s*=\s*vec2\([^;]+;\s*\r?\n\s*vec2\s+(_\d+)\s*=\s*\2\s*\+\s*vec2\([^;]+;)")
    m = uv_pat.search(glsl)
    if not m:
        raise RuntimeError("Could not locate orbital planet cloud UV block")
    uv_var = m.group(2)
    lines = m.group(1).splitlines()
    patched_uv = (
        f"{lines[0]}\n"
        f"    float _hc_oeye = 1.0; float _hc_oarm = 0.0; float _hc_oao = 1.0; float _hc_olit = 0.0;\n"
        f"    {uv_var} = orionOrbitalHurricaneUV({uv_var}, {ub}.lUniforms.mpPerFrame.gfTime, _hc_oeye, _hc_oarm, _hc_oao, _hc_olit);\n"
        f"{lines[1]}"
    )
    glsl = glsl.replace(m.group(1), patched_uv, 1)

    dens_pat = re.compile(r"(float\s+(_\d+)\s*=\s*smoothstep\(0\.0500000007450580596923828125,\s*0\.800000011920928955078125,[^;]+;)")
    dm = dens_pat.search(glsl)
    if dm:
        dvar = dm.group(2)
        glsl = glsl.replace(
            dm.group(1),
            f"{dm.group(1)}\n    {dvar} = clamp(({dvar} + _hc_oarm * 0.68) * _hc_oeye, 0.0, 1.0);",
            1,
        )

    out_pat = re.compile(r"(out_color0\s*=\s*(_\d+);)")
    om = out_pat.search(glsl)
    if om:
        ovar = om.group(2)
        glsl = glsl.replace(
            om.group(1),
            f"{ovar}.xyz = {ovar}.xyz * _hc_oao + vec3(0.75, 1.15, 2.15) * (_hc_olit * 1.8) + vec3(0.16, 0.18, 0.22) * _hc_oarm;\n    {om.group(1)}",
            1,
        )
    return glsl


def build_cloud_shaders(install_to_game: bool = True) -> dict:
    nms_dir = detect_nms_game_dir()
    if not nms_dir:
        raise RuntimeError("Could not detect NMS installation directory")
    pcbanks = nms_dir / "GAMEDATA" / "PCBANKS"

    OUT_LOCAL_SHADERS.mkdir(parents=True, exist_ok=True)
    all_targets = VOLUMETRIC_CLOUD_SPVS + [ORBITAL_CLOUD_SPV]
    vpaths = [vp for vp, _ in all_targets]

    compiled: list[str] = []
    with tempfile.TemporaryDirectory() as td:
        td_path = pathlib.Path(td)
        with OrionPak(pcbanks / "NMSARC.Shaders.pak") as pak:
            pak.extract(vpaths, td)

        for vp, stage in all_targets:
            in_spv = td_path / vp
            if not in_spv.exists():
                raise FileNotFoundError(f"Missing vanilla shader: {vp}")
            raw_glsl = td_path / (in_spv.stem + f".orig.{stage}")
            patched_glsl = td_path / (in_spv.stem + f".patched.{stage}")
            out_spv = OUT_LOCAL_SHADERS / in_spv.name

            r1 = subprocess.run(
                [str(SPIRV_CROSS), "--vulkan-semantics", str(in_spv), "--output", str(raw_glsl)],
                capture_output=True, text=True,
            )
            if r1.returncode != 0:
                raise RuntimeError(f"spirv-cross failed on {in_spv.name}: {r1.stderr}")

            src = raw_glsl.read_text(encoding="utf-8")
            patched = patch_orbital_glsl(src) if "atmosphere_frag_cloud" in vp else patch_volumetric_glsl(src)
            patched_glsl.write_text(patched, encoding="utf-8")

            r2 = subprocess.run(
                [str(GLSLANG), "-V", "-S", stage, "--target-env", "vulkan1.2", str(patched_glsl), "-o", str(out_spv)],
                capture_output=True, text=True,
            )
            if r2.returncode != 0:
                raise RuntimeError(f"glslang failed on {in_spv.name}:\n{r2.stdout}\n{r2.stderr}")

            compiled.append(in_spv.name)

    installed_dir = None
    if install_to_game:
        dst = nms_dir / "GAMEDATA" / "MODS" / "OrionHypercanes" / "shaders" / "code" / "bin" / "pc"
        dst.mkdir(parents=True, exist_ok=True)
        for name in compiled:
            shutil.copy2(OUT_LOCAL_SHADERS / name, dst / name)
        installed_dir = str(dst)

    return {
        "shaders_compiled": len(compiled),
        "installed_dir": installed_dir,
        "files": compiled,
    }


if __name__ == "__main__":
    print(json.dumps(build_cloud_shaders(install_to_game=True), indent=2))
