#pragma once
#include <filesystem>
#include <functional>
#include <string>
#include <unordered_map>

namespace orion::luau {

// Lightweight Dev-mode hot-reload watcher for loose .luau mod directories.
class OrionLuauHotReload {
public:
    void WatchMod(const std::string& mod_id, const std::filesystem::path& mod_dir) {
        WatchEntry ent;
        ent.mod_dir = mod_dir;
        ent.timestamps = ScanDir(mod_dir);
        watched_[mod_id] = std::move(ent);
    }

    void UnwatchMod(const std::string& mod_id) {
        watched_.erase(mod_id);
    }

    // Polls watched dev folders; invokes callback(mod_id, mod_dir) whenever any .luau or orion_mod.json changed.
    void Poll(const std::function<void(const std::string&, const std::filesystem::path&)>& on_changed) {
        for (auto& [mod_id, ent] : watched_) {
            auto current = ScanDir(ent.mod_dir);
            if (current != ent.timestamps) {
                ent.timestamps = std::move(current);
                on_changed(mod_id, ent.mod_dir);
            }
        }
    }

private:
    struct WatchEntry {
        std::filesystem::path mod_dir;
        std::unordered_map<std::string, std::filesystem::file_time_type> timestamps;
    };

    static std::unordered_map<std::string, std::filesystem::file_time_type> ScanDir(const std::filesystem::path& dir) {
        std::unordered_map<std::string, std::filesystem::file_time_type> out;
        std::error_code ec;
        if (!std::filesystem::exists(dir, ec)) return out;
        for (const auto& entry : std::filesystem::recursive_directory_iterator(dir, ec)) {
            if (!entry.is_regular_file(ec)) continue;
            auto ext = entry.path().extension().string();
            auto fname = entry.path().filename().string();
            if (ext == ".luau" || fname == "orion_mod.json") {
                out[entry.path().generic_string()] = entry.last_write_time(ec);
            }
        }
        return out;
    }

    std::unordered_map<std::string, WatchEntry> watched_;
};

} // namespace orion::luau
