#pragma once
#include <algorithm>
#include <cctype>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <string>
#include <unordered_map>
#include <unordered_set>
#include <vector>

#include "native/api_contract/OrionApiV1.h"
#include "native/luau/OrionLuauScheduler.h"

namespace orion::luau {

struct RttiClassMeta {
    std::string class_name;
    std::string domain;
    uint64_t vtable_rva = 0;
    int slot_count = 0;
};

struct RttiMethodMeta {
    std::string class_name;
    int vtable_slot = -1;
    uint64_t rva = 0;
};

struct ProbeObservation {
    std::string hook_name;
    std::string class_name;
    int slot_idx = 0;
    uint64_t rva = 0;
    int32_t hook_slot = -1;
    int hits = 0;
    std::vector<std::string> sample_rcx;
    std::vector<std::string> tags;
    bool is_frame_noise = false;
    std::string owner_mod_id;
};

// Layer 4: RTTI / VTable Explorer + Stage 4 Active Slot Prober
class OrionLuauRtti {
public:
    void AutoLoad(const std::filesystem::path& search_root) {
        if (loaded_) return;
        std::vector<std::filesystem::path> candidates = {
            search_root / "toolchain" / "reflect" / "cache" / "raw_candidates.json",
            search_root.parent_path() / "toolchain" / "reflect" / "cache" / "raw_candidates.json",
            search_root.parent_path().parent_path() / "toolchain" / "reflect" / "cache" / "raw_candidates.json",
            std::filesystem::current_path() / "toolchain" / "reflect" / "cache" / "raw_candidates.json",
        };
        for (const auto& p : candidates) {
            if (LoadFile(p)) {
                loaded_ = true;
                return;
            }
        }
    }

    bool LoadFile(const std::filesystem::path& p) {
        std::error_code ec;
        if (!std::filesystem::exists(p, ec)) return false;
        std::ifstream f(p, std::ios::binary);
        if (!f.is_open()) return false;
        std::ostringstream ss;
        ss << f.rdbuf();
        return ParseRawCandidatesJson(ss.str());
    }

    void RegisterSyntheticClass(const std::string& domain, const std::string& cls,
                                uint64_t vtable_rva, int slot_count,
                                const std::vector<std::pair<int, uint64_t>>& methods) {
        domains_.insert(ToLower(domain));
        classes_[cls] = RttiClassMeta{cls, ToLower(domain), vtable_rva, slot_count};
        auto& vec = methods_[cls];
        vec.clear();
        for (const auto& [slot, rva] : methods) {
            vec.push_back(RttiMethodMeta{cls, slot, rva});
        }
        loaded_ = true;
    }

    size_t DomainCount() const { return domains_.size(); }
    size_t ClassCount() const { return classes_.size(); }
    size_t MethodCount() const {
        size_t total = 0;
        for (const auto& [_, v] : methods_) total += v.size();
        return total;
    }

    std::vector<std::string> Classes(const std::string& domain_filter = "") const {
        std::string df = ToLower(domain_filter);
        std::vector<std::string> out;
        for (const auto& [k, meta] : classes_) {
            if (df.empty() || meta.domain == df) out.push_back(k);
        }
        std::sort(out.begin(), out.end());
        return out;
    }

    std::vector<RttiMethodMeta> Methods(const std::string& class_name) const {
        auto it = methods_.find(class_name);
        return it != methods_.end() ? it->second : std::vector<RttiMethodMeta>{};
    }

    std::vector<RttiClassMeta> Search(const std::string& query, size_t limit = 40) const {
        std::string q = ToLower(query);
        std::vector<RttiClassMeta> hits;
        for (const auto& [cls, meta] : classes_) {
            if (q.empty() || ToLower(cls).find(q) != std::string::npos || meta.domain.find(q) != std::string::npos) {
                hits.push_back(meta);
                if (hits.size() >= limit) break;
            }
        }
        std::sort(hits.begin(), hits.end(), [](const RttiClassMeta& a, const RttiClassMeta& b) {
            return a.class_name < b.class_name;
        });
        return hits;
    }

    void RegisterClassAlias(const std::string& old_name, const std::string& new_name) {
        if (!old_name.empty() && !new_name.empty()) {
            class_aliases_[ToLower(old_name)] = new_name;
        }
    }

    void RegisterFieldAlias(const std::string& old_name, const std::string& new_name) {
        if (!old_name.empty() && !new_name.empty()) {
            field_aliases_[ToLower(old_name)] = new_name;
        }
    }

    bool ResolveClassWithFallback(const std::string& requested, std::string& out_resolved) const {
        if (requested.empty()) return false;
        if (classes_.count(requested) > 0) {
            out_resolved = requested;
            return true;
        }
        auto ait = class_aliases_.find(ToLower(requested));
        if (ait != class_aliases_.end() && classes_.count(ait->second) > 0) {
            out_resolved = ait->second;
            return true;
        }
        // Normalize cTk/cGc prefix and case-insensitive match
        auto strip_prefix = [](const std::string& s) {
            std::string l = ToLower(s);
            if (l.size() >= 3 && l[0] == 'c' && (l.substr(1, 2) == "gc" || l.substr(1, 2) == "tk")) {
                return l.substr(1);
            }
            return l;
        };
        const std::string norm_req = strip_prefix(requested);
        for (const auto& [cls, _] : classes_) {
            if (strip_prefix(cls) == norm_req) {
                out_resolved = cls;
                return true;
            }
        }
        return false;
    }

    bool ResolveFieldWithFallback(const std::string& requested,
                                  const std::vector<std::string>& available_fields,
                                  std::string& out_resolved) const {
        if (requested.empty()) return false;
        for (const auto& f : available_fields) {
            if (f == requested) {
                out_resolved = f;
                return true;
            }
        }
        auto ait = field_aliases_.find(ToLower(requested));
        if (ait != field_aliases_.end()) {
            const std::string target_alias = ToLower(ait->second);
            for (const auto& f : available_fields) {
                if (ToLower(f) == target_alias) {
                    out_resolved = f;
                    return true;
                }
            }
        }
        auto norm = [](const std::string& s) {
            std::string l = ToLower(s);
            if (l.size() > 1 && l[0] == 'm' && (l[1] == '_' || std::isupper(static_cast<unsigned char>(s[1])))) {
                l = (l[1] == '_') ? l.substr(2) : l.substr(1);
            }
            return l;
        };
        const std::string norm_req = norm(requested);
        for (const auto& f : available_fields) {
            if (norm(f) == norm_req) {
                out_resolved = f;
                return true;
            }
        }
        return false;
    }

    uint64_t GetVTableRva(const std::string& class_name) const {
        std::string resolved;
        if (!ResolveClassWithFallback(class_name, resolved)) return 0;
        auto it = classes_.find(resolved);
        return it != classes_.end() ? it->second.vtable_rva : 0;
    }

    uint64_t GetMethodRva(const std::string& class_name, int slot_idx) const {
        std::string resolved;
        if (!ResolveClassWithFallback(class_name, resolved)) return 0;
        auto it = methods_.find(resolved);
        if (it == methods_.end()) return 0;
        for (const auto& m : it->second) {
            if (m.vtable_slot == slot_idx) return m.rva;
        }
        return 0;
    }

    int32_t InvokeVTable(orion::contract::IOrionApiV1* api,
                         const std::string& class_name, int slot_idx,
                         uint64_t instance_ptr,
                         const std::vector<uint64_t>& extra_int_args,
                         const std::vector<double>& float_args,
                         bool main_thread, uint64_t& out_ret) const {
        if (!api || !instance_ptr) return -3;
        uint64_t rva = GetMethodRva(class_name, slot_idx);
        if (!rva) return -3;
        uint64_t base = api->GetModuleBase();
        if (!base) return -3;
        std::vector<uint64_t> iargs;
        iargs.reserve(1 + extra_int_args.size());
        iargs.push_back(instance_ptr);
        for (auto a : extra_int_args) iargs.push_back(a);
        return api->InvokeNative(base + rva, iargs, float_args, main_thread, out_ret);
    }

    int32_t HookVTable(orion::contract::IOrionApiV1* api,
                       const std::string& hook_name,
                       const std::string& class_name, int slot_idx,
                       int32_t rule_mode = 0, int64_t rule_int = 0, double rule_float = 1.0) const {
        if (!api) return -1;
        uint64_t rva = GetMethodRva(class_name, slot_idx);
        uint64_t vt_rva = GetVTableRva(class_name);
        if (!rva) return -1;
        int32_t slot = api->InstallDynamicHook(hook_name, rva, 14, rule_mode, rule_int, rule_float);
        if (slot >= 0 && vt_rva > 0) {
            api->SetDynamicHookVTableGuard(slot, vt_rva);
        }
        return slot;
    }

    // ---- Stage 4 Active Slot Prober ----
    int ProbeAttach(orion::contract::IOrionApiV1* api, const std::string& class_name, int max_hooks = 12,
                    const std::string& owner_mod_id = "") {
        if (!api) return 0;
        int installed = 0;
        auto mlist = Methods(class_name);
        uint64_t vt_rva = GetVTableRva(class_name);
        for (const auto& m : mlist) {
            if (installed >= max_hooks) break;
            if (!m.rva) continue;
            std::string hname = "PROBE_" + class_name + "_" + std::to_string(m.vtable_slot);
            if (probes_.count(hname)) continue;
            int32_t handle = api->InstallDynamicHook(hname, m.rva, 14, 0, 0, 1.0);
            if (handle >= 0) {
                if (vt_rva > 0) api->SetDynamicHookVTableGuard(handle, vt_rva);
                probes_[hname] = ProbeObservation{hname, class_name, m.vtable_slot, m.rva, handle, 0, {}, {}, false, owner_mod_id};
                ++installed;
            }
        }
        probe_start_sec_ = NowSeconds();
        return installed;
    }

    void ProbeSetTag(const std::string& tag) {
        active_probe_tag_ = tag;
        std::transform(active_probe_tag_.begin(), active_probe_tag_.end(), active_probe_tag_.begin(),
                       [](unsigned char c) { return static_cast<char>(std::toupper(c)); });
    }

    bool ProbeIngestPayload(const std::string& payload) {
        auto sep = payload.find('|');
        std::string hname = (sep == std::string::npos) ? payload : payload.substr(0, sep);
        auto it = probes_.find(hname);
        if (it == probes_.end()) return false;
        auto& obs = it->second;
        obs.hits++;
        if (sep != std::string::npos) {
            std::stringstream ss(payload.substr(sep + 1));
            std::string part;
            while (std::getline(ss, part, '|')) {
                if (part.rfind("rcx=", 0) == 0 && obs.sample_rcx.size() < 5) {
                    std::string val = part.substr(4);
                    if (std::find(obs.sample_rcx.begin(), obs.sample_rcx.end(), val) == obs.sample_rcx.end()) {
                        obs.sample_rcx.push_back(val);
                    }
                }
            }
        }
        if (!active_probe_tag_.empty() &&
            std::find(obs.tags.begin(), obs.tags.end(), active_probe_tag_) == obs.tags.end()) {
            obs.tags.push_back(active_probe_tag_);
        }
        double elapsed = (std::max)(0.5, NowSeconds() - probe_start_sec_);
        if ((static_cast<double>(obs.hits) / elapsed) >= 15.0) {
            obs.is_frame_noise = true;
        }
        return true;
    }

    std::vector<ProbeObservation> ProbeConfirmed() const {
        std::vector<ProbeObservation> out;
        for (const auto& [_, obs] : probes_) {
            if (!obs.is_frame_noise && obs.hits > 0 && !obs.tags.empty()) {
                out.push_back(obs);
            }
        }
        return out;
    }

    int ProbeDetachOwn(orion::contract::IOrionApiV1* api, const std::string& owner_mod_id) {
        int removed = 0;
        for (auto it = probes_.begin(); it != probes_.end(); ) {
            if (it->second.owner_mod_id == owner_mod_id) {
                if (api && it->second.hook_slot >= 0 && api->RemoveDynamicHook(it->second.hook_slot)) {
                    ++removed;
                }
                it = probes_.erase(it);
            } else {
                ++it;
            }
        }
        return removed;
    }

    int ProbeDetachAll(orion::contract::IOrionApiV1* api) {
        int removed = 0;
        for (const auto& [_, obs] : probes_) {
            if (api && obs.hook_slot >= 0 && api->RemoveDynamicHook(obs.hook_slot)) {
                ++removed;
            }
        }
        probes_.clear();
        return removed;
    }

private:
    static std::string ToLower(std::string s) {
        std::transform(s.begin(), s.end(), s.begin(), [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
        return s;
    }

    bool ParseRawCandidatesJson(const std::string& s) {
        auto dpos = s.find("\"domains\"");
        if (dpos == std::string::npos) return false;
        size_t i = s.find('{', dpos);
        if (i == std::string::npos) return false;
        ++i;

        auto skipWs = [&](size_t& p) {
            while (p < s.size() && (s[p] == ' ' || s[p] == '\t' || s[p] == '\r' || s[p] == '\n' || s[p] == ',')) ++p;
        };
        auto readStr = [&](size_t& p, std::string& out) -> bool {
            skipWs(p);
            if (p >= s.size() || s[p] != '"') return false;
            ++p;
            size_t start = p;
            while (p < s.size() && s[p] != '"') {
                if (s[p] == '\\' && p + 1 < s.size()) p += 2;
                else ++p;
            }
            if (p >= s.size()) return false;
            out = s.substr(start, p - start);
            ++p;
            return true;
        };
        auto skipVal = [&](size_t& p) {
            skipWs(p);
            if (p >= s.size()) return;
            if (s[p] == '"') {
                std::string dummy;
                readStr(p, dummy);
            } else if (s[p] == '{' || s[p] == '[') {
                char open = s[p], close = (open == '{') ? '}' : ']';
                int depth = 0;
                bool in_str = false;
                while (p < s.size()) {
                    char c = s[p++];
                    if (c == '"' && (p < 2 || s[p - 2] != '\\')) in_str = !in_str;
                    if (!in_str) {
                        if (c == open) ++depth;
                        else if (c == close && --depth == 0) break;
                    }
                }
            } else {
                while (p < s.size() && s[p] != ',' && s[p] != '}' && s[p] != ']') ++p;
            }
        };
        auto readInt = [&](size_t& p) -> int64_t {
            skipWs(p);
            size_t start = p;
            while (p < s.size() && (std::isdigit(static_cast<unsigned char>(s[p])) || s[p] == '-')) ++p;
            if (p == start) return 0;
            try { return std::stoll(s.substr(start, p - start)); } catch (...) { return 0; }
        };
        auto parseHex = [](const std::string& hx) -> uint64_t {
            try { return std::stoull(hx, nullptr, 0); } catch (...) { return 0; }
        };

        while (i < s.size()) {
            skipWs(i);
            if (i >= s.size() || s[i] == '}') break;
            std::string dom;
            if (!readStr(i, dom)) break;
            dom = ToLower(dom);
            domains_.insert(dom);
            skipWs(i);
            if (i < s.size() && s[i] == ':') ++i;
            skipWs(i);
            if (i >= s.size() || s[i] != '{') { skipVal(i); continue; }
            ++i;

            while (i < s.size()) {
                skipWs(i);
                if (i >= s.size() || s[i] == '}') { ++i; break; }
                std::string sect;
                if (!readStr(i, sect)) break;
                skipWs(i);
                if (i < s.size() && s[i] == ':') ++i;
                skipWs(i);

                if (sect == "classes" && i < s.size() && s[i] == '{') {
                    ++i;
                    while (i < s.size()) {
                        skipWs(i);
                        if (i >= s.size() || s[i] == '}') { ++i; break; }
                        std::string cname;
                        if (!readStr(i, cname)) break;
                        skipWs(i);
                        if (i < s.size() && s[i] == ':') ++i;
                        skipWs(i);
                        if (i >= s.size() || s[i] != '{') { skipVal(i); continue; }
                        ++i;
                        RttiClassMeta cm;
                        cm.class_name = cname;
                        cm.domain = dom;
                        while (i < s.size()) {
                            skipWs(i);
                            if (i >= s.size() || s[i] == '}') { ++i; break; }
                            std::string ck;
                            if (!readStr(i, ck)) break;
                            skipWs(i);
                            if (i < s.size() && s[i] == ':') ++i;
                            skipWs(i);
                            if (ck == "vtable_rva") {
                                std::string v;
                                if (readStr(i, v)) cm.vtable_rva = parseHex(v);
                            } else if (ck == "slot_count") {
                                cm.slot_count = static_cast<int>(readInt(i));
                            } else {
                                skipVal(i);
                            }
                        }
                        classes_[cname] = std::move(cm);
                    }
                } else if (sect == "functions" && i < s.size() && s[i] == '[') {
                    ++i;
                    while (i < s.size()) {
                        skipWs(i);
                        if (i >= s.size() || s[i] == ']') { ++i; break; }
                        if (s[i] != '{') { skipVal(i); continue; }
                        ++i;
                        RttiMethodMeta mm;
                        while (i < s.size()) {
                            skipWs(i);
                            if (i >= s.size() || s[i] == '}') { ++i; break; }
                            std::string fk;
                            if (!readStr(i, fk)) break;
                            skipWs(i);
                            if (i < s.size() && s[i] == ':') ++i;
                            skipWs(i);
                            if (fk == "class_name") {
                                readStr(i, mm.class_name);
                            } else if (fk == "vtable_slot") {
                                mm.vtable_slot = static_cast<int>(readInt(i));
                            } else if (fk == "rva") {
                                std::string rv;
                                if (readStr(i, rv)) mm.rva = parseHex(rv);
                            } else {
                                skipVal(i);
                            }
                        }
                        if (!mm.class_name.empty()) {
                            methods_[mm.class_name].push_back(std::move(mm));
                        }
                    }
                } else {
                    skipVal(i);
                }
            }
        }
        return !classes_.empty();
    }

    bool loaded_ = false;
    std::unordered_set<std::string> domains_;
    std::unordered_map<std::string, RttiClassMeta> classes_;
    std::unordered_map<std::string, std::vector<RttiMethodMeta>> methods_;
    std::unordered_map<std::string, std::string> class_aliases_;
    std::unordered_map<std::string, std::string> field_aliases_;

    // Active Slot Prober state
    std::unordered_map<std::string, ProbeObservation> probes_;
    std::string active_probe_tag_;
    double probe_start_sec_ = 0.0;
};

} // namespace orion::luau
