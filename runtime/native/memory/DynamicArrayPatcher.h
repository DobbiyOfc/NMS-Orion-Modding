#pragma once
// ============================================================================
// OrionCore Native Phase 1: SEH-Safe Runtime cTkDynamicArray<T> Patcher
// Allows appending entries into live NMS tables in memory without overwriting
// vanilla .MBIN files, with an isolated VirtualAlloc arena and full rollback.
// ============================================================================

#include <windows.h>
#include <cstdint>
#include <cstring>
#include <mutex>
#include <vector>
#include "PointerValidator.h"
#include "MemoryReader.h"
#include "../microkernel/Microkernel.h"

namespace orion::memory {

// NMS live runtime cTkDynamicArray<T> layout in RAM:
//   +0x00: T*      mpaArray (pointer to contiguous elements)
//   +0x08: int32_t miSize   (element count)
//   +0x0C: uint32_t muFlags / capacity / magic (0xAAAAAA01 or capacity)
struct LiveDynamicArrayHeader {
    uint64_t data_ptr;
    int32_t  count;
    uint32_t flags_or_cap;
};

struct ArrayBackupRecord {
    uintptr_t array_header_addr = 0;
    LiveDynamicArrayHeader original_header{};
    void* allocated_buffer = nullptr;
    size_t allocated_bytes = 0;
};

inline bool CopyArrayAndAppendSEH(
    void* dst,
    uintptr_t src_ptr,
    size_t old_bytes,
    const uint8_t* new_entry,
    size_t stride) noexcept
{
    __try {
        if (old_bytes > 0) {
            std::memcpy(dst, reinterpret_cast<const void*>(src_ptr), old_bytes);
        }
        std::memcpy(static_cast<uint8_t*>(dst) + old_bytes, new_entry, stride);
        return true;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

class DynamicArrayPatcher {
public:
    bool ReadHeader(uintptr_t array_header_addr, LiveDynamicArrayHeader* out) noexcept {
        if (!out || !IsReadableRegion(array_header_addr, sizeof(LiveDynamicArrayHeader))) {
            return false;
        }
        return orion::microkernel::SafeReadBytes(
            array_header_addr,
            reinterpret_cast<uint8_t*>(out),
            static_cast<int32_t>(sizeof(LiveDynamicArrayHeader))
        );
    }

    // Safely clones the existing cTkDynamicArray<T> into an expanded VirtualAlloc buffer,
    // appends `new_entry_bytes` (stride bytes), and atomically updates the live header.
    // Returns the new element index (>= 0) on success, or negative error code on failure.
    int32_t AppendElement(
        uintptr_t array_header_addr,
        const uint8_t* new_entry_bytes,
        int32_t elem_stride) noexcept
    {
        if (!new_entry_bytes || elem_stride <= 0 || elem_stride > (1 << 20)) return -1;
        if (!orion::microkernel::IsWritableRegion(array_header_addr, sizeof(LiveDynamicArrayHeader))) return -2;

        LiveDynamicArrayHeader hdr{};
        if (!ReadHeader(array_header_addr, &hdr)) return -3;
        if (hdr.count < 0 || hdr.count > 200000) return -4;

        size_t old_bytes = static_cast<size_t>(hdr.count) * static_cast<size_t>(elem_stride);
        size_t new_bytes = old_bytes + static_cast<size_t>(elem_stride);

        if (hdr.count > 0 && !IsReadableRegion(static_cast<uintptr_t>(hdr.data_ptr), old_bytes)) {
            return -5;
        }

        void* new_buf = VirtualAlloc(nullptr, new_bytes, MEM_COMMIT | MEM_RESERVE, PAGE_READWRITE);
        if (!new_buf) return -6;

        if (!CopyArrayAndAppendSEH(
                new_buf,
                static_cast<uintptr_t>(hdr.data_ptr),
                old_bytes,
                new_entry_bytes,
                static_cast<size_t>(elem_stride))) {
            VirtualFree(new_buf, 0, MEM_RELEASE);
            return -7;
        }

        LiveDynamicArrayHeader updated{};
        updated.data_ptr = reinterpret_cast<uint64_t>(new_buf);
        updated.count = hdr.count + 1;
        updated.flags_or_cap = hdr.flags_or_cap;

        if (!orion::microkernel::SafeWriteBytes(
                array_header_addr,
                reinterpret_cast<const uint8_t*>(&updated),
                static_cast<int32_t>(sizeof(LiveDynamicArrayHeader)))) {
            VirtualFree(new_buf, 0, MEM_RELEASE);
            return -8;
        }

        {
            std::lock_guard<std::mutex> lk(mtx_);
            ArrayBackupRecord rec{};
            rec.array_header_addr = array_header_addr;
            rec.original_header = hdr;
            rec.allocated_buffer = new_buf;
            rec.allocated_bytes = new_bytes;
            backups_.push_back(rec);
        }
        return hdr.count; // index of newly appended element
    }

    int32_t RestoreAll() noexcept {
        std::lock_guard<std::mutex> lk(mtx_);
        int32_t restored = 0;
        // Restore in reverse order (LIFO) so multi-append chains unwind cleanly
        for (auto it = backups_.rbegin(); it != backups_.rend(); ++it) {
            if (orion::microkernel::IsWritableRegion(it->array_header_addr, sizeof(LiveDynamicArrayHeader))) {
                orion::microkernel::SafeWriteBytes(
                    it->array_header_addr,
                    reinterpret_cast<const uint8_t*>(&it->original_header),
                    static_cast<int32_t>(sizeof(LiveDynamicArrayHeader))
                );
                ++restored;
            }
            if (it->allocated_buffer) {
                VirtualFree(it->allocated_buffer, 0, MEM_RELEASE);
                it->allocated_buffer = nullptr;
            }
        }
        backups_.clear();
        return restored;
    }

private:
    std::mutex mtx_;
    std::vector<ArrayBackupRecord> backups_;
};

} // namespace orion::memory
