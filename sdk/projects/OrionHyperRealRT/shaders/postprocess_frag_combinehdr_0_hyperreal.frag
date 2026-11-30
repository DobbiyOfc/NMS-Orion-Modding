#version 450

struct PerFrameUniforms
{
    mat4 gViewProjectionMat4;
    mat4 gViewMat4;
    mat4 gCameraMat4;
    mat4 gCameraNoHeadTrackingMat4;
    mat4 gPrevViewProjectionMat4;
    mat4 gInverseViewProjectionMat4;
    mat4 gProjectionMat4;
    mat4 gInverseProjectionMat4;
    mat4 gThisToPrevViewProjectionMat4;
    mat4 gInverseViewMat4;
    mat4 gInverseProjectionSCMat4;
    mat4 gInverseViewProjectionSCMat4;
    mat4 gProjectionNoJitterMat4;
    mat4 gViewProjectionNoJitterMat4;
    mat4 gInverseViewProjectionNoJitterMat4;
    mat4 gPrevViewProjectionNoJitterMat4;
    mat4 gPrevInverseViewProjectionNoJitterMat4;
    mat4 gPrevInverseViewProjectionSCMat4;
    vec3 gPrevViewPositionVec3;
    int giAntiAliasingIndex;
    vec4 gMBlurSettingsVec4;
    vec4 gTaaSettingsVec4;
    vec4 gTessSettingsVec4;
    vec4 gShellsSettingsVec4;
    vec4 gFoVValuesVec4;
    mat4 gInverseWorldUpMat4;
    vec3 gViewPositionVec3;
    float gfTime;
    vec3 gVREyeInfoVec3;
    float gfPrevTime;
    vec4 gClipPlanesVec4;
    vec4 gDeJitterVec4;
    vec4 gFrameBufferSizeVec4;
    vec4 gShadowSizeVec4;
    vec3 gShadowProjScaleVec3;
    vec4 gShadowFadeParamVec4;
    vec4 gHeroLightColourVec4;
    vec4 gHeroLightPositionVec4;
    vec4 gHeroLightDirectionVec4;
    vec3 gRenderOffsetVec3;
    float _padding0;
    int giDisableAmbientAllowed;
    int giFrameIndex;
    uint guSpotlightsCountIn;
    uint guSpotlightsCountOut;
};

struct CustomPerMeshUniforms
{
    vec4 gDoFParamsVec4;
    vec4 gHDRParamsVec4;
    vec4 gHBAOParamsVec4;
    vec4 gThresholdParamsVec4;
    vec4 gCustomParamsVec4;
    vec4 gBlurParamsVec4;
    vec4 gColourLUTParamsVec4;
    vec4 gColourLUTStrengthsVec4;
    vec4 gCompressCoordsOffsetVec4;
    vec4 gSkyUpperParamsVec4;
    vec4 gLightShaftColourBottomVec4;
    vec4 gLightShaftColourTopVec4;
    vec4 gAcesCurveParams[9];
    vec4 gHDRParams2Vec4;
};

struct CommonPerMeshUniforms
{
    mat4 gWorldMat4;
    mat4 gWorldNormalMat4;
    float fdFadeValueDummy;
    uint guContextVariant;
    int giLodIndex;
    vec4 gPlanetPositionVec4;
    vec4 gScanParamsPosVec4;
    vec4 gScanParamsCfg1Vec4;
    vec4 gScanParamsCfg2Vec4;
    vec4 gScanParamsCfg3Vec4;
    vec4 gScanColourVec4;
    mat4 gaShadowMat4[3];
    vec4 gLightColourVec4;
    vec4 gLightCustomParamsVec4;
    mat4 gWorldMotionMat4;
    mat4 gInverseModelMat4Dummy;
    vec4 gUserDataVec4;
    vec4 gLightPositionVec4;
    vec4 gLightDirectionVec4;
    vec4 gLightOriginVec4;
    float gfLifetimeValue;
    uint guLightId;
    uint guSkinMatrixRowOffset;
    uint guNumSkinMatRows;
};

struct UniformBuffer
{
    PerFrameUniforms mpPerFrame;
    CustomPerMeshUniforms mpCustomPerMesh;
    CommonPerMeshUniforms mpCommonPerMesh;
};

layout(set = 0, binding = 0, std140) uniform lUniforms_BLK
{
    UniformBuffer lUniforms;
} _171;

layout(set = 1, binding = 0) uniform sampler2D gBufferMap;

layout(location = 0) in VertexBlock
{
    vec2 mTexCoordsVec2;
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
    vec4 _396 = texture(gBufferMap, In.mTexCoordsVec2);
    vec4 _1607 = _396;
    _1607.x = _396.x;
    _1607.y = _396.y;
    _1607.z = _396.z;
    vec3 _420 = _1607.xyz * mat3(vec3(0.613194942474365234375, 0.3395153582096099853515625, 0.0473681651055812835693359375), vec3(0.070204980671405792236328125, 0.916332781314849853515625, 0.013449150137603282928466796875), vec3(0.02061890624463558197021484375, 0.10956728458404541015625, 0.869605958461761474609375));
    vec4 _1613 = _1607;
    _1613.x = _420.x;
    _1613.y = _420.y;
    _1613.z = _420.z;
    vec3 _429 = _1613.xyz * 10.0;
    float _1100 = log2(max(_429.x, 6.099999882280826568603515625e-05));
    float _1101 = _1100 * 0.3010300099849700927734375;
    float _1729;
    if (_1101 <= _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[0].y)
    {
        _1729 = fma(_1101, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[0].x, fma(-_171.lUniforms.mpCustomPerMesh.gAcesCurveParams[0].x, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[0].y, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[0].z));
    }
    else
    {
        bool _978 = _1101 > _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[0].y;
        bool _985;
        if (_978)
        {
            _985 = _1101 < _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[1].y;
        }
        else
        {
            _985 = _978;
        }
        float _1730;
        if (_985)
        {
            float _997 = (3.0 * fma(_1100, 0.3010300099849700927734375, -_171.lUniforms.mpCustomPerMesh.gAcesCurveParams[0].y)) / (_171.lUniforms.mpCustomPerMesh.gAcesCurveParams[1].y - _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[0].y);
            int _999 = int(_997);
            float _1003 = _997 - float(_999);
            _1730 = dot(vec3(_1003 * _1003, _1003, 1.0), mat3(vec3(0.5, -1.0, 0.5), vec3(-1.0, 1.0, 0.5), vec3(0.5, 0.0, 0.0)) * vec3(_171.lUniforms.mpCustomPerMesh.gAcesCurveParams[_999 + 3].x, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[_999 + 4].x, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[_999 + 5].x));
        }
        else
        {
            bool _1030 = _1101 >= _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[1].y;
            bool _1037;
            if (_1030)
            {
                _1037 = _1101 < _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[2].y;
            }
            else
            {
                _1037 = _1030;
            }
            float _1731;
            if (_1037)
            {
                float _1049 = (3.0 * fma(_1100, 0.3010300099849700927734375, -_171.lUniforms.mpCustomPerMesh.gAcesCurveParams[1].y)) / (_171.lUniforms.mpCustomPerMesh.gAcesCurveParams[2].y - _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[1].y);
                int _1051 = int(_1049);
                float _1055 = _1049 - float(_1051);
                _1731 = dot(vec3(_1055 * _1055, _1055, 1.0), mat3(vec3(0.5, -1.0, 0.5), vec3(-1.0, 1.0, 0.5), vec3(0.5, 0.0, 0.0)) * vec3(_171.lUniforms.mpCustomPerMesh.gAcesCurveParams[_1051 + 3].y, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[_1051 + 4].y, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[_1051 + 5].y));
            }
            else
            {
                _1731 = fma(_1101, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[2].x, fma(-_171.lUniforms.mpCustomPerMesh.gAcesCurveParams[2].x, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[2].y, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[2].z));
            }
            _1730 = _1731;
        }
        _1729 = _1730;
    }
    float _1292 = log2(max(_429.y, 6.099999882280826568603515625e-05));
    float _1293 = _1292 * 0.3010300099849700927734375;
    float _1738;
    if (_1293 <= _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[0].y)
    {
        _1738 = fma(_1293, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[0].x, fma(-_171.lUniforms.mpCustomPerMesh.gAcesCurveParams[0].x, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[0].y, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[0].z));
    }
    else
    {
        bool _1170 = _1293 > _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[0].y;
        bool _1177;
        if (_1170)
        {
            _1177 = _1293 < _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[1].y;
        }
        else
        {
            _1177 = _1170;
        }
        float _1739;
        if (_1177)
        {
            float _1189 = (3.0 * fma(_1292, 0.3010300099849700927734375, -_171.lUniforms.mpCustomPerMesh.gAcesCurveParams[0].y)) / (_171.lUniforms.mpCustomPerMesh.gAcesCurveParams[1].y - _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[0].y);
            int _1191 = int(_1189);
            float _1195 = _1189 - float(_1191);
            _1739 = dot(vec3(_1195 * _1195, _1195, 1.0), mat3(vec3(0.5, -1.0, 0.5), vec3(-1.0, 1.0, 0.5), vec3(0.5, 0.0, 0.0)) * vec3(_171.lUniforms.mpCustomPerMesh.gAcesCurveParams[_1191 + 3].x, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[_1191 + 4].x, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[_1191 + 5].x));
        }
        else
        {
            bool _1222 = _1293 >= _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[1].y;
            bool _1229;
            if (_1222)
            {
                _1229 = _1293 < _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[2].y;
            }
            else
            {
                _1229 = _1222;
            }
            float _1740;
            if (_1229)
            {
                float _1241 = (3.0 * fma(_1292, 0.3010300099849700927734375, -_171.lUniforms.mpCustomPerMesh.gAcesCurveParams[1].y)) / (_171.lUniforms.mpCustomPerMesh.gAcesCurveParams[2].y - _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[1].y);
                int _1243 = int(_1241);
                float _1247 = _1241 - float(_1243);
                _1740 = dot(vec3(_1247 * _1247, _1247, 1.0), mat3(vec3(0.5, -1.0, 0.5), vec3(-1.0, 1.0, 0.5), vec3(0.5, 0.0, 0.0)) * vec3(_171.lUniforms.mpCustomPerMesh.gAcesCurveParams[_1243 + 3].y, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[_1243 + 4].y, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[_1243 + 5].y));
            }
            else
            {
                _1740 = fma(_1293, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[2].x, fma(-_171.lUniforms.mpCustomPerMesh.gAcesCurveParams[2].x, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[2].y, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[2].z));
            }
            _1739 = _1740;
        }
        _1738 = _1739;
    }
    float _1484 = log2(max(_429.z, 6.099999882280826568603515625e-05));
    float _1485 = _1484 * 0.3010300099849700927734375;
    float _1746;
    if (_1485 <= _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[0].y)
    {
        _1746 = fma(_1485, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[0].x, fma(-_171.lUniforms.mpCustomPerMesh.gAcesCurveParams[0].x, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[0].y, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[0].z));
    }
    else
    {
        bool _1362 = _1485 > _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[0].y;
        bool _1369;
        if (_1362)
        {
            _1369 = _1485 < _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[1].y;
        }
        else
        {
            _1369 = _1362;
        }
        float _1747;
        if (_1369)
        {
            float _1381 = (3.0 * fma(_1484, 0.3010300099849700927734375, -_171.lUniforms.mpCustomPerMesh.gAcesCurveParams[0].y)) / (_171.lUniforms.mpCustomPerMesh.gAcesCurveParams[1].y - _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[0].y);
            int _1383 = int(_1381);
            float _1387 = _1381 - float(_1383);
            _1747 = dot(vec3(_1387 * _1387, _1387, 1.0), mat3(vec3(0.5, -1.0, 0.5), vec3(-1.0, 1.0, 0.5), vec3(0.5, 0.0, 0.0)) * vec3(_171.lUniforms.mpCustomPerMesh.gAcesCurveParams[_1383 + 3].x, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[_1383 + 4].x, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[_1383 + 5].x));
        }
        else
        {
            bool _1414 = _1485 >= _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[1].y;
            bool _1421;
            if (_1414)
            {
                _1421 = _1485 < _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[2].y;
            }
            else
            {
                _1421 = _1414;
            }
            float _1748;
            if (_1421)
            {
                float _1433 = (3.0 * fma(_1484, 0.3010300099849700927734375, -_171.lUniforms.mpCustomPerMesh.gAcesCurveParams[1].y)) / (_171.lUniforms.mpCustomPerMesh.gAcesCurveParams[2].y - _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[1].y);
                int _1435 = int(_1433);
                float _1439 = _1433 - float(_1435);
                _1748 = dot(vec3(_1439 * _1439, _1439, 1.0), mat3(vec3(0.5, -1.0, 0.5), vec3(-1.0, 1.0, 0.5), vec3(0.5, 0.0, 0.0)) * vec3(_171.lUniforms.mpCustomPerMesh.gAcesCurveParams[_1435 + 3].y, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[_1435 + 4].y, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[_1435 + 5].y));
            }
            else
            {
                _1748 = fma(_1485, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[2].x, fma(-_171.lUniforms.mpCustomPerMesh.gAcesCurveParams[2].x, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[2].y, _171.lUniforms.mpCustomPerMesh.gAcesCurveParams[2].z));
            }
            _1747 = _1748;
        }
        _1746 = _1747;
    }
    _1613.x = pow(10.0, _1729);
    _1613.y = pow(10.0, _1738);
    _1613.z = pow(10.0, _1746);
    vec3 _519 = _1613.xyz * mat3(vec3(1.70477974414825439453125, -0.621693134307861328125, -0.083245433866977691650390625), vec3(-0.13025949895381927490234375, 1.14083111286163330078125, -0.01054871082305908203125), vec3(-0.02400906570255756378173828125, -0.12899999320507049560546875, 1.1532490253448486328125));
    vec4 _1697 = _1613;
    _1697.x = _519.x;
    _1697.y = _519.y;
    _1697.z = _519.z;
    vec3 _529 = _1697.xyz * 0.00999999977648258209228515625;
    vec4 _1703 = _1697;
    _1703.x = _529.x;
    _1703.y = _529.y;
    _1703.z = _529.z;
    vec3 _539 = _1703.xyz * 0.3333333432674407958984375;
    float _541 = _539.x;
    float _543 = _539.y;
    float _545 = _539.z;
    float _1525 = (_541 < 0.0) ? (-1.0) : 1.0;
    float _1528 = _541 * _1525;
    float _1769;
    if (_1528 < 1.0)
    {
        _1769 = pow(max(_1528, 0.0), 0.4545454680919647216796875);
    }
    else
    {
        float _1770;
        if (_1528 > 0.0)
        {
            _1770 = pow(max(_1528, 0.0), 0.4166666567325592041015625);
        }
        else
        {
            _1770 = _1528;
        }
        _1769 = _1770;
    }
    float _1554 = (_543 < 0.0) ? (-1.0) : 1.0;
    float _1557 = _543 * _1554;
    float _1788;
    if (_1557 < 1.0)
    {
        _1788 = pow(max(_1557, 0.0), 0.4545454680919647216796875);
    }
    else
    {
        float _1789;
        if (_1557 > 0.0)
        {
            _1789 = pow(max(_1557, 0.0), 0.4166666567325592041015625);
        }
        else
        {
            _1789 = _1557;
        }
        _1788 = _1789;
    }
    float _1583 = (_545 < 0.0) ? (-1.0) : 1.0;
    float _1586 = _545 * _1583;
    float _1792;
    if (_1586 < 1.0)
    {
        _1792 = pow(max(_1586, 0.0), 0.4545454680919647216796875);
    }
    else
    {
        float _1793;
        if (_1586 > 0.0)
        {
            _1793 = pow(max(_1586, 0.0), 0.4166666567325592041015625);
        }
        else
        {
            _1793 = _1586;
        }
        _1792 = _1793;
    }
    vec4 _1724 = _1703;
    _1724.x = _1769 * _1525;
    _1724.y = _1788 * _1554;
    _1724.z = _1792 * _1583;
    vec4 _hrOrigVec4 = _1724;

    out_color0 = vec4(_hrApplyPhotorealPost(_hrOrigVec4.rgb, In.mTexCoordsVec2), _hrOrigVec4.a);
}

