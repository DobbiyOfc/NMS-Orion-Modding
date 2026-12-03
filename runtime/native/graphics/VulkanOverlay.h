#pragma once
// ============================================================================
// OrionCore Native Graphics: Vulkan Present Hook & Immediate-Mode 2D Overlay
// Standalone Vulkan overlay without external UI/SDK dependencies.
// - Hooks vulkan-1.dll!vkQueuePresentKHR for frame pacing & FPS telemetry.
// - Renders thread-safe immediate-mode 2D HUD command buffers (Rect / Text)
//   for ALL Luau mods via a click-through, per-pixel alpha Win32 DWM layered
//   overlay window pinned to No Man's Sky's client viewport.
// ============================================================================

#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <algorithm>
#include <atomic>
#include <chrono>
#include <cstdint>
#include <cstring>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

namespace orion::graphics {

using VkQueue = void*;
using VkResultOverlay = int32_t;

using PFN_vkQueuePresentKHR = VkResultOverlay(__stdcall*)(
    VkQueue queue,
    const void* pPresentInfo
);

enum OverlayCmdKind : int32_t {
    OVERLAY_CMD_RECT = 1,
    OVERLAY_CMD_TEXT = 2,
};

struct OverlayDrawCmd {
    int32_t kind;
    float x;
    float y;
    float w;
    float h;
    uint32_t rgba;
    char text[256];
};

struct VulkanOverlayStats {
    int32_t  hook_installed;
    int32_t  visible;
    uint64_t present_count;
    uint32_t active_commands;
    float    fps;
};

class VulkanOverlayHook {
public:
    static VulkanOverlayHook& Instance() noexcept {
        static VulkanOverlayHook inst;
        return inst;
    }

    ~VulkanOverlayHook() {
        // Never block with .join() inside a function-local static destructor (runs under Loader Lock).
        overlay_stop_.store(true);
        if (overlay_thread_.joinable()) {
            overlay_thread_.detach();
        }
    }

    void SetVisible(bool v) noexcept {
        bool prev = visible_.exchange(v);
        if (v) {
            EnsureOverlayWindow();
        }
        if (prev != v) {
            revision_.fetch_add(1, std::memory_order_release);
        }
    }

    bool IsVisible() const noexcept {
        return visible_.load();
    }

    void BeginFrame() noexcept {
        std::lock_guard<std::mutex> lk(mtx_);
        staging_.clear();
    }

    bool DrawRect(float x, float y, float w, float h, uint32_t rgba) noexcept {
        std::lock_guard<std::mutex> lk(mtx_);
        if (staging_.size() >= 1024) return false;
        OverlayDrawCmd cmd{};
        cmd.kind = OVERLAY_CMD_RECT;
        cmd.x = x;
        cmd.y = y;
        cmd.w = w;
        cmd.h = h;
        cmd.rgba = rgba;
        staging_.push_back(cmd);
        return true;
    }

    bool DrawText(float x, float y, uint32_t rgba, const char* text) noexcept {
        if (!text) return false;
        std::lock_guard<std::mutex> lk(mtx_);
        if (staging_.size() >= 1024) return false;
        OverlayDrawCmd cmd{};
        cmd.kind = OVERLAY_CMD_TEXT;
        cmd.x = x;
        cmd.y = y;
        cmd.rgba = rgba;
        std::strncpy(cmd.text, text, sizeof(cmd.text) - 1);
        cmd.text[sizeof(cmd.text) - 1] = '\0';
        staging_.push_back(cmd);
        return true;
    }

    uint32_t EndFrame() noexcept {
        uint32_t count = 0;
        bool changed = false;
        {
            std::lock_guard<std::mutex> lk(mtx_);
            if (active_.size() != staging_.size()) {
                changed = true;
            } else {
                for (size_t i = 0; i < active_.size(); ++i) {
                    const auto& a = active_[i];
                    const auto& b = staging_[i];
                    if (a.kind != b.kind || a.x != b.x || a.y != b.y ||
                        a.w != b.w || a.h != b.h || a.rgba != b.rgba ||
                        std::strncmp(a.text, b.text, sizeof(a.text)) != 0) {
                        changed = true;
                        break;
                    }
                }
            }
            if (changed) {
                active_ = staging_;
            }
            count = static_cast<uint32_t>(active_.size());
        }
        if (count > 0 && visible_.load()) {
            EnsureOverlayWindow();
        }
        if (changed) {
            revision_.fetch_add(1, std::memory_order_release);
        }
        return count;
    }

    uint32_t GetActiveCommandCount() noexcept {
        std::lock_guard<std::mutex> lk(mtx_);
        return static_cast<uint32_t>(active_.size());
    }

    bool GetActiveCommand(uint32_t index, OverlayDrawCmd* out_cmd) noexcept {
        if (!out_cmd) return false;
        std::lock_guard<std::mutex> lk(mtx_);
        if (index >= active_.size()) return false;
        *out_cmd = active_[index];
        return true;
    }

    VulkanOverlayStats GetStats() noexcept {
        std::lock_guard<std::mutex> lk(mtx_);
        VulkanOverlayStats s{};
        s.hook_installed = installed_.load() ? 1 : 0;
        s.visible = visible_.load() ? 1 : 0;
        s.present_count = present_count_.load();
        s.active_commands = static_cast<uint32_t>(active_.size());
        s.fps = fps_.load();
        return s;
    }

    // Installs a safe x64 detour on vulkan-1.dll!vkQueuePresentKHR.
    // Resolves E9/FF25 thunks before patching and refuses 0xEB short-jump prologues.
    // Returns 0 on success, 1 if already installed, negative on error.
    int32_t Install() noexcept {
        if (installed_.load()) return 1;
        HMODULE hVk = GetModuleHandleA("vulkan-1.dll");
        if (!hVk) return -1;
        void* target = reinterpret_cast<void*>(GetProcAddress(hVk, "vkQueuePresentKHR"));
        if (!target) return -2;

        const auto* bytes = reinterpret_cast<const uint8_t*>(target);
        if (bytes[0] == 0xEB) return -5; // Refuse short-jump hotpatch prologue

        std::memcpy(orig_bytes_, target, 14);

        void* resolved_orig = nullptr;
        uint8_t* tramp = nullptr;

        if (bytes[0] == 0xE9) {
            int32_t rel = 0;
            std::memcpy(&rel, bytes + 1, 4);
            resolved_orig = reinterpret_cast<uint8_t*>(target) + 5 + rel;
        } else if (bytes[0] == 0xFF && bytes[1] == 0x25) {
            int32_t rel = 0;
            std::memcpy(&rel, bytes + 2, 4);
            void* const* slot = reinterpret_cast<void* const*>(reinterpret_cast<uint8_t*>(target) + 6 + rel);
            resolved_orig = *slot;
        } else {
            tramp = static_cast<uint8_t*>(
                VirtualAlloc(nullptr, 64, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE)
            );
            if (!tramp) return -3;

            std::memcpy(tramp, target, 14);
            uint64_t back_addr = reinterpret_cast<uint64_t>(target) + 14;
            tramp[14] = 0xFF;
            tramp[15] = 0x25;
            uint32_t zero = 0;
            std::memcpy(tramp + 16, &zero, 4);
            std::memcpy(tramp + 20, &back_addr, 8);
            resolved_orig = tramp;
        }

        orig_fn_ = reinterpret_cast<PFN_vkQueuePresentKHR>(resolved_orig);
        target_addr_ = target;
        trampoline_ = tramp;

        uint8_t patch[14]{};
        uint32_t zero = 0;
        uint64_t hook_addr = reinterpret_cast<uint64_t>(&HookedQueuePresentKHR);
        patch[0] = 0xFF;
        patch[1] = 0x25;
        std::memcpy(patch + 2, &zero, 4);
        std::memcpy(patch + 6, &hook_addr, 8);

        DWORD old_prot = 0;
        if (!VirtualProtect(target, 14, PAGE_EXECUTE_READWRITE, &old_prot)) {
            if (tramp) VirtualFree(tramp, 0, MEM_RELEASE);
            trampoline_ = nullptr;
            orig_fn_ = nullptr;
            return -4;
        }
        std::memcpy(target, patch, 14);
        VirtualProtect(target, 14, old_prot, &old_prot);
        FlushInstructionCache(GetCurrentProcess(), target, 14);
        last_fps_tp_ = std::chrono::steady_clock::now();
        fps_frames_ = 0;
        installed_.store(true);
        return 0;
    }

    bool Uninstall() noexcept {
        StopOverlayWindow();
        if (!installed_.load() || !target_addr_) return false;
        DWORD old_prot = 0;
        if (VirtualProtect(target_addr_, 14, PAGE_EXECUTE_READWRITE, &old_prot)) {
            std::memcpy(target_addr_, orig_bytes_, 14);
            VirtualProtect(target_addr_, 14, old_prot, &old_prot);
            FlushInstructionCache(GetCurrentProcess(), target_addr_, 14);
        }
        // Keep trampoline retired rather than calling VirtualFree immediately while render threads may execute it.
        if (trampoline_) {
            std::lock_guard<std::mutex> lk(mtx_);
            retired_trampolines_.push_back(trampoline_);
            trampoline_ = nullptr;
        }
        orig_fn_ = nullptr;
        target_addr_ = nullptr;
        installed_.store(false);
        return true;
    }

private:
    static constexpr const wchar_t* kOverlayClassName = L"OrionCoreOverlayWindowV1";

    struct FindWindowCtx {
        DWORD pid = 0;
        HWND overlay_hwnd = nullptr;
        HWND best = nullptr;
        int64_t best_area = 0;
    };

    static BOOL CALLBACK EnumGameWindowProc(HWND hwnd, LPARAM lp) {
        auto* ctx = reinterpret_cast<FindWindowCtx*>(lp);
        if (!hwnd || hwnd == ctx->overlay_hwnd || !IsWindowVisible(hwnd)) return TRUE;
        DWORD wpid = 0;
        GetWindowThreadProcessId(hwnd, &wpid);
        if (wpid != ctx->pid) return TRUE;
        RECT rc{};
        if (!GetClientRect(hwnd, &rc)) return TRUE;
        int64_t w = rc.right - rc.left;
        int64_t h = rc.bottom - rc.top;
        if (w < 320 || h < 200) return TRUE;
        int64_t area = w * h;
        if (area > ctx->best_area) {
            ctx->best_area = area;
            ctx->best = hwnd;
        }
        return TRUE;
    }

    static HWND FindGameHwnd(HWND ignore_hwnd) {
        FindWindowCtx ctx{};
        ctx.pid = GetCurrentProcessId();
        ctx.overlay_hwnd = ignore_hwnd;
        EnumWindows(&EnumGameWindowProc, reinterpret_cast<LPARAM>(&ctx));
        return ctx.best;
    }

    static LRESULT CALLBACK OverlayWndProc(HWND hwnd, UINT msg, WPARAM wp, LPARAM lp) {
        if (msg == WM_NCHITTEST) return HTTRANSPARENT;
        if (msg == WM_ERASEBKGND) return 1;
        if (msg == WM_MOUSEACTIVATE) return MA_NOACTIVATE;
        return DefWindowProcW(hwnd, msg, wp, lp);
    }

    // Premultiplied BGRA32 alpha blend (src over dst)
    static inline void BlendPixel(uint8_t* dst, uint8_t sr, uint8_t sg, uint8_t sb, uint8_t sa) {
        if (sa == 0) return;
        if (sa == 255) {
            dst[0] = sb;
            dst[1] = sg;
            dst[2] = sr;
            dst[3] = 255;
            return;
        }
        uint32_t inv = 255u - sa;
        uint32_t out_b = (static_cast<uint32_t>(sb) * sa + static_cast<uint32_t>(dst[0]) * inv + 127u) / 255u;
        uint32_t out_g = (static_cast<uint32_t>(sg) * sa + static_cast<uint32_t>(dst[1]) * inv + 127u) / 255u;
        uint32_t out_r = (static_cast<uint32_t>(sr) * sa + static_cast<uint32_t>(dst[2]) * inv + 127u) / 255u;
        uint32_t out_a = sa + (static_cast<uint32_t>(dst[3]) * inv + 127u) / 255u;
        dst[0] = static_cast<uint8_t>(out_b > 255u ? 255u : out_b);
        dst[1] = static_cast<uint8_t>(out_g > 255u ? 255u : out_g);
        dst[2] = static_cast<uint8_t>(out_r > 255u ? 255u : out_r);
        dst[3] = static_cast<uint8_t>(out_a > 255u ? 255u : out_a);
    }

    static void FillRectPremul(uint8_t* pixels, int buf_w, int buf_h, float fx, float fy, float fw, float fh, uint32_t rgba) {
        int x0 = (std::max)(0, static_cast<int>(fx));
        int y0 = (std::max)(0, static_cast<int>(fy));
        int x1 = (std::min)(buf_w, static_cast<int>(fx + fw));
        int y1 = (std::min)(buf_h, static_cast<int>(fy + fh));
        if (x0 >= x1 || y0 >= y1) return;
        uint8_t r = static_cast<uint8_t>((rgba >> 24) & 0xFFu);
        uint8_t g = static_cast<uint8_t>((rgba >> 16) & 0xFFu);
        uint8_t b = static_cast<uint8_t>((rgba >> 8) & 0xFFu);
        uint8_t a = static_cast<uint8_t>(rgba & 0xFFu);
        if (a == 0) return;
        for (int y = y0; y < y1; ++y) {
            uint8_t* row = pixels + static_cast<size_t>(y) * static_cast<size_t>(buf_w) * 4u;
            for (int x = x0; x < x1; ++x) {
                BlendPixel(row + static_cast<size_t>(x) * 4u, r, g, b, a);
            }
        }
    }

    static void DrawTextPremul(
        uint8_t* pixels, int buf_w, int buf_h,
        HDC scratch_dc, uint8_t* scratch_bits, int scratch_w, int scratch_h,
        HFONT font, float fx, float fy, uint32_t rgba, const char* utf8_text)
    {
        if (!utf8_text || !utf8_text[0]) return;
        int wlen = MultiByteToWideChar(CP_UTF8, 0, utf8_text, -1, nullptr, 0);
        if (wlen <= 1) return;
        std::wstring wtext(static_cast<size_t>(wlen - 1), L'\0');
        MultiByteToWideChar(CP_UTF8, 0, utf8_text, -1, wtext.data(), wlen);

        HGDIOBJ old_font = SelectObject(scratch_dc, font);
        SIZE tsz{};
        GetTextExtentPoint32W(scratch_dc, wtext.c_str(), static_cast<int>(wtext.size()), &tsz);
        int tw = (std::min)(scratch_w, static_cast<int>(tsz.cx) + 4);
        int th = (std::min)(scratch_h, static_cast<int>(tsz.cy) + 2);
        if (tw <= 0 || th <= 0) {
            SelectObject(scratch_dc, old_font);
            return;
        }

        // Clear only the region we will draw into
        for (int y = 0; y < th; ++y) {
            std::memset(scratch_bits + static_cast<size_t>(y) * static_cast<size_t>(scratch_w) * 4u, 0, static_cast<size_t>(tw) * 4u);
        }
        SetBkMode(scratch_dc, TRANSPARENT);
        SetTextColor(scratch_dc, RGB(255, 255, 255));
        TextOutW(scratch_dc, 0, 0, wtext.c_str(), static_cast<int>(wtext.size()));
        SelectObject(scratch_dc, old_font);

        uint8_t r = static_cast<uint8_t>((rgba >> 24) & 0xFFu);
        uint8_t g = static_cast<uint8_t>((rgba >> 16) & 0xFFu);
        uint8_t b = static_cast<uint8_t>((rgba >> 8) & 0xFFu);
        uint8_t a = static_cast<uint8_t>(rgba & 0xFFu);
        if (a == 0) return;

        int dst_x0 = static_cast<int>(fx);
        int dst_y0 = static_cast<int>(fy);

        for (int y = 0; y < th; ++y) {
            const uint8_t* srow = scratch_bits + static_cast<size_t>(y) * static_cast<size_t>(scratch_w) * 4u;
            for (int x = 0; x < tw; ++x) {
                uint8_t cov = srow[static_cast<size_t>(x) * 4u + 1]; // G channel grayscale coverage
                if (cov == 0) continue;
                uint8_t eff_a = static_cast<uint8_t>((static_cast<uint32_t>(cov) * a + 127u) / 255u);
                // 1px dark shadow for legibility over bright sky
                int sx = dst_x0 + x + 1;
                int sy = dst_y0 + y + 1;
                if (sx >= 0 && sx < buf_w && sy >= 0 && sy < buf_h) {
                    uint8_t shad_a = static_cast<uint8_t>((static_cast<uint32_t>(eff_a) * 180u) / 255u);
                    BlendPixel(pixels + (static_cast<size_t>(sy) * static_cast<size_t>(buf_w) + static_cast<size_t>(sx)) * 4u, 0, 0, 0, shad_a);
                }
                int dx = dst_x0 + x;
                int dy = dst_y0 + y;
                if (dx >= 0 && dx < buf_w && dy >= 0 && dy < buf_h) {
                    BlendPixel(pixels + (static_cast<size_t>(dy) * static_cast<size_t>(buf_w) + static_cast<size_t>(dx)) * 4u, r, g, b, eff_a);
                }
            }
        }
    }

    void EnsureOverlayWindow() noexcept {
        bool expected = false;
        if (!overlay_thread_started_.compare_exchange_strong(expected, true)) {
            return;
        }
        overlay_stop_.store(false);
        try {
            overlay_thread_ = std::thread([this]() { this->OverlayThreadMain(); });
        } catch (...) {
            overlay_thread_started_.store(false);
        }
    }

    void StopOverlayWindow() noexcept {
        overlay_stop_.store(true);
        if (overlay_thread_.joinable()) {
            overlay_thread_.join();
        }
        overlay_thread_started_.store(false);
    }

    void OverlayThreadMain() {
        HINSTANCE hInst = GetModuleHandleW(nullptr);
        WNDCLASSEXW wc{};
        wc.cbSize = sizeof(wc);
        wc.lpfnWndProc = &OverlayWndProc;
        wc.hInstance = hInst;
        wc.lpszClassName = kOverlayClassName;
        RegisterClassExW(&wc);

        HWND hwnd = CreateWindowExW(
            WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW,
            kOverlayClassName,
            L"OrionCore HUD",
            WS_POPUP,
            0, 0, 640, 240,
            nullptr, nullptr, hInst, nullptr);
        if (!hwnd) return;

        // Reusable text scratch surface (960x48)
        constexpr int kScratchW = 960;
        constexpr int kScratchH = 48;
        HDC screen_dc = GetDC(nullptr);
        HDC scratch_dc = CreateCompatibleDC(screen_dc);
        BITMAPINFO sbmi{};
        sbmi.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
        sbmi.bmiHeader.biWidth = kScratchW;
        sbmi.bmiHeader.biHeight = -kScratchH;
        sbmi.bmiHeader.biPlanes = 1;
        sbmi.bmiHeader.biBitCount = 32;
        sbmi.bmiHeader.biCompression = BI_RGB;
        void* scratch_ptr = nullptr;
        HBITMAP scratch_bmp = CreateDIBSection(scratch_dc, &sbmi, DIB_RGB_COLORS, &scratch_ptr, nullptr, 0);
        HGDIOBJ old_sbmp = SelectObject(scratch_dc, scratch_bmp);

        HFONT font = CreateFontW(
            -16, 0, 0, 0, FW_SEMIBOLD, FALSE, FALSE, FALSE,
            DEFAULT_CHARSET, OUT_DEFAULT_PRECIS, CLIP_DEFAULT_PRECIS,
            ANTIALIASED_QUALITY, FIXED_PITCH | FF_MODERN, L"Consolas");

        HDC canvas_dc = CreateCompatibleDC(screen_dc);
        HBITMAP canvas_bmp = nullptr;
        HGDIOBJ old_cbmp = nullptr;
        uint8_t* canvas_bits = nullptr;
        int canvas_w = 0, canvas_h = 0;

        uint64_t last_rev = 0xFFFFFFFFFFFFFFFFULL;
        RECT last_bounds{0, 0, 0, 0};
        bool window_shown = false;

        while (!overlay_stop_.load(std::memory_order_acquire)) {
            MSG msg{};
            while (PeekMessageW(&msg, hwnd, 0, 0, PM_REMOVE)) {
                TranslateMessage(&msg);
                DispatchMessageW(&msg);
            }

            HWND game_hwnd = FindGameHwnd(hwnd);
            bool game_active = (game_hwnd != nullptr) && !IsIconic(game_hwnd) && (GetForegroundWindow() == game_hwnd);
            bool want_show = visible_.load(std::memory_order_acquire) && game_active;

            std::vector<OverlayDrawCmd> cmds;
            if (want_show) {
                std::lock_guard<std::mutex> lk(mtx_);
                cmds = active_;
                if (cmds.empty()) want_show = false;
            }

            if (!want_show) {
                if (window_shown) {
                    ShowWindow(hwnd, SW_HIDE);
                    window_shown = false;
                }
                Sleep(33);
                continue;
            }

            RECT crc{};
            GetClientRect(game_hwnd, &crc);
            POINT tl{crc.left, crc.top};
            ClientToScreen(game_hwnd, &tl);
            int full_w = (std::max)(1, static_cast<int>(crc.right - crc.left));
            int full_h = (std::max)(1, static_cast<int>(crc.bottom - crc.top));

            // Tight bounding box around active HUD commands (~17x less DWM bandwidth than full-screen!)
            int min_x = full_w, min_y = full_h, max_x = 0, max_y = 0;
            for (const auto& cmd : cmds) {
                int cx0 = static_cast<int>(cmd.x);
                int cy0 = static_cast<int>(cmd.y);
                int cx1 = (cmd.kind == OVERLAY_CMD_RECT) ? static_cast<int>(cmd.x + cmd.w) : (cx0 + 640);
                int cy1 = (cmd.kind == OVERLAY_CMD_RECT) ? static_cast<int>(cmd.y + cmd.h) : (cy0 + 28);
                if (cx0 < min_x) min_x = cx0;
                if (cy0 < min_y) min_y = cy0;
                if (cx1 > max_x) max_x = cx1;
                if (cy1 > max_y) max_y = cy1;
            }
            min_x = (std::max)(0, min_x - 4);
            min_y = (std::max)(0, min_y - 4);
            max_x = (std::min)(full_w, max_x + 4);
            max_y = (std::min)(full_h, max_y + 4);
            int gw = (std::max)(16, max_x - min_x);
            int gh = (std::max)(16, max_y - min_y);
            int dst_x = tl.x + min_x;
            int dst_y = tl.y + min_y;
            RECT cur_bounds{dst_x, dst_y, dst_x + gw, dst_y + gh};

            bool bounds_changed = (std::memcmp(&cur_bounds, &last_bounds, sizeof(RECT)) != 0);
            uint64_t cur_rev = revision_.load(std::memory_order_acquire);

            if (!window_shown || bounds_changed || cur_rev != last_rev) {
                if (gw != canvas_w || gh != canvas_h || !canvas_bmp) {
                    if (canvas_bmp) {
                        SelectObject(canvas_dc, old_cbmp);
                        DeleteObject(canvas_bmp);
                        canvas_bmp = nullptr;
                    }
                    BITMAPINFO cbmi{};
                    cbmi.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
                    cbmi.bmiHeader.biWidth = gw;
                    cbmi.bmiHeader.biHeight = -gh;
                    cbmi.bmiHeader.biPlanes = 1;
                    cbmi.bmiHeader.biBitCount = 32;
                    cbmi.bmiHeader.biCompression = BI_RGB;
                    void* cptr = nullptr;
                    canvas_bmp = CreateDIBSection(canvas_dc, &cbmi, DIB_RGB_COLORS, &cptr, nullptr, 0);
                    if (canvas_bmp && cptr) {
                        old_cbmp = SelectObject(canvas_dc, canvas_bmp);
                        canvas_bits = static_cast<uint8_t*>(cptr);
                        canvas_w = gw;
                        canvas_h = gh;
                    }
                }

                if (canvas_bits && canvas_w == gw && canvas_h == gh) {
                    std::memset(canvas_bits, 0, static_cast<size_t>(gw) * static_cast<size_t>(gh) * 4u);
                    for (const auto& cmd : cmds) {
                        if (cmd.kind == OVERLAY_CMD_RECT) {
                            FillRectPremul(canvas_bits, gw, gh, cmd.x - static_cast<float>(min_x), cmd.y - static_cast<float>(min_y), cmd.w, cmd.h, cmd.rgba);
                        } else if (cmd.kind == OVERLAY_CMD_TEXT && scratch_ptr) {
                            DrawTextPremul(
                                canvas_bits, gw, gh,
                                scratch_dc, static_cast<uint8_t*>(scratch_ptr), kScratchW, kScratchH,
                                font, cmd.x - static_cast<float>(min_x), cmd.y - static_cast<float>(min_y), cmd.rgba, cmd.text);
                        }
                    }

                    POINT ptDst{dst_x, dst_y};
                    SIZE sz{gw, gh};
                    POINT ptSrc{0, 0};
                    BLENDFUNCTION bf{};
                    bf.BlendOp = AC_SRC_OVER;
                    bf.SourceConstantAlpha = 255;
                    bf.AlphaFormat = AC_SRC_ALPHA;

                    UpdateLayeredWindow(hwnd, screen_dc, &ptDst, &sz, canvas_dc, &ptSrc, 0, &bf, ULW_ALPHA);
                    if (!window_shown) {
                        SetWindowPos(hwnd, HWND_TOPMOST, dst_x, dst_y, gw, gh,
                                     SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_NOMOVE | SWP_NOSIZE);
                    }
                    window_shown = true;
                    last_bounds = cur_bounds;
                    last_rev = cur_rev;
                }
            }

            Sleep(33);
        }

        if (canvas_bmp) {
            SelectObject(canvas_dc, old_cbmp);
            DeleteObject(canvas_bmp);
        }
        DeleteDC(canvas_dc);
        if (font) DeleteObject(font);
        if (scratch_bmp) {
            SelectObject(scratch_dc, old_sbmp);
            DeleteObject(scratch_bmp);
        }
        DeleteDC(scratch_dc);
        ReleaseDC(nullptr, screen_dc);
        DestroyWindow(hwnd);
    }

    static VkResultOverlay __stdcall HookedQueuePresentKHR(VkQueue queue, const void* pPresentInfo) {
        auto& self = Instance();
        self.present_count_.fetch_add(1);
        self.fps_frames_ += 1;
        auto now = std::chrono::steady_clock::now();
        auto elapsed_ms = std::chrono::duration_cast<std::chrono::milliseconds>(now - self.last_fps_tp_).count();
        if (elapsed_ms >= 500) {
            float cur_fps = static_cast<float>(self.fps_frames_) * 1000.0f / static_cast<float>(elapsed_ms);
            self.fps_.store(cur_fps);
            self.fps_frames_ = 0;
            self.last_fps_tp_ = now;
        }
        return self.orig_fn_(queue, pPresentInfo);
    }

    std::mutex mtx_;
    std::vector<OverlayDrawCmd> staging_;
    std::vector<OverlayDrawCmd> active_;
    std::atomic<bool> installed_{false};
    std::atomic<bool> visible_{false};
    std::atomic<uint64_t> revision_{0};
    std::atomic<uint64_t> present_count_{0};
    std::atomic<float> fps_{0.0f};
    std::atomic<bool> overlay_thread_started_{false};
    std::atomic<bool> overlay_stop_{false};
    std::thread overlay_thread_;
    std::chrono::steady_clock::time_point last_fps_tp_{};
    uint32_t fps_frames_ = 0;
    PFN_vkQueuePresentKHR orig_fn_ = nullptr;
    void* target_addr_ = nullptr;
    void* trampoline_ = nullptr;
    std::vector<void*> retired_trampolines_;
    uint8_t orig_bytes_[14]{};
};

} // namespace orion::graphics
