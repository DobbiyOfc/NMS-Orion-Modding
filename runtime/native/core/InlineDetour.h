#pragma once
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <cstddef>
#include <cstdint>

namespace orion::core {

struct HookEntry {
    uint8_t* target = nullptr;
    uint8_t* trampoline = nullptr;
    void*    detour_fn = nullptr;
    uint8_t  orig_bytes[32]{};
    size_t   patch_len = 0;
    bool     installed = false;
    bool     chained_existing = false;
};

using DetourLogFn = void(*)(const char* msg);

bool TryResolveExistingHookTarget(uintptr_t target_addr, const uint8_t* bytes, uintptr_t& out_dest);
bool IsOurDetourStillActive(const HookEntry& entry);
bool InstallDetour(uintptr_t target_addr, void* detour_fn, size_t steal_len, HookEntry& out, void** out_trampoline, DetourLogFn log_fn);
void RemoveDetour(HookEntry& entry, DetourLogFn log_fn);

} // namespace orion::core
