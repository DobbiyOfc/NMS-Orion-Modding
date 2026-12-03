#pragma once
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <bcrypt.h>
#include <algorithm>
#include <cctype>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <sstream>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

#include "native/luau/OrionStrictJson.h"
#include "native/luau/Ed25519Verify.h"
#include "native/luau/OrionBytecodeCrypto.h"

namespace orion::luau {

struct ModManifest {
    std::string id;
    std::string name;
    std::string version = "1.0.0";
    std::string author;
    std::string api_version = "1.0";
    std::string entry = "main"; // logical module name (e.g. "main" -> bytecode/main.luauc or src/main.luau)
    std::string package_sha256; // 64-hex lowercase SHA-256 of .orionmod or deterministic dev folder digest
    std::string publisher_pubkey;
    std::string signature;
    std::unordered_set<std::string> permissions;
    std::unordered_set<std::string> codegen_modules;
    std::vector<std::string> native_extensions;
    std::unordered_map<std::string, std::string> sha256_tree;
    double max_frame_budget_ms = 0.5;
    size_t max_memory_bytes = 32 * 1024 * 1024; // 32 MB default per mod
    bool is_closed_package = false;
    bool signature_verified = false;
};

struct LoadedPackage {
    ModManifest manifest;
    std::filesystem::path source_path; // .orionmod file or dev folder
    // In closed mode: module_name -> compiled Luau bytecode
    std::unordered_map<std::string, std::string> bytecode_modules;
    // In dev mode: module_name -> Luau source text
    std::unordered_map<std::string, std::string> source_modules;
    // Embedded assets (path inside package -> raw bytes)
    std::unordered_map<std::string, std::vector<uint8_t>> assets;
    // Bundled native extension DLLs (manifest native_extensions relpath -> raw bytes)
    std::unordered_map<std::string, std::vector<uint8_t>> native_extension_binaries;
};

inline std::string ComputeSha256Hex(const void* data, size_t len) {
    BCRYPT_ALG_HANDLE hAlg = nullptr;
    BCRYPT_HASH_HANDLE hHash = nullptr;
    DWORD hashObjSize = 0, cbData = 0, hashLen = 0;
    if (!BCRYPT_SUCCESS(BCryptOpenAlgorithmProvider(&hAlg, BCRYPT_SHA256_ALGORITHM, nullptr, 0))) return "";
    if (!BCRYPT_SUCCESS(BCryptGetProperty(hAlg, BCRYPT_OBJECT_LENGTH, reinterpret_cast<PUCHAR>(&hashObjSize), sizeof(DWORD), &cbData, 0)) ||
        !BCRYPT_SUCCESS(BCryptGetProperty(hAlg, BCRYPT_HASH_LENGTH, reinterpret_cast<PUCHAR>(&hashLen), sizeof(DWORD), &cbData, 0)) ||
        hashObjSize == 0 || hashLen == 0) {
        BCryptCloseAlgorithmProvider(hAlg, 0);
        return "";
    }
    std::vector<UCHAR> hashObj(hashObjSize);
    std::vector<UCHAR> hash(hashLen);
    std::string hex;
    if (BCRYPT_SUCCESS(BCryptCreateHash(hAlg, &hHash, hashObj.data(), hashObjSize, nullptr, 0, 0))) {
        bool hashed = true;
        const auto* bytes = static_cast<const uint8_t*>(data);
        size_t offset = 0;
        constexpr size_t kChunkMax = 64ULL * 1024ULL * 1024ULL;
        while (offset < len) {
            size_t step = (std::min)(kChunkMax, len - offset);
            if (!BCRYPT_SUCCESS(BCryptHashData(
                    hHash,
                    reinterpret_cast<PUCHAR>(const_cast<uint8_t*>(bytes + offset)),
                    static_cast<ULONG>(step),
                    0))) {
                hashed = false;
                break;
            }
            offset += step;
        }
        if (hashed && BCRYPT_SUCCESS(BCryptFinishHash(hHash, hash.data(), hashLen, 0))) {
            std::ostringstream oss;
            oss << std::hex << std::setfill('0');
            for (UCHAR b : hash) oss << std::setw(2) << static_cast<int>(b);
            hex = oss.str();
        }
        BCryptDestroyHash(hHash);
    }
    BCryptCloseAlgorithmProvider(hAlg, 0);
    return hex;
}

inline std::string ComputeDevFolderSha256Hex(const std::filesystem::path& dir) {
    std::error_code ec;
    std::vector<std::pair<std::string, std::filesystem::path>> files;
    auto mpath = dir / "orion_mod.json";
    if (std::filesystem::is_regular_file(mpath, ec)) {
        files.emplace_back("orion_mod.json", mpath);
    }

    auto collect_dir = [&](const std::filesystem::path& sub, const char* ext_filter) {
        if (!std::filesystem::exists(sub, ec)) return;
        for (const auto& ent : std::filesystem::recursive_directory_iterator(sub, ec)) {
            if (!ent.is_regular_file(ec)) continue;
            if (ext_filter && ent.path().extension() != ext_filter) continue;
            auto rel = std::filesystem::relative(ent.path(), dir, ec).generic_string();
            if (!ec && !rel.empty()) {
                files.emplace_back(std::move(rel), ent.path());
            }
        }
    };

    collect_dir(dir / "src", ".luau");
    if (!std::filesystem::exists(dir / "src", ec)) {
        if (std::filesystem::exists(dir / "source" / "scripts", ec)) {
            collect_dir(dir / "source" / "scripts", ".luau");
        } else {
            collect_dir(dir / "source", ".luau");
        }
    }
    collect_dir(dir / "assets", nullptr);
    collect_dir(dir / "raw", nullptr);
    collect_dir(dir / "bin", nullptr);

    std::sort(files.begin(), files.end(), [](const auto& a, const auto& b) {
        return a.first < b.first;
    });
    files.erase(std::unique(files.begin(), files.end(), [](const auto& a, const auto& b) {
        return a.first == b.first;
    }), files.end());

    BCRYPT_ALG_HANDLE hAlg = nullptr;
    BCRYPT_HASH_HANDLE hHash = nullptr;
    DWORD hashObjSize = 0, cbData = 0, hashLen = 0;
    if (!BCRYPT_SUCCESS(BCryptOpenAlgorithmProvider(&hAlg, BCRYPT_SHA256_ALGORITHM, nullptr, 0))) return "";
    if (!BCRYPT_SUCCESS(BCryptGetProperty(hAlg, BCRYPT_OBJECT_LENGTH, reinterpret_cast<PUCHAR>(&hashObjSize), sizeof(DWORD), &cbData, 0)) ||
        !BCRYPT_SUCCESS(BCryptGetProperty(hAlg, BCRYPT_HASH_LENGTH, reinterpret_cast<PUCHAR>(&hashLen), sizeof(DWORD), &cbData, 0)) ||
        hashObjSize == 0 || hashLen == 0) {
        BCryptCloseAlgorithmProvider(hAlg, 0);
        return "";
    }

    std::vector<UCHAR> hashObj(hashObjSize);
    std::vector<UCHAR> hash(hashLen);
    std::string hex;
    if (BCRYPT_SUCCESS(BCryptCreateHash(hAlg, &hHash, hashObj.data(), hashObjSize, nullptr, 0, 0))) {
        bool ok = true;
        std::vector<char> chunk(65536);
        for (const auto& [rel, full_path] : files) {
            if (!BCRYPT_SUCCESS(BCryptHashData(hHash, reinterpret_cast<PUCHAR>(const_cast<char*>(rel.data())), static_cast<ULONG>(rel.size()), 0))) {
                ok = false;
                break;
            }
            char nul = '\0';
            if (!BCRYPT_SUCCESS(BCryptHashData(hHash, reinterpret_cast<PUCHAR>(&nul), 1, 0))) {
                ok = false;
                break;
            }
            std::ifstream f(full_path, std::ios::binary);
            if (!f.is_open()) {
                ok = false;
                break;
            }
            while (f.good()) {
                f.read(chunk.data(), static_cast<std::streamsize>(chunk.size()));
                std::streamsize got = f.gcount();
                if (got > 0) {
                    if (!BCRYPT_SUCCESS(BCryptHashData(hHash, reinterpret_cast<PUCHAR>(chunk.data()), static_cast<ULONG>(got), 0))) {
                        ok = false;
                        break;
                    }
                }
            }
            if (!ok || f.bad()) {
                ok = false;
                break;
            }
        }
        if (ok && BCRYPT_SUCCESS(BCryptFinishHash(hHash, hash.data(), hashLen, 0))) {
            std::ostringstream oss;
            oss << std::hex << std::setfill('0');
            for (UCHAR b : hash) oss << std::setw(2) << static_cast<int>(b);
            hex = oss.str();
        }
        BCryptDestroyHash(hHash);
    }
    BCryptCloseAlgorithmProvider(hAlg, 0);
    return hex;
}

inline bool IsValidModId(const std::string& id) noexcept {
    if (id.empty() || id.size() > 64) return false;
    if (id == "." || id == ".." || id.find("..") != std::string::npos) return false;
    for (unsigned char c : id) {
        const bool ok = (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') ||
                        (c >= '0' && c <= '9') || c == '.' || c == '_' || c == '-';
        if (!ok) return false;
    }
    return true;
}

inline bool ParseManifestJson(const std::string& json, ModManifest& out, std::string& err) {
    out = ModManifest{};
    nlohmann::json j;
    if (!StrictParseJson(json, j, err, 64)) {
        return false;
    }
    if (!j.is_object()) {
        err = "Manifest root must be a JSON object";
        return false;
    }
    if (!j.contains("id") || !j["id"].is_string()) {
        err = "Manifest missing or invalid 'id' field (must be string)";
        return false;
    }
    out.id = j["id"].get<std::string>();
    if (!IsValidModId(out.id)) {
        err = "Manifest missing or invalid 'id' field (allowed: [a-zA-Z0-9._-], 1-64 chars, no '..')";
        return false;
    }

    auto read_opt_str = [&](const char* key, const std::string& def, std::string& dst) -> bool {
        if (!j.contains(key)) {
            dst = def;
            return true;
        }
        if (!j[key].is_string()) {
            err = std::string("Manifest field '") + key + "' must be a string";
            return false;
        }
        dst = j[key].get<std::string>();
        return true;
    };

    if (!read_opt_str("name", out.id, out.name)) return false;
    if (!read_opt_str("version", "1.0.0", out.version)) return false;
    if (!read_opt_str("author", "unknown", out.author)) return false;
    if (!read_opt_str("api_version", "1.0", out.api_version)) return false;
    if (!read_opt_str("entry", "main", out.entry)) return false;

    double budget = 0.5;
    if (j.contains("max_frame_budget_ms")) {
        if (!j["max_frame_budget_ms"].is_number()) {
            err = "Manifest field 'max_frame_budget_ms' must be a number";
            return false;
        }
        budget = j["max_frame_budget_ms"].get<double>();
    }
    if (budget < 0.05) budget = 0.05;
    if (budget > 16.0) budget = 16.0;
    out.max_frame_budget_ms = budget;

    double mem_mb = 32.0;
    if (j.contains("max_memory_mb")) {
        if (!j["max_memory_mb"].is_number()) {
            err = "Manifest field 'max_memory_mb' must be a number";
            return false;
        }
        mem_mb = j["max_memory_mb"].get<double>();
    }
    if (mem_mb > 1.0 && mem_mb <= 512.0) {
        out.max_memory_bytes = static_cast<size_t>(mem_mb * 1024.0 * 1024.0);
    }

    auto read_opt_str_array = [&](const char* key, auto&& on_item) -> bool {
        if (!j.contains(key)) return true;
        if (!j[key].is_array()) {
            err = std::string("Manifest field '") + key + "' must be an array of strings";
            return false;
        }
        for (const auto& item : j[key]) {
            if (!item.is_string()) {
                err = std::string("Manifest field '") + key + "' must contain only strings";
                return false;
            }
            on_item(item.get<std::string>());
        }
        return true;
    };

    if (!read_opt_str_array("permissions", [&](const std::string& p) { out.permissions.insert(p); })) return false;
    if (!read_opt_str_array("codegen", [&](const std::string& c) { out.codegen_modules.insert(c); })) return false;
    if (!read_opt_str_array("native_extensions", [&](const std::string& n) { out.native_extensions.push_back(n); })) return false;

    if (j.contains("sha256_tree")) {
        if (!j["sha256_tree"].is_object()) {
            err = "Manifest field 'sha256_tree' must be a JSON object";
            return false;
        }
        for (const auto& [k, v] : j["sha256_tree"].items()) {
            if (!v.is_string()) {
                err = "Manifest 'sha256_tree' values must be strings";
                return false;
            }
            out.sha256_tree[k] = v.get<std::string>();
        }
    }

    if (j.contains("publisher_pubkey")) {
        if (!j["publisher_pubkey"].is_string()) {
            err = "Manifest field 'publisher_pubkey' must be a string";
            return false;
        }
        out.publisher_pubkey = j["publisher_pubkey"].get<std::string>();
    }
    if (j.contains("signature")) {
        if (!j["signature"].is_string()) {
            err = "Manifest field 'signature' must be a string";
            return false;
        }
        out.signature = j["signature"].get<std::string>();
    }

    return true;
}

// Package resource limits (mitigate excessive memory allocation before VM boot)
constexpr size_t MAX_ORIONMOD_FILE_BYTES = 4ULL * 1024ULL * 1024ULL * 1024ULL;
constexpr size_t MAX_ORIONMOD_RAM_BUDGET_BYTES = 4ULL * 1024ULL * 1024ULL * 1024ULL; // Global in-RAM budget per package
constexpr size_t MAX_ORIONMOD_ENTRIES = 32768;
constexpr size_t MAX_ORIONMOD_ENTRY_BYTES = 512ULL * 1024ULL * 1024ULL;
constexpr size_t MAX_ORIONMOD_TOTAL_UNCOMPRESSED_BYTES = 4ULL * 1024ULL * 1024ULL * 1024ULL;
constexpr size_t MAX_ORIONMOD_ASSETS_COUNT = 16384;
constexpr size_t MAX_ORIONMOD_ASSETS_BYTES = 4ULL * 1024ULL * 1024ULL * 1024ULL;
constexpr size_t MAX_ORIONMOD_NATIVE_EXT_COUNT = 8;

inline std::string ComputeStreamSha256Hex(std::ifstream& f) {
    f.clear();
    f.seekg(0, std::ios::beg);
    BCRYPT_ALG_HANDLE hAlg = nullptr;
    BCRYPT_HASH_HANDLE hHash = nullptr;
    DWORD hashObjSize = 0, cbData = 0, hashLen = 0;
    if (!BCRYPT_SUCCESS(BCryptOpenAlgorithmProvider(&hAlg, BCRYPT_SHA256_ALGORITHM, nullptr, 0))) return "";
    if (!BCRYPT_SUCCESS(BCryptGetProperty(hAlg, BCRYPT_OBJECT_LENGTH, reinterpret_cast<PUCHAR>(&hashObjSize), sizeof(DWORD), &cbData, 0)) ||
        !BCRYPT_SUCCESS(BCryptGetProperty(hAlg, BCRYPT_HASH_LENGTH, reinterpret_cast<PUCHAR>(&hashLen), sizeof(DWORD), &cbData, 0)) ||
        hashObjSize == 0 || hashLen == 0) {
        BCryptCloseAlgorithmProvider(hAlg, 0);
        return "";
    }
    std::vector<UCHAR> hashObj(hashObjSize);
    std::vector<UCHAR> hash(hashLen);
    std::string hex;
    if (BCRYPT_SUCCESS(BCryptCreateHash(hAlg, &hHash, hashObj.data(), hashObjSize, nullptr, 0, 0))) {
        std::vector<char> chunk(65536);
        bool ok = true;
        while (f.read(chunk.data(), static_cast<std::streamsize>(chunk.size())) || f.gcount() > 0) {
            auto got = static_cast<ULONG>(f.gcount());
            if (got > 0 && !BCRYPT_SUCCESS(BCryptHashData(hHash, reinterpret_cast<PUCHAR>(chunk.data()), got, 0))) {
                ok = false;
                break;
            }
            if (f.eof()) break;
        }
        if (ok && BCRYPT_SUCCESS(BCryptFinishHash(hHash, hash.data(), hashLen, 0))) {
            static const char* kHex = "0123456789abcdef";
            hex.reserve(hashLen * 2);
            for (UCHAR b : hash) {
                hex.push_back(kHex[(b >> 4) & 0xF]);
                hex.push_back(kHex[b & 0xF]);
            }
        }
        BCryptDestroyHash(hHash);
    }
    BCryptCloseAlgorithmProvider(hAlg, 0);
    f.clear();
    return hex;
}

inline uint32_t ComputeCrc32(const uint8_t* data, size_t len) noexcept {
    uint32_t crc = 0xFFFFFFFFU;
    for (size_t i = 0; i < len; ++i) {
        crc ^= data[i];
        for (int b = 0; b < 8; ++b) {
            crc = (crc & 1U) ? ((crc >> 1) ^ 0xEDB88320U) : (crc >> 1);
        }
    }
    return ~crc;
}

// Reads a standard ZIP (ZIP_STORED method 0) .orionmod container incrementally without full-file double buffering.
inline bool LoadClosedOrionMod(const std::filesystem::path& path, LoadedPackage& out, std::string& err) {
    std::ifstream f(path, std::ios::binary | std::ios::ate);
    if (!f.is_open()) {
        err = "Unable to open .orionmod file: " + path.string();
        return false;
    }
    const auto raw_size = f.tellg();
    if (raw_size < 0) {
        err = "Failed determining size of .orionmod file: " + path.string();
        return false;
    }
    const auto size = static_cast<size_t>(raw_size);
    if (size > MAX_ORIONMOD_FILE_BYTES) {
        err = "Package exceeds maximum allowed size: " + path.string();
        return false;
    }

    const std::string pkg_sha256 = ComputeStreamSha256Hex(f);
    if (pkg_sha256.empty()) {
        err = "Failed hashing .orionmod package: " + path.string();
        return false;
    }

    // Parse Local File Headers sequentially (standard PK\x03\x04 ZIP_STORED entries)
    f.seekg(0, std::ios::beg);
    std::unordered_map<std::string, std::vector<uint8_t>> entries;
    size_t pos = 0;
    size_t total_uncomp = 0;
    size_t total_ram_bytes = 0;
    while (pos + 30 <= size) {
        uint8_t lfh[30]{};
        if (!f.read(reinterpret_cast<char*>(lfh), sizeof(lfh))) {
            err = "Failed reading .orionmod ZIP local header";
            return false;
        }
        uint32_t sig = 0;
        std::memcpy(&sig, lfh, 4);
        if (sig != 0x04034B50U) {
            f.seekg(static_cast<std::streamoff>(pos), std::ios::beg);
            break; // reached central directory or end
        }
        if (entries.size() >= MAX_ORIONMOD_ENTRIES) {
            err = "Package exceeds maximum ZIP entry count";
            return false;
        }
        uint16_t method = 0, name_len = 0, extra_len = 0;
        uint32_t expected_crc = 0, comp_size = 0, uncomp_size = 0;
        std::memcpy(&method, lfh + 8, 2);
        std::memcpy(&expected_crc, lfh + 14, 4);
        std::memcpy(&comp_size, lfh + 18, 4);
        std::memcpy(&uncomp_size, lfh + 22, 4);
        std::memcpy(&name_len, lfh + 26, 2);
        std::memcpy(&extra_len, lfh + 28, 2);
        if (method != 0) {
            err = "Unsupported ZIP compression method (use ZIP_STORED / orion_luauc)";
            return false;
        }
        if (comp_size != uncomp_size || uncomp_size > MAX_ORIONMOD_ENTRY_BYTES) {
            err = "Invalid or oversized ZIP entry";
            return false;
        }
        total_uncomp += uncomp_size;
        if (total_uncomp > MAX_ORIONMOD_TOTAL_UNCOMPRESSED_BYTES) {
            err = "Package exceeds maximum uncompressed payload budget";
            return false;
        }
        size_t data_off = pos + 30 + name_len + extra_len;
        if (data_off + comp_size > size) {
            err = "Truncated .orionmod ZIP entry";
            return false;
        }
        if (total_ram_bytes + comp_size > MAX_ORIONMOD_RAM_BUDGET_BYTES) {
            err = "Package exceeds in-memory RAM budget (" + std::to_string(MAX_ORIONMOD_RAM_BUDGET_BYTES / (1024 * 1024)) + " MB)";
            return false;
        }
        std::string name(name_len, '\0');
        if (name_len > 0 && !f.read(name.data(), name_len)) {
            err = "Failed reading .orionmod ZIP entry name";
            return false;
        }
        if (extra_len > 0) {
            f.seekg(static_cast<std::streamoff>(extra_len), std::ios::cur);
        }
        if (name.empty() || name[0] == '/' || name[0] == '\\' || name.find("..") != std::string::npos) {
            err = "Unsafe .orionmod ZIP entry path: " + name;
            return false;
        }
        if (entries.count(name) > 0) {
            err = "Duplicate .orionmod ZIP entry: " + name;
            return false;
        }
        std::vector<uint8_t> payload(comp_size);
        if (comp_size > 0 && !f.read(reinterpret_cast<char*>(payload.data()), comp_size)) {
            err = "Failed reading .orionmod ZIP entry payload: " + name;
            return false;
        }
        if (expected_crc != 0 && ComputeCrc32(payload.data(), payload.size()) != expected_crc) {
            err = "CRC32 mismatch in .orionmod ZIP entry: " + name;
            return false;
        }
        total_ram_bytes += comp_size;
        entries.emplace(std::move(name), std::move(payload));
        pos = data_off + comp_size;
    }

    // Validate Central Directory headers (PK\x01\x02) & EOCD (PK\x05\x06) when present
    size_t cd_count = 0;
    while (pos + 46 <= size) {
        uint8_t cdh[46]{};
        if (!f.read(reinterpret_cast<char*>(cdh), sizeof(cdh))) {
            err = "Failed reading .orionmod ZIP Central Directory";
            return false;
        }
        uint32_t sig = 0;
        std::memcpy(&sig, cdh, 4);
        if (sig != 0x02014B50U) {
            f.seekg(static_cast<std::streamoff>(pos), std::ios::beg);
            break;
        }
        uint16_t name_len = 0, extra_len = 0, comment_len = 0;
        std::memcpy(&name_len, cdh + 28, 2);
        std::memcpy(&extra_len, cdh + 30, 2);
        std::memcpy(&comment_len, cdh + 32, 2);
        if (pos + 46 + name_len + extra_len + comment_len > size) {
            err = "Truncated .orionmod ZIP Central Directory entry";
            return false;
        }
        std::string cd_name(name_len, '\0');
        if (name_len > 0 && !f.read(cd_name.data(), name_len)) {
            err = "Failed reading .orionmod ZIP Central Directory name";
            return false;
        }
        if (extra_len + comment_len > 0) {
            f.seekg(static_cast<std::streamoff>(extra_len + comment_len), std::ios::cur);
        }
        if (entries.count(cd_name) == 0) {
            err = "Central Directory mismatch for entry: " + cd_name;
            return false;
        }
        ++cd_count;
        pos += 46 + name_len + extra_len + comment_len;
    }
    if (cd_count > 0) {
        if (cd_count != entries.size() || pos + 22 > size) {
            err = "Invalid .orionmod ZIP Central Directory / EOCD";
            return false;
        }
        uint32_t eocd_sig = 0;
        if (!f.read(reinterpret_cast<char*>(&eocd_sig), 4) || eocd_sig != 0x06054B50U) {
            err = "Missing .orionmod ZIP End of Central Directory signature";
            return false;
        }
    }

    auto mit = entries.find("manifest.json");
    if (mit == entries.end()) {
        err = ".orionmod missing manifest.json";
        return false;
    }
    std::string manifest_str(mit->second.begin(), mit->second.end());
    if (!ParseManifestJson(manifest_str, out.manifest, err)) return false;
    out.manifest.is_closed_package = true;
    out.manifest.package_sha256 = pkg_sha256;
    out.source_path = path;

    // Verify SHA-256 integrity for every declared file
    for (const auto& [rel, expected_hash] : out.manifest.sha256_tree) {
        auto eit = entries.find(rel);
        if (eit == entries.end()) {
            err = "Integrity check failed: missing entry " + rel;
            return false;
        }
        std::string actual = ComputeSha256Hex(eit->second.data(), eit->second.size());
        if (actual != expected_hash) {
            err = "SHA-256 mismatch for " + rel;
            return false;
        }
    }

    // Verify optional Ed25519 package signature (reject tampered/malformed signatures)
    if (!out.manifest.publisher_pubkey.empty() || !out.manifest.signature.empty()) {
        auto decode_hex = [](const std::string& hex, std::vector<uint8_t>& dst, size_t expected_bytes) -> bool {
            if (hex.size() != expected_bytes * 2) return false;
            dst.resize(expected_bytes);
            for (size_t i = 0; i < expected_bytes; ++i) {
                auto nibble = [](char c) -> int {
                    if (c >= '0' && c <= '9') return c - '0';
                    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
                    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
                    return -1;
                };
                int hi = nibble(hex[2 * i]);
                int lo = nibble(hex[2 * i + 1]);
                if (hi < 0 || lo < 0) return false;
                dst[i] = static_cast<uint8_t>((hi << 4) | lo);
            }
            return true;
        };
        std::vector<uint8_t> pk_bytes, sig_bytes;
        if (!decode_hex(out.manifest.publisher_pubkey, pk_bytes, 32) ||
            !decode_hex(out.manifest.signature, sig_bytes, 64)) {
            err = "Malformed Ed25519 publisher_pubkey or signature in manifest.json";
            return false;
        }
        nlohmann::json clean_j;
        std::string jerr;
        if (!StrictParseJson(manifest_str, clean_j, jerr, 64) || !clean_j.is_object()) {
            err = "Failed to re-parse manifest.json for signature verification: " + jerr;
            return false;
        }
        clean_j.erase("signature");
        clean_j.erase("publisher_pubkey");
        std::string canonical_stream = clean_j.dump();
        std::vector<std::string> sorted_names;
        sorted_names.reserve(entries.size());
        for (const auto& [ename, _] : entries) {
            if (ename != "manifest.json") sorted_names.push_back(ename);
        }
        std::sort(sorted_names.begin(), sorted_names.end());
        for (const auto& ename : sorted_names) {
            const auto& ebytes = entries.at(ename);
            std::string entry_hex = ComputeSha256Hex(ebytes.data(), ebytes.size());
            std::vector<uint8_t> entry_digest;
            if (!decode_hex(entry_hex, entry_digest, 32)) {
                err = "SHA-256 computation failed during signature verification";
                return false;
            }
            canonical_stream.push_back('\0');
            canonical_stream.append(ename);
            canonical_stream.push_back('\0');
            canonical_stream.append(reinterpret_cast<const char*>(entry_digest.data()), 32);
        }
        std::string msg_hex = ComputeSha256Hex(canonical_stream.data(), canonical_stream.size());
        std::vector<uint8_t> msg_digest;
        if (!decode_hex(msg_hex, msg_digest, 32) ||
            !VerifyEd25519(pk_bytes.data(), msg_digest.data(), msg_digest.size(), sig_bytes.data())) {
            err = "Ed25519 signature verification failed for " + out.manifest.id;
            return false;
        }
        out.manifest.signature_verified = true;
    }

    std::unordered_set<std::string> declared_exts(
        out.manifest.native_extensions.begin(),
        out.manifest.native_extensions.end());

    if (declared_exts.size() > MAX_ORIONMOD_NATIVE_EXT_COUNT) {
        err = "Package exceeds maximum native extension count";
        return false;
    }

    size_t total_assets_bytes = 0;
    for (auto& [rel, bytes] : entries) {
        if (rel.rfind("bytecode/", 0) == 0 && rel.size() > 15 && rel.substr(rel.size() - 6) == ".luauc") {
            std::string mod_name = rel.substr(9, rel.size() - 9 - 6);
            if (IsEncryptedBytecode(bytes)) {
                std::string plain_bc;
                if (!DecryptBytecode(bytes, out.manifest.id, plain_bc)) {
                    err = "Failed to decrypt protected bytecode module: " + rel;
                    return false;
                }
                out.bytecode_modules[mod_name] = std::move(plain_bc);
            } else {
                out.bytecode_modules[mod_name] = std::string(bytes.begin(), bytes.end());
            }
        } else if (declared_exts.count(rel) > 0) {
            out.native_extension_binaries[rel] = std::move(bytes);
        } else if (rel.rfind("assets/", 0) == 0) {
            if (out.assets.size() >= MAX_ORIONMOD_ASSETS_COUNT) {
                err = "Package exceeds maximum embedded asset count";
                return false;
            }
            total_assets_bytes += bytes.size();
            if (total_assets_bytes > MAX_ORIONMOD_ASSETS_BYTES) {
                err = "Package exceeds maximum embedded asset memory budget";
                return false;
            }
            out.assets[rel.substr(7)] = std::move(bytes);
        }
    }
    return true;
}

// Loads a Dev Mode mod directory containing orion_mod.json + src/*.luau
inline bool LoadDevModFolder(const std::filesystem::path& dir, LoadedPackage& out, std::string& err) {
    auto mpath = dir / "orion_mod.json";
    if (!std::filesystem::exists(mpath)) {
        err = "Dev mod folder missing orion_mod.json: " + dir.string();
        return false;
    }
    std::ifstream mf(mpath);
    std::stringstream ss;
    ss << mf.rdbuf();
    if (!ParseManifestJson(ss.str(), out.manifest, err)) return false;
    out.manifest.is_closed_package = false;
    out.manifest.package_sha256 = ComputeDevFolderSha256Hex(dir);
    out.source_path = dir;

    auto has_luau = [](const std::filesystem::path& p) -> bool {
        std::error_code ec;
        if (!std::filesystem::exists(p, ec)) return false;
        for (const auto& ent : std::filesystem::recursive_directory_iterator(p, ec)) {
            if (ent.is_regular_file(ec) && ent.path().extension() == ".luau") return true;
        }
        return false;
    };
    auto src_dir = dir / "src";
    if (!has_luau(src_dir)) {
        auto scripts_dir = dir / "source" / "scripts";
        auto source_dir = dir / "source";
        if (has_luau(scripts_dir)) src_dir = scripts_dir;
        else if (has_luau(source_dir)) src_dir = source_dir;
    }
    if (std::filesystem::exists(src_dir)) {
        for (const auto& ent : std::filesystem::recursive_directory_iterator(src_dir)) {
            if (!ent.is_regular_file()) continue;
            if (ent.path().extension() != ".luau") continue;
            auto rel = std::filesystem::relative(ent.path(), src_dir).generic_string();
            if (rel.size() > 5) rel = rel.substr(0, rel.size() - 5);
            std::ifstream sf(ent.path(), std::ios::binary);
            std::stringstream sbuf;
            sbuf << sf.rdbuf();
            out.source_modules[rel] = sbuf.str();
        }
    }
    return true;
}

} // namespace orion::luau
