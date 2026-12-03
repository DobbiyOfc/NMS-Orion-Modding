// orion_luauc — Offline Luau Bytecode Compiler & Closed .orionmod Packager
// Compiles src/*.luau -> bytecode/*.luauc (optimizationLevel=2, debugLevel=0)
// and writes a self-contained ZIP_STORED .orionmod with SHA-256 integrity manifest.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <bcrypt.h>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

#include "Luau/Compiler.h"
#include "native/luau/OrionLuauPackage.h"

namespace fs = std::filesystem;

static uint32_t Crc32(const uint8_t* data, size_t len) {
    uint32_t crc = 0xFFFFFFFFU;
    for (size_t i = 0; i < len; ++i) {
        crc ^= data[i];
        for (int b = 0; b < 8; ++b) {
            crc = (crc >> 1) ^ (0xEDB88320U & (0U - (crc & 1U)));
        }
    }
    return ~crc;
}

struct ZipEntry {
    std::string name;
    std::vector<uint8_t> data;
    uint32_t crc = 0;
    uint32_t local_offset = 0;
};

static bool WriteZipStored(const fs::path& out_path, std::vector<ZipEntry>& entries) {
    std::ofstream f(out_path, std::ios::binary);
    if (!f.is_open()) return false;

    auto w16 = [&](uint16_t v) { f.write(reinterpret_cast<const char*>(&v), 2); };
    auto w32 = [&](uint32_t v) { f.write(reinterpret_cast<const char*>(&v), 4); };

    for (auto& e : entries) {
        e.crc = Crc32(e.data.data(), e.data.size());
        e.local_offset = static_cast<uint32_t>(f.tellp());
        w32(0x04034B50U); // Local file header signature
        w16(20);          // Version needed
        w16(0);           // Flags
        w16(0);           // Method = STORE
        w16(0); w16(0);   // Time/Date
        w32(e.crc);
        w32(static_cast<uint32_t>(e.data.size()));
        w32(static_cast<uint32_t>(e.data.size()));
        w16(static_cast<uint16_t>(e.name.size()));
        w16(0);           // Extra len
        f.write(e.name.data(), e.name.size());
        if (!e.data.empty()) {
            f.write(reinterpret_cast<const char*>(e.data.data()), e.data.size());
        }
    }

    uint32_t cd_offset = static_cast<uint32_t>(f.tellp());
    for (const auto& e : entries) {
        w32(0x02014B50U); // Central directory signature
        w16(20); w16(20);
        w16(0); w16(0);
        w16(0); w16(0);
        w32(e.crc);
        w32(static_cast<uint32_t>(e.data.size()));
        w32(static_cast<uint32_t>(e.data.size()));
        w16(static_cast<uint16_t>(e.name.size()));
        w16(0); w16(0); w16(0); w16(0);
        w32(0);
        w32(e.local_offset);
        f.write(e.name.data(), e.name.size());
    }
    uint32_t cd_size = static_cast<uint32_t>(f.tellp()) - cd_offset;

    w32(0x06054B50U); // End of central directory
    w16(0); w16(0);
    w16(static_cast<uint16_t>(entries.size()));
    w16(static_cast<uint16_t>(entries.size()));
    w32(cd_size);
    w32(cd_offset);
    w16(0);
    return f.good();
}

static std::string InjectSha256Tree(const std::string& raw_manifest,
                                    const std::vector<std::pair<std::string, std::string>>& hashes) {
    auto brace = raw_manifest.rfind('}');
    if (brace == std::string::npos) return raw_manifest;
    std::ostringstream oss;
    oss << raw_manifest.substr(0, brace);
    // Add comma if needed
    std::string prefix = oss.str();
    size_t last_non_ws = prefix.find_last_not_of(" \t\r\n");
    if (last_non_ws != std::string::npos && prefix[last_non_ws] != '{' && prefix[last_non_ws] != ',') {
        oss << ",";
    }
    oss << "\n  \"sha256_tree\": {\n";
    for (size_t i = 0; i < hashes.size(); ++i) {
        oss << "    \"" << hashes[i].first << "\": \"" << hashes[i].second << "\"";
        if (i + 1 < hashes.size()) oss << ",";
        oss << "\n";
    }
    oss << "  }\n}\n";
    return oss.str();
}

int main(int argc, char** argv) {
    if (argc < 3) {
        std::cerr << "Usage: orion_luauc <mod_project_dir> <output.orionmod> [--debug] [--open | --encrypt]\n";
        return 1;
    }

    fs::path mod_dir = argv[1];
    fs::path out_file = argv[2];
    bool debug_mode = false;
    bool open_mode = false;
    bool encrypt_mode = false;
    for (int i = 3; i < argc; ++i) {
        std::string flag = argv[i];
        if (flag == "--debug") debug_mode = true;
        else if (flag == "--open") open_mode = true;
        else if (flag == "--encrypt") encrypt_mode = true;
    }
    if (open_mode && encrypt_mode) {
        std::cerr << "[orion_luauc] Cannot combine --open and --encrypt.\n";
        return 1;
    }

    fs::path manifest_path = mod_dir / "orion_mod.json";
    if (!fs::exists(manifest_path)) {
        std::cerr << "[orion_luauc] Missing orion_mod.json in " << mod_dir << "\n";
        return 2;
    }

    std::ifstream mf(manifest_path);
    std::stringstream mbuf;
    mbuf << mf.rdbuf();
    std::string manifest_raw = mbuf.str();

    orion::luau::ModManifest parsed;
    std::string perr;
    if (!orion::luau::ParseManifestJson(manifest_raw, parsed, perr)) {
        std::cerr << "[orion_luauc] Invalid manifest: " << perr << "\n";
        return 3;
    }

    {
        auto dot = parsed.api_version.find('.');
        bool ver_ok = (dot != std::string::npos && dot > 0);
        for (size_t i = 0; ver_ok && i < dot; ++i) {
            if (parsed.api_version[i] < '0' || parsed.api_version[i] > '9') ver_ok = false;
        }
        int major = ver_ok ? std::atoi(parsed.api_version.substr(0, dot).c_str()) : -1;
        if (major != 1) {
            std::cerr << "[orion_luauc] Unsupported api_version '" << parsed.api_version
                      << "' (expected major 1.x, e.g. 1.0 or 1.2.0)\n";
            return 3;
        }
    }

    // Check optional package_mode in orion_mod.json when no explicit flag was passed
    if (!open_mode && !encrypt_mode) {
        if (manifest_raw.find("\"package_mode\"") != std::string::npos) {
            if (manifest_raw.find("\"encrypted\"") != std::string::npos) encrypt_mode = true;
            else if (manifest_raw.find("\"open\"") != std::string::npos) open_mode = true;
        }
    }

    Luau::CompileOptions opts;
    opts.optimizationLevel = (debug_mode && !encrypt_mode) ? 1 : 2;
    opts.debugLevel = (debug_mode && !encrypt_mode) ? 2 : 0; // Strip local names & line info in closed/encrypted builds!
    opts.coverageLevel = 0;

    std::vector<ZipEntry> entries;
    std::vector<std::pair<std::string, std::string>> sha_tree;

    // 1. Compile all .luau sources -> bytecode/*.luauc (supports src/, source/scripts/, or source/)
    auto has_luau = [](const fs::path& dir) -> bool {
        if (!fs::exists(dir)) return false;
        for (const auto& ent : fs::recursive_directory_iterator(dir)) {
            if (ent.is_regular_file() && ent.path().extension() == ".luau") return true;
        }
        return false;
    };
    fs::path src_dir = mod_dir / "src";
    if (!has_luau(src_dir)) {
        fs::path scripts_dir = mod_dir / "source" / "scripts";
        fs::path source_dir = mod_dir / "source";
        if (has_luau(scripts_dir)) src_dir = scripts_dir;
        else if (has_luau(source_dir)) src_dir = source_dir;
    }
    if (!fs::exists(src_dir)) {
        std::cerr << "[orion_luauc] Missing src/ or source/scripts/ directory\n";
        return 4;
    }

    int compiled_count = 0;
    bool entry_found = false;
    for (const auto& ent : fs::recursive_directory_iterator(src_dir)) {
        if (!ent.is_regular_file() || ent.path().extension() != ".luau") continue;
        auto rel = fs::relative(ent.path(), src_dir).generic_string();
        std::string mod_name = rel.substr(0, rel.size() - 5);
        if (mod_name == parsed.entry) entry_found = true;

        std::ifstream sf(ent.path(), std::ios::binary);
        std::stringstream sbuf;
        sbuf << sf.rdbuf();
        std::string source = sbuf.str();

        std::string bytecode = Luau::compile(source, opts);
        // Luau::compile prefixes compile errors with '\0'
        if (!bytecode.empty() && bytecode[0] == '\0') {
            std::cerr << "[orion_luauc] Compile error in " << rel << ": " << bytecode.substr(1) << "\n";
            return 5;
        }

        std::string zip_rel = "bytecode/" + mod_name + ".luauc";
        std::vector<uint8_t> bytes(bytecode.begin(), bytecode.end());
        if (encrypt_mode) {
            std::vector<uint8_t> encrypted;
            if (!orion::luau::EncryptBytecode(bytes, parsed.id, encrypted)) {
                std::cerr << "[orion_luauc] Failed encrypting module " << rel << "\n";
                return 5;
            }
            bytes = std::move(encrypted);
        }
        std::string hash = orion::luau::ComputeSha256Hex(bytes.data(), bytes.size());
        sha_tree.push_back({zip_rel, hash});
        entries.push_back(ZipEntry{zip_rel, std::move(bytes)});

        if (open_mode) {
            std::string src_zip_rel = "src/" + rel;
            std::vector<uint8_t> src_bytes(source.begin(), source.end());
            std::string src_hash = orion::luau::ComputeSha256Hex(src_bytes.data(), src_bytes.size());
            sha_tree.push_back({src_zip_rel, src_hash});
            entries.push_back(ZipEntry{src_zip_rel, std::move(src_bytes)});
        }
        ++compiled_count;
    }

    if (compiled_count == 0) {
        std::cerr << "[orion_luauc] No .luau modules found under " << src_dir.string() << "\n";
        return 4;
    }
    if (!entry_found) {
        std::cerr << "[orion_luauc] Entry module '" << parsed.entry << ".luau' not found in " << src_dir.string() << "\n";
        return 4;
    }

    // 2. Pack assets/ (or raw/ for Orion Studio projects)
    fs::path assets_dir = mod_dir / "assets";
    if (!fs::exists(assets_dir) && fs::exists(mod_dir / "raw")) {
        assets_dir = mod_dir / "raw";
    }
    if (fs::exists(assets_dir)) {
        for (const auto& ent : fs::recursive_directory_iterator(assets_dir)) {
            if (!ent.is_regular_file()) continue;
            auto rel = fs::relative(ent.path(), assets_dir).generic_string();
            std::ifstream af(ent.path(), std::ios::binary | std::ios::ate);
            size_t sz = static_cast<size_t>(af.tellg());
            af.seekg(0, std::ios::beg);
            std::vector<uint8_t> bytes(sz);
            if (sz > 0) af.read(reinterpret_cast<char*>(bytes.data()), sz);
            std::string zip_rel = "assets/" + rel;
            std::string hash = orion::luau::ComputeSha256Hex(bytes.data(), bytes.size());
            sha_tree.push_back({zip_rel, hash});
            entries.push_back(ZipEntry{zip_rel, std::move(bytes)});
        }
    }

    if (open_mode) {
        std::vector<uint8_t> mod_json_bytes(manifest_raw.begin(), manifest_raw.end());
        sha_tree.push_back({"orion_mod.json", orion::luau::ComputeSha256Hex(mod_json_bytes.data(), mod_json_bytes.size())});
        entries.push_back(ZipEntry{"orion_mod.json", std::move(mod_json_bytes)});
    }

    // 3. Embed manifest.json with SHA-256 integrity tree
    std::string final_manifest = InjectSha256Tree(manifest_raw, sha_tree);
    entries.insert(entries.begin(), ZipEntry{
        "manifest.json",
        std::vector<uint8_t>(final_manifest.begin(), final_manifest.end())
    });

    fs::create_directories(out_file.parent_path());
    if (!WriteZipStored(out_file, entries)) {
        std::cerr << "[orion_luauc] Failed writing " << out_file << "\n";
        return 6;
    }

    const char* mode_label = encrypt_mode ? "encrypted" : (open_mode ? "open/editable" : "closed");
    std::cout << "[orion_luauc] Built " << mode_label << " package: " << out_file.string()
              << " (" << compiled_count << " bytecode modules, " << sha_tree.size() << " verified entries)\n";
    return 0;
}
