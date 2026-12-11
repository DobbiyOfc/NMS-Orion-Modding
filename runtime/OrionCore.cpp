#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <atomic>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <deque>
#include <mutex>
#include <string>
#include <unordered_map>
#include <vector>

#if defined(_MSC_VER)
#pragma warning(push, 0)
#endif
#include "third_party/stb/stb_vorbis.c"
#undef L
#undef C
#undef R
#define MINIAUDIO_IMPLEMENTATION
#define MA_NO_ENCODING
#include "miniaudio.h"
#if defined(_MSC_VER)
#pragma warning(pop)
#endif

#include "native/memory/PointerValidator.h"
#include "native/memory/MemoryReader.h"
#include "native/game/GameReflection.h"
#include "native/events/EventQueue.h"
#include "native/diagnostics/RuntimeHealth.h"
#include "native/reflection/CacheLoader.h"
#include "native/reflection/OrionOffsetsConfig.h"
#include "native/api_contract/LiveOrionApiV1.h"
#include "native/luau/OrionLuauHost.h"
#include "native/microkernel/Microkernel.h"
#include "native/memory/DynamicArrayPatcher.h"
#include "native/graphics/VulkanHook.h"
#include "native/graphics/VulkanOverlay.h"
#include "native/diagnostics/ResourceTraceHook.h"
#include "native/diagnostics/CrashGuard.h"
#include "native/diagnostics/ModHealthReport.h"
#include "native/core/InlineDetour.h"

// ============================================================================
// Dynamic Runtime RVAs (Auto-Resolved via AOB Scanner in Orion_Init!)
// Survives Steam NMS.exe updates automatically; fails safely if signature changes.
// ============================================================================
static uintptr_t g_rva_tk_alloc                 = 0;
static uintptr_t g_rva_ngui_layer_ctor          = 0;
static uintptr_t g_rva_ngui_load_from_metadata  = 0;
static uintptr_t g_rva_ngui_element_render      = 0; // cGcNGuiLayer::Render (vtable[0])
static uintptr_t g_rva_ngui_find_element_rec    = 0;
static uintptr_t g_rva_tk_hashed_ngui_element   = 0;
static uintptr_t g_rva_input_mgr_update         = 0;
static uintptr_t g_rva_input_mgr_helper_call    = 0;
static uintptr_t g_rva_get_window_holder        = 0;
static uintptr_t g_rva_glfw_set_input_mode      = 0;
static uintptr_t g_rva_glfw_set_cursor_pos      = 0;
static uintptr_t g_rva_frontend_update_render   = 0;
static uintptr_t g_rva_simple_interact_do_action = 0;
static uintptr_t g_rva_ship_mesh_refresh        = 0;
static uintptr_t g_rva_award_units              = 0;
static uintptr_t g_rva_award_nanites            = 0;
static uintptr_t g_rva_gapplication             = 0;
static uintptr_t g_off_player_env               = 0;
static uintptr_t g_off_pe_location              = 0x474;
static uintptr_t g_off_player_state             = 0;
static uintptr_t g_off_ps_units                 = 0x89C;
static uintptr_t g_off_ps_nanites               = 0x8A0;
static uintptr_t g_off_ps_health                = 0;
static uintptr_t g_off_ps_shield                = 0;
static uintptr_t g_off_ps_quicksilver           = 0;
static uintptr_t g_off_wanted_level             = 0;
static uintptr_t g_off_space_combat             = 0;
static uintptr_t g_off_space_battle             = 0;
static uintptr_t g_off_solar_system             = 0;
static uintptr_t g_off_solar_cur_planet         = 0;
static uintptr_t g_off_solar_planet_count       = 0;
static uintptr_t g_off_planet_stride            = 0;
static uintptr_t g_off_planet_biome             = 0;
static uintptr_t g_off_planet_sub_biome         = 0;
static uintptr_t g_off_solar_is_storm           = 0x524780;
static uintptr_t g_off_gapp_storm_strength      = 0x57A5AC;
static uintptr_t g_off_gapp_player_pos          = 0x72D1F0;
static uintptr_t g_off_planet_buildings_count   = 0x69DC;
static uintptr_t g_off_planet_buildings_ptr     = 0x69E0;
static uintptr_t g_off_ship_refresh_flag        = 0;
static uintptr_t g_off_user_settings            = 0x30E9F8;
static uintptr_t g_off_us_music_vol             = 0x6D08;
static uintptr_t g_off_us_sfx_vol               = 0x6D24;
static uintptr_t g_off_us_voice_vol             = 0x6D50;
static uintptr_t g_off_camera_mgr               = 0;
static uintptr_t g_off_cam_buf_flag             = 0x330;
static uintptr_t g_off_cam_mat0                 = 0x130;
static uintptr_t g_off_cam_mat1                 = 0x230;
static uintptr_t g_off_player_mgr               = 0;
static uintptr_t g_off_player_weapon            = 0;
static uintptr_t g_off_wpn_mode                 = 0x2440;
static uintptr_t g_off_wpn_val1                 = 0x2450;
static uintptr_t g_off_wpn_val2                 = 0x2460;
static uintptr_t g_off_wpn_slot                 = 0x0F74;
static uintptr_t g_nms_base_cached              = 0;
static orion::diagnostics::ExecutableFingerprint g_exe_fp{};
static orion::events::EventQueue g_event_queue_v2(256);
static orion::microkernel::MainThreadDispatcher g_main_dispatcher;
static std::mutex g_dyn_hook_mtx;
static orion::microkernel::DynamicHookSlot g_dyn_hooks[orion::microkernel::MAX_DYNAMIC_HOOKS]{};
static orion::memory::DynamicArrayPatcher g_dyn_array_patcher;

static uintptr_t ScanAOB(const uint8_t* base, size_t size, const int16_t* pat, size_t pat_len, size_t start_off = 0) {
    if (!base || pat_len == 0 || size < pat_len) return 0;
    for (size_t i = start_off; i + pat_len <= size; ++i) {
        bool ok = true;
        for (size_t j = 0; j < pat_len; ++j) {
            if (pat[j] >= 0 && base[i + j] != static_cast<uint8_t>(pat[j])) {
                ok = false;
                break;
            }
        }
        if (ok) return i;
    }
    return 0;
}

static bool GetSectionByName(uintptr_t nms_base, const char* name, const uint8_t*& out_ptr, size_t& out_size, uintptr_t& out_rva) {
    auto* dos = reinterpret_cast<const IMAGE_DOS_HEADER*>(nms_base);
    if (!dos || dos->e_magic != IMAGE_DOS_SIGNATURE) return false;
    auto* nt = reinterpret_cast<const IMAGE_NT_HEADERS64*>(nms_base + dos->e_lfanew);
    if (!nt || nt->Signature != IMAGE_NT_SIGNATURE) return false;
    auto* sec = IMAGE_FIRST_SECTION(nt);
    size_t nlen = std::strlen(name);
    for (WORD i = 0; i < nt->FileHeader.NumberOfSections; ++i) {
        if (std::strncmp(reinterpret_cast<const char*>(sec[i].Name), name, 8) == 0 &&
            (nlen == 8 || sec[i].Name[nlen] == '\0')) {
            out_rva = sec[i].VirtualAddress;
            out_ptr = reinterpret_cast<const uint8_t*>(nms_base + out_rva);
            out_size = sec[i].Misc.VirtualSize;
            return true;
        }
    }
    return false;
}

static bool GetTextSection(uintptr_t nms_base, const uint8_t*& out_ptr, size_t& out_size, uintptr_t& out_rva) {
    return GetSectionByName(nms_base, ".text", out_ptr, out_size, out_rva);
}

static uintptr_t FindRttiVTableRva(uintptr_t nms_base, const char* mangled_name) {
    const uint8_t* rdata = nullptr; size_t rdata_sz = 0; uintptr_t rdata_rva = 0;
    const uint8_t* data  = nullptr; size_t data_sz  = 0; uintptr_t data_rva  = 0;
    if (!GetSectionByName(nms_base, ".rdata", rdata, rdata_sz, rdata_rva)) return 0;
    GetSectionByName(nms_base, ".data", data, data_sz, data_rva);

    size_t mlen = std::strlen(mangled_name) + 1; // include null terminator
    auto find_td = [&](const uint8_t* buf, size_t sz, uintptr_t base_rva) -> uintptr_t {
        if (!buf || sz <= mlen + 0x10) return 0;
        for (size_t i = 0x10; i + mlen <= sz; ++i) {
            if (buf[i] == static_cast<uint8_t>(mangled_name[0]) &&
                std::memcmp(buf + i, mangled_name, mlen) == 0) {
                return base_rva + i - 0x10;
            }
        }
        return 0;
    };
    uintptr_t td_rva = find_td(data, data_sz, data_rva);
    if (!td_rva) td_rva = find_td(rdata, rdata_sz, rdata_rva);
    if (!td_rva) return 0;

    uint32_t td_u32 = static_cast<uint32_t>(td_rva);
    for (size_t q = 0x0C; q + 4 <= rdata_sz; q += 4) {
        if (*reinterpret_cast<const uint32_t*>(rdata + q) == td_u32) {
            uint32_t sig = *reinterpret_cast<const uint32_t*>(rdata + q - 0x0C);
            uint32_t off = *reinterpret_cast<const uint32_t*>(rdata + q - 0x08);
            uint32_t cd  = *reinterpret_cast<const uint32_t*>(rdata + q - 0x04);
            if (sig == 1 && off == 0 && cd == 0) {
                uint64_t col_va = static_cast<uint64_t>(nms_base + rdata_rva + (q - 0x0C));
                for (size_t vp = 0; vp + 16 <= rdata_sz; vp += 8) {
                    if (*reinterpret_cast<const uint64_t*>(rdata + vp) == col_va) {
                        return rdata_rva + vp + 8;
                    }
                }
            }
        }
    }
    return 0;
}

static bool ResolveMetaFieldOffset(uintptr_t nms_base, const char* cls_name, const char* field_name, size_t& out_off, uint32_t* out_cls_size = nullptr) {
    const uint8_t* rdata = nullptr; size_t rdata_sz = 0; uintptr_t rdata_rva = 0;
    const uint8_t* data  = nullptr; size_t data_sz  = 0; uintptr_t data_rva  = 0;
    if (!GetSectionByName(nms_base, ".rdata", rdata, rdata_sz, rdata_rva)) return false;
    GetSectionByName(nms_base, ".data", data, data_sz, data_rva);

    auto read_cstr = [&](uint64_t va) -> const char* {
        if (va <= nms_base) return nullptr;
        uintptr_t rva = static_cast<uintptr_t>(va - nms_base);
        const uint8_t* p = nullptr;
        size_t avail = 0;
        if (rva >= rdata_rva && rva < rdata_rva + rdata_sz) {
            p = rdata + (rva - rdata_rva);
            avail = (rdata_rva + rdata_sz) - rva;
        } else if (data && rva >= data_rva && rva < data_rva + data_sz) {
            p = data + (rva - data_rva);
            avail = (data_rva + data_sz) - rva;
        } else {
            return nullptr;
        }
        size_t max_len = avail < 128 ? avail : 128;
        for (size_t i = 0; i < max_len; ++i) {
            if (p[i] == 0) return i > 0 ? reinterpret_cast<const char*>(p) : nullptr;
        }
        return nullptr;
    };

    for (size_t pos = 0; pos + 0x28 <= rdata_sz; pos += 8) {
        uint64_t name_va    = *reinterpret_cast<const uint64_t*>(rdata + pos);
        uint64_t name_hash  = *reinterpret_cast<const uint64_t*>(rdata + pos + 8);
        uint64_t members_va = *reinterpret_cast<const uint64_t*>(rdata + pos + 24);
        uint32_t num_mem    = *reinterpret_cast<const uint32_t*>(rdata + pos + 32);
        uint32_t cls_size   = *reinterpret_cast<const uint32_t*>(rdata + pos + 36);
        if (name_hash == 0 || num_mem == 0 || num_mem > 2000 || cls_size > 0x100000) continue;
        const char* cname = read_cstr(name_va);
        if (!cname || std::strcmp(cname, cls_name) != 0) continue;

        if (members_va <= nms_base) continue;
        uintptr_t mrva = static_cast<uintptr_t>(members_va - nms_base);
        const uint8_t* mbuf = nullptr;
        size_t mavail = 0;
        if (mrva >= rdata_rva && mrva < rdata_rva + rdata_sz) {
            mbuf = rdata + (mrva - rdata_rva);
            mavail = (rdata_rva + rdata_sz) - mrva;
        } else if (data && mrva >= data_rva && mrva < data_rva + data_sz) {
            mbuf = data + (mrva - data_rva);
            mavail = (data_rva + data_sz) - mrva;
        } else {
            continue;
        }
        if (mavail < static_cast<size_t>(num_mem) * 0x58) continue;

        // Detect V1 (0x60 stride, +0x10 category string) vs V2 (0x58 stride)
        bool is_v1 = false;
        if (mavail >= 0x60) {
            const char* cat = read_cstr(*reinterpret_cast<const uint64_t*>(mbuf + 0x10));
            if (cat && cat[0] >= 32 && cat[0] < 127) {
                if (num_mem == 1 || (mavail >= 0x68 && read_cstr(*reinterpret_cast<const uint64_t*>(mbuf + 0x60)) != nullptr)) {
                    is_v1 = true;
                }
            }
        }
        size_t stride = is_v1 ? 0x60 : 0x58;
        if (mavail < static_cast<size_t>(num_mem) * stride) { is_v1 = false; stride = 0x58; }

        if (out_cls_size) *out_cls_size = cls_size;
        for (uint32_t i = 0; i < num_mem; ++i) {
            const uint8_t* m = mbuf + i * stride;
            const char* mname = read_cstr(*reinterpret_cast<const uint64_t*>(m));
            if (mname && std::strcmp(mname, field_name) == 0) {
                // cTkMetaDataMember layout:
                //   V2 (stride 0x58): +0x00 name, +0x08 hash, +0x10 type, +0x14 size, +0x18 count, +0x1C offset
                //   V1 (stride 0x60): +0x00 name, +0x08 hash, +0x10 category, +0x18 type, +0x1C size, +0x20 count, +0x24 offset
                uint32_t m_offset = is_v1
                    ? *reinterpret_cast<const uint32_t*>(m + 0x24)
                    : *reinterpret_cast<const uint32_t*>(m + 0x1C);
                if (m_offset < cls_size) {
                    out_off = m_offset;
                    return true;
                }
                return false;
            }
        }
        return false;
    }
    return false;
}

static size_t g_off_input_lock_camera           = 0x2C;
static size_t g_off_input_cursor_x              = 0x2E0;
static size_t g_off_input_cursor_y              = 0x2F0;
static size_t g_off_input_use_os_cursor         = 0x3B0;
static size_t g_off_input_capture_mouse         = 0x3B1;
static size_t g_off_input_cursor_dirty          = 0x3B2;
static size_t g_off_frontend_state              = 0x1C588;

static size_t g_size_cgcnguilayer               = 0x168;
static size_t g_off_element_data                = 0x48;
static size_t g_off_element_layout_event        = 0x52;
static size_t g_off_element_data_pos_x          = 0x2C;
static size_t g_off_element_data_pos_y          = 0x30;
static size_t g_off_element_data_width          = 0x34;
static size_t g_off_element_data_height         = 0x38;
static size_t g_off_element_data_forced_style   = 0x5C;
static size_t g_off_element_data_is_hidden      = 0x61;
static size_t g_off_layer_mp_layer_data         = 0x148;
static size_t g_off_layer_data_filename         = 0x78;
static size_t g_off_text_mp_text_data           = 0x188;
static size_t g_off_text_data_text_vstr         = 0x88;

static void ResolveAllRVAsDynamic(uintptr_t nms_base) {
    const uint8_t* text = nullptr;
    size_t text_sz = 0;
    uintptr_t text_rva = 0;
    if (!GetTextSection(nms_base, text, text_sz, text_rva)) return;
    g_exe_fp = orion::diagnostics::CaptureExecutableFingerprint(nms_base, text, text_sz);

    // 0. Adaptive Runtime v5.0: Load MODS/orion_offsets.ini (version-matched) and verified cache
    auto& ext_cfg = orion::reflection::OffsetsConfig::Instance();
    ext_cfg.LoadFromModsOrAdjacent(g_exe_fp.pe_timestamp);

    auto adaptive_cache = orion::reflection::LoadVerifiedAdaptiveCache(g_exe_fp.pe_timestamp, g_exe_fp.text_hash);
    if (adaptive_cache.matched_executable) {
        adaptive_cache.GetHookRVA("NGuiLoadFromMetadata", g_rva_ngui_load_from_metadata);
        adaptive_cache.GetHookRVA("FrontendUpdateRender", g_rva_frontend_update_render);
        adaptive_cache.GetHookRVA("SimpleInteract_DoAction", g_rva_simple_interact_do_action);
        adaptive_cache.GetHookRVA("ShipOwnership_UpdateMeshRefresh", g_rva_ship_mesh_refresh);
        adaptive_cache.GetReadRVA("gApplication", g_rva_gapplication);
        adaptive_cache.GetOffset("gapp_player_env", g_off_player_env);
        adaptive_cache.GetOffset("pe_location", g_off_pe_location);
        adaptive_cache.GetOffset("gapp_player_state", g_off_player_state);
        adaptive_cache.GetOffset("ps_units", g_off_ps_units);
        adaptive_cache.GetOffset("ps_nanites", g_off_ps_nanites);
        adaptive_cache.GetOffset("ship_refresh_flag", g_off_ship_refresh_flag);
        adaptive_cache.GetOffset("gapp_user_settings", g_off_user_settings);
        adaptive_cache.GetOffset("us_music_vol", g_off_us_music_vol);
        adaptive_cache.GetOffset("us_sfx_vol", g_off_us_sfx_vol);
        adaptive_cache.GetOffset("us_voice_vol", g_off_us_voice_vol);
    }

    auto find_rva = [&](const std::initializer_list<int16_t>& pat, size_t start_off = 0) -> uintptr_t {
        std::vector<int16_t> v(pat);
        uintptr_t off = ScanAOB(text, text_sz, v.data(), v.size(), start_off);
        return off ? (text_rva + off) : 0;
    };
    auto find_rva_cfg = [&](const char* cfg_key, const std::initializer_list<int16_t>& default_pat, size_t start_off = 0) -> uintptr_t {
        std::vector<int16_t> custom;
        if (ext_cfg.GetAOB(cfg_key, custom)) {
            uintptr_t off = ScanAOB(text, text_sz, custom.data(), custom.size(), start_off);
            if (off) return text_rva + off;
        }
        return find_rva(default_pat, start_off);
    };

    // 1. Core cGcNGuiLayer + cGcFrontendManager patterns (orion_offsets.ini [AOB] -> built-in fallback)
    if (!g_rva_ngui_layer_ctor)           g_rva_ngui_layer_ctor           = find_rva_cfg("ngui_layer_ctor", {0x48,0x89,0x5C,0x24,-1,0x48,0x89,0x6C,0x24,-1,0x48,0x89,0x74,0x24,-1,0x57,0x48,0x83,0xEC,-1,0x48,0x8B,0xF9,0xE8});
    if (!g_rva_ngui_load_from_metadata)   g_rva_ngui_load_from_metadata   = find_rva_cfg("ngui_load_from_metadata", {0x48,0x8B,0xC4,0x53,0x48,0x81,0xEC,-1,-1,-1,-1,0x48,0x89,0x78,-1,0x4C,0x8B,0xD2});
    if (!g_rva_ngui_find_element_rec)     g_rva_ngui_find_element_rec     = find_rva_cfg("ngui_find_element_rec", {0x40,0x55,0x57,0x41,0x57,0x48,0x83,0xEC,-1,0x4C,0x8B,0x89});
    if (!g_rva_tk_hashed_ngui_element)    g_rva_tk_hashed_ngui_element    = find_rva_cfg("tk_hashed_ngui_element", {0x4C,0x8B,0xD9,0x45,0x8B,0xD0});
    if (!g_rva_frontend_update_render)    g_rva_frontend_update_render    = find_rva_cfg("frontend_update_render", {0x48,0x8B,0xC4,0x48,0x89,0x58,-1,0x55,0x56,0x57,0x41,0x54,0x41,0x55,0x41,0x56,0x41,0x57,0x48,0x8D,0xA8,-1,-1,-1,-1,0x48,0x81,0xEC,-1,-1,-1,-1,0x44,0x0F,0x29,0x90});
    if (!g_rva_simple_interact_do_action) g_rva_simple_interact_do_action = find_rva_cfg("simple_interact_do_action", {0x48,0x8B,0xC4,0x48,0x89,0x48,-1,0x55,0x41,0x56,0x48,0x8D,0xA8,-1,-1,-1,-1,0x48,0x81,0xEC,-1,-1,-1,-1,0x48,0x89,0x58,-1,0x4C,0x8B,0xF1});
    if (!g_rva_ship_mesh_refresh) {
        g_rva_ship_mesh_refresh = find_rva_cfg("ship_mesh_refresh", {0x48,0x89,0x5C,0x24,-1,0x48,0x89,0x74,0x24,-1,0x55,0x57,0x41,0x54,0x41,0x56,0x41,0x57,0x48,0x8D,0x6C,0x24,-1,0x48,0x81,0xEC,-1,-1,-1,-1,0x45,0x33,0xE4,0x48,0x8B,0xF1,0x44,0x38,0xA1});
        if (!g_rva_ship_mesh_refresh) {
            uintptr_t hit = find_rva({0x45,0x33,0xE4,0x48,0x8B,-1,0x44,0x38,-1,-1,-1,0x00,0x00,0x0F,0x84,-1,-1,-1,-1,0x44,0x39});
            if (hit) {
                const uint8_t* ph = reinterpret_cast<const uint8_t*>(nms_base + hit);
                for (size_t back = 0x10; back < 0x80; ++back) {
                    if (ph[-static_cast<ptrdiff_t>(back) - 2] == 0xCC && ph[-static_cast<ptrdiff_t>(back) - 1] == 0xCC) {
                        g_rva_ship_mesh_refresh = hit - back;
                        break;
                    }
                }
            }
        }
    }
    if (g_rva_ship_mesh_refresh && !g_off_ship_refresh_flag) {
        const uint8_t* ps = reinterpret_cast<const uint8_t*>(nms_base + g_rva_ship_mesh_refresh);
        for (size_t i = 0; i + 7 < 96; ++i) {
            if (ps[i] == 0x44 && ps[i + 1] == 0x38 && (ps[i + 2] == 0xA1 || ps[i + 2] == 0xA9 || ps[i + 2] == 0xB1)) {
                g_off_ship_refresh_flag = *reinterpret_cast<const uint32_t*>(ps + i + 3);
                break;
            }
        }
    }

    // 1b. Dynamically resolve gApplication + cGcPlayerEnvironment offset via cGcPlayerEnvironment::IsOnPlanet
    auto derive_gapp_member = [&](uintptr_t target_rva, uintptr_t& out_gapp, uintptr_t& out_off) {
        if (!target_rva) return;
        for (size_t i = 14; i + 5 < text_sz; ++i) {
            if (text[i] == 0xE8) {
                int32_t rel = *reinterpret_cast<const int32_t*>(text + i + 1);
                uintptr_t tgt = text_rva + i + 5 + rel;
                if (tgt == target_rva &&
                    text[i - 7] == 0x48 && text[i - 6] == 0x81 && text[i - 5] == 0xC1 &&
                    text[i - 14] == 0x48 && text[i - 13] == 0x8B && text[i - 12] == 0x0D) {
                    int32_t gdisp = *reinterpret_cast<const int32_t*>(text + i - 11);
                    out_gapp = (text_rva + i - 7) + gdisp;
                    out_off  = *reinterpret_cast<const uint32_t*>(text + i - 4);
                    return;
                }
            }
        }
    };
    uintptr_t rva_is_on_planet = find_rva({0x8B,0x81,-1,-1,0x00,0x00,0x83,0xF8,0x03,0x74,0x0B,0x83,0xC0,0xFC,0x83,0xF8,0x04,0x76,0x03,0x32,0xC0,0xC3,0xB0,0x01,0xC3});
    if (!rva_is_on_planet) {
        // 2023-2025 compiler layout: mov eax,[rcx+disp]; sub eax,3; cmp eax,5; setbe al; ret
        size_t pos = 0;
        const int16_t pat_v1[] = {0x8B,0x81,-1,-1,0x00,0x00,0x83,0xE8,0x03,0x83,0xF8,-1,0x0F,0x96,0xC0,0xC3};
        while (pos < text_sz) {
            uintptr_t off = ScanAOB(text, text_sz, pat_v1, sizeof(pat_v1)/sizeof(pat_v1[0]), pos);
            if (!off) break;
            uintptr_t cand = text_rva + off;
            uintptr_t g_tmp = 0, pe_tmp = 0;
            derive_gapp_member(cand, g_tmp, pe_tmp);
            if (g_tmp && pe_tmp >= 0x10000) {
                rva_is_on_planet = cand;
                break;
            }
            pos = off + 1;
        }
    }
    if (rva_is_on_planet) {
        const uint8_t* fn = reinterpret_cast<const uint8_t*>(nms_base + rva_is_on_planet);
        g_off_pe_location = *reinterpret_cast<const uint32_t*>(fn + 2);
        derive_gapp_member(rva_is_on_planet, g_rva_gapplication, g_off_player_env);
    }

    // 1c. Dynamically resolve cGcPlayerState offset + muUnits + muNanites from AwardUnits / AwardNanites
    uintptr_t rva_award_units = find_rva({0x48,0x89,0x5C,0x24,-1,0x57,0x48,0x83,0xEC,-1,0x44,0x8B,0x81,-1,-1,-1,-1,0x48,0x8B,0xD9,0x66,0x0F,0x6F,0x05,-1,-1,-1,-1,0x41,0x8B,0xC0,0xF7,0xD0,0x48,0xC7,0x44,0x24,-1,-1,-1,-1,-1,0x3B,0xD0,0x8B,0xFA,0xF3,0x0F,0x7F,0x44,0x24,-1,0x0F,0x42,0xC2,0x45,0x33,0xC9,0x44,0x03,0xC0,0x48,0x8D,0x54,0x24,-1,0x44,0x89,0x81,-1,-1,-1,-1,0x48,0x8B,0x0D,-1,-1,-1,-1,0x48,0x81,0xC1,-1,-1,-1,-1,0xE8,-1,-1,-1,-1,0x85,0xFF,0x7E,-1,0x48,0x8B,0x0D});
    uintptr_t rva_award_nanites = find_rva({0x48,0x89,0x5C,0x24,-1,0x57,0x48,0x83,0xEC,-1,0x44,0x8B,0x81,-1,-1,-1,-1,0x48,0x8B,0xD9,0x66,0x0F,0x6F,0x05,-1,-1,-1,-1,0x41,0x8B,0xC0,0xF7,0xD0,0x48,0xC7,0x44,0x24,-1,-1,-1,-1,-1,0x3B,0xD0,0x8B,0xFA,0xF3,0x0F,0x7F,0x44,0x24,-1,0x0F,0x42,0xC2,0x45,0x33,0xC9,0x44,0x03,0xC0,0x48,0x8D,0x54,0x24,-1,0x44,0x89,0x81,-1,-1,-1,-1,0x48,0x8B,0x0D,-1,-1,-1,-1,0x48,0x81,0xC1,-1,-1,-1,-1,0xE8,-1,-1,-1,-1,0x85,0xFF,0x7E,-1,0x4C,0x8B,0x15});
    if (rva_award_units) {
        g_rva_award_units = rva_award_units;
        g_off_ps_units = *reinterpret_cast<const uint32_t*>(nms_base + rva_award_units + 13);
    }
    if (rva_award_nanites) {
        g_rva_award_nanites = rva_award_nanites;
        g_off_ps_nanites = *reinterpret_cast<const uint32_t*>(nms_base + rva_award_nanites + 13);
        uintptr_t g_tmp = 0;
        derive_gapp_member(rva_award_nanites, g_tmp, g_off_player_state);
        if (g_tmp && !g_rva_gapplication) g_rva_gapplication = g_tmp;
    }

    // 1d. Dynamically resolve cGcUserSettingsData offset in cGcApplication + MusicVolume/SfxVolume/VoiceVolume
    uintptr_t rva_audio_opts = find_rva({
        0x48,0x8B,0x35,-1,-1,-1,-1,
        0x48,0x8D,0x15,-1,-1,-1,-1,
        0x41,0xB8,0x03,0x00,0x00,0x00,
        0x0F,0x29,0xBC,0x24,-1,-1,-1,-1,
        0x48,0x81,0xC6,-1,-1,-1,-1,
        0x48,0x8B,0xD9,
        0xE8,-1,-1,-1,-1,
        0x44,0x8B,0x8E,-1,-1,-1,-1
    });
    if (rva_audio_opts) {
        const uint8_t* fn = reinterpret_cast<const uint8_t*>(nms_base + rva_audio_opts);
        uint32_t us_off = *reinterpret_cast<const uint32_t*>(fn + 31);
        uint32_t mv_off = *reinterpret_cast<const uint32_t*>(fn + 46);
        if (us_off >= 0x10000 && us_off < 0x10000000) g_off_user_settings = us_off;
        if (mv_off >= 0x100 && mv_off < 0x20000) {
            g_off_us_music_vol = mv_off;
            g_off_us_sfx_vol   = mv_off + 0x1C; // verified: 0x6D08 + 0x1C = 0x6D24
            g_off_us_voice_vol = mv_off + 0x48; // verified: 0x6D08 + 0x48 = 0x6D50
        }
        if (!g_rva_gapplication) {
            int32_t disp = *reinterpret_cast<const int32_t*>(fn + 3);
            g_rva_gapplication = rva_audio_opts + 7 + disp;
        }
    }

    // 2. Derive cGcNGuiLayer::Render (vtable[0]) directly via MSVC RTTI .?AVcGcNGuiLayer@@ (fallback: ctor LEA)
    if (!g_rva_ngui_element_render) {
        uintptr_t ngui_vt = FindRttiVTableRva(nms_base, ".?AVcGcNGuiLayer@@");
        if (ngui_vt && orion::memory::IsReadableRegion(nms_base + ngui_vt, 8)) {
            uint64_t slot0_va = *reinterpret_cast<const uint64_t*>(nms_base + ngui_vt);
            if (slot0_va > nms_base && (slot0_va - nms_base) < text_rva + text_sz) {
                g_rva_ngui_element_render = static_cast<uintptr_t>(slot0_va - nms_base);
            }
        }
    }
    if (!g_rva_ngui_element_render && g_rva_ngui_layer_ctor) {
        const uint8_t* p = reinterpret_cast<const uint8_t*>(nms_base + g_rva_ngui_layer_ctor);
        for (size_t i = 0; i + 7 < 96; ++i) {
            if (p[i] == 0x48 && p[i + 1] == 0x8D && p[i + 2] == 0x0D) {
                int32_t disp = *reinterpret_cast<const int32_t*>(p + i + 3);
                uintptr_t vt_rva = g_rva_ngui_layer_ctor + i + 7 + disp;
                if (orion::memory::IsReadableRegion(nms_base + vt_rva, 8)) {
                    uint64_t slot0_va = *reinterpret_cast<const uint64_t*>(nms_base + vt_rva);
                    if (slot0_va > nms_base && (slot0_va - nms_base) < text_rva + text_sz) {
                        g_rva_ngui_element_render = static_cast<uintptr_t>(slot0_va - nms_base);
                        break;
                    }
                }
            }
        }
    }

    // 2b. Dynamically resolve cGcCameraManager, cGcPlayer, and cGcPlayerWeapon offsets via RTTI -> ctor -> caller + VTable
    {
        orion::game::RuntimeOffsets resolved{};
        orion::game::ResolveLiveGameOffsets(nms_base, text, text_sz, text_rva, FindRttiVTableRva, resolved);
        g_off_camera_mgr    = resolved.camera_mgr;
        g_off_cam_buf_flag  = resolved.cam_buf_flag;
        g_off_cam_mat0      = resolved.cam_mat0;
        g_off_cam_mat1      = resolved.cam_mat1;
        g_off_player_mgr    = resolved.player_mgr;
        g_off_player_weapon = resolved.player_weapon;
        g_off_wpn_mode      = resolved.wpn_mode;
        g_off_wpn_val1      = resolved.wpn_val1;
        g_off_wpn_val2      = resolved.wpn_val2;
        g_off_wpn_slot      = resolved.wpn_slot;
    }

    // 2c. Derive player health/shield/quicksilver directly from dynamic AwardUnits/AwardNanites offsets
    if (g_off_ps_units > 0x20) {
        g_off_ps_shield = g_off_ps_units - 0x0C;
        g_off_ps_health = g_off_ps_units - 0x08;
    }
    if (g_off_ps_nanites > 0x20) {
        g_off_ps_quicksilver = g_off_ps_nanites + 4;
    }

    // 2d. Dynamically resolve SolarSystem + Planet Biome offsets via AOB
    {
        uintptr_t rva_solar = find_rva({
            0x4C,0x8B,0x88,-1,-1,-1,-1,
            0x41,0x8B,0x81,-1,-1,-1,-1,
            0x41,0x8B,0x91,-1,-1,-1,-1,
            0xFF,0xCA,0x85,0xC0,0x0F,0x4F,0xC8,0x3B,0xCA,0x0F,0x4C,0xD1,0x48,0x63,0xC2,
            0x48,0x69,0xC8,-1,-1,-1,-1,
            0x42,0x8B,0x94,0x09,-1,-1,-1,-1,
            0x42,0x8B,0x84,0x09,-1,-1,-1,-1
        });
        if (rva_solar) {
            const uint8_t* fn = reinterpret_cast<const uint8_t*>(nms_base + rva_solar);
            g_off_solar_system       = *reinterpret_cast<const uint32_t*>(fn + 3);
            g_off_solar_cur_planet   = *reinterpret_cast<const uint32_t*>(fn + 10);
            g_off_solar_planet_count = *reinterpret_cast<const uint32_t*>(fn + 17);
            g_off_planet_stride      = *reinterpret_cast<const uint32_t*>(fn + 39);
            g_off_planet_sub_biome   = *reinterpret_cast<const uint32_t*>(fn + 47);
            g_off_planet_biome       = *reinterpret_cast<const uint32_t*>(fn + 55);
        }

        // 2d-bis. Dynamically resolve SolarSystem storm flag + Environment storm strength
        uintptr_t rva_storm = find_rva({
            0x48,0x8B,0x81,-1,-1,-1,0x00,
            0x80,0xB8,-1,-1,-1,0x00,0x00,
            0x0F,0x84,-1,-1,-1,-1,
            0xF3,0x0F,0x10,0x81,-1,-1,-1,0x00
        });
        if (rva_storm) {
            const uint8_t* fn = reinterpret_cast<const uint8_t*>(nms_base + rva_storm);
            uint32_t ss_off = *reinterpret_cast<const uint32_t*>(fn + 3);
            uint32_t st_off = *reinterpret_cast<const uint32_t*>(fn + 9);
            uint32_t str_off = *reinterpret_cast<const uint32_t*>(fn + 24);
            if (!g_off_solar_system && ss_off >= 0x10000) g_off_solar_system = ss_off;
            if (st_off >= 0x10000) g_off_solar_is_storm = st_off;
            if (str_off >= 0x10000) g_off_gapp_storm_strength = str_off;
        }

        // 2d-ter. Dynamically resolve Player world position offset from cGcGenericSectionConditionNearSettlement
        uintptr_t rva_settle = find_rva({
            0x48,0xB8,0x00,0x00,0x00,0x00,0xF0,0xFF,0x07,0x0E
        });
        if (rva_settle) {
            const uint8_t* fn = reinterpret_cast<const uint8_t*>(nms_base + rva_settle);
            if (fn[10] == 0x44 && fn[11] == 0x0F && fn[12] == 0x10 && fn[13] == 0x83) {
                uint32_t pos_off = *reinterpret_cast<const uint32_t*>(fn + 14);
                if (pos_off >= 0x10000) g_off_gapp_player_pos = pos_off;
            }
        }
    }

    // 2e. Dynamically resolve WantedLevel + SpaceBattle + SpaceCombat offsets via AOB
    {
        uintptr_t rva_wl = find_rva({
            0x81,0xC1,-1,-1,-1,-1,
            0xE8,-1,-1,-1,-1,
            0x45,0x84,0xF6,0x75,0x30,
            0x48,0x8B,0x0D,-1,-1,-1,-1,
            0x83,0xB9,-1,-1,-1,-1,0x03
        });
        if (rva_wl) {
            const uint8_t* fn = reinterpret_cast<const uint8_t*>(nms_base + rva_wl);
            g_off_space_battle = *reinterpret_cast<const uint32_t*>(fn + 2);
            g_off_wanted_level = *reinterpret_cast<const uint32_t*>(fn + 25);
        }

        uintptr_t rva_sc = find_rva({
            0x4C,0x8B,0x2D,-1,-1,-1,-1,
            0x4C,0x89,0x6D,0xB0,
            0x45,0x38,0xBD,-1,-1,-1,-1,
            0x0F,0x85
        });
        if (rva_sc) {
            const uint8_t* fn = reinterpret_cast<const uint8_t*>(nms_base + rva_sc);
            g_off_space_combat = *reinterpret_cast<const uint32_t*>(fn + 14);
        }
    }

    // 3. Derive TkAlloc dynamically: first E8 near-call into [72%..94%] of .text inside LoadFromMetadata
    if (g_rva_ngui_load_from_metadata) {
        const uint8_t* p = reinterpret_cast<const uint8_t*>(nms_base + g_rva_ngui_load_from_metadata);
        uintptr_t lo_alloc = (text_sz * 72ULL) / 100ULL;
        uintptr_t hi_alloc = (text_sz * 94ULL) / 100ULL;
        for (size_t i = 0; i + 5 < 0x500; ++i) {
            if (p[i] == 0xE8) {
                int32_t rel = *reinterpret_cast<const int32_t*>(p + i + 1);
                uintptr_t tgt = g_rva_ngui_load_from_metadata + i + 5 + rel;
                if (tgt >= lo_alloc && tgt <= hi_alloc) {
                    g_rva_tk_alloc = tgt;
                    break;
                }
            }
        }
    }

    // 4. Derive InputMgrUpdate + HelperCall + GetWindowHolder + glfwSetInputMode + glfwSetCursorPos
    // Search for mov r8d, 0x34003 (41 B8 03 40 03 00) in upper .text (> text_sz / 3)
    size_t search_start = (text_sz > 0x1000000) ? (text_sz / 3) : 0;
    uintptr_t hit_34003 = find_rva({0x41,0xB8,0x03,0x40,0x03,0x00}, search_start);
    if (hit_34003) {
        const uint8_t* p_hit = reinterpret_cast<const uint8_t*>(nms_base + hit_34003);
        // Walk backwards to CC CC padding to find exact function entry
        for (size_t back = 0x10; back < 0x300; ++back) {
            if (p_hit[-static_cast<ptrdiff_t>(back) - 2] == 0xCC &&
                p_hit[-static_cast<ptrdiff_t>(back) - 1] == 0xCC) {
                g_rva_input_mgr_update = hit_34003 - back;
                const uint8_t* fn = reinterpret_cast<const uint8_t*>(nms_base + g_rva_input_mgr_update);
                for (size_t k = 0; k < 64; ++k) {
                    if (fn[k] == 0xE8) {
                        int32_t rel = *reinterpret_cast<const int32_t*>(fn + k + 1);
                        uintptr_t tgt = g_rva_input_mgr_update + k + 5 + rel;
                        if (tgt >= text_rva && tgt < 0x500000) {
                            g_rva_input_mgr_helper_call = tgt;
                            break;
                        }
                    }
                }
                // Extract glfwSetInputMode right after 41 B8 03 40 03 00 ... E8
                for (size_t k = 6; k < 36; ++k) {
                    if (p_hit[k] == 0xE8) {
                        int32_t rel = *reinterpret_cast<const int32_t*>(p_hit + k + 1);
                        uintptr_t tgt = hit_34003 + k + 5 + rel;
                        if (tgt > text_sz / 4) {
                            g_rva_glfw_set_input_mode = tgt;
                            break;
                        }
                    }
                }
                // Extract glfwSetCursorPos (E8 right before 41 B8 03 40 03 00, within -28..-5 bytes)
                for (ptrdiff_t k = -5; k >= -28; --k) {
                    if (p_hit[k] == 0xE8) {
                        int32_t rel = *reinterpret_cast<const int32_t*>(p_hit + k + 1);
                        uintptr_t tgt = static_cast<uintptr_t>(static_cast<intptr_t>(hit_34003) + k + 5 + rel);
                        if (tgt != g_rva_glfw_set_input_mode && tgt > text_sz / 4) {
                            g_rva_glfw_set_cursor_pos = tgt;
                            break;
                        }
                    }
                }
                // Extract GetWindowHolder (first E8 right after 41 B8 03 40 03 00 + glfwSetInputMode)
                for (size_t k = 18; k < 56; ++k) {
                    if (p_hit[k] == 0xE8) {
                        int32_t rel = *reinterpret_cast<const int32_t*>(p_hit + k + 1);
                        uintptr_t tgt = hit_34003 + k + 5 + rel;
                        if (tgt >= text_rva && tgt < 0x500000) {
                            g_rva_get_window_holder = tgt;
                            break;
                        }
                    }
                }
                // Dynamically derive InputMgr struct offsets around hit_34003 (zero hardcoded offsets!)
                for (size_t k = 6; k < 40; ++k) {
                    if (p_hit[k] == 0xC6 && (p_hit[k + 1] & 0xC0) == 0x80 && p_hit[k + 6] == 0x00) {
                        g_off_input_cursor_dirty = *reinterpret_cast<const uint32_t*>(p_hit + k + 2);
                        break;
                    }
                }
                for (ptrdiff_t k = -5; k >= -56; --k) {
                    if (p_hit[k] == 0xF2 && p_hit[k + 1] == 0x0F && p_hit[k + 2] == 0x10) {
                        uint8_t modrm = p_hit[k + 3];
                        uint32_t disp = *reinterpret_cast<const uint32_t*>(p_hit + k + 4);
                        if ((modrm & 0x38) == 0x08) g_off_input_cursor_x = disp;      // xmm1
                        else if ((modrm & 0x38) == 0x10) g_off_input_cursor_y = disp; // xmm2
                    } else if (p_hit[k] == 0x80 && (p_hit[k + 1] & 0xF8) == 0x78 && p_hit[k + 3] == 0x00) {
                        g_off_input_lock_camera = p_hit[k + 2];
                    }
                }
                // Locate mov r8d, 0x34001 (GLFW_CURSOR_NORMAL) before hit_34003:
                //   cmp byte [reg+use_os_cursor], 0  appears just BEFORE 0x34001 (-84)
                //   cmp byte [reg+capture_mouse], 0  appears just AFTER  0x34001 (-60)
                ptrdiff_t pos_34001 = 0;
                for (ptrdiff_t k = -50; k >= -100; --k) {
                    if (p_hit[k] == 0x41 && p_hit[k + 1] == 0xB8 &&
                        p_hit[k + 2] == 0x01 && p_hit[k + 3] == 0x40 &&
                        p_hit[k + 4] == 0x03 && p_hit[k + 5] == 0x00) {
                        pos_34001 = k;
                        break;
                    }
                }
                if (pos_34001 != 0) {
                    for (ptrdiff_t k = pos_34001 - 7; k >= pos_34001 - 32; --k) {
                        if (p_hit[k] == 0x80 && (p_hit[k + 1] & 0xF8) == 0xB8 && p_hit[k + 6] == 0x00) {
                            g_off_input_use_os_cursor = *reinterpret_cast<const uint32_t*>(p_hit + k + 2);
                            break;
                        }
                    }
                    for (ptrdiff_t k = pos_34001 + 6; k <= pos_34001 + 24; ++k) {
                        if (p_hit[k] == 0x80 && (p_hit[k + 1] & 0xF8) == 0xB8 && p_hit[k + 6] == 0x00) {
                            g_off_input_capture_mouse = *reinterpret_cast<const uint32_t*>(p_hit + k + 2);
                            break;
                        }
                    }
                }
                break;
            }
        }
    }

    // 5. Fallback for FrontendUpdateRender: call immediately preceding `call GetWindowHolder` with `add rcx, disp32`
    if (!g_rva_frontend_update_render && g_rva_get_window_holder) {
        for (size_t i = 24; i + 5 < text_sz; ++i) {
            if (text[i] == 0xE8) {
                int32_t rel = *reinterpret_cast<const int32_t*>(text + i + 1);
                uintptr_t tgt = text_rva + i + 5 + rel;
                if (tgt == g_rva_get_window_holder && text[i - 5] == 0xE8) {
                    int32_t prel = *reinterpret_cast<const int32_t*>(text + i - 4);
                    uintptr_t prev_tgt = (text_rva + i - 5) + 5 + prel;
                    if (prev_tgt > 0x400000) {
                        bool has_add_rcx = false;
                        for (size_t b = i - 24; b + 3 <= i - 5; ++b) {
                            if (text[b] == 0x48 && text[b + 1] == 0x81 && text[b + 2] == 0xC1) {
                                has_add_rcx = true;
                                break;
                            }
                        }
                        if (has_add_rcx) {
                            g_rva_frontend_update_render = prev_tgt;
                            break;
                        }
                    }
                }
            }
        }
    }

    // 6. Dynamically resolve NGui metadata offsets directly from NMS.exe cTkMetaDataClass in RAM!
    uint32_t layer_data_sz = 0;
    size_t layout_off = 0, tmp_off = 0;
    if (ResolveMetaFieldOffset(nms_base, "cGcNGuiElementData", "Is Hidden", tmp_off))    g_off_element_data_is_hidden = tmp_off;
    if (ResolveMetaFieldOffset(nms_base, "cGcNGuiElementData", "ForcedStyle", tmp_off))  g_off_element_data_forced_style = tmp_off;
    if (ResolveMetaFieldOffset(nms_base, "cGcNGuiElementData", "Layout", layout_off)) {
        if (ResolveMetaFieldOffset(nms_base, "cGcNGuiLayoutData", "Position X", tmp_off)) g_off_element_data_pos_x = layout_off + tmp_off;
        if (ResolveMetaFieldOffset(nms_base, "cGcNGuiLayoutData", "Position Y", tmp_off)) g_off_element_data_pos_y = layout_off + tmp_off;
        if (ResolveMetaFieldOffset(nms_base, "cGcNGuiLayoutData", "Width", tmp_off))      g_off_element_data_width = layout_off + tmp_off;
        if (ResolveMetaFieldOffset(nms_base, "cGcNGuiLayoutData", "Height", tmp_off))     g_off_element_data_height = layout_off + tmp_off;
    }
    if (ResolveMetaFieldOffset(nms_base, "cGcNGuiLayerData", "DataFilename", tmp_off, &layer_data_sz)) g_off_layer_data_filename = tmp_off;
    if (ResolveMetaFieldOffset(nms_base, "cGcNGuiTextData", "Text", tmp_off))            g_off_text_data_text_vstr = tmp_off;

    // Derive g_off_layer_mp_layer_data from cGcNGuiLayer::~cGcNGuiLayer (`mov edx, sizeof(cGcNGuiLayerData)`)
    if (layer_data_sz > 0x100 && layer_data_sz < 0x1000) {
        const uint8_t* ldb = reinterpret_cast<const uint8_t*>(&layer_data_sz);
        uintptr_t hit_dtor = find_rva({0xBA, ldb[0], ldb[1], ldb[2], ldb[3], 0x48, 0x8B, 0xCF, 0xE8});
        if (hit_dtor && hit_dtor > 32) {
            const uint8_t* pd = reinterpret_cast<const uint8_t*>(nms_base + hit_dtor);
            for (ptrdiff_t back = 7; back <= 32; ++back) {
                if ((pd[-back] == 0x48 || pd[-back] == 0x4C) && pd[-back + 1] == 0x8B && (pd[-back + 2] & 0xC0) == 0x80) {
                    uint32_t cand = *reinterpret_cast<const uint32_t*>(pd - back + 3);
                    if (cand >= 0x100 && cand <= 0x200) {
                        g_off_layer_mp_layer_data = cand;
                        break;
                    }
                }
            }
        }
    }
    // 7. Apply manual 1-file hotfix overrides from orion_offsets.ini (highest priority, zero recompile)
    ext_cfg.GetRVA("tk_alloc", g_rva_tk_alloc);
    ext_cfg.GetRVA("ngui_layer_ctor", g_rva_ngui_layer_ctor);
    ext_cfg.GetRVA("ngui_load_from_metadata", g_rva_ngui_load_from_metadata);
    ext_cfg.GetRVA("ngui_element_render", g_rva_ngui_element_render);
    ext_cfg.GetRVA("ngui_find_element_rec", g_rva_ngui_find_element_rec);
    ext_cfg.GetRVA("tk_hashed_ngui_element", g_rva_tk_hashed_ngui_element);
    ext_cfg.GetRVA("input_mgr_update", g_rva_input_mgr_update);
    ext_cfg.GetRVA("input_mgr_helper_call", g_rva_input_mgr_helper_call);
    ext_cfg.GetRVA("get_window_holder", g_rva_get_window_holder);
    ext_cfg.GetRVA("glfw_set_input_mode", g_rva_glfw_set_input_mode);
    ext_cfg.GetRVA("glfw_set_cursor_pos", g_rva_glfw_set_cursor_pos);
    ext_cfg.GetRVA("frontend_update_render", g_rva_frontend_update_render);
    ext_cfg.GetRVA("simple_interact_do_action", g_rva_simple_interact_do_action);
    ext_cfg.GetRVA("ship_mesh_refresh", g_rva_ship_mesh_refresh);
    ext_cfg.GetRVA("gapplication", g_rva_gapplication);

    ext_cfg.GetOffset("gapp_player_env", g_off_player_env);
    ext_cfg.GetOffset("pe_location", g_off_pe_location);
    ext_cfg.GetOffset("gapp_player_state", g_off_player_state);
    ext_cfg.GetOffset("ps_units", g_off_ps_units);
    ext_cfg.GetOffset("ps_nanites", g_off_ps_nanites);
    ext_cfg.GetOffset("ship_refresh_flag", g_off_ship_refresh_flag);
    ext_cfg.GetOffset("gapp_user_settings", g_off_user_settings);
    ext_cfg.GetOffset("us_music_vol", g_off_us_music_vol);
    ext_cfg.GetOffset("us_sfx_vol", g_off_us_sfx_vol);
    ext_cfg.GetOffset("us_voice_vol", g_off_us_voice_vol);
    ext_cfg.GetOffset("frontend_state", g_off_frontend_state);
    ext_cfg.GetOffset("input_lock_camera", g_off_input_lock_camera);
    ext_cfg.GetOffset("input_use_os_cursor", g_off_input_use_os_cursor);
    ext_cfg.GetOffset("input_capture_mouse", g_off_input_capture_mouse);
    ext_cfg.GetOffset("input_cursor_dirty", g_off_input_cursor_dirty);
    ext_cfg.GetOffset("element_data_is_hidden", g_off_element_data_is_hidden);
    ext_cfg.GetOffset("ps_health", g_off_ps_health);
    ext_cfg.GetOffset("ps_shield", g_off_ps_shield);
    ext_cfg.GetOffset("ps_quicksilver", g_off_ps_quicksilver);
    ext_cfg.GetOffset("gapp_wanted_level", g_off_wanted_level);
    ext_cfg.GetOffset("gapp_space_combat", g_off_space_combat);
    ext_cfg.GetOffset("gapp_space_battle", g_off_space_battle);
    ext_cfg.GetOffset("gapp_solar_system", g_off_solar_system);
    ext_cfg.GetOffset("solar_cur_planet", g_off_solar_cur_planet);
    ext_cfg.GetOffset("solar_planet_count", g_off_solar_planet_count);
    ext_cfg.GetOffset("planet_stride", g_off_planet_stride);
    ext_cfg.GetOffset("planet_biome", g_off_planet_biome);
    ext_cfg.GetOffset("planet_sub_biome", g_off_planet_sub_biome);
    ext_cfg.GetOffset("gapp_camera_mgr", g_off_camera_mgr);
    ext_cfg.GetOffset("gapp_player_mgr", g_off_player_mgr);
    ext_cfg.GetOffset("player_weapon_off", g_off_player_weapon);

    // 8. Auto-sync resolved RVAs & offsets to MODS/orion_offsets.ini when NMS updates or file is missing
    ext_cfg.SyncToModsFolder(
        g_exe_fp.pe_timestamp,
        {
            {"gApplication", g_rva_gapplication},
            {"tk_alloc", g_rva_tk_alloc},
            {"ngui_layer_ctor", g_rva_ngui_layer_ctor},
            {"ngui_load_from_metadata", g_rva_ngui_load_from_metadata},
            {"ngui_element_render", g_rva_ngui_element_render},
            {"ngui_find_element_rec", g_rva_ngui_find_element_rec},
            {"tk_hashed_ngui_element", g_rva_tk_hashed_ngui_element},
            {"input_mgr_update", g_rva_input_mgr_update},
            {"input_mgr_helper_call", g_rva_input_mgr_helper_call},
            {"get_window_holder", g_rva_get_window_holder},
            {"glfw_set_input_mode", g_rva_glfw_set_input_mode},
            {"glfw_set_cursor_pos", g_rva_glfw_set_cursor_pos},
            {"frontend_update_render", g_rva_frontend_update_render},
            {"simple_interact_do_action", g_rva_simple_interact_do_action},
            {"ship_mesh_refresh", g_rva_ship_mesh_refresh},
        },
        {
            {"gapp_player_env", g_off_player_env},
            {"pe_location", g_off_pe_location},
            {"gapp_player_state", g_off_player_state},
            {"ps_units", g_off_ps_units},
            {"ps_nanites", g_off_ps_nanites},
            {"ship_refresh_flag", g_off_ship_refresh_flag},
            {"gapp_user_settings", g_off_user_settings},
            {"us_music_vol", g_off_us_music_vol},
            {"us_sfx_vol", g_off_us_sfx_vol},
            {"us_voice_vol", g_off_us_voice_vol},
            {"frontend_state", g_off_frontend_state},
            {"input_lock_camera", g_off_input_lock_camera},
            {"input_use_os_cursor", g_off_input_use_os_cursor},
            {"input_capture_mouse", g_off_input_capture_mouse},
            {"input_cursor_dirty", g_off_input_cursor_dirty},
            {"element_data_is_hidden", g_off_element_data_is_hidden},
            {"ps_health", g_off_ps_health},
            {"ps_shield", g_off_ps_shield},
            {"ps_quicksilver", g_off_ps_quicksilver},
            {"gapp_wanted_level", g_off_wanted_level},
            {"gapp_space_combat", g_off_space_combat},
            {"gapp_space_battle", g_off_space_battle},
            {"gapp_solar_system", g_off_solar_system},
            {"solar_cur_planet", g_off_solar_cur_planet},
            {"solar_planet_count", g_off_solar_planet_count},
            {"planet_stride", g_off_planet_stride},
            {"planet_biome", g_off_planet_biome},
            {"planet_sub_biome", g_off_planet_sub_biome},
            {"gapp_camera_mgr", g_off_camera_mgr},
            {"gapp_player_mgr", g_off_player_mgr},
            {"player_weapon_off", g_off_player_weapon},
        });
}

static constexpr int32_t GLFW_CURSOR                    = 0x33001;
static constexpr int32_t GLFW_CURSOR_NORMAL             = 0x34001;
static constexpr int32_t GLFW_CURSOR_HIDDEN             = 0x34002;
static constexpr int32_t GLFW_CURSOR_DISABLED           = 0x34003;

#define OFF_INPUT_LOCK_CAMERA           g_off_input_lock_camera
#define OFF_INPUT_CURSOR_X              g_off_input_cursor_x
#define OFF_INPUT_CURSOR_Y              g_off_input_cursor_y
#define OFF_INPUT_USE_OS_CURSOR         g_off_input_use_os_cursor
#define OFF_INPUT_CAPTURE_MOUSE         g_off_input_capture_mouse
#define OFF_INPUT_CURSOR_DIRTY          g_off_input_cursor_dirty
#define OFF_FRONTEND_STATE              g_off_frontend_state
#define SIZE_CGCNGUILAYER               g_size_cgcnguilayer
#define OFF_ELEMENT_DATA                g_off_element_data
#define OFF_ELEMENT_LAYOUT_EVENT        g_off_element_layout_event
#define OFF_ELEMENT_DATA_POS_X          g_off_element_data_pos_x
#define OFF_ELEMENT_DATA_POS_Y          g_off_element_data_pos_y
#define OFF_ELEMENT_DATA_WIDTH          g_off_element_data_width
#define OFF_ELEMENT_DATA_HEIGHT         g_off_element_data_height
#define OFF_ELEMENT_DATA_FORCED_STYLE   g_off_element_data_forced_style
#define OFF_ELEMENT_DATA_IS_HIDDEN      g_off_element_data_is_hidden
#define OFF_LAYER_MP_LAYER_DATA         g_off_layer_mp_layer_data
#define OFF_LAYER_DATA_FILENAME         g_off_layer_data_filename
#define OFF_TEXT_MP_TEXT_DATA           g_off_text_mp_text_data
#define OFF_TEXT_DATA_TEXT_VSTR         g_off_text_data_text_vstr

// eNGuiGameElementType values (from NMS.py)
static constexpr int32_t NGUI_TYPE_LAYER        = 0;
static constexpr int32_t NGUI_TYPE_TEXT         = 1;
static constexpr int32_t NGUI_TYPE_TEXT_SPECIAL = 2;
static constexpr int32_t NGUI_TYPE_GRAPHIC      = 3;

struct TkID0x10 {
    char data[0x10];
};

struct cTkHashedNGuiElement {
    TkID0x10 mID;
    uint64_t mHash;
};

struct VariableSizeString {
    const char* mpData;
    int32_t     miSize;
    int32_t     miCapacity;
};

using fn_TkAlloc             = void*(*)(size_t size, const char* file, int line, const char* tag);
using fn_NGuiLayerCtor       = void*(*)(void* self);
using fn_LoadFromMetadata    = void(*)(void* layer, const char* filename, bool useCached, bool a4);
using fn_NGuiElementRender   = void(*)(void* element);
using fn_FindElementRec      = void*(*)(void* layer, cTkHashedNGuiElement* hashedId, int32_t elemType);
using fn_HashedNGuiElement   = uint64_t(*)(cTkHashedNGuiElement* out, TkID0x10* id, int32_t elemType);
using fn_InputMgrUpdate      = uintptr_t(*)(void* self, void* arg2, void* arg3, void* arg4);
using fn_FrontendUpdate      = void(*)(void* self, float dt);
using fn_SimpleDoAction      = void(*)(void* self);
using fn_GetWindowHolder     = uint8_t*(*)();
using fn_GlfwSetInputMode    = void(*)(void* win, int32_t mode, int32_t value);
using fn_GlfwSetCursorPos    = void(*)(void* win, double x, double y);
using fn_AkPostEventStr      = uint32_t(*)(const char* eventName, uint64_t gameObjId, uint32_t flags,
                                           void* callback, void* cookie, uint32_t externals, void* extInfo, uint32_t playingId);
using fn_AkSetStateStr         = int32_t(*)(const char* stateGroup, const char* stateValue);
using fn_AkGetStateStr         = int32_t(*)(const char* stateGroup, uint32_t* outStateId);
using fn_AkGetRTPCValueStr     = int32_t(*)(const char* rtpcName, uint64_t gameObjId, uint32_t playingId, float* outValue, int32_t* outValueType);

static fn_TkAlloc           p_TkAlloc          = nullptr;
static fn_NGuiLayerCtor     p_NGuiLayerCtor    = nullptr;
static fn_LoadFromMetadata  orig_LoadFromMeta  = nullptr;
static fn_NGuiElementRender orig_NGuiRender    = nullptr;
static fn_FindElementRec    p_FindElementRec   = nullptr;
static fn_HashedNGuiElement p_HashedNGuiElem   = nullptr;
static fn_InputMgrUpdate    orig_InputUpdate   = nullptr;
static fn_FrontendUpdate    orig_FrontendUpd   = nullptr;
static fn_SimpleDoAction    orig_SimpleDoAct   = nullptr;
static fn_SimpleDoAction    orig_ShipMeshRef   = nullptr;
static fn_GetWindowHolder   p_GetWindowHolder  = nullptr;
static fn_GlfwSetInputMode  p_GlfwSetInputMode = nullptr;
static fn_GlfwSetCursorPos  p_GlfwSetCursorPos = nullptr;
static fn_AkPostEventStr    p_AkPostEventStr   = nullptr;
static fn_AkPostEventStr    orig_AkPostEventStr = nullptr;
static fn_AkSetStateStr     p_AkSetStateStr    = nullptr;
static fn_AkSetStateStr     orig_AkSetStateStr = nullptr;
static fn_AkGetStateStr     p_AkGetStateStr    = nullptr;
static fn_AkGetRTPCValueStr p_AkGetRTPCValueStr = nullptr;

// ============================================================================
// Coexistence-Safe x64 Inline Detour (Chains cleanly with pyMHF/MinHook/ReShade)
// ============================================================================
static void LogLayerEvent(const char* msg);

using HookEntry = orion::core::HookEntry;
using orion::core::TryResolveExistingHookTarget;
using orion::core::IsOurDetourStillActive;

static HookEntry g_hookLoadMeta;
static HookEntry g_hookNGuiRender;
static HookEntry g_hookInputUpdate;
static HookEntry g_hookAkPostEvent;
static HookEntry g_hookAkSetState;

static std::string EscapeJsonStrBasic(const char* s) {
    if (!s) return "";
    std::string out;
    for (const unsigned char* p = reinterpret_cast<const unsigned char*>(s); *p; ++p) {
        if (*p == '"' || *p == '\\') { out.push_back('\\'); out.push_back(static_cast<char>(*p)); }
        else if (*p >= 0x20) out.push_back(static_cast<char>(*p));
    }
    return out;
}

static uint32_t Hook_AkPostEventStr(const char* eventName, uint64_t gameObjId, uint32_t flags,
                                    void* callback, void* cookie, uint32_t externals, void* extInfo, uint32_t playingId) {
    if (eventName && (std::strncmp(eventName, "MUS_", 4) == 0 ||
                      std::strncmp(eventName, "Music_", 6) == 0 ||
                      std::strncmp(eventName, "SETTLEMENT_", 11) == 0 ||
                      std::strncmp(eventName, "STORM_", 6) == 0)) {
        std::string payload = "{\"kind\":\"event\",\"event\":\"" + EscapeJsonStrBasic(eventName) + "\"}";
        g_event_queue_v2.Push("NativeMusicEvent", "wwise", payload);
    }
    return orig_AkPostEventStr ? orig_AkPostEventStr(eventName, gameObjId, flags, callback, cookie, externals, extInfo, playingId) : 0;
}

static int32_t Hook_AkSetStateStr(const char* stateGroup, const char* stateValue) {
    if (stateGroup && stateValue) {
        std::string payload = "{\"kind\":\"state\",\"group\":\"" + EscapeJsonStrBasic(stateGroup) +
                              "\",\"state\":\"" + EscapeJsonStrBasic(stateValue) + "\"}";
        g_event_queue_v2.Push("NativeMusicEvent", "wwise", payload);
    }
    return orig_AkSetStateStr ? orig_AkSetStateStr(stateGroup, stateValue) : 2;
}
static HookEntry g_hookFrontendUpd;
static HookEntry g_hookSimpleDoAct;
static HookEntry g_hookShipMeshRef;

static std::mutex g_interact_mtx;
static std::string g_pending_interact_tag;
struct InteractRule {
    std::string tag;
    std::string token;
};
static std::vector<InteractRule> g_interact_rules;

// Global Engine Event Bus (UI_OPEN, SHIP_MESH_REFRESH, WORLD_INTERACT, etc.)
static std::mutex g_events_mtx;
static std::deque<std::string> g_engine_events;

static void PushEngineEvent(const std::string& ev) {
    auto sep = ev.find('|');
    if (sep != std::string::npos) {
        g_event_queue_v2.Push(ev.substr(0, sep), ev.substr(sep + 1), "native");
    } else {
        g_event_queue_v2.Push(ev, "", "native");
    }
}

static void Hook_ShipMeshRefresh(void* self) {
    if (self && g_off_ship_refresh_flag) {
        uintptr_t base = reinterpret_cast<uintptr_t>(self);
        uint8_t dirty = 0;
        uint32_t pending = 1;
        if (orion::memory::ReadU8(base + g_off_ship_refresh_flag, &dirty) && dirty != 0 &&
            orion::memory::ReadU32(base + g_off_ship_refresh_flag + 4, &pending) && pending == 0) {
            PushEngineEvent("SHIP_MESH_REFRESH|OWNERSHIP_CHANGED");
        }
    }
    orig_ShipMeshRef(self);
}

static bool SafeScanDataForToken(uintptr_t pdata, const char* token, size_t max_bytes = 0x240) {
    if (!orion::memory::IsReadableRegion(pdata, max_bytes)) return false;
    size_t tlen = std::strlen(token);
    if (tlen == 0 || tlen > max_bytes) return false;
    __try {
        const char* buf = reinterpret_cast<const char*>(pdata);
        for (size_t i = 0; i + tlen <= max_bytes; ++i) {
            if (std::memcmp(buf + i, token, tlen) == 0) return true;
        }
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
    return false;
}

static uintptr_t SafeReadPtr(uintptr_t addr) {
    return orion::memory::ReadPtr(addr);
}

static void Hook_SimpleInteractDoAction(void* self) {
    if (self) {
        std::vector<InteractRule> rules;
        {
            std::lock_guard<std::mutex> ilk(g_interact_mtx);
            rules = g_interact_rules;
        }
        if (!rules.empty()) {
            uintptr_t base = reinterpret_cast<uintptr_t>(self);
            std::string matched_tag;
            // mpData verified at [self + 0x28] (also check +0x30 as fallback across builds)
            const uintptr_t offs[2] = {0x28ULL, 0x30ULL};
            for (int k = 0; k < 2 && matched_tag.empty(); ++k) {
                uintptr_t pdata = SafeReadPtr(base + offs[k]);
                if (pdata > 0x10000ULL) {
                    for (const auto& rule : rules) {
                        if (!rule.token.empty() && SafeScanDataForToken(pdata, rule.token.c_str())) {
                            matched_tag = rule.tag;
                            break;
                        }
                    }
                }
            }
            if (!matched_tag.empty()) {
                {
                    std::lock_guard<std::mutex> ilk(g_interact_mtx);
                    g_pending_interact_tag = matched_tag;
                }
                return; // Suppress vanilla Save action and open the registered mod UI cleanly!
            }
        }
    }
    orig_SimpleDoAct(self);
}

static bool InstallInputMgrDetour(uintptr_t nms_base, void* detour_fn, HookEntry& out, void** out_trampoline) {
    if (!g_rva_input_mgr_update || !g_rva_input_mgr_helper_call) return false;
    uintptr_t target_addr = nms_base + g_rva_input_mgr_update;
    constexpr size_t STEAL_LEN = 18;
    if (out.installed) return false;
    out.target = reinterpret_cast<uint8_t*>(target_addr);
    out.detour_fn = detour_fn;
    out.patch_len = STEAL_LEN;
    out.chained_existing = false;
    std::memcpy(out.orig_bytes, out.target, STEAL_LEN);

    uintptr_t existing_dest = 0;
    bool has_existing_hook = TryResolveExistingHookTarget(target_addr, out.orig_bytes, existing_dest);
    // Sanity check E8 at offset 13 when unhooked
    if (!has_existing_hook && out.orig_bytes[13] != 0xE8) return false;

    uint8_t* tramp = reinterpret_cast<uint8_t*>(
        VirtualAlloc(nullptr, 96, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE));
    if (!tramp) return false;

    if (has_existing_hook) {
        // Chain cleanly onto existing hook (e.g. pyMHF/MinHook) instead of corrupting relative bytes
        tramp[0] = 0xFF; tramp[1] = 0x25;
        *reinterpret_cast<uint32_t*>(tramp + 2) = 0;
        *reinterpret_cast<uint64_t*>(tramp + 6) = existing_dest;
        out.chained_existing = true;
        out.patch_len = 14;
        LogLayerEvent("[COEXIST] Chained InputMgr detour onto existing external hook.");
    } else {
        // Copy first 13 bytes verbatim
        std::memcpy(tramp, out.orig_bytes, 13);
        size_t pos = 13;
        // Relocate E8 call -> mov rax, (nms_base + g_rva_input_mgr_helper_call); call rax
        tramp[pos++] = 0x48; tramp[pos++] = 0xB8;
        *reinterpret_cast<uint64_t*>(tramp + pos) = nms_base + g_rva_input_mgr_helper_call;
        pos += 8;
        tramp[pos++] = 0xFF; tramp[pos++] = 0xD0;
        // Jump back to target + 18
        tramp[pos++] = 0xFF; tramp[pos++] = 0x25;
        *reinterpret_cast<uint32_t*>(tramp + pos) = 0;
        pos += 4;
        *reinterpret_cast<uint64_t*>(tramp + pos) = target_addr + STEAL_LEN;
    }

    DWORD old_prot = 0;
    if (!VirtualProtect(out.target, out.patch_len, PAGE_EXECUTE_READWRITE, &old_prot)) {
        VirtualFree(tramp, 0, MEM_RELEASE);
        return false;
    }
    out.target[0] = 0xFF;
    out.target[1] = 0x25;
    *reinterpret_cast<uint32_t*>(out.target + 2) = 0;
    *reinterpret_cast<uint64_t*>(out.target + 6) = reinterpret_cast<uint64_t>(detour_fn);
    for (size_t i = 14; i < out.patch_len; ++i) out.target[i] = 0x90;
    VirtualProtect(out.target, out.patch_len, old_prot, &old_prot);
    FlushInstructionCache(GetCurrentProcess(), out.target, out.patch_len);

    out.trampoline = tramp;
    out.installed = true;
    *out_trampoline = tramp;
    return true;
}

static bool InstallDetour(uintptr_t target_addr, void* detour_fn, size_t steal_len, HookEntry& out, void** out_trampoline) {
    return orion::core::InstallDetour(target_addr, detour_fn, steal_len, out, out_trampoline, &LogLayerEvent);
}

static void RemoveDetour(HookEntry& entry) {
    orion::core::RemoveDetour(entry, &LogLayerEvent);
}

// ============================================================================
// OrionCore State: Native UI Layers, Hotkeys, Buttons, Audio
// ============================================================================
struct ElemMutation {
    std::string elem_id;
    bool has_visible = false;
    bool visible = true;
    bool has_width = false;
    float width = 0.0f;
    bool has_pos = false;
    float pos_x = 0.0f;
    float pos_y = 0.0f;
};

struct ElemAnim {
    std::string elem_id;
    float start_x = 0.0f, start_y = 0.0f;
    float target_x = 0.0f, target_y = 0.0f;
    uint64_t start_tick = 0;
    uint32_t duration_ms = 180;
    bool active = false;
};

struct NativeModLayer {
    std::string name;
    std::string mbin_path;
    std::string attach_page_filter; // If non-empty, renders attached to matching native FrontendPage (meState==4)
    std::string active_btn_prefix;  // Optional active tab button prefix (e.g. "BTN_OV_") so hidden tab buttons never hover/click
    void*       layer_ptr = nullptr;
    bool        load_attempted = false;
    bool        visible = false;
    bool        capture_mouse = true;
    // Pending text updates: element_id -> persistent owned string
    std::unordered_map<std::string, std::string> text_values;
    std::vector<std::string> dirty_texts;
    std::unordered_map<std::string, ElemMutation> pending_mutations;
    std::unordered_map<std::string, ElemAnim> active_anims;
};

struct HitButton {
    std::string layer_name;
    std::string button_id;
    float x_pct = 0.0f, y_pct = 0.0f, w_pct = 0.0f, h_pct = 0.0f;
    int32_t pending_clicks = 0;
};

static std::atomic<bool>     g_initialized{false};
static std::atomic<bool>     g_modal_open{false};
static std::atomic<void*>    g_hud_anchor_layer{nullptr};
static std::atomic<void*>    g_primary_render_layer{nullptr};
static std::atomic<uint64_t> g_last_hud_render_tick{0};
static std::atomic<int32_t>  g_native_render_count{0};
static std::atomic<uint64_t> g_native_frame_tick{0};
static std::atomic<int32_t>  g_win_w{1920};
static std::atomic<int32_t>  g_win_h{1080};

static std::mutex g_core_mtx;
static std::string g_hud_anchor_name;
static std::string g_active_frontend_page;
static std::atomic<void*> g_frontend_page_layer{nullptr};
static std::atomic<int32_t> g_last_frontend_state{-1};
static std::unordered_map<void*, std::string> g_hud_layers;
static std::vector<NativeModLayer> g_layers;
static std::vector<HitButton>      g_buttons;
static std::unordered_map<int, int32_t> g_hotkey_counts; // vk -> pending presses
static std::atomic<bool> g_hotkey_registered[256]{};   // lock-free fast-path filter for Hook_WndProc
static bool g_in_internal_render = false;

static HWND    g_hwnd = nullptr;
static WNDPROC g_orig_wndproc = nullptr;

// Audio engine (miniaudio)
static std::mutex g_audio_mtx;
static ma_engine  g_ma_engine{};
static bool       g_audio_ready = false;
static ma_lpf_node g_music_lpf_node{};
static bool       g_music_lpf_ready = false;
static float      g_music_muffle_amount = 0.0f;
static int32_t    g_next_sound_id = 1;
static std::unordered_map<int32_t, ma_sound*> g_sounds;

static std::mutex g_luau_lifecycle_mtx;
static std::unique_ptr<orion::contract::LiveOrionApiV1> g_luau_api;
static std::unique_ptr<orion::luau::OrionLuauHost> g_luau_host;

static void LogLayerEvent(const char* line) {
    if (!line || !line[0]) return;
    if (g_luau_api) {
        g_luau_api->Log("DEBUG", "NGUILayer", line);
    } else {
        OutputDebugStringA(line);
        OutputDebugStringA("\n");
    }
}

static void CopyTkId(TkID0x10& dst, const char* src) {
    std::memset(dst.data, 0, sizeof(dst.data));
    if (!src) return;
    size_t len = std::strlen(src);
    if (len >= sizeof(dst.data)) len = sizeof(dst.data) - 1;
    std::memcpy(dst.data, src, len);
}

static bool ContainsIgnoreCase(const char* haystack, const char* needle) {
    if (!haystack || !needle) return false;
    std::string h(haystack), n(needle);
    for (auto& c : h) c = static_cast<char>(std::toupper(static_cast<unsigned char>(c)));
    for (auto& c : n) c = static_cast<char>(std::toupper(static_cast<unsigned char>(c)));
    return h.find(n) != std::string::npos;
}

struct MemorySoundData {
    std::vector<uint8_t> bytes;
    ma_decoder decoder{};
};
static std::unordered_map<int32_t, MemorySoundData*> g_mem_sounds;

static std::wstring Utf8ToWideAudio(const char* utf8) {
    if (!utf8 || !utf8[0]) return {};
    int needed = MultiByteToWideChar(CP_UTF8, 0, utf8, -1, nullptr, 0);
    if (needed <= 1) return {};
    std::wstring out(static_cast<size_t>(needed - 1), L'\0');
    MultiByteToWideChar(CP_UTF8, 0, utf8, -1, out.data(), needed);
    return out;
}

static bool AnalyzeDecoderMetrics(ma_decoder* dec, int32_t* out_duration_ms, float* out_rms, float* out_peak, float* out_energy) {
    if (!dec) return false;
    ma_uint64 total_frames = 0;
    ma_decoder_get_length_in_pcm_frames(dec, &total_frames);
    constexpr ma_uint32 kSampleRate = 22050;
    constexpr ma_uint64 kWinFrames = 1102; // ~50 ms window
    std::vector<float> buf(kWinFrames, 0.0f);

    double sum_sq = 0.0;
    double peak = 0.0;
    double prev_win_rms = 0.0;
    double flux_sum = 0.0;
    ma_uint64 total_read = 0;
    ma_uint64 win_count = 0;

    auto scan_segment = [&](ma_uint64 max_frames) {
        ma_uint64 seg_read = 0;
        bool first_win = true;
        while (seg_read < max_frames) {
            ma_uint64 to_read = (max_frames - seg_read) < kWinFrames ? (max_frames - seg_read) : kWinFrames;
            ma_uint64 frames_read = 0;
            ma_result r = ma_decoder_read_pcm_frames(dec, buf.data(), to_read, &frames_read);
            if (frames_read == 0) break;
            double win_sq = 0.0;
            for (ma_uint64 i = 0; i < frames_read; ++i) {
                double s = static_cast<double>(buf[static_cast<size_t>(i)]);
                double a = s < 0.0 ? -s : s;
                if (a > peak) peak = a;
                win_sq += s * s;
            }
            sum_sq += win_sq;
            total_read += frames_read;
            seg_read += frames_read;
            double win_rms = std::sqrt(win_sq / static_cast<double>(frames_read));
            if (!first_win) {
                double diff = win_rms - prev_win_rms;
                if (diff > 0.0) flux_sum += diff;
            }
            first_win = false;
            prev_win_rms = win_rms;
            ++win_count;
            if (r != MA_SUCCESS) break;
        }
    };

    // Fast representative sampling: if track > 12s, sample 3 windows of 3s (at 20%, 45%, 70%)
    // so analysis finishes in ~2-3ms instead of exceeding Luau frame budgets on long tracks.
    constexpr ma_uint64 kSampleChunkFrames = kSampleRate * 3;
    if (total_frames > kSampleRate * 12) {
        const double offsets[3] = { 0.20, 0.45, 0.70 };
        for (double frac : offsets) {
            ma_uint64 target = static_cast<ma_uint64>(static_cast<double>(total_frames) * frac);
            if (ma_decoder_seek_to_pcm_frame(dec, target) == MA_SUCCESS) {
                scan_segment(kSampleChunkFrames);
            }
        }
    } else {
        scan_segment(kSampleRate * 12);
    }

    ma_uint64 final_frames = total_frames > 0 ? total_frames : total_read;
    int32_t dur_ms = static_cast<int32_t>((static_cast<double>(final_frames) / static_cast<double>(kSampleRate)) * 1000.0);
    float rms = total_read > 0 ? static_cast<float>(std::sqrt(sum_sq / static_cast<double>(total_read))) : 0.0f;
    float mean_flux = win_count > 1 ? static_cast<float>(flux_sum / static_cast<double>(win_count - 1)) : 0.0f;

    float rms_norm = rms / 0.25f;
    if (rms_norm > 1.0f) rms_norm = 1.0f;
    float flux_norm = mean_flux / 0.035f;
    if (flux_norm > 1.0f) flux_norm = 1.0f;
    float energy = 0.55f * rms_norm + 0.45f * flux_norm;
    if (energy < 0.0f) energy = 0.0f;
    if (energy > 1.0f) energy = 1.0f;

    if (out_duration_ms) *out_duration_ms = dur_ms;
    if (out_rms) *out_rms = rms;
    if (out_peak) *out_peak = static_cast<float>(peak);
    if (out_energy) *out_energy = energy;
    return total_read > 0;
}

static void ApplyTextToNativeLayer(NativeModLayer& mod_layer, const std::string& elem_id, const std::string& val) {
    (void)val;
    if (!mod_layer.layer_ptr || !p_FindElementRec || !p_HashedNGuiElem) return;
    TkID0x10 tk_id{};
    CopyTkId(tk_id, elem_id.c_str());

    // Try Text first, then Text_Special
    void* elem = nullptr;
    for (int32_t t : {NGUI_TYPE_TEXT, NGUI_TYPE_TEXT_SPECIAL}) {
        cTkHashedNGuiElement hashed{};
        p_HashedNGuiElem(&hashed, &tk_id, t);
        elem = p_FindElementRec(mod_layer.layer_ptr, &hashed, t);
        if (elem) break;
    }
    if (!elem) return;

    auto* text_data = *reinterpret_cast<uint8_t**>(reinterpret_cast<uint8_t*>(elem) + OFF_TEXT_MP_TEXT_DATA);
    if (!text_data) return;

    auto* vstr = reinterpret_cast<VariableSizeString*>(text_data + OFF_TEXT_DATA_TEXT_VSTR);
    // Point directly to our stable std::string storage in mod_layer.text_values
    auto it = mod_layer.text_values.find(elem_id);
    if (it != mod_layer.text_values.end()) {
        vstr->mpData = it->second.c_str();
        vstr->miSize = static_cast<int32_t>(it->second.size()) + 1;
    }
}

static void MoveGraphicToPct(void* layer_ptr, const char* id_str, float x_pct, float y_pct) {
    TkID0x10 tk_id{};
    CopyTkId(tk_id, id_str);
    cTkHashedNGuiElement hashed{};
    p_HashedNGuiElem(&hashed, &tk_id, NGUI_TYPE_GRAPHIC);
    void* elem = p_FindElementRec(layer_ptr, &hashed, NGUI_TYPE_GRAPHIC);
    if (!elem) return;

    auto* elem_bytes = reinterpret_cast<uint8_t*>(elem);
    auto* edata = *reinterpret_cast<uint8_t**>(elem_bytes + OFF_ELEMENT_DATA);
    if (!edata) return;
    // Write PositionX/PositionY directly in percent (0..100). Do NOT set meLayoutChangeEvent=1
    // because PositionMode=1 divides PositionX/Y by viewport size, collapsing it to (0, 0)!
    *reinterpret_cast<float*>(edata + OFF_ELEMENT_DATA_POS_X) = x_pct;
    *reinterpret_cast<float*>(edata + OFF_ELEMENT_DATA_POS_Y) = y_pct;
}

static void* FindAnyElementById(void* layer_ptr, const std::string& elem_id) {
    if (!layer_ptr || !p_FindElementRec || !p_HashedNGuiElem) return nullptr;
    TkID0x10 tk_id{};
    CopyTkId(tk_id, elem_id.c_str());
    for (int32_t t : {NGUI_TYPE_LAYER, NGUI_TYPE_GRAPHIC, NGUI_TYPE_TEXT, NGUI_TYPE_TEXT_SPECIAL}) {
        cTkHashedNGuiElement hashed{};
        p_HashedNGuiElem(&hashed, &tk_id, t);
        void* elem = p_FindElementRec(layer_ptr, &hashed, t);
        if (elem) return elem;
    }
    return nullptr;
}

static void ApplyElementMutations(NativeModLayer& mod_layer) {
    if (!mod_layer.layer_ptr || mod_layer.pending_mutations.empty()) return;
    for (const auto& kv : mod_layer.pending_mutations) {
        const auto& mut = kv.second;
        void* elem = FindAnyElementById(mod_layer.layer_ptr, mut.elem_id);
        if (!elem) continue;
        auto* edata = *reinterpret_cast<uint8_t**>(reinterpret_cast<uint8_t*>(elem) + OFF_ELEMENT_DATA);
        if (!edata) continue;
        if (mut.has_visible) {
            edata[OFF_ELEMENT_DATA_IS_HIDDEN] = mut.visible ? 0 : 1;
        }
        if (mut.has_width) {
            *reinterpret_cast<float*>(edata + OFF_ELEMENT_DATA_WIDTH) = mut.width;
        }
        if (mut.has_pos) {
            *reinterpret_cast<float*>(edata + OFF_ELEMENT_DATA_POS_X) = mut.pos_x;
            *reinterpret_cast<float*>(edata + OFF_ELEMENT_DATA_POS_Y) = mut.pos_y;
        }
    }
    mod_layer.pending_mutations.clear();
}

static float g_smooth_cx = 50.0f;
static float g_smooth_cy = 50.0f;
static bool  g_smooth_init = false;
static float g_cursor_scale = 1.0f;
static std::atomic<bool> g_mouse_lmb_down{false};
static std::string g_last_hover_btn;

static bool IsButtonEnabledForLayer(const NativeModLayer& layer, const std::string& btn_id) {
    if (layer.active_btn_prefix.empty()) return true;
    // Tab strip buttons (TAB_*) and non-tab-scoped buttons are always enabled
    if (btn_id.rfind("BTN_", 0) != 0) return true;
    if (btn_id.rfind("BTN_OV_", 0) != 0 && btn_id.rfind("BTN_AN_", 0) != 0 &&
        btn_id.rfind("BTN_ST_", 0) != 0 && btn_id.rfind("BTN_SE_", 0) != 0) return true;
    return btn_id.rfind(layer.active_btn_prefix, 0) == 0;
}

static void SetElementForcedStyle(void* root, const std::string& elem_id, int32_t style_val) {
    if (!root || elem_id.empty()) return;
    void* elem = FindAnyElementById(root, elem_id.c_str());
    if (!elem) return;
    auto* edata = *reinterpret_cast<uint8_t**>(reinterpret_cast<uint8_t*>(elem) + OFF_ELEMENT_DATA);
    if (!edata) return;
    *reinterpret_cast<int32_t*>(edata + OFF_ELEMENT_DATA_FORCED_STYLE) = style_val;
}

[[maybe_unused]] static void SetGraphicState(void* root, const char* elem_id, bool visible, float cx, float cy, float w, float h) {
    void* elem = FindAnyElementById(root, elem_id);
    if (!elem) return;
    auto* edata = *reinterpret_cast<uint8_t**>(reinterpret_cast<uint8_t*>(elem) + OFF_ELEMENT_DATA);
    if (!edata) return;
    edata[OFF_ELEMENT_DATA_IS_HIDDEN] = visible ? 0 : 1;
    *reinterpret_cast<float*>(edata + OFF_ELEMENT_DATA_POS_X) = cx;
    *reinterpret_cast<float*>(edata + OFF_ELEMENT_DATA_POS_Y) = cy;
    *reinterpret_cast<float*>(edata + OFF_ELEMENT_DATA_WIDTH) = w;
    *reinterpret_cast<float*>(edata + OFF_ELEMENT_DATA_HEIGHT) = h;
}

static void StepElementAnimations(NativeModLayer& mod_layer) {
    if (!mod_layer.layer_ptr || mod_layer.active_anims.empty()) return;
    uint64_t now = GetTickCount64();
    std::vector<std::string> done;
    for (auto& kv : mod_layer.active_anims) {
        auto& a = kv.second;
        if (!a.active) { done.push_back(kv.first); continue; }
        float u = (a.duration_ms > 0) ? static_cast<float>(now - a.start_tick) / static_cast<float>(a.duration_ms) : 1.0f;
        if (u >= 1.0f) { u = 1.0f; a.active = false; done.push_back(kv.first); }
        // Hello Games ease-out cubic: fast crisp entry, silky deceleration
        float inv = 1.0f - u;
        float ease = 1.0f - (inv * inv * inv);
        float cur_x = a.start_x + (a.target_x - a.start_x) * ease;
        float cur_y = a.start_y + (a.target_y - a.start_y) * ease;
        if (void* elem = FindAnyElementById(mod_layer.layer_ptr, a.elem_id.c_str())) {
            auto* edata = *reinterpret_cast<uint8_t**>(reinterpret_cast<uint8_t*>(elem) + OFF_ELEMENT_DATA);
            if (edata) {
                *reinterpret_cast<float*>(edata + OFF_ELEMENT_DATA_POS_X) = cur_x;
                *reinterpret_cast<float*>(edata + OFF_ELEMENT_DATA_POS_Y) = cur_y;
            }
        }
    }
    for (const auto& k : done) mod_layer.active_anims.erase(k);
}

static void UpdateNativeCursorGraphic(NativeModLayer& mod_layer) {
    if (!mod_layer.layer_ptr || !mod_layer.visible || !g_hwnd || !p_FindElementRec || !p_HashedNGuiElem) return;
    StepElementAnimations(mod_layer);

    POINT pt{};
    if (!GetCursorPos(&pt) || !ScreenToClient(g_hwnd, &pt)) return;
    float ww = static_cast<float>(g_win_w.load(std::memory_order_relaxed));
    float wh = static_cast<float>(g_win_h.load(std::memory_order_relaxed));
    if (ww <= 0 || wh <= 0) return;

    float raw_x = (pt.x / ww) * 100.0f;
    float raw_y = (pt.y / wh) * 100.0f;
    if (raw_x < 0.0f) raw_x = 0.0f;
    if (raw_x > 100.0f) raw_x = 100.0f;
    if (raw_y < 0.0f) raw_y = 0.0f;
    if (raw_y > 100.0f) raw_y = 100.0f;

    // Detect hover strictly over active/visible buttons on this layer (Hello Games SlowCursorOnHover + hover/press rings)
    std::string hovered;
    for (const auto& btn : g_buttons) {
        if (btn.layer_name != mod_layer.name) continue;
        if (!IsButtonEnabledForLayer(mod_layer, btn.button_id)) continue;
        if (raw_x >= btn.x_pct && raw_x <= btn.x_pct + btn.w_pct &&
            raw_y >= btn.y_pct && raw_y <= btn.y_pct + btn.h_pct) {
            hovered = btn.button_id;
            break;
        }
    }
    bool is_hover = !hovered.empty();
    bool is_press = g_mouse_lmb_down.load(std::memory_order_relaxed);

    if (!g_smooth_init) {
        g_smooth_cx = raw_x;
        g_smooth_cy = raw_y;
        g_smooth_init = true;
    } else {
        // Magnetic dampening when hovering buttons/slots (Hello Games SlowCursorOnHover feel)
        float alpha = is_hover ? 0.42f : 0.88f;
        g_smooth_cx += (raw_x - g_smooth_cx) * alpha;
        g_smooth_cy += (raw_y - g_smooth_cy) * alpha;
    }

    if (hovered != g_last_hover_btn) {
        if (!g_last_hover_btn.empty()) {
            SetElementForcedStyle(mod_layer.layer_ptr, g_last_hover_btn, 0); // Restore Default state smoothly
        }
        g_last_hover_btn = hovered;
        if (is_hover && p_AkPostEventStr) {
            p_AkPostEventStr("FE_HOVER", 1ULL, 0, nullptr, nullptr, 0, nullptr, 0);
        }
    }
    if (is_hover) {
        // Trigger real Hello Games cGcNGui 3-state interpolation: 2=Highlight (hover), 3=Active (pressed)
        SetElementForcedStyle(mod_layer.layer_ptr, hovered, is_press ? 3 : 2);
    }

    // Keep official Hello Games circular white cursor clean, concentric, and constant (no color/size distortion)
    MoveGraphicToPct(mod_layer.layer_ptr, "CURSOR_RING",   g_smooth_cx, g_smooth_cy);
    MoveGraphicToPct(mod_layer.layer_ptr, "CURSOR_CENTER", g_smooth_cx, g_smooth_cy);

    // Subtle Hello Games 3D glass parallax on main window panel (only when UT_WINDOW isn't mid-open animation)
    if (mod_layer.active_anims.find("UT_WINDOW") == mod_layer.active_anims.end()) {
        if (void* win_elem = FindAnyElementById(mod_layer.layer_ptr, "UT_WINDOW")) {
            auto* edata = *reinterpret_cast<uint8_t**>(reinterpret_cast<uint8_t*>(win_elem) + OFF_ELEMENT_DATA);
            if (edata) {
                float px_off = (g_smooth_cx - 50.0f) * -0.008f;
                float py_off = (g_smooth_cy - 50.0f) * -0.008f;
                *reinterpret_cast<float*>(edata + OFF_ELEMENT_DATA_POS_X) = 5.0f + px_off;
                *reinterpret_cast<float*>(edata + OFF_ELEMENT_DATA_POS_Y) = 20.0f + py_off;
            }
        }
    }
}

static void SetLayerHiddenFlag(void* layer_ptr, bool hidden) {
    if (!layer_ptr) return;
    auto* elem_data = *reinterpret_cast<uint8_t**>(reinterpret_cast<uint8_t*>(layer_ptr) + OFF_ELEMENT_DATA);
    if (elem_data) {
        elem_data[OFF_ELEMENT_DATA_IS_HIDDEN] = hidden ? 1 : 0;
    }
}

static std::unordered_set<std::string> g_cursor_owners;
static std::atomic<bool>    g_cursor_use_os{false};
static std::atomic<bool>    g_mouse_rmb_down{false};
static std::atomic<int32_t> g_cursor_pending_lclicks{0};
static std::atomic<int32_t> g_cursor_pending_rclicks{0};

static bool AnyModalLayerVisibleLocked() {
    if (!g_cursor_owners.empty()) return true;
    for (const auto& l : g_layers) {
        if (l.visible && l.capture_mouse) return true;
    }
    return false;
}

// ============================================================================
// Hooks: LoadFromMetadata & cGcNGuiElement::Render
// ============================================================================
static std::atomic<int32_t> g_logged_meta_count{0};

static LRESULT CALLBACK Hook_WndProc(HWND hwnd, UINT msg, WPARAM wparam, LPARAM lparam);

static void EnsureWndProcAttached() {
    if (g_orig_wndproc) return;
    HWND hw = FindWindowW(nullptr, L"No Man's Sky");
    if (!hw) return;
    DWORD pid = 0;
    GetWindowThreadProcessId(hw, &pid);
    if (pid != GetCurrentProcessId()) return;
    g_hwnd = hw;
    RECT rc{};
    if (GetClientRect(g_hwnd, &rc) && rc.right > 0 && rc.bottom > 0) {
        g_win_w.store(rc.right - rc.left, std::memory_order_relaxed);
        g_win_h.store(rc.bottom - rc.top, std::memory_order_relaxed);
    }
    g_orig_wndproc = reinterpret_cast<WNDPROC>(
        SetWindowLongPtrW(g_hwnd, GWLP_WNDPROC, reinterpret_cast<LONG_PTR>(&Hook_WndProc)));
    char buf[128];
    std::snprintf(buf, sizeof(buf), "[WNDPROC] Attached to hwnd=0x%llX (%dx%d)",
                  static_cast<unsigned long long>(reinterpret_cast<uintptr_t>(g_hwnd)),
                  g_win_w.load(), g_win_h.load());
    LogLayerEvent(buf);
}

static bool IsHudFilename(const char* filename) {
    if (!filename) return false;
    // Anchor strictly to the main on-screen player HUD bars (renders every frame on main viewport, never offscreen)
    return ContainsIgnoreCase(filename, "HUDBars.mXml") ||
           ContainsIgnoreCase(filename, "HUDBars.MBIN");
}

static void Hook_LoadFromMetadata(void* layer, const char* filename, bool useCached, bool a4) {
    orig_LoadFromMeta(layer, filename, useCached, a4);
    if (!layer || !filename || !filename[0]) return;

    if (g_logged_meta_count.fetch_add(1, std::memory_order_relaxed) < 80) {
        char dbg[256];
        std::snprintf(dbg, sizeof(dbg), "[META] 0x%llX -> %s",
                      static_cast<unsigned long long>(reinterpret_cast<uintptr_t>(layer)), filename);
        LogLayerEvent(dbg);
    }

    if (ContainsIgnoreCase(filename, "Page.mXml") ||
        ContainsIgnoreCase(filename, "Page.MBIN") ||
        ContainsIgnoreCase(filename, "BuyScreen") ||
        ContainsIgnoreCase(filename, "Portal") ||
        ContainsIgnoreCase(filename, "SwapPage") ||
        ContainsIgnoreCase(filename, "Shop") ||
        ContainsIgnoreCase(filename, "Popup_BuySell") ||
        ContainsIgnoreCase(filename, "BOOTSLOT") ||
        ContainsIgnoreCase(filename, "ROOTMENU") ||
        ContainsIgnoreCase(filename, "USERTITLESCREEN")) {
        {
            std::lock_guard<std::mutex> lk(g_core_mtx);
            g_active_frontend_page = filename;
            g_frontend_page_layer.store(layer, std::memory_order_release);
        }
        PushEngineEvent(std::string("UI_OPEN|") + filename);
    }

    if (IsHudFilename(filename)) {
        std::lock_guard<std::mutex> lk(g_core_mtx);
        g_hud_layers[layer] = filename;
        if (!g_hud_anchor_layer.load(std::memory_order_relaxed)) {
            g_hud_anchor_layer.store(layer, std::memory_order_release);
            g_hud_anchor_name = filename;
        }
        char buf[256];
        std::snprintf(buf, sizeof(buf), "[HUD_LAYER] 0x%llX -> %s (total=%zu)",
                      static_cast<unsigned long long>(reinterpret_cast<uintptr_t>(layer)), filename, g_hud_layers.size());
        LogLayerEvent(buf);
    }
}

static const char* TryReadLayerFilename(void* element) {
    __try {
        auto* ldata = *reinterpret_cast<uint8_t**>(reinterpret_cast<uint8_t*>(element) + OFF_LAYER_MP_LAYER_DATA);
        if (!ldata) return nullptr;
        const char* fname = *reinterpret_cast<const char**>(ldata + OFF_LAYER_DATA_FILENAME);
        if (fname && fname[0] >= 32 && fname[0] < 127) return fname;
    } __except (EXCEPTION_EXECUTE_HANDLER) {}
    return nullptr;
}

static void Hook_NGuiElementRender(void* element) {
    orig_NGuiRender(element);
    if (g_in_internal_render || !element) return;

    EnsureWndProcAttached();

    // Check if this render call is the active native FrontendPage (for attached custom panels)
    void* fe_layer = g_frontend_page_layer.load(std::memory_order_acquire);
    if (fe_layer && element == fe_layer && g_last_frontend_state.load(std::memory_order_relaxed) == 4) {
        std::lock_guard<std::mutex> lk(g_core_mtx);
        g_in_internal_render = true;
        for (auto& mod_layer : g_layers) {
            if (mod_layer.attach_page_filter.empty() || !mod_layer.visible) continue;
            if (!ContainsIgnoreCase(g_active_frontend_page.c_str(), mod_layer.attach_page_filter.c_str())) continue;
            if (!mod_layer.load_attempted && p_TkAlloc && p_NGuiLayerCtor && orig_LoadFromMeta) {
                mod_layer.load_attempted = true;
                void* mem = p_TkAlloc(SIZE_CGCNGUILAYER, "", 0, "");
                if (mem) {
                    p_NGuiLayerCtor(mem);
                    orig_LoadFromMeta(mem, mod_layer.mbin_path.c_str(), false, true);
                    mod_layer.layer_ptr = mem;
                }
            }
            if (mod_layer.layer_ptr) {
                SetLayerHiddenFlag(mod_layer.layer_ptr, false);
                if (!mod_layer.dirty_texts.empty()) {
                    for (const auto& eid : mod_layer.dirty_texts) {
                        auto it = mod_layer.text_values.find(eid);
                        if (it != mod_layer.text_values.end()) ApplyTextToNativeLayer(mod_layer, eid, it->second);
                    }
                    mod_layer.dirty_texts.clear();
                }
                ApplyElementMutations(mod_layer);
                orig_NGuiRender(mod_layer.layer_ptr);
                g_native_render_count.fetch_add(1, std::memory_order_relaxed);
            }
        }
        g_in_internal_render = false;
        return;
    }

    bool is_known_hud = false;
    {
        std::lock_guard<std::mutex> lk(g_core_mtx);
        is_known_hud = (g_hud_layers.find(element) != g_hud_layers.end());
        if (!is_known_hud) {
            const char* fname = TryReadLayerFilename(element);
            if (fname && IsHudFilename(fname)) {
                g_hud_layers[element] = fname;
                is_known_hud = true;
                char buf[256];
                std::snprintf(buf, sizeof(buf), "[LATE_HUD_LAYER] 0x%llX -> %s",
                              static_cast<unsigned long long>(reinterpret_cast<uintptr_t>(element)), fname);
                LogLayerEvent(buf);
            }
        }
    }
    if (!is_known_hud) return;

    uint64_t now = GetTickCount64();
    void* primary = g_primary_render_layer.load(std::memory_order_relaxed);
    uint64_t last_tick = g_last_hud_render_tick.load(std::memory_order_relaxed);
    // Lock onto one persistent HUD layer so we render exactly once per frame with ZERO flicker
    if (!primary || (now - last_tick) > 500) {
        g_primary_render_layer.store(element, std::memory_order_relaxed);
        primary = element;
    }
    if (element != primary) return;
    g_last_hud_render_tick.store(now, std::memory_order_relaxed);
    g_native_frame_tick.fetch_add(1, std::memory_order_relaxed);
    g_main_dispatcher.DrainOnMainThread();

    if (g_hwnd) {
        RECT rc{};
        if (GetClientRect(g_hwnd, &rc) && rc.right > 0 && rc.bottom > 0) {
            g_win_w.store(rc.right - rc.left, std::memory_order_relaxed);
            g_win_h.store(rc.bottom - rc.top, std::memory_order_relaxed);
        }
    }

    std::lock_guard<std::mutex> lk(g_core_mtx);
    g_in_internal_render = true;

    // If a native NMS frontend menu (Inventory/Options, meState==4) is open, do NOT render standalone modals on top!
    bool native_menu_open = (g_last_frontend_state.load(std::memory_order_relaxed) == 4);

    for (auto& mod_layer : g_layers) {
        if (!mod_layer.attach_page_filter.empty()) continue; // Attached layers render with their native FrontendPage
        if (native_menu_open) continue;
        // Lazy-instantiate native cGcNGuiLayer on the render thread using NMS's own allocator + ctor + loader
        if (!mod_layer.load_attempted && p_TkAlloc && p_NGuiLayerCtor && orig_LoadFromMeta) {
            mod_layer.load_attempted = true;
            void* mem = p_TkAlloc(SIZE_CGCNGUILAYER, "", 0, "");
            if (mem) {
                p_NGuiLayerCtor(mem);
                orig_LoadFromMeta(mem, mod_layer.mbin_path.c_str(), false, true);
                mod_layer.layer_ptr = mem;
                SetLayerHiddenFlag(mem, !mod_layer.visible);
                char buf[256];
                std::snprintf(buf, sizeof(buf), "[LOADED_MOD_LAYER] %s -> 0x%llX (%s)",
                              mod_layer.name.c_str(),
                              static_cast<unsigned long long>(reinterpret_cast<uintptr_t>(mem)),
                              mod_layer.mbin_path.c_str());
                LogLayerEvent(buf);
            }
        }

        if (mod_layer.layer_ptr) {
            SetLayerHiddenFlag(mod_layer.layer_ptr, !mod_layer.visible);
            if (!mod_layer.dirty_texts.empty()) {
                for (const auto& eid : mod_layer.dirty_texts) {
                    auto it = mod_layer.text_values.find(eid);
                    if (it != mod_layer.text_values.end()) {
                        ApplyTextToNativeLayer(mod_layer, eid, it->second);
                    }
                }
                mod_layer.dirty_texts.clear();
            }
            if (mod_layer.visible) {
                ApplyElementMutations(mod_layer);
                UpdateNativeCursorGraphic(mod_layer);
                orig_NGuiRender(mod_layer.layer_ptr);
                g_native_render_count.fetch_add(1, std::memory_order_relaxed);
            }
        }
    }

    g_in_internal_render = false;
}

// ============================================================================
// Hook: WndProc (Hotkeys + Native Modal Click Isolation)
// ============================================================================
static std::atomic<bool>    g_prev_modal_applied{false};
static std::atomic<int32_t> g_last_input_flags{-1};
static std::atomic<int32_t> g_last_modal_cursor_mode{-1};
static std::atomic<bool>    g_input_cursor_hook_allowed{false};

static void Hook_FrontendUpdateRender(void* self, float dt) {
    orion::diagnostics::OrionCrashGuard::Instance().PollBootHealthy();
    struct FrontendCtx { void* self; };
    FrontendCtx fctx{self};
    orion::diagnostics::SehRunGuarded([](void* p) {
        auto* c = static_cast<FrontendCtx*>(p);
        g_main_dispatcher.DrainOnMainThread();
        if (c->self) {
            auto* base = reinterpret_cast<uint8_t*>(c->self);
            int32_t st = *reinterpret_cast<int32_t*>(base + OFF_FRONTEND_STATE);
            g_last_frontend_state.store(st, std::memory_order_relaxed);
        }
    }, &fctx);
    orig_FrontendUpd(self, dt);
}

static bool IsInWorldActive() {
    uint64_t last = g_last_hud_render_tick.load(std::memory_order_relaxed);
    return (last > 0) && ((GetTickCount64() - last) < 1500);
}

static bool IsModalInputActive() {
    if (!g_modal_open.load(std::memory_order_relaxed)) return false;
    if (!IsInWorldActive()) return false;
    if (g_last_frontend_state.load(std::memory_order_relaxed) == 4) return false;
    return true;
}

static uintptr_t Hook_InputMgrUpdate(void* self, void* arg2, void* arg3, void* arg4) {
    // Fast-path: when no Orion modal UI is open or pending cleanup, pass through untouched
    // so gamepad/XInput/GLFW input state and registers are never disturbed.
    if (!g_modal_open.load(std::memory_order_relaxed) && !g_prev_modal_applied.load(std::memory_order_relaxed)) {
        return orig_InputUpdate(self, arg2, arg3, arg4);
    }

    bool in_world = IsInWorldActive();
    bool native_menu_open = (g_last_frontend_state.load(std::memory_order_relaxed) == 4);
    bool want_modal = g_modal_open.load(std::memory_order_relaxed) && in_world && !native_menu_open;
    bool prev_modal = g_prev_modal_applied.load(std::memory_order_relaxed);

    // Prevent orig_InputUpdate from re-locking camera or overwriting GLFW cursor mode while our modal UI is open
    if (self && want_modal) {
        auto* mgr = reinterpret_cast<uint8_t*>(self);
        mgr[OFF_INPUT_LOCK_CAMERA] = 0;
        mgr[OFF_INPUT_USE_OS_CURSOR] = 0;
        if (prev_modal) {
            mgr[OFF_INPUT_CURSOR_DIRTY] = 0;
        }
    }

    uintptr_t ret = orig_InputUpdate(self, arg2, arg3, arg4);

    if (!p_GetWindowHolder || !p_GlfwSetInputMode || !p_GlfwSetCursorPos) return ret;
    struct InputPostCtx { bool in_world; bool native_menu_open; bool want_modal; bool prev_modal; void* self; };
    InputPostCtx ictx{in_world, native_menu_open, want_modal, prev_modal, self};
    orion::diagnostics::SehRunGuarded([](void* raw) {
        auto* c = static_cast<InputPostCtx*>(raw);
        uint8_t* holder = p_GetWindowHolder();
        void* glfw_win = holder ? *reinterpret_cast<void**>(holder + 0x1E0) : nullptr;
        if (!glfw_win) return;

        int32_t modal_cursor_mode = g_cursor_use_os.load(std::memory_order_relaxed)
            ? GLFW_CURSOR_NORMAL
            : GLFW_CURSOR_HIDDEN;

        if (c->want_modal && !c->prev_modal) {
            double cx = static_cast<double>(g_win_w.load(std::memory_order_relaxed)) * 0.5;
            double cy = static_cast<double>(g_win_h.load(std::memory_order_relaxed)) * 0.5;
            p_GlfwSetInputMode(glfw_win, GLFW_CURSOR, modal_cursor_mode);
            p_GlfwSetCursorPos(glfw_win, cx, cy);
            g_last_modal_cursor_mode.store(modal_cursor_mode, std::memory_order_relaxed);
            g_prev_modal_applied.store(true, std::memory_order_relaxed);
            LogLayerEvent("[NATIVE_CURSOR] Unlocked mouse cursor + centered for modal UI");
        } else if (c->want_modal && c->prev_modal) {
            if (modal_cursor_mode != g_last_modal_cursor_mode.load(std::memory_order_relaxed)) {
                p_GlfwSetInputMode(glfw_win, GLFW_CURSOR, modal_cursor_mode);
                g_last_modal_cursor_mode.store(modal_cursor_mode, std::memory_order_relaxed);
            }
        } else if (!c->want_modal && c->prev_modal) {
            if (c->in_world && !c->native_menu_open) {
                if (c->self) {
                    auto* mgr = reinterpret_cast<uint8_t*>(c->self);
                    mgr[OFF_INPUT_LOCK_CAMERA] = 1;
                    mgr[OFF_INPUT_CURSOR_DIRTY] = 1;
                }
                p_GlfwSetInputMode(glfw_win, GLFW_CURSOR, GLFW_CURSOR_DISABLED);
                LogLayerEvent("[NATIVE_CURSOR] Restored GLFW_CURSOR_DISABLED");
            }
            g_last_modal_cursor_mode.store(-1, std::memory_order_relaxed);
            g_prev_modal_applied.store(false, std::memory_order_relaxed);
        }
    }, &ictx);
    return ret;
}

static void EnsureInputMgrDetourInstalled() {
    if (!g_input_cursor_hook_allowed.load(std::memory_order_relaxed)) return;
    if (g_hookInputUpdate.installed) return;
    if (!g_nms_base_cached || !g_rva_input_mgr_update || !g_rva_input_mgr_helper_call) return;
    InstallInputMgrDetour(g_nms_base_cached, reinterpret_cast<void*>(&Hook_InputMgrUpdate),
                          g_hookInputUpdate, reinterpret_cast<void**>(&orig_InputUpdate));
}

static std::atomic<bool> g_mod_guard_crash_launched{false};

static void LaunchOrionModGuardProcess(const wchar_t* extra_args) {
    HMODULE self_mod = nullptr;
    if (!GetModuleHandleExW(
            GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
            reinterpret_cast<LPCWSTR>(&LaunchOrionModGuardProcess), &self_mod)) {
        return;
    }
    wchar_t dll_path[MAX_PATH]{};
    if (GetModuleFileNameW(self_mod, dll_path, MAX_PATH) == 0) return;
    std::filesystem::path p(dll_path);
    auto studio_exe = p.parent_path().parent_path() / L"studio" / L"dist" / L"OrionStudio.exe";
    if (!std::filesystem::exists(studio_exe)) return;

    std::wstring cmd = L"\"" + studio_exe.wstring() + L"\" --mod-guard";
    if (extra_args && extra_args[0]) {
        cmd += L" ";
        cmd += extra_args;
    }
    STARTUPINFOW si{};
    si.cb = sizeof(si);
    PROCESS_INFORMATION pi{};
    if (CreateProcessW(studio_exe.c_str(), cmd.data(), nullptr, nullptr, FALSE,
                       DETACHED_PROCESS, nullptr, studio_exe.parent_path().c_str(), &si, &pi)) {
        CloseHandle(pi.hProcess);
        CloseHandle(pi.hThread);
    }
}

static LONG WINAPI OrionUnhandledCrashFilter(EXCEPTION_POINTERS* ep) {
    if (!ep || !ep->ExceptionRecord) return EXCEPTION_CONTINUE_SEARCH;
    DWORD code = ep->ExceptionRecord->ExceptionCode;
    bool is_fatal = (code == EXCEPTION_ACCESS_VIOLATION ||
                     code == 0xC0000374 || // STATUS_HEAP_CORRUPTION
                     code == EXCEPTION_STACK_OVERFLOW ||
                     code == EXCEPTION_ILLEGAL_INSTRUCTION ||
                     code == EXCEPTION_INT_DIVIDE_BY_ZERO ||
                     code == EXCEPTION_PRIV_INSTRUCTION);
    if (is_fatal && !g_mod_guard_crash_launched.exchange(true)) {
        wchar_t arg[128]{};
        std::swprintf(arg, 128, L"--crash-code=0x%08X", static_cast<unsigned int>(code));
        LaunchOrionModGuardProcess(arg);
    }
    return EXCEPTION_CONTINUE_SEARCH;
}

static LRESULT CALLBACK Hook_WndProc(HWND hwnd, UINT msg, WPARAM wparam, LPARAM lparam) {
    if (msg == WM_MOUSEWHEEL) {
        short wheel = GET_WHEEL_DELTA_WPARAM(wparam);
        orion::expanded::ExpandedRuntime::Instance().AddScrollDelta(static_cast<float>(wheel) / 120.0f);
    } else if (msg == WM_MOUSEMOVE) {
        orion::expanded::ExpandedRuntime::Instance().RecordMousePos(
            static_cast<float>(static_cast<short>(LOWORD(lparam))),
            static_cast<float>(static_cast<short>(HIWORD(lparam))));
    }
    if ((msg == WM_KEYDOWN || msg == WM_SYSKEYDOWN) && ((lparam & (1LL << 30)) == 0)) {
        int vk = static_cast<int>(wparam);
        // Global Shift+F8 inside NMS -> launch standalone Orion Mod Guard & Audit Center
        if (vk == VK_F8 && (GetAsyncKeyState(VK_SHIFT) & 0x8000) != 0) {
            LaunchOrionModGuardProcess(L"--from-game");
            LogLayerEvent("[MOD_GUARD] Launched OrionStudio.exe --mod-guard via Shift+F8.");
            return 0;
        }
        // Lock-free fast-path: only touch g_core_mtx if a mod actually registered this VK!
        if (vk >= 0 && vk < 256 && g_hotkey_registered[vk].load(std::memory_order_relaxed)) {
            if (vk == VK_RETURN && !g_modal_open.load(std::memory_order_relaxed)) {
                return CallWindowProcW(g_orig_wndproc, hwnd, msg, wparam, lparam);
            }
            if (vk != VK_ESCAPE && vk != VK_TAB) {
                std::lock_guard<std::mutex> lk(g_core_mtx);
                auto it = g_hotkey_counts.find(vk);
                if (it != g_hotkey_counts.end()) {
                    it->second += 1;
                    char buf[96];
                    std::snprintf(buf, sizeof(buf), "[HOTKEY] vk=0x%X pending=%d", vk, it->second);
                    LogLayerEvent(buf);
                    // Swallow K/L/RETURN and F10 (prevents Windows menu bar activation on F10)
                    if (vk == 0x4B || vk == 0x4C || vk == VK_RETURN || vk == VK_F10) {
                        return 0;
                    }
                }
            }
        }
    }

    if (IsModalInputActive()) {
        // Freeze 3D camera 100% by swallowing BOTH WM_INPUT and WM_MOUSEMOVE so GLFW receives zero deltas
        // (Our circular cursor still tracks GetCursorPos() smoothly from the OS!)
        if (msg == WM_INPUT || msg == WM_MOUSEMOVE) {
            return 0;
        }
        // Right-click (RETORNAR [RMB]) closes our modal cleanly without triggering multitool secondary fire
        if (msg == WM_RBUTTONDOWN || msg == WM_RBUTTONUP) {
            g_mouse_rmb_down.store(msg == WM_RBUTTONDOWN, std::memory_order_relaxed);
            if (msg == WM_RBUTTONDOWN) {
                g_cursor_pending_rclicks.fetch_add(1, std::memory_order_relaxed);
                std::lock_guard<std::mutex> lk(g_core_mtx);
                auto it = g_hotkey_counts.find(VK_RBUTTON);
                if (it != g_hotkey_counts.end()) it->second += 1;
                if (p_AkPostEventStr) {
                    p_AkPostEventStr("FE_BACK", 1ULL, 0, nullptr, nullptr, 0, nullptr, 0);
                }
            }
            return 0;
        }
        // ESC closes our modal cleanly without opening pause menu on top
        if (msg == WM_KEYDOWN && ((lparam & (1LL << 30)) == 0) && static_cast<int>(wparam) == VK_ESCAPE) {
            std::lock_guard<std::mutex> lk(g_core_mtx);
            auto it = g_hotkey_counts.find(VK_ESCAPE);
            if (it != g_hotkey_counts.end()) {
                it->second += 1;
                return 0;
            }
        }
        // TAB: close our modal immediately AND pass TAB through so NMS opens Inventory cleanly!
        if (msg == WM_KEYDOWN && ((lparam & (1LL << 30)) == 0) && static_cast<int>(wparam) == VK_TAB) {
            std::lock_guard<std::mutex> lk(g_core_mtx);
            auto it = g_hotkey_counts.find(VK_TAB);
            if (it != g_hotkey_counts.end()) it->second += 1;
        }
        if (msg == WM_LBUTTONDOWN || msg == WM_LBUTTONUP) {
        g_mouse_lmb_down.store(msg == WM_LBUTTONDOWN, std::memory_order_relaxed);
        if (msg == WM_LBUTTONDOWN) {
            g_cursor_pending_lclicks.fetch_add(1, std::memory_order_relaxed);
        }
        std::lock_guard<std::mutex> lk(g_core_mtx);
        if (msg == WM_LBUTTONDOWN) {
            POINT pt{};
            if (GetCursorPos(&pt) && ScreenToClient(hwnd, &pt)) {
                float ww = static_cast<float>(g_win_w.load(std::memory_order_relaxed));
                float wh = static_cast<float>(g_win_h.load(std::memory_order_relaxed));
                if (ww > 0 && wh > 0) {
                    float px = (pt.x / ww) * 100.0f;
                    float py = (pt.y / wh) * 100.0f;
                    for (auto& btn : g_buttons) {
                        const NativeModLayer* owner = nullptr;
                        for (const auto& l : g_layers) {
                            if (l.name == btn.layer_name && l.visible) { owner = &l; break; }
                        }
                        if (!owner || !IsButtonEnabledForLayer(*owner, btn.button_id)) continue;
                        if (px >= btn.x_pct && px <= btn.x_pct + btn.w_pct &&
                            py >= btn.y_pct && py <= btn.y_pct + btn.h_pct) {
                            btn.pending_clicks += 1;
                            if (p_AkPostEventStr) {
                                p_AkPostEventStr("FE_CLICK", 1ULL, 0, nullptr, nullptr, 0, nullptr, 0);
                            }
                            char cbuf[128];
                            std::snprintf(cbuf, sizeof(cbuf), "[CLICK] %s:%s at (%.1f%%, %.1f%%)",
                                          btn.layer_name.c_str(), btn.button_id.c_str(), px, py);
                            LogLayerEvent(cbuf);
                        }
                    }
                }
            }
        }
        return 0; // Prevent firing multitool while clicking native UI button
        }
    }

    return CallWindowProcW(g_orig_wndproc, hwnd, msg, wparam, lparam);
}

// ============================================================================
// Exported C-API for OrionCore SDK (Python / Lua / C#)
// ============================================================================
extern "C" {

static void LogCoexistenceStatus() {
    bool has_python =
        GetModuleHandleA("python310.dll") != nullptr ||
        GetModuleHandleA("python311.dll") != nullptr ||
        GetModuleHandleA("python312.dll") != nullptr ||
        GetModuleHandleA("python313.dll") != nullptr ||
        GetModuleHandleA("python3.dll") != nullptr;
    bool has_reshade = GetModuleHandleA("ReShade64.dll") != nullptr;
    if (has_python)
        LogLayerEvent("[COEXIST] Python runtime (pyMHF/NMS.py) detected — hook chaining & WndProc guard active.");
    if (has_reshade)
        LogLayerEvent("[COEXIST] ReShade64 detected — Vulkan/WndProc coexistence guard active.");
}

__declspec(dllexport) bool Orion_Init(uintptr_t nms_base) {
    if (g_initialized.load()) return true;
    if (!nms_base) return false;

    LogCoexistenceStatus();
    // Install native unhandled crash handler so Orion Mod Guard opens automatically if NMS.exe crashes
    SetUnhandledExceptionFilter(&OrionUnhandledCrashFilter);
    orion::diagnostics::ResourceTraceHook::Instance().Install();
    g_nms_base_cached = nms_base;
    ResolveAllRVAsDynamic(nms_base);
    char rbuf[640];
    std::snprintf(rbuf, sizeof(rbuf),
                  "[AOB_SCAN] TkAlloc=0x%llX Ctor=0x%llX Load=0x%llX Render=0x%llX Find=0x%llX Hash=0x%llX Input=0x%llX Helper=0x%llX WinH=0x%llX GlfwMode=0x%llX GlfwPos=0x%llX FE=0x%llX DoAct=0x%llX gApp=0x%llX peOff=0x%llX locOff=0x%llX",
                  (unsigned long long)g_rva_tk_alloc, (unsigned long long)g_rva_ngui_layer_ctor,
                  (unsigned long long)g_rva_ngui_load_from_metadata, (unsigned long long)g_rva_ngui_element_render,
                  (unsigned long long)g_rva_ngui_find_element_rec, (unsigned long long)g_rva_tk_hashed_ngui_element,
                  (unsigned long long)g_rva_input_mgr_update, (unsigned long long)g_rva_input_mgr_helper_call,
                  (unsigned long long)g_rva_get_window_holder, (unsigned long long)g_rva_glfw_set_input_mode,
                  (unsigned long long)g_rva_glfw_set_cursor_pos, (unsigned long long)g_rva_frontend_update_render,
                  (unsigned long long)g_rva_simple_interact_do_action, (unsigned long long)g_rva_gapplication,
                  (unsigned long long)g_off_player_env, (unsigned long long)g_off_pe_location);
    LogLayerEvent(rbuf);

    if (g_rva_tk_alloc)               p_TkAlloc          = reinterpret_cast<fn_TkAlloc>(nms_base + g_rva_tk_alloc);
    if (g_rva_ngui_layer_ctor)        p_NGuiLayerCtor    = reinterpret_cast<fn_NGuiLayerCtor>(nms_base + g_rva_ngui_layer_ctor);
    if (g_rva_ngui_find_element_rec)  p_FindElementRec   = reinterpret_cast<fn_FindElementRec>(nms_base + g_rva_ngui_find_element_rec);
    if (g_rva_tk_hashed_ngui_element) p_HashedNGuiElem   = reinterpret_cast<fn_HashedNGuiElement>(nms_base + g_rva_tk_hashed_ngui_element);
    if (g_rva_get_window_holder)      p_GetWindowHolder  = reinterpret_cast<fn_GetWindowHolder>(nms_base + g_rva_get_window_holder);
    if (g_rva_glfw_set_input_mode)    p_GlfwSetInputMode = reinterpret_cast<fn_GlfwSetInputMode>(nms_base + g_rva_glfw_set_input_mode);
    if (g_rva_glfw_set_cursor_pos)    p_GlfwSetCursorPos = reinterpret_cast<fn_GlfwSetCursorPos>(nms_base + g_rva_glfw_set_cursor_pos);

    HMODULE hNms = GetModuleHandleW(nullptr);
    if (hNms) {
        p_AkPostEventStr = reinterpret_cast<fn_AkPostEventStr>(GetProcAddress(
            hNms,
            "?PostEvent@SoundEngine@AK@@YAIPEBD_KIP6AXW4AkCallbackType@@PEAUAkCallbackInfo@@@ZPEAXIPEAUAkExternalSourceInfo@@I@Z"));
        if (!p_AkPostEventStr) {
            p_AkPostEventStr = reinterpret_cast<fn_AkPostEventStr>(GetProcAddress(
                hNms,
                "?PostEvent@SoundEngine@AK@@YAKPEBD_KKP6AXW4AkCallbackType@@PEAUAkCallbackInfo@@@ZPEAXKPEAUAkExternalSourceInfo@@K@Z"));
        }
        p_AkSetStateStr = reinterpret_cast<fn_AkSetStateStr>(GetProcAddress(
            hNms, "?SetState@SoundEngine@AK@@YA?AW4AKRESULT@@PEBD0@Z"));
        p_AkGetStateStr = reinterpret_cast<fn_AkGetStateStr>(GetProcAddress(
            hNms, "?GetState@Query@SoundEngine@AK@@YA?AW4AKRESULT@@PEBDAEAI@Z"));
        p_AkGetRTPCValueStr = reinterpret_cast<fn_AkGetRTPCValueStr>(GetProcAddress(
            hNms, "?GetRTPCValue@Query@SoundEngine@AK@@YA?AW4AKRESULT@@PEBD_KIAEAMAEAW4RTPCValue_type@123@@Z"));
    }

    // Fail-safe hook installation: never crash NMS if any AOB failed or user disabled a hook in orion_offsets.ini
    const auto& ext_cfg = orion::reflection::OffsetsConfig::Instance();
    if (ext_cfg.IsSafeMode()) {
        LogLayerEvent("[SAFE_MODE] safe_mode=true in orion_offsets.ini — skipping native hooks");
        g_initialized.store(true);
        return true;
    }
    if (ext_cfg.IsHookEnabled("wwise_music_observer", true)) {
        if (p_AkPostEventStr) {
            InstallDetour(reinterpret_cast<uintptr_t>(p_AkPostEventStr), reinterpret_cast<void*>(&Hook_AkPostEventStr), 14,
                          g_hookAkPostEvent, reinterpret_cast<void**>(&orig_AkPostEventStr));
        }
        if (p_AkSetStateStr) {
            InstallDetour(reinterpret_cast<uintptr_t>(p_AkSetStateStr), reinterpret_cast<void*>(&Hook_AkSetStateStr), 14,
                          g_hookAkSetState, reinterpret_cast<void**>(&orig_AkSetStateStr));
        }
    }
    if (ext_cfg.IsHookEnabled("ngui_ui", true)) {
        if (!g_rva_ngui_load_from_metadata || !g_rva_ngui_element_render) {
            LogLayerEvent("[SAFE_MODE] Core NGui AOBs missing — skipping hooks to prevent crash");
            return false;
        }
        if (!InstallDetour(nms_base + g_rva_ngui_load_from_metadata, reinterpret_cast<void*>(&Hook_LoadFromMetadata), 15,
                           g_hookLoadMeta, reinterpret_cast<void**>(&orig_LoadFromMeta))) {
            return false;
        }
        if (!InstallDetour(nms_base + g_rva_ngui_element_render, reinterpret_cast<void*>(&Hook_NGuiElementRender), 15,
                           g_hookNGuiRender, reinterpret_cast<void**>(&orig_NGuiRender))) {
            RemoveDetour(g_hookLoadMeta);
            return false;
        }
    }
    g_nms_base_cached = nms_base;
    g_input_cursor_hook_allowed.store(
        ext_cfg.IsHookEnabled("input_cursor", true) && g_rva_input_mgr_update && g_rva_input_mgr_helper_call,
        std::memory_order_relaxed);
    if (ext_cfg.IsHookEnabled("frontend_tracker", true) && g_rva_frontend_update_render) {
        InstallDetour(nms_base + g_rva_frontend_update_render, reinterpret_cast<void*>(&Hook_FrontendUpdateRender), 14,
                      g_hookFrontendUpd, reinterpret_cast<void**>(&orig_FrontendUpd));
    }
    if (ext_cfg.IsHookEnabled("world_interact", true) && g_rva_simple_interact_do_action) {
        InstallDetour(nms_base + g_rva_simple_interact_do_action, reinterpret_cast<void*>(&Hook_SimpleInteractDoAction), 17,
                      g_hookSimpleDoAct, reinterpret_cast<void**>(&orig_SimpleDoAct));
    }
    if (ext_cfg.IsHookEnabled("ship_mesh_refresh", true) && g_rva_ship_mesh_refresh) {
        InstallDetour(nms_base + g_rva_ship_mesh_refresh, reinterpret_cast<void*>(&Hook_ShipMeshRefresh), 14,
                      g_hookShipMeshRef, reinterpret_cast<void**>(&orig_ShipMeshRef));
    }

    EnsureWndProcAttached();

    // Initialize native miniaudio engine
    {
        std::lock_guard<std::mutex> alk(g_audio_mtx);
        if (ma_engine_init(nullptr, &g_ma_engine) == MA_SUCCESS) {
            g_audio_ready = true;
            {
                ma_uint32 ch = ma_engine_get_channels(&g_ma_engine);
                ma_uint32 sr = ma_engine_get_sample_rate(&g_ma_engine);
                ma_lpf_node_config lpf_cfg = ma_lpf_node_config_init(ch, sr, 20000.0, 2);
                if (ma_lpf_node_init(ma_engine_get_node_graph(&g_ma_engine), &lpf_cfg, nullptr, &g_music_lpf_node) == MA_SUCCESS) {
                    ma_node_attach_output_bus(&g_music_lpf_node, 0, ma_engine_get_endpoint(&g_ma_engine), 0);
                    g_music_lpf_ready = true;
                }
            }
        }
    }

    g_initialized.store(true);
    LogLayerEvent("[ORION_CORE_V2] Initialized (NGui + WndProc + miniaudio)");
    return true;
}

__declspec(dllexport) void Orion_Shutdown() {
    if (!g_initialized.load()) return;
    if (g_hwnd && g_orig_wndproc) {
        // Coexistence guard: only restore WndProc if no other overlay/mod (pyMHF/ReShade/Steam) chained on top
        if (GetWindowLongPtrW(g_hwnd, GWLP_WNDPROC) == reinterpret_cast<LONG_PTR>(&Hook_WndProc)) {
            SetWindowLongPtrW(g_hwnd, GWLP_WNDPROC, reinterpret_cast<LONG_PTR>(g_orig_wndproc));
        } else {
            LogLayerEvent("[COEXIST] Preserving external WndProc hook chained above Orion during shutdown.");
        }
        g_orig_wndproc = nullptr;
    }
    RemoveDetour(g_hookAkSetState);
    RemoveDetour(g_hookAkPostEvent);
    RemoveDetour(g_hookShipMeshRef);
    RemoveDetour(g_hookSimpleDoAct);
    RemoveDetour(g_hookFrontendUpd);
    RemoveDetour(g_hookInputUpdate);
    RemoveDetour(g_hookNGuiRender);
    RemoveDetour(g_hookLoadMeta);
    {
        std::lock_guard<std::mutex> dlk(g_dyn_hook_mtx);
        for (size_t i = 0; i < orion::microkernel::MAX_DYNAMIC_HOOKS; ++i) {
            if (g_dyn_hooks[i].active) {
                DWORD old_prot = 0;
                if (VirtualProtect(g_dyn_hooks[i].target, g_dyn_hooks[i].patch_len, PAGE_EXECUTE_READWRITE, &old_prot)) {
                    std::memcpy(g_dyn_hooks[i].target, g_dyn_hooks[i].orig_bytes, g_dyn_hooks[i].patch_len);
                    VirtualProtect(g_dyn_hooks[i].target, g_dyn_hooks[i].patch_len, old_prot, &old_prot);
                    FlushInstructionCache(GetCurrentProcess(), g_dyn_hooks[i].target, g_dyn_hooks[i].patch_len);
                }
                if (g_dyn_hooks[i].trampoline) {
                    VirtualFree(g_dyn_hooks[i].trampoline, 0, MEM_RELEASE);
                }
                g_dyn_hooks[i] = orion::microkernel::DynamicHookSlot{};
            }
        }
    }
    {
        std::lock_guard<std::mutex> alk(g_audio_mtx);
        for (auto& kv : g_sounds) {
            if (kv.second) {
                ma_sound_uninit(kv.second);
                delete kv.second;
            }
        }
        g_sounds.clear();
        for (auto& kv : g_mem_sounds) {
            if (kv.second) {
                ma_decoder_uninit(&kv.second->decoder);
                delete kv.second;
            }
        }
        g_mem_sounds.clear();
        if (g_music_lpf_ready) {
            ma_lpf_node_uninit(&g_music_lpf_node, nullptr);
            g_music_lpf_ready = false;
        }
        if (g_audio_ready) {
            ma_engine_uninit(&g_ma_engine);
            g_audio_ready = false;
        }
    }
    g_initialized.store(false);
}

__declspec(dllexport) bool Orion_RegisterNativeLayer(const char* name, const char* mbin_path, bool capture_mouse) {
    if (!name || !mbin_path) return false;
    std::lock_guard<std::mutex> lk(g_core_mtx);
    for (auto& l : g_layers) {
        if (l.name == name) {
            l.mbin_path = mbin_path;
            l.capture_mouse = capture_mouse;
            return true;
        }
    }
    NativeModLayer nl;
    nl.name = name;
    nl.mbin_path = mbin_path;
    nl.capture_mouse = capture_mouse;
    g_layers.push_back(std::move(nl));
    return true;
}

__declspec(dllexport) void Orion_SetLayerVisible(const char* name, bool visible) {
    if (!name) return;
    bool modal_now = false;
    {
        std::lock_guard<std::mutex> lk(g_core_mtx);
        for (auto& l : g_layers) {
            if (l.name == name) {
                l.visible = visible;
                break;
            }
        }
        modal_now = AnyModalLayerVisibleLocked();
        if (modal_now) {
            EnsureInputMgrDetourInstalled();
        }
    }
    g_modal_open.store(modal_now, std::memory_order_release);
}

__declspec(dllexport) void Orion_SetLayerText(const char* layer_name, const char* elem_id, const char* text_utf8) {
    if (!layer_name || !elem_id || !text_utf8) return;
    std::lock_guard<std::mutex> lk(g_core_mtx);
    for (auto& l : g_layers) {
        if (l.name == layer_name) {
            l.text_values[elem_id] = text_utf8;
            l.dirty_texts.push_back(elem_id);
            break;
        }
    }
}

__declspec(dllexport) void Orion_RegisterHotkey(int32_t vk_code) {
    std::lock_guard<std::mutex> lk(g_core_mtx);
    if (g_hotkey_counts.find(vk_code) == g_hotkey_counts.end()) {
        g_hotkey_counts[vk_code] = 0;
    }
    if (vk_code >= 0 && vk_code < 256) {
        g_hotkey_registered[vk_code].store(true, std::memory_order_relaxed);
    }
}

__declspec(dllexport) int32_t Orion_ConsumeHotkey(int32_t vk_code) {
    std::lock_guard<std::mutex> lk(g_core_mtx);
    auto it = g_hotkey_counts.find(vk_code);
    if (it == g_hotkey_counts.end()) return 0;
    int32_t c = it->second;
    it->second = 0;
    return c;
}

__declspec(dllexport) void Orion_RegisterButton(const char* layer_name, const char* btn_id,
                                                float x_pct, float y_pct, float w_pct, float h_pct) {
    if (!layer_name || !btn_id) return;
    std::lock_guard<std::mutex> lk(g_core_mtx);
    for (auto& b : g_buttons) {
        if (b.layer_name == layer_name && b.button_id == btn_id) {
            b.x_pct = x_pct; b.y_pct = y_pct; b.w_pct = w_pct; b.h_pct = h_pct;
            return;
        }
    }
    HitButton hb;
    hb.layer_name = layer_name;
    hb.button_id = btn_id;
    hb.x_pct = x_pct; hb.y_pct = y_pct; hb.w_pct = w_pct; hb.h_pct = h_pct;
    g_buttons.push_back(std::move(hb));
}

__declspec(dllexport) int32_t Orion_ConsumeButtonClicks(const char* layer_name, const char* btn_id) {
    if (!layer_name || !btn_id) return 0;
    std::lock_guard<std::mutex> lk(g_core_mtx);
    for (auto& b : g_buttons) {
        if (b.layer_name == layer_name && b.button_id == btn_id) {
            int32_t c = b.pending_clicks;
            b.pending_clicks = 0;
            return c;
        }
    }
    return 0;
}

__declspec(dllexport) int32_t Orion_PlaySoundEx(const char* utf8_path, float volume, bool loop, bool stream, bool bypass_muffle) {
    if (!utf8_path) return 0;
    std::wstring wpath = Utf8ToWideAudio(utf8_path);
    if (wpath.empty()) return 0;
    std::lock_guard<std::mutex> alk(g_audio_mtx);
    if (!g_audio_ready) return 0;
    auto* snd = new ma_sound{};
    ma_uint32 flags = MA_SOUND_FLAG_ASYNC | (stream ? MA_SOUND_FLAG_STREAM : 0);
    if (ma_sound_init_from_file_w(&g_ma_engine, wpath.c_str(), flags, nullptr, nullptr, snd) != MA_SUCCESS) {
        delete snd;
        return 0;
    }
    if (!bypass_muffle && g_music_lpf_ready) {
        ma_node_attach_output_bus(snd, 0, &g_music_lpf_node, 0);
    }
    ma_sound_set_volume(snd, volume);
    ma_sound_set_looping(snd, loop ? MA_TRUE : MA_FALSE);
    ma_sound_start(snd);
    int32_t id = g_next_sound_id++;
    g_sounds[id] = snd;
    return id;
}

__declspec(dllexport) int32_t Orion_PlaySound(const char* file_path, float volume, bool loop) {
    return Orion_PlaySoundEx(file_path, volume, loop, false, false);
}

__declspec(dllexport) int32_t Orion_PlaySoundFromMemoryEx(const uint8_t* data, uint32_t len, float volume, bool loop, bool bypass_muffle) {
    if (!data || len == 0) return 0;
    std::lock_guard<std::mutex> alk(g_audio_mtx);
    if (!g_audio_ready) return 0;
    auto* mem = new MemorySoundData{};
    mem->bytes.assign(data, data + len);
    if (ma_decoder_init_memory(mem->bytes.data(), mem->bytes.size(), nullptr, &mem->decoder) != MA_SUCCESS) {
        delete mem;
        return 0;
    }
    auto* snd = new ma_sound{};
    if (ma_sound_init_from_data_source(&g_ma_engine, &mem->decoder, 0, nullptr, snd) != MA_SUCCESS) {
        ma_decoder_uninit(&mem->decoder);
        delete mem;
        delete snd;
        return 0;
    }
    if (!bypass_muffle && g_music_lpf_ready) {
        ma_node_attach_output_bus(snd, 0, &g_music_lpf_node, 0);
    }
    ma_sound_set_volume(snd, volume);
    ma_sound_set_looping(snd, loop ? MA_TRUE : MA_FALSE);
    ma_sound_start(snd);
    int32_t id = g_next_sound_id++;
    g_sounds[id] = snd;
    g_mem_sounds[id] = mem;
    return id;
}

__declspec(dllexport) int32_t Orion_PlaySoundFromMemory(const uint8_t* data, uint32_t len, float volume, bool loop) {
    return Orion_PlaySoundFromMemoryEx(data, len, volume, loop, false);
}

__declspec(dllexport) bool Orion_SetAudioMuffle(float amount) {
    std::lock_guard<std::mutex> alk(g_audio_mtx);
    if (!g_audio_ready || !g_music_lpf_ready) return false;
    float a = amount < 0.0f ? 0.0f : (amount > 1.0f ? 1.0f : amount);
    g_music_muffle_amount = a;
    // Exponential frequency sweep: 0.0 -> 20000 Hz (crystal clear), 1.0 -> 650 Hz (warm muffled UI effect)
    double cutoff = 20000.0 * std::pow(650.0 / 20000.0, static_cast<double>(a));
    ma_uint32 ch = ma_engine_get_channels(&g_ma_engine);
    ma_uint32 sr = ma_engine_get_sample_rate(&g_ma_engine);
    ma_lpf_config cfg = ma_lpf_config_init(ma_format_f32, ch, sr, cutoff, 2);
    ma_lpf_node_reinit(&cfg, &g_music_lpf_node);
    return true;
}

__declspec(dllexport) bool Orion_MuteVanillaMusic(bool mute) {
    using AkIsInit_t = bool(*)();
    using AkMuteBgm_t = void(*)(bool);
    static AkIsInit_t fn_is_init = nullptr;
    static AkMuteBgm_t fn_mute_bgm = nullptr;
    static bool resolved = false;
    if (!resolved) {
        resolved = true;
        HMODULE hExe = GetModuleHandleA(nullptr);
        if (hExe) {
            fn_is_init = reinterpret_cast<AkIsInit_t>(GetProcAddress(hExe, "?IsInitialized@SoundEngine@AK@@YA_NXZ"));
            fn_mute_bgm = reinterpret_cast<AkMuteBgm_t>(GetProcAddress(hExe, "?MuteBackgroundMusic@SoundEngine@AK@@YAX_N@Z"));
        }
    }
    if (!fn_mute_bgm) return false;
    if (fn_is_init && !fn_is_init()) return false;
    __try {
        fn_mute_bgm(mute);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

__declspec(dllexport) void Orion_StopSound(int32_t sound_id) {
    std::lock_guard<std::mutex> alk(g_audio_mtx);
    auto it = g_sounds.find(sound_id);
    if (it != g_sounds.end()) {
        if (it->second) {
            ma_sound_stop(it->second);
            ma_sound_uninit(it->second);
            delete it->second;
        }
        g_sounds.erase(it);
    }
    auto mit = g_mem_sounds.find(sound_id);
    if (mit != g_mem_sounds.end()) {
        if (mit->second) {
            ma_decoder_uninit(&mit->second->decoder);
            delete mit->second;
        }
        g_mem_sounds.erase(mit);
    }
}

__declspec(dllexport) bool Orion_SetSoundVolume(int32_t sound_id, float volume) {
    std::lock_guard<std::mutex> alk(g_audio_mtx);
    auto it = g_sounds.find(sound_id);
    if (it == g_sounds.end() || !it->second) return false;
    float clamped = volume < 0.0f ? 0.0f : (volume > 2.0f ? 2.0f : volume);
    ma_sound_set_volume(it->second, clamped);
    return true;
}

__declspec(dllexport) bool Orion_IsSoundPlaying(int32_t sound_id) {
    std::lock_guard<std::mutex> alk(g_audio_mtx);
    auto it = g_sounds.find(sound_id);
    if (it == g_sounds.end() || !it->second) return false;
    return ma_sound_is_playing(it->second) == MA_TRUE;
}

__declspec(dllexport) int32_t Orion_GetSoundPositionMs(int32_t sound_id) {
    std::lock_guard<std::mutex> alk(g_audio_mtx);
    auto it = g_sounds.find(sound_id);
    if (it == g_sounds.end() || !it->second) return 0;
    float sec = 0.0f;
    if (ma_sound_get_cursor_in_seconds(it->second, &sec) != MA_SUCCESS || sec < 0.0f) return 0;
    return static_cast<int32_t>(sec * 1000.0f);
}

__declspec(dllexport) int32_t Orion_GetSoundDurationMs(int32_t sound_id) {
    std::lock_guard<std::mutex> alk(g_audio_mtx);
    auto it = g_sounds.find(sound_id);
    if (it == g_sounds.end() || !it->second) return 0;
    float sec = 0.0f;
    if (ma_sound_get_length_in_seconds(it->second, &sec) != MA_SUCCESS || sec <= 0.0f) return 0;
    return static_cast<int32_t>(sec * 1000.0f);
}

__declspec(dllexport) bool Orion_FadeSound(int32_t sound_id, float target_vol, int32_t fade_ms) {
    std::lock_guard<std::mutex> alk(g_audio_mtx);
    auto it = g_sounds.find(sound_id);
    if (it == g_sounds.end() || !it->second) return false;
    float clamped = target_vol < 0.0f ? 0.0f : (target_vol > 2.0f ? 2.0f : target_vol);
    float cur = ma_sound_get_volume(it->second);
    ma_uint64 ms = fade_ms > 0 ? static_cast<ma_uint64>(fade_ms) : 0;
    ma_sound_set_fade_in_milliseconds(it->second, cur, clamped, ms);
    return true;
}

__declspec(dllexport) bool Orion_AnalyzeAudioFile(const char* utf8_path, int32_t* out_duration_ms, float* out_rms, float* out_peak, float* out_energy) {
    if (!utf8_path) return false;
    std::wstring wpath = Utf8ToWideAudio(utf8_path);
    if (wpath.empty()) return false;
    ma_decoder_config cfg = ma_decoder_config_init(ma_format_f32, 1, 22050);
    ma_decoder dec{};
    if (ma_decoder_init_file_w(wpath.c_str(), &cfg, &dec) != MA_SUCCESS) return false;
    bool ok = AnalyzeDecoderMetrics(&dec, out_duration_ms, out_rms, out_peak, out_energy);
    ma_decoder_uninit(&dec);
    return ok;
}

__declspec(dllexport) bool Orion_AnalyzeAudioMemory(const uint8_t* data, uint32_t len, int32_t* out_duration_ms, float* out_rms, float* out_peak, float* out_energy) {
    if (!data || len == 0) return false;
    ma_decoder_config cfg = ma_decoder_config_init(ma_format_f32, 1, 22050);
    ma_decoder dec{};
    if (ma_decoder_init_memory(data, len, &cfg, &dec) != MA_SUCCESS) return false;
    bool ok = AnalyzeDecoderMetrics(&dec, out_duration_ms, out_rms, out_peak, out_energy);
    ma_decoder_uninit(&dec);
    return ok;
}

__declspec(dllexport) bool Orion_WwiseGetRTPC(const char* name, float* out_value) {
    if (!name || !name[0] || !p_AkGetRTPCValueStr || !out_value) return false;
    float val = 0.0f;
    int32_t vtype = 0;
    __try {
        int32_t res = p_AkGetRTPCValueStr(name, 0xFFFFFFFFFFFFFFFFULL, 0, &val, &vtype);
        if (res == 1) { // AK_Success
            *out_value = val;
            return true;
        }
    } __except (EXCEPTION_EXECUTE_HANDLER) {}
    return false;
}

__declspec(dllexport) bool Orion_WwiseGetState(const char* group, uint32_t* out_state_id) {
    if (!group || !group[0] || !p_AkGetStateStr || !out_state_id) return false;
    uint32_t st = 0;
    __try {
        int32_t res = p_AkGetStateStr(group, &st);
        if (res == 1) { // AK_Success
            *out_state_id = st;
            return true;
        }
    } __except (EXCEPTION_EXECUTE_HANDLER) {}
    return false;
}

__declspec(dllexport) bool Orion_SeekSoundMs(int32_t sound_id, int32_t ms) {
    std::lock_guard<std::mutex> alk(g_audio_mtx);
    auto it = g_sounds.find(sound_id);
    if (it == g_sounds.end() || !it->second) return false;
    ma_uint32 sr = ma_engine_get_sample_rate(&g_ma_engine);
    if (sr == 0) sr = 48000;
    ma_uint64 frame = ms > 0 ? static_cast<ma_uint64>((static_cast<double>(ms) / 1000.0) * sr) : 0;
    return ma_sound_seek_to_pcm_frame(it->second, frame) == MA_SUCCESS;
}

__declspec(dllexport) bool Orion_SetSoundPaused(int32_t sound_id, bool paused) {
    std::lock_guard<std::mutex> alk(g_audio_mtx);
    auto it = g_sounds.find(sound_id);
    if (it == g_sounds.end() || !it->second) return false;
    return (paused ? ma_sound_stop(it->second) : ma_sound_start(it->second)) == MA_SUCCESS;
}

__declspec(dllexport) void Orion_GetDiagnostics(int32_t* out_in_world, int32_t* out_native_renders,
                                                int32_t* out_audio_ready, int32_t* out_w, int32_t* out_h) {
    uint64_t now = GetTickCount64();
    uint64_t last = g_last_hud_render_tick.load(std::memory_order_relaxed);
    if (out_in_world)       *out_in_world       = (last > 0 && (now - last) < 1500) ? 1 : 0;
    if (out_native_renders) *out_native_renders = g_native_render_count.load(std::memory_order_relaxed);
    if (out_audio_ready)    *out_audio_ready    = g_audio_ready ? 1 : 0;
    if (out_w)              *out_w              = g_win_w.load(std::memory_order_relaxed);
    if (out_h)              *out_h              = g_win_h.load(std::memory_order_relaxed);
}

__declspec(dllexport) void Orion_AttachLayerToFrontendPage(const char* name, const char* page_substring) {
    if (!name) return;
    std::lock_guard<std::mutex> lk(g_core_mtx);
    for (auto& l : g_layers) {
        if (l.name == name) {
            l.attach_page_filter = page_substring ? page_substring : "";
            if (!l.attach_page_filter.empty()) {
                l.capture_mouse = false; // Attached panels share the native page's own cursor/camera lock
            }
            break;
        }
    }
}

__declspec(dllexport) void Orion_SetElementVisible(const char* layer_name, const char* elem_id, bool visible) {
    if (!layer_name || !elem_id) return;
    std::lock_guard<std::mutex> lk(g_core_mtx);
    for (auto& l : g_layers) {
        if (l.name == layer_name) {
            auto& m = l.pending_mutations[elem_id];
            m.elem_id = elem_id;
            m.has_visible = true;
            m.visible = visible;
            break;
        }
    }
}

__declspec(dllexport) void Orion_SetElementWidthPct(const char* layer_name, const char* elem_id, float w_pct) {
    if (!layer_name || !elem_id) return;
    std::lock_guard<std::mutex> lk(g_core_mtx);
    for (auto& l : g_layers) {
        if (l.name == layer_name) {
            auto& m = l.pending_mutations[elem_id];
            m.elem_id = elem_id;
            m.has_width = true;
            m.width = w_pct;
            break;
        }
    }
}

__declspec(dllexport) void Orion_SetElementPosPct(const char* layer_name, const char* elem_id, float x_pct, float y_pct) {
    if (!layer_name || !elem_id) return;
    std::lock_guard<std::mutex> lk(g_core_mtx);
    for (auto& l : g_layers) {
        if (l.name == layer_name) {
            auto& m = l.pending_mutations[elem_id];
            m.elem_id = elem_id;
            m.has_pos = true;
            m.pos_x = x_pct;
            m.pos_y = y_pct;
            break;
        }
    }
}

__declspec(dllexport) uint32_t Orion_PlayNativeSFX(const char* event_name, uint64_t game_obj_id) {
    if (!event_name || !event_name[0] || !p_AkPostEventStr) return 0;
    return p_AkPostEventStr(event_name, game_obj_id ? game_obj_id : 1ULL, 0, nullptr, nullptr, 0, nullptr, 0);
}

__declspec(dllexport) int32_t Orion_GetFrontendState() {
    return g_last_frontend_state.load(std::memory_order_relaxed);
}

__declspec(dllexport) int32_t Orion_GetActiveFrontendPage(char* out_buf, int32_t buf_len) {
    if (!out_buf || buf_len <= 0) return 0;
    std::lock_guard<std::mutex> lk(g_core_mtx);
    int32_t n = static_cast<int32_t>(g_active_frontend_page.size());
    if (n >= buf_len) n = buf_len - 1;
    std::memcpy(out_buf, g_active_frontend_page.c_str(), n);
    out_buf[n] = '\0';
    return n;
}

// ============================================================================
// SEH-Protected Safe Internal Memory Readers (100% Crash-Free!)
// ============================================================================
__declspec(dllexport) bool Orion_SafeReadFloat(uint64_t addr, float* out_val) {
    return orion::memory::ReadF32(static_cast<uintptr_t>(addr), out_val);
}

__declspec(dllexport) bool Orion_SafeReadInt32(uint64_t addr, int32_t* out_val) {
    return orion::memory::ReadI32(static_cast<uintptr_t>(addr), out_val);
}

__declspec(dllexport) bool Orion_SafeReadU64(uint64_t addr, uint64_t* out_val) {
    return orion::memory::ReadU64(static_cast<uintptr_t>(addr), out_val);
}

__declspec(dllexport) bool Orion_GetAudioSettings(float* out_music, float* out_sfx, float* out_voice) {
    if (out_music) *out_music = 1.0f;
    if (out_sfx)   *out_sfx   = 1.0f;
    if (out_voice) *out_voice = 1.0f;
    if (!g_nms_base_cached || !g_rva_gapplication || !g_off_user_settings) return false;
    uint64_t app_val = 0;
    if (!Orion_SafeReadU64(g_nms_base_cached + g_rva_gapplication, &app_val) || app_val <= 0x10000ULL) {
        return false;
    }
    uintptr_t us = static_cast<uintptr_t>(app_val) + g_off_user_settings;
    int32_t mv = -1, sv = -1, vv = -1;
    bool ok = false;
    if (Orion_SafeReadInt32(us + g_off_us_music_vol, &mv) && mv >= 0 && mv <= 100) {
        if (out_music) *out_music = static_cast<float>(mv) / 100.0f;
        ok = true;
    }
    if (Orion_SafeReadInt32(us + g_off_us_sfx_vol, &sv) && sv >= 0 && sv <= 100) {
        if (out_sfx) *out_sfx = static_cast<float>(sv) / 100.0f;
    }
    if (Orion_SafeReadInt32(us + g_off_us_voice_vol, &vv) && vv >= 0 && vv <= 100) {
        if (out_voice) *out_voice = static_cast<float>(vv) / 100.0f;
    }
    return ok;
}

__declspec(dllexport) float Orion_GetMusicVolume() {
    float m = 1.0f;
    Orion_GetAudioSettings(&m, nullptr, nullptr);
    return m;
}

__declspec(dllexport) int32_t Orion_GetLiveTelemetry(
    int32_t* out_loc, int32_t* out_planet_idx,
    float* out_temp, float* out_storm_temp, float* out_tox, float* out_rad) {
    int32_t flags = 0; // bit0=loc ok, bit1=hazard ok
    uintptr_t pe = 0;
    if (g_nms_base_cached && g_rva_gapplication && g_off_player_env) {
        uint64_t app_val = 0;
        if (Orion_SafeReadU64(g_nms_base_cached + g_rva_gapplication, &app_val) && app_val > 0x10000ULL) {
            pe = static_cast<uintptr_t>(app_val) + g_off_player_env;
        }
    }
    int32_t loc = -1;
    int32_t planet_idx = 0;

    if (pe) {
        // 1. Live Player Location Enum (cGcPlayerEnvironment::meLocationStable)
        if (Orion_SafeReadInt32(pe + g_off_pe_location, &loc) && loc >= 0 && loc <= 0x10) {
            if (out_loc) *out_loc = loc;
            flags |= 1;
        }
        int32_t pidx = 0;
        if (Orion_SafeReadInt32(pe + 0x2BC, &pidx) && pidx >= 0 && pidx < 6) {
            planet_idx = pidx;
        }

        // 2. Live Smoothed Player Environment Hazards (cTkSmoothCD<float>, verified live against NMS HUD):
        //    +0x610 = Current Temperature (C), +0x61C = Current Toxicity, +0x628 = Current Radiation
        //    +0x140 = Target/Base Temperature (C)
        float t_cur = 0.0f, t_base = 0.0f, tox_cur = 0.0f, rad_cur = 0.0f;
        if (Orion_SafeReadFloat(pe + 0x610, &t_cur) &&
            Orion_SafeReadFloat(pe + 0x140, &t_base) &&
            Orion_SafeReadFloat(pe + 0x61C, &tox_cur) &&
            Orion_SafeReadFloat(pe + 0x628, &rad_cur)) {
            if (t_cur == t_cur && tox_cur == tox_cur && rad_cur == rad_cur &&
                t_cur >= -300.0f && t_cur <= 500.0f &&
                tox_cur >= -10.0f && tox_cur <= 500.0f &&
                rad_cur >= -10.0f && rad_cur <= 500.0f) {
                if (out_temp)       *out_temp = t_cur;
                if (out_storm_temp) *out_storm_temp = t_base;
                if (out_tox)        *out_tox = tox_cur;
                if (out_rad)        *out_rad = rad_cur;
                flags |= 2;
            }
        }
    }
    if (out_planet_idx) *out_planet_idx = planet_idx;
    return flags;
}

__declspec(dllexport) bool Orion_IsStormActive(float* out_strength) {
    if (out_strength) *out_strength = 0.0f;
    if (!g_nms_base_cached || !g_rva_gapplication || !g_off_solar_system ||
        !g_off_solar_is_storm || !g_off_gapp_storm_strength) {
        return false;
    }
    uint64_t app_val = 0;
    if (!Orion_SafeReadU64(g_nms_base_cached + g_rva_gapplication, &app_val) || app_val <= 0x10000ULL) {
        return false;
    }
    uint64_t solar = 0;
    if (!Orion_SafeReadU64(static_cast<uintptr_t>(app_val) + g_off_solar_system, &solar) || solar <= 0x10000ULL) {
        return false;
    }
    uint8_t solar_storm = 0;
    if (!orion::memory::ReadU8(static_cast<uintptr_t>(solar) + g_off_solar_is_storm, &solar_storm) || solar_storm == 0) {
        return false;
    }
    float strength = 0.0f;
    if (!Orion_SafeReadFloat(static_cast<uintptr_t>(app_val) + g_off_gapp_storm_strength, &strength)) {
        return false;
    }
    if (strength != strength || strength < 0.0f || strength > 10.0f) {
        return false;
    }
    if (out_strength) *out_strength = strength;
    return strength > 0.05f;
}

__declspec(dllexport) bool Orion_IsNearSettlement(float max_radius_meters) {
    if (max_radius_meters <= 1.0f) max_radius_meters = 260.0f;
    if (!g_nms_base_cached || !g_rva_gapplication || !g_off_solar_system ||
        !g_off_solar_cur_planet || !g_off_solar_planet_count || !g_off_planet_stride ||
        !g_off_gapp_player_pos) {
        return false;
    }
    uint64_t app_val = 0;
    if (!Orion_SafeReadU64(g_nms_base_cached + g_rva_gapplication, &app_val) || app_val <= 0x10000ULL) {
        return false;
    }
    uint64_t solar = 0;
    if (!Orion_SafeReadU64(static_cast<uintptr_t>(app_val) + g_off_solar_system, &solar) || solar <= 0x10000ULL) {
        return false;
    }
    float px = 0.0f, py = 0.0f, pz = 0.0f;
    uintptr_t pos_addr = static_cast<uintptr_t>(app_val) + g_off_gapp_player_pos;
    if (!Orion_SafeReadFloat(pos_addr, &px) ||
        !Orion_SafeReadFloat(pos_addr + 4, &py) ||
        !Orion_SafeReadFloat(pos_addr + 8, &pz)) {
        return false;
    }
    int32_t cur_idx = 0, p_count = 0;
    if (!Orion_SafeReadInt32(static_cast<uintptr_t>(solar) + g_off_solar_cur_planet, &cur_idx) ||
        !Orion_SafeReadInt32(static_cast<uintptr_t>(solar) + g_off_solar_planet_count, &p_count) ||
        p_count <= 0 || p_count > 16) {
        return false;
    }
    if (cur_idx < 0) cur_idx = 0;
    if (cur_idx >= p_count) cur_idx = p_count - 1;

    uintptr_t planet = static_cast<uintptr_t>(solar) + static_cast<uintptr_t>(cur_idx) * g_off_planet_stride;
    int32_t b_count = 0;
    uint64_t b_ptr = 0;
    if (!Orion_SafeReadInt32(planet + g_off_planet_buildings_count, &b_count) ||
        !Orion_SafeReadU64(planet + g_off_planet_buildings_ptr, &b_ptr) ||
        b_count <= 0 || b_ptr <= 0x10000ULL) {
        return false;
    }
    if (b_count > 512) b_count = 512;

    const float max_r2 = max_radius_meters * max_radius_meters;
    constexpr uint64_t kSettlementClassMask = 0x0E07FFF000000000ULL;

    for (int32_t i = 0; i < b_count; ++i) {
        uint64_t bld = 0;
        if (!Orion_SafeReadU64(static_cast<uintptr_t>(b_ptr) + static_cast<uintptr_t>(i) * 8, &bld) || bld <= 0x10000ULL) {
            continue;
        }
        uint64_t desc = 0;
        if (!Orion_SafeReadU64(static_cast<uintptr_t>(bld) + 0x78, &desc) || desc <= 0x10000ULL) {
            continue;
        }
        uint8_t cls = 0;
        if (!orion::memory::ReadU8(static_cast<uintptr_t>(desc) + 0xD3, &cls) || cls >= 64) {
            continue;
        }
        if (((kSettlementClassMask >> cls) & 1ULL) == 0ULL) {
            continue;
        }
        float bx = 0.0f, by = 0.0f, bz = 0.0f;
        uintptr_t bpos = static_cast<uintptr_t>(bld) + 0x30;
        if (!Orion_SafeReadFloat(bpos, &bx) ||
            !Orion_SafeReadFloat(bpos + 4, &by) ||
            !Orion_SafeReadFloat(bpos + 8, &bz)) {
            continue;
        }
        float dx = bx - px;
        float dy = by - py;
        float dz = bz - pz;
        if ((dx * dx + dy * dy + dz * dz) <= max_r2) {
            return true;
        }
    }
    return false;
}

__declspec(dllexport) void Orion_RegisterWorldInteractToken(const char* tag, const char* token) {
    if (!tag || !token || !tag[0] || !token[0]) return;
    std::lock_guard<std::mutex> ilk(g_interact_mtx);
    for (const auto& r : g_interact_rules) {
        if (r.tag == tag && r.token == token) return;
    }
    g_interact_rules.push_back({tag, token});
}

__declspec(dllexport) int32_t Orion_ConsumeWorldInteract(char* out_buf, int32_t buf_len) {
    if (!out_buf || buf_len <= 0) return 0;
    std::lock_guard<std::mutex> ilk(g_interact_mtx);
    if (g_pending_interact_tag.empty()) {
        out_buf[0] = '\0';
        return 0;
    }
    int32_t n = static_cast<int32_t>(g_pending_interact_tag.size());
    if (n >= buf_len) n = buf_len - 1;
    std::memcpy(out_buf, g_pending_interact_tag.c_str(), n);
    out_buf[n] = '\0';
    g_pending_interact_tag.clear();
    return n;
}

__declspec(dllexport) void Orion_AnimateElementPos(const char* layer_name, const char* elem_id,
                                                   float from_x, float from_y, float to_x, float to_y,
                                                   int32_t duration_ms) {
    if (!layer_name || !elem_id) return;
    std::lock_guard<std::mutex> lk(g_core_mtx);
    for (auto& l : g_layers) {
        if (l.name == layer_name) {
            ElemAnim a;
            a.elem_id = elem_id;
            a.start_x = from_x;
            a.start_y = from_y;
            a.target_x = to_x;
            a.target_y = to_y;
            a.start_tick = GetTickCount64();
            a.duration_ms = (duration_ms > 10) ? static_cast<uint32_t>(duration_ms) : 10U;
            a.active = true;
            l.active_anims[elem_id] = std::move(a);
            break;
        }
    }
}

__declspec(dllexport) void Orion_SetActiveButtonPrefix(const char* layer_name, const char* prefix) {
    if (!layer_name) return;
    std::lock_guard<std::mutex> lk(g_core_mtx);
    for (auto& l : g_layers) {
        if (l.name == layer_name) {
            l.active_btn_prefix = prefix ? prefix : "";
            break;
        }
    }
}

__declspec(dllexport) void Orion_SetCursorCapture(const char* owner_id, bool captured) {
    std::string key = (owner_id && *owner_id) ? std::string(owner_id) : std::string("default");
    std::lock_guard<std::mutex> lk(g_core_mtx);
    if (captured) {
        g_cursor_owners.insert(key);
        EnsureWndProcAttached();
    } else {
        g_cursor_owners.erase(key);
    }
    bool modal = AnyModalLayerVisibleLocked();
    if (modal) {
        EnsureInputMgrDetourInstalled();
    }
    g_modal_open.store(modal, std::memory_order_relaxed);
    if (!modal) {
        g_mouse_lmb_down.store(false, std::memory_order_relaxed);
        g_mouse_rmb_down.store(false, std::memory_order_relaxed);
        g_cursor_pending_lclicks.store(0, std::memory_order_relaxed);
        g_cursor_pending_rclicks.store(0, std::memory_order_relaxed);
    }
}

__declspec(dllexport) bool Orion_IsCursorCaptured() {
    return g_modal_open.load(std::memory_order_relaxed);
}

__declspec(dllexport) bool Orion_GetCursorState(
    float* out_x_pct, float* out_y_pct, float* out_px, float* out_py,
    bool* out_lmb, bool* out_rmb, int32_t* out_lclicks, int32_t* out_rclicks) {
    float x_pct = 50.0f, y_pct = 50.0f, px = 0.0f, py = 0.0f;
    bool valid = false;
    if (g_hwnd) {
        POINT pt{};
        if (GetCursorPos(&pt) && ScreenToClient(g_hwnd, &pt)) {
            int ww = g_win_w.load(std::memory_order_relaxed);
            int wh = g_win_h.load(std::memory_order_relaxed);
            if (ww <= 0 || wh <= 0) {
                RECT rc{};
                if (GetClientRect(g_hwnd, &rc)) {
                    ww = rc.right - rc.left;
                    wh = rc.bottom - rc.top;
                }
            }
            if (ww > 0 && wh > 0) {
                px = static_cast<float>(pt.x);
                py = static_cast<float>(pt.y);
                x_pct = (px / static_cast<float>(ww)) * 100.0f;
                y_pct = (py / static_cast<float>(wh)) * 100.0f;
                if (x_pct < 0.0f) x_pct = 0.0f;
                if (x_pct > 100.0f) x_pct = 100.0f;
                if (y_pct < 0.0f) y_pct = 0.0f;
                if (y_pct > 100.0f) y_pct = 100.0f;
                valid = true;
            }
        }
    }
    if (out_x_pct)   *out_x_pct   = x_pct;
    if (out_y_pct)   *out_y_pct   = y_pct;
    if (out_px)      *out_px      = px;
    if (out_py)      *out_py      = py;
    if (out_lmb)     *out_lmb     = g_mouse_lmb_down.load(std::memory_order_relaxed);
    if (out_rmb)     *out_rmb     = g_mouse_rmb_down.load(std::memory_order_relaxed);
    if (out_lclicks) *out_lclicks = g_cursor_pending_lclicks.exchange(0, std::memory_order_relaxed);
    if (out_rclicks) *out_rclicks = g_cursor_pending_rclicks.exchange(0, std::memory_order_relaxed);
    return valid;
}

__declspec(dllexport) void Orion_SetCursorPosition(float x_pct, float y_pct) {
    if (!g_hwnd) return;
    int ww = g_win_w.load(std::memory_order_relaxed);
    int wh = g_win_h.load(std::memory_order_relaxed);
    if (ww <= 0 || wh <= 0) return;
    double cx = static_cast<double>(ww) * (static_cast<double>(x_pct) / 100.0);
    double cy = static_cast<double>(wh) * (static_cast<double>(y_pct) / 100.0);
    if (p_GetWindowHolder && p_GlfwSetCursorPos) {
        uint8_t* holder = p_GetWindowHolder();
        void* glfw_win = holder ? *reinterpret_cast<void**>(holder + 0x1E0) : nullptr;
        if (glfw_win) {
            p_GlfwSetCursorPos(glfw_win, cx, cy);
            return;
        }
    }
    POINT pt{ static_cast<LONG>(cx), static_cast<LONG>(cy) };
    if (ClientToScreen(g_hwnd, &pt)) {
        SetCursorPos(pt.x, pt.y);
    }
}

__declspec(dllexport) void Orion_SetCursorUseOS(bool use_os) {
    g_cursor_use_os.store(use_os, std::memory_order_relaxed);
}

__declspec(dllexport) int32_t Orion_GetPlayerSnapshot(
    int32_t* out_health, int32_t* out_shield, int32_t* out_ship_health,
    uint32_t* out_units, uint32_t* out_nanites, uint32_t* out_specials,
    int32_t* out_galaxy, int32_t* out_vx, int32_t* out_vy, int32_t* out_vz,
    int32_t* out_sys, int32_t* out_planet) {
    int32_t flags = 0; // bit0=stats/currency ok, bit1=universe address ok
    if (!g_nms_base_cached || !g_rva_gapplication || !g_off_player_state) return 0;
    uint64_t app_val = 0;
    if (!Orion_SafeReadU64(g_nms_base_cached + g_rva_gapplication, &app_val) || app_val <= 0x10000ULL) return 0;
    uintptr_t ps = static_cast<uintptr_t>(app_val) + g_off_player_state;

    int32_t shield = 0, health = 0, ship_hp = 0;
    int32_t units_i = 0, nanites_i = 0, specials_i = 0;
    bool ok_u = Orion_SafeReadInt32(ps + g_off_ps_units, &units_i);
    bool ok_n = Orion_SafeReadInt32(ps + g_off_ps_nanites, &nanites_i);
    bool ok_s = Orion_SafeReadInt32(ps + g_off_ps_nanites + 4, &specials_i);
    bool ok_sh = Orion_SafeReadInt32(ps + g_off_ps_units - 0x0C, &shield);
    bool ok_hp = Orion_SafeReadInt32(ps + g_off_ps_units - 0x08, &health);
    bool ok_shp = Orion_SafeReadInt32(ps + g_off_ps_units - 0x04, &ship_hp);
    if (ok_u && ok_n && ok_s && ok_sh && ok_hp && ok_shp) {
        if (out_shield)      *out_shield = shield;
        if (out_health)      *out_health = health;
        if (out_ship_health) *out_ship_health = ship_hp;
        if (out_units)       *out_units = static_cast<uint32_t>(units_i);
        if (out_nanites)     *out_nanites = static_cast<uint32_t>(nanites_i);
        if (out_specials)    *out_specials = static_cast<uint32_t>(specials_i);
        flags |= 1;
    }

    // cGcUniverseAddressData (mLocation) at ps + (g_off_ps_units - 0x54) [0x848 in Steam 7.x]:
    //   +0x00 PlanetIndex (int32), +0x04 SolarSystemIndex (int32),
    //   +0x08 VoxelX (int32), +0x0C VoxelY (int32), +0x10 VoxelZ (int32), +0x14 RealityIndex (int32)
    // Guided +/-0x80 auto-calibration if nominal offset fails physical plausibility checks!
    static int32_t s_loc_delta_calib = 0;
    auto try_read_universe = [&](uintptr_t addr, int32_t& pi, int32_t& ssi, int32_t& vx, int32_t& vy, int32_t& vz, int32_t& gal) -> bool {
        if (!Orion_SafeReadInt32(addr + 0x00, &pi) ||
            !Orion_SafeReadInt32(addr + 0x04, &ssi) ||
            !Orion_SafeReadInt32(addr + 0x08, &vx) ||
            !Orion_SafeReadInt32(addr + 0x0C, &vy) ||
            !Orion_SafeReadInt32(addr + 0x10, &vz) ||
            !Orion_SafeReadInt32(addr + 0x14, &gal)) {
            return false;
        }
        if (gal < 0 || gal >= 256 || pi < 0 || pi >= 16 || ssi < 0 || ssi > 0x3FF) return false;
        if (vx < -2048 || vx > 2047 || vy < -128 || vy > 127 || vz < -2048 || vz > 2047) return false;
        return (vx != 0 || vy != 0 || vz != 0 || ssi != 0 || pi != 0);
    };

    uintptr_t nominal_loc = ps + g_off_ps_units - 0x54;
    int32_t pi = 0, ssi = 0, vx = 0, vy = 0, vz = 0, gal = 0;
    bool loc_ok = try_read_universe(nominal_loc + s_loc_delta_calib, pi, ssi, vx, vy, vz, gal);
    if (!loc_ok) {
        for (int32_t d = -0x80; d <= 0x80; d += 4) {
            if (d == s_loc_delta_calib) continue;
            if (try_read_universe(nominal_loc + d, pi, ssi, vx, vy, vz, gal)) {
                s_loc_delta_calib = d;
                loc_ok = true;
                break;
            }
        }
    }
    if (loc_ok) {
        if (out_galaxy) *out_galaxy = gal;
        if (out_vx)     *out_vx = vx;
        if (out_vy)     *out_vy = vy;
        if (out_vz)     *out_vz = vz;
        if (out_sys)    *out_sys = ssi;
        if (out_planet) *out_planet = pi;
        flags |= 2;
    }
    return flags;
}

__declspec(dllexport) int32_t Orion_PopEngineEvent(char* out_buf, int32_t buf_len) {
    if (!out_buf || buf_len <= 0) return 0;
    orion::events::OrionEventRecord rec;
    if (!g_event_queue_v2.Pop(rec)) {
        out_buf[0] = '\0';
        return 0;
    }
    std::string ev = rec.payload.empty() ? rec.name : (rec.name + "|" + rec.payload);
    int32_t n = static_cast<int32_t>(ev.size());
    if (n >= buf_len) n = buf_len - 1;
    std::memcpy(out_buf, ev.c_str(), n);
    out_buf[n] = '\0';
    return n;
}

__declspec(dllexport) int32_t Orion_PopEngineEventV2(
    uint64_t* out_seq, uint64_t* out_ts_ms,
    char* out_name, int32_t name_len,
    char* out_source, int32_t source_len,
    char* out_payload, int32_t payload_len) {
    orion::events::OrionEventRecord rec;
    if (!g_event_queue_v2.Pop(rec)) return 0;
    if (out_seq)   *out_seq = rec.sequence;
    if (out_ts_ms) *out_ts_ms = rec.timestamp_ms;
    auto copy_str = [](const std::string& s, char* dst, int32_t cap) {
        if (!dst || cap <= 0) return;
        int32_t n = static_cast<int32_t>(s.size());
        if (n >= cap) n = cap - 1;
        std::memcpy(dst, s.c_str(), n);
        dst[n] = '\0';
    };
    copy_str(rec.name, out_name, name_len);
    copy_str(rec.source, out_source, source_len);
    copy_str(rec.payload, out_payload, payload_len);
    return 1;
}

__declspec(dllexport) void Orion_GetEventQueueStats(
    uint32_t* out_queued, uint64_t* out_total_pushed, uint64_t* out_dropped) {
    auto st = g_event_queue_v2.Stats();
    if (out_queued)       *out_queued = st.queued;
    if (out_total_pushed) *out_total_pushed = st.total_pushed;
    if (out_dropped)      *out_dropped = st.dropped;
}

__declspec(dllexport) int32_t Orion_GetRuntimeInfo(
    uint32_t* out_api_version, uint32_t* out_pe_timestamp,
    uint32_t* out_image_size, uint64_t* out_text_hash,
    char* out_version_str, int32_t buf_len) {
    if (out_api_version)  *out_api_version = orion::diagnostics::ORION_API_VERSION;
    if (out_pe_timestamp) *out_pe_timestamp = g_exe_fp.pe_timestamp;
    if (out_image_size)   *out_image_size = g_exe_fp.image_size;
    if (out_text_hash)    *out_text_hash = g_exe_fp.text_hash;
    if (out_version_str && buf_len > 0) {
        const char* v = orion::diagnostics::ORION_BUILD_VERSION;
        int32_t n = static_cast<int32_t>(std::strlen(v));
        if (n >= buf_len) n = buf_len - 1;
        std::memcpy(out_version_str, v, n);
        out_version_str[n] = '\0';
    }
    return g_exe_fp.valid ? 1 : 0;
}

__declspec(dllexport) int32_t Orion_GetDomainHealth(const char* domain_name) {
    using orion::diagnostics::DomainHealth;
    if (!domain_name) return static_cast<int32_t>(DomainHealth::UNAVAILABLE);
    if (std::strcmp(domain_name, "player") == 0) {
        if (!g_rva_gapplication || !g_off_player_state) return static_cast<int32_t>(DomainHealth::UNAVAILABLE);
        int32_t h = 0, s = 0, sh = 0;
        uint32_t u = 0, n = 0, sp = 0;
        int32_t fl = Orion_GetPlayerSnapshot(&h, &s, &sh, &u, &n, &sp, nullptr, nullptr, nullptr, nullptr, nullptr, nullptr);
        return static_cast<int32_t>((fl & 1) ? DomainHealth::HEALTHY : DomainHealth::DEGRADED);
    }
    if (std::strcmp(domain_name, "universe") == 0) {
        if (!g_rva_gapplication || !g_off_player_state) return static_cast<int32_t>(DomainHealth::UNAVAILABLE);
        int32_t g = 0, vx = 0, vy = 0, vz = 0, ssi = 0, pi = 0;
        int32_t fl = Orion_GetPlayerSnapshot(nullptr, nullptr, nullptr, nullptr, nullptr, nullptr, &g, &vx, &vy, &vz, &ssi, &pi);
        return static_cast<int32_t>((fl & 2) ? DomainHealth::HEALTHY : DomainHealth::DEGRADED);
    }
    if (std::strcmp(domain_name, "environment") == 0) {
        if (!g_rva_gapplication || !g_off_player_env) return static_cast<int32_t>(DomainHealth::UNAVAILABLE);
        float t = 0, st = 0, tx = 0, rd = 0;
        int32_t loc = 0, pi = 0;
        int32_t fl = Orion_GetLiveTelemetry(&loc, &pi, &t, &st, &tx, &rd);
        if ((fl & 3) == 3) return static_cast<int32_t>(DomainHealth::HEALTHY);
        return static_cast<int32_t>(fl ? DomainHealth::DEGRADED : DomainHealth::UNVERIFIED);
    }
    if (std::strcmp(domain_name, "ui") == 0) {
        if (!g_rva_frontend_update_render || !g_rva_ngui_load_from_metadata) return static_cast<int32_t>(DomainHealth::UNAVAILABLE);
        return static_cast<int32_t>(DomainHealth::HEALTHY);
    }
    if (std::strcmp(domain_name, "world") == 0) {
        if (!g_rva_gapplication || !g_off_player_env) return static_cast<int32_t>(DomainHealth::UNAVAILABLE);
        return static_cast<int32_t>(g_rva_simple_interact_do_action ? DomainHealth::HEALTHY : DomainHealth::DEGRADED);
    }
    return static_cast<int32_t>(DomainHealth::UNAVAILABLE);
}

__declspec(dllexport) uint64_t Orion_GetNativeTickCount() {
    return g_native_frame_tick.load(std::memory_order_relaxed);
}

__declspec(dllexport) bool Orion_StartLuauHost(const char* mods_dir, const char* storage_root) {
    std::lock_guard<std::mutex> lk(g_luau_lifecycle_mtx);
    if (!g_luau_api) {
        g_luau_api = std::make_unique<orion::contract::LiveOrionApiV1>();
        if (mods_dir && mods_dir[0]) {
            std::filesystem::path mpath(mods_dir);
            auto fname = mpath.filename().string();
            std::filesystem::path log_dir;
            if (_stricmp(fname.c_str(), "MODS") == 0) {
                // Portable / Standard NMS Mode: keep telemetry in storage_root or parent
                log_dir = (storage_root && storage_root[0]) ? std::filesystem::path(storage_root) : mpath;
            } else {
                // Dev Workspace Mode: <repo>\runtime\telemetry\orion_luau.log
                log_dir = mpath.parent_path() / "runtime" / "telemetry";
            }
            std::error_code ec;
            std::filesystem::create_directories(log_dir, ec);
            g_luau_api->SetLogFilePath((log_dir / "orion_luau.log").string());
        }
    }
    if (!g_luau_host) {
        std::filesystem::path sroot = (storage_root && storage_root[0]) ? std::filesystem::path(storage_root) : std::filesystem::path{};
        g_luau_host = std::make_unique<orion::luau::OrionLuauHost>(g_luau_api.get(), sroot);
    }
    std::filesystem::path mdir = (mods_dir && mods_dir[0]) ? std::filesystem::path(mods_dir) : (std::filesystem::current_path() / "mods");
    return g_luau_host->StartBackgroundLoop(mdir);
}

__declspec(dllexport) void Orion_StopLuauHost() {
    std::lock_guard<std::mutex> lk(g_luau_lifecycle_mtx);
    if (g_luau_host) {
        g_luau_host->StopBackgroundLoop();
        g_luau_host->UnloadAll();
        g_luau_host.reset();
    }
}

static bool SafeCallAwardFn(uintptr_t fn_rva, int32_t amount) {
    if (!g_nms_base_cached || !fn_rva || !g_rva_gapplication || !g_off_player_state) return false;
    uint64_t app_val = 0;
    if (!Orion_SafeReadU64(g_nms_base_cached + g_rva_gapplication, &app_val) || app_val <= 0x10000ULL) return false;
    void* ps = reinterpret_cast<void*>(static_cast<uintptr_t>(app_val) + g_off_player_state);
    using AwardFn_t = void(*)(void*, int32_t);
    auto fn = reinterpret_cast<AwardFn_t>(g_nms_base_cached + fn_rva);
    __try {
        fn(ps, amount);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

__declspec(dllexport) bool Orion_AwardUnits(int32_t amount) {
    return SafeCallAwardFn(g_rva_award_units, amount);
}

__declspec(dllexport) bool Orion_AwardNanites(int32_t amount) {
    return SafeCallAwardFn(g_rva_award_nanites, amount);
}

__declspec(dllexport) DWORD WINAPI Orion_BootStandaloneDefault(LPVOID) {
    HMODULE self_mod = nullptr;
    if (!GetModuleHandleExA(
            GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT,
            reinterpret_cast<LPCSTR>(&Orion_BootStandaloneDefault), &self_mod)) {
        return 1;
    }
    char dll_path[MAX_PATH]{};
    DWORD n = GetModuleFileNameA(self_mod, dll_path, MAX_PATH);
    if (n == 0 || n >= MAX_PATH) return 2;

    std::string dir(dll_path);
    auto slash = dir.find_last_of("\\/");
    if (slash != std::string::npos) dir.resize(slash);
    auto parent = dir.find_last_of("\\/");
    if (parent == std::string::npos) return 3;
    std::string root = dir.substr(0, parent);
    std::string leaf = dir.substr(parent + 1);

    auto is_dir_writable = [](const std::filesystem::path& dir) -> bool {
        std::error_code ec;
        std::filesystem::create_directories(dir, ec);
        if (ec) return false;
        std::filesystem::path probe = dir / ".orion_write_probe";
        FILE* pf = std::fopen(probe.string().c_str(), "wb");
        if (!pf) return false;
        std::fclose(pf);
        std::filesystem::remove(probe, ec);
        return true;
    };

    auto get_local_appdata_data_dir = []() -> std::string {
        char buf[MAX_PATH]{};
        DWORD len = GetEnvironmentVariableA("LOCALAPPDATA", buf, MAX_PATH);
        if (len == 0 || len >= MAX_PATH) return {};
        return (std::filesystem::path(buf) / "OrionNLM" / "OrionData").string();
    };

    std::string trace_path = root + "\\live_telemetry\\orion_boot_trace.log";
    if (_stricmp(leaf.c_str(), "Binaries") == 0) {
        std::filesystem::path portable_data = std::filesystem::path(root) / "Binaries" / "OrionData";
        if (is_dir_writable(portable_data)) {
            trace_path = (portable_data / "orion_boot_trace.log").string();
        } else if (auto lad = get_local_appdata_data_dir(); !lad.empty()) {
            std::error_code ec;
            std::filesystem::create_directories(lad, ec);
            trace_path = (std::filesystem::path(lad) / "orion_boot_trace.log").string();
        }
    }

    // Initialize OrionCore native hooks, reflection cache, Vulkan shader hook, and miniaudio inside NMS.exe
    auto write_trace = [&](const char* msg) {
        FILE* tf = std::fopen(trace_path.c_str(), "a");
        if (tf) { std::fprintf(tf, "%s\n", msg); std::fclose(tf); }
    };
    write_trace("1. Orion_BootStandaloneDefault entered");
    try {
        std::string mods_dir;
        std::string storage_dir;
        std::string nms_standard_mods_dir;
        {
            char exe_path[MAX_PATH]{};
            if (GetModuleFileNameA(nullptr, exe_path, MAX_PATH) > 0) {
                std::filesystem::path ep(exe_path);
                auto nms_root = ep.parent_path().parent_path();
                auto cand = nms_root / "GAMEDATA" / "MODS";
                if (std::filesystem::exists(cand)) {
                    nms_standard_mods_dir = cand.string();
                }
            }
        }
        if (_stricmp(leaf.c_str(), "Binaries") == 0) {
            // Portable Player Mode (<NMS>\Binaries\OrionCore.dll -> standard <NMS>\GAMEDATA\MODS\)
            mods_dir = root + "\\GAMEDATA\\MODS";
            storage_dir = root + "\\Binaries\\OrionData";
            std::error_code ec;
            std::filesystem::create_directories(mods_dir, ec);
            if (!is_dir_writable(storage_dir)) {
                if (auto lad = get_local_appdata_data_dir(); !lad.empty() && is_dir_writable(lad)) {
                    storage_dir = lad;
                    write_trace("1b. Game folder read-only -> using %LOCALAPPDATA%\\OrionNLM\\OrionData");
                }
            }
        } else {
            // Dev Workspace Mode (<repo>\runtime\OrionCore.dll -> only load installed/enabled mods in <NMS>\GAMEDATA\MODS\)
            mods_dir = !nms_standard_mods_dir.empty() ? nms_standard_mods_dir : (root + "\\mods");
            storage_dir = root + "\\runtime\\mods_data";
        }
        orion::diagnostics::OrionCrashGuard::Instance().InstallVeh(self_mod, storage_dir);
        bool safe_mode = orion::diagnostics::OrionCrashGuard::Instance().CheckAndEnterBoot();

        HMODULE exe_mod = GetModuleHandleA(nullptr);
        Orion_Init(reinterpret_cast<uintptr_t>(exe_mod));
        write_trace("2. Orion_Init returned");
        const bool nms_updated = orion::diagnostics::ModHealthRegistry::Instance().BeginSession(
            storage_dir, g_exe_fp, orion::reflection::OffsetsConfig::GetLiveExeVersion());
        if (nms_updated) {
            write_trace("2b. NMS update detected -> AOB/RTTI rescan & quarantine reset");
        }
        int32_t vk_res = (!safe_mode && orion::reflection::OffsetsConfig::Instance().IsHookEnabled("vulkan_shaders", true))
            ? orion::graphics::VulkanShaderHook::Instance().Install()
            : 0;
        write_trace("3. VulkanShaderHook::Install returned");

        bool started = safe_mode
            ? false
            : Orion_StartLuauHost(mods_dir.c_str(), storage_dir.c_str());
        if (safe_mode) {
            write_trace("4. SAFE MODE ACTIVE (skipped mods after 2 consecutive startup crashes)");
        } else {
            write_trace(started ? "4. Orion_StartLuauHost OK" : "4. Orion_StartLuauHost FALSE");
        }
        if (g_luau_api) {
            auto st = orion::graphics::VulkanShaderHook::Instance().GetStats();
            g_luau_api->Log("INFO", "VulkanHook",
                "Install=" + std::to_string(vk_res) +
                " installed=" + std::to_string(st.hook_installed) +
                " intercepted_modules=" + std::to_string(st.intercepted_modules) +
                " tracked_pipelines=" + std::to_string(orion::graphics::VulkanShaderHook::Instance().GetTrackedPipelineCount()));
        }
        return started ? 0 : 4;
    } catch (const std::exception& ex) {
        write_trace((std::string("EXCEPTION: ") + ex.what()).c_str());
        return 5;
    } catch (...) {
        write_trace("UNKNOWN EXCEPTION");
        return 6;
    }
}

__declspec(dllexport) uint64_t Orion_GetRuntimeRVA(const char* name, uint64_t fallback) {
    if (!name) return fallback;
    uint64_t resolved = orion::reflection::OffsetsConfig::Instance().GetRVAOr(name, 0);
    if (resolved != 0) return resolved;
    if (std::strcmp(name, "gApplication") == 0 && g_rva_gapplication != 0) return g_rva_gapplication;
    return fallback;
}

__declspec(dllexport) uint64_t Orion_GetRuntimeOffset(const char* name, uint64_t fallback) {
    if (!name) return fallback;
    uint64_t resolved = orion::reflection::OffsetsConfig::Instance().GetOffsetOr(name, 0);
    if (resolved != 0) return resolved;
    if (std::strcmp(name, "gapp_player_state") == 0 && g_off_player_state != 0) return g_off_player_state;
    if (std::strcmp(name, "gapp_player_env") == 0 && g_off_player_env != 0) return g_off_player_env;
    if (std::strcmp(name, "gapp_camera_mgr") == 0 && g_off_camera_mgr != 0) return g_off_camera_mgr;
    if (std::strcmp(name, "gapp_player_mgr") == 0 && g_off_player_mgr != 0) return g_off_player_mgr;
    if (std::strcmp(name, "player_weapon_off") == 0 && g_off_player_weapon != 0) return g_off_player_weapon;
    if (std::strcmp(name, "ps_units") == 0 && g_off_ps_units != 0) return g_off_ps_units;
    if (std::strcmp(name, "ps_nanites") == 0 && g_off_ps_nanites != 0) return g_off_ps_nanites;
    if (std::strcmp(name, "ps_health") == 0 && g_off_ps_health != 0) return g_off_ps_health;
    if (std::strcmp(name, "ps_shield") == 0 && g_off_ps_shield != 0) return g_off_ps_shield;
    if (std::strcmp(name, "ps_quicksilver") == 0 && g_off_ps_quicksilver != 0) return g_off_ps_quicksilver;
    if (std::strcmp(name, "gapp_wanted_level") == 0 && g_off_wanted_level != 0) return g_off_wanted_level;
    if (std::strcmp(name, "gapp_space_combat") == 0 && g_off_space_combat != 0) return g_off_space_combat;
    if (std::strcmp(name, "gapp_space_battle") == 0 && g_off_space_battle != 0) return g_off_space_battle;
    if (std::strcmp(name, "gapp_solar_system") == 0 && g_off_solar_system != 0) return g_off_solar_system;
    if (std::strcmp(name, "solar_cur_planet") == 0 && g_off_solar_cur_planet != 0) return g_off_solar_cur_planet;
    if (std::strcmp(name, "solar_planet_count") == 0 && g_off_solar_planet_count != 0) return g_off_solar_planet_count;
    if (std::strcmp(name, "planet_stride") == 0 && g_off_planet_stride != 0) return g_off_planet_stride;
    if (std::strcmp(name, "planet_biome") == 0 && g_off_planet_biome != 0) return g_off_planet_biome;
    if (std::strcmp(name, "planet_sub_biome") == 0 && g_off_planet_sub_biome != 0) return g_off_planet_sub_biome;
    return fallback;
}

__declspec(dllexport) bool Orion_GetCameraSnapshot(
    float* out_pos_x, float* out_pos_y, float* out_pos_z,
    float* out_fwd_x, float* out_fwd_y, float* out_fwd_z,
    float* out_up_x, float* out_up_y, float* out_up_z) {
    if (!g_nms_base_cached || !g_rva_gapplication || !g_off_camera_mgr) return false;
    uint64_t app_val = 0;
    if (!Orion_SafeReadU64(g_nms_base_cached + g_rva_gapplication, &app_val) || app_val <= 0x10000ULL) return false;
    uintptr_t cam = static_cast<uintptr_t>(app_val) + g_off_camera_mgr;

    uint8_t buf_idx = 0;
    if (!Orion_SafeReadBytes(cam + g_off_cam_buf_flag, &buf_idx, 1)) return false;
    uintptr_t mat = cam + (buf_idx ? g_off_cam_mat1 : g_off_cam_mat0);

    float up[3]{}, fwd[3]{}, pos[3]{};
    if (!Orion_SafeReadBytes(mat + 0x10, reinterpret_cast<uint8_t*>(up), sizeof(up))) return false;
    if (!Orion_SafeReadBytes(mat + 0x20, reinterpret_cast<uint8_t*>(fwd), sizeof(fwd))) return false;
    if (!Orion_SafeReadBytes(mat + 0x30, reinterpret_cast<uint8_t*>(pos), sizeof(pos))) return false;

    for (int i = 0; i < 3; ++i) {
        if (!std::isfinite(up[i]) || !std::isfinite(fwd[i]) || !std::isfinite(pos[i])) return false;
    }
    // Check that forward/up are non-zero (camera initialized)
    if ((fwd[0] * fwd[0] + fwd[1] * fwd[1] + fwd[2] * fwd[2]) < 1e-6f) return false;

    if (out_pos_x) *out_pos_x = pos[0];
    if (out_pos_y) *out_pos_y = pos[1];
    if (out_pos_z) *out_pos_z = pos[2];
    if (out_fwd_x) *out_fwd_x = fwd[0];
    if (out_fwd_y) *out_fwd_y = fwd[1];
    if (out_fwd_z) *out_fwd_z = fwd[2];
    if (out_up_x)  *out_up_x  = up[0];
    if (out_up_y)  *out_up_y  = up[1];
    if (out_up_z)  *out_up_z  = up[2];
    return true;
}

__declspec(dllexport) bool Orion_GetPlayerWeaponState(
    int32_t* out_mode, float* out_val1, float* out_val2, int32_t* out_slot_idx) {
    if (!g_nms_base_cached || !g_rva_gapplication || !g_off_player_mgr || !g_off_player_weapon) return false;
    uint64_t app_val = 0;
    if (!Orion_SafeReadU64(g_nms_base_cached + g_rva_gapplication, &app_val) || app_val <= 0x10000ULL) return false;
    uintptr_t wpn = static_cast<uintptr_t>(app_val) + g_off_player_mgr + g_off_player_weapon;

    int32_t mode = 0, slot_idx = 0;
    float v1 = 0.0f, v2 = 0.0f;
    if (!Orion_SafeReadInt32(wpn + g_off_wpn_mode, &mode)) return false;
    if (!Orion_SafeReadFloat(wpn + g_off_wpn_val1, &v1)) return false;
    if (!Orion_SafeReadFloat(wpn + g_off_wpn_val2, &v2)) return false;
    if (!Orion_SafeReadInt32(wpn + g_off_wpn_slot, &slot_idx)) return false;
    if (out_mode) *out_mode = mode;
    if (out_val1) *out_val1 = v1;
    if (out_val2) *out_val2 = v2;
    if (out_slot_idx) *out_slot_idx = slot_idx;
    return true;
}

__declspec(dllexport) uint32_t Orion_GetCapabilities() {
    uint32_t mask = 0;
    if (g_rva_ngui_load_from_metadata && g_rva_ngui_element_render) mask |= (1U << 0); // NGUI_NATIVE
    if (g_rva_input_mgr_update && g_rva_glfw_set_input_mode)        mask |= (1U << 1); // INPUT_CURSOR
    if (g_rva_frontend_update_render)                               mask |= (1U << 2); // FRONTEND_UI_TRACKER
    if (g_rva_gapplication && g_off_player_env)                     mask |= (1U << 3); // LIVE_ENVIRONMENT
    if (g_rva_gapplication && g_off_player_state)                   mask |= (1U << 4); // LIVE_PLAYER_STATE
    if (g_rva_simple_interact_do_action)                            mask |= (1U << 5); // WORLD_INTERACT_E
    if (g_rva_ship_mesh_refresh)                                    mask |= (1U << 6); // SHIP_OWNERSHIP_EVENTS
    if (p_AkPostEventStr)                                           mask |= (1U << 7); // WWISE_NATIVE_SFX
    if (g_audio_ready)                                              mask |= (1U << 8); // MINIAUDIO_CUSTOM_WAV
    mask |= (1U << 9); // UNIVERSAL_MICROKERNEL
    mask |= (1U << 10); // VULKAN_OVERLAY
    if (g_audio_ready)                                              mask |= (1U << 11); // SPATIAL_AUDIO_3D
    // Phase 1-4 expanded capabilities (bits 12..27)
    mask |= (1U << 12); // SHADERS_UNIFORMS
    mask |= (1U << 13); // INPUT_EXTENDED
    mask |= (1U << 14); // GAME_CAMERA
    mask |= (1U << 15); // GAME_TRANSFORM
    mask |= (1U << 16); // UI_NOTIFICATIONS
    mask |= (1U << 17); // GAME_INVENTORY
    mask |= (1U << 18); // GAME_SHIP
    mask |= (1U << 19); // GAME_MULTITOOL
    mask |= (1U << 20); // GAME_SAVE
    mask |= (1U << 21); // GAME_MISSIONS
    mask |= (1U << 22); // WORLD_ENTITIES
    mask |= (1U << 23); // WORLD_PHYSICS
    mask |= (1U << 24); // WORLD_SPAWN
    mask |= (1U << 25); // WORLD_WEATHER_CONTROL
    mask |= (1U << 26); // WORLD_BASE
    mask |= (1U << 27); // RENDER_TARGETS
    return mask;
}

} // extern "C"

// ============================================================================
// Pillar 1: Universal Microkernel Primitives (Data-Driven, Zero-Recompile)
// ============================================================================
static uint64_t HandleDynamicHook(size_t idx, uint64_t rcx, uint64_t rdx, uint64_t r8, uint64_t r9, uint64_t s5, uint64_t s6) {
    if (idx >= orion::microkernel::MAX_DYNAMIC_HOOKS) return 0;
    uint8_t* tramp = nullptr;
    int32_t mode = 0;
    int64_t rule_i = 0;
    double rule_f = 1.0;
    uint64_t exp_vt_rva = 0;
    bool vt_verified = false;
    bool auto_dis = false;
    std::string hname;
    {
        std::lock_guard<std::mutex> dlk(g_dyn_hook_mtx);
        const auto& slot = g_dyn_hooks[idx];
        if (!slot.active || !slot.trampoline) return 0;
        tramp = slot.trampoline;
        mode = slot.rule_mode;
        rule_i = slot.rule_int_val;
        rule_f = slot.rule_float_val;
        exp_vt_rva = slot.expected_vtable_rva;
        vt_verified = slot.vtable_verified;
        auto_dis = slot.auto_disabled;
        hname = slot.name;
    }

    using OrigFn = uint64_t(*)(uint64_t, uint64_t, uint64_t, uint64_t, uint64_t, uint64_t);
    if (auto_dis) {
        return reinterpret_cast<OrigFn>(tramp)(rcx, rdx, r8, r9, s5, s6);
    }

    // Dry-run VTable Guard on first hit: auto-disable hook if [rcx] does not match expected RTTI vtable
    if (exp_vt_rva != 0 && !vt_verified) {
        uint64_t vt_ptr = 0;
        uintptr_t base = g_nms_base_cached ? g_nms_base_cached : reinterpret_cast<uintptr_t>(GetModuleHandleW(nullptr));
        bool ok = orion::memory::ReadU64(static_cast<uintptr_t>(rcx), &vt_ptr) &&
                  (vt_ptr == static_cast<uint64_t>(base) + exp_vt_rva);
        {
            std::lock_guard<std::mutex> dlk(g_dyn_hook_mtx);
            if (g_dyn_hooks[idx].active) {
                if (ok) {
                    g_dyn_hooks[idx].vtable_verified = true;
                } else {
                    g_dyn_hooks[idx].auto_disabled = true;
                }
            }
        }
        if (!ok) {
            char msg[160];
            std::snprintf(msg, sizeof(msg), "%s|expected=0x%llX|got=0x%llX",
                          hname.c_str(),
                          static_cast<unsigned long long>(static_cast<uint64_t>(base) + exp_vt_rva),
                          static_cast<unsigned long long>(vt_ptr));
            g_event_queue_v2.Push("DYN_HOOK_AUTODISABLED", "Microkernel", msg);
            return reinterpret_cast<OrigFn>(tramp)(rcx, rdx, r8, r9, s5, s6);
        }
    }

    char payload[160];
    std::snprintf(payload, sizeof(payload), "%s|rcx=0x%llX|rdx=0x%llX|r8=0x%llX",
                  hname.c_str(),
                  static_cast<unsigned long long>(rcx),
                  static_cast<unsigned long long>(rdx),
                  static_cast<unsigned long long>(r8));
    g_event_queue_v2.Push("DYN_HOOK", "Microkernel", payload);

    if (mode == 1) {
        // CANCEL_RETURN_CONST: skip original function and return rule_int_val
        return static_cast<uint64_t>(rule_i);
    }
    if (mode == 2) {
        // MULTIPLY_ARG1_I32: scale second integer argument (edx) by rule_float_val
        int32_t scaled = static_cast<int32_t>(static_cast<double>(static_cast<int32_t>(rdx)) * rule_f);
        rdx = static_cast<uint64_t>(static_cast<uint32_t>(scaled));
    }
    return reinterpret_cast<OrigFn>(tramp)(rcx, rdx, r8, r9, s5, s6);
}

template <size_t N>
static uint64_t DynHookStub(uint64_t rcx, uint64_t rdx, uint64_t r8, uint64_t r9, uint64_t s5, uint64_t s6) {
    return HandleDynamicHook(N, rcx, rdx, r8, r9, s5, s6);
}

static void* const g_dyn_hook_stubs[orion::microkernel::MAX_DYNAMIC_HOOKS] = {
    reinterpret_cast<void*>(&DynHookStub<0>),  reinterpret_cast<void*>(&DynHookStub<1>),
    reinterpret_cast<void*>(&DynHookStub<2>),  reinterpret_cast<void*>(&DynHookStub<3>),
    reinterpret_cast<void*>(&DynHookStub<4>),  reinterpret_cast<void*>(&DynHookStub<5>),
    reinterpret_cast<void*>(&DynHookStub<6>),  reinterpret_cast<void*>(&DynHookStub<7>),
    reinterpret_cast<void*>(&DynHookStub<8>),  reinterpret_cast<void*>(&DynHookStub<9>),
    reinterpret_cast<void*>(&DynHookStub<10>), reinterpret_cast<void*>(&DynHookStub<11>),
    reinterpret_cast<void*>(&DynHookStub<12>), reinterpret_cast<void*>(&DynHookStub<13>),
    reinterpret_cast<void*>(&DynHookStub<14>), reinterpret_cast<void*>(&DynHookStub<15>),
};

extern "C" {

__declspec(dllexport) uint64_t Orion_GetModuleBase() {
    if (g_nms_base_cached) return static_cast<uint64_t>(g_nms_base_cached);
    return reinterpret_cast<uint64_t>(GetModuleHandleW(nullptr));
}

__declspec(dllexport) uint64_t Orion_FindAOB(const char* pattern) {
    if (!pattern || !pattern[0]) return 0;
    uintptr_t base = static_cast<uintptr_t>(Orion_GetModuleBase());
    const uint8_t* text = nullptr;
    size_t text_sz = 0;
    uintptr_t text_rva = 0;
    if (!GetTextSection(base, text, text_sz, text_rva)) return 0;

    std::vector<int16_t> pat;
    const char* p = pattern;
    while (*p) {
        while (*p == ' ' || *p == '\t') ++p;
        if (!*p) break;
        if (*p == '?') {
            pat.push_back(-1);
            while (*p == '?') ++p;
        } else {
            char hex[3] = {p[0], (p[1] && p[1] != ' ') ? p[1] : '\0', '\0'};
            char* endp = nullptr;
            unsigned long v = std::strtoul(hex, &endp, 16);
            if (endp == hex) return 0;
            pat.push_back(static_cast<int16_t>(v & 0xFF));
            p += (endp - hex);
        }
    }
    if (pat.empty()) return 0;
    uintptr_t off = ScanAOB(text, text_sz, pat.data(), pat.size(), 0);
    return off ? static_cast<uint64_t>(text_rva + off) : 0;
}

__declspec(dllexport) bool Orion_ResolvePointerChain(
    uint64_t base_addr, const int64_t* offsets, int32_t count, uint64_t* out_addr) {
    return orion::microkernel::ResolvePointerChain(static_cast<uintptr_t>(base_addr), offsets, count, out_addr);
}

__declspec(dllexport) bool Orion_SafeReadBytes(uint64_t addr, uint8_t* out_buf, int32_t len) {
    return orion::microkernel::SafeReadBytes(static_cast<uintptr_t>(addr), out_buf, len);
}

__declspec(dllexport) bool Orion_SafeWriteBytes(uint64_t addr, const uint8_t* data, int32_t len) {
    return orion::microkernel::SafeWriteBytes(static_cast<uintptr_t>(addr), data, len);
}

__declspec(dllexport) int32_t Orion_InvokeNative(
    uint64_t func_addr,
    const uint64_t* int_args, int32_t int_count,
    const double* float_args, int32_t float_count,
    int32_t main_thread, uint64_t* out_ret) {
    if (!func_addr) return -3;
    orion::microkernel::NativeInvokeRequest req;
    req.fn_addr = static_cast<uintptr_t>(func_addr);
    req.icount = (int_count > 6) ? 6 : (int_count < 0 ? 0 : int_count);
    for (int32_t i = 0; i < req.icount; ++i) req.iargs[i] = int_args ? int_args[i] : 0;
    req.fcount = (float_count > 4) ? 4 : (float_count < 0 ? 0 : float_count);
    for (int32_t i = 0; i < req.fcount; ++i) req.fargs[i] = float_args ? float_args[i] : 0.0;
    int32_t st = g_main_dispatcher.Invoke(req, main_thread != 0);
    if (out_ret) *out_ret = req.ret_val;
    return st;
}

__declspec(dllexport) int32_t Orion_InstallDynamicHook(
    const char* name, uint64_t rva, int32_t patch_len,
    int32_t rule_mode, int64_t rule_int_val, double rule_float_val) {
    if (!name || !name[0] || !rva || patch_len < 14 || patch_len > 32) return -1;
    uintptr_t base = static_cast<uintptr_t>(Orion_GetModuleBase());
    uintptr_t target_addr = base + static_cast<uintptr_t>(rva);
    if (!orion::memory::IsReadableRegion(target_addr, static_cast<size_t>(patch_len))) return -2;

    std::lock_guard<std::mutex> dlk(g_dyn_hook_mtx);
    int32_t free_idx = -1;
    for (size_t i = 0; i < orion::microkernel::MAX_DYNAMIC_HOOKS; ++i) {
        if (!g_dyn_hooks[i].active) {
            free_idx = static_cast<int32_t>(i);
            break;
        }
    }
    if (free_idx < 0) return -3;

    HookEntry tmp{};
    void* tramp = nullptr;
    if (!InstallDetour(target_addr, g_dyn_hook_stubs[free_idx], static_cast<size_t>(patch_len), tmp, &tramp)) {
        return -4;
    }

    auto& slot = g_dyn_hooks[free_idx];
    slot.active = true;
    slot.name = name;
    slot.target = tmp.target;
    slot.trampoline = tmp.trampoline;
    std::memcpy(slot.orig_bytes, tmp.orig_bytes, tmp.patch_len);
    slot.patch_len = tmp.patch_len;
    slot.rule_mode = rule_mode;
    slot.rule_int_val = rule_int_val;
    slot.rule_float_val = rule_float_val;
    return free_idx;
}

__declspec(dllexport) bool Orion_RemoveDynamicHook(int32_t slot_idx) {
    if (slot_idx < 0 || slot_idx >= static_cast<int32_t>(orion::microkernel::MAX_DYNAMIC_HOOKS)) return false;
    std::lock_guard<std::mutex> dlk(g_dyn_hook_mtx);
    auto& slot = g_dyn_hooks[slot_idx];
    if (!slot.active) return false;
    DWORD old_prot = 0;
    if (VirtualProtect(slot.target, slot.patch_len, PAGE_EXECUTE_READWRITE, &old_prot)) {
        std::memcpy(slot.target, slot.orig_bytes, slot.patch_len);
        VirtualProtect(slot.target, slot.patch_len, old_prot, &old_prot);
        FlushInstructionCache(GetCurrentProcess(), slot.target, slot.patch_len);
    }
    if (slot.trampoline) {
        VirtualFree(slot.trampoline, 0, MEM_RELEASE);
    }
    slot = orion::microkernel::DynamicHookSlot{};
    return true;
}

__declspec(dllexport) bool Orion_SetDynamicHookVTableGuard(int32_t slot_idx, uint64_t expected_vtable_rva) {
    if (slot_idx < 0 || slot_idx >= static_cast<int32_t>(orion::microkernel::MAX_DYNAMIC_HOOKS)) return false;
    std::lock_guard<std::mutex> dlk(g_dyn_hook_mtx);
    auto& slot = g_dyn_hooks[slot_idx];
    if (!slot.active) return false;
    slot.expected_vtable_rva = expected_vtable_rva;
    slot.vtable_verified = false;
    slot.auto_disabled = false;
    return true;
}

// ============================================================================
// Phase 1 & Phase 3 Exports: Runtime DynamicArray Patcher & Vulkan Shader Hook
// ============================================================================
__declspec(dllexport) int32_t Orion_AppendDynamicArray(uint64_t array_header_addr, const uint8_t* entry_bytes, int32_t elem_stride) {
    return g_dyn_array_patcher.AppendElement(static_cast<uintptr_t>(array_header_addr), entry_bytes, elem_stride);
}

__declspec(dllexport) int32_t Orion_RestoreDynamicArrays() {
    return g_dyn_array_patcher.RestoreAll();
}

__declspec(dllexport) int32_t Orion_InstallVulkanShaderHook() {
    return orion::graphics::VulkanShaderHook::Instance().Install();
}

__declspec(dllexport) bool Orion_UninstallVulkanShaderHook() {
    return orion::graphics::VulkanShaderHook::Instance().Uninstall();
}

__declspec(dllexport) bool Orion_RegisterShaderOverride(uint64_t orig_spv_hash, const uint8_t* new_spv, uint32_t byte_len) {
    return orion::graphics::VulkanShaderHook::Instance().RegisterOverride(orig_spv_hash, new_spv, byte_len);
}

__declspec(dllexport) int32_t Orion_HotSwapShader(uint64_t orig_spv_hash, const uint8_t* new_spv, uint32_t byte_len) {
    return orion::graphics::VulkanShaderHook::Instance().HotSwapShader(orig_spv_hash, new_spv, byte_len);
}

__declspec(dllexport) bool Orion_RemoveShaderOverride(uint64_t orig_spv_hash) {
    return orion::graphics::VulkanShaderHook::Instance().RemoveOverride(orig_spv_hash);
}

__declspec(dllexport) void Orion_ClearShaderOverrides() {
    orion::graphics::VulkanShaderHook::Instance().ClearOverrides();
}

__declspec(dllexport) bool Orion_GetVulkanHookStats(orion::graphics::VulkanHookStats* out_stats) {
    if (!out_stats) return false;
    *out_stats = orion::graphics::VulkanShaderHook::Instance().GetStats();
    return true;
}

// ============================================================================
// v6.0 Exports: Vulkan Present Overlay Hook & 3D Spatial Audio (miniaudio)
// ============================================================================
__declspec(dllexport) int32_t Orion_InstallVulkanOverlayHook() {
    return orion::graphics::VulkanOverlayHook::Instance().Install();
}

__declspec(dllexport) bool Orion_UninstallVulkanOverlayHook() {
    return orion::graphics::VulkanOverlayHook::Instance().Uninstall();
}

__declspec(dllexport) void Orion_OverlaySetVisible(bool visible) {
    orion::graphics::VulkanOverlayHook::Instance().SetVisible(visible);
}

__declspec(dllexport) void Orion_OverlayBeginFrame() {
    orion::graphics::VulkanOverlayHook::Instance().BeginFrame();
}

__declspec(dllexport) bool Orion_OverlayDrawRect(float x, float y, float w, float h, uint32_t rgba) {
    return orion::graphics::VulkanOverlayHook::Instance().DrawRect(x, y, w, h, rgba);
}

__declspec(dllexport) bool Orion_OverlayDrawText(float x, float y, uint32_t rgba, const char* text) {
    return orion::graphics::VulkanOverlayHook::Instance().DrawText(x, y, rgba, text);
}

__declspec(dllexport) uint32_t Orion_OverlayEndFrame() {
    return orion::graphics::VulkanOverlayHook::Instance().EndFrame();
}

__declspec(dllexport) uint32_t Orion_GetOverlayCommandCount() {
    return orion::graphics::VulkanOverlayHook::Instance().GetActiveCommandCount();
}

__declspec(dllexport) bool Orion_GetVulkanOverlayStats(orion::graphics::VulkanOverlayStats* out_stats) {
    if (!out_stats) return false;
    *out_stats = orion::graphics::VulkanOverlayHook::Instance().GetStats();
    return true;
}

__declspec(dllexport) int32_t Orion_PlaySound3D(
    const char* file_path,
    float x, float y, float z,
    float volume,
    float min_distance,
    float max_distance,
    bool loop
) {
    if (!file_path) return 0;
    std::lock_guard<std::mutex> alk(g_audio_mtx);
    if (!g_audio_ready) return 0;
    auto* snd = new ma_sound{};
    ma_uint32 flags = MA_SOUND_FLAG_ASYNC;
    if (ma_sound_init_from_file(&g_ma_engine, file_path, flags, nullptr, nullptr, snd) != MA_SUCCESS) {
        delete snd;
        return 0;
    }
    ma_sound_set_spatialization_enabled(snd, MA_TRUE);
    ma_sound_set_positioning(snd, ma_positioning_absolute);
    ma_sound_set_position(snd, x, y, z);
    ma_sound_set_min_distance(snd, min_distance > 0.0f ? min_distance : 1.0f);
    ma_sound_set_max_distance(snd, max_distance > min_distance ? max_distance : 100.0f);
    ma_sound_set_volume(snd, volume);
    ma_sound_set_looping(snd, loop ? MA_TRUE : MA_FALSE);
    ma_sound_start(snd);
    int32_t id = g_next_sound_id++;
    g_sounds[id] = snd;
    return id;
}

__declspec(dllexport) bool Orion_SetSoundPosition3D(int32_t sound_id, float x, float y, float z) {
    std::lock_guard<std::mutex> alk(g_audio_mtx);
    auto it = g_sounds.find(sound_id);
    if (it == g_sounds.end() || !it->second) return false;
    ma_sound_set_spatialization_enabled(it->second, MA_TRUE);
    ma_sound_set_position(it->second, x, y, z);
    return true;
}

__declspec(dllexport) bool Orion_SetAudioListener3D(
    float x, float y, float z,
    float fwd_x, float fwd_y, float fwd_z,
    float up_x, float up_y, float up_z
) {
    std::lock_guard<std::mutex> alk(g_audio_mtx);
    if (!g_audio_ready) return false;
    ma_engine_listener_set_position(&g_ma_engine, 0, x, y, z);
    ma_engine_listener_set_direction(&g_ma_engine, 0, fwd_x, fwd_y, fwd_z);
    ma_engine_listener_set_world_up(&g_ma_engine, 0, up_x, up_y, up_z);
    return true;
}

} // extern "C"
