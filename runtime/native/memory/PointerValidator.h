#pragma once
#include <windows.h>
#include <cstdint>
#include <cmath>

namespace orion::memory {

constexpr uintptr_t MIN_USER_ADDR = 0x10000ULL;
constexpr uintptr_t MAX_USER_ADDR = 0x7FFFFFFFFFFFULL;

inline bool IsValidUserPtr(uintptr_t addr) noexcept {
    return addr >= MIN_USER_ADDR && addr <= MAX_USER_ADDR;
}

inline bool IsReadableRegion(uintptr_t addr, size_t len) noexcept {
    if (!IsValidUserPtr(addr) || len == 0) return false;
    if (addr + len < addr) return false; // overflow guard
    MEMORY_BASIC_INFORMATION mbi{};
    if (!VirtualQuery(reinterpret_cast<const void*>(addr), &mbi, sizeof(mbi))) return false;
    if (mbi.State != MEM_COMMIT) return false;
    DWORD prot = mbi.Protect & 0xFF;
    const bool readable =
        prot == PAGE_READONLY ||
        prot == PAGE_READWRITE ||
        prot == PAGE_WRITECOPY ||
        prot == PAGE_EXECUTE_READ ||
        prot == PAGE_EXECUTE_READWRITE ||
        prot == PAGE_EXECUTE_WRITECOPY;
    if (!readable || (mbi.Protect & PAGE_GUARD)) return false;
    uintptr_t region_end = reinterpret_cast<uintptr_t>(mbi.BaseAddress) + mbi.RegionSize;
    return (addr + len) <= region_end;
}

inline bool IsValidStructBounds(uintptr_t base, size_t offset, size_t field_size) noexcept {
    if (!IsValidUserPtr(base)) return false;
    if (base + offset < base) return false;
    return IsReadableRegion(base + offset, field_size);
}

inline bool IsPlausibleFloat(float v, float min_v, float max_v) noexcept {
    return std::isfinite(v) && v >= min_v && v <= max_v;
}

inline bool IsPlausibleInt32(int32_t v, int32_t min_v, int32_t max_v) noexcept {
    return v >= min_v && v <= max_v;
}

} // namespace orion::memory
