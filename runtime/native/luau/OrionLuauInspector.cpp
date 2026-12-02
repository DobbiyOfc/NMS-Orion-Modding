#include "native/luau/OrionLuauHost.h"
#include "native/luau/OrionLuauJson.h"
#include "native/luau/OrionStrictJson.h"
#include "Luau/Compiler.h"

#include <algorithm>
#include <cctype>
#include <cstdio>
#include <fstream>
#include <sstream>

namespace orion::luau {

CompatibilityReport OrionLuauHost::CheckCompatibility() const {
    CompatibilityReport rep;
    auto info = api_->GetRuntimeInfo();
    if (!info.valid) {
        rep.compatible = false;
        rep.status = "UNVERIFIED";
        return rep;
    }
    char ts_buf[32]{}, hash_buf[32]{};
    std::snprintf(ts_buf, sizeof(ts_buf), "0x%08X", info.pe_timestamp);
    std::snprintf(hash_buf, sizeof(hash_buf), "0x%016llX", static_cast<unsigned long long>(info.text_hash));
    rep.live_timestamp = ts_buf;
    rep.live_text_hash = hash_buf;

    std::vector<std::filesystem::path> candidates = {
        storage_root_ / "orion_reflect_cache.json",
        storage_root_.parent_path() / "orion_reflect_cache.json",
        storage_root_.parent_path().parent_path() / "GAMEDATA" / "MODS" / "orion_reflect_cache.json",
        storage_root_.parent_path().parent_path() / "toolchain" / "reflect" / "cache" / "orion_reflect_cache.json",
        std::filesystem::current_path() / "orion_reflect_cache.json",
        std::filesystem::current_path() / "toolchain" / "reflect" / "cache" / "orion_reflect_cache.json",
    };
    std::string content;
    for (const auto& p : candidates) {
        std::error_code ec;
        if (std::filesystem::exists(p, ec)) {
            std::ifstream f(p, std::ios::binary);
            std::ostringstream ss;
            ss << f.rdbuf();
            content = ss.str();
            break;
        }
    }
    if (content.empty()) {
        rep.compatible = true;
        rep.status = "CACHE_MISSING";
        return rep;
    }
    nlohmann::json cache_j;
    std::string cache_err;
    if (!StrictParseJson(content, cache_j, cache_err, 32) || !cache_j.is_object()) {
        rep.compatible = false;
        rep.status = "CACHE_INVALID";
        return rep;
    }
    if (cache_j.contains("timestamp_hex") && cache_j["timestamp_hex"].is_string()) {
        rep.cache_timestamp = cache_j["timestamp_hex"].get<std::string>();
    }
    if (cache_j.contains("text_hash") && cache_j["text_hash"].is_string()) {
        rep.cache_text_hash = cache_j["text_hash"].get<std::string>();
    }
    auto toUp = [](std::string s) {
        std::transform(s.begin(), s.end(), s.begin(), [](unsigned char c) { return static_cast<char>(std::toupper(c)); });
        return s;
    };
    bool ok = (toUp(rep.live_timestamp) == toUp(rep.cache_timestamp)) &&
              (toUp(rep.live_text_hash) == toUp(rep.cache_text_hash));
    rep.compatible = ok;
    rep.status = ok ? "VERIFIED" : "VERSION_MISMATCH";
    return rep;
}

CompatibilityReport OrionLuauHost::CheckAndAdapt(bool trigger_autopilot) {
    auto rep = CheckCompatibility();
    if ((rep.status == "VERSION_MISMATCH" || rep.status == "CACHE_MISSING") && trigger_autopilot && !autopilot_dispatched_) {
        autopilot_dispatched_ = true;
        auto repo_root = storage_root_.parent_path().parent_path();
        auto py_exe = repo_root / ".venv" / "Scripts" / "python.exe";
        std::error_code ec;
        if (std::filesystem::exists(py_exe, ec)) {
            std::string cmd = "\"" + py_exe.string() + "\" -m toolchain.reflect.autopilot";
            STARTUPINFOA si{};
            si.cb = sizeof(si);
            PROCESS_INFORMATION pi{};
            if (CreateProcessA(nullptr, cmd.data(), nullptr, nullptr, FALSE, CREATE_NO_WINDOW,
                               nullptr, repo_root.string().c_str(), &si, &pi)) {
                CloseHandle(pi.hThread);
                CloseHandle(pi.hProcess);
                rep.autopilot_dispatched = true;
                api_->Log("INFO", "OrionBridge", "Dispatched Orion Update Autopilot in background for next launch.");
            }
        }
    }
    return rep;
}

std::string OrionLuauHost::DumpSelftestSnapshot(const std::filesystem::path& out_path) {
    auto p = api_->GetPlayerSnapshot();
    auto t = api_->GetTelemetry();
    auto u = api_->GetUniverseSnapshot();
    auto b = api_->GetBiomeSnapshot();
    auto eq = api_->GetEventQueueStats();
    auto ov = api_->GetVulkanOverlayStats();
    auto compat = CheckCompatibility();

    std::ostringstream oss;
    oss << "{\"orion_version\":\"5.0.0-luau\""
        << ",\"compatibility\":{\"compatible\":" << (compat.compatible ? "true" : "false")
        << ",\"status\":\"" << EscapeJsonStr(compat.status) << "\"}"
        << ",\"player\":{\"valid\":" << (p.valid ? "true" : "false")
        << ",\"health\":" << p.health << ",\"shield\":" << p.shield
        << ",\"units\":" << p.units << ",\"nanites\":" << p.nanites << ",\"quicksilver\":" << p.quicksilver << "}"
        << ",\"environment\":{\"valid\":" << (t.valid ? "true" : "false")
        << ",\"temp_c\":" << t.temperature << ",\"is_storm\":" << (t.is_storm ? "true" : "false")
        << ",\"biome\":\"" << EscapeJsonStr(b.biome_name) << "\"}"
        << ",\"universe\":{\"valid\":" << (u.valid ? "true" : "false")
        << ",\"galaxy\":" << u.galaxy << ",\"galaxy_name\":\"" << EscapeJsonStr(u.galaxy_name)
        << "\",\"portal_address\":\"" << EscapeJsonStr(u.portal_address) << "\"}"
        << ",\"events\":{\"queued\":" << eq.queued << ",\"total_pushed\":" << eq.total_pushed
        << ",\"dropped\":" << eq.dropped << ",\"history_count\":" << event_history_.size() << "}"
        << ",\"overlay\":{\"hook_installed\":" << (ov.hook_installed ? "true" : "false")
        << ",\"fps\":" << ov.fps << ",\"active_commands\":" << ov.active_commands << "}"
        << ",\"loaded_mods\":" << mods_.size()
        << "}";
    std::string json = oss.str();

    std::filesystem::path target = out_path.empty() ? (telemetry_dir_ / "orion_selftest.json") : out_path;
    std::error_code ec;
    std::filesystem::create_directories(target.parent_path(), ec);
    std::ofstream f(target, std::ios::binary);
    if (f.is_open()) f << json;
    return json;
}

void OrionLuauHost::SetInspectorOverlayVisible(bool visible) {
    inspector_overlay_visible_ = visible;
    if (api_) api_->OverlaySetVisible(visible);
}

std::string OrionLuauHost::ExecuteInspectorCommand(const std::string& cmd_line) {
    std::istringstream iss(cmd_line);
    std::string verb;
    iss >> verb;
    std::transform(verb.begin(), verb.end(), verb.begin(), [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
    if (verb.empty()) return "{\"ok\":false,\"error\":\"Empty command\"}";

    if (verb == "mods") {
        std::ostringstream oss;
        oss << "{\"ok\":true,\"command\":\"mods\",\"count\":" << mods_.size() << ",\"mods\":[";
        bool first = true;
        for (const auto& [id, _] : mods_) {
            if (!first) oss << ',';
            first = false;
            oss << "\"" << EscapeJsonStr(id) << "\"";
        }
        oss << "]}";
        return oss.str();
    }
    if (verb == "reload") {
        std::string target;
        iss >> target;
        if (target.empty()) return "{\"ok\":false,\"error\":\"Missing mod id\"}";
        auto it = mods_.find(target);
        if (it == mods_.end()) return "{\"ok\":false,\"error\":\"Mod not loaded\"}";
        auto path = it->second->package.source_path;
        bool closed = it->second->package.manifest.is_closed_package;
        std::string err;
        LoadedPackage pkg;
        bool ok = closed ? LoadClosedOrionMod(path, pkg, err) : LoadDevModFolder(path, pkg, err);
        if (ok) ok = BootPackage(std::move(pkg), err);
        if (ok) CallModLifecycle(mods_[target].get(), "onReload", 25.0);
        int cnt = ++reload_counts_[target];
        reload_history_.push_back(ReloadHistoryEntry{target, ok, cnt, err});
        return "{\"ok\":" + std::string(ok ? "true" : "false") + ",\"command\":\"reload\",\"target\":\"" +
               EscapeJsonStr(target) + "\",\"reload_count\":" + std::to_string(cnt) +
               ",\"error\":\"" + EscapeJsonStr(err) + "\"}";
    }
    if (verb == "events") {
        int lim = 20;
        iss >> lim;
        if (lim <= 0) lim = 20;
        size_t start = (event_history_.size() > static_cast<size_t>(lim)) ? (event_history_.size() - static_cast<size_t>(lim)) : 0;
        std::ostringstream oss;
        oss << "{\"ok\":true,\"command\":\"events\",\"events\":[";
        for (size_t i = start; i < event_history_.size(); ++i) {
            if (i > start) oss << ',';
            oss << "{\"seq\":" << event_history_[i].sequence << ",\"name\":\"" << EscapeJsonStr(event_history_[i].name)
                << "\",\"source\":\"" << EscapeJsonStr(event_history_[i].source) << "\"}";
        }
        oss << "]}";
        return oss.str();
    }
    if (verb == "health" || verb == "selftest") {
        return DumpSelftestSnapshot();
    }
    if (verb == "globals") {
        std::string q;
        std::getline(iss, q);
        if (!q.empty() && q[0] == ' ') q.erase(0, 1);
        auto hits = globals_.Search(q, 25);
        std::ostringstream oss;
        oss << "{\"ok\":true,\"command\":\"globals\",\"query\":\"" << EscapeJsonStr(q) << "\",\"matches\":[";
        for (size_t i = 0; i < hits.size(); ++i) {
            if (i > 0) oss << ',';
            oss << "\"" << EscapeJsonStr(hits[i]) << "\"";
        }
        oss << "]}";
        return oss.str();
    }
    if (verb == "overlay") {
        std::string arg;
        iss >> arg;
        std::transform(arg.begin(), arg.end(), arg.begin(), [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
        bool on = (arg == "on" || arg == "1" || arg == "true" || arg == "show");
        SetInspectorOverlayVisible(on);
        return "{\"ok\":true,\"command\":\"overlay\",\"visible\":" + std::string(on ? "true" : "false") + "}";
    }
    if (verb == "eval") {
        std::string code;
        std::getline(iss, code);
        if (!code.empty() && code[0] == ' ') code.erase(0, 1);
        if (code.empty()) {
            return "{\"ok\":false,\"command\":\"eval\",\"error\":\"Empty Luau expression\"}";
        }
        if (mods_.empty()) {
            return "{\"ok\":false,\"command\":\"eval\",\"error\":\"No active Luau mod VM loaded\"}";
        }
        LuauModInstance* mod = mods_.begin()->second.get();
        if (code[0] == '@') {
            auto sp = code.find(' ');
            if (sp != std::string::npos && sp > 1) {
                std::string target_id = code.substr(1, sp - 1);
                auto mit = mods_.find(target_id);
                if (mit == mods_.end()) {
                    return "{\"ok\":false,\"command\":\"eval\",\"error\":\"Mod not loaded: " + EscapeJsonStr(target_id) + "\"}";
                }
                mod = mit->second.get();
                code = code.substr(sp + 1);
            }
        }
        if (!mod || !mod->L) {
            return "{\"ok\":false,\"command\":\"eval\",\"error\":\"Mod VM unavailable\"}";
        }
        lua_State* L = mod->L;
        Luau::CompileOptions opts{};
        opts.optimizationLevel = 1;
        opts.debugLevel = 1;
        std::string bc = Luau::compile(code, opts);
        if (!bc.empty() && bc[0] == 0) {
            return "{\"ok\":false,\"command\":\"eval\",\"error\":\"" + EscapeJsonStr(bc.substr(1)) + "\"}";
        }
        int top_before = lua_gettop(L);
        if (luau_load(L, "@orion/repl", bc.data(), bc.size(), 0) != 0) {
            const char* err = lua_tostring(L, -1);
            std::string msg = err ? err : "load error";
            lua_settop(L, top_before);
            return "{\"ok\":false,\"command\":\"eval\",\"error\":\"" + EscapeJsonStr(msg) + "\"}";
        }
        mod->deadline_sec = NowSeconds() + 0.050;
        int rc = lua_pcall(L, 0, LUA_MULTRET, 0);
        mod->deadline_sec = 0.0;
        if (rc != LUA_OK) {
            const char* err = lua_tostring(L, -1);
            std::string msg = err ? err : "runtime error";
            lua_settop(L, top_before);
            return "{\"ok\":false,\"command\":\"eval\",\"error\":\"" + EscapeJsonStr(msg) + "\"}";
        }
        int nres = lua_gettop(L) - top_before;
        std::ostringstream out;
        for (int i = 1; i <= nres; ++i) {
            if (i > 1) out << ", ";
            size_t len = 0;
            const char* s = luaL_tolstring(L, top_before + i, &len);
            out << (s ? std::string(s, len) : "nil");
            lua_pop(L, 1);
        }
        lua_settop(L, top_before);
        return "{\"ok\":true,\"command\":\"eval\",\"mod_id\":\"" + EscapeJsonStr(mod->mod_id) +
               "\",\"result\":\"" + EscapeJsonStr(out.str()) + "\"}";
    }
    if (verb == "status") {
        auto ov = api_->GetVulkanOverlayStats();
        double total_frame_ms = 0.0;
        size_t total_alloc_bytes = 0;
        for (const auto& [id, m] : mods_) {
            if (const auto* st = scheduler_.GetStats(id)) {
                total_frame_ms += st->last_frame_ms;
            }
            total_alloc_bytes += m->allocated_bytes;
        }
        double allocated_mb = static_cast<double>(total_alloc_bytes) / (1024.0 * 1024.0);
        auto now_ms = std::chrono::duration_cast<std::chrono::milliseconds>(
            std::chrono::system_clock::now().time_since_epoch()).count();
        std::ostringstream oss;
        oss << "{\"ok\":true,\"command\":\"status\",\"loaded_mods\":" << mods_.size()
            << ",\"overlay_visible\":" << (inspector_overlay_visible_ ? "true" : "false")
            << ",\"fps\":" << ov.fps
            << ",\"lastFrameMs\":" << total_frame_ms
            << ",\"allocatedMb\":" << allocated_mb
            << ",\"events_buffered\":" << event_history_.size()
            << ",\"timestampMs\":" << now_ms << "}";
        return oss.str();
    }
    return "{\"ok\":false,\"error\":\"Unknown command: " + EscapeJsonStr(verb) + "\"}";
}

void OrionLuauHost::PollLiveInspector(uint64_t frame_tick) {
    if (telemetry_dir_.empty()) return;
    std::error_code ec;
    auto cmd_path = telemetry_dir_ / "inspector_cmd.jsonl";
    if (std::filesystem::exists(cmd_path, ec)) {
        auto sz = std::filesystem::file_size(cmd_path, ec);
        if (!ec && sz != inspector_cmd_offset_) {
            if (sz < inspector_cmd_offset_) inspector_cmd_offset_ = 0;
            std::ifstream f(cmd_path, std::ios::binary);
            if (f.is_open()) {
                f.seekg(static_cast<std::streamoff>(inspector_cmd_offset_));
                std::string line;
                std::vector<std::string> replies;
                while (std::getline(f, line)) {
                    if (!line.empty() && line.back() == '\r') line.pop_back();
                    if (line.empty()) continue;
                    std::string cid, cmd_str = line;
                    nlohmann::json cmd_j;
                    std::string cmd_err;
                    if (!line.empty() && line.front() == '{') {
                        if (StrictParseJson(line, cmd_j, cmd_err, 16) && cmd_j.is_object()) {
                            if (cmd_j.contains("cmd") && cmd_j["cmd"].is_string()) {
                                cmd_str = cmd_j["cmd"].get<std::string>();
                            }
                            if (cmd_j.contains("id") && cmd_j["id"].is_string()) {
                                cid = cmd_j["id"].get<std::string>();
                            }
                        } else {
                            replies.push_back("{\"ok\":false,\"error\":\"Malformed JSON inspector command\"}");
                            continue;
                        }
                    }
                    std::string res = ExecuteInspectorCommand(cmd_str);
                    if (!cid.empty() && !res.empty() && res.back() == '}') {
                        res.pop_back();
                        res += ",\"id\":\"" + EscapeJsonStr(cid) + "\"}";
                    }
                    replies.push_back(res);
                }
                inspector_cmd_offset_ = sz;
                if (!replies.empty()) {
                    std::filesystem::create_directories(telemetry_dir_, ec);
                    std::ofstream out(telemetry_dir_ / "inspector_out.jsonl", std::ios::app | std::ios::binary);
                    for (const auto& r : replies) out << r << "\n";
                }
            }
        }
    }

    if (inspector_overlay_visible_ && api_) {
        api_->OverlayBeginFrame();
        api_->OverlayDrawRect(16.0f, 16.0f, 340.0f, 128.0f, 0xCC0A121EU);
        api_->OverlayDrawText(28.0f, 26.0f, 0xFF38D8FFU, "ORION LUAU INSPECTOR | Tick " + std::to_string(frame_tick));
        api_->OverlayDrawText(28.0f, 50.0f, 0xFFE6F4FFU, "Mods loaded: " + std::to_string(mods_.size()));
        api_->OverlayDrawText(28.0f, 74.0f, 0xFF4ADE80U, "Events buffered: " + std::to_string(event_history_.size()));
        api_->OverlayDrawText(28.0f, 98.0f, 0xFFFACC15U, "Hot-reloads: " + std::to_string(reload_history_.size()));
        api_->OverlayEndFrame();
    }

    double now = NowSeconds();
    if ((now - last_inspector_snap_sec_) >= 1.0) {
        last_inspector_snap_sec_ = now;
        std::filesystem::create_directories(telemetry_dir_, ec);
        auto snap_path = telemetry_dir_ / "live_inspector.json";
        std::ofstream sf(snap_path, std::ios::binary);
        if (sf.is_open()) {
            sf << ExecuteInspectorCommand("status");
        }
    }
}

} // namespace orion::luau
