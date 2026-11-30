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
    vec4 gCustomParamsVec4;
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

vec4 _781;

layout(set = 0, binding = 0, std140) uniform lUniforms_BLK
{
    UniformBuffer lUniforms;
} _344;

layout(set = 1, binding = 0) uniform sampler2D gBufferMap;
layout(set = 1, binding = 1) uniform sampler2D gBuffer1Map;
layout(set = 1, binding = 2) uniform sampler2D gBuffer2Map;
layout(set = 1, binding = 3) uniform sampler2D gBuffer3Map;
layout(set = 1, binding = 4) uniform sampler2D gBuffer4Map;
layout(set = 1, binding = 5) uniform sampler2D gDfgMap;

layout(location = 0) in VertexBlock
{
    vec2 mTexCoordsVec2;
} In;

layout(location = 0) out vec4 out_color0;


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

void main()
{
    vec4 _560 = textureLod(gBuffer1Map, In.mTexCoordsVec2, 0.0);
    vec2 _592 = (_560.xy * 2.0) - vec2(1.0);
    float _594 = _592.x;
    float _604 = (1.0 - abs(_594)) - abs(_592.y);
    vec3 _779 = vec3(_594, _592.y, _604);
    vec2 _773;
    if (_604 >= 0.0)
    {
        _773 = _779.xy;
    }
    else
    {
        _773 = (vec2(1.0) - abs(_779.yx)) * vec2((_560.x >= 0.5) ? 1.0 : (-1.0), (_560.y >= 0.5) ? 1.0 : (-1.0));
    }
    _779.x = _773.x;
    _779.y = _773.y;
    vec4 _633 = textureLod(gBuffer2Map, In.mTexCoordsVec2, 0.0);
    vec3 _658 = textureLod(gBuffer4Map, In.mTexCoordsVec2, 0.0).xyz;
    vec4 _694 = _344.lUniforms.mpPerFrame.gInverseProjectionSCMat4 * vec4(In.mTexCoordsVec2, textureLod(gBuffer3Map, In.mTexCoordsVec2, 0.0).x, 1.0);
    vec3 _700 = _694.xyz / vec3(_694.w);
    vec4 _762;
    _762.x = _700.x;
    _762.y = _700.y;
    _762.z = _700.z;
    vec4 _720 = textureLod(gDfgMap, vec2(clamp(dot(mat3(_344.lUniforms.mpPerFrame.gViewMat4[0].xyz, _344.lUniforms.mpPerFrame.gViewMat4[1].xyz, _344.lUniforms.mpPerFrame.gViewMat4[2].xyz) * normalize(_779), normalize(-_762.xyz)), 0.0, 1.0), _633.y), 0.0);
    vec4 _hrOrigOut = vec4((_658 / vec3(1.0 - dot(_658, vec3(0.2125999927520751953125, 0.715200006961822509765625, 0.072200000286102294921875)))) * ((mix(vec3(0.039999999105930328369140625), textureLod(gBufferMap, In.mTexCoordsVec2, 0.0).xyz, vec3(_633.z)) * _720.x) + vec3(_720.y)), 1.0);

    vec3 _hrAlbedo = textureLod(gBufferMap, In.mTexCoordsVec2, 0.0).xyz;

    vec3 _hrNw = _hrDecodeOct(textureLod(gBuffer1Map, In.mTexCoordsVec2, 0.0).xy);

    vec4 _hrMat = textureLod(gBuffer2Map, In.mTexCoordsVec2, 0.0);

    float _hrDepth = textureLod(gBuffer3Map, In.mTexCoordsVec2, 0.0).x;

    vec3 _hrSsrRaw = textureLod(gBuffer4Map, In.mTexCoordsVec2, 0.0).xyz;

    vec3 _hrViewPos = _hrReconstructViewPos(In.mTexCoordsVec2, _hrDepth, _344.lUniforms.mpPerFrame.gInverseProjectionSCMat4);

    mat3 _hrViewRot = mat3(_344.lUniforms.mpPerFrame.gViewMat4[0].xyz, _344.lUniforms.mpPerFrame.gViewMat4[1].xyz, _344.lUniforms.mpPerFrame.gViewMat4[2].xyz);

    out_color0 = _hrApplyRayTracing(_hrOrigOut, In.mTexCoordsVec2, _hrAlbedo, _hrNw, _hrMat.y, _hrMat.z, _hrDepth, _hrSsrRaw, _hrViewPos, _hrViewRot, _344.lUniforms.mpPerFrame.gInverseProjectionSCMat4);
}

