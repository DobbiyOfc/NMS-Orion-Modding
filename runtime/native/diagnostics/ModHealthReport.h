#pragma once
// ============================================================================
// ModHealthReport.h — Executable Fingerprinting, Per-Mod Quarantine & Health JSON
// Bridges OrionCore.dll (runtime diagnostics) with Orion Studio / toolchain
// by emitting <storage_dir>/mod_health_report.json and quarantined_mods.json.
// ============================================================================
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <mutex>
#include <sstream>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

#include "native/diagnostics/RuntimeHealth.h"

namespace orion::diagnostics {

enum class ModHealthStatus {
    HEALTHY = 0,
    DEGRADED = 1,
    QUARANTINED = 2,
};

inline const char* ModHealthStatusToString(ModHealthStatus s) noexcept {
    switch (s) {
        case ModHealthStatus::HEALTHY:     return "healthy";
        case ModHealthStatus::DEGRADED:    return "degraded";
        case ModHealthStatus::QUARANTINED: return "quarantined";
    }
    return "unknown";
}

struct ModHealthEntry {
    std::string mod_id;
    ModHealthStatus status = ModHealthStatus::HEALTHY;
    std::string reason_code = "NONE";
    std::string detail;
    std::string symbol_or_file;
    uint32_t failure_count = 0;
};

class ModHealthRegistry {
public:
    static ModHealthRegistry& Instance() {
        static ModHealthRegistry inst;
        return inst;
    }

    static std::string EscapeJson(const std::string& s) {
        std::string out;
        out.reserve(s.size() + 8);
        for (unsigned char c : s) {
            switch (c) {
                case '"':  out += "\\\""; break;
                case '\\': out += "\\\\"; break;
                case '\b': out += "\\b"; break;
                case '\f': out += "\\f"; break;
                case '\n': out += "\\n"; break;
                case '\r': out += "\\r"; break;
                case '\t': out += "\\t"; break;
                default:
                    if (c < 0x20) {
                        char buf[8];
                        std::snprintf(buf, sizeof(buf), "\\u%04x", static_cast<unsigned int>(c));
                        out += buf;
                    } else {
                        out += static_cast<char>(c);
                    }
                    break;
            }
        }
        return out;
    }

    void Reset() {
        std::lock_guard<std::mutex> lk(mu_);
        storage_dir_.clear();
        nms_version_.clear();
        fp_ = ExecutableFingerprint{};
        nms_updated_ = false;
        entries_.clear();
        quarantined_.clear();
    }

    bool BeginSession(const std::string& storage_dir,
                      const ExecutableFingerprint& fp,
                      const std::string& nms_version) {
        std::lock_guard<std::mutex> lk(mu_);
        storage_dir_ = storage_dir;
        fp_ = fp;
        nms_version_ = nms_version;
        entries_.clear();
        quarantined_.clear();
        nms_updated_ = false;

        std::error_code ec;
        std::filesystem::create_directories(storage_dir_, ec);

        const auto fp_path = std::filesystem::path(storage_dir_) / "last_fingerprint.json";
        if (fp.valid && std::filesystem::exists(fp_path, ec)) {
            uint32_t prev_ts = 0;
            uint32_t prev_sz = 0;
            uint64_t prev_hash = 0;
            if (ReadFingerprintFile(fp_path, prev_ts, prev_sz, prev_hash)) {
                if (prev_ts != fp.pe_timestamp || prev_sz != fp.image_size || prev_hash != fp.text_hash) {
                    nms_updated_ = true;
                }
            }
        }

        if (fp.valid) {
            WriteFingerprintFile(fp_path, fp, nms_version);
        }

        const auto q_path = std::filesystem::path(storage_dir_) / "quarantined_mods.json";
        if (nms_updated_) {
            // Clear stale quarantine on NMS update so auto-synced offsets/mods get a clean re-test.
            std::filesystem::remove(q_path, ec);
        } else {
            LoadQuarantineFile(q_path);
        }

        FlushReportLocked();
        return nms_updated_;
    }

    bool IsNmsUpdated() const {
        std::lock_guard<std::mutex> lk(mu_);
        return nms_updated_;
    }

    bool IsQuarantined(const std::string& mod_id) const {
        std::lock_guard<std::mutex> lk(mu_);
        return quarantined_.count(mod_id) > 0;
    }

    void ClearQuarantine(const std::string& mod_id) {
        std::lock_guard<std::mutex> lk(mu_);
        quarantined_.erase(mod_id);
        auto it = entries_.find(mod_id);
        if (it != entries_.end() && it->second.status == ModHealthStatus::QUARANTINED) {
            it->second.status = ModHealthStatus::HEALTHY;
            it->second.reason_code = "NONE";
            it->second.detail.clear();
            it->second.failure_count = 0;
        }
        FlushReportLocked();
    }

    void RecordModHealthy(const std::string& mod_id) {
        if (mod_id.empty()) return;
        std::lock_guard<std::mutex> lk(mu_);
        if (quarantined_.count(mod_id) > 0) return;
        auto& e = entries_[mod_id];
        e.mod_id = mod_id;
        if (e.status != ModHealthStatus::DEGRADED) {
            e.status = ModHealthStatus::HEALTHY;
            e.reason_code = "NONE";
        }
    }

    void RecordModDegraded(const std::string& mod_id,
                           const std::string& reason_code,
                           const std::string& detail,
                           const std::string& symbol_or_file = "") {
        if (mod_id.empty()) return;
        std::lock_guard<std::mutex> lk(mu_);
        auto& e = entries_[mod_id];
        e.mod_id = mod_id;
        if (e.status != ModHealthStatus::QUARANTINED) {
            e.status = ModHealthStatus::DEGRADED;
        }
        e.reason_code = reason_code;
        e.detail = detail;
        e.symbol_or_file = symbol_or_file;
        e.failure_count++;
    }

    void QuarantineMod(const std::string& mod_id,
                       const std::string& reason_code,
                       const std::string& detail,
                       const std::string& symbol_or_file = "") {
        if (mod_id.empty()) return;
        std::lock_guard<std::mutex> lk(mu_);
        quarantined_.insert(mod_id);
        auto& e = entries_[mod_id];
        e.mod_id = mod_id;
        e.status = ModHealthStatus::QUARANTINED;
        e.reason_code = reason_code;
        e.detail = detail;
        e.symbol_or_file = symbol_or_file;
        e.failure_count++;
        FlushReportLocked();
    }

    void FlushReport() {
        std::lock_guard<std::mutex> lk(mu_);
        FlushReportLocked();
    }

    std::vector<ModHealthEntry> SnapshotEntries() const {
        std::lock_guard<std::mutex> lk(mu_);
        std::vector<ModHealthEntry> out;
        out.reserve(entries_.size());
        for (const auto& [_, e] : entries_) out.push_back(e);
        return out;
    }

private:
    static bool ExtractUintField(const std::string& text, const std::string& key, uint64_t& out) {
        const std::string pat = "\"" + key + "\":";
        auto pos = text.find(pat);
        if (pos == std::string::npos) return false;
        pos += pat.size();
        while (pos < text.size() && (text[pos] == ' ' || text[pos] == '\t')) ++pos;
        if (pos >= text.size()) return false;
        if (text[pos] == '"') {
            ++pos;
            out = std::strtoull(text.c_str() + pos, nullptr, 0);
            return true;
        }
        out = std::strtoull(text.c_str() + pos, nullptr, 10);
        return true;
    }

    static bool ReadFingerprintFile(const std::filesystem::path& p,
                                    uint32_t& out_ts,
                                    uint32_t& out_sz,
                                    uint64_t& out_hash) {
        std::ifstream f(p);
        if (!f.is_open()) return false;
        std::ostringstream ss;
        ss << f.rdbuf();
        const std::string s = ss.str();
        uint64_t ts = 0, sz = 0, h = 0;
        if (!ExtractUintField(s, "pe_timestamp", ts) ||
            !ExtractUintField(s, "image_size", sz) ||
            !ExtractUintField(s, "text_hash", h)) {
            return false;
        }
        out_ts = static_cast<uint32_t>(ts);
        out_sz = static_cast<uint32_t>(sz);
        out_hash = h;
        return true;
    }

    static void WriteFingerprintFile(const std::filesystem::path& p,
                                     const ExecutableFingerprint& fp,
                                     const std::string& nms_version) {
        std::ofstream out(p, std::ios::trunc);
        if (!out.is_open()) return;
        out << "{\n"
            << "  \"nms_version\": \"" << EscapeJson(nms_version) << "\",\n"
            << "  \"pe_timestamp\": " << fp.pe_timestamp << ",\n"
            << "  \"image_size\": " << fp.image_size << ",\n"
            << "  \"text_hash\": " << fp.text_hash << "\n"
            << "}\n";
    }

    void LoadQuarantineFile(const std::filesystem::path& p) {
        std::error_code ec;
        if (!std::filesystem::exists(p, ec)) return;
        std::ifstream f(p);
        if (!f.is_open()) return;
        std::ostringstream ss;
        ss << f.rdbuf();
        const std::string s = ss.str();
        size_t pos = 0;
        while ((pos = s.find("\"mod_id\"", pos)) != std::string::npos) {
            auto colon = s.find(':', pos);
            if (colon == std::string::npos) break;
            auto q1 = s.find('"', colon + 1);
            if (q1 == std::string::npos) break;
            auto q2 = s.find('"', q1 + 1);
            if (q2 == std::string::npos) break;
            std::string mid = s.substr(q1 + 1, q2 - q1 - 1);
            if (!mid.empty()) {
                quarantined_.insert(mid);
                auto& e = entries_[mid];
                e.mod_id = mid;
                e.status = ModHealthStatus::QUARANTINED;
                if (e.reason_code == "NONE") e.reason_code = "PREVIOUS_FAILURE";
            }
            pos = q2 + 1;
        }
    }

    void FlushReportLocked() const {
        if (storage_dir_.empty()) return;
        std::error_code ec;
        std::filesystem::create_directories(storage_dir_, ec);

        // 1. Write mod_health_report.json
        {
            const auto rep_path = std::filesystem::path(storage_dir_) / "mod_health_report.json";
            std::ofstream out(rep_path, std::ios::trunc);
            if (out.is_open()) {
                out << "{\n"
                    << "  \"nms_version\": \"" << EscapeJson(nms_version_) << "\",\n"
                    << "  \"nms_updated\": " << (nms_updated_ ? "true" : "false") << ",\n"
                    << "  \"exe_fingerprint\": {\n"
                    << "    \"valid\": " << (fp_.valid ? "true" : "false") << ",\n"
                    << "    \"pe_timestamp\": " << fp_.pe_timestamp << ",\n"
                    << "    \"image_size\": " << fp_.image_size << ",\n"
                    << "    \"text_hash\": " << fp_.text_hash << "\n"
                    << "  },\n"
                    << "  \"mods\": [\n";
                size_t idx = 0;
                for (const auto& [_, e] : entries_) {
                    out << "    {\n"
                        << "      \"mod_id\": \"" << EscapeJson(e.mod_id) << "\",\n"
                        << "      \"status\": \"" << ModHealthStatusToString(e.status) << "\",\n"
                        << "      \"reason_code\": \"" << EscapeJson(e.reason_code) << "\",\n"
                        << "      \"symbol_or_file\": \"" << EscapeJson(e.symbol_or_file) << "\",\n"
                        << "      \"detail\": \"" << EscapeJson(e.detail) << "\",\n"
                        << "      \"failure_count\": " << e.failure_count << "\n"
                        << "    }" << (++idx < entries_.size() ? "," : "") << "\n";
                }
                out << "  ]\n}\n";
            }
        }

        // 2. Write quarantined_mods.json
        {
            const auto q_path = std::filesystem::path(storage_dir_) / "quarantined_mods.json";
            std::ofstream out(q_path, std::ios::trunc);
            if (out.is_open()) {
                out << "{\n  \"quarantined\": [\n";
                size_t idx = 0;
                for (const auto& mid : quarantined_) {
                    auto it = entries_.find(mid);
                    std::string reason = (it != entries_.end()) ? it->second.reason_code : "UNKNOWN";
                    std::string detail = (it != entries_.end()) ? it->second.detail : "";
                    out << "    {\"mod_id\": \"" << EscapeJson(mid)
                        << "\", \"reason_code\": \"" << EscapeJson(reason)
                        << "\", \"detail\": \"" << EscapeJson(detail) << "\"}"
                        << (++idx < quarantined_.size() ? "," : "") << "\n";
                }
                out << "  ]\n}\n";
            }
        }
    }

    mutable std::mutex mu_;
    std::string storage_dir_;
    std::string nms_version_;
    ExecutableFingerprint fp_{};
    bool nms_updated_ = false;
    std::unordered_map<std::string, ModHealthEntry> entries_;
    std::unordered_set<std::string> quarantined_;
};

} // namespace orion::diagnostics
