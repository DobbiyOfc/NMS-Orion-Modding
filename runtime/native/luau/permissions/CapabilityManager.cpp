#include "native/luau/OrionLuauHost.h"
#include "native/luau/OrionLuauJson.h"
#include "native/luau/OrionStrictJson.h"
#include "native/luau/host/OrionLuauInternal.h"

#include <algorithm>
#include <cctype>
#include <chrono>
#include <ctime>
#include <fstream>
#include <sstream>

namespace orion::luau {
using namespace internal;

namespace {

bool IsValidSha256Hex64(const std::string& sha, std::string& out_lower) {
    if (sha.size() != 64) return false;
    out_lower.resize(64);
    for (size_t i = 0; i < 64; ++i) {
        unsigned char c = static_cast<unsigned char>(sha[i]);
        if (!std::isxdigit(c)) return false;
        out_lower[i] = static_cast<char>(std::tolower(c));
    }
    return true;
}

std::string CurrentUtcIso8601() {
    auto now = std::chrono::system_clock::now();
    std::time_t t = std::chrono::system_clock::to_time_t(now);
    std::tm tm_utc{};
    gmtime_s(&tm_utc, &t);
    char buf[32]{};
    if (std::strftime(buf, sizeof(buf), "%Y-%m-%dT%H:%M:%SZ", &tm_utc) == 0) {
        return "1970-01-01T00:00:00Z";
    }
    return std::string(buf);
}

} // namespace

std::filesystem::path OrionLuauHost::ApprovalsFilePath() const {
    wchar_t buf[32768]{};
    DWORD n = GetEnvironmentVariableW(L"ORION_APPROVALS_PATH", buf, static_cast<DWORD>(std::size(buf)));
    if (n > 0 && n < std::size(buf)) {
        return std::filesystem::path(std::wstring(buf, n));
    }
    return storage_root_ / "mod_approvals.json";
}

bool OrionLuauHost::ReloadApprovals() {
    std::lock_guard<std::recursive_mutex> lk(mtx_);
    capability_approvals_.clear();
    const auto path = ApprovalsFilePath();
    std::error_code ec;
    if (!std::filesystem::exists(path, ec)) {
        return true;
    }
    std::ifstream f(path, std::ios::binary);
    if (!f.is_open()) {
        return false;
    }
    std::ostringstream ss;
    ss << f.rdbuf();
    nlohmann::json j;
    std::string err;
    if (!StrictParseJson(ss.str(), j, err, 16) || !j.is_object()) {
        if (api_) api_->Log("WARN", "CapabilityManager", "Ignoring invalid mod_approvals.json: " + err);
        return false;
    }
    if (!j.contains("schema_version") || !j["schema_version"].is_string() ||
        j["schema_version"].get<std::string>() != "1.0.0") {
        if (api_) api_->Log("WARN", "CapabilityManager", "Unsupported mod_approvals.json schema_version");
        return false;
    }
    if (!j.contains("approvals") || !j["approvals"].is_array()) {
        if (api_) api_->Log("WARN", "CapabilityManager", "mod_approvals.json missing 'approvals' array");
        return false;
    }
    for (const auto& item : j["approvals"]) {
        if (!item.is_object()) continue;
        if (!item.contains("mod_id") || !item["mod_id"].is_string() ||
            !item.contains("package_sha256") || !item["package_sha256"].is_string() ||
            !item.contains("api_version") || !item["api_version"].is_string() ||
            !item.contains("approved_capabilities") || !item["approved_capabilities"].is_array()) {
            continue;
        }
        std::string sha_lower;
        if (!IsValidSha256Hex64(item["package_sha256"].get<std::string>(), sha_lower)) {
            continue;
        }
        CapabilityApprovalRecord rec;
        rec.mod_id = item["mod_id"].get<std::string>();
        rec.package_sha256 = std::move(sha_lower);
        rec.api_version = item["api_version"].get<std::string>();
        if (rec.mod_id.empty() || rec.api_version.empty()) continue;
        bool valid_caps = true;
        for (const auto& cap : item["approved_capabilities"]) {
            if (!cap.is_string()) {
                valid_caps = false;
                break;
            }
            rec.approved_capabilities.insert(cap.get<std::string>());
        }
        if (!valid_caps) continue;
        if (item.contains("approved_at_utc") && item["approved_at_utc"].is_string()) {
            rec.approved_at_utc = item["approved_at_utc"].get<std::string>();
        }
        capability_approvals_.push_back(std::move(rec));
    }
    return true;
}

bool OrionLuauHost::SaveApprovalsLocked() const {
    const auto path = ApprovalsFilePath();
    std::error_code ec;
    if (!path.parent_path().empty()) {
        std::filesystem::create_directories(path.parent_path(), ec);
    }

    nlohmann::json root;
    root["schema_version"] = "1.0.0";
    nlohmann::json arr = nlohmann::json::array();
    for (const auto& rec : capability_approvals_) {
        std::vector<std::string> caps(rec.approved_capabilities.begin(), rec.approved_capabilities.end());
        std::sort(caps.begin(), caps.end());
        nlohmann::json entry;
        entry["mod_id"] = rec.mod_id;
        entry["package_sha256"] = rec.package_sha256;
        entry["api_version"] = rec.api_version;
        entry["approved_capabilities"] = caps;
        entry["approved_at_utc"] = rec.approved_at_utc;
        arr.push_back(std::move(entry));
    }
    root["approvals"] = std::move(arr);

    std::ofstream f(path, std::ios::binary | std::ios::trunc);
    if (!f.is_open()) return false;
    f << root.dump(2) << "\n";
    return f.good();
}

bool OrionLuauHost::ApproveCapabilities(
    const std::string& mod_id,
    const std::string& package_sha256,
    const std::string& api_version,
    const std::unordered_set<std::string>& capabilities)
{
    std::string sha_lower;
    if (mod_id.empty() || api_version.empty() || !IsValidSha256Hex64(package_sha256, sha_lower)) {
        return false;
    }

    std::lock_guard<std::recursive_mutex> lk(mtx_);
    for (auto& rec : capability_approvals_) {
        if (rec.mod_id == mod_id && rec.package_sha256 == sha_lower && rec.api_version == api_version) {
            rec.approved_capabilities = capabilities;
            rec.approved_at_utc = CurrentUtcIso8601();
            return SaveApprovalsLocked();
        }
    }

    CapabilityApprovalRecord rec;
    rec.mod_id = mod_id;
    rec.package_sha256 = std::move(sha_lower);
    rec.api_version = api_version;
    rec.approved_capabilities = capabilities;
    rec.approved_at_utc = CurrentUtcIso8601();
    capability_approvals_.push_back(std::move(rec));
    return SaveApprovalsLocked();
}

bool OrionLuauHost::ApproveModPackage(
    const std::filesystem::path& mod_path,
    const std::unordered_set<std::string>& capabilities,
    std::string& out_error)
{
    LoadedPackage pkg;
    std::error_code ec;
    bool ok = std::filesystem::is_regular_file(mod_path, ec)
        ? LoadClosedOrionMod(mod_path, pkg, out_error)
        : LoadDevModFolder(mod_path, pkg, out_error);
    if (!ok) return false;
    if (!ApproveCapabilities(pkg.manifest.id, pkg.manifest.package_sha256, pkg.manifest.api_version, capabilities)) {
        out_error = "Failed persisting capability approval for mod: " + pkg.manifest.id;
        return false;
    }
    return true;
}

void OrionLuauHost::RevokeModApproval(const std::string& mod_id) {
    std::lock_guard<std::recursive_mutex> lk(mtx_);
    auto it = std::remove_if(capability_approvals_.begin(), capability_approvals_.end(),
                             [&](const CapabilityApprovalRecord& rec) { return rec.mod_id == mod_id; });
    if (it != capability_approvals_.end()) {
        capability_approvals_.erase(it, capability_approvals_.end());
        SaveApprovalsLocked();
    }
}

bool OrionLuauHost::IsCapabilityApproved(const ModManifest& manifest, const std::string& capability) const {
    std::string sha_lower;
    if (manifest.id.empty() || manifest.api_version.empty() || capability.empty() ||
        !IsValidSha256Hex64(manifest.package_sha256, sha_lower)) {
        return false;
    }

    std::lock_guard<std::recursive_mutex> lk(mtx_);
    for (const auto& rec : capability_approvals_) {
        if (rec.mod_id == manifest.id &&
            rec.package_sha256 == sha_lower &&
            rec.api_version == manifest.api_version) {
            return rec.approved_capabilities.count(capability) > 0;
        }
    }
    return false;
}

} // namespace orion::luau
