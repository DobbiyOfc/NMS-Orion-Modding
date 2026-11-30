#pragma once
#include <windows.h>
#include <cstdint>

namespace orion::diagnostics {

constexpr uint32_t ORION_API_VERSION = 0x00040000U; // 4.0.0
constexpr const char* ORION_BUILD_VERSION = "4.0.0";

enum class DomainHealth : int32_t {
    HEALTHY     = 0,
    DEGRADED    = 1,
    UNAVAILABLE = 2,
    UNVERIFIED  = 3,
    FAILED      = 4,
};

struct ExecutableFingerprint {
    uint32_t pe_timestamp = 0;
    uint32_t image_size = 0;
    uint64_t text_hash = 0;
    bool     valid = false;
};

inline uint64_t ComputeSampledTextHash(const uint8_t* text, size_t text_sz) noexcept {
    if (!text || text_sz == 0) return 0;
    uint64_t h = 0xCBF29CE484222325ULL;
    constexpr uint64_t prime = 0x100000001B3ULL;
    size_t head = (text_sz < 65536) ? text_sz : 65536;
    for (size_t i = 0; i < head; ++i) {
        h ^= text[i];
        h *= prime;
    }
    for (size_t i = 65536; i < text_sz; i += 4096) {
        h ^= text[i];
        h *= prime;
    }
    return h;
}

inline ExecutableFingerprint CaptureExecutableFingerprint(uintptr_t nms_base, const uint8_t* text, size_t text_sz) noexcept {
    ExecutableFingerprint fp{};
    if (!nms_base) return fp;
    auto* dos = reinterpret_cast<const IMAGE_DOS_HEADER*>(nms_base);
    if (!dos || dos->e_magic != IMAGE_DOS_SIGNATURE) return fp;
    auto* nt = reinterpret_cast<const IMAGE_NT_HEADERS64*>(nms_base + dos->e_lfanew);
    if (!nt || nt->Signature != IMAGE_NT_SIGNATURE) return fp;
    fp.pe_timestamp = nt->FileHeader.TimeDateStamp;
    fp.image_size = nt->OptionalHeader.SizeOfImage;
    fp.text_hash = ComputeSampledTextHash(text, text_sz);
    fp.valid = true;
    return fp;
}

} // namespace orion::diagnostics
