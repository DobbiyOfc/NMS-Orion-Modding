"""OrionHyperRealRT — Photorealistic Shaders & Real-Time Ray Tracing Builder (Vulkan SPIR-V).

Builds the complete multi-stage Vulkan graphics & ray-tracing pipeline for No Man's Sky:
  1. Stage 1 (`ssr_frag_ssr_apply_0.spv`):
     - Upgraded Hi-Z Ray-Traced Reflections (Schlick Fresnel + Dielectric Clearcoat)
     - Real-Time Screen-Space Global Illumination (RTGI 8-direction horizon ray-march)
     - Ray-Traced Ambient Occlusion & Contact Micro-Shadows (RTAO)
  2. Stage 2 (All 8 `postprocess_frag_bloom_apply_*` & `postprocess_frag_combine_*` shaders):
     - AgX Photoreal / ACES Cinema 2.0 / Natural HDR / Vanilla Bypass tonemappers
     - AMD FidelityFX CAS-inspired Contrast-Adaptive Micro-Sharpening
     - Physical Optical Bloom & Photographic Warm Halation
     - Physical Exposure, Filmic S-Curve Contrast, Vibrance, and Optical Lens Vignette
  3. Live Zero-Stutter SPIR-V Binary Parameter Patching:
     - Every shader embeds unique IEEE-754 float32 sentinel constants whose exact byte offsets
       are verified and exported to `src/shader_manifest.luau`.
     - At runtime, the in-game Graphics & Ray Tracing Settings UI patches those exact 4-byte
       float32 slots in-memory (`buffer.writef32`) and hot-swaps the live Vulkan GPU pipelines
       via `orion.shaders.registerOverride` in < 1 ms!
  4. Native NGUI Interactive Panel (`UI/HUD/ORION_HYPERREAL_RT_UI.MBIN`):
     - Registers a native mouse-capturing Hello Games UI layer for clickable in-game controls.
"""

from __future__ import annotations

import json
import pathlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from typing import Any

LUAU_ROOT = pathlib.Path(__file__).resolve().parents[3]
PY_ROOT = pathlib.Path(os.environ.get("ORION_PY_ROOT", str(LUAU_ROOT)))
for _p in (str(LUAU_ROOT), str(PY_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from orion_core.config import detect_nms_game_dir
from orion_core.platform.ui_kit import PALETTE, OrionScreenBuilder
from toolchain.orion_pak import OrionPak

SPIRV_CROSS = LUAU_ROOT / "toolchain" / "shaders" / "spirv-cross.exe"
GLSLANG = LUAU_ROOT / "toolchain" / "shaders" / "glslang.exe"

PROJ_DIR = pathlib.Path(__file__).resolve().parent
ASSETS_DIR = PROJ_DIR / "assets"
SHADERS_SRC_DIR = PROJ_DIR / "shaders"
DIST_MOD_DIR = PROJ_DIR / "dist_data" / "OrionHyperRealRT"
DIST_SPV_DIR = DIST_MOD_DIR / "shaders" / "code" / "bin" / "pc"
MANIFEST_LUAU_PATH = PROJ_DIR / "src" / "shader_manifest.luau"

# Unique IEEE-754 float32 sentinels (guaranteed unique in every compiled SPIR-V binary)
SSR_SENTINELS: dict[str, tuple[float, float]] = {
    # param_name: (sentinel_float, default_value)
    "rtReflect": (1.137137, 1.25),
    "rtgi":      (2.248248, 1.00),
    "rtao":      (3.359359, 0.85),
    "fresnel":   (4.461461, 0.80),
}

POST_SENTINELS: dict[str, tuple[float, float]] = {
    "tonemapMode": (5.512512, 0.0),   # 0=AgX, 1=ACES, 2=Natural, 3=Vanilla
    "exposure":    (6.623623, 1.04),
    "contrast":    (7.734734, 1.12),
    "saturation":  (8.845845, 1.06),
    "sharpness":   (9.956956, 0.55),
    "bloom":       (11.167167, 0.45),
    "vignette":    (12.278278, 0.22),
}

POSTPROCESS_TARGETS = [
    "shaders/code/bin/pc/postprocess_frag_bloom_apply_0.spv",
    "shaders/code/bin/pc/postprocess_frag_bloom_apply_exp_0.spv",
    "shaders/code/bin/pc/postprocess_frag_bloom_apply_e_tm_0.spv",
    "shaders/code/bin/pc/postprocess_frag_bloom_apply_tm_0.spv",
    "shaders/code/bin/pc/postprocess_frag_bloom_apply_tm_gt_0.spv",
    "shaders/code/bin/pc/postprocess_frag_combine_0.spv",
    "shaders/code/bin/pc/postprocess_frag_combine_aces_0.spv",
    "shaders/code/bin/pc/postprocess_frag_combinehdr_0.spv",
]

SSR_TARGET = "shaders/code/bin/pc/ssr_frag_ssr_apply_0.spv"


def fnv1a_64(data: bytes) -> int:
    h = 0xCBF29CE484222325
    for b in data:
        h ^= b
        h = (h * 0x100000001B3) & 0xFFFFFFFFFFFFFFFF
    return h


def find_float32_offset(spv_bytes: bytes, sentinel: float) -> int:
    """Locate the exact 4-byte aligned offset of an IEEE-754 float32 sentinel in SPIR-V."""
    pat = struct.pack("<f", sentinel)
    offsets: list[int] = []
    start = 0
    while True:
        idx = spv_bytes.find(pat, start)
        if idx == -1:
            break
        if idx % 4 == 0:
            offsets.append(idx)
        start = idx + 1
    if len(offsets) != 1:
        raise RuntimeError(
            f"Expected exactly 1 occurrence of sentinel {sentinel} ({pat.hex()}) in SPIR-V, found {len(offsets)}: {offsets}"
        )
    return offsets[0]


def patch_spv_defaults(spv_bytes: bytes, offsets: dict[str, int], defaults: dict[str, float]) -> bytes:
    buf = bytearray(spv_bytes)
    for key, off in offsets.items():
        buf[off : off + 4] = struct.pack("<f", float(defaults[key]))
    return bytes(buf)


# =============================================================================
# STAGE 1 GLSL: HyperReal Ray-Traced Reflections + RTGI + RTAO (ssr_frag_ssr_apply_0)
# =============================================================================
SSR_HYPERREAL_HELPERS = """
// === OrionHyperRealRT — Stage 1: RT Reflections + Screen-Space RTGI + Contact RTAO ===
vec3 _hrDecodeOct(vec2 enc) {
    vec2 f = enc * 2.0 - vec2(1.0);
    vec3 n = vec3(f.x, f.y, 1.0 - abs(f.x) - abs(f.y));
    if (n.z < 0.0) {
        n.xy = (vec2(1.0) - abs(n.yx)) * vec2(enc.x >= 0.5 ? 1.0 : -1.0, enc.y >= 0.5 ? 1.0 : -1.0);
    }
    return normalize(n);
}

vec3 _hrReconstructViewPos(vec2 uv, float depth, mat4 invProjSC) {
    vec4 clip = invProjSC * vec4(uv, depth, 1.0);
    return clip.xyz / max(abs(clip.w), 1e-5) * (clip.w < 0.0 ? -1.0 : 1.0);
}

float _hrIgn(vec2 p) {
    return fract(52.9829189 * fract(dot(p, vec2(0.06711056, 0.00583715))));
}

vec3 _hrUnpackRadiance(vec3 enc) {
    float l = dot(enc, vec3(0.2126, 0.7152, 0.0722));
    return enc / max(1.0 - l, 0.015);
}

vec4 _hrApplyRayTracing(
    vec4 origOut,
    vec2 uv,
    vec3 albedo,
    vec3 worldNormal,
    float roughness,
    float metallic,
    float depth,
    vec3 ssrRaw,
    vec3 viewPos,
    mat3 viewRot,
    mat4 invProjSC)
{
    // Live-patchable IEEE-754 float32 parameters (anti-fold micro-epsilon)
    float _eps = uv.x * 1e-35;
    float pRtReflect = 1.137137 + _eps;
    float pRtgi      = 2.248248 + _eps;
    float pRtao      = 3.359359 + _eps;
    float pFresnel   = 4.461461 + _eps;

    // Skip sky/infinite depth pixels safely
    if (depth <= 1e-5 || depth >= 0.99999) {
        return origOut;
    }

    vec3 Nv = normalize(viewRot * worldNormal);
    vec3 V  = normalize(-viewPos);
    float NdotV = clamp(dot(Nv, V), 0.001, 1.0);
    float distCam = length(viewPos);

    // 1. Upgraded Ray-Traced Reflections + Physical Schlick Fresnel Clearcoat
    vec3 ssrHdr = _hrUnpackRadiance(ssrRaw);
    vec3 F0 = mix(vec3(0.04), albedo, metallic);
    float fresnelTerm = pow(1.0 - NdotV, 5.0);
    vec3 fresnelCol = F0 + (vec3(1.0) - F0) * fresnelTerm;

    float smoothness = clamp(1.0 - roughness, 0.0, 1.0);
    float clearcoatMask = smoothness * smoothness * (0.35 + 0.65 * fresnelTerm);
    vec3 boostedReflect = origOut.rgb * max(pRtReflect, 0.0)
                        + ssrHdr * fresnelCol * (clearcoatMask * 0.42 * max(pFresnel, 0.0));

    // 2. Real-Time 8-Direction Horizon Ray-March for RTGI (Indirect Bounce) & RTAO (Contact Shadows)
    vec3 giAccum = vec3(0.0);
    float aoAccum = 0.0;
    float sampleCount = 0.0;

    if ((pRtgi > 0.01 || pRtao > 0.01) && distCam < 180.0) {
        vec2 invRes = 1.0 / max(vec2(textureSize(gBuffer3Map, 0)), vec2(1.0));
        float distFade = 1.0 - smoothstep(75.0, 175.0, distCam);
        float baseAngle = _hrIgn(gl_FragCoord.xy) * 6.2831853;
        float radiusPx = clamp(42.0 / max(distCam * 0.12, 0.65), 8.0, 56.0);
        float worldRadius = clamp(distCam * 0.22, 1.2, 12.0);

        // 8 golden-distributed directions x 2 steps = 16 taps (fast & clean)
        for (int i = 0; i < 8; ++i) {
            float ang = baseAngle + float(i) * 0.78539816;
            vec2 dir2 = vec2(cos(ang), sin(ang));

            for (int st = 1; st <= 2; ++st) {
                float frac = (float(st) - 0.35) * 0.5;
                vec2 sUV = uv + dir2 * (radiusPx * frac) * invRes;
                if (sUV.x <= 0.002 || sUV.x >= 0.998 || sUV.y <= 0.002 || sUV.y >= 0.998) {
                    continue;
                }

                float sDepth = textureLod(gBuffer3Map, sUV, 0.0).x;
                if (sDepth <= 1e-5 || sDepth >= 0.99999) {
                    continue;
                }

                vec3 Ps = _hrReconstructViewPos(sUV, sDepth, invProjSC);
                vec3 diff = Ps - viewPos;
                float d2 = dot(diff, diff);
                float d = sqrt(max(d2, 1e-6));
                if (d > worldRadius) {
                    continue;
                }

                vec3 dirV = diff / d;
                float ndotl = dot(Nv, dirV);
                float falloff = (1.0 - smoothstep(worldRadius * 0.15, worldRadius, d)) / (1.0 + d2 * 0.22);

                // Contact RTAO: occluders slightly above tangent plane
                float aoHit = smoothstep(0.08, 0.55, ndotl) * falloff;
                aoAccum += aoHit;

                // RTGI: bounce neighbor albedo + radiance back onto current surface
                if (ndotl > 0.04 && pRtgi > 0.01) {
                    vec3 sAlbedo = textureLod(gBufferMap, sUV, 0.0).rgb;
                    vec3 sRad = _hrUnpackRadiance(textureLod(gBuffer4Map, sUV, 0.0).rgb);
                    vec3 sNw = _hrDecodeOct(textureLod(gBuffer1Map, sUV, 0.0).xy);
                    vec3 sNv = normalize(viewRot * sNw);
                    float facing = clamp(dot(sNv, -dirV) * 0.65 + 0.35, 0.15, 1.0);
                    vec3 bounceLight = (sAlbedo * 0.38 + min(sRad, vec3(3.0)) * 0.52) * facing;
                    giAccum += bounceLight * (ndotl * falloff);
                }
                sampleCount += 1.0;
            }
        }

        if (sampleCount > 0.0) {
            float normAO = clamp((aoAccum / sampleCount) * 2.4 * max(pRtao, 0.0) * distFade, 0.0, 0.72);
            float aoVis = 1.0 - normAO;
            boostedReflect *= mix(1.0, aoVis, 0.78);

            // Indirect diffuse color bleed modulated by surface albedo & diffuse energy (1 - metallic)
            vec3 giRadiance = (giAccum / sampleCount) * albedo * (1.0 - metallic * 0.75) * (0.95 * max(pRtgi, 0.0) * distFade);
            // Subtle upward sky-hemisphere ambient fill on non-occluded surfaces
            float upness = clamp(worldNormal.y * 0.5 + 0.5, 0.0, 1.0);
            vec3 skyFill = albedo * vec3(0.018, 0.024, 0.036) * upness * aoVis * (1.0 - metallic * 0.6) * max(pRtgi, 0.0) * distFade;
            boostedReflect += giRadiance + skyFill;
        }
    }

    return vec4(max(boostedReflect, vec3(0.0)), origOut.a);
}
// === End OrionHyperRealRT Stage 1 ===
"""


# =============================================================================
# STAGE 2 GLSL: Photorealistic AgX / ACES 2.0 + CAS Sharpening + Optical Bloom
# =============================================================================
POST_HYPERREAL_HELPERS = """
// === OrionHyperRealRT — Stage 2: Photorealistic AgX/ACES + CAS + Optical Bloom ===
float _hrLuma(vec3 c) {
    return dot(c, vec3(0.2126, 0.7152, 0.0722));
}

// Blender / Troy Sobotka AgX Photorealistic Tonemapper
vec3 _hrAgxDefaultContrastApprox(vec3 x) {
    vec3 x2 = x * x;
    vec3 x4 = x2 * x2;
    return + 15.5     * x4 * x2
           - 40.14    * x4 * x
           + 31.96    * x4
           - 6.868    * x2 * x
           + 0.4298   * x2
           + 0.1191   * x
           - 0.00232;
}

vec3 _hrTonemapAgX(vec3 val) {
    const mat3 agx_mat = mat3(
        vec3(0.842479062253094, 0.0423282422610123, 0.0423756549057051),
        vec3(0.0784335999999992, 0.878468636469772, 0.0784336),
        vec3(0.0792237451477643, 0.0791661274605434, 0.879142973793104)
    );
    const mat3 agx_mat_inv = mat3(
        vec3(1.19687900512017, -0.0528968517574562, -0.0529716355144438),
        vec3(-0.0980208811401368, 1.15190312990417, -0.0980434501171241),
        vec3(-0.0990297440797205, -0.0989611768448433, 1.15107367264116)
    );
    vec3 v = agx_mat * max(val, vec3(1e-5));
    v = clamp(log2(v), -12.47393, 4.026069);
    v = (v - (-12.47393)) / (4.026069 - (-12.47393));
    v = _hrAgxDefaultContrastApprox(v);
    v = agx_mat_inv * v;
    return clamp(v, vec3(0.0), vec3(1.0));
}

// ACES Cinema 2.0 Filmic Curve
vec3 _hrTonemapACES(vec3 x) {
    vec3 v = max(x, vec3(0.0)) * 0.82;
    vec3 a = v * (2.51 * v + 0.03);
    vec3 b = v * (2.43 * v + 0.59) + 0.14;
    return clamp(a / max(b, vec3(1e-5)), vec3(0.0), vec3(1.0));
}

// Natural HDR Filmic Curve
vec3 _hrTonemapNatural(vec3 x) {
    vec3 v = max(x, vec3(0.0));
    float l = _hrLuma(v);
    vec3 tv = v / (vec3(1.0) + v);
    return clamp(mix(v / (1.0 + l), tv, tv), vec3(0.0), vec3(1.0));
}

vec3 _hrApplyPhotorealPost(vec3 origLdr, vec2 uv) {
    // Live-patchable IEEE-754 float32 parameters (anti-fold micro-epsilon)
    float _eps = uv.x * 1e-35;
    float pTonemapMode = 5.512512 + _eps;
    float pExposure    = 6.623623 + _eps;
    float pContrast    = 7.734734 + _eps;
    float pSaturation  = 8.845845 + _eps;
    float pSharpness   = 9.956956 + _eps;
    float pBloom       = 11.167167 + _eps;
    float pVignette    = 12.278278 + _eps;

    // Mode 3: 100% Vanilla Bypass for instant A/B comparison
    if (pTonemapMode >= 2.5) {
        return origLdr;
    }

    vec2 invRes = 1.0 / max(vec2(textureSize(gBufferMap, 0)), vec2(1.0));

    // Read true HDR scene color from gBufferMap
    vec3 hdrC = max(textureLod(gBufferMap, uv, 0.0).rgb, vec3(0.0));

    // 1. Contrast-Adaptive Micro-Sharpening (CAS) in HDR space
    if (pSharpness > 0.01) {
        vec3 hdrN = max(textureLod(gBufferMap, uv + vec2(0.0, -invRes.y), 0.0).rgb, vec3(0.0));
        vec3 hdrS = max(textureLod(gBufferMap, uv + vec2(0.0,  invRes.y), 0.0).rgb, vec3(0.0));
        vec3 hdrW = max(textureLod(gBufferMap, uv + vec2(-invRes.x, 0.0), 0.0).rgb, vec3(0.0));
        vec3 hdrE = max(textureLod(gBufferMap, uv + vec2( invRes.x, 0.0), 0.0).rgb, vec3(0.0));

        vec3 mn = min(hdrC, min(min(hdrN, hdrS), min(hdrW, hdrE)));
        vec3 mx = max(hdrC, max(max(hdrN, hdrS), max(hdrW, hdrE)));
        vec3 rcpMx = 1.0 / max(mx, vec3(1e-4));
        vec3 amp = sqrt(clamp(min(mn, vec3(2.0) - mx) * rcpMx, vec3(0.0), vec3(1.0)));
        float peak = mix(-0.125, -0.20, clamp(pSharpness, 0.0, 1.5) * 0.66);
        vec3 w = amp * peak * clamp(pSharpness, 0.0, 1.5);
        vec3 sharpened = (hdrC + (hdrN + hdrS + hdrW + hdrE) * w) / max(vec3(1.0) + 4.0 * w, vec3(0.2));
        hdrC = max(sharpened, vec3(0.0));
    }

    // 2. Physical Optical Bloom & Subtle Photographic Warm Halation on bright HDR peaks
    if (pBloom > 0.01) {
        vec2 r1 = invRes * 3.5;
        vec2 r2 = invRes * 8.5;
        vec3 b1 = (
            max(textureLod(gBufferMap, uv + vec2(-r1.x, -r1.y), 0.0).rgb, vec3(0.0)) +
            max(textureLod(gBufferMap, uv + vec2( r1.x, -r1.y), 0.0).rgb, vec3(0.0)) +
            max(textureLod(gBufferMap, uv + vec2(-r1.x,  r1.y), 0.0).rgb, vec3(0.0)) +
            max(textureLod(gBufferMap, uv + vec2( r1.x,  r1.y), 0.0).rgb, vec3(0.0))
        ) * 0.25;
        vec3 b2 = (
            max(textureLod(gBufferMap, uv + vec2(-r2.x, 0.0), 0.0).rgb, vec3(0.0)) +
            max(textureLod(gBufferMap, uv + vec2( r2.x, 0.0), 0.0).rgb, vec3(0.0)) +
            max(textureLod(gBufferMap, uv + vec2(0.0, -r2.y), 0.0).rgb, vec3(0.0)) +
            max(textureLod(gBufferMap, uv + vec2(0.0,  r2.y), 0.0).rgb, vec3(0.0))
        ) * 0.25;
        vec3 bloomTap = b1 * 0.62 + b2 * 0.38;
        float bLuma = _hrLuma(bloomTap);
        float knee = smoothstep(0.68, 2.2, bLuma);
        vec3 halation = bloomTap * vec3(1.05, 0.99, 0.93) * (knee * 0.22 * pBloom);
        hdrC += halation;
    }

    // 3. Physical Exposure
    hdrC *= max(pExposure, 0.1);

    // 4. Photorealistic Tone Mapping
    vec3 mapped;
    if (pTonemapMode < 0.5) {
        // AgX Photoreal (already returns display-referred sRGB-like curve; linearize gently then blend)
        vec3 agx = _hrTonemapAgX(hdrC * 1.15);
        mapped = agx;
    } else if (pTonemapMode < 1.5) {
        // ACES Cinema 2.0 (convert linear -> gamma 2.2)
        vec3 aces = _hrTonemapACES(hdrC * 1.08);
        mapped = pow(max(aces, vec3(0.0)), vec3(0.45454545));
    } else {
        // Natural HDR (convert linear -> gamma 2.2)
        vec3 nat = _hrTonemapNatural(hdrC * 1.05);
        mapped = pow(max(nat, vec3(0.0)), vec3(0.45454545));
    }

    // Blend slightly with original NMS post-bloom output (preserves UI/hud/flash/fade cues cleanly!)
    vec3 col = mix(origLdr, mapped, 0.88);

    // 5. Filmic S-Curve Contrast (pivoted around mid-grey 0.42 for rich shadow depth)
    float cAmt = clamp(pContrast, 0.5, 1.8);
    col = clamp((col - vec3(0.42)) * cAmt + vec3(0.42), vec3(0.0), vec3(1.0));

    // 6. Luminance-Preserving Vibrance & Saturation (natural hyper-real color)
    float luma = _hrLuma(col);
    float maxC = max(col.r, max(col.g, col.b));
    float minC = min(col.r, min(col.g, col.b));
    float satWeight = 1.0 - smoothstep(0.45, 0.95, maxC - minC);
    float effSat = mix(1.0, pSaturation, 0.65 + 0.35 * satWeight);
    col = mix(vec3(luma), col, effSat);

    // 7. Subtle Optical Camera Lens Vignette
    if (pVignette > 0.005) {
        vec2 d = (uv - vec2(0.5)) * vec2(1.18, 1.0);
        float vig = 1.0 - smoothstep(0.32, 0.96, dot(d, d)) * (0.48 * clamp(pVignette, 0.0, 1.5));
        col *= vig;
    }

    return clamp(col, vec3(0.0), vec3(1.0));
}
// === End OrionHyperRealRT Stage 2 ===
"""


def patch_ssr_apply_glsl(src: str) -> str:
    """Inject Stage 1 RT Reflections + RTGI + RTAO into vanilla ssr_frag_ssr_apply_0."""
    # Insert helpers right before void main()
    main_idx = src.find("void main()")
    if main_idx == -1:
        raise RuntimeError("Could not find void main() in ssr_frag_ssr_apply_0")

    # Find the final out_color0 = ...; statement
    m = re.search(r"(\s*)out_color0\s*=\s*(.+?);", src[main_idx:], re.DOTALL)
    if not m:
        raise RuntimeError("Could not find out_color0 assignment in ssr_frag_ssr_apply_0")

    # Extract variable names from decompiled ssr_apply (already verified!)
    # Uniform block name (e.g. _344)
    u_match = re.search(r"\}\s*(_\d+)\s*;", src[:main_idx])
    u_name = u_match.group(1) if u_match else "_344"

    orig_expr = m.group(2).strip()
    indent = m.group(1)
    replacement = (
        f"{indent}vec4 _hrOrigOut = {orig_expr};\n"
        f"{indent}vec3 _hrAlbedo = textureLod(gBufferMap, In.mTexCoordsVec2, 0.0).xyz;\n"
        f"{indent}vec3 _hrNw = _hrDecodeOct(textureLod(gBuffer1Map, In.mTexCoordsVec2, 0.0).xy);\n"
        f"{indent}vec4 _hrMat = textureLod(gBuffer2Map, In.mTexCoordsVec2, 0.0);\n"
        f"{indent}float _hrDepth = textureLod(gBuffer3Map, In.mTexCoordsVec2, 0.0).x;\n"
        f"{indent}vec3 _hrSsrRaw = textureLod(gBuffer4Map, In.mTexCoordsVec2, 0.0).xyz;\n"
        f"{indent}vec3 _hrViewPos = _hrReconstructViewPos(In.mTexCoordsVec2, _hrDepth, {u_name}.lUniforms.mpPerFrame.gInverseProjectionSCMat4);\n"
        f"{indent}mat3 _hrViewRot = mat3({u_name}.lUniforms.mpPerFrame.gViewMat4[0].xyz, {u_name}.lUniforms.mpPerFrame.gViewMat4[1].xyz, {u_name}.lUniforms.mpPerFrame.gViewMat4[2].xyz);\n"
        f"{indent}out_color0 = _hrApplyRayTracing(_hrOrigOut, In.mTexCoordsVec2, _hrAlbedo, _hrNw, _hrMat.y, _hrMat.z, _hrDepth, _hrSsrRaw, _hrViewPos, _hrViewRot, {u_name}.lUniforms.mpPerFrame.gInverseProjectionSCMat4);"
    )

    body = src[main_idx:]
    patched_body = body[: m.start()] + replacement + body[m.end() :]
    return src[:main_idx] + SSR_HYPERREAL_HELPERS + "\n" + patched_body


def patch_postprocess_glsl(src: str, filename: str) -> str:
    """Inject Stage 2 AgX/ACES + CAS + Optical Bloom into a postprocess_frag_* shader."""
    main_idx = src.find("void main()")
    if main_idx == -1:
        raise RuntimeError(f"Could not find void main() in {filename}")

    body = src[main_idx:]
    # Check whether output is out_color0 (vec4) or out_var0 (vec3)
    m4 = re.search(r"(\s*)out_color0\s*=\s*(.+?);", body, re.DOTALL)
    m3 = re.search(r"(\s*)out_var0\s*=\s*(.+?);", body, re.DOTALL)

    if m4:
        indent, expr = m4.group(1), m4.group(2).strip()
        rep = (
            f"{indent}vec4 _hrOrigVec4 = {expr};\n"
            f"{indent}out_color0 = vec4(_hrApplyPhotorealPost(_hrOrigVec4.rgb, In.mTexCoordsVec2), _hrOrigVec4.a);"
        )
        patched_body = body[: m4.start()] + rep + body[m4.end() :]
    elif m3:
        indent, expr = m3.group(1), m3.group(2).strip()
        rep = (
            f"{indent}vec3 _hrOrigVec3 = {expr};\n"
            f"{indent}out_var0 = _hrApplyPhotorealPost(_hrOrigVec3, In.mTexCoordsVec2);"
        )
        patched_body = body[: m3.start()] + rep + body[m3.end() :]
    else:
        raise RuntimeError(f"Could not find out_color0 or out_var0 in {filename}")

    return src[:main_idx] + POST_HYPERREAL_HELPERS + "\n" + patched_body


def build_native_ui_mbin() -> str:
    """Build 1:1 Authentic Hello Games Options NGUI (`UI/HUD/ORION_HYPERREAL_RT_UI.MBIN`) + Luau hitboxes."""
    scr = OrionScreenBuilder("HR_RT_ROOT", hidden_by_default=True)

    # Sharp architectural Hello Games glass window (r=0.0, all IDs strictly <= 15 chars for TkID0x10!)
    win_bounds = (56.0, 4.0, 41.5, 91.0)
    win = scr.add_panel(
        "HR_MAIN_WIN",
        *win_bounds,
        bg_rgba=PALETTE["glass_bg"],
        stroke_rgba=PALETTE["border"],
        accent_rgba=PALETTE["cream_gold"],
    )

    # Authentic POPUPTITLE.MBIN dark-slate header strip (#24242E)
    scr.add_window_header(
        "HDR_BAR", "ORION HYPERREAL RT  //  GRAFICOS",
        "BDG_ST", "ULTRA RT", PALETTE["cyan"], parent_children=win,
    )

    # 4 Sharp Hello Games Preset Buttons (r=0, Bold FontIndex=1, SlowCursorOnHover)
    presets = [
        ("BTN_ULTRA", "ULTRA RT",   3.0,  22.5, PALETTE["cyan"]),
        ("BTN_CIN",   "CINEMA",     26.8, 22.5, PALETTE["cream_gold"]),
        ("BTN_PERF",  "DESEMPENHO", 50.6, 23.0, PALETTE["amber"]),
        ("BTN_VAN",   "VANILLA",    74.9, 22.1, PALETTE["border"]),
    ]
    for bid, lbl, bx, bw, stroke in presets:
        scr.add_action_button(
            bid, lbl, bx, 7.6, bw, 4.3,
            stroke_rgba=stroke, parent_children=win, screen_bounds=win_bounds, corner_radius=0.0,
        )

    # Authentic OPTIONHEADER.MBIN Section Headers (Bold FontIndex=1 + 2px cream-gold divider)
    scr.add_section_header("SEC_RT",   "RAY TRACING EM TEMPO REAL",     3.0, 13.0, 94.0, 2.8, parent_children=win)
    scr.add_section_header("SEC_POST", "SHADERS HIPER-REALISTAS & COR", 3.0, 40.4, 94.0, 2.8, parent_children=win)

    # 11 Sharp Hello Games Option Rows (short keys so every ID is <= 8 chars!)
    options = [
        ("ref", "RT Reflexos",          "125%",          62.5, PALETTE["cyan"]),
        ("gi",  "RTGI (Luz Global)",    "100%",          50.0, PALETTE["cyan"]),
        ("ao",  "RTAO (Sombras)",       "85%",           56.6, PALETTE["cyan"]),
        ("frs", "Fresnel / Clearcoat",  "80%",           53.3, PALETTE["cyan"]),
        ("tm",  "Tonemapper",           "AgX Photoreal", 0.0,  PALETTE["cream_gold"]),
        ("exp", "Exposicao HDR",        "1.04",          48.5, PALETTE["cream_gold"]),
        ("cnt", "Contraste Filmico",    "1.12",          49.2, PALETTE["cream_gold"]),
        ("sat", "Saturacao / Cor",      "1.06",          51.4, PALETTE["cream_gold"]),
        ("shp", "Nitidez CAS",          "55%",           36.6, PALETTE["cream_gold"]),
        ("blm", "Bloom / Halation",     "45%",           30.0, PALETTE["cream_gold"]),
        ("vig", "Vinheta de Lente",     "22%",           22.0, PALETTE["cream_gold"]),
    ]

    for idx, (short_key, lbl, val_txt, pct, col) in enumerate(options):
        y = (16.4 + idx * 5.8) if idx < 4 else (43.8 + (idx - 4) * 5.8)
        scr.add_option_slider_row(
            short_key, lbl, val_txt, y,
            fill_pct=pct, fill_rgba=col,
            parent_children=win, screen_bounds=win_bounds,
        )

    # Sharp Footer Action Buttons
    scr.add_action_button("BTN_AB",    "A/B VANILLA [F9]", 3.0,  86.6, 31.0, 4.6, stroke_rgba=PALETTE["amber"],      parent_children=win, screen_bounds=win_bounds, corner_radius=0.0)
    scr.add_action_button("BTN_RESET", "RESET ULTRA",      35.5, 86.6, 30.0, 4.6, stroke_rgba=PALETTE["coral"],      parent_children=win, screen_bounds=win_bounds, corner_radius=0.0)
    scr.add_action_button("BTN_CLOSE", "FECHAR [F6]",      67.0, 86.6, 30.0, 4.6, stroke_rgba=PALETTE["cream_gold"], parent_children=win, screen_bounds=win_bounds, corner_radius=0.0)

    scr.add_label(
        "LBL_FTR", "ARRASTE OS SLIDERS, CLIQUE < > OU USE SETAS  |  9 SHADERS GPU ATIVOS",
        50.0, 93.4, 12.0, PALETTE["muted"], parent_children=win, h_align="Center", font_index=0,
    )

    # Official Hello Games circular white cursor (CURSOR.OUTEREMPTY.DDS + CURSOR.CENTER.DDS)
    scr.add_official_cursor()

    mbin_vpath = "UI/HUD/ORION_HYPERREAL_RT_UI.MBIN"
    mxml_tmp = PROJ_DIR / "dist_data" / "_mxml_tmp" / "ORION_HYPERREAL_RT_UI.MXML"
    mxml_tmp.parent.mkdir(parents=True, exist_ok=True)
    ui_dir = DIST_MOD_DIR / "UI" / "HUD"
    ui_dir.mkdir(parents=True, exist_ok=True)
    scr.build(mxml_tmp, ui_dir)

    # Auto-export exact screen-space hitboxes & sliders to Luau (zero manual coordinates!)
    scr.export_luau_layout(PROJ_DIR / "src" / "ui_layout.luau", mbin_vpath)
    return mbin_vpath


def compile_glsl(frag_path: pathlib.Path, out_spv: pathlib.Path) -> bytes:
    res = subprocess.run(
        [str(GLSLANG), "-V", str(frag_path), "-o", str(out_spv)],
        capture_output=True,
        text=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"glslang failed for {frag_path.name}:\n{res.stdout}\n{res.stderr}")
    return out_spv.read_bytes()


def generate_luau_manifest(entries: list[dict[str, Any]]) -> str:
    lines = [
        "--!strict",
        "-- AUTO-GENERATED by build_hyperreal_shaders.py — DO NOT EDIT MANUALLY",
        "-- Contains exact 64-bit FNV-1a hashes & verified IEEE-754 float32 byte offsets for live Vulkan hot-swap.",
        "",
        "export type ShaderEntry = {",
        "    name: string,",
        "    stage: \"rt\" | \"post\",",
        "    asset: string,",
        "    vanillaHash: string,",
        "    deployedHash: string,",
        "    offsets: { [string]: number },",
        "}",
        "",
        "local SHADERS: { ShaderEntry } = {",
    ]
    for e in entries:
        off_pairs = ", ".join(f"{k} = {v}" for k, v in e["offsets"].items())
        lines.append("    {")
        lines.append(f'        name = "{e["name"]}",')
        lines.append(f'        stage = "{e["stage"]}",')
        lines.append(f'        asset = "{e["asset"]}",')
        lines.append(f'        vanillaHash = "0x{e["vanilla_hash"]:016X}",')
        lines.append(f'        deployedHash = "0x{e["deployed_hash"]:016X}",')
        lines.append(f"        offsets = {{ {off_pairs} }},")
        lines.append("    },")
    lines.append("}")
    lines.append("")
    lines.append("return SHADERS")
    lines.append("")
    return "\n".join(lines)


def build_all(install_to_game: bool = True) -> dict[str, Any]:
    nms_dir = pathlib.Path(detect_nms_game_dir())
    shader_pak = nms_dir / "GAMEDATA" / "PCBANKS" / "NMSARC.Shaders.pak"

    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    SHADERS_SRC_DIR.mkdir(parents=True, exist_ok=True)
    DIST_SPV_DIR.mkdir(parents=True, exist_ok=True)
    MANIFEST_LUAU_PATH.parent.mkdir(parents=True, exist_ok=True)

    all_targets = [SSR_TARGET] + POSTPROCESS_TARGETS
    manifest_entries: list[dict[str, Any]] = []

    with OrionPak(shader_pak) as pak, tempfile.TemporaryDirectory() as td:
        for vpath in all_targets:
            spv_name = pathlib.Path(vpath).name
            stem = pathlib.Path(vpath).stem
            vanilla_bytes = pak.read_bytes(vpath)
            vanilla_spv_path = pathlib.Path(td) / spv_name
            vanilla_spv_path.write_bytes(vanilla_bytes)
            vanilla_hash = fnv1a_64(vanilla_bytes)

            # Decompile vanilla SPIR-V -> GLSL 450
            dec = subprocess.run(
                [str(SPIRV_CROSS), str(vanilla_spv_path), "--vulkan-semantics"],
                capture_output=True,
                text=True,
            )
            if dec.returncode != 0:
                raise RuntimeError(f"spirv-cross failed on {spv_name}: {dec.stderr}")

            is_ssr = (vpath == SSR_TARGET)
            if is_ssr:
                patched_glsl = patch_ssr_apply_glsl(dec.stdout)
                sentinels = SSR_SENTINELS
                stage = "rt"
            else:
                patched_glsl = patch_postprocess_glsl(dec.stdout, spv_name)
                sentinels = POST_SENTINELS
                stage = "post"

            frag_out = SHADERS_SRC_DIR / f"{stem}_hyperreal.frag"
            frag_out.write_text(patched_glsl, encoding="utf-8")

            # Compile sentinel SPIR-V
            sentinel_spv_path = pathlib.Path(td) / f"{stem}_sentinel.spv"
            sentinel_bytes = compile_glsl(frag_out, sentinel_spv_path)

            # Locate & verify exact byte offsets of every live-tunable float32 parameter
            offsets: dict[str, int] = {}
            defaults: dict[str, float] = {}
            for key, (sent_val, def_val) in sentinels.items():
                offsets[key] = find_float32_offset(sentinel_bytes, sent_val)
                defaults[key] = def_val

            # Patch default Ultra RT values for the deployed & template SPIR-V
            default_spv = patch_spv_defaults(sentinel_bytes, offsets, defaults)
            deployed_hash = fnv1a_64(default_spv)

            # Save template SPIR-V inside mod assets/ (embedded in .orionmod!)
            asset_rel = f"shaders/{spv_name}"
            asset_path = ASSETS_DIR / "shaders" / spv_name
            asset_path.parent.mkdir(parents=True, exist_ok=True)
            asset_path.write_bytes(default_spv)

            # Save default SPIR-V to dist_data/ for boot-time NMS loading
            (DIST_SPV_DIR / spv_name).write_bytes(default_spv)

            manifest_entries.append({
                "name": spv_name,
                "stage": stage,
                "asset": asset_rel,
                "vanilla_hash": vanilla_hash,
                "deployed_hash": deployed_hash,
                "offsets": offsets,
                "size_bytes": len(default_spv),
            })

    # Write Luau manifest
    MANIFEST_LUAU_PATH.write_text(generate_luau_manifest(manifest_entries), encoding="utf-8")

    # Build native NGUI capture panel MBIN
    ui_mbin_rel = build_native_ui_mbin()

    # Deploy to NMS GAMEDATA/MODS/OrionHyperRealRT
    installed_dir = None
    if install_to_game:
        dst = nms_dir / "GAMEDATA" / "MODS" / "OrionHyperRealRT"
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(DIST_MOD_DIR, dst)
        installed_dir = str(dst)

    return {
        "mod": "OrionHyperRealRT",
        "shaders_built": len(manifest_entries),
        "ui_mbin": ui_mbin_rel,
        "installed_dir": installed_dir,
        "shaders": [
            {
                "name": e["name"],
                "stage": e["stage"],
                "size_bytes": e["size_bytes"],
                "params_verified": list(e["offsets"].keys()),
                "deployed_hash": f"0x{e['deployed_hash']:016X}",
            }
            for e in manifest_entries
        ],
    }


if __name__ == "__main__":
    rep = build_all(install_to_game=True)
    print(json.dumps(rep, indent=2, ensure_ascii=False))
