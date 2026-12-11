#pragma once
#include "OrionApiV1.h"
#include "OrionExpandedRuntime.h"
#include <deque>
#include <mutex>
#include <unordered_map>
#include <unordered_set>

namespace orion::contract {

// In-memory headless implementation of IOrionApiV1 for automated unit tests & `orion test`.
class MockOrionApiV1 final : public IOrionApiV1 {
public:
    MockOrionApiV1() {
        caps_.SyncFromNativeMask(0xFFFFFFFFU);
    }

    CapabilityRegistry& Capabilities() override { return caps_; }

    bool RegisterLayer(const std::string& name, const std::string& mbin_path, bool capture_mouse) override {
        layers_[name] = {mbin_path, capture_mouse, false};
        return true;
    }
    void SetLayerVisible(const std::string& name, bool visible) override {
        layers_[name].visible = visible;
    }
    void SetLayerText(const std::string& layer, const std::string& elem_id, const std::string& text) override {
        layer_texts_[layer + "::" + elem_id] = text;
    }
    void SetElementVisible(const std::string&, const std::string&, bool) override {}
    void SetElementPosPct(const std::string&, const std::string&, float, float) override {}
    void SetElementWidthPct(const std::string&, const std::string&, float) override {}
    void AnimateElementPos(const std::string&, const std::string&, float, float, float, float, float) override {}
    void RegisterButton(const std::string& layer, const std::string& btn_id, float, float, float, float) override {
        buttons_[layer + "::" + btn_id] = 0;
    }
    int32_t ConsumeButtonClicks(const std::string& layer, const std::string& btn_id) override {
        auto key = layer + "::" + btn_id;
        int32_t c = buttons_[key];
        buttons_[key] = 0;
        return c;
    }
    void AttachLayerToFrontendPage(const std::string&, const std::string&) override {}
    void SetActiveButtonPrefix(const std::string&, const std::string&) override {}

    void OverlaySetVisible(bool v) override { overlay_visible_ = v; }
    void OverlayBeginFrame() override { overlay_cmds_ = 0; }
    bool OverlayDrawRect(float, float, float, float, uint32_t) override { ++overlay_cmds_; return true; }
    bool OverlayDrawText(float, float, uint32_t, const std::string&) override { ++overlay_cmds_; return true; }
    uint32_t OverlayEndFrame() override { return overlay_cmds_; }

    void SetCursorCapture(const std::string& owner_id, bool captured) override {
        if (captured) cursor_owners_.insert(owner_id);
        else cursor_owners_.erase(owner_id);
    }
    bool IsCursorCaptured() override { return !cursor_owners_.empty(); }
    CursorStateV1 GetCursorState() override {
        CursorStateV1 s;
        s.valid = true;
        s.captured = !cursor_owners_.empty();
        s.x = mock_cursor_x_;
        s.y = mock_cursor_y_;
        return s;
    }
    void SetCursorPosition(float x_pct, float y_pct) override {
        mock_cursor_x_ = x_pct;
        mock_cursor_y_ = y_pct;
    }
    void SetCursorUseOS(bool use_os) override { mock_cursor_os_ = use_os; }

    void RegisterHotkey(int32_t vk_code) override { hotkeys_[vk_code] = 0; }
    int32_t ConsumeHotkey(int32_t vk_code) override {
        int32_t c = hotkeys_[vk_code];
        hotkeys_[vk_code] = 0;
        return c;
    }

    int32_t PlaySound2D(const std::string&, float, bool) override { return ++next_sound_id_; }
    int32_t PlaySoundFromMemory(const uint8_t*, uint32_t, float, bool) override { return ++next_sound_id_; }
    int32_t PlaySound3D(const std::string&, float, float, float, float, bool) override { return ++next_sound_id_; }
    void StopSound(int32_t) override {}
    bool SetSoundVolume(int32_t, float) override { return true; }
    bool SetSoundPaused(int32_t, bool) override { return true; }
    bool IsSoundPlaying(int32_t) override { return false; }
    int32_t GetSoundPositionMs(int32_t) override { return 0; }
    bool SeekSoundMs(int32_t, int32_t) override { return true; }
    bool SetSoundPosition3D(int32_t, float, float, float) override { return true; }
    bool SetAudioListener3D(float, float, float, float, float, float) override { return true; }
    uint32_t PlayNativeSFX(const std::string&, uint64_t) override { return 1; }
    bool MuteVanillaMusic(bool mute) override { vanilla_music_muted_ = mute; return true; }
    bool SetAudioMuffle(float amount) override { audio_muffle_ = amount; return true; }
    AudioSettingsV1 GetAudioSettings() override { return AudioSettingsV1{true, 1.0f, 1.0f, 1.0f}; }
    float GetMusicVolume() override { return 1.0f; }
    int32_t PlaySoundEx(const std::string&, float, bool, bool, bool) override { return ++next_sound_id_; }
    int32_t PlaySoundFromMemoryEx(const uint8_t*, uint32_t, float, bool, bool) override { return ++next_sound_id_; }
    int32_t GetSoundDurationMs(int32_t) override { return 120000; }
    bool FadeSound(int32_t, float, int32_t) override { return true; }
    AudioAnalysisV1 AnalyzeAudioFile(const std::string&) override { return AudioAnalysisV1{true, 120000, 0.12f, 0.65f, 0.32f}; }
    AudioAnalysisV1 AnalyzeAudioMemory(const uint8_t*, uint32_t) override { return AudioAnalysisV1{true, 120000, 0.12f, 0.65f, 0.32f}; }
    bool WwiseGetRTPC(const std::string&, float& out_value) override { out_value = 0.5f; return true; }
    bool WwiseGetState(const std::string&, uint32_t& out_state_id) override { out_state_id = 1; return true; }

    PlayerSnapshotV1 GetPlayerSnapshot() override { return player_; }
    TelemetrySnapshotV1 GetTelemetry() override { return telemetry_; }
    UniverseSnapshotV1 GetUniverseSnapshot() override { return universe_; }
    BiomeSnapshotV1 GetBiomeSnapshot() override { return biome_; }
    CombatSnapshotV1 GetCombatSnapshot() override { return combat_; }
    DiagnosticsSnapshotV1 GetDiagnostics() override { return DiagnosticsSnapshotV1{true, 60, true, 1920, 1080}; }
    int32_t GetFrontendState() override { return frontend_state_; }
    std::string GetActiveFrontendPage() override { return active_page_; }
    bool AwardUnits(int32_t amount) override {
        if (!caps_.Has("game.awardUnits")) return false;
        player_.units += amount;
        return true;
    }
    bool AwardNanites(int32_t amount) override {
        if (!caps_.Has("game.awardNanites")) return false;
        player_.nanites += amount;
        return true;
    }
    bool SetPlayerHealth(int32_t value) override { player_.health = value; return true; }
    bool SetPlayerShield(int32_t value) override { player_.shield = value; return true; }
    bool SetPlayerQuicksilver(int32_t value) override { player_.quicksilver = value; return true; }

    void RegisterWorldInteractToken(const std::string& tag, const std::string& token) override {
        interact_tokens_[tag] = token;
    }
    std::string ConsumeWorldInteract() override {
        if (interact_queue_.empty()) return "";
        auto s = interact_queue_.front();
        interact_queue_.pop_front();
        return s;
    }

    bool PopEngineEvent(EngineEventV1& out_ev) override {
        if (events_.empty()) return false;
        out_ev = events_.front();
        events_.pop_front();
        return true;
    }
    EventQueueStatsV1 GetEventQueueStats() override {
        return EventQueueStatsV1{static_cast<uint32_t>(events_.size()), ev_seq_, 0};
    }
    VulkanOverlayStatsV1 GetVulkanOverlayStats() override {
        return VulkanOverlayStatsV1{1, overlay_visible_ ? 1 : 0, tick_, overlay_cmds_, 60.0f};
    }

    int32_t InstallVulkanShaderHook() override { return 1; }
    bool UninstallVulkanShaderHook() override { return true; }
    bool RegisterShaderOverride(uint64_t h, const uint8_t*, uint32_t len) override { shader_overrides_[h] = len; return true; }
    int32_t HotSwapShader(uint64_t h, const uint8_t*, uint32_t len) override { shader_overrides_[h] = len; return 1; }
    bool RemoveShaderOverride(uint64_t h) override { return shader_overrides_.erase(h) > 0; }
    void ClearShaderOverrides() override { shader_overrides_.clear(); }

    RuntimeInfoV1 GetRuntimeInfo() override {
        RuntimeInfoV1 r;
        r.contract_version = "1.0.0";
        r.valid = true;
        return r;
    }
    int32_t GetDomainHealth(const std::string&) override { return 1; }
    uint64_t GetNativeTickCount() override { return ++tick_; }
    void Log(const std::string& level, const std::string& mod_id, const std::string& message) override {
        logs_.push_back("[" + level + "][" + mod_id + "] " + message);
    }

    uint64_t GetModuleBase() override { return 0x140000000ULL; }
    uint64_t FindAOB(const std::string&) override { return 0x140012340ULL; }
    bool ResolvePointerChain(uint64_t base_addr, const std::vector<int64_t>& offsets, uint64_t& out_addr) override {
        uint64_t cur = base_addr;
        for (int64_t off : offsets) cur = static_cast<uint64_t>(static_cast<int64_t>(cur) + off);
        out_addr = cur;
        return true;
    }
    bool SafeReadU64(uint64_t addr, uint64_t& out_val) override {
        auto it = mock_mem_.find(addr);
        if (it != mock_mem_.end() && it->second.size() >= 8) {
            std::memcpy(&out_val, it->second.data(), 8);
            return true;
        }
        out_val = 0xDEADBEEF;
        return true;
    }
    bool SafeReadInt32(uint64_t addr, int32_t& out_val) override {
        auto it = mock_mem_.find(addr);
        if (it != mock_mem_.end() && it->second.size() >= 4) {
            std::memcpy(&out_val, it->second.data(), 4);
            return true;
        }
        out_val = 42;
        return true;
    }
    bool SafeReadFloat(uint64_t addr, float& out_val) override {
        auto it = mock_mem_.find(addr);
        if (it != mock_mem_.end() && it->second.size() >= 4) {
            std::memcpy(&out_val, it->second.data(), 4);
            return true;
        }
        out_val = 3.14f;
        return true;
    }
    bool SafeReadBytes(uint64_t addr, std::vector<uint8_t>& out_buf, int32_t len) override {
        auto it = mock_mem_.find(addr);
        if (it != mock_mem_.end() && len > 0 && static_cast<int32_t>(it->second.size()) >= len) {
            out_buf.assign(it->second.begin(), it->second.begin() + len);
            return true;
        }
        out_buf.assign(len > 0 ? len : 0, 0x90);
        return true;
    }
    bool SafeWriteBytes(uint64_t addr, const uint8_t* data, int32_t len) override {
        if (data && len > 0) {
            mock_mem_[addr].assign(data, data + len);
        }
        return true;
    }
    int32_t InvokeNative(uint64_t func_addr,
                         const std::vector<uint64_t>& int_args,
                         const std::vector<double>&,
                         bool,
                         uint64_t& out_ret) override {
        if (!func_addr) return -3;
        out_ret = int_args.empty() ? func_addr : int_args[0] + 1;
        ++native_invocations_;
        return 0;
    }
    int32_t InstallDynamicHook(const std::string&, uint64_t, int32_t,
                               int32_t = 0, int64_t = 0, double = 0.0) override { return 0; }
    bool RemoveDynamicHook(int32_t) override { return true; }
    bool SetDynamicHookVTableGuard(int32_t slot_idx, uint64_t expected_vtable_rva) override {
        vtable_guards_[slot_idx] = expected_vtable_rva;
        return slot_idx >= 0;
    }
    int32_t AppendDynamicArray(uint64_t array_header_addr, const uint8_t*, int32_t elem_stride) override {
        if (!array_header_addr || elem_stride <= 0) return -1;
        return ++dyn_array_appends_;
    }
    int32_t RestoreDynamicArrays() override {
        int32_t c = dyn_array_appends_;
        dyn_array_appends_ = 0;
        return c;
    }

    // --- Phase 1-4 Expanded Mock Implementations ---
    bool SetShaderUniform(const std::string& name, float x, float y, float z, float w) override {
        return orion::expanded::ExpandedRuntime::Instance().SetShaderUniform(name, x, y, z, w);
    }
    bool GetShaderUniform(const std::string& name, float& x, float& y, float& z, float& w) override {
        std::array<float, 4> v{};
        if (!orion::expanded::ExpandedRuntime::Instance().GetShaderUniform(name, v)) return false;
        x = v[0]; y = v[1]; z = v[2]; w = v[3];
        return true;
    }
    void ClearShaderUniforms() override { orion::expanded::ExpandedRuntime::Instance().ClearShaderUniforms(); }

    bool IsKeyDown(int32_t vk_code) override { return mock_keys_down_.count(vk_code) > 0; }
    void ConsumeMouseDelta(float& dx, float& dy) override { orion::expanded::ExpandedRuntime::Instance().ConsumeMouseDelta(dx, dy); }
    float ConsumeScrollDelta() override { return orion::expanded::ExpandedRuntime::Instance().ConsumeScrollDelta(); }
    GamepadStateV1 GetGamepadState(int32_t) override { return mock_gamepad_; }
    void SetInputActionBlocked(const std::string& action, bool blocked) override {
        orion::expanded::ExpandedRuntime::Instance().SetActionBlocked(action, blocked);
    }

    CameraSnapshotV1 GetCameraSnapshot() override { return orion::expanded::ExpandedRuntime::Instance().GetCamera(); }
    ScreenProjectionV1 WorldToScreen(float wx, float wy, float wz) override {
        return orion::expanded::ExpandedRuntime::Instance().WorldToScreen(wx, wy, wz, 1920, 1080);
    }
    TransformSnapshotV1 GetPlayerTransform() override { return orion::expanded::ExpandedRuntime::Instance().GetPlayerTransform(); }
    bool TeleportPlayer(float x, float y, float z) override { return orion::expanded::ExpandedRuntime::Instance().TeleportPlayer(x, y, z); }
    bool ApplyPlayerImpulse(float vx, float vy, float vz) override { return orion::expanded::ExpandedRuntime::Instance().ApplyPlayerImpulse(vx, vy, vz); }

    void ShowNotification(const std::string& title, const std::string& body, float duration_sec, const std::string& style) override {
        orion::expanded::ExpandedRuntime::Instance().ShowNotification(title, body, duration_sec, style);
    }
    bool AddWaypoint(const std::string& id, const std::string& label, float x, float y, float z, uint32_t rgba) override {
        return orion::expanded::ExpandedRuntime::Instance().AddWaypoint(id, label, x, y, z, rgba);
    }
    bool RemoveWaypoint(const std::string& id) override { return orion::expanded::ExpandedRuntime::Instance().RemoveWaypoint(id); }
    void ClearWaypoints() override { orion::expanded::ExpandedRuntime::Instance().ClearWaypoints(); }

    std::vector<InventorySlotV1> GetInventorySlots(const std::string& container) override {
        return orion::expanded::ExpandedRuntime::Instance().GetInventorySlots(container);
    }
    bool AddInventoryItem(const std::string& container, const std::string& item_id, int32_t amount) override {
        return orion::expanded::ExpandedRuntime::Instance().AddInventoryItem(container, item_id, amount);
    }
    bool RemoveInventoryItem(const std::string& container, const std::string& item_id, int32_t amount) override {
        return orion::expanded::ExpandedRuntime::Instance().RemoveInventoryItem(container, item_id, amount);
    }
    bool HasInventoryItem(const std::string& container, const std::string& item_id, int32_t min_amount) override {
        return orion::expanded::ExpandedRuntime::Instance().HasInventoryItem(container, item_id, min_amount);
    }
    bool UnlockRecipe(const std::string& recipe_id) override { return orion::expanded::ExpandedRuntime::Instance().UnlockRecipe(recipe_id); }
    bool HasRecipe(const std::string& recipe_id) override { return orion::expanded::ExpandedRuntime::Instance().HasRecipe(recipe_id); }
    bool RepairTechnology(const std::string& container, int32_t slot_index) override {
        return orion::expanded::ExpandedRuntime::Instance().RepairTechnology(container, slot_index);
    }

    ShipSnapshotV1 GetShipSnapshot() override { return orion::expanded::ExpandedRuntime::Instance().GetShip(); }
    bool SetShipFuel(const std::string& kind, float pct) override { return orion::expanded::ExpandedRuntime::Instance().SetShipFuel(kind, pct); }
    bool SummonShip() override { return orion::expanded::ExpandedRuntime::Instance().SummonShip(); }
    MultiToolSnapshotV1 GetMultiToolSnapshot() override { return orion::expanded::ExpandedRuntime::Instance().GetMultiTool(); }
    bool SetMultiToolAmmo(int32_t ammo) override { return orion::expanded::ExpandedRuntime::Instance().SetMultiToolAmmo(ammo); }
    SaveMetadataV1 GetSaveMetadata() override { return orion::expanded::ExpandedRuntime::Instance().GetSaveMetadata(); }
    MissionSnapshotV1 GetActiveMission() override { return orion::expanded::ExpandedRuntime::Instance().GetActiveMission(); }

    std::vector<WorldEntityV1> ListWorldEntities(const std::string& kind_filter, float max_range) override {
        return orion::expanded::ExpandedRuntime::Instance().ListWorldEntities(kind_filter, max_range);
    }
    bool DamageWorldEntity(int32_t entity_id, float amount) override {
        return orion::expanded::ExpandedRuntime::Instance().DamageWorldEntity(entity_id, amount);
    }
    int32_t SpawnWorldScene(const std::string& mbin_path, float x, float y, float z, float yaw, float pitch, float roll) override {
        return orion::expanded::ExpandedRuntime::Instance().SpawnWorldScene(mbin_path, x, y, z, yaw, pitch, roll);
    }
    bool DespawnWorldScene(int32_t spawn_id) override { return orion::expanded::ExpandedRuntime::Instance().DespawnWorldScene(spawn_id); }
    RaycastHitV1 Raycast(float ox, float oy, float oz, float dx, float dy, float dz, float max_dist) override {
        return orion::expanded::ExpandedRuntime::Instance().Raycast(ox, oy, oz, dx, dy, dz, max_dist);
    }
    bool SetTimeOfDay(float hour_0_24) override { return orion::expanded::ExpandedRuntime::Instance().SetTimeOfDay(hour_0_24); }
    float GetTimeOfDay() override { return orion::expanded::ExpandedRuntime::Instance().GetTimeOfDay(); }
    bool FreezeTimeOfDay(bool freeze) override { return orion::expanded::ExpandedRuntime::Instance().FreezeTimeOfDay(freeze); }
    bool SetStormState(bool active, float intensity) override { return orion::expanded::ExpandedRuntime::Instance().SetStormState(active, intensity); }
    bool SetLocalGravity(float scale) override { return orion::expanded::ExpandedRuntime::Instance().SetLocalGravity(scale); }
    bool SetFogDensity(float density) override { return orion::expanded::ExpandedRuntime::Instance().SetFogDensity(density); }

    std::vector<BaseInfoV1> ListBases() override { return orion::expanded::ExpandedRuntime::Instance().ListBases(); }
    BasePowerStatsV1 GetBasePowerStats(const std::string& base_id) override {
        return orion::expanded::ExpandedRuntime::Instance().GetBasePowerStats(base_id);
    }
    int32_t PlaceBasePart(const std::string& base_id, const std::string& part_id, float x, float y, float z, float yaw) override {
        return orion::expanded::ExpandedRuntime::Instance().PlaceBasePart(base_id, part_id, x, y, z, yaw);
    }
    bool RemoveBasePart(const std::string& base_id, int32_t part_uid) override {
        return orion::expanded::ExpandedRuntime::Instance().RemoveBasePart(base_id, part_uid);
    }
    RenderTargetInfoV1 GetRenderTargetInfo() override {
        RenderTargetInfoV1 info{};
        info.uniform_count = orion::expanded::ExpandedRuntime::Instance().GetUniformCount();
        info.active_pipelines = static_cast<int32_t>(shader_overrides_.size());
        return info;
    }

    std::unordered_set<int32_t> mock_keys_down_;
    GamepadStateV1 mock_gamepad_{};

    // Test helpers
    void SimulateHotkey(int32_t vk) { hotkeys_[vk] += 1; }
    void SimulateButtonClick(const std::string& layer, const std::string& btn) { buttons_[layer + "::" + btn] += 1; }
    void PushEvent(const std::string& type, const std::string& payload_json) {
        events_.push_back(EngineEventV1{++ev_seq_, tick_ * 16, type, payload_json});
    }
    void PushWorldInteract(const std::string& tag) { interact_queue_.push_back(tag); }

    struct LayerState { std::string mbin; bool capture_mouse = false; bool visible = false; };
    std::unordered_map<std::string, LayerState> layers_;
    std::unordered_map<std::string, std::string> layer_texts_;
    std::unordered_map<std::string, int32_t> buttons_;
    std::unordered_map<uint64_t, uint32_t> shader_overrides_;
    std::unordered_map<int32_t, int32_t> hotkeys_;
    std::unordered_map<std::string, std::string> interact_tokens_;
    std::deque<std::string> interact_queue_;
    std::deque<EngineEventV1> events_;
    std::vector<std::string> logs_;
    PlayerSnapshotV1 player_{true, 100, 100, 100, 100, 5000, 250, 0};
    TelemetrySnapshotV1 telemetry_{true, 3, 0, 22.0f, 22.0f, 0.0f, 0.0f, false, "Planet Surface"};
    UniverseSnapshotV1 universe_{true, 0, "Euclid", 10, 20, 30, 42, 0, "0:42", "002A1401E00A"};
    BiomeSnapshotV1 biome_{true, 0, "Lush", 0, false};
    CombatSnapshotV1 combat_{false, false, 0, 0};
    bool vanilla_music_muted_ = false;
    float audio_muffle_ = 0.0f;
    int32_t frontend_state_ = 1;
    std::string active_page_ = "HUD";
    bool overlay_visible_ = false;
    uint32_t overlay_cmds_ = 0;
    std::unordered_set<std::string> cursor_owners_;
    float mock_cursor_x_ = 50.0f;
    float mock_cursor_y_ = 50.0f;
    bool mock_cursor_os_ = false;
    int32_t next_sound_id_ = 0;
    uint64_t tick_ = 0;
    uint64_t ev_seq_ = 0;
    int32_t native_invocations_ = 0;
    int32_t dyn_array_appends_ = 0;
    std::unordered_map<int32_t, uint64_t> vtable_guards_;
    std::unordered_map<uint64_t, std::vector<uint8_t>> mock_mem_;

private:
    CapabilityRegistry caps_;
};

} // namespace orion::contract
