#pragma once
#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <string>
#include <unordered_map>
#include <vector>

#include "native/api_contract/OrionApiV1.h"

namespace orion::luau {

struct GlobalFieldMeta {
    uint64_t offset = 0;
    std::string type = "f32"; // f32, f64, i32, u32, u64, i64, bool
    int confidence = 0;
};

struct GlobalSingletonMeta {
    std::string alias;
    std::string class_name;
    uint64_t rva = 0;
    int confidence = 0;
    std::unordered_map<std::string, GlobalFieldMeta> fields;
};

struct GlobalDiffEntry {
    std::string full_key;
    double original_val = 0.0;
    double current_val = 0.0;
};

// Safe, versioned Live Globals store with real NMS RAM sync via orion_globals_cache.json
// plus automatic per-mod backup, batch transactions, and rollback on unload.
class OrionLuauGlobals {
public:
    OrionLuauGlobals() {
        defaults_["player.JetpackMaxSpeed"] = 8.0;
        defaults_["player.JetpackForce"] = 31.0;
        defaults_["player.JetpackUpForce"] = 30.0;
        defaults_["player.JetpackFillRate"] = 0.5;
        defaults_["player.GroundRunSpeed"] = 8.0;
        defaults_["player.GroundWalkSpeed"] = 4.4;
        defaults_["spaceship.LandingMaxSpeed"] = 80.0;
        defaults_["spaceship.HoverTakeoffHeight"] = 35.0;
        defaults_["spaceship.ShieldRechargeRate"] = 6.0;
        defaults_["building.MinRadiusForBases"] = 300.0;
        defaults_["building.MaxRadiusForPlanetBases"] = 1000.0;
        defaults_["ui.MouseSensitivity"] = 1.0;
        current_ = defaults_;

        // Seed fallback GcPlayerGlobals offsets so player speed APIs work even in Portable mode
        GlobalSingletonMeta playerMeta;
        playerMeta.alias = "player";
        playerMeta.class_name = "GcPlayerGlobals";
        playerMeta.rva = 0x532B290ULL;
        playerMeta.confidence = 98;
        playerMeta.fields["GroundRunSpeed"] = {0x12D8ULL, "f32", 98};
        playerMeta.fields["GroundRunSpeedLowG"] = {0x12DCULL, "f32", 98};
        playerMeta.fields["GroundWalkSpeed"] = {0x12F0ULL, "f32", 98};
        playerMeta.fields["GroundWalkSpeedLowG"] = {0x12F4ULL, "f32", 98};
        playerMeta.fields["JetpackFillRate"] = {0x1494ULL, "f32", 98};
        playerMeta.fields["JetpackMaxSpeed"] = {0x14C8ULL, "f32", 98};
        playerMeta.fields["RocketBootsMaxSpeed"] = {0x17CCULL, "f32", 98};
        playerMeta.fields["SpaceJetpackMaxSpeed"] = {0x1878ULL, "f32", 98};
        playerMeta.fields["SurfaceSwimMaxSpeed"] = {0x1940ULL, "f32", 98};
        playerMeta.fields["UnderwaterSwimMaxSpeed"] = {0x1AB4ULL, "f32", 98};
        singletons_["player"] = std::move(playerMeta);
    }

    // Loads 34 singletons & 5,241+ field offsets from orion_globals_cache.json
    bool LoadCacheFile(const std::filesystem::path& cache_path) {
        std::error_code ec;
        if (!std::filesystem::exists(cache_path, ec)) return false;
        std::ifstream f(cache_path, std::ios::binary);
        if (!f.is_open()) return false;
        std::ostringstream ss;
        ss << f.rdbuf();
        return ParseGlobalsCacheJson(ss.str());
    }

    void AutoLoadCache(const std::filesystem::path& search_root) {
        if (cache_loaded_) return;
        std::vector<std::filesystem::path> candidates = {
            search_root / "orion_globals_cache.json",
            search_root.parent_path() / "orion_globals_cache.json",
            search_root / "toolchain" / "reflect" / "cache" / "orion_globals_cache.json",
            search_root.parent_path() / "toolchain" / "reflect" / "cache" / "orion_globals_cache.json",
            search_root.parent_path().parent_path() / "toolchain" / "reflect" / "cache" / "orion_globals_cache.json",
            std::filesystem::current_path() / "orion_globals_cache.json",
            std::filesystem::current_path() / "toolchain" / "reflect" / "cache" / "orion_globals_cache.json",
        };
        for (const auto& p : candidates) {
            if (LoadCacheFile(p)) {
                cache_loaded_ = true;
                return;
            }
        }
    }

    size_t SingletonCount() const { return singletons_.size(); }

    std::vector<std::string> AvailableGlobals() const {
        std::vector<std::string> out;
        out.reserve(singletons_.size());
        for (const auto& [alias, _] : singletons_) out.push_back(alias);
        if (out.empty()) {
            out = {"player", "spaceship", "building", "ui", "sky", "env"};
        }
        std::sort(out.begin(), out.end());
        return out;
    }

    std::vector<std::string> ListFields(const std::string& domain) const {
        std::vector<std::string> out;
        std::string d = ToLower(domain);
        auto it = singletons_.find(d);
        if (it != singletons_.end()) {
            out.reserve(it->second.fields.size());
            for (const auto& [fname, _] : it->second.fields) out.push_back(fname);
            std::sort(out.begin(), out.end());
            return out;
        }
        std::string prefix = d + ".";
        for (const auto& [k, _] : current_) {
            if (k.rfind(prefix, 0) == 0) out.push_back(k.substr(prefix.size()));
        }
        std::sort(out.begin(), out.end());
        return out;
    }

    std::vector<std::string> Search(const std::string& query, size_t limit = 50) const {
        std::string q = ToLower(query);
        std::vector<std::string> hits;
        if (!singletons_.empty()) {
            for (const auto& [alias, s] : singletons_) {
                for (const auto& [fname, _] : s.fields) {
                    std::string full = alias + "." + fname;
                    if (q.empty() || ToLower(full).find(q) != std::string::npos) {
                        hits.push_back(full);
                        if (hits.size() >= limit) {
                            std::sort(hits.begin(), hits.end());
                            return hits;
                        }
                    }
                }
            }
        } else {
            for (const auto& [k, _] : current_) {
                if (q.empty() || ToLower(k).find(q) != std::string::npos) {
                    hits.push_back(k);
                    if (hits.size() >= limit) break;
                }
            }
        }
        std::sort(hits.begin(), hits.end());
        return hits;
    }

    std::vector<GlobalDiffEntry> Diff() const {
        std::vector<GlobalDiffEntry> out;
        for (const auto& [mod_id, origs] : originals_by_mod_) {
            for (const auto& [k, orig_v] : origs) {
                double cur_v = orig_v;
                auto cit = current_.find(k);
                if (cit != current_.end()) cur_v = cit->second;
                out.push_back(GlobalDiffEntry{k, orig_v, cur_v});
            }
        }
        return out;
    }

    bool Get(const std::string& domain, const std::string& field, double& out_val,
             orion::contract::IOrionApiV1* api = nullptr) const {
        std::string d = ToLower(domain);
        std::string key = d + "." + field;

        // If modified locally in this session or mock mode, prefer current_ when live RAM is unavailable
        if (api && api->GetModuleBase() != 0) {
            double ram_val = 0.0;
            if (ReadFromRam(api, d, field, ram_val)) {
                out_val = ram_val;
                return true;
            }
        }

        auto it = current_.find(key);
        if (it == current_.end()) return false;
        out_val = it->second;
        return true;
    }

    bool Set(const std::string& mod_id, const std::string& domain, const std::string& field, double val,
             orion::contract::IOrionApiV1* api = nullptr) {
        std::string d = ToLower(domain);
        std::string key = d + "." + field;

        if (originals_by_mod_[mod_id].find(key) == originals_by_mod_[mod_id].end()) {
            double orig = val;
            if (!Get(d, field, orig, api)) {
                auto it = current_.find(key);
                orig = (it != current_.end()) ? it->second : val;
            }
            originals_by_mod_[mod_id][key] = orig;
        }
        // Record in active transaction batch if one is open
        auto bit = active_batches_.find(mod_id);
        if (bit != active_batches_.end() && bit->second.find(key) == bit->second.end()) {
            double before_val = val;
            if (!Get(d, field, before_val, api)) {
                auto it = current_.find(key);
                before_val = (it != current_.end()) ? it->second : val;
            }
            bit->second[key] = before_val;
        }

        current_[key] = val;
        if (api && api->GetModuleBase() != 0) {
            auto sit = singletons_.find(d);
            if (sit != singletons_.end() && sit->second.fields.find(field) != sit->second.fields.end()) {
                if (!WriteToRam(api, d, field, val)) {
                    api->Log("WARN", mod_id, "Globals.Set('" + d + "', '" + field + "') RAM write failed");
                }
            }
        }
        return true;
    }

    bool Restore(const std::string& mod_id, const std::string& domain, const std::string& field,
                 orion::contract::IOrionApiV1* api = nullptr) {
        std::string d = ToLower(domain);
        std::string key = d + "." + field;
        auto mit = originals_by_mod_.find(mod_id);
        if (mit == originals_by_mod_.end()) return false;
        auto oit = mit->second.find(key);
        if (oit == mit->second.end()) return false;
        double orig = oit->second;
        current_[key] = orig;
        if (api && api->GetModuleBase() != 0) {
            WriteToRam(api, d, field, orig);
        }
        mit->second.erase(oit);
        return true;
    }

    int RestoreAllForMod(const std::string& mod_id, orion::contract::IOrionApiV1* api = nullptr) {
        auto mit = originals_by_mod_.find(mod_id);
        if (mit == originals_by_mod_.end()) return 0;
        int count = 0;
        for (const auto& [k, orig] : mit->second) {
            current_[k] = orig;
            auto dot = k.find('.');
            if (api && api->GetModuleBase() != 0 && dot != std::string::npos) {
                WriteToRam(api, k.substr(0, dot), k.substr(dot + 1), orig);
            }
            ++count;
        }
        originals_by_mod_.erase(mit);
        active_batches_.erase(mod_id);
        return count;
    }

    void BeginBatch(const std::string& mod_id) {
        active_batches_[mod_id].clear();
    }

    int RollbackBatch(const std::string& mod_id, orion::contract::IOrionApiV1* api = nullptr) {
        auto bit = active_batches_.find(mod_id);
        if (bit == active_batches_.end()) return 0;
        int rolled = 0;
        for (const auto& [k, prev_v] : bit->second) {
            current_[k] = prev_v;
            auto dot = k.find('.');
            if (api && api->GetModuleBase() != 0 && dot != std::string::npos) {
                WriteToRam(api, k.substr(0, dot), k.substr(dot + 1), prev_v);
            }
            ++rolled;
        }
        active_batches_.erase(bit);
        return rolled;
    }

    void CommitBatch(const std::string& mod_id) {
        active_batches_.erase(mod_id);
    }

    bool ApplyPreset(const std::string& mod_id, const std::string& preset,
                     orion::contract::IOrionApiV1* api = nullptr) {
        std::string p = ToLower(preset);
        if (p == "super_jetpack") {
            Set(mod_id, "player", "JetpackMaxSpeed", 18.0, api);
            Set(mod_id, "player", "JetpackForce", 45.0, api);
            Set(mod_id, "player", "JetpackUpForce", 40.0, api);
            Set(mod_id, "player", "JetpackFillRate", 5.0, api);
            return true;
        }
        if (p == "casual_flight") {
            Set(mod_id, "spaceship", "LandingMaxSpeed", 140.0, api);
            Set(mod_id, "spaceship", "HoverTakeoffHeight", 60.0, api);
            Set(mod_id, "spaceship", "ShieldRechargeRate", 15.0, api);
            return true;
        }
        if (p == "hardcore_survival") {
            Set(mod_id, "player", "JetpackMaxSpeed", 5.0, api);
            Set(mod_id, "player", "GroundRunSpeed", 6.5, api);
            return true;
        }
        if (p == "free_build") {
            Set(mod_id, "building", "MinRadiusForBases", 50.0, api);
            Set(mod_id, "building", "MaxRadiusForPlanetBases", 2000.0, api);
            return true;
        }
        return false;
    }

    std::vector<std::string> ListPresets() const {
        return {"super_jetpack", "casual_flight", "hardcore_survival", "free_build"};
    }

private:
    static std::string ToLower(std::string s) {
        std::transform(s.begin(), s.end(), s.begin(), [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
        return s;
    }

    // Supports both inline global structs and pointer-to-struct singletons in NMS RAM.
    uint64_t ResolveSingletonBase(orion::contract::IOrionApiV1* api, const GlobalSingletonMeta& sm,
                                  const GlobalFieldMeta& fm) const {
        if (!api || api->GetModuleBase() == 0 || sm.rva == 0) return 0;
        uint64_t direct = api->GetModuleBase() + sm.rva;

        auto isPlausiblePtr = [](uint64_t p) {
            return p > 0x10000ULL && p < 0x00007FFFFFFFFFFFULL && (p & 0x3ULL) == 0;
        };

        if (fm.type == "f32") {
            float f_direct = 0.0f;
            bool ok_direct = api->SafeReadFloat(direct + fm.offset, f_direct) &&
                             std::isfinite(f_direct) && f_direct >= -100000.0f && f_direct <= 100000.0f &&
                             f_direct != 0.0f;
            if (ok_direct) return direct;

            uint64_t ptr = 0;
            if (api->SafeReadU64(direct, ptr) && isPlausiblePtr(ptr)) {
                float f_ptr = 0.0f;
                if (api->SafeReadFloat(ptr + fm.offset, f_ptr) && std::isfinite(f_ptr)) {
                    return ptr;
                }
            }
            return direct;
        }

        uint64_t ptr = 0;
        if (api->SafeReadU64(direct, ptr) && isPlausiblePtr(ptr)) {
            std::vector<uint8_t> probe;
            if (api->SafeReadBytes(ptr + fm.offset, probe, 1)) {
                return ptr;
            }
        }
        return direct;
    }

    bool ReadFromRam(orion::contract::IOrionApiV1* api, const std::string& domain,
                     const std::string& field, double& out_val) const {
        auto sit = singletons_.find(domain);
        if (sit == singletons_.end() || sit->second.rva == 0) return false;
        auto fit = sit->second.fields.find(field);
        if (fit == sit->second.fields.end()) return false;
        uint64_t base = ResolveSingletonBase(api, sit->second, fit->second);
        if (base == 0) return false;
        uint64_t addr = base + fit->second.offset;
        const std::string& t = fit->second.type;
        if (t == "f32") {
            float f = 0.0f;
            if (!api->SafeReadFloat(addr, f)) return false;
            out_val = static_cast<double>(f);
            return true;
        }
        if (t == "f64") {
            std::vector<uint8_t> b;
            if (!api->SafeReadBytes(addr, b, 8) || b.size() != 8) return false;
            double d = 0.0;
            std::memcpy(&d, b.data(), 8);
            out_val = d;
            return true;
        }
        if (t == "i32" || t == "u32") {
            int32_t v = 0;
            if (!api->SafeReadInt32(addr, v)) return false;
            out_val = (t == "u32") ? static_cast<double>(static_cast<uint32_t>(v)) : static_cast<double>(v);
            return true;
        }
        if (t == "u64" || t == "i64") {
            uint64_t v = 0;
            if (!api->SafeReadU64(addr, v)) return false;
            out_val = static_cast<double>(v);
            return true;
        }
        if (t == "bool") {
            std::vector<uint8_t> b;
            if (!api->SafeReadBytes(addr, b, 1) || b.empty()) return false;
            out_val = b[0] ? 1.0 : 0.0;
            return true;
        }
        return false;
    }

    bool WriteToRam(orion::contract::IOrionApiV1* api, const std::string& domain,
                    const std::string& field, double val) const {
        auto sit = singletons_.find(domain);
        if (sit == singletons_.end() || sit->second.rva == 0) return false;
        auto fit = sit->second.fields.find(field);
        if (fit == sit->second.fields.end() || fit->second.confidence < 95) return false;
        uint64_t base = ResolveSingletonBase(api, sit->second, fit->second);
        if (base == 0) return false;
        uint64_t addr = base + fit->second.offset;
        const std::string& t = fit->second.type;
        if (t == "f32") {
            float f = static_cast<float>(val);
            return api->SafeWriteBytes(addr, reinterpret_cast<const uint8_t*>(&f), 4);
        }
        if (t == "f64") {
            return api->SafeWriteBytes(addr, reinterpret_cast<const uint8_t*>(&val), 8);
        }
        if (t == "i32") {
            int32_t v = static_cast<int32_t>(val);
            return api->SafeWriteBytes(addr, reinterpret_cast<const uint8_t*>(&v), 4);
        }
        if (t == "u32") {
            uint32_t v = static_cast<uint32_t>(val);
            return api->SafeWriteBytes(addr, reinterpret_cast<const uint8_t*>(&v), 4);
        }
        if (t == "u64") {
            uint64_t v = static_cast<uint64_t>(val);
            return api->SafeWriteBytes(addr, reinterpret_cast<const uint8_t*>(&v), 8);
        }
        if (t == "i64") {
            int64_t v = static_cast<int64_t>(val);
            return api->SafeWriteBytes(addr, reinterpret_cast<const uint8_t*>(&v), 8);
        }
        if (t == "bool") {
            uint8_t b = (val >= 0.5) ? 1 : 0;
            return api->SafeWriteBytes(addr, &b, 1);
        }
        return false;
    }

    // Fast streaming parser for orion_globals_cache.json
    bool ParseGlobalsCacheJson(const std::string& s) {
        auto gpos = s.find("\"globals\"");
        if (gpos == std::string::npos) return false;
        size_t i = s.find('{', gpos);
        if (i == std::string::npos) return false;
        ++i;

        auto skipWs = [&](size_t& p) {
            while (p < s.size() && (s[p] == ' ' || s[p] == '\t' || s[p] == '\r' || s[p] == '\n' || s[p] == ',')) ++p;
        };
        auto readStr = [&](size_t& p, std::string& out) -> bool {
            skipWs(p);
            if (p >= s.size() || s[p] != '"') return false;
            ++p;
            size_t start = p;
            while (p < s.size() && s[p] != '"') {
                if (s[p] == '\\' && p + 1 < s.size()) p += 2;
                else ++p;
            }
            if (p >= s.size()) return false;
            out = s.substr(start, p - start);
            ++p;
            return true;
        };
        auto skipVal = [&](size_t& p) {
            skipWs(p);
            if (p >= s.size()) return;
            if (s[p] == '"') {
                std::string dummy;
                readStr(p, dummy);
            } else if (s[p] == '{' || s[p] == '[') {
                char open = s[p], close = (open == '{') ? '}' : ']';
                int depth = 0;
                bool in_str = false;
                while (p < s.size()) {
                    char c = s[p++];
                    if (c == '"' && (p < 2 || s[p - 2] != '\\')) in_str = !in_str;
                    if (!in_str) {
                        if (c == open) ++depth;
                        else if (c == close && --depth == 0) break;
                    }
                }
            } else {
                while (p < s.size() && s[p] != ',' && s[p] != '}' && s[p] != ']') ++p;
            }
        };
        auto readInt = [&](size_t& p) -> int64_t {
            skipWs(p);
            size_t start = p;
            while (p < s.size() && (std::isdigit(static_cast<unsigned char>(s[p])) || s[p] == '-')) ++p;
            if (p == start) return 0;
            try { return std::stoll(s.substr(start, p - start)); } catch (...) { return 0; }
        };
        auto parseHex = [](const std::string& hx) -> uint64_t {
            try { return std::stoull(hx, nullptr, 0); } catch (...) { return 0; }
        };

        while (i < s.size()) {
            skipWs(i);
            if (i >= s.size() || s[i] == '}') break;
            std::string alias;
            if (!readStr(i, alias)) break;
            skipWs(i);
            if (i < s.size() && s[i] == ':') ++i;
            skipWs(i);
            if (i >= s.size() || s[i] != '{') { skipVal(i); continue; }
            ++i;

            GlobalSingletonMeta sm;
            sm.alias = ToLower(alias);
            while (i < s.size()) {
                skipWs(i);
                if (i >= s.size() || s[i] == '}') { ++i; break; }
                std::string k;
                if (!readStr(i, k)) break;
                skipWs(i);
                if (i < s.size() && s[i] == ':') ++i;
                skipWs(i);
                if (k == "class_name") {
                    readStr(i, sm.class_name);
                } else if (k == "rva") {
                    std::string v;
                    if (readStr(i, v)) sm.rva = parseHex(v);
                } else if (k == "confidence") {
                    sm.confidence = static_cast<int>(readInt(i));
                } else if (k == "fields" && i < s.size() && s[i] == '{') {
                    ++i;
                    while (i < s.size()) {
                        skipWs(i);
                        if (i >= s.size() || s[i] == '}') { ++i; break; }
                        std::string fname;
                        if (!readStr(i, fname)) break;
                        skipWs(i);
                        if (i < s.size() && s[i] == ':') ++i;
                        skipWs(i);
                        if (i >= s.size() || s[i] != '{') { skipVal(i); continue; }
                        ++i;
                        GlobalFieldMeta fm;
                        while (i < s.size()) {
                            skipWs(i);
                            if (i >= s.size() || s[i] == '}') { ++i; break; }
                            std::string fk;
                            if (!readStr(i, fk)) break;
                            skipWs(i);
                            if (i < s.size() && s[i] == ':') ++i;
                            skipWs(i);
                            if (fk == "offset") {
                                std::string ov;
                                if (readStr(i, ov)) fm.offset = parseHex(ov);
                            } else if (fk == "type") {
                                readStr(i, fm.type);
                            } else if (fk == "confidence") {
                                fm.confidence = static_cast<int>(readInt(i));
                            } else {
                                skipVal(i);
                            }
                        }
                        sm.fields[fname] = std::move(fm);
                    }
                } else {
                    skipVal(i);
                }
            }
            if (!sm.alias.empty()) {
                singletons_[sm.alias] = std::move(sm);
            }
        }
        return !singletons_.empty();
    }

    bool cache_loaded_ = false;
    std::unordered_map<std::string, GlobalSingletonMeta> singletons_;
    std::unordered_map<std::string, double> defaults_;
    std::unordered_map<std::string, double> current_;
    std::unordered_map<std::string, std::unordered_map<std::string, double>> originals_by_mod_;
    std::unordered_map<std::string, std::unordered_map<std::string, double>> active_batches_;
};

} // namespace orion::luau
