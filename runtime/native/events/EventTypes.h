#pragma once
#include <cstdint>
#include <string>

namespace orion::events {

struct OrionEventRecord {
    uint64_t    sequence = 0;
    uint64_t    timestamp_ms = 0; // Monotonic GetTickCount64()
    std::string name;             // e.g. "UI_OPEN", "SHIP_MESH_REFRESH"
    std::string source;           // e.g. "native"
    std::string payload;          // e.g. "UI/PORTAL/PORTALPAGE.MBIN"
};

struct EventQueueStats {
    uint32_t queued = 0;
    uint64_t total_pushed = 0;
    uint64_t dropped = 0;
};

} // namespace orion::events
