#pragma once
#include <cstdint>
#include <string>
#include <vector>
#include "CapabilityRegistry.h"

namespace orion::contract {

struct PlayerSnapshotV1 {
    bool valid = false;
    int32_t health = 0;
    int32_t shield = 0;
    int32_t ship_health = 0;
    int32_t ship_shield = 0;
    int32_t units = 0;
    int32_t nanites = 0;
    int32_t quicksilver = 0;
};

struct TelemetrySnapshotV1 {
    bool valid = false;
    int32_t location_code = -1;
    int32_t planet_index = -1;
    float temperature = 20.0f;
    float base_temperature = 20.0f;
    float toxicity = 0.0f;
    float radiation = 0.0f;
    bool is_storm = false;
    std::string location_name;
};

struct UniverseSnapshotV1 {
    bool valid = false;
    int32_t galaxy = 0;
    std::string galaxy_name = "Euclid";
    int32_t voxel_x = 0;
    int32_t voxel_y = 0;
    int32_t voxel_z = 0;
    int32_t system_index = 0;
    int32_t planet_index = 0;
    std::string system_id;
    std::string portal_address;
};

struct BiomeSnapshotV1 {
    bool valid = false;
    int32_t biome_id = -1;
    std::string biome_name = "Unknown";
    int32_t sub_biome_id = -1;
    bool is_infested = false;
};

struct CombatSnapshotV1 {
    bool ground_combat = false;
    bool space_combat = false;
    int32_t wanted_level = 0;
    int32_t space_battle_state = 0;
};

struct EngineEventV1 {
    uint64_t seq = 0;
    uint64_t timestamp_ms = 0;
    std::string type;
    std::string payload_json;
};

struct RuntimeInfoV1 {
    std::string contract_version = "1.0.0";
    uint32_t api_version_raw = ORION_CONTRACT_V1_RAW;
    uint32_t pe_timestamp = 0;
    uint32_t image_size = 0;
    uint64_t text_hash = 0;
    bool valid = false;
};

struct DiagnosticsSnapshotV1 {
    bool in_world = false;
    int32_t native_renders = 0;
    bool audio_ready = false;
    int32_t width = 0;
    int32_t height = 0;
};

struct AudioSettingsV1 {
    bool valid = false;
    float music_volume = 1.0f;
    float sfx_volume = 1.0f;
    float voice_volume = 1.0f;
};

struct AudioAnalysisV1 {
    bool valid = false;
    int32_t duration_ms = 0;
    float rms = 0.0f;
    float peak = 0.0f;
    float energy = 0.0f;
};

struct EventQueueStatsV1 {
    uint32_t queued = 0;
    uint64_t total_pushed = 0;
    uint64_t dropped = 0;
};

struct VulkanOverlayStatsV1 {
    int32_t hook_installed = 0;
    int32_t visible = 0;
    uint64_t present_count = 0;
    uint32_t active_commands = 0;
    float fps = 0.0f;
};

struct CursorStateV1 {
    bool valid = false;
    bool captured = false;
    float x = 50.0f;
    float y = 50.0f;
    float px = 0.0f;
    float py = 0.0f;
    bool left_down = false;
    bool right_down = false;
    int32_t left_clicks = 0;
    int32_t right_clicks = 0;
};

// --- Phase 1-4 Expanded API Contract Structs ---
struct GamepadStateV1 {
    bool connected = false;
    uint32_t buttons = 0;
    float left_stick_x = 0.0f;
    float left_stick_y = 0.0f;
    float right_stick_x = 0.0f;
    float right_stick_y = 0.0f;
    float left_trigger = 0.0f;
    float right_trigger = 0.0f;
};

struct CameraSnapshotV1 {
    bool valid = false;
    float pos_x = 0.0f, pos_y = 1.75f, pos_z = 0.0f;
    float fwd_x = 0.0f, fwd_y = 0.0f, fwd_z = 1.0f;
    float up_x = 0.0f, up_y = 1.0f, up_z = 0.0f;
    float fov_deg = 75.0f;
    float near_z = 0.1f;
    float far_z = 10000.0f;
};

struct ScreenProjectionV1 {
    bool visible = false;
    float x_pct = 0.0f;
    float y_pct = 0.0f;
    float depth = 0.0f;
};

struct TransformSnapshotV1 {
    bool valid = false;
    float x = 0.0f, y = 0.0f, z = 0.0f;
    float fwd_x = 0.0f, fwd_y = 0.0f, fwd_z = 1.0f;
    float vx = 0.0f, vy = 0.0f, vz = 0.0f;
    float speed = 0.0f;
};

struct InventorySlotV1 {
    int32_t index = 0;
    std::string id;
    std::string kind = "substance"; // substance | product | technology
    int32_t amount = 0;
    int32_t max_amount = 9999;
    bool damaged = false;
};

struct ShipSnapshotV1 {
    bool valid = false;
    std::string name = "Radiant Pillar BC1";
    int32_t health = 100;
    int32_t shield = 100;
    float launch_fuel_pct = 100.0f;
    float pulse_fuel_pct = 100.0f;
    float hyperdrive_fuel_pct = 100.0f;
    float speed = 0.0f;
    bool is_landed = true;
    bool is_warping = false;
    int32_t active_ship_index = 0;
};

struct MultiToolSnapshotV1 {
    bool valid = false;
    std::string name = "Multi-Tool";
    std::string mode = "MiningBeam";
    int32_t ammo = 100;
    int32_t max_ammo = 100;
    float heat = 0.0f;
    bool overheated = false;
    float damage_potential = 250.0f;
    float scanner_range = 200.0f;
};

struct SaveMetadataV1 {
    bool valid = false;
    int32_t slot_index = 0;
    std::string game_mode = "Normal";
    uint64_t play_time_sec = 0;
    bool is_multiplayer = false;
    int32_t peer_count = 0;
};

struct MissionSnapshotV1 {
    bool valid = false;
    std::string mission_id;
    std::string title;
    std::string objective;
    int32_t progress = 0;
    int32_t target = 1;
};

struct WorldEntityV1 {
    int32_t id = 0;
    std::string kind;      // creature | sentinel | npc | ship | prop
    std::string archetype;
    std::string name;
    float x = 0.0f, y = 0.0f, z = 0.0f;
    float hp = 100.0f, max_hp = 100.0f;
    float distance = 0.0f;
    bool hostile = false;
};

struct RaycastHitV1 {
    bool hit = false;
    float x = 0.0f, y = 0.0f, z = 0.0f;
    float nx = 0.0f, ny = 1.0f, nz = 0.0f;
    float distance = 0.0f;
    int32_t entity_id = 0;
    std::string surface = "none";
};

struct BaseInfoV1 {
    std::string id;
    std::string name;
    float x = 0.0f, y = 0.0f, z = 0.0f;
    int32_t part_count = 0;
};

struct BasePowerStatsV1 {
    bool valid = false;
    float generated_kp = 0.0f;
    float consumed_kp = 0.0f;
    float stored_kp = 0.0f;
    float battery_capacity_kp = 0.0f;
    int32_t part_count = 0;
};

struct RenderTargetInfoV1 {
    int32_t width = 1920;
    int32_t height = 1080;
    bool hdr_enabled = true;
    bool depth_available = true;
    bool color_available = true;
    int32_t active_pipelines = 0;
    int32_t intercepted_modules = 0;
    int32_t uniform_count = 0;
};

// Version-independent API contract v1.
// Luau mods interact exclusively with this contract; NMS internal updates only touch LiveOrionApiV1.
class IOrionApiV1 {
public:
    virtual ~IOrionApiV1() = default;

    virtual CapabilityRegistry& Capabilities() = 0;

    // UI
    virtual bool RegisterLayer(const std::string& name, const std::string& mbin_path, bool capture_mouse) = 0;
    virtual void SetLayerVisible(const std::string& name, bool visible) = 0;
    virtual void SetLayerText(const std::string& layer, const std::string& elem_id, const std::string& text) = 0;
    virtual void SetElementVisible(const std::string& layer, const std::string& elem_id, bool visible) = 0;
    virtual void SetElementPosPct(const std::string& layer, const std::string& elem_id, float x, float y) = 0;
    virtual void SetElementWidthPct(const std::string& layer, const std::string& elem_id, float w) = 0;
    virtual void AnimateElementPos(const std::string& layer, const std::string& elem_id,
                                   float fx, float fy, float tx, float ty, float duration_sec) = 0;
    virtual void RegisterButton(const std::string& layer, const std::string& btn_id,
                                float x, float y, float w, float h) = 0;
    virtual int32_t ConsumeButtonClicks(const std::string& layer, const std::string& btn_id) = 0;
    virtual void AttachLayerToFrontendPage(const std::string& layer, const std::string& page_sub) = 0;
    virtual void SetActiveButtonPrefix(const std::string& layer, const std::string& prefix) = 0;

    // Overlay
    virtual void OverlaySetVisible(bool visible) = 0;
    virtual void OverlayBeginFrame() = 0;
    virtual bool OverlayDrawRect(float x, float y, float w, float h, uint32_t rgba) = 0;
    virtual bool OverlayDrawText(float x, float y, uint32_t rgba, const std::string& text) = 0;
    virtual uint32_t OverlayEndFrame() = 0;

    // Modular Cursor & Modal Input Capture
    virtual void SetCursorCapture(const std::string& owner_id, bool captured) = 0;
    virtual bool IsCursorCaptured() = 0;
    virtual CursorStateV1 GetCursorState() = 0;
    virtual void SetCursorPosition(float x_pct, float y_pct) = 0;
    virtual void SetCursorUseOS(bool use_os) = 0;

    // Input
    virtual void RegisterHotkey(int32_t vk_code) = 0;
    virtual int32_t ConsumeHotkey(int32_t vk_code) = 0;

    // Audio
    virtual int32_t PlaySound2D(const std::string& path, float volume, bool loop) = 0;
    virtual int32_t PlaySoundFromMemory(const uint8_t* data, uint32_t len, float volume, bool loop) = 0;
    virtual int32_t PlaySound3D(const std::string& path, float x, float y, float z, float volume, bool loop) = 0;
    virtual void StopSound(int32_t sound_id) = 0;
    virtual bool SetSoundVolume(int32_t sound_id, float volume) = 0;
    virtual bool SetSoundPaused(int32_t sound_id, bool paused) = 0;
    virtual bool IsSoundPlaying(int32_t sound_id) = 0;
    virtual int32_t GetSoundPositionMs(int32_t sound_id) = 0;
    virtual bool SeekSoundMs(int32_t sound_id, int32_t ms) = 0;
    virtual bool SetSoundPosition3D(int32_t sound_id, float x, float y, float z) = 0;
    virtual bool SetAudioListener3D(float x, float y, float z, float fx, float fy, float fz) = 0;
    virtual uint32_t PlayNativeSFX(const std::string& event_name, uint64_t game_obj_id) = 0;
    virtual bool MuteVanillaMusic(bool mute) = 0;
    virtual bool SetAudioMuffle(float amount) = 0;
    virtual AudioSettingsV1 GetAudioSettings() = 0;
    virtual float GetMusicVolume() = 0;
    virtual int32_t PlaySoundEx(const std::string& path, float volume, bool loop, bool stream, bool bypass_muffle) = 0;
    virtual int32_t PlaySoundFromMemoryEx(const uint8_t* data, uint32_t len, float volume, bool loop, bool bypass_muffle) = 0;
    virtual int32_t GetSoundDurationMs(int32_t sound_id) = 0;
    virtual bool FadeSound(int32_t sound_id, float target_volume, int32_t fade_ms) = 0;
    virtual AudioAnalysisV1 AnalyzeAudioFile(const std::string& path) = 0;
    virtual AudioAnalysisV1 AnalyzeAudioMemory(const uint8_t* data, uint32_t len) = 0;
    virtual bool WwiseGetRTPC(const std::string& name, float& out_value) = 0;
    virtual bool WwiseGetState(const std::string& group, uint32_t& out_state_id) = 0;

    // Game, Universe & Biome
    virtual PlayerSnapshotV1 GetPlayerSnapshot() = 0;
    virtual TelemetrySnapshotV1 GetTelemetry() = 0;
    virtual UniverseSnapshotV1 GetUniverseSnapshot() = 0;
    virtual BiomeSnapshotV1 GetBiomeSnapshot() = 0;
    virtual CombatSnapshotV1 GetCombatSnapshot() = 0;
    virtual DiagnosticsSnapshotV1 GetDiagnostics() = 0;
    virtual int32_t GetFrontendState() = 0;
    virtual std::string GetActiveFrontendPage() = 0;
    virtual bool IsNearSettlement(float radius) { (void)radius; return false; }
    virtual bool AwardUnits(int32_t amount) = 0;
    virtual bool AwardNanites(int32_t amount) = 0;
    virtual bool SetPlayerHealth(int32_t value) = 0;
    virtual bool SetPlayerShield(int32_t value) = 0;
    virtual bool SetPlayerQuicksilver(int32_t value) = 0;

    // World
    virtual void RegisterWorldInteractToken(const std::string& tag, const std::string& token) = 0;
    virtual std::string ConsumeWorldInteract() = 0;

    // Events
    virtual bool PopEngineEvent(EngineEventV1& out_ev) = 0;
    virtual EventQueueStatsV1 GetEventQueueStats() = 0;
    virtual VulkanOverlayStatsV1 GetVulkanOverlayStats() = 0;

    // Shaders
    virtual int32_t InstallVulkanShaderHook() = 0;
    virtual bool UninstallVulkanShaderHook() = 0;
    virtual bool RegisterShaderOverride(uint64_t orig_hash, const uint8_t* spv, uint32_t len) = 0;
    virtual int32_t HotSwapShader(uint64_t orig_hash, const uint8_t* spv, uint32_t len) = 0;
    virtual bool RemoveShaderOverride(uint64_t orig_hash) = 0;
    virtual void ClearShaderOverrides() = 0;

    // Runtime & Diagnostics
    virtual RuntimeInfoV1 GetRuntimeInfo() = 0;
    virtual int32_t GetDomainHealth(const std::string& domain) = 0;
    virtual uint64_t GetNativeTickCount() = 0;
    virtual void Log(const std::string& level, const std::string& mod_id, const std::string& message) = 0;

    // Unsafe (opt-in only, guarded by sandbox permissions)
    virtual uint64_t GetModuleBase() = 0;
    virtual uint64_t FindAOB(const std::string& pattern) = 0;
    virtual bool ResolvePointerChain(uint64_t base_addr, const std::vector<int64_t>& offsets, uint64_t& out_addr) = 0;
    virtual bool SafeReadU64(uint64_t addr, uint64_t& out_val) = 0;
    virtual bool SafeReadInt32(uint64_t addr, int32_t& out_val) = 0;
    virtual bool SafeReadFloat(uint64_t addr, float& out_val) = 0;
    virtual bool SafeReadBytes(uint64_t addr, std::vector<uint8_t>& out_buf, int32_t len) = 0;
    virtual bool SafeWriteBytes(uint64_t addr, const uint8_t* data, int32_t len) = 0;
    virtual int32_t InvokeNative(uint64_t func_addr,
                                 const std::vector<uint64_t>& int_args,
                                 const std::vector<double>& float_args,
                                 bool main_thread,
                                 uint64_t& out_ret) = 0;
    virtual int32_t InstallDynamicHook(const std::string& name, uint64_t rva, int32_t patch_len,
                                       int32_t rule_mode = 0, int64_t rule_int_val = 0, double rule_float_val = 0.0) = 0;
    virtual bool RemoveDynamicHook(int32_t slot_idx) = 0;
    virtual bool SetDynamicHookVTableGuard(int32_t slot_idx, uint64_t expected_vtable_rva) = 0;
    virtual int32_t AppendDynamicArray(uint64_t array_header_addr, const uint8_t* entry_bytes, int32_t elem_stride) = 0;
    virtual int32_t RestoreDynamicArrays() = 0;

    // --- Phase 1: Shader Uniforms, Extended Input, Camera/Transform, Notifications ---
    virtual bool SetShaderUniform(const std::string& name, float x, float y, float z, float w) = 0;
    virtual bool GetShaderUniform(const std::string& name, float& x, float& y, float& z, float& w) = 0;
    virtual void ClearShaderUniforms() = 0;

    virtual bool IsKeyDown(int32_t vk_code) = 0;
    virtual void ConsumeMouseDelta(float& dx, float& dy) = 0;
    virtual float ConsumeScrollDelta() = 0;
    virtual GamepadStateV1 GetGamepadState(int32_t index) = 0;
    virtual void SetInputActionBlocked(const std::string& action, bool blocked) = 0;

    virtual CameraSnapshotV1 GetCameraSnapshot() = 0;
    virtual ScreenProjectionV1 WorldToScreen(float wx, float wy, float wz) = 0;
    virtual TransformSnapshotV1 GetPlayerTransform() = 0;
    virtual bool TeleportPlayer(float x, float y, float z) = 0;
    virtual bool ApplyPlayerImpulse(float vx, float vy, float vz) = 0;

    virtual void ShowNotification(const std::string& title, const std::string& body, float duration_sec, const std::string& style) = 0;
    virtual bool AddWaypoint(const std::string& id, const std::string& label, float x, float y, float z, uint32_t rgba) = 0;
    virtual bool RemoveWaypoint(const std::string& id) = 0;
    virtual void ClearWaypoints() = 0;

    // --- Phase 2: Inventory, Ship, MultiTool, Save, Missions ---
    virtual std::vector<InventorySlotV1> GetInventorySlots(const std::string& container) = 0;
    virtual bool AddInventoryItem(const std::string& container, const std::string& item_id, int32_t amount) = 0;
    virtual bool RemoveInventoryItem(const std::string& container, const std::string& item_id, int32_t amount) = 0;
    virtual bool HasInventoryItem(const std::string& container, const std::string& item_id, int32_t min_amount) = 0;
    virtual bool UnlockRecipe(const std::string& recipe_id) = 0;
    virtual bool HasRecipe(const std::string& recipe_id) = 0;
    virtual bool RepairTechnology(const std::string& container, int32_t slot_index) = 0;

    virtual ShipSnapshotV1 GetShipSnapshot() = 0;
    virtual bool SetShipFuel(const std::string& kind, float pct) = 0;
    virtual bool SummonShip() = 0;

    virtual MultiToolSnapshotV1 GetMultiToolSnapshot() = 0;
    virtual bool SetMultiToolAmmo(int32_t ammo) = 0;

    virtual SaveMetadataV1 GetSaveMetadata() = 0;
    virtual MissionSnapshotV1 GetActiveMission() = 0;

    // --- Phase 3: World Entities, Physics Raycast, Scene Spawn, Weather R/W ---
    virtual std::vector<WorldEntityV1> ListWorldEntities(const std::string& kind_filter, float max_range) = 0;
    virtual bool DamageWorldEntity(int32_t entity_id, float amount) = 0;
    virtual int32_t SpawnWorldScene(const std::string& mbin_path, float x, float y, float z, float yaw, float pitch, float roll) = 0;
    virtual bool DespawnWorldScene(int32_t spawn_id) = 0;
    virtual RaycastHitV1 Raycast(float ox, float oy, float oz, float dx, float dy, float dz, float max_dist) = 0;

    virtual bool SetTimeOfDay(float hour_0_24) = 0;
    virtual float GetTimeOfDay() = 0;
    virtual bool FreezeTimeOfDay(bool freeze) = 0;
    virtual bool SetStormState(bool active, float intensity) = 0;
    virtual bool SetLocalGravity(float scale) = 0;
    virtual bool SetFogDensity(float density) = 0;

    // --- Phase 4: Base Building & Render Targets ---
    virtual std::vector<BaseInfoV1> ListBases() = 0;
    virtual BasePowerStatsV1 GetBasePowerStats(const std::string& base_id) = 0;
    virtual int32_t PlaceBasePart(const std::string& base_id, const std::string& part_id, float x, float y, float z, float yaw) = 0;
    virtual bool RemoveBasePart(const std::string& base_id, int32_t part_uid) = 0;
    virtual RenderTargetInfoV1 GetRenderTargetInfo() = 0;
};

static_assert(sizeof(AudioSettingsV1) == 16, "OrionApiV1 ABI layout changed: AudioSettingsV1");
static_assert(sizeof(EngineEventV1) > 0, "OrionApiV1 ABI layout check");

} // namespace orion::contract
