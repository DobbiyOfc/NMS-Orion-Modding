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
    vec4 _189 = texture(gBufferMap, In.mTexCoordsVec2);
    vec3 _190 = _189.xyz;
    vec4 _196 = texture(gBuffer1Map, In.mTexCoordsVec2);
    vec3 _611 = _190 * 0.2199999988079071044921875;
    vec3 _225 = max(vec3(0.0), fma((fma(_190, _611 + vec3(0.0300000011920928955078125), vec3(0.00200000009499490261077880859375)) / fma(_190, _611 + vec3(0.300000011920928955078125), vec3(0.060000002384185791015625))) - vec3(0.0333333313465118408203125), vec3(2.492836475372314453125), _196.xyz) * mat3(vec3(1.70477974414825439453125, -0.621693134307861328125, -0.083245433866977691650390625), vec3(-0.13025949895381927490234375, 1.14083111286163330078125, -0.01054871082305908203125), vec3(-0.02400906570255756378173828125, -0.12899999320507049560546875, 1.1532490253448486328125)));
    float _696 = _225.x;
    float _714 = (_696 < 0.0) ? (-1.0) : 1.0;
    float _717 = _696 * _714;
    float _804;
    if (_717 < 1.0)
    {
        _804 = pow(max(_717, 0.0), 0.4545454680919647216796875);
    }
    else
    {
        float _805;
        if (_717 > 0.0)
        {
            _805 = pow(max(_717, 0.0), 0.4166666567325592041015625);
        }
        else
        {
            _805 = _717;
        }
        _804 = _805;
    }
    float _700 = _225.y;
    float _743 = (_700 < 0.0) ? (-1.0) : 1.0;
    float _746 = _700 * _743;
    float _809;
    if (_746 < 1.0)
    {
        _809 = pow(max(_746, 0.0), 0.4545454680919647216796875);
    }
    else
    {
        float _810;
        if (_746 > 0.0)
        {
            _810 = pow(max(_746, 0.0), 0.4166666567325592041015625);
        }
        else
        {
            _810 = _746;
        }
        _809 = _810;
    }
    float _704 = _225.z;
    float _772 = (_704 < 0.0) ? (-1.0) : 1.0;
    float _775 = _704 * _772;
    float _813;
    if (_775 < 1.0)
    {
        _813 = pow(max(_775, 0.0), 0.4545454680919647216796875);
    }
    else
    {
        float _814;
        if (_775 > 0.0)
        {
            _814 = pow(max(_775, 0.0), 0.4166666567325592041015625);
        }
        else
        {
            _814 = _775;
        }
        _813 = _814;
    }
    vec4 _hrOrigVec4 = vec4(_804 * _714, _809 * _743, _813 * _772, 1.0);

    out_color0 = vec4(_hrApplyPhotorealPost(_hrOrigVec4.rgb, In.mTexCoordsVec2), _hrOrigVec4.a);
}

