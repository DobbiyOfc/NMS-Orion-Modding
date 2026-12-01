#pragma once

#include <cstddef>
#include <cstdint>
#include <string>
#include <vector>

#if defined(_MSC_VER)
#pragma warning(push, 0)
#endif
#include "third_party/nlohmann/json.hpp"
#if defined(_MSC_VER)
#pragma warning(pop)
#endif

namespace orion::luau {

namespace detail {

class StrictJsonSax {
public:
    explicit StrictJsonSax(int max_depth) : max_depth_(max_depth) {}

    bool null() { return EmitValue(nlohmann::json(nullptr)); }
    bool boolean(bool val) { return EmitValue(nlohmann::json(val)); }
    bool number_integer(nlohmann::json::number_integer_t val) { return EmitValue(nlohmann::json(val)); }
    bool number_unsigned(nlohmann::json::number_unsigned_t val) { return EmitValue(nlohmann::json(val)); }
    bool number_float(nlohmann::json::number_float_t val, const nlohmann::json::string_t&) {
        return EmitValue(nlohmann::json(val));
    }
    bool string(nlohmann::json::string_t& val) { return EmitValue(nlohmann::json(val)); }
    bool binary(nlohmann::json::binary_t&) {
        err_ = "Unexpected binary token in JSON";
        return false;
    }

    bool start_object(std::size_t) {
        if (static_cast<int>(frames_.size()) + 1 > max_depth_) {
            err_ = "JSON nesting depth exceeds maximum (" + std::to_string(max_depth_) + ")";
            return false;
        }
        frames_.push_back(Frame{nlohmann::json::object(), "", false});
        return true;
    }

    bool key(nlohmann::json::string_t& val) {
        if (frames_.empty() || !frames_.back().value.is_object()) {
            err_ = "Unexpected JSON key outside object";
            return false;
        }
        if (frames_.back().value.contains(val)) {
            err_ = "Duplicate JSON key: " + val;
            return false;
        }
        frames_.back().pending_key = val;
        frames_.back().has_key = true;
        return true;
    }

    bool end_object() {
        if (frames_.empty() || !frames_.back().value.is_object()) {
            err_ = "Mismatched JSON object end";
            return false;
        }
        nlohmann::json obj = std::move(frames_.back().value);
        frames_.pop_back();
        return EmitValue(std::move(obj));
    }

    bool start_array(std::size_t) {
        if (static_cast<int>(frames_.size()) + 1 > max_depth_) {
            err_ = "JSON nesting depth exceeds maximum (" + std::to_string(max_depth_) + ")";
            return false;
        }
        frames_.push_back(Frame{nlohmann::json::array(), "", false});
        return true;
    }

    bool end_array() {
        if (frames_.empty() || !frames_.back().value.is_array()) {
            err_ = "Mismatched JSON array end";
            return false;
        }
        nlohmann::json arr = std::move(frames_.back().value);
        frames_.pop_back();
        return EmitValue(std::move(arr));
    }

    bool parse_error(std::size_t position, const std::string&, const nlohmann::detail::exception& ex) {
        err_ = "JSON parse error at byte " + std::to_string(position) + ": " + ex.what();
        return false;
    }

    bool HasRoot() const noexcept { return has_root_ && frames_.empty(); }
    nlohmann::json TakeRoot() { return std::move(root_); }
    const std::string& Error() const noexcept { return err_; }

private:
    struct Frame {
        nlohmann::json value;
        std::string pending_key;
        bool has_key = false;
    };

    bool EmitValue(nlohmann::json&& val) {
        if (frames_.empty()) {
            if (has_root_) {
                err_ = "Multiple root JSON values";
                return false;
            }
            root_ = std::move(val);
            has_root_ = true;
            return true;
        }
        auto& top = frames_.back();
        if (top.value.is_array()) {
            top.value.push_back(std::move(val));
            return true;
        }
        if (top.value.is_object()) {
            if (!top.has_key) {
                err_ = "Missing JSON object key";
                return false;
            }
            top.value.emplace(std::move(top.pending_key), std::move(val));
            top.has_key = false;
            return true;
        }
        err_ = "Invalid JSON parser state";
        return false;
    }

    int max_depth_;
    std::vector<Frame> frames_;
    nlohmann::json root_;
    bool has_root_ = false;
    std::string err_;
};

} // namespace detail

inline bool StrictParseJson(const std::string& input, nlohmann::json& out, std::string& err, int max_depth = 64) {
    err.clear();
    if (max_depth <= 0) max_depth = 1;
    detail::StrictJsonSax sax(max_depth);
    bool ok = nlohmann::json::sax_parse(input, &sax, nlohmann::json::input_format_t::json, true, false);
    if (!ok || !sax.HasRoot()) {
        err = sax.Error().empty() ? "Malformed or incomplete JSON" : sax.Error();
        return false;
    }
    out = sax.TakeRoot();
    return true;
}

} // namespace orion::luau
