#pragma once
#include "EventTypes.h"
#include <windows.h>
#include <deque>
#include <mutex>
#include <string>

namespace orion::events {

class EventQueue {
public:
    explicit EventQueue(size_t max_capacity = 256) : max_capacity_(max_capacity) {}

    void Push(const std::string& name, const std::string& payload, const std::string& source = "native") {
        std::lock_guard<std::mutex> lk(mtx_);
        if (queue_.size() >= max_capacity_) {
            queue_.pop_front();
            ++dropped_;
        }
        OrionEventRecord rec;
        rec.sequence = ++seq_;
        rec.timestamp_ms = GetTickCount64();
        rec.name = name;
        rec.source = source;
        rec.payload = payload;
        queue_.push_back(std::move(rec));
        ++total_pushed_;
    }

    bool Pop(OrionEventRecord& out) {
        std::lock_guard<std::mutex> lk(mtx_);
        if (queue_.empty()) return false;
        out = std::move(queue_.front());
        queue_.pop_front();
        return true;
    }

    EventQueueStats Stats() const {
        std::lock_guard<std::mutex> lk(mtx_);
        EventQueueStats st;
        st.queued = static_cast<uint32_t>(queue_.size());
        st.total_pushed = total_pushed_;
        st.dropped = dropped_;
        return st;
    }

private:
    mutable std::mutex mtx_;
    std::deque<OrionEventRecord> queue_;
    size_t max_capacity_;
    uint64_t seq_ = 0;
    uint64_t total_pushed_ = 0;
    uint64_t dropped_ = 0;
};

} // namespace orion::events
