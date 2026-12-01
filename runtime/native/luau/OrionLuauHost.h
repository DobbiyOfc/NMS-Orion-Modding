#pragma once
#include <atomic>
#include <cstdint>
#include <deque>
#include <filesystem>
#include <memory>
#include <mutex>
#include <string>
#include <thread>
#include <unordered_map>
#include <unordered_set>
#include <vector>

#include "lua.h"
#include "lualib.h"
#include "native/api_contract/OrionApiV1.h"
#include "native/extensions/NativeExtensionHost.h"
#include "native/luau/OrionLuauActors.h"
#include "native/luau/OrionLuauGlobals.h"
#include "native/luau/OrionLuauHotReload.h"
#include "native/luau/OrionLuauPackage.h"
#include "native/luau/OrionLuauRtti.h"
#include "native/luau/OrionLuauScheduler.h"
#include "native/microkernel/Microkernel.h"

namespace orion::luau {

struct ModEventBinding {
    uint64_t id = 0;
    std::string event_name;
    int fn_ref = LUA_NOREF;
    int predicate_ref = LUA_NOREF;
    bool once = false;
};

struct EventHistoryRecord {
    uint64_t sequence = 0;
    uint64_t timestamp_ms = 0;
    std::string name;
    std::string source;
    std::string payload_json;
};

struct ReloadHistoryEntry {
    std::string target;
    bool success = false;
    int reload_count = 0;
    std::string error;
};

struct CompatibilityReport {
    bool compatible = true;
    std::string status = "UNVERIFIED";
    std::string live_timestamp;
    std::string cache_timestamp;
    std::string live_text_hash;
    std::string cache_text_hash;
    bool autopilot_dispatched = false;
};

struct ModHotkeyBinding {
    int32_t vk = 0;
    int fn_ref = LUA_NOREF;
};

struct ModButtonBinding {
    std::string layer;
    std::string btn_id;
    int fn_ref = LUA_NOREF;
};

struct ModInterceptBinding {
    uint64_t id = 0;
    std::string target_key;
    std::string class_name;
    int slot = -1;
    int32_t priority = 0;
    int before_ref = LUA_NOREF;
    int after_ref = LUA_NOREF;
};

struct CapabilityApprovalRecord {
    std::string mod_id;
    std::string package_sha256;
    std::string api_version;
    std::unordered_set<std::string> approved_capabilities;
    std::string approved_at_utc;
};

struct LuauModInstance {
    std::string mod_id;
    LoadedPackage package;
    lua_State* L = nullptr;
    size_t allocated_bytes = 0;
    size_t max_memory_bytes = 32 * 1024 * 1024;
    double deadline_sec = 0.0;
    bool codegen_initialized = false;
    bool allow_unsafe_memory = false;
    bool allow_unsafe_hooks = false;
    bool allow_extensions = false;

    int mod_table_ref = LUA_NOREF;
    std::unordered_map<std::string, int> require_cache;
    std::vector<ModEventBinding> event_bindings;
    std::vector<ModHotkeyBinding> hotkey_bindings;
    std::vector<ModButtonBinding> button_bindings;
    std::vector<ModInterceptBinding> intercept_bindings;

    // Back-pointers for C closures
    class OrionLuauHost* host = nullptr;
};

class OrionLuauHost {
public:
    explicit OrionLuauHost(orion::contract::IOrionApiV1* api, std::filesystem::path storage_root = {});
    ~OrionLuauHost();

    // Policy: unsafe permissions and native extensions are blocked by default unless approved
    // for the exact {mod_id, package_sha256, api_version, capability} tuple.
    bool ApproveCapabilities(
        const std::string& mod_id,
        const std::string& package_sha256,
        const std::string& api_version,
        const std::unordered_set<std::string>& capabilities);
    bool ApproveModPackage(
        const std::filesystem::path& mod_path,
        const std::unordered_set<std::string>& capabilities,
        std::string& out_error);
    void RevokeModApproval(const std::string& mod_id);
    bool IsCapabilityApproved(const ModManifest& manifest, const std::string& capability) const;
    bool ReloadApprovals();
    std::filesystem::path ApprovalsFilePath() const;

    bool LoadClosedMod(const std::filesystem::path& orionmod_path, std::string& out_error);
    bool LoadDevMod(const std::filesystem::path& mod_dir, std::string& out_error);
    int DiscoverMods(const std::filesystem::path& mods_dir);
    bool ReloadMod(const std::string& mod_id, std::string& out_error);
    void UnloadMod(const std::string& mod_id);
    void UnloadAll();

    // Executes one frame: drains events/UI/hotkeys, steps budgeted scheduler, polls hot-reload.
    void StepOnce(double dt, uint64_t frame_tick);

    // Background runtime thread (used in-game inside OrionCore.dll).
    bool StartBackgroundLoop(const std::filesystem::path& mods_dir);
    void StopBackgroundLoop();

    // Accessors
    orion::contract::IOrionApiV1* Api() const { return api_; }
    OrionLuauScheduler& Scheduler() { return scheduler_; }
    OrionLuauActors& Actors() { return actors_; }
    OrionLuauGlobals& Globals() { return globals_; }
    OrionLuauRtti& Rtti() { return rtti_; }
    const std::filesystem::path& StorageRoot() const { return storage_root_; }
    size_t LoadedModCount() const { return mods_.size(); }
    std::vector<std::string> LoadedModIds() const;
    const ModBudgetStats* GetModStats(const std::string& mod_id) const { return scheduler_.GetStats(mod_id); }
    const std::deque<EventHistoryRecord>& EventHistory() const { return event_history_; }

    // Diagnostics, Live Inspector & Auto-Compat
    CompatibilityReport CheckCompatibility() const;
    CompatibilityReport CheckAndAdapt(bool trigger_autopilot = true);
    std::string DumpSelftestSnapshot(const std::filesystem::path& out_path = {});
    std::string ExecuteInspectorCommand(const std::string& cmd_line);
    void SetInspectorOverlayVisible(bool visible);
    bool IsInspectorOverlayVisible() const { return inspector_overlay_visible_; }
    void SetTelemetryDir(const std::filesystem::path& dir) { telemetry_dir_ = dir; }
    const std::filesystem::path& TelemetryDir() const { return telemetry_dir_; }

    // Internal helpers invoked by Luau bindings
    void RegisterEventBinding(LuauModInstance* mod, const std::string& ev, int fn_ref, bool once, uint64_t& out_id, int predicate_ref = LUA_NOREF);
    bool UnregisterEventBinding(LuauModInstance* mod, uint64_t id);
    void EmitCustomEvent(const std::string& ev, const std::string& payload_json, const std::string& source = "custom");
    void RegisterHotkeyBinding(LuauModInstance* mod, int32_t vk, int fn_ref);
    void RegisterButtonBinding(LuauModInstance* mod, const std::string& layer, const std::string& btn_id, int fn_ref);
    uint64_t RegisterIntercept(LuauModInstance* mod, const std::string& target_key, const std::string& class_name, int slot, int32_t priority, int before_ref, int after_ref);
    bool UnregisterIntercept(LuauModInstance* mod, uint64_t id);
    void DispatchInterceptChain(const std::string& target_key, const std::string& payload_json);
    int RequireModule(LuauModInstance* mod, lua_State* L, const std::string& name);

    // Cross-mod sandboxed services (orion.services)
    void RegisterService(const std::string& name, LuauModInstance* owner, int fn_ref);
    bool HasService(const std::string& name) const;
    bool CallService(const std::string& name, const std::string& req_json, std::string& out_resp_json, std::string& out_err);

private:
    bool BootPackage(LoadedPackage pkg, std::string& out_error);
    bool SaveApprovalsLocked() const;
    void PushOrionV1Api(LuauModInstance* mod, lua_State* L);
    bool CallModLifecycle(LuauModInstance* mod, const char* fn_name, double budget_ms);
    void DispatchUIAndEvents();
    void PollDerivedLifecycleEvents();
    void PollLiveInspector(uint64_t frame_tick);
    void DestroyModInstance(std::unique_ptr<LuauModInstance>& inst);

    orion::contract::IOrionApiV1* api_ = nullptr;
    std::filesystem::path storage_root_;
    std::filesystem::path telemetry_dir_;
    OrionLuauScheduler scheduler_;
    OrionLuauActors actors_;
    OrionLuauGlobals globals_;
    OrionLuauRtti rtti_;
    OrionLuauHotReload hot_reload_;
    orion::extensions::NativeExtensionHost ext_host_;

    // Event System 2.0 derived lifecycle state
    std::deque<EventHistoryRecord> event_history_;
    uint64_t event_seq_ = 0;
    bool has_prev_units_ = false;  int32_t prev_units_ = 0;
    bool has_prev_nanites_ = false; int32_t prev_nanites_ = 0;
    bool has_prev_loc_ = false;    int32_t prev_loc_ = -1;
    bool has_prev_planet_ = false; int32_t prev_planet_ = -1;
    bool has_prev_galaxy_ = false; int32_t prev_galaxy_ = -1;
    bool has_prev_storm_ = false;  bool prev_storm_ = false;
    bool has_prev_world_loaded_ = false; bool prev_world_loaded_ = false;
    bool has_prev_menu_open_ = false;    bool prev_menu_open_ = false;
    bool session_ready_emitted_ = false;
    bool has_prev_portal_ = false;
    std::string prev_portal_addr_;
    bool in_warp_ = false;
    orion::microkernel::HookChainRegistry hook_chains_;
    std::string last_ui_cat_ = "NONE";
    std::string last_ui_page_;

    // Live Mod Inspector & Compatibility state
    bool inspector_overlay_visible_ = false;
    std::uintmax_t inspector_cmd_offset_ = 0;
    double last_inspector_snap_sec_ = 0.0;
    std::vector<ReloadHistoryEntry> reload_history_;
    std::unordered_map<std::string, int> reload_counts_;
    bool autopilot_dispatched_ = false;

    struct ServiceEntry {
        std::string owner_mod_id;
        int fn_ref = LUA_NOREF;
    };
    std::unordered_map<std::string, ServiceEntry> services_;

    std::unordered_map<std::string, std::unique_ptr<LuauModInstance>> mods_;
    std::vector<CapabilityApprovalRecord> capability_approvals_;

    uint64_t next_event_id_ = 0;
    double last_hot_reload_poll_ = 0.0;
    std::filesystem::file_time_type last_shader_manifest_time_{};
    bool has_shader_manifest_time_ = false;

    std::atomic<bool> running_{false};
    std::thread bg_thread_;
    mutable std::recursive_mutex mtx_;
};

} // namespace orion::luau
