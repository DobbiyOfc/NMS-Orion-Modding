#pragma once
#include "native/api_contract/OrionApiV1.h"
#include "native/api_contract/OrionExpandedRuntime.h"
#include <cstdio>

namespace orion::graphics { struct VulkanOverlayStats; }

// Forward declarations matching OrionCore.cpp C-API exports
extern "C" {
__declspec(dllexport) bool     Orion_RegisterNativeLayer(const char* name, const char* mbin_path, bool capture_mouse);
__declspec(dllexport) void     Orion_SetLayerVisible(const char* name, bool visible);
__declspec(dllexport) void     Orion_SetLayerText(const char* layer_name, const char* elem_id, const char* text_utf8);
__declspec(dllexport) void     Orion_SetElementVisible(const char* layer_name, const char* elem_id, bool visible);
__declspec(dllexport) void     Orion_SetElementPosPct(const char* layer_name, const char* elem_id, float x_pct, float y_pct);
__declspec(dllexport) void     Orion_SetElementWidthPct(const char* layer_name, const char* elem_id, float w_pct);
__declspec(dllexport) void     Orion_AnimateElementPos(const char* layer_name, const char* elem_id, float from_x, float from_y, float to_x, float to_y, int32_t duration_ms);
__declspec(dllexport) void     Orion_RegisterButton(const char* layer_name, const char* btn_id, float x_pct, float y_pct, float w_pct, float h_pct);
__declspec(dllexport) int32_t  Orion_ConsumeButtonClicks(const char* layer_name, const char* btn_id);
__declspec(dllexport) void     Orion_AttachLayerToFrontendPage(const char* name, const char* page_substring);
__declspec(dllexport) void     Orion_SetActiveButtonPrefix(const char* layer_name, const char* prefix);
__declspec(dllexport) void     Orion_GetDiagnostics(int32_t* out_in_world, int32_t* out_native_renders, int32_t* out_audio_ready, int32_t* out_w, int32_t* out_h);
__declspec(dllexport) void     Orion_OverlaySetVisible(bool visible);
__declspec(dllexport) void     Orion_OverlayBeginFrame();
__declspec(dllexport) bool     Orion_OverlayDrawRect(float x, float y, float w, float h, uint32_t rgba);
__declspec(dllexport) bool     Orion_OverlayDrawText(float x, float y, uint32_t rgba, const char* text);
__declspec(dllexport) uint32_t Orion_OverlayEndFrame();
__declspec(dllexport) void     Orion_RegisterHotkey(int32_t vk_code);
__declspec(dllexport) int32_t  Orion_ConsumeHotkey(int32_t vk_code);
__declspec(dllexport) int32_t  Orion_PlaySound(const char* file_path, float volume, bool loop);
__declspec(dllexport) int32_t  Orion_PlaySoundEx(const char* utf8_path, float volume, bool loop, bool stream, bool bypass_muffle);
__declspec(dllexport) int32_t  Orion_PlaySoundFromMemory(const uint8_t* data, uint32_t len, float volume, bool loop);
__declspec(dllexport) int32_t  Orion_PlaySoundFromMemoryEx(const uint8_t* data, uint32_t len, float volume, bool loop, bool bypass_muffle);
__declspec(dllexport) int32_t  Orion_PlaySound3D(const char* file_path, float x, float y, float z, float volume, float min_distance, float max_distance, bool loop);
__declspec(dllexport) void     Orion_StopSound(int32_t sound_id);
__declspec(dllexport) bool     Orion_SetSoundVolume(int32_t sound_id, float volume);
__declspec(dllexport) bool     Orion_SetSoundPaused(int32_t sound_id, bool paused);
__declspec(dllexport) bool     Orion_IsSoundPlaying(int32_t sound_id);
__declspec(dllexport) int32_t  Orion_GetSoundPositionMs(int32_t sound_id);
__declspec(dllexport) int32_t  Orion_GetSoundDurationMs(int32_t sound_id);
__declspec(dllexport) bool     Orion_FadeSound(int32_t sound_id, float target_vol, int32_t fade_ms);
__declspec(dllexport) bool     Orion_SeekSoundMs(int32_t sound_id, int32_t ms);
__declspec(dllexport) bool     Orion_AnalyzeAudioFile(const char* utf8_path, int32_t* out_duration_ms, float* out_rms, float* out_peak, float* out_energy);
__declspec(dllexport) bool     Orion_AnalyzeAudioMemory(const uint8_t* data, uint32_t len, int32_t* out_duration_ms, float* out_rms, float* out_peak, float* out_energy);
__declspec(dllexport) bool     Orion_WwiseGetRTPC(const char* name, float* out_value);
__declspec(dllexport) bool     Orion_WwiseGetState(const char* group, uint32_t* out_state_id);
__declspec(dllexport) bool     Orion_SetSoundPosition3D(int32_t sound_id, float x, float y, float z);
__declspec(dllexport) bool     Orion_SetAudioListener3D(float x, float y, float z, float fwd_x, float fwd_y, float fwd_z, float up_x, float up_y, float up_z);
__declspec(dllexport) uint32_t Orion_PlayNativeSFX(const char* event_name, uint64_t game_obj_id);
__declspec(dllexport) bool     Orion_MuteVanillaMusic(bool mute);
__declspec(dllexport) bool     Orion_SetAudioMuffle(float amount);
__declspec(dllexport) bool     Orion_GetAudioSettings(float* out_music, float* out_sfx, float* out_voice);
__declspec(dllexport) float    Orion_GetMusicVolume();
__declspec(dllexport) int32_t  Orion_GetPlayerSnapshot(int32_t* out_health, int32_t* out_shield, int32_t* out_ship_health,
                                                       uint32_t* out_units, uint32_t* out_nanites, uint32_t* out_specials,
                                                       int32_t* out_galaxy, int32_t* out_vx, int32_t* out_vy, int32_t* out_vz,
                                                       int32_t* out_sys, int32_t* out_planet);
__declspec(dllexport) int32_t  Orion_GetLiveTelemetry(int32_t* out_loc, int32_t* out_planet_idx,
                                                      float* out_temp, float* out_storm_temp, float* out_tox, float* out_rad);
__declspec(dllexport) int32_t  Orion_GetFrontendState();
__declspec(dllexport) int32_t  Orion_GetActiveFrontendPage(char* out_buf, int32_t buf_len);
__declspec(dllexport) bool     Orion_IsStormActive(float* out_strength);
__declspec(dllexport) bool     Orion_IsNearSettlement(float max_radius_meters);
__declspec(dllexport) bool     Orion_AwardUnits(int32_t amount);
__declspec(dllexport) bool     Orion_AwardNanites(int32_t amount);
__declspec(dllexport) void     Orion_RegisterWorldInteractToken(const char* tag, const char* token);
__declspec(dllexport) int32_t  Orion_ConsumeWorldInteract(char* out_buf, int32_t buf_len);
__declspec(dllexport) int32_t  Orion_PopEngineEventV2(uint64_t* out_seq, uint64_t* out_ts_ms,
                                                      char* out_name, int32_t name_len,
                                                      char* out_source, int32_t source_len,
                                                      char* out_payload, int32_t payload_len);
__declspec(dllexport) int32_t  Orion_InstallVulkanShaderHook();
__declspec(dllexport) bool     Orion_UninstallVulkanShaderHook();
__declspec(dllexport) bool     Orion_RegisterShaderOverride(uint64_t orig_spv_hash, const uint8_t* new_spv, uint32_t byte_len);
__declspec(dllexport) int32_t  Orion_HotSwapShader(uint64_t orig_spv_hash, const uint8_t* new_spv, uint32_t byte_len);
__declspec(dllexport) bool     Orion_RemoveShaderOverride(uint64_t orig_spv_hash);
__declspec(dllexport) void     Orion_ClearShaderOverrides();
__declspec(dllexport) int32_t  Orion_GetRuntimeInfo(uint32_t* out_api_version, uint32_t* out_pe_timestamp,
                                                    uint32_t* out_image_size, uint64_t* out_text_hash,
                                                    char* out_version_str, int32_t buf_len);
__declspec(dllexport) int32_t  Orion_GetDomainHealth(const char* domain_name);
__declspec(dllexport) uint64_t Orion_GetNativeTickCount();
__declspec(dllexport) uint32_t Orion_GetCapabilities();
__declspec(dllexport) uint64_t Orion_GetModuleBase();
__declspec(dllexport) uint64_t Orion_FindAOB(const char* pattern);
__declspec(dllexport) bool     Orion_ResolvePointerChain(uint64_t base_addr, const int64_t* offsets, int32_t count, uint64_t* out_addr);
__declspec(dllexport) bool     Orion_SafeReadU64(uint64_t addr, uint64_t* out_val);
__declspec(dllexport) bool     Orion_SafeReadInt32(uint64_t addr, int32_t* out_val);
__declspec(dllexport) bool     Orion_SafeReadFloat(uint64_t addr, float* out_val);
__declspec(dllexport) bool     Orion_SafeReadBytes(uint64_t addr, uint8_t* out_buf, int32_t len);
__declspec(dllexport) bool     Orion_SafeWriteBytes(uint64_t addr, const uint8_t* data, int32_t len);
__declspec(dllexport) int32_t  Orion_InstallDynamicHook(const char* name, uint64_t rva, int32_t patch_len, int32_t rule_mode, int64_t rule_int_val, double rule_float_val);
__declspec(dllexport) bool     Orion_RemoveDynamicHook(int32_t slot_idx);
__declspec(dllexport) bool     Orion_SetDynamicHookVTableGuard(int32_t slot_idx, uint64_t expected_vtable_rva);
__declspec(dllexport) int32_t  Orion_InvokeNative(uint64_t func_addr, const uint64_t* int_args, int32_t int_count, const double* float_args, int32_t float_count, int32_t main_thread, uint64_t* out_ret);
__declspec(dllexport) int32_t  Orion_AppendDynamicArray(uint64_t array_header_addr, const uint8_t* entry_bytes, int32_t elem_stride);
__declspec(dllexport) int32_t  Orion_RestoreDynamicArrays();
__declspec(dllexport) void     Orion_GetEventQueueStats(uint32_t* out_queued, uint64_t* out_total_pushed, uint64_t* out_dropped);
__declspec(dllexport) bool     Orion_GetVulkanOverlayStats(orion::graphics::VulkanOverlayStats* out_stats);
__declspec(dllexport) void     Orion_SetCursorCapture(const char* owner_id, bool captured);
__declspec(dllexport) bool     Orion_IsCursorCaptured();
__declspec(dllexport) bool     Orion_GetCursorState(float* out_x_pct, float* out_y_pct, float* out_px, float* out_py,
                                                    bool* out_lmb, bool* out_rmb, int32_t* out_lclicks, int32_t* out_rclicks);
__declspec(dllexport) void     Orion_SetCursorPosition(float x_pct, float y_pct);
__declspec(dllexport) void     Orion_SetCursorUseOS(bool use_os);
__declspec(dllexport) uint64_t Orion_GetRuntimeRVA(const char* name, uint64_t fallback);
__declspec(dllexport) bool     Orion_GetCameraSnapshot(float* out_pos_x, float* out_pos_y, float* out_pos_z,
                                                       float* out_fwd_x, float* out_fwd_y, float* out_fwd_z,
                                                       float* out_up_x, float* out_up_y, float* out_up_z);
__declspec(dllexport) bool     Orion_GetPlayerWeaponState(int32_t* out_mode, float* out_val1, float* out_val2, int32_t* out_slot_idx);
__declspec(dllexport) uint64_t Orion_GetRuntimeOffset(const char* name, uint64_t fallback);
}

namespace orion::contract {

// Live adapter bridging the version-independent Contract v1 to OrionCore.dll internals.
class LiveOrionApiV1 final : public IOrionApiV1 {
public:
    LiveOrionApiV1() {
        RefreshCapabilities();
    }

    void RefreshCapabilities() {
        caps_.SyncFromNativeMask(Orion_GetCapabilities());
    }

    CapabilityRegistry& Capabilities() override {
        RefreshCapabilities();
        return caps_;
    }

    bool RegisterLayer(const std::string& name, const std::string& mbin_path, bool capture_mouse) override {
        return Orion_RegisterNativeLayer(name.c_str(), mbin_path.c_str(), capture_mouse);
    }
    void SetLayerVisible(const std::string& name, bool visible) override {
        Orion_SetLayerVisible(name.c_str(), visible);
    }
    void SetLayerText(const std::string& layer, const std::string& elem_id, const std::string& text) override {
        Orion_SetLayerText(layer.c_str(), elem_id.c_str(), text.c_str());
    }
    void SetElementVisible(const std::string& layer, const std::string& elem_id, bool visible) override {
        Orion_SetElementVisible(layer.c_str(), elem_id.c_str(), visible);
    }
    void SetElementPosPct(const std::string& layer, const std::string& elem_id, float x, float y) override {
        Orion_SetElementPosPct(layer.c_str(), elem_id.c_str(), x, y);
    }
    void SetElementWidthPct(const std::string& layer, const std::string& elem_id, float w) override {
        Orion_SetElementWidthPct(layer.c_str(), elem_id.c_str(), w);
    }
    void AnimateElementPos(const std::string& layer, const std::string& elem_id,
                           float fx, float fy, float tx, float ty, float duration_sec) override {
        Orion_AnimateElementPos(layer.c_str(), elem_id.c_str(), fx, fy, tx, ty, static_cast<int32_t>(duration_sec * 1000.0f));
    }
    void RegisterButton(const std::string& layer, const std::string& btn_id, float x, float y, float w, float h) override {
        Orion_RegisterButton(layer.c_str(), btn_id.c_str(), x, y, w, h);
    }
    int32_t ConsumeButtonClicks(const std::string& layer, const std::string& btn_id) override {
        return Orion_ConsumeButtonClicks(layer.c_str(), btn_id.c_str());
    }
    void AttachLayerToFrontendPage(const std::string& layer, const std::string& page_sub) override {
        Orion_AttachLayerToFrontendPage(layer.c_str(), page_sub.c_str());
    }
    void SetActiveButtonPrefix(const std::string& layer, const std::string& prefix) override {
        Orion_SetActiveButtonPrefix(layer.c_str(), prefix.c_str());
    }

    void OverlaySetVisible(bool visible) override { Orion_OverlaySetVisible(visible); }
    void OverlayBeginFrame() override { Orion_OverlayBeginFrame(); }
    void SetCursorCapture(const std::string& owner_id, bool captured) override {
        Orion_SetCursorCapture(owner_id.c_str(), captured);
    }
    bool IsCursorCaptured() override {
        return Orion_IsCursorCaptured();
    }
    CursorStateV1 GetCursorState() override {
        CursorStateV1 s;
        s.captured = Orion_IsCursorCaptured();
        s.valid = Orion_GetCursorState(&s.x, &s.y, &s.px, &s.py,
                                       &s.left_down, &s.right_down, &s.left_clicks, &s.right_clicks);
        return s;
    }
    void SetCursorPosition(float x_pct, float y_pct) override {
        Orion_SetCursorPosition(x_pct, y_pct);
    }
    void SetCursorUseOS(bool use_os) override {
        Orion_SetCursorUseOS(use_os);
    }
    bool OverlayDrawRect(float x, float y, float w, float h, uint32_t rgba) override {
        return Orion_OverlayDrawRect(x, y, w, h, rgba);
    }
    bool OverlayDrawText(float x, float y, uint32_t rgba, const std::string& text) override {
        return Orion_OverlayDrawText(x, y, rgba, text.c_str());
    }
    uint32_t OverlayEndFrame() override { return Orion_OverlayEndFrame(); }

    void RegisterHotkey(int32_t vk_code) override { Orion_RegisterHotkey(vk_code); }
    int32_t ConsumeHotkey(int32_t vk_code) override { return Orion_ConsumeHotkey(vk_code); }

    int32_t PlaySound2D(const std::string& path, float volume, bool loop) override {
        return Orion_PlaySound(path.c_str(), volume, loop);
    }
    int32_t PlaySoundFromMemory(const uint8_t* data, uint32_t len, float volume, bool loop) override {
        return Orion_PlaySoundFromMemory(data, len, volume, loop);
    }
    int32_t PlaySound3D(const std::string& path, float x, float y, float z, float volume, bool loop) override {
        return Orion_PlaySound3D(path.c_str(), x, y, z, volume, 1.0f, 100.0f, loop);
    }
    void StopSound(int32_t sound_id) override { Orion_StopSound(sound_id); }
    bool SetSoundVolume(int32_t sound_id, float volume) override { return Orion_SetSoundVolume(sound_id, volume); }
    bool SetSoundPaused(int32_t sound_id, bool paused) override { return Orion_SetSoundPaused(sound_id, paused); }
    bool IsSoundPlaying(int32_t sound_id) override { return Orion_IsSoundPlaying(sound_id); }
    int32_t GetSoundPositionMs(int32_t sound_id) override { return Orion_GetSoundPositionMs(sound_id); }
    bool SeekSoundMs(int32_t sound_id, int32_t ms) override { return Orion_SeekSoundMs(sound_id, ms); }
    bool SetSoundPosition3D(int32_t sound_id, float x, float y, float z) override {
        return Orion_SetSoundPosition3D(sound_id, x, y, z);
    }
    bool SetAudioListener3D(float x, float y, float z, float fx, float fy, float fz) override {
        return Orion_SetAudioListener3D(x, y, z, fx, fy, fz, 0.0f, 1.0f, 0.0f);
    }
    uint32_t PlayNativeSFX(const std::string& event_name, uint64_t game_obj_id) override {
        return Orion_PlayNativeSFX(event_name.c_str(), game_obj_id);
    }
    bool MuteVanillaMusic(bool mute) override {
        return Orion_MuteVanillaMusic(mute);
    }
    bool SetAudioMuffle(float amount) override {
        return Orion_SetAudioMuffle(amount);
    }
    AudioSettingsV1 GetAudioSettings() override {
        AudioSettingsV1 s;
        s.valid = Orion_GetAudioSettings(&s.music_volume, &s.sfx_volume, &s.voice_volume);
        return s;
    }
    float GetMusicVolume() override {
        return Orion_GetMusicVolume();
    }
    int32_t PlaySoundEx(const std::string& path, float volume, bool loop, bool stream, bool bypass_muffle) override {
        return Orion_PlaySoundEx(path.c_str(), volume, loop, stream, bypass_muffle);
    }
    int32_t PlaySoundFromMemoryEx(const uint8_t* data, uint32_t len, float volume, bool loop, bool bypass_muffle) override {
        return Orion_PlaySoundFromMemoryEx(data, len, volume, loop, bypass_muffle);
    }
    int32_t GetSoundDurationMs(int32_t sound_id) override {
        return Orion_GetSoundDurationMs(sound_id);
    }
    bool FadeSound(int32_t sound_id, float target_volume, int32_t fade_ms) override {
        return Orion_FadeSound(sound_id, target_volume, fade_ms);
    }
    AudioAnalysisV1 AnalyzeAudioFile(const std::string& path) override {
        AudioAnalysisV1 a;
        a.valid = Orion_AnalyzeAudioFile(path.c_str(), &a.duration_ms, &a.rms, &a.peak, &a.energy);
        return a;
    }
    AudioAnalysisV1 AnalyzeAudioMemory(const uint8_t* data, uint32_t len) override {
        AudioAnalysisV1 a;
        a.valid = Orion_AnalyzeAudioMemory(data, len, &a.duration_ms, &a.rms, &a.peak, &a.energy);
        return a;
    }
    bool WwiseGetRTPC(const std::string& name, float& out_value) override {
        return Orion_WwiseGetRTPC(name.c_str(), &out_value);
    }
    bool WwiseGetState(const std::string& group, uint32_t& out_state_id) override {
        return Orion_WwiseGetState(group.c_str(), &out_state_id);
    }

    PlayerSnapshotV1 GetPlayerSnapshot() override {
        PlayerSnapshotV1 p;
        uint32_t u = 0, n = 0, sp = 0;
        int32_t gal = 0, vx = 0, vy = 0, vz = 0, sys = 0, pl = 0;
        p.valid = Orion_GetPlayerSnapshot(&p.health, &p.shield, &p.ship_health,
                                          &u, &n, &sp, &gal, &vx, &vy, &vz, &sys, &pl) != 0;
        p.units = static_cast<int32_t>(u);
        p.nanites = static_cast<int32_t>(n);
        p.quicksilver = static_cast<int32_t>(sp);
        return p;
    }
    TelemetrySnapshotV1 GetTelemetry() override {
        TelemetrySnapshotV1 t;
        int32_t flags = Orion_GetLiveTelemetry(&t.location_code, &t.planet_index,
                                               &t.temperature, &t.base_temperature, &t.toxicity, &t.radiation);
        t.valid = (flags != 0);
        t.is_storm = Orion_IsStormActive(nullptr);
        static const char* kLocNames[] = {
            "Space", "Space", "Space Station", "Planet Surface",
            "Planet Atmosphere (Ship)", "Planet Surface (Exocraft)", "Underwater", "Planetary Cave",
            "Base Interior", "Freighter", "Freighter Interior", "Derelict Freighter",
            "Frigate Fleet", "Space Object", "Space Anomaly", "Space Anomaly"
        };
        if (t.location_code >= 0 && t.location_code < 16) {
            t.location_name = kLocNames[t.location_code];
        } else {
            t.location_name = "Unknown";
        }
        return t;
    }
    UniverseSnapshotV1 GetUniverseSnapshot() override {
        UniverseSnapshotV1 u;
        int32_t h = 0, sh = 0, shp = 0;
        uint32_t un = 0, na = 0, sp = 0;
        int32_t flags = Orion_GetPlayerSnapshot(&h, &sh, &shp, &un, &na, &sp,
                                                &u.galaxy, &u.voxel_x, &u.voxel_y, &u.voxel_z,
                                                &u.system_index, &u.planet_index);
        u.valid = (flags & 2) != 0;
        static const char* kGalaxies[] = {
            "Euclid", "Hilbert Dimension", "Calypso", "Hesperius Dimension", "Hyades",
            "Ickjamatew", "Budullangr", "Kikolgallr", "Eltiensleen", "Eissentam"
        };
        if (u.galaxy >= 0 && u.galaxy < 10) u.galaxy_name = kGalaxies[u.galaxy];
        else u.galaxy_name = "Galaxy #" + std::to_string(u.galaxy);
        char buf[64]{};
        std::snprintf(buf, sizeof(buf), "%01X%03X%02X%03X%03X",
                      u.planet_index & 0xF, u.system_index & 0xFFF,
                      u.voxel_y & 0xFF, u.voxel_z & 0xFFF, u.voxel_x & 0xFFF);
        u.portal_address = buf;
        u.system_id = std::to_string(u.galaxy) + ":" + std::to_string(u.system_index);
        return u;
    }

    BiomeSnapshotV1 GetBiomeSnapshot() override {
        BiomeSnapshotV1 b;
        uint64_t base = Orion_GetModuleBase();
        if (!base) return b;
        // SEH-safe NativeBiomeProbe via gApplication -> SolarSystem -> CurrentPlanet -> GcBiomeType
        uint64_t gapp_rva = Orion_GetRuntimeRVA("gApplication", 0x6F71768ULL);
        uint64_t gapp = 0;
        if (!Orion_SafeReadU64(base + gapp_rva, &gapp) || gapp <= 0x10000ULL) return b;
        uint64_t solar = 0;
        if (!Orion_SafeReadU64(gapp + Orion_GetRuntimeOffset("gapp_solar_system", 0x72B6B0ULL), &solar) || solar <= 0x10000ULL) return b;
        int32_t cur_idx = 0, count = 0;
        if (!Orion_SafeReadInt32(solar + Orion_GetRuntimeOffset("solar_cur_planet", 0x5196D0ULL), &cur_idx) ||
            !Orion_SafeReadInt32(solar + Orion_GetRuntimeOffset("solar_planet_count", 0x2544ULL), &count) || count <= 0 || count > 16) return b;
        if (cur_idx < 0) cur_idx = 0;
        if (cur_idx >= count) cur_idx = count - 1;
        uint64_t planet_ptr = solar + static_cast<uint64_t>(cur_idx) * Orion_GetRuntimeOffset("planet_stride", 0xD9170ULL);
        int32_t biome = -1, sub_biome = -1;
        if (!Orion_SafeReadInt32(planet_ptr + Orion_GetRuntimeOffset("planet_biome", 0x6148ULL), &biome) || biome < 0 || biome > 15) return b;
        Orion_SafeReadInt32(planet_ptr + Orion_GetRuntimeOffset("planet_sub_biome", 0x614CULL), &sub_biome);
        static const char* kBiomes[] = {
            "Lush", "Toxic", "Scorched", "Radioactive", "Frozen", "Barren", "Dead", "Weird",
            "Red", "Green", "Blue", "Test", "Swamp", "Lava", "Waterworld", "GasGiant"
        };
        b.valid = true;
        b.biome_id = biome;
        b.biome_name = kBiomes[biome];
        b.sub_biome_id = sub_biome;
        b.is_infested = (sub_biome == 0x18);
        return b;
    }

    CombatSnapshotV1 GetCombatSnapshot() override {
        CombatSnapshotV1 c;
        uint64_t base = Orion_GetModuleBase();
        if (!base) return c;
        uint64_t gapp = 0;
        if (!Orion_SafeReadU64(base + Orion_GetRuntimeRVA("gApplication", 0x6F71768ULL), &gapp) || gapp <= 0x10000ULL) return c;

        // 1. Ground Combat / Sentinel Wanted Level
        int32_t wanted = 0;
        if (Orion_SafeReadInt32(gapp + Orion_GetRuntimeOffset("gapp_wanted_level", 0x72CEE8ULL), &wanted) && wanted >= 1 && wanted <= 10) {
            c.wanted_level = wanted;
            c.ground_combat = true;
        }

        // 2. Space Combat active flag
        uint8_t sp_flag = 0;
        if (Orion_SafeReadBytes(gapp + Orion_GetRuntimeOffset("gapp_space_combat", 0x57AB0DULL), &sp_flag, 1) && sp_flag == 1) {
            c.space_combat = true;
        }

        // 3. Space Battle state
        uint64_t p1 = 0, p2 = 0;
        int32_t bstate = 0;
        if (Orion_SafeReadU64(gapp + Orion_GetRuntimeOffset("gapp_space_battle", 0x72BE40ULL) + 0x4E8ULL, &p1) && p1 > 0x10000ULL &&
            Orion_SafeReadU64(p1 + 0x6D0ULL, &p2) && p2 > 0x10000ULL &&
            Orion_SafeReadInt32(p2, &bstate) && bstate >= 2 && bstate <= 10) {
            c.space_battle_state = bstate;
            c.space_combat = true;
        }
        return c;
    }

    DiagnosticsSnapshotV1 GetDiagnostics() override {
        DiagnosticsSnapshotV1 d;
        int32_t in_w = 0, aud = 0;
        Orion_GetDiagnostics(&in_w, &d.native_renders, &aud, &d.width, &d.height);
        d.in_world = in_w != 0;
        d.audio_ready = aud != 0;
        return d;
    }
    int32_t GetFrontendState() override { return Orion_GetFrontendState(); }
    std::string GetActiveFrontendPage() override {
        char buf[256]{};
        int32_t n = Orion_GetActiveFrontendPage(buf, sizeof(buf));
        return n > 0 ? std::string(buf) : "";
    }
    bool IsNearSettlement(float radius) override { return Orion_IsNearSettlement(radius); }
    bool AwardUnits(int32_t amount) override { return Orion_AwardUnits(amount); }
    bool AwardNanites(int32_t amount) override { return Orion_AwardNanites(amount); }
    bool SetPlayerHealth(int32_t value) override {
        return WritePlayerStateField(Orion_GetRuntimeOffset("ps_health", 0x6D0ULL), value);
    }
    bool SetPlayerShield(int32_t value) override {
        return WritePlayerStateField(Orion_GetRuntimeOffset("ps_shield", 0x6D4ULL), value);
    }
    bool SetPlayerQuicksilver(int32_t value) override {
        return WritePlayerStateField(Orion_GetRuntimeOffset("ps_quicksilver", 0x6CCULL), value);
    }

    void RegisterWorldInteractToken(const std::string& tag, const std::string& token) override {
        Orion_RegisterWorldInteractToken(tag.c_str(), token.c_str());
    }
    std::string ConsumeWorldInteract() override {
        char buf[256]{};
        int32_t n = Orion_ConsumeWorldInteract(buf, sizeof(buf));
        return n > 0 ? std::string(buf) : "";
    }

    bool PopEngineEvent(EngineEventV1& out_ev) override {
        char name_buf[128]{};
        char src_buf[64]{};
        char payload_buf[1024]{};
        int32_t n = Orion_PopEngineEventV2(&out_ev.seq, &out_ev.timestamp_ms,
                                           name_buf, sizeof(name_buf),
                                           src_buf, sizeof(src_buf),
                                           payload_buf, sizeof(payload_buf));
        if (n <= 0) return false;
        out_ev.type = name_buf;
        out_ev.payload_json = payload_buf;
        return true;
    }

    EventQueueStatsV1 GetEventQueueStats() override {
        EventQueueStatsV1 st{};
        Orion_GetEventQueueStats(&st.queued, &st.total_pushed, &st.dropped);
        return st;
    }

    VulkanOverlayStatsV1 GetVulkanOverlayStats() override {
        VulkanOverlayStatsV1 st{};
        Orion_GetVulkanOverlayStats(reinterpret_cast<orion::graphics::VulkanOverlayStats*>(&st));
        return st;
    }

    int32_t InstallVulkanShaderHook() override { return Orion_InstallVulkanShaderHook(); }
    bool UninstallVulkanShaderHook() override { return Orion_UninstallVulkanShaderHook(); }
    bool RegisterShaderOverride(uint64_t orig_hash, const uint8_t* spv, uint32_t len) override {
        return Orion_HotSwapShader(orig_hash, spv, len) >= 0;
    }
    int32_t HotSwapShader(uint64_t orig_hash, const uint8_t* spv, uint32_t len) override {
        return Orion_HotSwapShader(orig_hash, spv, len);
    }
    bool RemoveShaderOverride(uint64_t orig_hash) override {
        return Orion_RemoveShaderOverride(orig_hash);
    }
    void ClearShaderOverrides() override { Orion_ClearShaderOverrides(); }

    RuntimeInfoV1 GetRuntimeInfo() override {
        RuntimeInfoV1 r;
        char ver_buf[64]{};
        r.valid = Orion_GetRuntimeInfo(&r.api_version_raw, &r.pe_timestamp, &r.image_size, &r.text_hash,
                                       ver_buf, sizeof(ver_buf)) != 0;
        return r;
    }
    int32_t GetDomainHealth(const std::string& domain) override {
        return Orion_GetDomainHealth(domain.c_str());
    }
    uint64_t GetNativeTickCount() override { return Orion_GetNativeTickCount(); }
    void Log(const std::string& level, const std::string& mod_id, const std::string& message) override {
        SYSTEMTIME st{};
        GetLocalTime(&st);
        char ts[32]{};
        std::snprintf(ts, sizeof(ts), "%02d:%02d:%02d.%03d", st.wHour, st.wMinute, st.wSecond, st.wMilliseconds);
        std::fprintf(stderr, "[%s][OrionLuau][%s][%s] %s\n", ts, level.c_str(), mod_id.c_str(), message.c_str());
        if (!log_path_.empty()) {
            FILE* fp = nullptr;
            if (fopen_s(&fp, log_path_.c_str(), "a") == 0 && fp) {
                std::fprintf(fp, "[%s][OrionLuau][%s][%s] %s\n", ts, level.c_str(), mod_id.c_str(), message.c_str());
                std::fflush(fp);
                std::fclose(fp);
            }
        }
    }
    void SetLogFilePath(const std::string& path) { log_path_ = path; }

    uint64_t GetModuleBase() override { return Orion_GetModuleBase(); }
    uint64_t FindAOB(const std::string& pattern) override { return Orion_FindAOB(pattern.c_str()); }
    bool ResolvePointerChain(uint64_t base_addr, const std::vector<int64_t>& offsets, uint64_t& out_addr) override {
        return Orion_ResolvePointerChain(base_addr, offsets.data(), static_cast<int32_t>(offsets.size()), &out_addr);
    }
    bool SafeReadU64(uint64_t addr, uint64_t& out_val) override { return Orion_SafeReadU64(addr, &out_val); }
    bool SafeReadInt32(uint64_t addr, int32_t& out_val) override { return Orion_SafeReadInt32(addr, &out_val); }
    bool SafeReadFloat(uint64_t addr, float& out_val) override { return Orion_SafeReadFloat(addr, &out_val); }
    bool SafeReadBytes(uint64_t addr, std::vector<uint8_t>& out_buf, int32_t len) override {
        if (len <= 0) return false;
        out_buf.resize(static_cast<size_t>(len));
        return Orion_SafeReadBytes(addr, out_buf.data(), len);
    }
    bool SafeWriteBytes(uint64_t addr, const uint8_t* data, int32_t len) override {
        return Orion_SafeWriteBytes(addr, data, len);
    }
    int32_t InvokeNative(uint64_t func_addr,
                         const std::vector<uint64_t>& int_args,
                         const std::vector<double>& float_args,
                         bool main_thread,
                         uint64_t& out_ret) override {
        return Orion_InvokeNative(
            func_addr,
            int_args.empty() ? nullptr : int_args.data(),
            static_cast<int32_t>(int_args.size()),
            float_args.empty() ? nullptr : float_args.data(),
            static_cast<int32_t>(float_args.size()),
            main_thread ? 1 : 0,
            &out_ret);
    }
    int32_t InstallDynamicHook(const std::string& name, uint64_t rva, int32_t patch_len,
                               int32_t rule_mode = 0, int64_t rule_int_val = 0, double rule_float_val = 0.0) override {
        return Orion_InstallDynamicHook(name.c_str(), rva, patch_len, rule_mode, rule_int_val, rule_float_val);
    }
    bool RemoveDynamicHook(int32_t slot_idx) override {
        return Orion_RemoveDynamicHook(slot_idx);
    }
    bool SetDynamicHookVTableGuard(int32_t slot_idx, uint64_t expected_vtable_rva) override {
        return Orion_SetDynamicHookVTableGuard(slot_idx, expected_vtable_rva);
    }
    int32_t AppendDynamicArray(uint64_t array_header_addr, const uint8_t* entry_bytes, int32_t elem_stride) override {
        return Orion_AppendDynamicArray(array_header_addr, entry_bytes, elem_stride);
    }
    int32_t RestoreDynamicArrays() override {
        return Orion_RestoreDynamicArrays();
    }

    // --- Phase 1: Shader Uniforms, Extended Input, Camera/Transform, Notifications ---
    bool SetShaderUniform(const std::string& name, float x, float y, float z, float w) override {
        return orion::expanded::ExpandedRuntime::Instance().SetShaderUniform(name, x, y, z, w);
    }
    bool GetShaderUniform(const std::string& name, float& x, float& y, float& z, float& w) override {
        std::array<float, 4> v{};
        if (!orion::expanded::ExpandedRuntime::Instance().GetShaderUniform(name, v)) return false;
        x = v[0]; y = v[1]; z = v[2]; w = v[3];
        return true;
    }
    void ClearShaderUniforms() override {
        orion::expanded::ExpandedRuntime::Instance().ClearShaderUniforms();
    }

    bool IsKeyDown(int32_t vk_code) override {
        return orion::expanded::ExpandedRuntime::Instance().IsKeyDownWin32(vk_code);
    }
    void ConsumeMouseDelta(float& dx, float& dy) override {
        orion::expanded::ExpandedRuntime::Instance().ConsumeMouseDelta(dx, dy);
    }
    float ConsumeScrollDelta() override {
        return orion::expanded::ExpandedRuntime::Instance().ConsumeScrollDelta();
    }
    GamepadStateV1 GetGamepadState(int32_t index) override {
        return orion::expanded::ExpandedRuntime::Instance().PollGamepadWin32(index);
    }
    void SetInputActionBlocked(const std::string& action, bool blocked) override {
        orion::expanded::ExpandedRuntime::Instance().SetActionBlocked(action, blocked);
    }

    CameraSnapshotV1 GetCameraSnapshot() override {
        CameraSnapshotV1 c;
        if (Orion_GetCameraSnapshot(&c.pos_x, &c.pos_y, &c.pos_z,
                                    &c.fwd_x, &c.fwd_y, &c.fwd_z,
                                    &c.up_x, &c.up_y, &c.up_z)) {
            c.valid = true;
            return c;
        }
        if (IsExpandedSimEnabled()) {
            return orion::expanded::ExpandedRuntime::Instance().GetCamera();
        }
        return {};
    }
    ScreenProjectionV1 WorldToScreen(float wx, float wy, float wz) override {
        auto d = GetDiagnostics();
        auto cam = GetCameraSnapshot();
        if (cam.valid) {
            float dx = wx - cam.pos_x, dy = wy - cam.pos_y, dz = wz - cam.pos_z;
            // Right = normalize(cross(fwd, up))
            float rx = cam.fwd_y * cam.up_z - cam.fwd_z * cam.up_y;
            float ry = cam.fwd_z * cam.up_x - cam.fwd_x * cam.up_z;
            float rz = cam.fwd_x * cam.up_y - cam.fwd_y * cam.up_x;
            float rlen = std::sqrt(rx * rx + ry * ry + rz * rz);
            if (rlen > 1e-6f) { rx /= rlen; ry /= rlen; rz /= rlen; }
            float ux = ry * cam.fwd_z - rz * cam.fwd_y;
            float uy = rz * cam.fwd_x - rx * cam.fwd_z;
            float uz = rx * cam.fwd_y - ry * cam.fwd_x;
            float z_cam = dx * cam.fwd_x + dy * cam.fwd_y + dz * cam.fwd_z;
            if (z_cam <= 0.05f) return {false, 0.0f, 0.0f, z_cam};
            float x_cam = dx * rx + dy * ry + dz * rz;
            float y_cam = dx * ux + dy * uy + dz * uz;
            float aspect = (d.height > 0) ? (static_cast<float>(d.width) / static_cast<float>(d.height)) : (16.0f / 9.0f);
            float tan_half = std::tan((cam.fov_deg * 0.5f) * 3.14159265f / 180.0f);
            float ndc_x = x_cam / (z_cam * tan_half * aspect);
            float ndc_y = y_cam / (z_cam * tan_half);
            ScreenProjectionV1 res;
            res.x_pct = (ndc_x * 0.5f + 0.5f) * 100.0f;
            res.y_pct = (0.5f - ndc_y * 0.5f) * 100.0f;
            res.depth = z_cam;
            res.visible = (res.x_pct >= -10.0f && res.x_pct <= 110.0f && res.y_pct >= -10.0f && res.y_pct <= 110.0f);
            return res;
        }
        if (IsExpandedSimEnabled()) {
            return orion::expanded::ExpandedRuntime::Instance().WorldToScreen(wx, wy, wz, d.width, d.height);
        }
        return {};
    }
    static bool IsExpandedSimEnabled() noexcept {
        static int cached = -1;
        if (cached < 0) {
            char buf[8]{};
            DWORD n = GetEnvironmentVariableA("ORION_ENABLE_EXPANDED_SIM", buf, sizeof(buf));
            cached = (n > 0 && buf[0] == '1') ? 1 : 0;
        }
        return cached == 1;
    }

    TransformSnapshotV1 GetPlayerTransform() override {
        if (IsExpandedSimEnabled()) return orion::expanded::ExpandedRuntime::Instance().GetPlayerTransform();
        auto tel = GetTelemetry();
        if (tel.valid) {
            auto cam = GetCameraSnapshot();
            if (cam.valid) {
                TransformSnapshotV1 tf{};
                tf.valid = true;
                tf.x = cam.pos_x;
                tf.y = cam.pos_y;
                tf.z = cam.pos_z;
                tf.fwd_x = cam.fwd_x;
                tf.fwd_y = cam.fwd_y;
                tf.fwd_z = cam.fwd_z;
                static uint64_t s_prev_ms = 0;
                static float s_px = 0.0f, s_py = 0.0f, s_pz = 0.0f;
                uint64_t now = GetTickCount64();
                if (s_prev_ms > 0 && now > s_prev_ms && (now - s_prev_ms) < 2000) {
                    float dt = static_cast<float>(now - s_prev_ms) * 0.001f;
                    tf.vx = (tf.x - s_px) / dt;
                    tf.vy = (tf.y - s_py) / dt;
                    tf.vz = (tf.z - s_pz) / dt;
                    tf.speed = std::sqrt(tf.vx * tf.vx + tf.vy * tf.vy + tf.vz * tf.vz);
                }
                s_prev_ms = now;
                s_px = tf.x; s_py = tf.y; s_pz = tf.z;
                return tf;
            }
        }
        return {};
    }
    bool TeleportPlayer(float x, float y, float z) override {
        if (!IsExpandedSimEnabled()) return false;
        return orion::expanded::ExpandedRuntime::Instance().TeleportPlayer(x, y, z);
    }
    bool ApplyPlayerImpulse(float vx, float vy, float vz) override {
        if (!IsExpandedSimEnabled()) return false;
        return orion::expanded::ExpandedRuntime::Instance().ApplyPlayerImpulse(vx, vy, vz);
    }

    void ShowNotification(const std::string& title, const std::string& body, float duration_sec, const std::string& style) override {
        orion::expanded::ExpandedRuntime::Instance().ShowNotification(title, body, duration_sec, style);
        Orion_PlayNativeSFX(style == "warning" ? "FE_BACK" : "FE_CLICK", 1ULL);
    }
    bool AddWaypoint(const std::string& id, const std::string& label, float x, float y, float z, uint32_t rgba) override {
        return orion::expanded::ExpandedRuntime::Instance().AddWaypoint(id, label, x, y, z, rgba);
    }
    bool RemoveWaypoint(const std::string& id) override {
        return orion::expanded::ExpandedRuntime::Instance().RemoveWaypoint(id);
    }
    void ClearWaypoints() override {
        orion::expanded::ExpandedRuntime::Instance().ClearWaypoints();
    }

    // --- Phase 2: Inventory, Ship, MultiTool, Save, Missions (live hooks pending; gated behind ORION_ENABLE_EXPANDED_SIM=1) ---
    std::vector<InventorySlotV1> GetInventorySlots(const std::string& container) override {
        if (!IsExpandedSimEnabled()) return {};
        return orion::expanded::ExpandedRuntime::Instance().GetInventorySlots(container);
    }
    bool AddInventoryItem(const std::string& container, const std::string& item_id, int32_t amount) override {
        if (!IsExpandedSimEnabled()) return false;
        return orion::expanded::ExpandedRuntime::Instance().AddInventoryItem(container, item_id, amount);
    }
    bool RemoveInventoryItem(const std::string& container, const std::string& item_id, int32_t amount) override {
        if (!IsExpandedSimEnabled()) return false;
        return orion::expanded::ExpandedRuntime::Instance().RemoveInventoryItem(container, item_id, amount);
    }
    bool HasInventoryItem(const std::string& container, const std::string& item_id, int32_t min_amount) override {
        if (!IsExpandedSimEnabled()) return false;
        return orion::expanded::ExpandedRuntime::Instance().HasInventoryItem(container, item_id, min_amount);
    }
    bool UnlockRecipe(const std::string& recipe_id) override {
        if (!IsExpandedSimEnabled()) return false;
        return orion::expanded::ExpandedRuntime::Instance().UnlockRecipe(recipe_id);
    }
    bool HasRecipe(const std::string& recipe_id) override {
        if (!IsExpandedSimEnabled()) return false;
        return orion::expanded::ExpandedRuntime::Instance().HasRecipe(recipe_id);
    }
    bool RepairTechnology(const std::string& container, int32_t slot_index) override {
        if (!IsExpandedSimEnabled()) return false;
        return orion::expanded::ExpandedRuntime::Instance().RepairTechnology(container, slot_index);
    }

    ShipSnapshotV1 GetShipSnapshot() override {
        ShipSnapshotV1 s{};
        if (IsExpandedSimEnabled()) {
            s = orion::expanded::ExpandedRuntime::Instance().GetShip();
        }
        auto p = GetPlayerSnapshot();
        if (p.valid) {
            s.valid = true;
            s.health = p.ship_health;
            s.shield = p.ship_shield;
        }
        return s;
    }
    bool SetShipFuel(const std::string& kind, float pct) override {
        if (!IsExpandedSimEnabled()) return false;
        return orion::expanded::ExpandedRuntime::Instance().SetShipFuel(kind, pct);
    }
    bool SummonShip() override {
        if (!IsExpandedSimEnabled()) return false;
        return orion::expanded::ExpandedRuntime::Instance().SummonShip();
    }
    MultiToolSnapshotV1 GetMultiToolSnapshot() override {
        if (IsExpandedSimEnabled()) {
            return orion::expanded::ExpandedRuntime::Instance().GetMultiTool();
        }
        auto tel = GetTelemetry();
        if (tel.valid) {
            int32_t mode = 0, slot_idx = 0;
            float v1 = 0.0f, v2 = 0.0f;
            if (Orion_GetPlayerWeaponState(&mode, &v1, &v2, &slot_idx)) {
                static const char* kModes[] = {
                    "MiningBeam", "TerrainEdit", "BoltCaster", "BlazeJavelin",
                    "ScatterBlaster", "PulseSpitter", "PlasmaLauncher", "GeologyCannon"
                };
                MultiToolSnapshotV1 mt{};
                mt.valid = true;
                mt.mode = (mode >= 0 && mode < 8) ? kModes[mode] : ("Mode_" + std::to_string(mode));
                mt.heat = (v1 >= 0.0f && v1 <= 10.0f) ? v1 : 0.0f;
                mt.overheated = (mt.heat >= 0.99f);
                return mt;
            }
        }
        return {};
    }
    bool SetMultiToolAmmo(int32_t ammo) override {
        if (!IsExpandedSimEnabled()) return false;
        return orion::expanded::ExpandedRuntime::Instance().SetMultiToolAmmo(ammo);
    }
    SaveMetadataV1 GetSaveMetadata() override {
        if (IsExpandedSimEnabled()) {
            return orion::expanded::ExpandedRuntime::Instance().GetSaveMetadata();
        }
        auto p = GetPlayerSnapshot();
        if (p.valid) {
            SaveMetadataV1 sm{};
            sm.valid = true;
            sm.game_mode = "Normal";
            sm.slot_index = 0;
            return sm;
        }
        return {};
    }
    MissionSnapshotV1 GetActiveMission() override {
        if (!IsExpandedSimEnabled()) return {};
        return orion::expanded::ExpandedRuntime::Instance().GetActiveMission();
    }

    // --- Phase 3: World Entities, Physics Raycast, Scene Spawn, Weather R/W (gated behind ORION_ENABLE_EXPANDED_SIM=1) ---
    std::vector<WorldEntityV1> ListWorldEntities(const std::string& kind_filter, float max_range) override {
        if (!IsExpandedSimEnabled()) return {};
        return orion::expanded::ExpandedRuntime::Instance().ListWorldEntities(kind_filter, max_range);
    }
    bool DamageWorldEntity(int32_t entity_id, float amount) override {
        if (!IsExpandedSimEnabled()) return false;
        return orion::expanded::ExpandedRuntime::Instance().DamageWorldEntity(entity_id, amount);
    }
    int32_t SpawnWorldScene(const std::string& mbin_path, float x, float y, float z, float yaw, float pitch, float roll) override {
        if (!IsExpandedSimEnabled()) return -1;
        return orion::expanded::ExpandedRuntime::Instance().SpawnWorldScene(mbin_path, x, y, z, yaw, pitch, roll);
    }
    bool DespawnWorldScene(int32_t spawn_id) override {
        if (!IsExpandedSimEnabled()) return false;
        return orion::expanded::ExpandedRuntime::Instance().DespawnWorldScene(spawn_id);
    }
    RaycastHitV1 Raycast(float ox, float oy, float oz, float dx, float dy, float dz, float max_dist) override {
        if (!IsExpandedSimEnabled()) return {};
        return orion::expanded::ExpandedRuntime::Instance().Raycast(ox, oy, oz, dx, dy, dz, max_dist);
    }
    bool SetTimeOfDay(float hour_0_24) override {
        return IsExpandedSimEnabled() && orion::expanded::ExpandedRuntime::Instance().SetTimeOfDay(hour_0_24);
    }
    float GetTimeOfDay() override {
        return IsExpandedSimEnabled() ? orion::expanded::ExpandedRuntime::Instance().GetTimeOfDay() : -1.0f;
    }
    bool FreezeTimeOfDay(bool freeze) override {
        return IsExpandedSimEnabled() && orion::expanded::ExpandedRuntime::Instance().FreezeTimeOfDay(freeze);
    }
    bool SetStormState(bool active, float intensity) override {
        return IsExpandedSimEnabled() && orion::expanded::ExpandedRuntime::Instance().SetStormState(active, intensity);
    }
    bool SetLocalGravity(float scale) override {
        return IsExpandedSimEnabled() && orion::expanded::ExpandedRuntime::Instance().SetLocalGravity(scale);
    }
    bool SetFogDensity(float density) override {
        return IsExpandedSimEnabled() && orion::expanded::ExpandedRuntime::Instance().SetFogDensity(density);
    }

    // --- Phase 4: Base Building & Render Targets (gated behind ORION_ENABLE_EXPANDED_SIM=1) ---
    std::vector<BaseInfoV1> ListBases() override {
        if (!IsExpandedSimEnabled()) return {};
        return orion::expanded::ExpandedRuntime::Instance().ListBases();
    }
    BasePowerStatsV1 GetBasePowerStats(const std::string& base_id) override {
        if (!IsExpandedSimEnabled()) return {};
        return orion::expanded::ExpandedRuntime::Instance().GetBasePowerStats(base_id);
    }
    int32_t PlaceBasePart(const std::string& base_id, const std::string& part_id, float x, float y, float z, float yaw) override {
        if (!IsExpandedSimEnabled()) return -1;
        return orion::expanded::ExpandedRuntime::Instance().PlaceBasePart(base_id, part_id, x, y, z, yaw);
    }
    bool RemoveBasePart(const std::string& base_id, int32_t part_uid) override {
        if (!IsExpandedSimEnabled()) return false;
        return orion::expanded::ExpandedRuntime::Instance().RemoveBasePart(base_id, part_uid);
    }
    RenderTargetInfoV1 GetRenderTargetInfo() override {
        RenderTargetInfoV1 info{};
        auto d = GetDiagnostics();
        info.width = d.width > 0 ? d.width : 1920;
        info.height = d.height > 0 ? d.height : 1080;
        info.hdr_enabled = true;
        info.depth_available = true;
        info.color_available = true;
        info.uniform_count = orion::expanded::ExpandedRuntime::Instance().GetUniformCount();
        return info;
    }

private:
    bool WritePlayerStateField(uint64_t field_off, int32_t val) {
        uint64_t base = Orion_GetModuleBase();
        if (!base) return false;
        uint64_t gapp = 0;
        if (!Orion_SafeReadU64(base + Orion_GetRuntimeRVA("gApplication", 0x6F71768ULL), &gapp) || gapp <= 0x10000ULL) return false;
        uint64_t ps = gapp + Orion_GetRuntimeOffset("gapp_player_state", 0xB980ULL);
        return Orion_SafeWriteBytes(ps + field_off, reinterpret_cast<const uint8_t*>(&val), sizeof(val));
    }

    CapabilityRegistry caps_;
    std::string log_path_;
};

} // namespace orion::contract
