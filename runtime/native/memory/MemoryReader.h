#pragma once
#include "PointerValidator.h"
#include <cstdint>
#include <type_traits>

namespace orion::memory {

template <typename T>
inline bool ReadValue(uintptr_t addr, T* out_val) noexcept {
    static_assert(std::is_trivially_copyable_v<T>, "ReadValue requires a trivially copyable type");
    if (!out_val || !IsReadableRegion(addr, sizeof(T))) return false;
    __try {
        *out_val = *reinterpret_cast<const T*>(addr);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

inline bool ReadU8(uintptr_t addr, uint8_t* out_val) noexcept {
    return ReadValue(addr, out_val);
}

inline bool ReadI32(uintptr_t addr, int32_t* out_val) noexcept {
    return ReadValue(addr, out_val);
}

inline bool ReadU32(uintptr_t addr, uint32_t* out_val) noexcept {
    return ReadValue(addr, out_val);
}

inline bool ReadU64(uintptr_t addr, uint64_t* out_val) noexcept {
    return ReadValue(addr, out_val);
}

inline bool ReadF32(uintptr_t addr, float* out_val) noexcept {
    return ReadValue(addr, out_val);
}

inline uintptr_t ReadPtr(uintptr_t addr) noexcept {
    uint64_t val = 0;
    if (!ReadU64(addr, &val)) return 0;
    return static_cast<uintptr_t>(val);
}

} // namespace orion::memory
