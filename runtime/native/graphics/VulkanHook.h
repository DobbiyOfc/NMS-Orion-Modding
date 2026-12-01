#pragma once
// ============================================================================
// OrionCore Native Phase 3+: Vulkan Live Shader & Pipeline Hot-Swap Hook (v2)
// Zero external Vulkan SDK header dependency (exact Win64 ABI declarations).
// Hooks:
//   1. vkGetInstanceProcAddr / vkGetDeviceProcAddr -> captures real GPU ICD
//      dispatch pointers (nvoglv64 / amdvlk64 / igvk64) directly!
//   2. vkCreateShaderModule      -> captures module->hash & swaps at creation
//   3. vkDestroyShaderModule     -> keeps tracked modules alive for hot-swap
//   4. vkCreateGraphicsPipelines -> deep-copies full pipeline creation recipe
//   5. vkDestroyPipeline         -> cleans up destroyed pipeline handles
//   6. vkCmdBindPipeline         -> swaps VkPipeline handle live on the GPU
// ============================================================================

#include <windows.h>
#include <atomic>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <memory>
#include <mutex>
#include <shared_mutex>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace orion::graphics {

static constexpr uint32_t kSpirvMagic = 0x07230203u;

using VkResult         = int32_t;
using VkInstance       = void*;
using VkDevice         = void*;
using VkCommandBuffer  = void*;
using VkShaderModule   = void*;
using VkPipeline       = void*;
using VkPipelineCache  = void*;
using VkPipelineLayout = void*;
using VkRenderPass     = void*;
using VkFlags          = uint32_t;
using VkBool32         = uint32_t;
using PFN_vkVoidFunction = void(__stdcall*)();

struct VkShaderModuleCreateInfo {
    uint32_t        sType;
    const void*     pNext;
    VkFlags         flags;
    size_t          codeSize;
    const uint32_t* pCode;
};

struct VkSpecializationMapEntry {
    uint32_t constantID;
    uint32_t offset;
    size_t   size;
};

struct VkSpecializationInfo {
    uint32_t                        mapEntryCount;
    const VkSpecializationMapEntry* pMapEntries;
    size_t                          dataSize;
    const void*                     pData;
};

struct VkPipelineShaderStageCreateInfo {
    uint32_t                    sType;
    const void*                 pNext;
    VkFlags                     flags;
    uint32_t                    stage;
    VkShaderModule              module;
    const char*                 pName;
    const VkSpecializationInfo* pSpecializationInfo;
};

struct VkVertexInputBindingDescription {
    uint32_t binding;
    uint32_t stride;
    uint32_t inputRate;
};

struct VkVertexInputAttributeDescription {
    uint32_t location;
    uint32_t binding;
    uint32_t format;
    uint32_t offset;
};

struct VkPipelineVertexInputStateCreateInfo {
    uint32_t                                 sType;
    const void*                              pNext;
    VkFlags                                  flags;
    uint32_t                                 vertexBindingDescriptionCount;
    const VkVertexInputBindingDescription*   pVertexBindingDescriptions;
    uint32_t                                 vertexAttributeDescriptionCount;
    const VkVertexInputAttributeDescription* pVertexAttributeDescriptions;
};

struct VkPipelineInputAssemblyStateCreateInfo {
    uint32_t    sType;
    const void* pNext;
    VkFlags     flags;
    uint32_t    topology;
    VkBool32    primitiveRestartEnable;
};

struct VkPipelineTessellationStateCreateInfo {
    uint32_t    sType;
    const void* pNext;
    VkFlags     flags;
    uint32_t    patchControlPoints;
};

struct VkViewport {
    float x, y, width, height, minDepth, maxDepth;
};

struct VkRect2D {
    int32_t  offsetX, offsetY;
    uint32_t extentW, extentH;
};

struct VkPipelineViewportStateCreateInfo {
    uint32_t          sType;
    const void*       pNext;
    VkFlags           flags;
    uint32_t          viewportCount;
    const VkViewport* pViewports;
    uint32_t          scissorCount;
    const VkRect2D*   pScissors;
};

struct VkPipelineRasterizationStateCreateInfo {
    uint32_t    sType;
    const void* pNext;
    VkFlags     flags;
    VkBool32    depthClampEnable;
    VkBool32    rasterizerDiscardEnable;
    uint32_t    polygonMode;
    VkFlags     cullMode;
    uint32_t    frontFace;
    VkBool32    depthBiasEnable;
    float       depthBiasConstantFactor;
    float       depthBiasClamp;
    float       depthBiasSlopeFactor;
    float       lineWidth;
};

struct VkPipelineMultisampleStateCreateInfo {
    uint32_t        sType;
    const void*     pNext;
    VkFlags         flags;
    uint32_t        rasterizationSamples;
    VkBool32        sampleShadingEnable;
    float           minSampleShading;
    const uint32_t* pSampleMask;
    VkBool32        alphaToCoverageEnable;
    VkBool32        alphaToOneEnable;
};

struct VkStencilOpState {
    uint32_t failOp;
    uint32_t passOp;
    uint32_t depthFailOp;
    uint32_t compareOp;
    uint32_t compareMask;
    uint32_t writeMask;
    uint32_t reference;
};

struct VkPipelineDepthStencilStateCreateInfo {
    uint32_t         sType;
    const void*      pNext;
    VkFlags          flags;
    VkBool32         depthTestEnable;
    VkBool32         depthWriteEnable;
    uint32_t         depthCompareOp;
    VkBool32         depthBoundsTestEnable;
    VkBool32         stencilTestEnable;
    VkStencilOpState front;
    VkStencilOpState back;
    float            minDepthBounds;
    float            maxDepthBounds;
};

struct VkPipelineColorBlendAttachmentState {
    VkBool32 blendEnable;
    uint32_t srcColorBlendFactor;
    uint32_t dstColorBlendFactor;
    uint32_t colorBlendOp;
    uint32_t srcAlphaBlendFactor;
    uint32_t dstAlphaBlendFactor;
    uint32_t alphaBlendOp;
    VkFlags  colorWriteMask;
};

struct VkPipelineColorBlendStateCreateInfo {
    uint32_t                                   sType;
    const void*                                pNext;
    VkFlags                                    flags;
    VkBool32                                   logicOpEnable;
    uint32_t                                   logicOp;
    uint32_t                                   attachmentCount;
    const VkPipelineColorBlendAttachmentState* pAttachments;
    float                                      blendConstants[4];
};

struct VkPipelineDynamicStateCreateInfo {
    uint32_t        sType;
    const void*     pNext;
    VkFlags         flags;
    uint32_t        dynamicStateCount;
    const uint32_t* pDynamicStates;
};

// Exact Win64 layout of VkGraphicsPipelineCreateInfo (144 bytes)
struct VkGraphicsPipelineCreateInfo {
    uint32_t                                      sType;
    const void*                                   pNext;
    VkFlags                                       flags;
    uint32_t                                      stageCount;
    const VkPipelineShaderStageCreateInfo*        pStages;
    const VkPipelineVertexInputStateCreateInfo*   pVertexInputState;
    const VkPipelineInputAssemblyStateCreateInfo* pInputAssemblyState;
    const VkPipelineTessellationStateCreateInfo*  pTessellationState;
    const VkPipelineViewportStateCreateInfo*      pViewportState;
    const VkPipelineRasterizationStateCreateInfo* pRasterizationState;
    const VkPipelineMultisampleStateCreateInfo*   pMultisampleState;
    const VkPipelineDepthStencilStateCreateInfo*  pDepthStencilState;
    const VkPipelineColorBlendStateCreateInfo*    pColorBlendState;
    const VkPipelineDynamicStateCreateInfo*       pDynamicState;
    VkPipelineLayout                              layout;
    VkRenderPass                                  renderPass;
    uint32_t                                      subpass;
    VkPipeline                                    basePipelineHandle;
    int32_t                                       basePipelineIndex;
};

using PFN_vkGetInstanceProcAddr = PFN_vkVoidFunction(__stdcall*)(VkInstance, const char*);
using PFN_vkGetDeviceProcAddr   = PFN_vkVoidFunction(__stdcall*)(VkDevice, const char*);
using PFN_vkCreateShaderModule  = VkResult(__stdcall*)(
    VkDevice, const VkShaderModuleCreateInfo*, const void*, VkShaderModule*);
using PFN_vkDestroyShaderModule = void(__stdcall*)(VkDevice, VkShaderModule, const void*);
using PFN_vkCreateGraphicsPipelines = VkResult(__stdcall*)(
    VkDevice, VkPipelineCache, uint32_t, const VkGraphicsPipelineCreateInfo*, const void*, VkPipeline*);
using PFN_vkDestroyPipeline = void(__stdcall*)(VkDevice, VkPipeline, const void*);
using PFN_vkCmdBindPipeline = void(__stdcall*)(VkCommandBuffer, uint32_t, VkPipeline);

struct VulkanHookStats {
    int32_t  hook_installed;
    uint32_t override_count;
    uint64_t intercepted_modules;
    uint64_t replaced_modules;
    uint64_t last_seen_hash;
};

inline uint64_t ComputeFnv1a64(const uint8_t* data, size_t len) noexcept {
    uint64_t h = 0xCBF29CE484222325ULL;
    for (size_t i = 0; i < len; ++i) {
        h ^= data[i];
        h *= 0x100000001B3ULL;
    }
    return h;
}

struct Detour14 {
    void* target = nullptr;
    void* trampoline = nullptr;
    uint8_t orig_bytes[14]{};
    bool active = false;

    bool Install(void* target_fn, void* hook_fn, void** out_orig) noexcept {
        if (active || !target_fn || !hook_fn) return false;
        const auto* bytes = reinterpret_cast<const uint8_t*>(target_fn);
        std::memcpy(orig_bytes, target_fn, 14);

        void* resolved_orig = nullptr;
        uint8_t* tramp = nullptr;

        if (bytes[0] == 0xE9) {
            // 5-byte relative jmp rel32 thunk (NMS Binaries\vulkan-1.dll exports: E9 rel32 + 11x CC)
            int32_t rel = 0;
            std::memcpy(&rel, bytes + 1, 4);
            resolved_orig = reinterpret_cast<uint8_t*>(target_fn) + 5 + rel;
        } else if (bytes[0] == 0xFF && bytes[1] == 0x25) {
            // 6-byte RIP-relative indirect jmp [rip+rel32]
            int32_t rel = 0;
            std::memcpy(&rel, bytes + 2, 4);
            void* const* slot = reinterpret_cast<void* const*>(reinterpret_cast<uint8_t*>(target_fn) + 6 + rel);
            resolved_orig = *slot;
        } else {
            // Generic prologue trampoline fallback
            tramp = static_cast<uint8_t*>(
                VirtualAlloc(nullptr, 64, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE));
            if (!tramp) return false;
            std::memcpy(tramp, target_fn, 14);
            uint32_t zero = 0;
            uint64_t back_addr = reinterpret_cast<uint64_t>(target_fn) + 14;
            tramp[14] = 0xFF; tramp[15] = 0x25;
            std::memcpy(tramp + 16, &zero, 4);
            std::memcpy(tramp + 20, &back_addr, 8);
            resolved_orig = tramp;
        }

        uint8_t patch[14]{};
        uint32_t zero = 0;
        uint64_t haddr = reinterpret_cast<uint64_t>(hook_fn);
        patch[0] = 0xFF; patch[1] = 0x25;
        std::memcpy(patch + 2, &zero, 4);
        std::memcpy(patch + 6, &haddr, 8);

        DWORD old_prot = 0;
        if (!VirtualProtect(target_fn, 14, PAGE_EXECUTE_READWRITE, &old_prot)) {
            if (tramp) VirtualFree(tramp, 0, MEM_RELEASE);
            return false;
        }
        std::memcpy(target_fn, patch, 14);
        VirtualProtect(target_fn, 14, old_prot, &old_prot);
        FlushInstructionCache(GetCurrentProcess(), target_fn, 14);

        target = target_fn;
        trampoline = tramp;
        *out_orig = resolved_orig;
        active = true;
        return true;
    }

    void Uninstall() noexcept {
        if (!active || !target) return;
        DWORD old_prot = 0;
        if (VirtualProtect(target, 14, PAGE_EXECUTE_READWRITE, &old_prot)) {
            std::memcpy(target, orig_bytes, 14);
            VirtualProtect(target, 14, old_prot, &old_prot);
            FlushInstructionCache(GetCurrentProcess(), target, 14);
        }
        // Retire trampoline instead of immediate VirtualFree while render threads may still be inside it.
        trampoline = nullptr;
        target = nullptr;
        active = false;
    }
};

struct SpecCopy {
    bool has_spec = false;
    VkSpecializationInfo info{};
    std::vector<VkSpecializationMapEntry> entries;
    std::vector<uint8_t> data;
};

struct TrackedPipeline {
    VkDevice device = nullptr;
    VkPipeline orig_pipeline = nullptr;
    std::vector<uint64_t> stage_hashes;

    VkGraphicsPipelineCreateInfo ci{};
    std::vector<VkPipelineShaderStageCreateInfo> stages;
    std::vector<std::string> stage_names;
    std::vector<SpecCopy> stage_specs;

    bool has_vertex_input = false;
    VkPipelineVertexInputStateCreateInfo vertex_input{};
    std::vector<VkVertexInputBindingDescription> vi_bindings;
    std::vector<VkVertexInputAttributeDescription> vi_attrs;

    bool has_input_assembly = false;
    VkPipelineInputAssemblyStateCreateInfo input_assembly{};

    bool has_tessellation = false;
    VkPipelineTessellationStateCreateInfo tessellation{};

    bool has_viewport = false;
    VkPipelineViewportStateCreateInfo viewport{};
    std::vector<VkViewport> viewports;
    std::vector<VkRect2D> scissors;

    bool has_rasterization = false;
    VkPipelineRasterizationStateCreateInfo rasterization{};

    bool has_multisample = false;
    VkPipelineMultisampleStateCreateInfo multisample{};
    bool has_sample_mask = false;
    uint32_t sample_mask = 0;

    bool has_depth_stencil = false;
    VkPipelineDepthStencilStateCreateInfo depth_stencil{};

    bool has_color_blend = false;
    VkPipelineColorBlendStateCreateInfo color_blend{};
    std::vector<VkPipelineColorBlendAttachmentState> blend_attachments;

    bool has_dynamic = false;
    VkPipelineDynamicStateCreateInfo dynamic_state{};
    std::vector<uint32_t> dynamic_states;

    void Capture(const VkGraphicsPipelineCreateInfo& src) {
        ci = src;
        ci.pNext = nullptr;
        ci.basePipelineHandle = nullptr;
        ci.basePipelineIndex = -1;
        // Strip VK_PIPELINE_CREATE_DERIVATIVE_BIT (0x4)
        ci.flags &= ~0x4u;

        if (src.pVertexInputState) {
            has_vertex_input = true;
            vertex_input = *src.pVertexInputState;
            vertex_input.pNext = nullptr;
            if (vertex_input.vertexBindingDescriptionCount && vertex_input.pVertexBindingDescriptions) {
                vi_bindings.assign(vertex_input.pVertexBindingDescriptions,
                    vertex_input.pVertexBindingDescriptions + vertex_input.vertexBindingDescriptionCount);
            }
            if (vertex_input.vertexAttributeDescriptionCount && vertex_input.pVertexAttributeDescriptions) {
                vi_attrs.assign(vertex_input.pVertexAttributeDescriptions,
                    vertex_input.pVertexAttributeDescriptions + vertex_input.vertexAttributeDescriptionCount);
            }
        }
        if (src.pInputAssemblyState) {
            has_input_assembly = true;
            input_assembly = *src.pInputAssemblyState;
            input_assembly.pNext = nullptr;
        }
        if (src.pTessellationState) {
            has_tessellation = true;
            tessellation = *src.pTessellationState;
            tessellation.pNext = nullptr;
        }
        if (src.pViewportState) {
            has_viewport = true;
            viewport = *src.pViewportState;
            viewport.pNext = nullptr;
            if (viewport.viewportCount && viewport.pViewports) {
                viewports.assign(viewport.pViewports, viewport.pViewports + viewport.viewportCount);
            }
            if (viewport.scissorCount && viewport.pScissors) {
                scissors.assign(viewport.pScissors, viewport.pScissors + viewport.scissorCount);
            }
        }
        if (src.pRasterizationState) {
            has_rasterization = true;
            rasterization = *src.pRasterizationState;
            rasterization.pNext = nullptr;
        }
        if (src.pMultisampleState) {
            has_multisample = true;
            multisample = *src.pMultisampleState;
            multisample.pNext = nullptr;
            if (multisample.pSampleMask) {
                has_sample_mask = true;
                sample_mask = *multisample.pSampleMask;
            }
        }
        if (src.pDepthStencilState) {
            has_depth_stencil = true;
            depth_stencil = *src.pDepthStencilState;
            depth_stencil.pNext = nullptr;
        }
        if (src.pColorBlendState) {
            has_color_blend = true;
            color_blend = *src.pColorBlendState;
            color_blend.pNext = nullptr;
            if (color_blend.attachmentCount && color_blend.pAttachments) {
                blend_attachments.assign(color_blend.pAttachments,
                    color_blend.pAttachments + color_blend.attachmentCount);
            }
        }
        if (src.pDynamicState) {
            has_dynamic = true;
            dynamic_state = *src.pDynamicState;
            dynamic_state.pNext = nullptr;
            if (dynamic_state.dynamicStateCount && dynamic_state.pDynamicStates) {
                dynamic_states.assign(dynamic_state.pDynamicStates,
                    dynamic_state.pDynamicStates + dynamic_state.dynamicStateCount);
            }
        }
    }

    VkGraphicsPipelineCreateInfo BuildCreateInfo(
        std::vector<VkPipelineShaderStageCreateInfo>& out_stages,
        uint64_t target_hash,
        VkShaderModule replacement_mod)
    {
        out_stages = stages;
        for (size_t i = 0; i < out_stages.size(); ++i) {
            out_stages[i].pNext = nullptr;
            out_stages[i].pName = stage_names[i].c_str();
            if (i < stage_specs.size() && stage_specs[i].has_spec) {
                stage_specs[i].info.pMapEntries = stage_specs[i].entries.empty() ? nullptr : stage_specs[i].entries.data();
                stage_specs[i].info.pData = stage_specs[i].data.empty() ? nullptr : stage_specs[i].data.data();
                out_stages[i].pSpecializationInfo = &stage_specs[i].info;
            } else {
                out_stages[i].pSpecializationInfo = nullptr;
            }
            if (i < stage_hashes.size() && stage_hashes[i] == target_hash) {
                out_stages[i].module = replacement_mod;
            }
        }

        if (has_vertex_input) {
            vertex_input.pVertexBindingDescriptions = vi_bindings.empty() ? nullptr : vi_bindings.data();
            vertex_input.pVertexAttributeDescriptions = vi_attrs.empty() ? nullptr : vi_attrs.data();
        }
        if (has_viewport) {
            viewport.pViewports = viewports.empty() ? nullptr : viewports.data();
            viewport.pScissors = scissors.empty() ? nullptr : scissors.data();
        }
        if (has_multisample) {
            multisample.pSampleMask = has_sample_mask ? &sample_mask : nullptr;
        }
        if (has_color_blend) {
            color_blend.pAttachments = blend_attachments.empty() ? nullptr : blend_attachments.data();
        }
        if (has_dynamic) {
            dynamic_state.pDynamicStates = dynamic_states.empty() ? nullptr : dynamic_states.data();
        }

        VkGraphicsPipelineCreateInfo out = ci;
        out.stageCount = static_cast<uint32_t>(out_stages.size());
        out.pStages = out_stages.data();
        out.pVertexInputState   = has_vertex_input   ? &vertex_input   : nullptr;
        out.pInputAssemblyState = has_input_assembly ? &input_assembly : nullptr;
        out.pTessellationState  = has_tessellation   ? &tessellation   : nullptr;
        out.pViewportState      = has_viewport       ? &viewport       : nullptr;
        out.pRasterizationState = has_rasterization  ? &rasterization  : nullptr;
        out.pMultisampleState   = has_multisample    ? &multisample    : nullptr;
        out.pDepthStencilState  = has_depth_stencil  ? &depth_stencil  : nullptr;
        out.pColorBlendState    = has_color_blend    ? &color_blend    : nullptr;
        out.pDynamicState       = has_dynamic        ? &dynamic_state  : nullptr;
        return out;
    }
};

class VulkanShaderHook {
public:
    static VulkanShaderHook& Instance() noexcept {
        static VulkanShaderHook inst;
        return inst;
    }

    bool RegisterOverride(uint64_t orig_spv_hash, const uint8_t* new_spv, uint32_t byte_len) noexcept {
        if (!new_spv || byte_len < 20 || (byte_len % 4) != 0) return false;
        uint32_t magic = 0;
        std::memcpy(&magic, new_spv, sizeof(uint32_t));
        if (magic != kSpirvMagic) return false;

        std::vector<uint32_t> words(byte_len / 4);
        std::memcpy(words.data(), new_spv, byte_len);
        std::lock_guard<std::mutex> lk(mtx_);
        overrides_[orig_spv_hash] = std::move(words);
        return true;
    }

    // Live GPU hot-swap: registers new SPIR-V and swaps every active VkPipeline using orig_spv_hash.
    // Returns number of live GPU pipelines actually replaced (>= 0), or -1 on invalid SPIR-V.
    int32_t HotSwapShader(uint64_t orig_spv_hash, const uint8_t* new_spv, uint32_t byte_len) noexcept {
        if (!RegisterOverride(orig_spv_hash, new_spv, byte_len)) return -1;

        PFN_vkCreateShaderModule fn_sm = real_create_shader_.load(std::memory_order_acquire);
        PFN_vkCreateGraphicsPipelines fn_gp = real_create_pipelines_.load(std::memory_order_acquire);
        if (!fn_sm || !fn_gp) return 0;

        std::lock_guard<std::mutex> lk(mtx_);
        int32_t swapped = 0;
        for (auto& tp_ptr : tracked_pipelines_) {
            auto& tp = *tp_ptr;
            bool matches = false;
            for (uint64_t h : tp.stage_hashes) {
                if (h == orig_spv_hash) { matches = true; break; }
            }
            if (!matches || !tp.device || !tp.orig_pipeline) continue;

            VkShaderModuleCreateInfo smci{};
            smci.sType = 15; // VK_STRUCTURE_TYPE_SHADER_MODULE_CREATE_INFO
            smci.codeSize = byte_len;
            smci.pCode = reinterpret_cast<const uint32_t*>(new_spv);
            VkShaderModule new_mod = nullptr;
            if (fn_sm(tp.device, &smci, nullptr, &new_mod) != 0 || !new_mod) continue;

            std::vector<VkPipelineShaderStageCreateInfo> new_stages;
            VkGraphicsPipelineCreateInfo pci = tp.BuildCreateInfo(new_stages, orig_spv_hash, new_mod);

            VkPipeline new_pipe = nullptr;
            if (fn_gp(tp.device, nullptr, 1, &pci, nullptr, &new_pipe) == 0 && new_pipe) {
                VkPipeline replaced_pipe = nullptr;
                {
                    std::unique_lock<std::shared_mutex> slk(swap_mtx_);
                    auto prev_it = live_swaps_.find(tp.orig_pipeline);
                    if (prev_it != live_swaps_.end()) {
                        replaced_pipe = prev_it->second;
                    }
                    live_swaps_[tp.orig_pipeline] = new_pipe;
                }
                if (replaced_pipe) {
                    auto fn_dp = real_destroy_pipe_.load(std::memory_order_acquire);
                    if (fn_dp) fn_dp(tp.device, replaced_pipe, nullptr);
                }
                has_live_swaps_.store(true, std::memory_order_release);
                ++swapped;
            } else {
                auto fn_dsm = real_destroy_shader_.load(std::memory_order_acquire);
                if (fn_dsm) fn_dsm(tp.device, new_mod, nullptr);
            }
        }
        return swapped;
    }

    bool RemoveOverride(uint64_t orig_spv_hash) noexcept {
        std::lock_guard<std::mutex> lk(mtx_);
        return overrides_.erase(orig_spv_hash) > 0;
    }

    void ClearOverrides() noexcept {
        std::lock_guard<std::mutex> lk(mtx_);
        overrides_.clear();
        {
            std::unique_lock<std::shared_mutex> slk(swap_mtx_);
            live_swaps_.clear();
        }
        has_live_swaps_.store(false, std::memory_order_release);
    }

    VulkanHookStats GetStats() noexcept {
        std::lock_guard<std::mutex> lk(mtx_);
        VulkanHookStats s{};
        s.hook_installed = installed_.load() ? 1 : 0;
        s.override_count = static_cast<uint32_t>(overrides_.size());
        s.intercepted_modules = intercepted_.load();
        s.replaced_modules = replaced_.load();
        s.last_seen_hash = last_hash_.load();
        return s;
    }

    size_t GetTrackedPipelineCount() noexcept {
        std::lock_guard<std::mutex> lk(mtx_);
        return tracked_pipelines_.size();
    }

    int32_t Install() noexcept {
        if (installed_.load()) return 1;
        HMODULE hVk = GetModuleHandleA("vulkan-1.dll");
        if (!hVk) {
            hVk = LoadLibraryA("vulkan-1.dll");
        }
        if (!hVk) return -1;

        // 1. Hook vkGetInstanceProcAddr & vkGetDeviceProcAddr so we catch direct GPU ICD calls!
        void* fn_gipa = reinterpret_cast<void*>(GetProcAddress(hVk, "vkGetInstanceProcAddr"));
        if (fn_gipa) {
            void* orig = nullptr;
            if (detour_gipa_.Install(fn_gipa, reinterpret_cast<void*>(&HookedGetInstanceProcAddr), &orig)) {
                orig_get_instance_proc_ = reinterpret_cast<PFN_vkGetInstanceProcAddr>(orig);
            }
        }
        void* fn_gdpa = reinterpret_cast<void*>(GetProcAddress(hVk, "vkGetDeviceProcAddr"));
        if (fn_gdpa) {
            fn_gdpa_raw_ = fn_gdpa;
            void* orig = nullptr;
            if (detour_gdpa_.Install(fn_gdpa, reinterpret_cast<void*>(&HookedGetDeviceProcAddr), &orig)) {
                orig_get_device_proc_ = reinterpret_cast<PFN_vkGetDeviceProcAddr>(orig);
            }
        }

        // 2. Also hook static vulkan-1.dll exports as fallback
        void* fn_sm = reinterpret_cast<void*>(GetProcAddress(hVk, "vkCreateShaderModule"));
        if (fn_sm) {
            void* orig = nullptr;
            if (detour_shader_.Install(fn_sm, reinterpret_cast<void*>(&HookedCreateShaderModule), &orig)) {
                auto pfn = reinterpret_cast<PFN_vkCreateShaderModule>(orig);
                PFN_vkCreateShaderModule expected = nullptr;
                real_create_shader_.compare_exchange_strong(expected, pfn);
            }
        }
        void* fn_dsm = reinterpret_cast<void*>(GetProcAddress(hVk, "vkDestroyShaderModule"));
        if (fn_dsm) {
            void* orig = nullptr;
            if (detour_destroy_shader_.Install(fn_dsm, reinterpret_cast<void*>(&HookedDestroyShaderModule), &orig)) {
                auto pfn = reinterpret_cast<PFN_vkDestroyShaderModule>(orig);
                PFN_vkDestroyShaderModule expected = nullptr;
                real_destroy_shader_.compare_exchange_strong(expected, pfn);
            }
        }
        void* fn_gp = reinterpret_cast<void*>(GetProcAddress(hVk, "vkCreateGraphicsPipelines"));
        if (fn_gp) {
            void* orig = nullptr;
            if (detour_pipelines_.Install(fn_gp, reinterpret_cast<void*>(&HookedCreateGraphicsPipelines), &orig)) {
                auto pfn = reinterpret_cast<PFN_vkCreateGraphicsPipelines>(orig);
                PFN_vkCreateGraphicsPipelines expected = nullptr;
                real_create_pipelines_.compare_exchange_strong(expected, pfn);
            }
        }
        void* fn_dp = reinterpret_cast<void*>(GetProcAddress(hVk, "vkDestroyPipeline"));
        if (fn_dp) {
            void* orig = nullptr;
            if (detour_destroy_pipe_.Install(fn_dp, reinterpret_cast<void*>(&HookedDestroyPipeline), &orig)) {
                auto pfn = reinterpret_cast<PFN_vkDestroyPipeline>(orig);
                PFN_vkDestroyPipeline expected = nullptr;
                real_destroy_pipe_.compare_exchange_strong(expected, pfn);
            }
        }
        void* fn_bp = reinterpret_cast<void*>(GetProcAddress(hVk, "vkCmdBindPipeline"));
        if (fn_bp) {
            void* orig = nullptr;
            if (detour_bind_.Install(fn_bp, reinterpret_cast<void*>(&HookedCmdBindPipeline), &orig)) {
                auto pfn = reinterpret_cast<PFN_vkCmdBindPipeline>(orig);
                PFN_vkCmdBindPipeline expected = nullptr;
                real_cmd_bind_.compare_exchange_strong(expected, pfn);
            }
        }

        installed_.store(true);
        return 0;
    }

    bool Uninstall() noexcept {
        if (!installed_.load()) return false;
        detour_bind_.Uninstall();
        detour_destroy_pipe_.Uninstall();
        detour_pipelines_.Uninstall();
        detour_destroy_shader_.Uninstall();
        detour_shader_.Uninstall();
        detour_gdpa_.Uninstall();
        detour_gipa_.Uninstall();
        installed_.store(false);
        return true;
    }

private:
    static PFN_vkVoidFunction __stdcall HookedGetInstanceProcAddr(VkInstance instance, const char* pName) {
        auto& self = Instance();
        PFN_vkVoidFunction fn = self.orig_get_instance_proc_ ? self.orig_get_instance_proc_(instance, pName) : nullptr;
        if (!fn || !pName) return fn;
        if (std::strcmp(pName, "vkGetDeviceProcAddr") == 0) {
            // Never cache the detoured vulkan-1!vkGetDeviceProcAddr (causes infinite recursion!)
            if (reinterpret_cast<void*>(fn) != self.fn_gdpa_raw_ &&
                fn != reinterpret_cast<PFN_vkVoidFunction>(&HookedGetDeviceProcAddr)) {
                self.icd_get_device_proc_.store(reinterpret_cast<PFN_vkGetDeviceProcAddr>(fn), std::memory_order_release);
            }
            return reinterpret_cast<PFN_vkVoidFunction>(&HookedGetDeviceProcAddr);
        }
        return InterceptProcName(pName, fn);
    }

    static PFN_vkVoidFunction __stdcall HookedGetDeviceProcAddr(VkDevice device, const char* pName) {
        auto& self = Instance();
        thread_local bool in_gdpa = false;
        if (in_gdpa) {
            return self.orig_get_device_proc_ ? self.orig_get_device_proc_(device, pName) : nullptr;
        }
        in_gdpa = true;
        auto gdpa = self.icd_get_device_proc_.load(std::memory_order_acquire);
        if (!gdpa || reinterpret_cast<void*>(gdpa) == self.fn_gdpa_raw_ || gdpa == &HookedGetDeviceProcAddr) {
            gdpa = self.orig_get_device_proc_;
        }
        PFN_vkVoidFunction fn = gdpa ? gdpa(device, pName) : nullptr;
        in_gdpa = false;
        if (!fn || !pName) return fn;
        return InterceptProcName(pName, fn);
    }

    static PFN_vkVoidFunction InterceptProcName(const char* pName, PFN_vkVoidFunction fn) {
        auto& self = Instance();
        if (std::strcmp(pName, "vkCreateShaderModule") == 0) {
            self.real_create_shader_.store(reinterpret_cast<PFN_vkCreateShaderModule>(fn), std::memory_order_release);
            return reinterpret_cast<PFN_vkVoidFunction>(&HookedCreateShaderModule);
        }
        if (std::strcmp(pName, "vkDestroyShaderModule") == 0) {
            self.real_destroy_shader_.store(reinterpret_cast<PFN_vkDestroyShaderModule>(fn), std::memory_order_release);
            return reinterpret_cast<PFN_vkVoidFunction>(&HookedDestroyShaderModule);
        }
        if (std::strcmp(pName, "vkCreateGraphicsPipelines") == 0) {
            self.real_create_pipelines_.store(reinterpret_cast<PFN_vkCreateGraphicsPipelines>(fn), std::memory_order_release);
            return reinterpret_cast<PFN_vkVoidFunction>(&HookedCreateGraphicsPipelines);
        }
        if (std::strcmp(pName, "vkDestroyPipeline") == 0) {
            self.real_destroy_pipe_.store(reinterpret_cast<PFN_vkDestroyPipeline>(fn), std::memory_order_release);
            return reinterpret_cast<PFN_vkVoidFunction>(&HookedDestroyPipeline);
        }
        if (std::strcmp(pName, "vkCmdBindPipeline") == 0) {
            self.real_cmd_bind_.store(reinterpret_cast<PFN_vkCmdBindPipeline>(fn), std::memory_order_release);
            return reinterpret_cast<PFN_vkVoidFunction>(&HookedCmdBindPipeline);
        }
        return fn;
    }

    static VkResult __stdcall HookedCreateShaderModule(
        VkDevice device,
        const VkShaderModuleCreateInfo* pCreateInfo,
        const void* pAllocator,
        VkShaderModule* pShaderModule)
    {
        auto& self = Instance();
        auto fn_sm = self.real_create_shader_.load(std::memory_order_acquire);
        if (!fn_sm) return -1;

        uint64_t h = 0;
        if (pCreateInfo && pCreateInfo->pCode && pCreateInfo->codeSize >= 20) {
            h = ComputeFnv1a64(reinterpret_cast<const uint8_t*>(pCreateInfo->pCode), pCreateInfo->codeSize);
            self.intercepted_.fetch_add(1, std::memory_order_relaxed);
            self.last_hash_.store(h, std::memory_order_relaxed);

            std::vector<uint32_t> replacement;
            {
                std::lock_guard<std::mutex> lk(self.mtx_);
                auto it = self.overrides_.find(h);
                if (it != self.overrides_.end()) replacement = it->second;
            }
            if (!replacement.empty()) {
                VkShaderModuleCreateInfo patched = *pCreateInfo;
                patched.codeSize = replacement.size() * sizeof(uint32_t);
                patched.pCode = replacement.data();
                self.replaced_.fetch_add(1, std::memory_order_relaxed);
                VkResult res = fn_sm(device, &patched, pAllocator, pShaderModule);
                if (res == 0 && pShaderModule && *pShaderModule) {
                    std::lock_guard<std::mutex> lk(self.mtx_);
                    self.module_to_hash_[*pShaderModule] = h;
                }
                return res;
            }
        }
        VkResult res = fn_sm(device, pCreateInfo, pAllocator, pShaderModule);
        if (res == 0 && h != 0 && pShaderModule && *pShaderModule) {
            std::lock_guard<std::mutex> lk(self.mtx_);
            self.module_to_hash_[*pShaderModule] = h;
        }
        return res;
    }

    static void __stdcall HookedDestroyShaderModule(
        VkDevice device,
        VkShaderModule shaderModule,
        const void* pAllocator)
    {
        auto& self = Instance();
        if (shaderModule) {
            std::lock_guard<std::mutex> lk(self.mtx_);
            // Keep shader modules referenced by tracked pipelines alive so we can recreate pipelines live!
            if (self.pinned_modules_.count(shaderModule) > 0) {
                return;
            }
        }
        auto fn_dsm = self.real_destroy_shader_.load(std::memory_order_acquire);
        if (fn_dsm) fn_dsm(device, shaderModule, pAllocator);
    }

    static VkResult __stdcall HookedCreateGraphicsPipelines(
        VkDevice device,
        VkPipelineCache pipelineCache,
        uint32_t createInfoCount,
        const VkGraphicsPipelineCreateInfo* pCreateInfos,
        const void* pAllocator,
        VkPipeline* pPipelines)
    {
        auto& self = Instance();
        auto fn_gp = self.real_create_pipelines_.load(std::memory_order_acquire);
        if (!fn_gp) return -1;

        VkResult res = fn_gp(device, pipelineCache, createInfoCount, pCreateInfos, pAllocator, pPipelines);
        if (res == 0 && pCreateInfos && pPipelines && createInfoCount > 0 && createInfoCount <= 128) {
            std::lock_guard<std::mutex> lk(self.mtx_);
            for (uint32_t i = 0; i < createInfoCount; ++i) {
                const auto& ci = pCreateInfos[i];
                if (!pPipelines[i] || !ci.pStages || ci.stageCount == 0 || ci.stageCount > 8) continue;
                if (self.tracked_pipelines_.size() >= 8192) break;

                auto tp = std::make_unique<TrackedPipeline>();
                tp->device = device;
                tp->orig_pipeline = pPipelines[i];
                tp->Capture(ci);

                bool has_known = false;
                for (uint32_t s = 0; s < ci.stageCount; ++s) {
                    tp->stages.push_back(ci.pStages[s]);
                    tp->stage_names.emplace_back(ci.pStages[s].pName ? ci.pStages[s].pName : "main");

                    SpecCopy sc;
                    if (ci.pStages[s].pSpecializationInfo) {
                        sc.has_spec = true;
                        sc.info = *ci.pStages[s].pSpecializationInfo;
                        if (sc.info.mapEntryCount && sc.info.pMapEntries) {
                            sc.entries.assign(sc.info.pMapEntries, sc.info.pMapEntries + sc.info.mapEntryCount);
                        }
                        if (sc.info.dataSize && sc.info.pData) {
                            const auto* bytes = reinterpret_cast<const uint8_t*>(sc.info.pData);
                            sc.data.assign(bytes, bytes + sc.info.dataSize);
                        }
                    }
                    tp->stage_specs.push_back(std::move(sc));

                    auto it = self.module_to_hash_.find(ci.pStages[s].module);
                    uint64_t sh = (it != self.module_to_hash_.end()) ? it->second : 0;
                    tp->stage_hashes.push_back(sh);
                    if (sh != 0) has_known = true;
                }
                if (has_known) {
                    for (uint32_t s = 0; s < ci.stageCount; ++s) {
                        if (ci.pStages[s].module) self.pinned_modules_.insert(ci.pStages[s].module);
                    }
                    self.tracked_pipelines_.push_back(std::move(tp));
                }
            }
        }
        return res;
    }

    static void __stdcall HookedDestroyPipeline(
        VkDevice device,
        VkPipeline pipeline,
        const void* pAllocator)
    {
        auto& self = Instance();
        if (pipeline) {
            {
                std::unique_lock<std::shared_mutex> slk(self.swap_mtx_);
                self.live_swaps_.erase(pipeline);
            }
            {
                std::lock_guard<std::mutex> lk(self.mtx_);
                for (auto it = self.tracked_pipelines_.begin(); it != self.tracked_pipelines_.end(); ++it) {
                    if ((*it)->orig_pipeline == pipeline) {
                        self.tracked_pipelines_.erase(it);
                        break;
                    }
                }
            }
        }
        auto fn_dp = self.real_destroy_pipe_.load(std::memory_order_acquire);
        if (fn_dp) fn_dp(device, pipeline, pAllocator);
    }

    static void __stdcall HookedCmdBindPipeline(
        VkCommandBuffer cmdBuf,
        uint32_t pipelineBindPoint,
        VkPipeline pipeline)
    {
        auto& self = Instance();
        if (pipelineBindPoint == 0 && self.has_live_swaps_.load(std::memory_order_acquire)) {
            std::shared_lock<std::shared_mutex> slk(self.swap_mtx_);
            auto it = self.live_swaps_.find(pipeline);
            if (it != self.live_swaps_.end() && it->second) {
                pipeline = it->second;
            }
        }
        auto fn_bp = self.real_cmd_bind_.load(std::memory_order_acquire);
        if (fn_bp) fn_bp(cmdBuf, pipelineBindPoint, pipeline);
    }

    std::mutex mtx_;
    std::shared_mutex swap_mtx_;
    std::unordered_map<uint64_t, std::vector<uint32_t>> overrides_;
    std::unordered_map<VkShaderModule, uint64_t> module_to_hash_;
    std::unordered_set<VkShaderModule> pinned_modules_;
    std::vector<std::unique_ptr<TrackedPipeline>> tracked_pipelines_;
    std::unordered_map<VkPipeline, VkPipeline> live_swaps_;

    std::atomic<bool> has_live_swaps_{false};
    std::atomic<bool> installed_{false};
    std::atomic<uint64_t> intercepted_{0};
    std::atomic<uint64_t> replaced_{0};
    std::atomic<uint64_t> last_hash_{0};

    Detour14 detour_gipa_;
    Detour14 detour_gdpa_;
    Detour14 detour_shader_;
    Detour14 detour_destroy_shader_;
    Detour14 detour_pipelines_;
    Detour14 detour_destroy_pipe_;
    Detour14 detour_bind_;

    PFN_vkGetInstanceProcAddr orig_get_instance_proc_ = nullptr;
    PFN_vkGetDeviceProcAddr   orig_get_device_proc_   = nullptr;
    void*                     fn_gdpa_raw_            = nullptr;
    std::atomic<PFN_vkGetDeviceProcAddr>       icd_get_device_proc_{nullptr};
    std::atomic<PFN_vkCreateShaderModule>      real_create_shader_{nullptr};
    std::atomic<PFN_vkDestroyShaderModule>     real_destroy_shader_{nullptr};
    std::atomic<PFN_vkCreateGraphicsPipelines> real_create_pipelines_{nullptr};
    std::atomic<PFN_vkDestroyPipeline>         real_destroy_pipe_{nullptr};
    std::atomic<PFN_vkCmdBindPipeline>         real_cmd_bind_{nullptr};
};

} // namespace orion::graphics
