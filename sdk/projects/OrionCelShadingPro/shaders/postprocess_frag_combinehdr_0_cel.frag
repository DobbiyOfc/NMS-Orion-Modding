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


// === OrionCelShadingPro — BotW / Ghibli ToonShade v8 (Richer Cel Bands + Balanced Terrain Ink) ===
float _orionLuma(vec3 c) {
    return dot(c, vec3(0.2126, 0.7152, 0.0722));
}

float _orionChroma(vec3 c) {
    return max(c.r, max(c.g, c.b)) - min(c.r, min(c.g, c.b));
}

float _orionQuantizeToon(float luma, float bands, float smoothness) {
    float p = pow(clamp(luma, 0.0, 1.0), 0.88);
    float s = p * bands;
    float idx = floor(s);
    float f = fract(s);
    float edge = smoothstep(0.5 - smoothness, 0.5 + smoothness, f);
    return pow((idx + edge) / bands, 1.0 / 0.88);
}

vec3 _orionToneMapSample(vec2 uv) {
    vec3 c = max(texture(gBufferMap, uv).rgb, vec3(0.0));
    return c / (vec3(1.0) + c);
}

vec3 _orionApplyCelShading(vec3 ldrRgb, vec2 uv) {
    vec3 safeRgb = max(ldrRgb, vec3(0.0));
    vec2 invRes = 1.0 / vec2(textureSize(gBufferMap, 0));

    // 1. Painterly edge-preserving smoothing (flattens noisy terrain grain into clean anime surfaces)
    vec3 rawCenter = max(texture(gBufferMap, uv).rgb, vec3(0.0));
    vec3 sC = rawCenter / (vec3(1.0) + rawCenter);
    vec3 sL = _orionToneMapSample(uv + vec2(-invRes.x, 0.0));
    vec3 sR = _orionToneMapSample(uv + vec2( invRes.x, 0.0));
    vec3 sT = _orionToneMapSample(uv + vec2(0.0, -invRes.y));
    vec3 sB = _orionToneMapSample(uv + vec2(0.0,  invRes.y));

    float wL = exp(-dot(sL - sC, sL - sC) * 52.0);
    float wR = exp(-dot(sR - sC, sR - sC) * 52.0);
    float wT = exp(-dot(sT - sC, sT - sC) * 52.0);
    float wB = exp(-dot(sB - sC, sB - sC) * 52.0);
    vec3 smoothSample = (sC + sL * wL + sR * wR + sT * wT + sB * wB) / (1.0 + wL + wR + wT + wB);

    float rawLuma = max(_orionLuma(safeRgb), 1e-4);
    float luma = mix(rawLuma, max(_orionLuma(smoothSample), 1e-4) * (rawLuma / max(_orionLuma(sC), 1e-4)), 0.36);

    // 2. Soft Filmic Highlight Knee Roll-Off (protects sunny snow & bright skies)
    float rolledLuma = luma;
    if (luma > 0.66) {
        float excess = luma - 0.66;
        rolledLuma = 0.66 + (excess / (1.0 + excess * 2.4)) * 0.86;
    }
    vec3 balancedRgb = safeRgb * (rolledLuma / rawLuma);

    // 3. Multi-Scale Local Depth / Crease AO
    vec2 rWide = invRes * 5.5;
    float wAvg = (
        _orionLuma(_orionToneMapSample(uv + vec2(-rWide.x, -rWide.y))) +
        _orionLuma(_orionToneMapSample(uv + vec2( rWide.x, -rWide.y))) +
        _orionLuma(_orionToneMapSample(uv + vec2(-rWide.x,  rWide.y))) +
        _orionLuma(_orionToneMapSample(uv + vec2( rWide.x,  rWide.y)))
    ) * 0.25;
    float lC = _orionLuma(sC);
    float crease = clamp((wAvg - lC) * 2.7, 0.0, 0.34);
    float localAO = 1.0 - crease * smoothstep(0.03, 0.12, lC);

    // 4. More pronounced, graphic 4.5-band cel-shading
    float qRaw = _orionQuantizeToon(rolledLuma, 4.5, 0.048);
    float qLuma = max(qRaw, rolledLuma * 0.62);
    vec3 toon = balancedRgb * mix(1.0, qLuma / max(rolledLuma, 1e-4), 0.68) * localAO;

    // 5. Figure-Ground Color Separation (vibrant character/ships/VFX, painterly stylized terrain)
    float srcChroma = _orionChroma(balancedRgb);
    float subjectMask = smoothstep(0.07, 0.22, srcChroma);

    float shadowMask = (1.0 - smoothstep(0.06, 0.45, qLuma)) * smoothstep(0.015, 0.08, rolledLuma);
    float terminatorMask = exp(-pow((qLuma - 0.38) / 0.12, 2.0)) * smoothstep(0.03, 0.12, rolledLuma);
    float hiMask = smoothstep(0.66, 0.90, qLuma);

    toon = mix(toon, toon * vec3(0.80, 0.86, 1.15), shadowMask * 0.34);
    toon = mix(toon, toon * vec3(1.08, 0.96, 0.90), terminatorMask * 0.22);
    toon = mix(toon, toon * vec3(1.00, 0.97, 0.92), hiMask * 0.20);

    float postLuma = _orionLuma(toon);
    float midProtect = smoothstep(0.025, 0.14, postLuma) * (1.0 - smoothstep(0.78, 0.96, postLuma));
    float targetSat = mix(1.06, 1.46, subjectMask);
    toon = mix(vec3(postLuma), toon, mix(1.0, targetSat, midProtect));
    toon = mix(toon, pow(max(toon, vec3(0.0)), vec3(1.06)) * 1.04, subjectMask * 0.35);

    // 6. Subtle pen hatching in deep shadows only
    float hatchWave = sin((gl_FragCoord.x + gl_FragCoord.y) * 0.85);
    float hatchLine = smoothstep(0.75, 0.93, hatchWave);
    toon = mix(toon, toon * 0.87, hatchLine * 0.10 * shadowMask);

    // 7. Outlines: Pure-Black Character Silhouette On Top + Clean Balanced Terrain Ink + Star/Snow Killer
    vec2 texel = invRes * 1.25;
    vec3 cTL = _orionToneMapSample(uv + texel * vec2(-1.0, -1.0));
    vec3 cT  = _orionToneMapSample(uv + texel * vec2( 0.0, -1.0));
    vec3 cTR = _orionToneMapSample(uv + texel * vec2( 1.0, -1.0));
    vec3 cL  = _orionToneMapSample(uv + texel * vec2(-1.0,  0.0));
    vec3 cR  = _orionToneMapSample(uv + texel * vec2( 1.0,  0.0));
    vec3 cBL = _orionToneMapSample(uv + texel * vec2(-1.0,  1.0));
    vec3 cB  = _orionToneMapSample(uv + texel * vec2( 0.0,  1.0));
    vec3 cBR = _orionToneMapSample(uv + texel * vec2( 1.0,  1.0));

    vec3 gxRGB = -cTL - 2.0 * cL - cBL + cTR + 2.0 * cR + cBR;
    vec3 gyRGB = -cTL - 2.0 * cT - cTR + cBL + 2.0 * cB + cBR;
    float edgeRGB = sqrt(dot(gxRGB, gxRGB) + dot(gyRGB, gyRGB)) * 0.68;

    float lT = _orionLuma(cT); float lB = _orionLuma(cB);
    float lL = _orionLuma(cL); float lR = _orionLuma(cR);
    float lTL = _orionLuma(cTL); float lTR = _orionLuma(cTR);
    float lBL = _orionLuma(cBL); float lBR = _orionLuma(cBR);
    float gxL = -lTL - 2.0 * lL - lBL + lTR + 2.0 * lR + lBR;
    float gyL = -lTL - 2.0 * lT - lTR + lBL + 2.0 * lB + lBR;
    float edgeFine = max(sqrt(gxL * gxL + gyL * gyL), edgeRGB);

    // Bold 2.15px silhouette ring for crisp character outlines
    vec2 bTex = invRes * 2.15;
    vec3 bL = _orionToneMapSample(uv + vec2(-bTex.x, 0.0));
    vec3 bR = _orionToneMapSample(uv + vec2( bTex.x, 0.0));
    vec3 bT = _orionToneMapSample(uv + vec2(0.0, -bTex.y));
    vec3 bB = _orionToneMapSample(uv + vec2(0.0,  bTex.y));
    float edgeBold = sqrt(dot(bR - bL, bR - bL) + dot(bB - bT, bB - bT)) * 1.45;

    // UNCONDITIONAL 4px outer ring step check (kills 100% of stars & snowflakes, keeps solid silhouettes & terrain ridges!)
    vec2 wTex = invRes * 4.0;
    vec3 wL4 = _orionToneMapSample(uv + vec2(-wTex.x, 0.0));
    vec3 wR4 = _orionToneMapSample(uv + vec2( wTex.x, 0.0));
    vec3 wT4 = _orionToneMapSample(uv + vec2(0.0, -wTex.y));
    vec3 wB4 = _orionToneMapSample(uv + vec2(0.0,  wTex.y));
    float edgeWide4 = sqrt(dot(wR4 - wL4, wR4 - wL4) + dot(wB4 - wT4, wB4 - wT4)) * 1.45;

    // Unconditionally reject isolated 1-3px point spikes regardless of color
    float stepRatio = max(length(cR - cL), length(cB - cT));
    float centerSpike = length(sC - (cL + cR + cT + cB) * 0.25);
    float notPointDot = smoothstep(centerSpike * 0.72, centerSpike * 1.32 + 0.02, stepRatio);

    float maxChromaN = max(
        max(max(_orionChroma(cTL), _orionChroma(cTR)), max(_orionChroma(cBL), _orionChroma(cBR))),
        max(max(_orionChroma(bL), _orionChroma(bR)), max(_orionChroma(bT), _orionChroma(bB)))
    );
    float edgeSubject = smoothstep(0.075, 0.20, max(srcChroma, maxChromaN));

    // Combine fine + bold for characters/subjects, fine-only for terrain; always gated by edgeWide4!
    float rawEdge = mix(edgeFine, max(edgeFine, edgeBold), edgeSubject);
    float edgeMag = min(rawEdge, edgeWide4);

    // Night sky / space protection: keeps stars dead via edgeWide4 while preserving silhouettes
    float maxN = max(max(max(lTL, lTR), max(lBL, lBR)), max(max(lT, lB), max(lL, lR)));
    float maxWide = max(max(_orionLuma(wL4), _orionLuma(wR4)), max(_orionLuma(wT4), _orionLuma(wB4)));
    float notEmptyVoid = smoothstep(0.05, 0.13, max(maxN, maxWide));

    // Daytime sky/clouds rejection: suppress soft cloud gradients, keep crisp terrain & character silhouettes
    float minN = min(min(min(lTL, lTR), min(lBL, lBR)), min(min(lT, lB), min(lL, lR)));
    float minWide = min(min(_orionLuma(wL4), _orionLuma(wR4)), min(_orionLuma(wT4), _orionLuma(wB4)));
    float isSoftCloud = smoothstep(0.50, 0.72, min(minN, minWide)) * (1.0 - smoothstep(0.24, 0.42, edgeMag)) * (1.0 - edgeSubject * 0.85);
    float notDaySky = 1.0 - isSoftCloud;

    // Balanced terrain ink vs bold pure-black character/subject silhouette
    float majorSilhouette = smoothstep(0.26, 0.46, edgeMag);
    float charWeight = clamp(max(edgeSubject, majorSilhouette * 0.90), 0.0, 1.0);

    float inkThresholdLo = mix(0.135, 0.115, charWeight);
    float inkThresholdHi = mix(0.29, 0.24, charWeight);
    float inkMask = smoothstep(inkThresholdLo, inkThresholdHi, edgeMag) * notPointDot * notEmptyVoid * notDaySky;

    // Subtle rim-light applied BEFORE the ink so outlines sit strictly ON TOP
    float rimMask = smoothstep(0.09, 0.17, edgeMag) * (1.0 - inkMask) * hiMask * (1.0 - smoothstep(0.84, 0.96, postLuma)) * notPointDot * notEmptyVoid * notDaySky;
    toon += vec3(0.95, 0.92, 0.84) * rimMask * mix(0.05, 0.15, edgeSubject);

    // Pure black (#000000) at 98% opacity for characters/silhouettes; crisp tinted ink (46%) for terrain
    float inkOpacity = mix(0.46, 0.98, charWeight);
    vec3 terrainInk = toon * vec3(0.32, 0.30, 0.40);
    vec3 pureBlackInk = vec3(0.0, 0.0, 0.0);
    vec3 inkColor = mix(terrainInk, pureBlackInk, charWeight);

    return clamp(mix(toon, inkColor, inkMask * inkOpacity), vec3(0.0), vec3(0.96));
}
// === End OrionCelShadingPro ===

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
    vec4 _orionOrigOut = _1724;
    out_color0 = vec4(_orionApplyCelShading(_orionOrigOut.rgb, In.mTexCoordsVec2), _orionOrigOut.a);
}

