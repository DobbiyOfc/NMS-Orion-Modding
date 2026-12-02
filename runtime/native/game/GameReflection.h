#pragma once

#include <cstdint>
#include <cstring>
#include <windows.h>

#include "native/memory/PointerValidator.h"

namespace orion::game {

struct RuntimeOffsets {
    uintptr_t camera_mgr = 0;
    uintptr_t cam_buf_flag = 0x330;
    uintptr_t cam_mat0 = 0x130;
    uintptr_t cam_mat1 = 0x230;

    uintptr_t player_mgr = 0;
    uintptr_t player_weapon = 0;
    uintptr_t wpn_mode = 0x2440;
    uintptr_t wpn_val1 = 0x2450;
    uintptr_t wpn_val2 = 0x2460;
    uintptr_t wpn_slot = 0x0F74;
};

template <typename FindRttiFn>
inline void ResolveLiveGameOffsets(
    uintptr_t nms_base,
    const uint8_t* text,
    size_t text_sz,
    uintptr_t text_rva,
    FindRttiFn&& find_rtti_vtable_rva,
    RuntimeOffsets& out) {
    auto find_func_begin = [&](uintptr_t rva) -> uintptr_t {
        DWORD64 img_base = 0;
        PRUNTIME_FUNCTION rf = RtlLookupFunctionEntry(static_cast<DWORD64>(nms_base + rva), &img_base, nullptr);
        if (rf && img_base == static_cast<DWORD64>(nms_base)) {
            return static_cast<uintptr_t>(rf->BeginAddress);
        }
        return 0;
    };

    auto find_vtable_ctor_begin = [&](const char* rtti_name) -> uintptr_t {
        uintptr_t vt_rva = find_rtti_vtable_rva(nms_base, rtti_name);
        if (!vt_rva) return 0;
        for (size_t i = 0; i + 7 < text_sz; ++i) {
            if ((text[i] == 0x48 || text[i] == 0x4C) && text[i + 1] == 0x8D && (text[i + 2] & 0xC7) == 0x05) {
                int32_t disp = *reinterpret_cast<const int32_t*>(text + i + 3);
                if (text_rva + i + 7 + disp == vt_rva) {
                    uintptr_t fn = find_func_begin(text_rva + i);
                    if (fn) return fn;
                }
            }
        }
        return 0;
    };

    auto find_single_caller_rcx_disp = [&](uintptr_t callee_rva, uintptr_t& out_caller_fn, uint32_t& out_disp) -> bool {
        if (!callee_rva) return false;
        for (size_t i = 7; i + 5 < text_sz; ++i) {
            if (text[i] == 0xE8) {
                int32_t rel = *reinterpret_cast<const int32_t*>(text + i + 1);
                if (text_rva + i + 5 + rel == callee_rva) {
                    if (text[i - 7] == 0x48 && text[i - 6] == 0x8D && (text[i - 5] == 0x8F || text[i - 5] == 0x8E)) {
                        out_disp = *reinterpret_cast<const uint32_t*>(text + i - 4);
                        out_caller_fn = find_func_begin(text_rva + i);
                        return true;
                    }
                }
            }
        }
        return false;
    };

    uintptr_t cam_ctor = find_vtable_ctor_begin(".?AVcGcCameraManager@@");
    uintptr_t cam_caller = 0;
    uint32_t cam_disp = 0;
    if (find_single_caller_rcx_disp(cam_ctor, cam_caller, cam_disp) && cam_disp >= 0x100000) {
        out.camera_mgr = cam_disp;
    }

    uintptr_t plr_ctor = find_vtable_ctor_begin(".?AVcGcPlayer@@");
    uintptr_t sim_ctor = 0;
    uint32_t sim_plr_disp = 0;
    if (find_single_caller_rcx_disp(plr_ctor, sim_ctor, sim_plr_disp)) {
        uintptr_t app_ctor = 0;
        uint32_t app_sim_disp = 0;
        if (find_single_caller_rcx_disp(sim_ctor, app_ctor, app_sim_disp)) {
            out.player_mgr = static_cast<uintptr_t>(app_sim_disp) + static_cast<uintptr_t>(sim_plr_disp);
        }
    }

    uintptr_t wpn_ctor = find_vtable_ctor_begin(".?AVcGcPlayerWeapon@@");
    uintptr_t wpn_caller = 0;
    uint32_t wpn_disp = 0;
    if (find_single_caller_rcx_disp(wpn_ctor, wpn_caller, wpn_disp) && wpn_disp > 0 && wpn_disp < 0x4000) {
        out.player_weapon = wpn_disp;
    }

    auto get_vt_slot = [&](uintptr_t vt_rva, size_t idx) -> uintptr_t {
        if (!vt_rva || !orion::memory::IsReadableRegion(nms_base + vt_rva + idx * 8, 8)) return 0;
        uint64_t va = *reinterpret_cast<const uint64_t*>(nms_base + vt_rva + idx * 8);
        if (va > nms_base && (va - nms_base) < text_rva + text_sz) {
            return static_cast<uintptr_t>(va - nms_base);
        }
        return 0;
    };

    uintptr_t cam_vt = find_rtti_vtable_rva(nms_base, ".?AVcGcCameraManager@@");
    if (uintptr_t fn9 = get_vt_slot(cam_vt, 9)) {
        const uint8_t* p = reinterpret_cast<const uint8_t*>(nms_base + fn9);
        if (orion::memory::IsReadableRegion(nms_base + fn9, 26) &&
            p[0] == 0x80 && p[1] == 0xB9 &&
            p[7] == 0x48 && p[8] == 0x8D && p[9] == 0x91 &&
            p[14] == 0x48 && p[15] == 0x8D && p[16] == 0x81) {
            out.cam_buf_flag = *reinterpret_cast<const uint32_t*>(p + 2);
            out.cam_mat1     = *reinterpret_cast<const uint32_t*>(p + 10);
            out.cam_mat0     = *reinterpret_cast<const uint32_t*>(p + 17);
        }
    }

    uintptr_t wpn_vt = find_rtti_vtable_rva(nms_base, ".?AVcGcPlayerWeapon@@");
    if (uintptr_t fn6 = get_vt_slot(wpn_vt, 6)) {
        const uint8_t* p = reinterpret_cast<const uint8_t*>(nms_base + fn6);
        if (orion::memory::IsReadableRegion(nms_base + fn6, 9) &&
            p[0] == 0xF3 && p[1] == 0x0F && p[2] == 0x10 && p[3] == 0x81 && p[8] == 0xC3) {
            out.wpn_val1 = *reinterpret_cast<const uint32_t*>(p + 4);
        }
    }
    if (uintptr_t fn23 = get_vt_slot(wpn_vt, 23)) {
        const uint8_t* p = reinterpret_cast<const uint8_t*>(nms_base + fn23);
        if (orion::memory::IsReadableRegion(nms_base + fn23, 9) &&
            p[0] == 0xF3 && p[1] == 0x0F && p[2] == 0x10 && p[3] == 0x81 && p[8] == 0xC3) {
            out.wpn_val2 = *reinterpret_cast<const uint32_t*>(p + 4);
        }
    }
    if (uintptr_t fn22 = get_vt_slot(wpn_vt, 22)) {
        const uint8_t* p = reinterpret_cast<const uint8_t*>(nms_base + fn22);
        if (orion::memory::IsReadableRegion(nms_base + fn22, 7) &&
            p[0] == 0x8B && p[1] == 0x81 && p[6] == 0xC3) {
            out.wpn_slot = *reinterpret_cast<const uint32_t*>(p + 2);
        }
    }
    if (uintptr_t fn11 = get_vt_slot(wpn_vt, 11)) {
        const uint8_t* p = reinterpret_cast<const uint8_t*>(nms_base + fn11);
        if (orion::memory::IsReadableRegion(nms_base + fn11, 11) &&
            p[0] == 0x83 && p[1] == 0xB9 && p[6] == 0x00 && p[10] == 0xC3) {
            out.wpn_mode = *reinterpret_cast<const uint32_t*>(p + 2);
        }
    }
}

} // namespace orion::game
