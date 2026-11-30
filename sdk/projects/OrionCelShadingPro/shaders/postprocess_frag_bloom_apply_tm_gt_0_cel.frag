#version 450

layout(set = 1, binding = 0) uniform sampler2D gBufferMap;
layout(set = 1, binding = 1) uniform sampler2D gBuffer1Map;

layout(location = 0) in VertexBlock
{
    noperspective vec2 mTexCoordsVec2;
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
    vec4 _orionOrigOut = vec4(_804 * _714, _809 * _743, _813 * _772, 1.0);
    out_color0 = vec4(_orionApplyCelShading(_orionOrigOut.rgb, In.mTexCoordsVec2), _orionOrigOut.a);
}

