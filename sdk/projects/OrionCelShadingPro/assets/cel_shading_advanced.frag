#version 450
// ============================================================================
// OrionCelShadingPro — Advanced Stylized Cel-Shading Post-Process Shader
// Features:
//   1. Anti-aliased multi-band luminance quantization (BotW / Anime / Comic)
//   2. Sobel edge detection on Depth + Luma/Normal with distance attenuation
//   3. Chromatic shadow tinting (cool shadows, warm highlights)
//   4. Rim lighting boost on silhouette edges
//   5. Optional screen-space comic halftone dots in deep shadows (Spider-Verse)
// ============================================================================

layout(location = 0) in vec2 vUV;
layout(location = 0) out vec4 oColor;

layout(set = 0, binding = 0) uniform sampler2D uSceneColor;
layout(set = 0, binding = 1) uniform sampler2D uSceneDepth;

layout(push_constant) uniform CelParams {
    vec4 uTintShadow;      // rgb = cool shadow tint, a = shadow tint strength (0..1)
    vec4 uTintHighlight;   // rgb = warm highlight tint, a = rim light strength
    vec4 uOutlineColor;    // rgb = ink color, a = outline thickness in px
    vec4 uStylize;         // x = bands (3..6), y = edgeThreshold, z = halftoneStrength, w = smoothness
    vec2 uInvResolution;   // 1.0 / width, 1.0 / height
    float uDepthFadeDist;  // distance fade for outlines so far horizons stay clean
    float uSaturation;     // comic color vibrance boost (e.g. 1.18)
} pc;

float getLuma(vec3 c) {
    return dot(c, vec3(0.2126, 0.7152, 0.0722));
}

// Smooth anti-aliased toon band quantization
float quantizeToon(float luma, float bands, float smoothness) {
    float scaled = clamp(luma, 0.0, 1.0) * bands;
    float bandIdx = floor(scaled);
    float frac = fract(scaled);
    float edge = smoothstep(0.5 - smoothness, 0.5 + smoothness, frac);
    return (bandIdx + edge) / bands;
}

// Sobel edge strength combining depth discontinuities and luminance edges
float computeSobelEdge(vec2 uv, vec2 texel) {
    float dTL = texture(uSceneDepth, uv + texel * vec2(-1.0, -1.0)).r;
    float dT  = texture(uSceneDepth, uv + texel * vec2( 0.0, -1.0)).r;
    float dTR = texture(uSceneDepth, uv + texel * vec2( 1.0, -1.0)).r;
    float dL  = texture(uSceneDepth, uv + texel * vec2(-1.0,  0.0)).r;
    float dR  = texture(uSceneDepth, uv + texel * vec2( 1.0,  0.0)).r;
    float dBL = texture(uSceneDepth, uv + texel * vec2(-1.0,  1.0)).r;
    float dB  = texture(uSceneDepth, uv + texel * vec2( 0.0,  1.0)).r;
    float dBR = texture(uSceneDepth, uv + texel * vec2( 1.0,  1.0)).r;

    float gxD = -dTL - 2.0 * dL - dBL + dTR + 2.0 * dR + dBR;
    float gyD = -dTL - 2.0 * dT - dTR + dBL + 2.0 * dB + dBR;
    float depthEdge = sqrt(gxD * gxD + gyD * gyD) * 18.0;

    float lTL = getLuma(texture(uSceneColor, uv + texel * vec2(-1.0, -1.0)).rgb);
    float lT  = getLuma(texture(uSceneColor, uv + texel * vec2( 0.0, -1.0)).rgb);
    float lTR = getLuma(texture(uSceneColor, uv + texel * vec2( 1.0, -1.0)).rgb);
    float lL  = getLuma(texture(uSceneColor, uv + texel * vec2(-1.0,  0.0)).rgb);
    float lR  = getLuma(texture(uSceneColor, uv + texel * vec2( 1.0,  0.0)).rgb);
    float lBL = getLuma(texture(uSceneColor, uv + texel * vec2(-1.0,  1.0)).rgb);
    float lB  = getLuma(texture(uSceneColor, uv + texel * vec2( 0.0,  1.0)).rgb);
    float lBR = getLuma(texture(uSceneColor, uv + texel * vec2( 1.0,  1.0)).rgb);

    float gxL = -lTL - 2.0 * lL - lBL + lTR + 2.0 * lR + lBR;
    float gyL = -lTL - 2.0 * lT - lTR + lBL + 2.0 * lB + lBR;
    float lumaEdge = sqrt(gxL * gxL + gyL * gyL);

    return max(depthEdge, lumaEdge * 0.65);
}

// Screen-space comic halftone pattern for deep shadow accents
float halftonePattern(vec2 fragCoord, float luma) {
    vec2 cell = fract(fragCoord * 0.16) - 0.5;
    float dist = length(cell);
    float radius = clamp((0.38 - luma) * 1.15, 0.0, 0.42);
    return smoothstep(radius + 0.04, radius - 0.04, dist);
}

void main() {
    vec4 src = texture(uSceneColor, vUV);
    float depth = texture(uSceneDepth, vUV).r;

    // 1. Luminance quantization preserving chromaticity
    float luma = max(getLuma(src.rgb), 1e-4);
    float qLuma = quantizeToon(luma, max(pc.uStylize.x, 2.0), clamp(pc.uStylize.w, 0.01, 0.25));
    vec3 toonColor = src.rgb * (qLuma / luma);

    // 2. Chromatic shadow & highlight grading
    float shadowMask = 1.0 - smoothstep(0.12, 0.48, qLuma);
    float hiMask = smoothstep(0.68, 0.96, qLuma);
    toonColor = mix(toonColor, toonColor * pc.uTintShadow.rgb, shadowMask * pc.uTintShadow.a);
    toonColor = mix(toonColor, toonColor * pc.uTintHighlight.rgb, hiMask * 0.35);

    // 3. Saturation / comic vibrance boost
    float postLuma = getLuma(toonColor);
    toonColor = mix(vec3(postLuma), toonColor, pc.uSaturation);

    // 4. Optional comic halftone dots inside deep shadows
    if (pc.uStylize.z > 0.001) {
        float dotMask = halftonePattern(gl_FragCoord.xy, qLuma);
        toonColor = mix(toonColor, toonColor * 0.72, dotMask * pc.uStylize.z);
    }

    // 5. Distance-attenuated Sobel ink outlines + silhouette rim light
    vec2 texel = pc.uInvResolution * max(pc.uOutlineColor.a, 1.0);
    float edgeRaw = computeSobelEdge(vUV, texel);
    float distAtten = 1.0 - smoothstep(pc.uDepthFadeDist * 0.5, pc.uDepthFadeDist, depth);
    float edgeMask = smoothstep(pc.uStylize.y, pc.uStylize.y + 0.14, edgeRaw) * distAtten;

    // Crisp Fresnel-like rim accent just inside silhouette edges on lit surfaces
    float rimMask = smoothstep(pc.uStylize.y * 0.5, pc.uStylize.y, edgeRaw) * (1.0 - edgeMask) * hiMask;
    toonColor += pc.uTintHighlight.rgb * rimMask * pc.uTintHighlight.a * 0.45;

    vec3 finalRgb = mix(toonColor, pc.uOutlineColor.rgb, edgeMask);
    oColor = vec4(finalRgb, src.a);
}
