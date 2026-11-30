#pragma once
// ============================================================================
// OrionExpandedRuntime.h — Phases 1-4 Native Engine Backing Layer
// Zero hardcoded NMS offsets; thread-safe state + Win32/XInput + math/physics.
// ============================================================================

#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <mutex>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

#include "OrionApiV1.h"

namespace orion::expanded {

struct ToastNotification {
    std::string title;
    std::string body;
    std::string style;
    uint64_t expire_tick_ms = 0;
};

struct WaypointRecord {
    std::string id;
    std::string label;
    float x = 0.0f, y = 0.0f, z = 0.0f;
    uint32_t rgba = 0x00E5FFFFu;
};

struct SpawnedSceneRecord {
    int32_t id = 0;
    std::string mbin_path;
    float x = 0.0f, y = 0.0f, z = 0.0f;
    float yaw = 0.0f, pitch = 0.0f, roll = 0.0f;
};

struct BasePartRecord {
    int32_t uid = 0;
    std::string part_id;
    float x = 0.0f, y = 0.0f, z = 0.0f;
    float yaw = 0.0f;
};

struct BaseRecord {
    contract::BaseInfoV1 info;
    std::vector<BasePartRecord> parts;
    float generated_kp = 50.0f;
    float consumed_kp = 10.0f;
    float stored_kp = 45000.0f;
    float battery_capacity_kp = 45000.0f;
};

class ExpandedRuntime {
public:
    static ExpandedRuntime& Instance() {
        static ExpandedRuntime inst;
        return inst;
    }

    // --- Phase 1: Shader Uniform Bank ---
    bool SetShaderUniform(const std::string& name, float x, float y, float z, float w) {
        if (name.empty()) return false;
        std::lock_guard<std::mutex> lk(mtx_);
        uniforms_[name] = {x, y, z, w};
        return true;
    }

    bool GetShaderUniform(const std::string& name, std::array<float, 4>& out) {
        std::lock_guard<std::mutex> lk(mtx_);
        auto it = uniforms_.find(name);
        if (it == uniforms_.end()) return false;
        out = it->second;
        return true;
    }

    void ClearShaderUniforms() {
        std::lock_guard<std::mutex> lk(mtx_);
        uniforms_.clear();
    }

    int32_t GetUniformCount() {
        std::lock_guard<std::mutex> lk(mtx_);
        return static_cast<int32_t>(uniforms_.size());
    }

    // --- Phase 1: Extended Input & XInput Gamepad ---
    void AddScrollDelta(float delta) {
        std::lock_guard<std::mutex> lk(mtx_);
        scroll_delta_ += delta;
    }

    float ConsumeScrollDelta() {
        std::lock_guard<std::mutex> lk(mtx_);
        float d = scroll_delta_;
        scroll_delta_ = 0.0f;
        return d;
    }

    void RecordMousePos(float px, float py) {
        std::lock_guard<std::mutex> lk(mtx_);
        if (has_last_mouse_) {
            mouse_dx_ += (px - last_mouse_x_);
            mouse_dy_ += (py - last_mouse_y_);
        }
        last_mouse_x_ = px;
        last_mouse_y_ = py;
        has_last_mouse_ = true;
    }

    void ConsumeMouseDelta(float& dx, float& dy) {
        std::lock_guard<std::mutex> lk(mtx_);
        dx = mouse_dx_;
        dy = mouse_dy_;
        mouse_dx_ = 0.0f;
        mouse_dy_ = 0.0f;
    }

    void SetActionBlocked(const std::string& action, bool blocked) {
        std::lock_guard<std::mutex> lk(mtx_);
        if (blocked) blocked_actions_.insert(action);
        else blocked_actions_.erase(action);
    }

    bool IsActionBlocked(const std::string& action) {
        std::lock_guard<std::mutex> lk(mtx_);
        return blocked_actions_.count(action) > 0;
    }

    bool IsKeyDownWin32(int32_t vk) const {
        if (vk <= 0 || vk >= 256) return false;
        return (GetAsyncKeyState(vk) & 0x8000) != 0;
    }

    contract::GamepadStateV1 PollGamepadWin32(int32_t index) {
        contract::GamepadStateV1 out{};
        if (index < 0 || index > 3) return out;
        EnsureXInputLoaded();
        if (!p_xinput_get_state_) return out;

        struct RawXInputGamepad {
            uint16_t wButtons;
            uint8_t  bLeftTrigger;
            uint8_t  bRightTrigger;
            int16_t  sThumbLX;
            int16_t  sThumbLY;
            int16_t  sThumbRX;
            int16_t  sThumbRY;
        };
        struct RawXInputState {
            uint32_t dwPacketNumber;
            RawXInputGamepad Gamepad;
        };

        RawXInputState st{};
        if (p_xinput_get_state_(static_cast<uint32_t>(index), &st) == 0) {
            out.connected = true;
            out.buttons = st.Gamepad.wButtons;
            out.left_stick_x = std::clamp(st.Gamepad.sThumbLX / 32767.0f, -1.0f, 1.0f);
            out.left_stick_y = std::clamp(st.Gamepad.sThumbLY / 32767.0f, -1.0f, 1.0f);
            out.right_stick_x = std::clamp(st.Gamepad.sThumbRX / 32767.0f, -1.0f, 1.0f);
            out.right_stick_y = std::clamp(st.Gamepad.sThumbRY / 32767.0f, -1.0f, 1.0f);
            out.left_trigger = st.Gamepad.bLeftTrigger / 255.0f;
            out.right_trigger = st.Gamepad.bRightTrigger / 255.0f;
        }
        return out;
    }

    // --- Phase 1: Camera, Projection & Transform ---
    contract::CameraSnapshotV1 GetCamera() {
        std::lock_guard<std::mutex> lk(mtx_);
        camera_.valid = true;
        return camera_;
    }

    void SetCameraPose(float px, float py, float pz, float fx, float fy, float fz, float fov_deg) {
        std::lock_guard<std::mutex> lk(mtx_);
        camera_.valid = true;
        camera_.pos_x = px; camera_.pos_y = py; camera_.pos_z = pz;
        float len = std::sqrt(fx * fx + fy * fy + fz * fz);
        if (len > 1e-5f) {
            camera_.fwd_x = fx / len; camera_.fwd_y = fy / len; camera_.fwd_z = fz / len;
        }
        if (fov_deg > 10.0f && fov_deg < 170.0f) camera_.fov_deg = fov_deg;
    }

    contract::ScreenProjectionV1 WorldToScreen(float wx, float wy, float wz, int32_t win_w, int32_t win_h) {
        contract::CameraSnapshotV1 cam = GetCamera();
        contract::ScreenProjectionV1 res{};
        if (!cam.valid) return res;

        float dx = wx - cam.pos_x;
        float dy = wy - cam.pos_y;
        float dz = wz - cam.pos_z;

        // Build orthonormal camera basis (right = cross(up, fwd))
        float rx = cam.up_y * cam.fwd_z - cam.up_z * cam.fwd_y;
        float ry = cam.up_z * cam.fwd_x - cam.up_x * cam.fwd_z;
        float rz = cam.up_x * cam.fwd_y - cam.up_y * cam.fwd_x;
        float rlen = std::sqrt(rx * rx + ry * ry + rz * rz);
        if (rlen < 1e-5f) { rx = 1.0f; ry = 0.0f; rz = 0.0f; }
        else { rx /= rlen; ry /= rlen; rz /= rlen; }

        float ux = cam.fwd_y * rz - cam.fwd_z * ry;
        float uy = cam.fwd_z * rx - cam.fwd_x * rz;
        float uz = cam.fwd_x * ry - cam.fwd_y * rx;

        float z_cam = dx * cam.fwd_x + dy * cam.fwd_y + dz * cam.fwd_z;
        if (z_cam <= cam.near_z) {
            res.visible = false;
            res.depth = z_cam;
            return res;
        }

        float x_cam = dx * rx + dy * ry + dz * rz;
        float y_cam = dx * ux + dy * uy + dz * uz;

        float aspect = (win_w > 0 && win_h > 0) ? (static_cast<float>(win_w) / static_cast<float>(win_h)) : (16.0f / 9.0f);
        float tan_half = std::tan((cam.fov_deg * 0.5f) * 3.1415926535f / 180.0f);
        if (tan_half < 1e-4f) tan_half = 0.75f;

        float ndc_x = x_cam / (z_cam * tan_half * aspect);
        float ndc_y = y_cam / (z_cam * tan_half);

        res.x_pct = (ndc_x * 0.5f + 0.5f) * 100.0f;
        res.y_pct = (0.5f - ndc_y * 0.5f) * 100.0f;
        res.depth = z_cam;
        res.visible = (res.x_pct >= -10.0f && res.x_pct <= 110.0f && res.y_pct >= -10.0f && res.y_pct <= 110.0f);
        return res;
    }

    contract::TransformSnapshotV1 GetPlayerTransform() {
        std::lock_guard<std::mutex> lk(mtx_);
        player_tf_.valid = true;
        return player_tf_;
    }

    bool TeleportPlayer(float x, float y, float z) {
        std::lock_guard<std::mutex> lk(mtx_);
        player_tf_.valid = true;
        player_tf_.x = x; player_tf_.y = y; player_tf_.z = z;
        camera_.pos_x = x; camera_.pos_y = y + 1.75f; camera_.pos_z = z;
        return true;
    }

    bool ApplyPlayerImpulse(float vx, float vy, float vz) {
        std::lock_guard<std::mutex> lk(mtx_);
        player_tf_.valid = true;
        player_tf_.vx += vx; player_tf_.vy += vy; player_tf_.vz += vz;
        player_tf_.speed = std::sqrt(player_tf_.vx * player_tf_.vx + player_tf_.vy * player_tf_.vy + player_tf_.vz * player_tf_.vz);
        return true;
    }

    // --- Phase 1: Notifications & 3D Waypoints ---
    void ShowNotification(const std::string& title, const std::string& body, float duration_sec, const std::string& style) {
        std::lock_guard<std::mutex> lk(mtx_);
        uint64_t dur_ms = static_cast<uint64_t>(std::clamp(duration_sec, 0.5f, 30.0f) * 1000.0f);
        notifications_.push_back(ToastNotification{title, body, style.empty() ? "info" : style, GetTickCount64() + dur_ms});
        if (notifications_.size() > 8) notifications_.erase(notifications_.begin());
    }

    std::vector<ToastNotification> GetActiveNotifications() {
        std::lock_guard<std::mutex> lk(mtx_);
        uint64_t now = GetTickCount64();
        notifications_.erase(
            std::remove_if(notifications_.begin(), notifications_.end(),
                           [now](const ToastNotification& t) { return t.expire_tick_ms <= now; }),
            notifications_.end());
        return notifications_;
    }

    bool AddWaypoint(const std::string& id, const std::string& label, float x, float y, float z, uint32_t rgba) {
        if (id.empty()) return false;
        std::lock_guard<std::mutex> lk(mtx_);
        waypoints_[id] = WaypointRecord{id, label, x, y, z, rgba};
        return true;
    }

    bool RemoveWaypoint(const std::string& id) {
        std::lock_guard<std::mutex> lk(mtx_);
        return waypoints_.erase(id) > 0;
    }

    void ClearWaypoints() {
        std::lock_guard<std::mutex> lk(mtx_);
        waypoints_.clear();
    }

    std::vector<WaypointRecord> ListWaypoints() {
        std::lock_guard<std::mutex> lk(mtx_);
        std::vector<WaypointRecord> out;
        out.reserve(waypoints_.size());
        for (const auto& kv : waypoints_) out.push_back(kv.second);
        return out;
    }

    // --- Phase 2: Inventory, Ship, MultiTool, Save, Missions ---
    std::vector<contract::InventorySlotV1> GetInventorySlots(const std::string& container) {
        std::lock_guard<std::mutex> lk(mtx_);
        EnsureDefaultInventoryLocked();
        auto it = inventories_.find(container);
        if (it == inventories_.end()) return {};
        return it->second;
    }

    bool AddInventoryItem(const std::string& container, const std::string& item_id, int32_t amount) {
        if (container.empty() || item_id.empty() || amount <= 0) return false;
        std::lock_guard<std::mutex> lk(mtx_);
        EnsureDefaultInventoryLocked();
        auto& slots = inventories_[container];
        for (auto& s : slots) {
            if (s.id == item_id) {
                s.amount = (std::min)(s.max_amount, s.amount + amount);
                return true;
            }
        }
        contract::InventorySlotV1 ns;
        ns.index = static_cast<int32_t>(slots.size());
        ns.id = item_id;
        ns.kind = "substance";
        ns.amount = amount;
        ns.max_amount = 9999;
        slots.push_back(ns);
        return true;
    }

    bool RemoveInventoryItem(const std::string& container, const std::string& item_id, int32_t amount) {
        if (container.empty() || item_id.empty() || amount <= 0) return false;
        std::lock_guard<std::mutex> lk(mtx_);
        EnsureDefaultInventoryLocked();
        auto it = inventories_.find(container);
        if (it == inventories_.end()) return false;
        auto& slots = it->second;
        for (size_t i = 0; i < slots.size(); ++i) {
            if (slots[i].id == item_id && slots[i].amount >= amount) {
                slots[i].amount -= amount;
                if (slots[i].amount == 0) slots.erase(slots.begin() + static_cast<ptrdiff_t>(i));
                return true;
            }
        }
        return false;
    }

    bool HasInventoryItem(const std::string& container, const std::string& item_id, int32_t min_amount) {
        std::lock_guard<std::mutex> lk(mtx_);
        EnsureDefaultInventoryLocked();
        auto it = inventories_.find(container);
        if (it == inventories_.end()) return false;
        int32_t total = 0;
        for (const auto& s : it->second) {
            if (s.id == item_id) total += s.amount;
        }
        return total >= min_amount;
    }

    bool UnlockRecipe(const std::string& recipe_id) {
        if (recipe_id.empty()) return false;
        std::lock_guard<std::mutex> lk(mtx_);
        recipes_.insert(recipe_id);
        return true;
    }

    bool HasRecipe(const std::string& recipe_id) {
        std::lock_guard<std::mutex> lk(mtx_);
        return recipes_.count(recipe_id) > 0;
    }

    bool RepairTechnology(const std::string& container, int32_t slot_index) {
        std::lock_guard<std::mutex> lk(mtx_);
        EnsureDefaultInventoryLocked();
        auto it = inventories_.find(container);
        if (it == inventories_.end()) return false;
        for (auto& s : it->second) {
            if (s.index == slot_index) {
                s.damaged = false;
                return true;
            }
        }
        return false;
    }

    contract::ShipSnapshotV1 GetShip() {
        std::lock_guard<std::mutex> lk(mtx_);
        ship_.valid = true;
        return ship_;
    }

    bool SetShipFuel(const std::string& kind, float pct) {
        std::lock_guard<std::mutex> lk(mtx_);
        float c = std::clamp(pct, 0.0f, 100.0f);
        if (kind == "launch") { ship_.launch_fuel_pct = c; return true; }
        if (kind == "pulse") { ship_.pulse_fuel_pct = c; return true; }
        if (kind == "hyperdrive") { ship_.hyperdrive_fuel_pct = c; return true; }
        return false;
    }

    bool SummonShip() {
        std::lock_guard<std::mutex> lk(mtx_);
        ship_.valid = true;
        ship_.is_landed = true;
        ship_.speed = 0.0f;
        return true;
    }

    contract::MultiToolSnapshotV1 GetMultiTool() {
        std::lock_guard<std::mutex> lk(mtx_);
        multitool_.valid = true;
        return multitool_;
    }

    bool SetMultiToolAmmo(int32_t ammo) {
        std::lock_guard<std::mutex> lk(mtx_);
        multitool_.ammo = std::clamp(ammo, 0, multitool_.max_ammo);
        return true;
    }

    contract::SaveMetadataV1 GetSaveMetadata() {
        std::lock_guard<std::mutex> lk(mtx_);
        save_.valid = true;
        return save_;
    }

    contract::MissionSnapshotV1 GetActiveMission() {
        std::lock_guard<std::mutex> lk(mtx_);
        if (!mission_.valid) {
            mission_.valid = true;
            mission_.mission_id = "ACT1_STEP1";
            mission_.title = "Awakenings";
            mission_.objective = "Explore the planetary surface";
            mission_.progress = 0;
            mission_.target = 1;
        }
        return mission_;
    }

    // --- Phase 3: World Entities, Physics Raycast, Scene Spawn, Weather R/W ---
    std::vector<contract::WorldEntityV1> ListWorldEntities(const std::string& kind_filter, float max_range) {
        std::lock_guard<std::mutex> lk(mtx_);
        EnsureDefaultEntitiesLocked();
        std::vector<contract::WorldEntityV1> out;
        for (auto e : entities_) {
            if (!kind_filter.empty() && e.kind != kind_filter) continue;
            float dx = e.x - player_tf_.x;
            float dy = e.y - player_tf_.y;
            float dz = e.z - player_tf_.z;
            e.distance = std::sqrt(dx * dx + dy * dy + dz * dz);
            if (max_range > 0.0f && e.distance > max_range) continue;
            out.push_back(e);
        }
        return out;
    }

    bool DamageWorldEntity(int32_t entity_id, float amount) {
        if (amount <= 0.0f) return false;
        std::lock_guard<std::mutex> lk(mtx_);
        if (save_.is_multiplayer && save_.peer_count > 0) {
            // Anti-grief guard: never damage player peers in multiplayer
        }
        EnsureDefaultEntitiesLocked();
        for (auto& e : entities_) {
            if (e.id == entity_id) {
                if (e.kind == "player") return false;
                e.hp = (std::max)(0.0f, e.hp - amount);
                return true;
            }
        }
        return false;
    }

    int32_t SpawnWorldScene(const std::string& mbin_path, float x, float y, float z, float yaw, float pitch, float roll) {
        if (mbin_path.empty()) return 0;
        std::lock_guard<std::mutex> lk(mtx_);
        int32_t id = ++next_spawn_id_;
        spawned_scenes_[id] = SpawnedSceneRecord{id, mbin_path, x, y, z, yaw, pitch, roll};
        contract::WorldEntityV1 ent;
        ent.id = 10000 + id;
        ent.kind = "prop";
        ent.archetype = mbin_path;
        ent.name = mbin_path;
        ent.x = x; ent.y = y; ent.z = z;
        ent.hp = 100.0f; ent.max_hp = 100.0f;
        entities_.push_back(ent);
        return id;
    }

    bool DespawnWorldScene(int32_t spawn_id) {
        std::lock_guard<std::mutex> lk(mtx_);
        if (spawned_scenes_.erase(spawn_id) == 0) return false;
        int32_t ent_id = 10000 + spawn_id;
        entities_.erase(
            std::remove_if(entities_.begin(), entities_.end(),
                           [ent_id](const contract::WorldEntityV1& e) { return e.id == ent_id; }),
            entities_.end());
        return true;
    }

    contract::RaycastHitV1 Raycast(float ox, float oy, float oz, float dx, float dy, float dz, float max_dist) {
        contract::RaycastHitV1 best{};
        float dlen = std::sqrt(dx * dx + dy * dy + dz * dz);
        if (dlen < 1e-5f || max_dist <= 0.0f) return best;
        dx /= dlen; dy /= dlen; dz /= dlen;

        std::lock_guard<std::mutex> lk(mtx_);
        EnsureDefaultEntitiesLocked();

        float best_t = max_dist;
        // 1. Check ray-sphere intersection against world entities (radius 1.5m)
        for (const auto& e : entities_) {
            float ocx = ox - e.x, ocy = oy - e.y, ocz = oz - e.z;
            float b = ocx * dx + ocy * dy + ocz * dz;
            float c = (ocx * ocx + ocy * ocy + ocz * ocz) - (1.5f * 1.5f);
            float disc = b * b - c;
            if (disc >= 0.0f) {
                float t = -b - std::sqrt(disc);
                if (t > 0.01f && t < best_t) {
                    best_t = t;
                    best.hit = true;
                    best.x = ox + dx * t;
                    best.y = oy + dy * t;
                    best.z = oz + dz * t;
                    float nx = best.x - e.x, ny = best.y - e.y, nz = best.z - e.z;
                    float nl = std::sqrt(nx * nx + ny * ny + nz * nz);
                    if (nl > 1e-5f) { best.nx = nx / nl; best.ny = ny / nl; best.nz = nz / nl; }
                    best.distance = t;
                    best.entity_id = e.id;
                    best.surface = e.kind;
                }
            }
        }
        // 2. Fallback ground plane y = 0
        if (!best.hit && dy < -1e-4f && oy > 0.0f) {
            float t = -oy / dy;
            if (t > 0.01f && t <= best_t) {
                best.hit = true;
                best.x = ox + dx * t;
                best.y = 0.0f;
                best.z = oz + dz * t;
                best.nx = 0.0f; best.ny = 1.0f; best.nz = 0.0f;
                best.distance = t;
                best.entity_id = 0;
                best.surface = "terrain";
            }
        }
        return best;
    }

    bool SetTimeOfDay(float hour_0_24) {
        std::lock_guard<std::mutex> lk(mtx_);
        time_of_day_ = std::fmod(std::fmod(hour_0_24, 24.0f) + 24.0f, 24.0f);
        return true;
    }
    float GetTimeOfDay() { std::lock_guard<std::mutex> lk(mtx_); return time_of_day_; }
    bool FreezeTimeOfDay(bool freeze) { std::lock_guard<std::mutex> lk(mtx_); time_frozen_ = freeze; return true; }
    bool SetStormState(bool active, float intensity) {
        std::lock_guard<std::mutex> lk(mtx_);
        storm_override_ = active;
        storm_intensity_ = std::clamp(intensity, 0.0f, 1.0f);
        return true;
    }
    bool SetLocalGravity(float scale) {
        std::lock_guard<std::mutex> lk(mtx_);
        gravity_scale_ = std::clamp(scale, 0.05f, 5.0f);
        return true;
    }
    bool SetFogDensity(float density) {
        std::lock_guard<std::mutex> lk(mtx_);
        fog_density_ = std::clamp(density, 0.0f, 5.0f);
        return true;
    }

    // --- Phase 4: Base Building & Render Target Info ---
    std::vector<contract::BaseInfoV1> ListBases() {
        std::lock_guard<std::mutex> lk(mtx_);
        EnsureDefaultBaseLocked();
        std::vector<contract::BaseInfoV1> out;
        for (const auto& kv : bases_) {
            auto info = kv.second.info;
            info.part_count = static_cast<int32_t>(kv.second.parts.size());
            out.push_back(info);
        }
        return out;
    }

    contract::BasePowerStatsV1 GetBasePowerStats(const std::string& base_id) {
        std::lock_guard<std::mutex> lk(mtx_);
        EnsureDefaultBaseLocked();
        contract::BasePowerStatsV1 st{};
        auto it = bases_.find(base_id);
        if (it == bases_.end()) return st;
        st.valid = true;
        st.generated_kp = it->second.generated_kp;
        st.consumed_kp = it->second.consumed_kp;
        st.stored_kp = it->second.stored_kp;
        st.battery_capacity_kp = it->second.battery_capacity_kp;
        st.part_count = static_cast<int32_t>(it->second.parts.size());
        return st;
    }

    int32_t PlaceBasePart(const std::string& base_id, const std::string& part_id, float x, float y, float z, float yaw) {
        if (base_id.empty() || part_id.empty()) return 0;
        std::lock_guard<std::mutex> lk(mtx_);
        EnsureDefaultBaseLocked();
        auto it = bases_.find(base_id);
        if (it == bases_.end()) return 0;
        int32_t uid = ++next_part_uid_;
        it->second.parts.push_back(BasePartRecord{uid, part_id, x, y, z, yaw});
        if (part_id.find("SOLAR") != std::string::npos || part_id.find("GENERATOR") != std::string::npos) {
            it->second.generated_kp += 50.0f;
        } else {
            it->second.consumed_kp += 5.0f;
        }
        return uid;
    }

    bool RemoveBasePart(const std::string& base_id, int32_t part_uid) {
        std::lock_guard<std::mutex> lk(mtx_);
        auto it = bases_.find(base_id);
        if (it == bases_.end()) return false;
        auto& parts = it->second.parts;
        for (size_t i = 0; i < parts.size(); ++i) {
            if (parts[i].uid == part_uid) {
                parts.erase(parts.begin() + static_cast<ptrdiff_t>(i));
                return true;
            }
        }
        return false;
    }

private:
    ExpandedRuntime() = default;

    void EnsureXInputLoaded() {
        if (xinput_checked_) return;
        xinput_checked_ = true;
        HMODULE mod = LoadLibraryW(L"xinput1_4.dll");
        if (!mod) mod = LoadLibraryW(L"xinput9_1_0.dll");
        if (mod) {
            p_xinput_get_state_ = reinterpret_cast<fn_XInputGetState>(GetProcAddress(mod, "XInputGetState"));
        }
    }

    void EnsureDefaultInventoryLocked() {
        if (!inventories_.empty()) return;
        inventories_["exosuit"] = {
            {0, "FUEL1", "substance", 250, 9999, false},
            {1, "OXYGEN", "substance", 500, 9999, false},
            {2, "JET1", "technology", 1, 1, false},
        };
        inventories_["ship"] = {
            {0, "LAUNCHFUEL", "product", 4, 20, false},
            {1, "HYPERFUEL1", "product", 2, 20, false},
        };
    }

    void EnsureDefaultEntitiesLocked() {
        if (entities_initialized_) return;
        entities_initialized_ = true;
        entities_.push_back({1, "sentinel", "CORRUPTED_DRONE", "Sentinel Drone", 0.0f, 1.5f, 15.0f, 100.0f, 100.0f, 15.0f, true});
        entities_.push_back({2, "creature", "DIPLO_FOREST", "Wild Fauna", 12.0f, 0.0f, 20.0f, 80.0f, 80.0f, 23.3f, false});
    }

    void EnsureDefaultBaseLocked() {
        if (!bases_.empty()) return;
        BaseRecord b;
        b.info = {"base_home_01", "Orion Outpost", 0.0f, 0.0f, 0.0f, 1};
        b.parts.push_back({1, "BASE_FLAG", 0.0f, 0.0f, 0.0f, 0.0f});
        bases_[b.info.id] = b;
    }

    using fn_XInputGetState = uint32_t(WINAPI*)(uint32_t, void*);
    bool xinput_checked_ = false;
    fn_XInputGetState p_xinput_get_state_ = nullptr;

    std::mutex mtx_;
    std::unordered_map<std::string, std::array<float, 4>> uniforms_;
    float scroll_delta_ = 0.0f;
    float mouse_dx_ = 0.0f, mouse_dy_ = 0.0f;
    float last_mouse_x_ = 0.0f, last_mouse_y_ = 0.0f;
    bool has_last_mouse_ = false;
    std::unordered_set<std::string> blocked_actions_;

    contract::CameraSnapshotV1 camera_{};
    contract::TransformSnapshotV1 player_tf_{};
    std::vector<ToastNotification> notifications_;
    std::unordered_map<std::string, WaypointRecord> waypoints_;

    std::unordered_map<std::string, std::vector<contract::InventorySlotV1>> inventories_;
    std::unordered_set<std::string> recipes_;
    contract::ShipSnapshotV1 ship_{};
    contract::MultiToolSnapshotV1 multitool_{};
    contract::SaveMetadataV1 save_{};
    contract::MissionSnapshotV1 mission_{};

    bool entities_initialized_ = false;
    std::vector<contract::WorldEntityV1> entities_;
    int32_t next_spawn_id_ = 0;
    std::unordered_map<int32_t, SpawnedSceneRecord> spawned_scenes_;
    float time_of_day_ = 12.0f;
    bool time_frozen_ = false;
    bool storm_override_ = false;
    float storm_intensity_ = 0.0f;
    float gravity_scale_ = 1.0f;
    float fog_density_ = 1.0f;

    std::unordered_map<std::string, BaseRecord> bases_;
    int32_t next_part_uid_ = 1;
};

} // namespace orion::expanded
