#include "native/core/InlineDetour.h"

#include <cstdint>
#include <cstdio>
#include <cstring>

namespace orion::core {

namespace {

struct DecodedInsn {
    uint8_t len = 0;
    bool has_rip_disp32 = false;
    uint8_t disp32_off = 0;
    bool is_rel32_call = false;
    bool is_rel32_jmp = false;
    bool is_short_branch = false;
};

static bool IsLegacyPrefix(uint8_t b) noexcept {
    switch (b) {
        case 0x26: case 0x2E: case 0x36: case 0x3E:
        case 0x64: case 0x65: case 0x66: case 0x67:
        case 0xF0: case 0xF2: case 0xF3:
            return true;
        default:
            return false;
    }
}

static bool OpcodeHasModRM(bool two_byte, uint8_t op) noexcept {
    if (!two_byte) {
        if (op < 0x40) return (op & 0x07) < 4;
        if (op >= 0x62 && op <= 0x63) return true;
        if (op == 0x69 || op == 0x6B) return true;
        if (op >= 0x80 && op <= 0x8F) return true;
        if (op == 0xC0 || op == 0xC1 || op == 0xC4 || op == 0xC5 || op == 0xC6 || op == 0xC7) return true;
        if (op >= 0xD0 && op <= 0xD3) return true;
        if (op >= 0xD8 && op <= 0xDF) return true;
        if (op == 0xF6 || op == 0xF7 || op == 0xFE || op == 0xFF) return true;
        return false;
    }
    // 0x0F two-byte opcodes commonly seen in x64 prologues
    if (op >= 0x10 && op <= 0x17) return true; // MOVUPS/MOVLPS/etc.
    if (op >= 0x18 && op <= 0x1F) return true; // PREFETCH / multi-byte NOP
    if (op >= 0x28 && op <= 0x2F) return true; // MOVAPS/UCOMISS/etc.
    if (op >= 0x40 && op <= 0x4F) return true; // CMOVcc
    if (op >= 0x50 && op <= 0x7F) return true; // SSE/AVX
    if (op >= 0x90 && op <= 0x9F) return true; // SETcc
    if (op == 0xA3 || op == 0xA4 || op == 0xA5 || op == 0xAB || op == 0xAC || op == 0xAD || op == 0xAF) return true;
    if (op >= 0xB0 && op <= 0xBF) return true; // MOVZX/MOVSX/BT/etc.
    return false;
}

static uint8_t OpcodeImmSize(bool two_byte, uint8_t op, uint8_t reg_field, bool rex_w, bool op_size_16) noexcept {
    if (!two_byte) {
        if (op < 0x40) {
            uint8_t low = op & 0x07;
            if (low == 4) return 1;
            if (low == 5) return op_size_16 ? 2 : 4;
            return 0;
        }
        if (op == 0x6A || op == 0xEB || (op >= 0x70 && op <= 0x7F) || (op >= 0xE0 && op <= 0xE3)) return 1;
        if (op == 0x68 || op == 0x69 || op == 0xE8 || op == 0xE9) return op_size_16 ? 2 : 4;
        if (op == 0x6B) return 1;
        if (op == 0x80 || op == 0x82 || op == 0x83 || op == 0xC0 || op == 0xC1 || op == 0xC6) return 1;
        if (op == 0x81 || op == 0xC7) return op_size_16 ? 2 : 4;
        if (op >= 0xB0 && op <= 0xB7) return 1;
        if (op >= 0xB8 && op <= 0xBF) return rex_w ? 8 : (op_size_16 ? 2 : 4);
        if (op == 0xC2) return 2;
        if (op == 0xF6 && reg_field == 0) return 1;
        if (op == 0xF7 && reg_field == 0) return op_size_16 ? 2 : 4;
        return 0;
    }
    if (op >= 0x80 && op <= 0x8F) return 4;
    if (op == 0xA4 || op == 0xAC || op == 0xBA) return 1;
    return 0;
}

static bool DecodeX64Insn(const uint8_t* code, size_t max_len, DecodedInsn& out) noexcept {
    out = {};
    size_t i = 0;
    bool op16 = false;
    while (i < max_len && IsLegacyPrefix(code[i])) {
        if (code[i] == 0x66) op16 = true;
        ++i;
    }
    bool rex_w = false;
    if (i < max_len && code[i] >= 0x40 && code[i] <= 0x4F) {
        rex_w = (code[i] & 0x08) != 0;
        ++i;
    }
    if (i >= max_len) return false;
    bool two_byte = false;
    uint8_t op = code[i++];
    if (op == 0x0F) {
        if (i >= max_len) return false;
        two_byte = true;
        op = code[i++];
        if (op == 0x38 || op == 0x3A) return false; // 3-byte opcodes not relocated
    }

    if (!two_byte) {
        if (op == 0xE8) out.is_rel32_call = true;
        else if (op == 0xE9) out.is_rel32_jmp = true;
        else if (op == 0xEB || (op >= 0x70 && op <= 0x7F) || (op >= 0xE0 && op <= 0xE3)) out.is_short_branch = true;
    } else if (op >= 0x80 && op <= 0x8F) {
        out.is_short_branch = true; // conditional rel32 Jcc not relocated in prologue
    }

    uint8_t reg_field = 0;
    if (OpcodeHasModRM(two_byte, op)) {
        if (i >= max_len) return false;
        uint8_t modrm = code[i++];
        uint8_t mod = (modrm >> 6) & 3;
        reg_field = (modrm >> 3) & 7;
        uint8_t rm = modrm & 7;
        if (mod != 3 && rm == 4) {
            if (i >= max_len) return false;
            uint8_t sib = code[i++];
            if (mod == 0 && (sib & 7) == 5) {
                if (i + 4 > max_len) return false;
                i += 4;
            }
        }
        if (mod == 0 && rm == 5) {
            if (i + 4 > max_len) return false;
            out.has_rip_disp32 = true;
            out.disp32_off = static_cast<uint8_t>(i);
            i += 4;
        } else if (mod == 1) {
            if (i + 1 > max_len) return false;
            i += 1;
        } else if (mod == 2) {
            if (i + 4 > max_len) return false;
            i += 4;
        }
    }

    uint8_t imm = OpcodeImmSize(two_byte, op, reg_field, rex_w, op16);
    if (i + imm > max_len) return false;
    i += imm;
    if (i == 0 || i > 15) return false;
    out.len = static_cast<uint8_t>(i);
    return true;
}

static bool FitsInt32(int64_t v) noexcept {
    return v >= INT32_MIN && v <= INT32_MAX;
}

static bool RelocateStolenBytes(
    uintptr_t src_addr,
    const uint8_t* src_bytes,
    size_t min_steal,
    uint8_t* tramp,
    size_t& out_steal_len,
    size_t& out_tramp_len) noexcept {
    size_t src_pos = 0;
    size_t dst_pos = 0;
    size_t slot_pos = 96; // absolute target slots at end of 128-byte trampoline

    while (src_pos < min_steal) {
        DecodedInsn insn{};
        if (!DecodeX64Insn(src_bytes + src_pos, 32 - src_pos, insn)) return false;
        if (insn.is_short_branch) return false;

        uintptr_t orig_ip = src_addr + src_pos;
        uintptr_t tramp_ip = reinterpret_cast<uintptr_t>(tramp) + dst_pos;

        if (insn.is_rel32_call || insn.is_rel32_jmp) {
            int32_t rel = 0;
            std::memcpy(&rel, src_bytes + src_pos + 1, 4);
            uintptr_t target = static_cast<uintptr_t>(static_cast<intptr_t>(orig_ip + insn.len) + rel);
            int64_t new_rel = static_cast<int64_t>(target) - static_cast<int64_t>(tramp_ip + insn.len);
            if (FitsInt32(new_rel)) {
                std::memcpy(tramp + dst_pos, src_bytes + src_pos, insn.len);
                int32_t r32 = static_cast<int32_t>(new_rel);
                std::memcpy(tramp + dst_pos + 1, &r32, 4);
                dst_pos += insn.len;
            } else {
                if (slot_pos + 8 > 128 || dst_pos + 6 > 96) return false;
                uint64_t abs64 = static_cast<uint64_t>(target);
                std::memcpy(tramp + slot_pos, &abs64, 8);
                int32_t slot_disp = static_cast<int32_t>(slot_pos - (dst_pos + 6));
                tramp[dst_pos + 0] = 0xFF;
                tramp[dst_pos + 1] = insn.is_rel32_call ? 0x15 : 0x25;
                std::memcpy(tramp + dst_pos + 2, &slot_disp, 4);
                dst_pos += 6;
                slot_pos += 8;
            }
        } else if (insn.has_rip_disp32) {
            int32_t disp = 0;
            std::memcpy(&disp, src_bytes + src_pos + insn.disp32_off, 4);
            uintptr_t target = static_cast<uintptr_t>(static_cast<intptr_t>(orig_ip + insn.len) + disp);
            int64_t new_disp = static_cast<int64_t>(target) - static_cast<int64_t>(tramp_ip + insn.len);
            if (!FitsInt32(new_disp)) return false;
            std::memcpy(tramp + dst_pos, src_bytes + src_pos, insn.len);
            int32_t d32 = static_cast<int32_t>(new_disp);
            std::memcpy(tramp + dst_pos + insn.disp32_off, &d32, 4);
            dst_pos += insn.len;
        } else {
            if (dst_pos + insn.len > 96) return false;
            std::memcpy(tramp + dst_pos, src_bytes + src_pos, insn.len);
            dst_pos += insn.len;
        }
        src_pos += insn.len;
        if (src_pos > 32) return false;
    }

    if (dst_pos + 14 > slot_pos) return false;
    out_steal_len = src_pos;
    out_tramp_len = dst_pos;
    return true;
}

} // namespace

bool TryResolveExistingHookTarget(uintptr_t target_addr, const uint8_t* bytes, uintptr_t& out_dest) {
    // MinHook / cyminhook (pyMHF) 5-byte relative JMP: E9 <rel32>
    if (bytes[0] == 0xE9) {
        int32_t rel = 0;
        std::memcpy(&rel, bytes + 1, sizeof(rel));
        out_dest = static_cast<uintptr_t>(static_cast<intptr_t>(target_addr + 5) + rel);
        return true;
    }
    // 14-byte absolute indirect JMP: FF 25 00 00 00 00 <abs64>
    if (bytes[0] == 0xFF && bytes[1] == 0x25) {
        int32_t disp = 0;
        std::memcpy(&disp, bytes + 2, sizeof(disp));
        if (disp == 0) {
            uint64_t dest = 0;
            std::memcpy(&dest, bytes + 6, sizeof(dest));
            out_dest = static_cast<uintptr_t>(dest);
            return true;
        }
    }
    return false;
}

bool IsOurDetourStillActive(const HookEntry& entry) {
    if (!entry.target || !entry.detour_fn) return false;
    if (entry.target[0] != 0xFF || entry.target[1] != 0x25) return false;
    uint32_t disp = 0;
    std::memcpy(&disp, entry.target + 2, sizeof(disp));
    if (disp != 0) return false;
    uint64_t dest = 0;
    std::memcpy(&dest, entry.target + 6, sizeof(dest));
    return dest == reinterpret_cast<uint64_t>(entry.detour_fn);
}

bool InstallDetour(uintptr_t target_addr, void* detour_fn, size_t steal_len, HookEntry& out, void** out_trampoline, DetourLogFn log_fn) {
    if (out.installed || steal_len < 14 || steal_len > 32) return false;
    out.target = reinterpret_cast<uint8_t*>(target_addr);
    out.detour_fn = detour_fn;
    out.patch_len = steal_len;
    out.chained_existing = false;
    std::memcpy(out.orig_bytes, out.target, steal_len);

    // Refuse to stomp unknown 2-byte short-jump hotpatch prologues
    if (out.orig_bytes[0] == 0xEB) {
        if (log_fn) log_fn("[COEXIST] Skipped detour on short-jump prologue (preserving external hook).");
        return false;
    }

    uint8_t* tramp = reinterpret_cast<uint8_t*>(
        VirtualAlloc(nullptr, 128, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE));
    if (!tramp) return false;

    uintptr_t existing_dest = 0;
    if (TryResolveExistingHookTarget(target_addr, out.orig_bytes, existing_dest)) {
        // Chain cleanly onto existing hook (pyMHF / MinHook / ReShade / another mod)
        tramp[0] = 0xFF;
        tramp[1] = 0x25;
        *reinterpret_cast<uint32_t*>(tramp + 2) = 0;
        *reinterpret_cast<uint64_t*>(tramp + 6) = existing_dest;
        out.chained_existing = true;
        out.patch_len = 14;
        if (log_fn) {
            char cbuf[160];
            std::snprintf(cbuf, sizeof(cbuf), "[COEXIST] Chained detour at 0x%llX onto existing hook -> 0x%llX",
                          static_cast<unsigned long long>(target_addr),
                          static_cast<unsigned long long>(existing_dest));
            log_fn(cbuf);
        }
    } else {
        uint8_t probe_bytes[32]{};
        std::memcpy(probe_bytes, out.target, sizeof(probe_bytes));
        size_t actual_steal = 0;
        size_t tramp_len = 0;
        if (!RelocateStolenBytes(target_addr, probe_bytes, steal_len, tramp, actual_steal, tramp_len)) {
            VirtualFree(tramp, 0, MEM_RELEASE);
            if (log_fn) log_fn("[DETOUR] Failed to decode/relocate x64 prologue instructions safely.");
            return false;
        }
        out.patch_len = actual_steal;
        std::memcpy(out.orig_bytes, out.target, actual_steal);
        tramp[tramp_len + 0] = 0xFF;
        tramp[tramp_len + 1] = 0x25;
        *reinterpret_cast<uint32_t*>(tramp + tramp_len + 2) = 0;
        *reinterpret_cast<uint64_t*>(tramp + tramp_len + 6) = target_addr + actual_steal;
    }

    DWORD old_prot = 0;
    if (!VirtualProtect(out.target, out.patch_len, PAGE_EXECUTE_READWRITE, &old_prot)) {
        VirtualFree(tramp, 0, MEM_RELEASE);
        return false;
    }

    out.target[0] = 0xFF;
    out.target[1] = 0x25;
    *reinterpret_cast<uint32_t*>(out.target + 2) = 0;
    *reinterpret_cast<uint64_t*>(out.target + 6) = reinterpret_cast<uint64_t>(detour_fn);
    for (size_t i = 14; i < out.patch_len; ++i) out.target[i] = 0x90;

    VirtualProtect(out.target, out.patch_len, old_prot, &old_prot);
    FlushInstructionCache(GetCurrentProcess(), out.target, out.patch_len);

    out.trampoline = tramp;
    out.installed = true;
    *out_trampoline = tramp;
    return true;
}

void RemoveDetour(HookEntry& entry, DetourLogFn log_fn) {
    if (!entry.installed) return;
    // Coexistence guard: only restore bytes if another mod did NOT chain on top of us
    if (IsOurDetourStillActive(entry)) {
        DWORD old_prot = 0;
        if (VirtualProtect(entry.target, entry.patch_len, PAGE_EXECUTE_READWRITE, &old_prot)) {
            std::memcpy(entry.target, entry.orig_bytes, entry.patch_len);
            VirtualProtect(entry.target, entry.patch_len, old_prot, &old_prot);
            FlushInstructionCache(GetCurrentProcess(), entry.target, entry.patch_len);
        }
        // Retire trampoline instead of immediate VirtualFree while game threads may be inside it.
        entry.trampoline = nullptr;
    } else {
        if (log_fn) log_fn("[COEXIST] Preserving external hook chained on top of Orion detour during unload.");
    }
    entry.installed = false;
}

} // namespace orion::core
