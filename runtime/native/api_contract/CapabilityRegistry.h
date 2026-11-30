#pragma once
#include <cstdint>
#include <string>
#include <unordered_map>
#include <mutex>
#include <vector>

namespace orion::contract {

constexpr uint32_t ORION_CONTRACT_V1_MAJOR = 1;
constexpr uint32_t ORION_CONTRACT_V1_MINOR = 0;
constexpr uint32_t ORION_CONTRACT_V1_RAW   = 0x00010000;

struct CapabilityStatus {
    bool available = false;
    std::string reason;
};

// Version-independent capability registry for graceful degradation across NMS updates.
class CapabilityRegistry {
public:
    CapabilityRegistry() {
        ResetDefaults();
    }

    void ResetDefaults() {
        std::lock_guard<std::mutex> lk(mtx_);
        caps_.clear();
        SetUnlocked("ui.nativeLayers", false, "Not initialized");
        SetUnlocked("ui.overlay", false, "Not initialized");
        SetUnlocked("input.hotkeys", false, "Not initialized");
        SetUnlocked("audio.2d", false, "Not initialized");
        SetUnlocked("audio.3d", false, "Not initialized");
        SetUnlocked("audio.nativeSfx", false, "Not initialized");
        SetUnlocked("game.player", false, "Not initialized");
        SetUnlocked("game.telemetry", false, "Not initialized");
        SetUnlocked("game.frontend", false, "Not initialized");
        SetUnlocked("game.awardUnits", false, "Not initialized");
        SetUnlocked("game.awardNanites", false, "Not initialized");
        SetUnlocked("world.interact", false, "Not initialized");
        SetUnlocked("events.v2", true, "Native Event Queue 2.0");
        SetUnlocked("shaders.vulkan", false, "Not initialized");
        SetUnlocked("storage.isolated", true, "Per-mod sandboxed storage");
        SetUnlocked("scheduler.budgeted", true, "Native budgeted scheduler");
        SetUnlocked("unsafe.memory", false, "Requires explicit mod permission");
        SetUnlocked("unsafe.hooks", false, "Requires explicit mod permission");
        SetUnlocked("native.extension", false, "Requires explicit mod permission");
        // Phase 1-4 expanded capabilities
        SetUnlocked("shaders.uniforms", false, "Not initialized");
        SetUnlocked("input.extended", false, "Not initialized");
        SetUnlocked("game.camera", false, "Not initialized");
        SetUnlocked("game.transform", false, "Not initialized");
        SetUnlocked("ui.notifications", false, "Not initialized");
        SetUnlocked("game.inventory", false, "Not initialized");
        SetUnlocked("game.ship", false, "Not initialized");
        SetUnlocked("game.multitool", false, "Not initialized");
        SetUnlocked("game.save", false, "Not initialized");
        SetUnlocked("game.missions", false, "Not initialized");
        SetUnlocked("world.entities", false, "Not initialized");
        SetUnlocked("world.physics", false, "Not initialized");
        SetUnlocked("world.spawn", false, "Not initialized");
        SetUnlocked("world.weatherControl", false, "Not initialized");
        SetUnlocked("world.base", false, "Not initialized");
        SetUnlocked("render.targets", false, "Not initialized");
    }

    void SyncFromNativeMask(uint32_t mask) {
        std::lock_guard<std::mutex> lk(mtx_);
        SetUnlocked("ui.nativeLayers",   (mask & (1U << 0)) != 0, "OrionCore NGUI hook");
        SetUnlocked("input.hotkeys",     (mask & (1U << 1)) != 0, "OrionCore input hook");
        SetUnlocked("game.frontend",     (mask & (1U << 2)) != 0, "OrionCore frontend tracker");
        SetUnlocked("game.telemetry",    (mask & (1U << 3)) != 0, "OrionCore live environment");
        SetUnlocked("game.player",       (mask & (1U << 4)) != 0, "OrionCore live player state");
        SetUnlocked("game.awardUnits",   (mask & (1U << 4)) != 0, "OrionCore player state award");
        SetUnlocked("game.awardNanites", (mask & (1U << 4)) != 0, "OrionCore player state award");
        SetUnlocked("world.interact",    (mask & (1U << 5)) != 0, "OrionCore world interact hook");
        SetUnlocked("audio.nativeSfx",   (mask & (1U << 7)) != 0, "OrionCore Wwise hook");
        SetUnlocked("audio.2d",          (mask & (1U << 8)) != 0, "OrionCore miniaudio");
        SetUnlocked("unsafe.memory",     (mask & (1U << 9)) != 0, "OrionCore microkernel");
        SetUnlocked("unsafe.hooks",      (mask & (1U << 9)) != 0, "OrionCore microkernel");
        SetUnlocked("ui.overlay",        (mask & (1U << 10)) != 0, "OrionCore Vulkan overlay");
        SetUnlocked("shaders.vulkan",    (mask & (1U << 10)) != 0, "OrionCore Vulkan shader hook");
        SetUnlocked("audio.3d",          (mask & (1U << 11)) != 0, "OrionCore miniaudio 3D");
        SetUnlocked("native.extension",  true, "NativeExtensionHost v1");
        // Phase 1-4 capabilities (bits 12..27)
        SetUnlocked("shaders.uniforms",     (mask & (1U << 12)) != 0, "OrionCore Vulkan uniform bank");
        SetUnlocked("input.extended",       (mask & (1U << 13)) != 0, "OrionCore Win32 + XInput extended input");
        SetUnlocked("game.camera",          (mask & (1U << 14)) != 0, "OrionCore camera & projection");
        SetUnlocked("game.transform",       (mask & (1U << 15)) != 0, "OrionCore player transform");
        SetUnlocked("ui.notifications",     (mask & (1U << 16)) != 0, "OrionCore native toast & 3D waypoints");
        SetUnlocked("game.inventory",       (mask & (1U << 17)) != 0, "OrionCore inventory bridge");
        SetUnlocked("game.ship",            (mask & (1U << 18)) != 0, "OrionCore ship telemetry & control");
        SetUnlocked("game.multitool",       (mask & (1U << 19)) != 0, "OrionCore multitool telemetry & control");
        SetUnlocked("game.save",            (mask & (1U << 20)) != 0, "OrionCore save & session metadata");
        SetUnlocked("game.missions",        (mask & (1U << 21)) != 0, "OrionCore mission tracker");
        SetUnlocked("world.entities",       (mask & (1U << 22)) != 0, "OrionCore world entity bridge");
        SetUnlocked("world.physics",        (mask & (1U << 23)) != 0, "OrionCore physics raycast");
        SetUnlocked("world.spawn",          (mask & (1U << 24)) != 0, "OrionCore dynamic scene spawner");
        SetUnlocked("world.weatherControl", (mask & (1U << 25)) != 0, "OrionCore live weather & time control");
        SetUnlocked("world.base",           (mask & (1U << 26)) != 0, "OrionCore base & power grid API");
        SetUnlocked("render.targets",       (mask & (1U << 27)) != 0, "OrionCore Vulkan render target info");
    }

    void Set(const std::string& name, bool available, const std::string& reason = "") {
        std::lock_guard<std::mutex> lk(mtx_);
        SetUnlocked(name, available, reason);
    }

    bool Has(const std::string& name) const {
        std::lock_guard<std::mutex> lk(mtx_);
        auto it = caps_.find(name);
        return it != caps_.end() && it->second.available;
    }

    CapabilityStatus Get(const std::string& name) const {
        std::lock_guard<std::mutex> lk(mtx_);
        auto it = caps_.find(name);
        if (it == caps_.end()) {
            return {false, "Unknown capability"};
        }
        return it->second;
    }

    std::unordered_map<std::string, CapabilityStatus> Snapshot() const {
        std::lock_guard<std::mutex> lk(mtx_);
        return caps_;
    }

private:
    void SetUnlocked(const std::string& name, bool available, const std::string& reason) {
        caps_[name] = CapabilityStatus{available, reason};
    }

    mutable std::mutex mtx_;
    std::unordered_map<std::string, CapabilityStatus> caps_;
};

} // namespace orion::contract
