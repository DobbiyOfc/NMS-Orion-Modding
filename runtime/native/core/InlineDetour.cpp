#include "native/core/InlineDetour.h"

#include <cstdio>
#include <cstring>

namespace orion::core {

bool TryResolveExistingHookTarget(uintptr_t target_addr, const uint8_t* bytes, uintptr_t& out_dest) {
    // MinHook / cyminhook (pyMHF) 5-byte relative JMP: E9 <rel32>
    if (bytes[0] == 0xE9) {
        int32_t rel = 0;
        std::memcpy(&rel, bytes + 1, sizeof(rel));
        out_dest = static_cast<uintptr_t>(static_cast<intptr_t>(target_addr + 5) + rel);
        return true;
    }
    // 14-byte absolute indirect JMP: FF 25 00 00 00 00 <abs64>
    if (bytes[0] == 0xFF && bytes[1] == 0x25) {
        int32_t disp = 0;
        std::memcpy(&disp, bytes + 2, sizeof(disp));
        if (disp == 0) {
            uint64_t dest = 0;
            std::memcpy(&dest, bytes + 6, sizeof(dest));
            out_dest = static_cast<uintptr_t>(dest);
            return true;
        }
    }
    return false;
}

bool IsOurDetourStillActive(const HookEntry& entry) {
    if (!entry.target || !entry.detour_fn) return false;
    if (entry.target[0] != 0xFF || entry.target[1] != 0x25) return false;
    uint32_t disp = 0;
    std::memcpy(&disp, entry.target + 2, sizeof(disp));
    if (disp != 0) return false;
    uint64_t dest = 0;
    std::memcpy(&dest, entry.target + 6, sizeof(dest));
    return dest == reinterpret_cast<uint64_t>(entry.detour_fn);
}

bool InstallDetour(uintptr_t target_addr, void* detour_fn, size_t steal_len, HookEntry& out, void** out_trampoline, DetourLogFn log_fn) {
    if (out.installed || steal_len < 14 || steal_len > 32) return false;
    out.target = reinterpret_cast<uint8_t*>(target_addr);
    out.detour_fn = detour_fn;
    out.patch_len = steal_len;
    out.chained_existing = false;
    std::memcpy(out.orig_bytes, out.target, steal_len);

    // Refuse to stomp unknown 2-byte short-jump hotpatch prologues
    if (out.orig_bytes[0] == 0xEB) {
        if (log_fn) log_fn("[COEXIST] Skipped detour on short-jump prologue (preserving external hook).");
        return false;
    }

    uint8_t* tramp = reinterpret_cast<uint8_t*>(
        VirtualAlloc(nullptr, 64, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE));
    if (!tramp) return false;

    uintptr_t existing_dest = 0;
    if (TryResolveExistingHookTarget(target_addr, out.orig_bytes, existing_dest)) {
        // Chain cleanly onto existing hook (pyMHF / MinHook / ReShade / another mod)
        tramp[0] = 0xFF;
        tramp[1] = 0x25;
        *reinterpret_cast<uint32_t*>(tramp + 2) = 0;
        *reinterpret_cast<uint64_t*>(tramp + 6) = existing_dest;
        out.chained_existing = true;
        out.patch_len = 14;
        if (log_fn) {
            char cbuf[160];
            std::snprintf(cbuf, sizeof(cbuf), "[COEXIST] Chained detour at 0x%llX onto existing hook -> 0x%llX",
                          static_cast<unsigned long long>(target_addr),
                          static_cast<unsigned long long>(existing_dest));
            log_fn(cbuf);
        }
    } else {
        std::memcpy(tramp, out.orig_bytes, steal_len);
        tramp[steal_len + 0] = 0xFF;
        tramp[steal_len + 1] = 0x25;
        *reinterpret_cast<uint32_t*>(tramp + steal_len + 2) = 0;
        *reinterpret_cast<uint64_t*>(tramp + steal_len + 6) = target_addr + steal_len;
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

void RemoveDetour(HookEntry& entry, DetourLogFn log_fn) {
    if (!entry.installed) return;
    // Coexistence guard: only restore bytes if another mod did NOT chain on top of us
    if (IsOurDetourStillActive(entry)) {
        DWORD old_prot = 0;
        if (VirtualProtect(entry.target, entry.patch_len, PAGE_EXECUTE_READWRITE, &old_prot)) {
            std::memcpy(entry.target, entry.orig_bytes, entry.patch_len);
            VirtualProtect(entry.target, entry.patch_len, old_prot, &old_prot);
            FlushInstructionCache(GetCurrentProcess(), entry.target, entry.patch_len);
        }
        // Retire trampoline instead of immediate VirtualFree while game threads may be inside it.
        entry.trampoline = nullptr;
    } else {
        if (log_fn) log_fn("[COEXIST] Preserving external hook chained on top of Orion detour during unload.");
    }
    entry.installed = false;
}

} // namespace orion::core
