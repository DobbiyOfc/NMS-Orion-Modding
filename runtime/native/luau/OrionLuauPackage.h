#pragma once
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <bcrypt.h>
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

namespace orion::luau {

struct ModManifest {
    std::string id;
    std::string name;
    std::string version = "1.0.0";
    std::string author;
    std::string api_version = "1.0";
    std::string entry = "main"; // logical module name (e.g. "main" -> bytecode/main.luauc or src/main.luau)
    std::unordered_set<std::string> permissions;
    std::unordered_set<std::string> codegen_modules;
    std::vector<std::string> native_extensions;
    std::unordered_map<std::string, std::string> sha256_tree;
    double max_frame_budget_ms = 0.5;
    size_t max_memory_bytes = 32 * 1024 * 1024; // 32 MB default per mod
    bool is_closed_package = false;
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
        bool hashed = len == 0 || BCRYPT_SUCCESS(BCryptHashData(
            hHash, reinterpret_cast<PUCHAR>(const_cast<void*>(data)), static_cast<ULONG>(len), 0));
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

// Lightweight RFC-8259-aware JSON helpers for manifest.json (no external dependency required).
namespace mini_json {

inline bool ParseJsonStringAt(const std::string& json, size_t quote_pos, std::string& out, size_t& next_pos) {
    if (quote_pos >= json.size() || json[quote_pos] != '"') return false;
    out.clear();
    for (size_t i = quote_pos + 1; i < json.size(); ++i) {
        char c = json[i];
        if (c == '"') {
            next_pos = i + 1;
            return true;
        }
        if (c == '\\') {
            if (i + 1 >= json.size()) return false;
            char esc = json[++i];
            switch (esc) {
                case '"':  out.push_back('"'); break;
                case '\\': out.push_back('\\'); break;
                case '/':  out.push_back('/'); break;
                case 'b':  out.push_back('\b'); break;
                case 'f':  out.push_back('\f'); break;
                case 'n':  out.push_back('\n'); break;
                case 'r':  out.push_back('\r'); break;
                case 't':  out.push_back('\t'); break;
                case 'u': {
                    if (i + 4 >= json.size()) return false;
                    unsigned int cp = 0;
                    for (int k = 1; k <= 4; ++k) {
                        char h = json[i + k];
                        cp <<= 4;
                        if (h >= '0' && h <= '9') cp |= static_cast<unsigned int>(h - '0');
                        else if (h >= 'a' && h <= 'f') cp |= static_cast<unsigned int>(h - 'a' + 10);
                        else if (h >= 'A' && h <= 'F') cp |= static_cast<unsigned int>(h - 'A' + 10);
                        else return false;
                    }
                    i += 4;
                    if (cp <= 0x7F) {
                        out.push_back(static_cast<char>(cp));
                    } else if (cp <= 0x7FF) {
                        out.push_back(static_cast<char>(0xC0 | ((cp >> 6) & 0x1F)));
                        out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
                    } else {
                        out.push_back(static_cast<char>(0xE0 | ((cp >> 12) & 0x0F)));
                        out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));
                        out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
                    }
                    break;
                }
                default: out.push_back(esc); break;
            }
        } else {
            out.push_back(c);
        }
    }
    return false;
}

inline size_t FindKeyColon(const std::string& json, const std::string& key) {
    size_t i = 0;
    while (i < json.size()) {
        if (json[i] == '"') {
            std::string parsed;
            size_t next = i + 1;
            if (!ParseJsonStringAt(json, i, parsed, next)) return std::string::npos;
            size_t p = next;
            while (p < json.size() && (json[p] == ' ' || json[p] == '\t' || json[p] == '\r' || json[p] == '\n')) ++p;
            if (p < json.size() && json[p] == ':' && parsed == key) {
                return p;
            }
            i = next;
        } else {
            ++i;
        }
    }
    return std::string::npos;
}

inline size_t FindMatchingBracket(const std::string& json, size_t open_pos, char open_ch, char close_ch) {
    int depth = 0;
    for (size_t i = open_pos; i < json.size(); ++i) {
        if (json[i] == '"') {
            std::string tmp;
            size_t next = i + 1;
            if (!ParseJsonStringAt(json, i, tmp, next)) return std::string::npos;
            i = next - 1;
        } else if (json[i] == open_ch) {
            ++depth;
        } else if (json[i] == close_ch) {
            if (--depth == 0) return i;
        }
    }
    return std::string::npos;
}

inline std::string ExtractString(const std::string& json, const std::string& key, const std::string& def = "") {
    size_t colon = FindKeyColon(json, key);
    if (colon == std::string::npos) return def;
    size_t p = colon + 1;
    while (p < json.size() && (json[p] == ' ' || json[p] == '\t' || json[p] == '\r' || json[p] == '\n')) ++p;
    std::string out;
    size_t next = 0;
    if (ParseJsonStringAt(json, p, out, next)) return out;
    return def;
}

inline double ExtractNumber(const std::string& json, const std::string& key, double def) {
    size_t colon = FindKeyColon(json, key);
    if (colon == std::string::npos) return def;
    size_t pos = colon + 1;
    while (pos < json.size() && (json[pos] == ' ' || json[pos] == '\t' || json[pos] == '\r' || json[pos] == '\n')) ++pos;
    try {
        return std::stod(json.substr(pos));
    } catch (...) {
        return def;
    }
}

inline std::vector<std::string> ExtractStringArray(const std::string& json, const std::string& key) {
    std::vector<std::string> res;
    size_t colon = FindKeyColon(json, key);
    if (colon == std::string::npos) return res;
    size_t pos = colon + 1;
    while (pos < json.size() && (json[pos] == ' ' || json[pos] == '\t' || json[pos] == '\r' || json[pos] == '\n')) ++pos;
    if (pos >= json.size() || json[pos] != '[') return res;
    size_t end = FindMatchingBracket(json, pos, '[', ']');
    if (end == std::string::npos) return res;
    size_t i = pos + 1;
    while (i < end) {
        if (json[i] == '"') {
            std::string item;
            size_t next = i + 1;
            if (!ParseJsonStringAt(json, i, item, next)) break;
            res.push_back(std::move(item));
            i = next;
        } else {
            ++i;
        }
    }
    return res;
}

inline std::unordered_map<std::string, std::string> ExtractStringMap(const std::string& json, const std::string& key) {
    std::unordered_map<std::string, std::string> res;
    size_t colon = FindKeyColon(json, key);
    if (colon == std::string::npos) return res;
    size_t pos = colon + 1;
    while (pos < json.size() && (json[pos] == ' ' || json[pos] == '\t' || json[pos] == '\r' || json[pos] == '\n')) ++pos;
    if (pos >= json.size() || json[pos] != '{') return res;
    size_t end = FindMatchingBracket(json, pos, '{', '}');
    if (end == std::string::npos) return res;
    size_t i = pos + 1;
    while (i < end) {
        if (json[i] != '"') { ++i; continue; }
        std::string k, v;
        size_t next = i + 1;
        if (!ParseJsonStringAt(json, i, k, next)) break;
        size_t c = next;
        while (c < end && json[c] != ':') ++c;
        if (c >= end) break;
        size_t vpos = c + 1;
        while (vpos < end && (json[vpos] == ' ' || json[vpos] == '\t' || json[vpos] == '\r' || json[vpos] == '\n')) ++vpos;
        if (vpos < end && json[vpos] == '"') {
            if (!ParseJsonStringAt(json, vpos, v, next)) break;
            res[std::move(k)] = std::move(v);
            i = next;
        } else {
            i = vpos + 1;
        }
    }
    return res;
}

} // namespace mini_json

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
    out.id = mini_json::ExtractString(json, "id");
    if (!IsValidModId(out.id)) {
        err = "Manifest missing or invalid 'id' field (allowed: [a-zA-Z0-9._-], 1-64 chars, no '..')";
        return false;
    }
    out.name = mini_json::ExtractString(json, "name", out.id);
    out.version = mini_json::ExtractString(json, "version", "1.0.0");
    out.author = mini_json::ExtractString(json, "author", "unknown");
    out.api_version = mini_json::ExtractString(json, "api_version", "1.0");
    out.entry = mini_json::ExtractString(json, "entry", "main");
    double budget = mini_json::ExtractNumber(json, "max_frame_budget_ms", 0.5);
    if (budget < 0.05) budget = 0.05;
    if (budget > 16.0) budget = 16.0;
    out.max_frame_budget_ms = budget;
    double mem_mb = mini_json::ExtractNumber(json, "max_memory_mb", 32.0);
    if (mem_mb > 1.0 && mem_mb <= 512.0) {
        out.max_memory_bytes = static_cast<size_t>(mem_mb * 1024.0 * 1024.0);
    }
    for (const auto& p : mini_json::ExtractStringArray(json, "permissions")) {
        out.permissions.insert(p);
    }
    for (const auto& c : mini_json::ExtractStringArray(json, "codegen")) {
        out.codegen_modules.insert(c);
    }
    out.native_extensions = mini_json::ExtractStringArray(json, "native_extensions");
    out.sha256_tree = mini_json::ExtractStringMap(json, "sha256_tree");
    return true;
}

// Package resource limits (mitigate excessive memory allocation before VM boot)
constexpr size_t MAX_ORIONMOD_FILE_BYTES = 4ULL * 1024ULL * 1024ULL * 1024ULL;
constexpr size_t MAX_ORIONMOD_ENTRIES = 32768;
constexpr size_t MAX_ORIONMOD_ENTRY_BYTES = 512ULL * 1024ULL * 1024ULL;
constexpr size_t MAX_ORIONMOD_TOTAL_UNCOMPRESSED_BYTES = 4ULL * 1024ULL * 1024ULL * 1024ULL;
constexpr size_t MAX_ORIONMOD_ASSETS_COUNT = 16384;
constexpr size_t MAX_ORIONMOD_ASSETS_BYTES = 4ULL * 1024ULL * 1024ULL * 1024ULL;
constexpr size_t MAX_ORIONMOD_NATIVE_EXT_COUNT = 8;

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

// Reads a standard ZIP (ZIP_STORED method 0) .orionmod container directly into memory.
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
    f.seekg(0, std::ios::beg);
    std::vector<uint8_t> buf(size);
    if (size > 0 && !f.read(reinterpret_cast<char*>(buf.data()), size)) {
        err = "Failed reading .orionmod file";
        return false;
    }

    // Parse Local File Headers sequentially (standard PK\x03\x04 ZIP_STORED entries)
    std::unordered_map<std::string, std::vector<uint8_t>> entries;
    size_t pos = 0;
    size_t total_uncomp = 0;
    while (pos + 30 <= size) {
        uint32_t sig = 0;
        std::memcpy(&sig, buf.data() + pos, 4);
        if (sig != 0x04034B50U) break; // reached central directory or end
        if (entries.size() >= MAX_ORIONMOD_ENTRIES) {
            err = "Package exceeds maximum ZIP entry count";
            return false;
        }
        uint16_t method = 0, name_len = 0, extra_len = 0;
        uint32_t expected_crc = 0, comp_size = 0, uncomp_size = 0;
        std::memcpy(&method, buf.data() + pos + 8, 2);
        std::memcpy(&expected_crc, buf.data() + pos + 14, 4);
        std::memcpy(&comp_size, buf.data() + pos + 18, 4);
        std::memcpy(&uncomp_size, buf.data() + pos + 22, 4);
        std::memcpy(&name_len, buf.data() + pos + 26, 2);
        std::memcpy(&extra_len, buf.data() + pos + 28, 2);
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
        std::string name(reinterpret_cast<const char*>(buf.data() + pos + 30), name_len);
        if (name.empty() || name[0] == '/' || name[0] == '\\' || name.find("..") != std::string::npos) {
            err = "Unsafe .orionmod ZIP entry path: " + name;
            return false;
        }
        if (entries.count(name) > 0) {
            err = "Duplicate .orionmod ZIP entry: " + name;
            return false;
        }
        if (expected_crc != 0 && ComputeCrc32(buf.data() + data_off, comp_size) != expected_crc) {
            err = "CRC32 mismatch in .orionmod ZIP entry: " + name;
            return false;
        }
        std::vector<uint8_t> payload(buf.data() + data_off, buf.data() + data_off + comp_size);
        entries.emplace(std::move(name), std::move(payload));
        pos = data_off + comp_size;
    }

    // Validate Central Directory headers (PK\x01\x02) & EOCD (PK\x05\x06) when present
    size_t cd_count = 0;
    while (pos + 46 <= size) {
        uint32_t sig = 0;
        std::memcpy(&sig, buf.data() + pos, 4);
        if (sig != 0x02014B50U) break;
        uint16_t name_len = 0, extra_len = 0, comment_len = 0;
        std::memcpy(&name_len, buf.data() + pos + 28, 2);
        std::memcpy(&extra_len, buf.data() + pos + 30, 2);
        std::memcpy(&comment_len, buf.data() + pos + 32, 2);
        if (pos + 46 + name_len + extra_len + comment_len > size) {
            err = "Truncated .orionmod ZIP Central Directory entry";
            return false;
        }
        std::string cd_name(reinterpret_cast<const char*>(buf.data() + pos + 46), name_len);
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
        std::memcpy(&eocd_sig, buf.data() + pos, 4);
        if (eocd_sig != 0x06054B50U) {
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
            out.bytecode_modules[mod_name] = std::string(bytes.begin(), bytes.end());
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
