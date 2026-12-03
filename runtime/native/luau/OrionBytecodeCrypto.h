#pragma once
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <bcrypt.h>
#include <array>
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>

namespace orion::luau {

namespace detail {

inline uint32_t RotL32(uint32_t v, int c) {
    return (v << c) | (v >> (32 - c));
}

inline uint32_t Load32LE(const uint8_t* p) {
    return static_cast<uint32_t>(p[0]) |
           (static_cast<uint32_t>(p[1]) << 8) |
           (static_cast<uint32_t>(p[2]) << 16) |
           (static_cast<uint32_t>(p[3]) << 24);
}

inline void Store32LE(uint8_t* p, uint32_t v) {
    p[0] = static_cast<uint8_t>(v & 0xFF);
    p[1] = static_cast<uint8_t>((v >> 8) & 0xFF);
    p[2] = static_cast<uint8_t>((v >> 16) & 0xFF);
    p[3] = static_cast<uint8_t>((v >> 24) & 0xFF);
}

inline void ChaChaQuarterRound(uint32_t& a, uint32_t& b, uint32_t& c, uint32_t& d) {
    a += b; d ^= a; d = RotL32(d, 16);
    c += d; b ^= c; b = RotL32(b, 12);
    a += b; d ^= a; d = RotL32(d, 8);
    c += d; b ^= c; b = RotL32(b, 7);
}

inline void ChaCha20Block(const uint8_t key[32], uint32_t counter, const uint8_t nonce[12], uint8_t out[64]) {
    uint32_t s[16] = {
        0x61707865U, 0x3320646EU, 0x79622D32U, 0x6B206574U,
        Load32LE(key + 0), Load32LE(key + 4), Load32LE(key + 8), Load32LE(key + 12),
        Load32LE(key + 16), Load32LE(key + 20), Load32LE(key + 24), Load32LE(key + 28),
        counter, Load32LE(nonce + 0), Load32LE(nonce + 4), Load32LE(nonce + 8)
    };
    uint32_t w[16];
    std::memcpy(w, s, sizeof(s));
    for (int i = 0; i < 10; ++i) {
        ChaChaQuarterRound(w[0], w[4], w[8],  w[12]);
        ChaChaQuarterRound(w[1], w[5], w[9],  w[13]);
        ChaChaQuarterRound(w[2], w[6], w[10], w[14]);
        ChaChaQuarterRound(w[3], w[7], w[11], w[15]);
        ChaChaQuarterRound(w[0], w[5], w[10], w[15]);
        ChaChaQuarterRound(w[1], w[6], w[11], w[12]);
        ChaChaQuarterRound(w[2], w[7], w[8],  w[13]);
        ChaChaQuarterRound(w[3], w[4], w[9],  w[14]);
    }
    for (int i = 0; i < 16; ++i) {
        Store32LE(out + i * 4, w[i] + s[i]);
    }
}

inline void ChaCha20Xor(const uint8_t key[32], const uint8_t nonce[12], const uint8_t* in, uint8_t* out, size_t len) {
    uint8_t block[64];
    uint32_t counter = 1;
    size_t offset = 0;
    while (offset < len) {
        ChaCha20Block(key, counter++, nonce, block);
        size_t take = (len - offset < 64) ? (len - offset) : 64;
        for (size_t i = 0; i < take; ++i) {
            out[offset + i] = in[offset + i] ^ block[i];
        }
        offset += take;
    }
}

inline bool DeriveModBytecodeKey(const std::string& mod_id, uint8_t out_key[32]) {
    static constexpr char kDomain[] = "ORION_ORNC_V1_2026:";
    static constexpr uint8_t kRootKey[32] = {
        0x4F, 0x72, 0x69, 0x6F, 0x6E, 0x53, 0x74, 0x75,
        0x64, 0x69, 0x6F, 0x42, 0x79, 0x74, 0x65, 0x63,
        0x6F, 0x64, 0x65, 0x50, 0x72, 0x6F, 0x74, 0x65,
        0x63, 0x74, 0x56, 0x31, 0x9A, 0xC3, 0x5E, 0x71
    };
    BCRYPT_ALG_HANDLE hAlg = nullptr;
    BCRYPT_HASH_HANDLE hHash = nullptr;
    DWORD hashObjSize = 0, cbData = 0, hashLen = 0;
    if (!BCRYPT_SUCCESS(BCryptOpenAlgorithmProvider(&hAlg, BCRYPT_SHA256_ALGORITHM, nullptr, 0))) return false;
    BCryptGetProperty(hAlg, BCRYPT_OBJECT_LENGTH, reinterpret_cast<PUCHAR>(&hashObjSize), sizeof(DWORD), &cbData, 0);
    BCryptGetProperty(hAlg, BCRYPT_HASH_LENGTH, reinterpret_cast<PUCHAR>(&hashLen), sizeof(DWORD), &cbData, 0);
    std::vector<uint8_t> hashObj(hashObjSize);
    bool ok = false;
    if (hashLen == 32 && BCRYPT_SUCCESS(BCryptCreateHash(hAlg, &hHash, hashObj.data(), hashObjSize, nullptr, 0, 0))) {
        BCryptHashData(hHash, const_cast<PUCHAR>(reinterpret_cast<const uint8_t*>(kDomain)), static_cast<ULONG>(sizeof(kDomain) - 1), 0);
        BCryptHashData(hHash, const_cast<PUCHAR>(kRootKey), 32, 0);
        if (!mod_id.empty()) {
            BCryptHashData(hHash, const_cast<PUCHAR>(reinterpret_cast<const uint8_t*>(mod_id.data())), static_cast<ULONG>(mod_id.size()), 0);
        }
        if (BCRYPT_SUCCESS(BCryptFinishHash(hHash, out_key, 32, 0))) {
            ok = true;
        }
        BCryptDestroyHash(hHash);
    }
    BCryptCloseAlgorithmProvider(hAlg, 0);
    return ok;
}

} // namespace detail

inline constexpr size_t ORNC_HEADER_SIZE = 18; // "ORNC" (4) + ver (1) + flags (1) + nonce (12)

inline bool IsEncryptedBytecode(const std::vector<uint8_t>& bytes) {
    return bytes.size() >= ORNC_HEADER_SIZE &&
           bytes[0] == 'O' && bytes[1] == 'R' && bytes[2] == 'N' && bytes[3] == 'C' &&
           bytes[4] == 0x01;
}

inline bool EncryptBytecode(const std::vector<uint8_t>& plain, const std::string& mod_id, std::vector<uint8_t>& out_blob) {
    uint8_t key[32];
    if (!detail::DeriveModBytecodeKey(mod_id, key)) return false;
    uint8_t nonce[12];
    if (!BCRYPT_SUCCESS(BCryptGenRandom(nullptr, nonce, sizeof(nonce), BCRYPT_USE_SYSTEM_PREFERRED_RNG))) {
        return false;
    }
    out_blob.resize(ORNC_HEADER_SIZE + plain.size());
    out_blob[0] = 'O'; out_blob[1] = 'R'; out_blob[2] = 'N'; out_blob[3] = 'C';
    out_blob[4] = 0x01; out_blob[5] = 0x00;
    std::memcpy(out_blob.data() + 6, nonce, 12);
    if (!plain.empty()) {
        detail::ChaCha20Xor(key, nonce, plain.data(), out_blob.data() + ORNC_HEADER_SIZE, plain.size());
    }
    return true;
}

inline bool DecryptBytecode(const std::vector<uint8_t>& blob, const std::string& mod_id, std::string& out_plain) {
    if (!IsEncryptedBytecode(blob)) return false;
    uint8_t key[32];
    if (!detail::DeriveModBytecodeKey(mod_id, key)) return false;
    const uint8_t* nonce = blob.data() + 6;
    const size_t plain_len = blob.size() - ORNC_HEADER_SIZE;
    out_plain.resize(plain_len);
    if (plain_len > 0) {
        detail::ChaCha20Xor(key, nonce, blob.data() + ORNC_HEADER_SIZE, reinterpret_cast<uint8_t*>(out_plain.data()), plain_len);
    }
    return true;
}

} // namespace orion::luau
