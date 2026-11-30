#version 450

layout(set = 1, binding = 0) uniform sampler2D gBufferMap;
layout(set = 1, binding = 1) uniform sampler2D gBuffer1Map;

layout(location = 0) in VertexBlock
{
    noperspective vec2 mTexCoordsVec2;
} In;

layout(location = 0) out vec4 out_color0;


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

void main()
{
    vec4 _124 = texture(gBufferMap, In.mTexCoordsVec2);
    vec4 _131 = texture(gBuffer1Map, In.mTexCoordsVec2);
    vec3 _135 = _124.xyz + _131.xyz;
    float _531 = _135.x;
    float _549 = (_531 < 0.0) ? (-1.0) : 1.0;
    float _552 = _531 * _549;
    float _639;
    if (_552 < 1.0)
    {
        _639 = pow(max(_552, 0.0), 0.4545454680919647216796875);
    }
    else
    {
        float _640;
        if (_552 > 0.0)
        {
            _640 = pow(max(_552, 0.0), 0.4166666567325592041015625);
        }
        else
        {
            _640 = _552;
        }
        _639 = _640;
    }
    float _535 = _135.y;
    float _578 = (_535 < 0.0) ? (-1.0) : 1.0;
    float _581 = _535 * _578;
    float _644;
    if (_581 < 1.0)
    {
        _644 = pow(max(_581, 0.0), 0.4545454680919647216796875);
    }
    else
    {
        float _645;
        if (_581 > 0.0)
        {
            _645 = pow(max(_581, 0.0), 0.4166666567325592041015625);
        }
        else
        {
            _645 = _581;
        }
        _644 = _645;
    }
    float _539 = _135.z;
    float _607 = (_539 < 0.0) ? (-1.0) : 1.0;
    float _610 = _539 * _607;
    float _648;
    if (_610 < 1.0)
    {
        _648 = pow(max(_610, 0.0), 0.4545454680919647216796875);
    }
    else
    {
        float _649;
        if (_610 > 0.0)
        {
            _649 = pow(max(_610, 0.0), 0.4166666567325592041015625);
        }
        else
        {
            _649 = _610;
        }
        _648 = _649;
    }
    vec4 _hrOrigVec4 = vec4(_639 * _549, _644 * _578, _648 * _607, 1.0);

    out_color0 = vec4(_hrApplyPhotorealPost(_hrOrigVec4.rgb, In.mTexCoordsVec2), _hrOrigVec4.a);
}

