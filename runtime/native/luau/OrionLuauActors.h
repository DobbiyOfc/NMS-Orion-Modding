#pragma once
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <string>
#include <unordered_map>
#include <vector>

namespace orion::luau {

struct ActorRecord {
    uint64_t id = 0;
    std::string owner_mod;
    std::string role = "droid"; // "droid" | "enemy" | "pet"
    std::string archetype_id;
    std::string name;
    std::string mode = "Follow";
    double x = 0.0, y = 0.0, z = 0.0;
    double hp = 100.0, max_hp = 100.0;
    double shield = 0.0, max_shield = 0.0;
    double trust = 0.0;
    std::string mood = "Calm";
    bool alive = true;
};

struct NearestActorResult {
    bool found = false;
    ActorRecord actor;
    double distance = 0.0;
};

// Native C++ 3D Actor & FSM manager shared across Luau mods.
class OrionLuauActors {
public:
    uint64_t Spawn(ActorRecord rec) {
        rec.id = ++next_id_;
        rec.alive = rec.hp > 0.0;
        actors_[rec.id] = rec;
        return rec.id;
    }

    bool Despawn(uint64_t id) {
        return actors_.erase(id) > 0;
    }

    void RemoveAllForMod(const std::string& mod_id) {
        for (auto it = actors_.begin(); it != actors_.end(); ) {
            if (it->second.owner_mod == mod_id) it = actors_.erase(it);
            else ++it;
        }
    }

    ActorRecord* Get(uint64_t id) {
        auto it = actors_.find(id);
        return it != actors_.end() ? &it->second : nullptr;
    }

    std::vector<ActorRecord> List(const std::string& role_filter = "") const {
        std::vector<ActorRecord> out;
        for (const auto& [_, a] : actors_) {
            if (!role_filter.empty() && a.role != role_filter) continue;
            out.push_back(a);
        }
        return out;
    }

    bool SetPosition(uint64_t id, double x, double y, double z) {
        auto* a = Get(id);
        if (!a) return false;
        a->x = x; a->y = y; a->z = z;
        return true;
    }

    bool SetMode(uint64_t id, const std::string& mode) {
        auto* a = Get(id);
        if (!a) return false;
        a->mode = mode;
        return true;
    }

    // Returns remaining HP; sets out_died = true if this hit killed the actor.
    double Damage(uint64_t id, double amount, bool& out_died) {
        out_died = false;
        auto* a = Get(id);
        if (!a || !a->alive) return 0.0;
        double dmg = amount > 0.0 ? amount : 0.0;
        if (a->shield > 0.0) {
            double absorbed = (std::min)(a->shield, dmg);
            a->shield -= absorbed;
            dmg -= absorbed;
        }
        a->hp = (std::max)(0.0, a->hp - dmg);
        if (a->hp <= 0.0) {
            a->alive = false;
            out_died = true;
        }
        return a->hp;
    }

    double Heal(uint64_t id, double amount) {
        auto* a = Get(id);
        if (!a || !a->alive) return 0.0;
        a->hp = (std::min)(a->max_hp, a->hp + (std::max)(0.0, amount));
        return a->hp;
    }

    double Feed(uint64_t id, double amount) {
        auto* a = Get(id);
        if (!a) return 0.0;
        a->trust = (std::min)(100.0, a->trust + (std::max)(0.0, amount));
        a->mood = "Happy";
        return a->trust;
    }

    NearestActorResult FindNearest(double x, double y, double z, double max_range, const std::string& role_filter = "") const {
        NearestActorResult res;
        double best_d2 = max_range * max_range;
        for (const auto& [_, a] : actors_) {
            if (!a.alive) continue;
            if (!role_filter.empty() && a.role != role_filter) continue;
            double dx = a.x - x, dy = a.y - y, dz = a.z - z;
            double d2 = dx * dx + dy * dy + dz * dz;
            if (d2 <= best_d2) {
                best_d2 = d2;
                res.found = true;
                res.actor = a;
                res.distance = std::sqrt(d2);
            }
        }
        return res;
    }

private:
    uint64_t next_id_ = 0;
    std::unordered_map<uint64_t, ActorRecord> actors_;
};

} // namespace orion::luau
