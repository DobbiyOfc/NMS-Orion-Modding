// Headless verification suite for Orion NLM Runtime:
// 1. Sandbox isolation (no io/os.execute, parent require blocked, orion.unsafe denied by default)
// 2. Selective Luau CodeGen + Versioned API v1 + Capability Degradation
// 3. Budgeted Scheduler (UI event-driven, Interval, Cooperative Async Coroutine, CPU Watchdog)
// 4. Closed .orionmod bytecode loading & SHA-256 tamper rejection
// 5. NaniteHud pilot mod end-to-end simulation (hotkey -> button -> nanites -> storage)

#define WIN32_LEAN_AND_MEAN
#include <windows.h>

#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <limits>
#include <string>
#include <vector>

#include "OrionTestAssert.h"
#include "native/core/InlineDetour.h"
#include "Luau/Compiler.h"
#include "native/api_contract/MockOrionApiV1.h"
#include "native/bootstrap/InjectorValidation.h"
#include "native/extensions/NativeExtensionHost.h"
#include "native/luau/OrionLuauHost.h"
#include "native/luau/OrionLuauJson.h"
#include "native/luau/OrionStrictJson.h"
#include "native/luau/host/OrionLuauInternal.h"
#include "native/reflection/OrionOffsetsConfig.h"
#include "native/diagnostics/ModHealthReport.h"

namespace fs = std::filesystem;

static void WriteFile(const fs::path& p, const std::string& content) {
    fs::create_directories(p.parent_path());
    std::ofstream f(p, std::ios::binary);
    f << content;
}

static fs::path GetExecutableDir() {
    wchar_t buf[MAX_PATH]{};
    DWORD n = GetModuleFileNameW(nullptr, buf, MAX_PATH);
    if (n == 0 || n >= MAX_PATH) return fs::current_path();
    return fs::path(std::wstring(buf, n)).parent_path();
}

static void SetTestEnvVar(const wchar_t* name, const wchar_t* value) {
    SetEnvironmentVariableW(name, value);
}

struct TestZipEntry {
    std::string name;
    std::vector<uint8_t> data;
    uint32_t crc = 0;
    uint32_t local_offset = 0;
};

static bool BuildSelfContainedOrionMod(
    const fs::path& out_orionmod,
    const nlohmann::json& base_manifest,
    const std::vector<std::pair<std::string, std::string>>& luau_sources,
    const std::vector<std::pair<std::string, std::vector<uint8_t>>>& assets = {})
{
    Luau::CompileOptions opts;
    opts.optimizationLevel = 2;
    opts.debugLevel = 0;

    std::vector<TestZipEntry> entries;
    nlohmann::json sha_tree = nlohmann::json::object();

    for (const auto& [mod_name, src] : luau_sources) {
        std::string bc = Luau::compile(src, opts);
        if (!bc.empty() && bc[0] == '\0') {
            std::cerr << "Luau compile error in " << mod_name << ": " << bc.substr(1) << "\n";
            return false;
        }
        std::string rel = "bytecode/" + mod_name + ".luauc";
        std::vector<uint8_t> bytes(bc.begin(), bc.end());
        sha_tree[rel] = orion::luau::ComputeSha256Hex(bytes.data(), bytes.size());
        entries.push_back(TestZipEntry{rel, std::move(bytes), 0, 0});
    }

    for (const auto& [asset_rel, bytes] : assets) {
        std::string rel = "assets/" + asset_rel;
        sha_tree[rel] = orion::luau::ComputeSha256Hex(bytes.data(), bytes.size());
        entries.push_back(TestZipEntry{rel, bytes, 0, 0});
    }

    nlohmann::json manifest = base_manifest;
    manifest["sha256_tree"] = sha_tree;
    std::string manifest_str = manifest.dump(2);
    entries.insert(entries.begin(), TestZipEntry{
        "manifest.json",
        std::vector<uint8_t>(manifest_str.begin(), manifest_str.end()),
        0, 0
    });

    fs::create_directories(out_orionmod.parent_path());
    std::ofstream f(out_orionmod, std::ios::binary | std::ios::trunc);
    if (!f.is_open()) return false;

    auto w16 = [&](uint16_t v) { f.write(reinterpret_cast<const char*>(&v), 2); };
    auto w32 = [&](uint32_t v) { f.write(reinterpret_cast<const char*>(&v), 4); };

    for (auto& e : entries) {
        e.crc = orion::luau::ComputeCrc32(e.data.data(), e.data.size());
        e.local_offset = static_cast<uint32_t>(f.tellp());
        w32(0x04034B50U);
        w16(20);
        w16(0);
        w16(0);
        w16(0); w16(0);
        w32(e.crc);
        w32(static_cast<uint32_t>(e.data.size()));
        w32(static_cast<uint32_t>(e.data.size()));
        w16(static_cast<uint16_t>(e.name.size()));
        w16(0);
        f.write(e.name.data(), static_cast<std::streamsize>(e.name.size()));
        if (!e.data.empty()) {
            f.write(reinterpret_cast<const char*>(e.data.data()), static_cast<std::streamsize>(e.data.size()));
        }
    }

    uint32_t cd_offset = static_cast<uint32_t>(f.tellp());
    for (const auto& e : entries) {
        w32(0x02014B50U);
        w16(20); w16(20);
        w16(0); w16(0);
        w16(0); w16(0);
        w32(e.crc);
        w32(static_cast<uint32_t>(e.data.size()));
        w32(static_cast<uint32_t>(e.data.size()));
        w16(static_cast<uint16_t>(e.name.size()));
        w16(0); w16(0); w16(0); w16(0);
        w32(0);
        w32(e.local_offset);
        f.write(e.name.data(), static_cast<std::streamsize>(e.name.size()));
    }
    uint32_t cd_size = static_cast<uint32_t>(f.tellp()) - cd_offset;

    w32(0x06054B50U);
    w16(0); w16(0);
    w16(static_cast<uint16_t>(entries.size()));
    w16(static_cast<uint16_t>(entries.size()));
    w32(cd_size);
    w32(cd_offset);
    w16(0);
    return f.good();
}

int main(int argc, char** argv) {
    (void)argc;
    (void)argv;
    fs::path tmp_root = fs::temp_directory_path() / "orion_luau_test_run";
    fs::remove_all(tmp_root);
    fs::create_directories(tmp_root);
    SetTestEnvVar(L"ORION_APPROVALS_PATH", nullptr);

    try {

    std::cout << "[TEST 1] Sandbox & orion.unsafe opt-in enforcement...\n";
    {
        orion::contract::MockOrionApiV1 api;
        orion::luau::OrionLuauHost host(&api, tmp_root / "storage1");

        auto mod_dir = tmp_root / "sandbox_mod";
        WriteFile(mod_dir / "orion_mod.json",
                  R"({"id":"sandbox_test","version":"1.0.0","api_version":"1.0","entry":"main","permissions":["unsafe.memory"]})");
        WriteFile(mod_dir / "src" / "main.luau", R"(
            local orion = require("@orion/_native")
            local Mod = {}
            function Mod.onBoot()
                assert(io == nil, "io must not exist in sandbox")
                assert(orion.unsafe == nil, "orion.unsafe must be nil unless user approves")
                local ok = pcall(function() require("../escape") end)
                assert(not ok, "parent directory traversal must fail")
                orion.runtime.log("INFO", "SANDBOX_OK")
            end
            return Mod
        )");

        std::string err;
        ORION_TEST_ASSERT(host.LoadDevMod(mod_dir, err) && "Sandbox mod should load");
        bool saw_ok = false;
        for (const auto& l : api.logs_) {
            if (l.find("SANDBOX_OK") != std::string::npos) saw_ok = true;
        }
        if (!saw_ok) {
            for (const auto& l : api.logs_) std::cerr << "LOG: " << l << "\n";
        }
        ORION_TEST_ASSERT(saw_ok && "Sandbox checks must pass");

        // Now approve unsafe and verify access works
        WriteFile(mod_dir / "src" / "main.luau", R"(
            local orion = require("@orion/_native")
            local Mod = {}
            function Mod.onBoot()
                assert(orion.unsafe ~= nil, "orion.unsafe should exist when approved")
                local val = orion.unsafe.safeReadInt32(0x1000)
                assert(val == 42, "Mock safeReadInt32 should return 42")
                orion.runtime.log("INFO", "UNSAFE_APPROVED_OK")
            end
            return Mod
        )");
        ORION_TEST_ASSERT(host.ApproveModPackage(mod_dir, {"unsafe.memory", "unsafe.hooks"}, err));
        ORION_TEST_ASSERT(host.ReloadMod("sandbox_test", err));
        bool saw_unsafe = false;
        for (const auto& l : api.logs_) if (l.find("UNSAFE_APPROVED_OK") != std::string::npos) saw_unsafe = true;
        ORION_TEST_ASSERT(saw_unsafe && "Approved unsafe access must succeed");
    }

    std::cout << "[TEST 2] Budgeted Scheduler (async coroutine + CPU watchdog)...\n";
    {
        orion::contract::MockOrionApiV1 api;
        orion::luau::OrionLuauHost host(&api, tmp_root / "storage2");

        auto mod_dir = tmp_root / "sched_mod";
        WriteFile(mod_dir / "orion_mod.json",
                  R"({"id":"sched_test","version":"1.0.0","api_version":"1.0","entry":"main","max_frame_budget_ms":1.0})");
        WriteFile(mod_dir / "src" / "main.luau", R"(
            local orion = require("@orion/_native")
            local Mod = {}
            function Mod.onBoot()
                orion.scheduler.spawn("steps", function()
                    orion.runtime.log("INFO", "STEP_1")
                    orion.scheduler.yield()
                    orion.runtime.log("INFO", "STEP_2")
                end)
                -- Runaway infinite loop to verify watchdog kills it safely without freezing
                orion.scheduler.onFrame(function(_dt, _tick)
                    while true do end
                end)
            end
            return Mod
        )");

        std::string err;
        ORION_TEST_ASSERT(host.LoadDevMod(mod_dir, err));
        host.StepOnce(0.016, 1);
        host.StepOnce(0.016, 2);

        const auto* st = host.GetModStats("sched_test");
        ORION_TEST_ASSERT(st != nullptr && st->budget_overruns >= 1 && "Watchdog must catch runaway infinite loop");
    }

    std::cout << "[TEST 3] Version-independent API & Capability Degradation...\n";
    {
        orion::contract::MockOrionApiV1 api;
        api.Capabilities().Set("game.awardNanites", false, "Simulated NMS patch break");
        orion::luau::OrionLuauHost host(&api, tmp_root / "storage3");

        auto mod_dir = tmp_root / "cap_mod";
        WriteFile(mod_dir / "orion_mod.json",
                  R"({"id":"cap_test","version":"1.0.0","api_version":"1.0","entry":"main"})");
        WriteFile(mod_dir / "src" / "main.luau", R"(
            local orion = require("@orion/_native")
            local Mod = {}
            function Mod.onBoot()
                assert(orion.capabilities.has("game.awardNanites") == false)
                assert(orion.game.awardNanites(500) == false)
                orion.runtime.log("INFO", "DEGRADED_GRACEFULLY")
            end
            return Mod
        )");

        std::string err;
        ORION_TEST_ASSERT(host.LoadDevMod(mod_dir, err));
        ORION_TEST_ASSERT(api.player_.nanites == 250 && "Nanites must not change when capability unavailable");
    }

    std::cout << "[TEST 4] Self-contained closed .orionmod pilot & SHA-256 tamper rejection...\n";
    {
        fs::path pilot_pkg = tmp_root / "nanite_hud_self.orionmod";
        nlohmann::json manifest = {
            {"id", "nanite_hud"},
            {"name", "NaniteHud Pilot"},
            {"version", "1.0.0"},
            {"api_version", "1.0"},
            {"entry", "main"}
        };
        std::string src = R"(
            local orion = require("@orion/_native")
            local Mod = {}
            local total = 0
            function Mod.onBoot()
                orion.ui.registerLayer("nanite_hud", "UI/NANITE_HUD.MBIN")
                orion.ui.setVisible("nanite_hud", false)
                orion.input.bindHotkey(0x4C, function()
                    orion.ui.setVisible("nanite_hud", true)
                end)
                orion.ui.bindButton("nanite_hud", "BTN_NANITES", { x = 10, y = 10, w = 20, h = 5 }, function(_clicks)
                    if orion.game.awardNanites(1000) then
                        total += 1000
                        orion.ui.setText("nanite_hud", "TXT_TOTAL", "Total: " .. tostring(total))
                        orion.storage.save("state", { total = total })
                    end
                end)
            end
            return Mod
        )";
        ORION_TEST_ASSERT(BuildSelfContainedOrionMod(pilot_pkg, manifest, {{"main", src}}));

        orion::contract::MockOrionApiV1 api;
        orion::luau::OrionLuauHost host(&api, tmp_root / "storage4");

        std::string err;
        ORION_TEST_ASSERT(host.LoadClosedMod(pilot_pkg, err) && "Closed .orionmod must load and pass SHA-256");

        api.SimulateHotkey(0x4C);
        host.StepOnce(0.016, 1);
        ORION_TEST_ASSERT(api.layers_["nanite_hud"].visible == true);

        api.SimulateButtonClick("nanite_hud", "BTN_NANITES");
        host.StepOnce(0.016, 2);
        ORION_TEST_ASSERT(api.player_.nanites == 1250 && "NaniteHud should award 1000 nanites");
        ORION_TEST_ASSERT(api.layer_texts_["nanite_hud::TXT_TOTAL"] == "Total: 1000");

        // Verify SHA-256 / CRC32 tamper rejection on modified copy
        fs::path tampered = tmp_root / "tampered.orionmod";
        fs::copy_file(pilot_pkg, tampered, fs::copy_options::overwrite_existing);
        {
            std::fstream tf(tampered, std::ios::in | std::ios::out | std::ios::binary);
            tf.seekg(0, std::ios::end);
            auto fsz = tf.tellg();
            ORION_TEST_ASSERT(fsz > 80);
            tf.seekp(fsz / 2, std::ios::beg);
            char junk = 0x55;
            tf.write(&junk, 1);
        }
        std::string tamper_err;
        orion::luau::OrionLuauHost host2(&api, tmp_root / "storage4_tamper");
        ORION_TEST_ASSERT(!host2.LoadClosedMod(tampered, tamper_err) && "Tampered .orionmod MUST be rejected");
    }

    std::cout << "[TEST 5] Full v1 Parity (3D audio, shaders, assets, diagnostics, mod stats, unsafe pointer chain)...\n";
    {
        orion::contract::MockOrionApiV1 api;
        orion::luau::OrionLuauHost host(&api, tmp_root / "storage5");

        auto mod_dir = tmp_root / "parity_mod";
        WriteFile(mod_dir / "orion_mod.json",
                  R"({"id":"parity_test","version":"1.0.0","api_version":"1.0","entry":"main","permissions":["unsafe.memory","unsafe.hooks"],"codegen":["main"]})");
        WriteFile(mod_dir / "assets" / "custom.spv", "SPV_MOCK_BYTES");
        WriteFile(mod_dir / "src" / "main.luau", R"(
            --!native
            local orion = require("@orion/_native")
            local Mod = {}
            function Mod.onBoot()
                -- Assets + In-Memory Audio + Vulkan Shader Override
                assert(orion.assets.exists("custom.spv") == true)
                local spv = orion.assets.readBytes("custom.spv")
                assert(spv == "SPV_MOCK_BYTES")
                local memSnd = orion.audio.playAsset("custom.spv", 0.9, false)
                assert(memSnd > 0)
                assert(orion.shaders.installHook() == 1)
                assert(orion.shaders.registerOverride(123456, spv) == true)

                -- Cross-mod service registration & self-call verification
                orion.services.register("parity.echo", function(req)
                    return { echoed = req.msg, ok = true }
                end)
                assert(orion.services.has("parity.echo") == true)
                local resp = orion.services.call("parity.echo", { msg = "hello_luau" })
                assert(resp ~= nil and resp.echoed == "hello_luau" and resp.ok == true)

                -- 3D Audio
                local sid = orion.audio.play3D("sfx.wav", 1.0, 2.0, 3.0, 0.8, false)
                assert(sid > 0)
                assert(orion.audio.setVolume(sid, 0.5) == true)
                assert(orion.audio.setPosition3D(sid, 4.0, 5.0, 6.0) == true)
                assert(orion.audio.setListener3D(0, 0, 0, 0, 0, 1) == true)

                -- Diagnostics + Mod Stats + Full Keys
                local diag = orion.game.getDiagnostics()
                assert(diag.inWorld == true and diag.width == 1920)
                assert(orion.input.Keys.F1 ~= nil and orion.input.Keys.SPACE == 0x20)
                local stats = orion.runtime.getModStats()
                assert(stats.allocatedBytes > 0)

                -- Approved Unsafe APIs
                assert(orion.unsafe ~= nil)
                local aob = orion.unsafe.findAOB("48 8B ??")
                assert(aob == 0x140012340)
                local resolved = orion.unsafe.resolvePointerChain(0x1000, { 0x10, 0x20 })
                assert(resolved == 0x1030)
                local slot = orion.unsafe.installDynamicHook("test_hook", 0x1234, 14)
                assert(slot == 0)
                assert(orion.unsafe.removeDynamicHook(slot) == true)

                -- Advanced Engine APIs: player, environment.getBiome, universe, world, actors, globals, math, inspect, scheduler.after
                local pl = orion.player.get()
                assert(pl.isOnPlanet == true and pl.movementState == "ON_FOOT")
                local bm = orion.environment.getBiome()
                assert(bm.valid == true and bm.biomeName == "Lush")
                local uni = orion.universe.get()
                assert(uni.valid == true and uni.galaxyName == "Euclid" and #uni.portalAddress == 12)
                local wld = orion.world.get()
                assert(wld.isLoaded == true and wld.biomeName == "Lush")

                local aid = orion.actors.spawn({ role = "enemy", archetype = "B1", x = 10, y = 0, z = 0, hp = 100, shield = 25 })
                assert(aid > 0)
                local near = orion.actors.findNearest(0, 0, 0, 50, "enemy")
                assert(near ~= nil and near.id == aid and math.abs(near.distance - 10) < 0.01)
                local remHp, died = orion.actors.damage(aid, 50)
                assert(remHp == 75 and died == false)

                assert(orion.globals.applyPreset("super_jetpack") == true)
                assert(orion.globals.get("player", "JetpackMaxSpeed") == 18.0)
                assert(orion.globals.restoreAll() == 4)
                assert(orion.globals.get("player", "JetpackMaxSpeed") == 8.0)

                local aim = orion.math.computeAim(0, 0, 0, 10, 0, 10)
                assert(math.abs(aim.yaw - 45.0) < 0.1)
                local ns = orion.inspect.namespaces()
                assert(#ns >= 21)

                orion.runtime.log("INFO", "PARITY_OK")
            end
            return Mod
        )");

        std::string err;
        ORION_TEST_ASSERT(host.ApproveModPackage(mod_dir, {"unsafe.memory", "unsafe.hooks"}, err));
        ORION_TEST_ASSERT(host.LoadDevMod(mod_dir, err) && "Parity mod must load and pass all v1 checks");
        ORION_TEST_ASSERT(api.shader_overrides_[123456] == 14 && "Shader override must be registered");
    }

    std::cout << "[TEST 6] Multi-mod closed .orionmod discovery & live simulation...\n";
    {
        fs::path mods_dir = tmp_root / "mods6";
        ORION_TEST_ASSERT(BuildSelfContainedOrionMod(
            mods_dir / "nanite_hud.orionmod",
            {{"id", "nanite_hud"}, {"version", "1.0.0"}, {"api_version", "1.0"}, {"entry", "main"}},
            {{"main", R"(
                local orion = require("@orion/_native")
                local Mod = {}
                function Mod.onBoot()
                    orion.ui.registerLayer("nanite_hud", "UI/NANITE.MBIN")
                    orion.ui.setVisible("nanite_hud", false)
                    orion.input.bindHotkey(0x4C, function()
                        orion.ui.setVisible("nanite_hud", true)
                    end)
                end
                return Mod
            )"}}));

        ORION_TEST_ASSERT(BuildSelfContainedOrionMod(
            mods_dir / "ut_terminal.orionmod",
            {{"id", "ut_terminal"}, {"version", "1.0.0"}, {"api_version", "1.0"}, {"entry", "main"}},
            {{"main", R"(
                local orion = require("@orion/_native")
                local Mod = {}
                function Mod.onBoot()
                    orion.ui.registerLayer("ut_terminal", "UI/TERMINAL.MBIN")
                    orion.ui.setVisible("ut_terminal", false)
                    orion.input.bindHotkey(0x4B, function()
                        orion.ui.setVisible("ut_terminal", true)
                    end)
                    orion.ui.bindButton("ut_terminal", "BTN_AN_SCAN", { x = 10, y = 10, w = 20, h = 5 }, function(_c)
                        orion.game.awardUnits(250)
                    end)
                end
                return Mod
            )"}}));

        ORION_TEST_ASSERT(BuildSelfContainedOrionMod(
            mods_dir / "turret_hud.orionmod",
            {{"id", "turret_hud"}, {"version", "1.0.0"}, {"api_version", "1.0"}, {"entry", "main"}},
            {{"main", R"(
                local orion = require("@orion/_native")
                local Mod = {}
                function Mod.onBoot()
                    orion.events.on("TURRET_TARGET_DETECTED", function(ev)
                        if ev.x == 10 then
                            orion.runtime.log("INFO", "TURRET_EVENT_OK")
                        end
                    end)
                end
                return Mod
            )"}}));

        orion::contract::MockOrionApiV1 api;
        orion::luau::OrionLuauHost host(&api, tmp_root / "storage6");
        int loaded = host.DiscoverMods(mods_dir);
        std::cout << "  -> Loaded " << loaded << " closed .orionmod packages\n";
        ORION_TEST_ASSERT(loaded == 3 && "Expected all 3 self-contained .orionmod packages to load cleanly");

        for (int vk : {0x4C, 0x4B, 0x75}) {
            api.SimulateHotkey(vk);
        }
        api.PushEvent("TURRET_TARGET_DETECTED", R"({"x":10,"y":5,"z":20})");
        api.SimulateButtonClick("ut_terminal", "BTN_AN_SCAN");
        for (int f = 1; f <= 12; ++f) {
            host.StepOnce(0.016, f);
        }
        ORION_TEST_ASSERT(api.layers_["nanite_hud"].visible == true);
        ORION_TEST_ASSERT(api.layers_["ut_terminal"].visible == true);
        ORION_TEST_ASSERT(api.player_.units == 5250);
        bool saw_turret = false;
        for (const auto& l : api.logs_) {
            if (l.find("TURRET_EVENT_OK") != std::string::npos) saw_turret = true;
            ORION_TEST_ASSERT(l.find("[ERROR]") == std::string::npos && "No errors allowed across closed mods");
        }
        ORION_TEST_ASSERT(saw_turret);
    }

    std::cout << "[TEST 7] Full Python->Luau Feature Parity (Nested JSON, Event 2.0, Globals Batch, Domains, RTTI/Prober, Delta, Inspector, InvokeNative)...\n";
    {
        orion::contract::MockOrionApiV1 api;
        orion::luau::OrionLuauHost host(&api, tmp_root / "storage7");
        host.SetTelemetryDir(tmp_root / "telemetry7");
        host.Rtti().RegisterSyntheticClass("ship", "cGcMockShip", 0x4BC9A38, 16, {{3, 0x123400}, {4, 0x123480}});

        auto mod_dir = tmp_root / "full_parity_mod";
        WriteFile(mod_dir / "orion_mod.json",
                  R"({"id":"full_parity","version":"1.0.0","api_version":"1.0","entry":"main","permissions":["unsafe.memory","unsafe.hooks","debug.inspector"]})");
        WriteFile(mod_dir / "src" / "main.luau", R"(
            local orion = require("@orion/_native")
            local Mod = {}
            local sawUnits = false
            local sawStorm = false
            local sawWildcard = 0
            local sawFiltered = 0

            function Mod.onBoot()
                -- 1. Recursive JSON storage (nested objects + arrays)
                assert(orion.storage.save("nested", {
                    profile = { name = "Traveler", level = 9 },
                    items = { "CARBON", "FERRITE", "NANITE" },
                    active = true,
                }) == true)
                local loaded = orion.storage.load("nested")
                assert(loaded.profile ~= nil and loaded.profile.name == "Traveler" and loaded.profile.level == 9)
                assert(loaded.items ~= nil and #loaded.items == 3 and loaded.items[2] == "FERRITE")
                assert(loaded.active == true)

                -- 2. Player setters
                assert(orion.player.setHealth(88) == true)
                assert(orion.player.setShield(77) == true)
                assert(orion.player.setQuicksilver(555) == true)
                local p = orion.player.get()
                assert(p.health == 88 and p.shield == 77 and p.quicksilver == 555)

                -- 3. Globals search / diff / batch rollback
                assert(#orion.globals.available() >= 1)
                assert(#orion.globals.search("Jetpack", 10) >= 1)
                orion.globals.beginBatch()
                orion.globals.set("player", "JetpackMaxSpeed", 99.0)
                assert(orion.globals.get("player", "JetpackMaxSpeed") == 99.0)
                local d = orion.globals.diff()
                assert(d["player.JetpackMaxSpeed"] ~= nil)
                assert(orion.globals.rollbackBatch() == 1)
                assert(orion.globals.get("player", "JetpackMaxSpeed") == 8.0)

                -- 4. Domains curated recipes
                assert(#orion.domains.list() >= 20)
                assert(orion.domains.recipe("player.heal", true, 95) == true)
                assert(orion.player.get().health == 95)
                assert(orion.domains.recipe("multitool.instant_scan", true) == true)

                -- 5. RTTI + Active Slot Prober
                local rsum = orion.rtti.summary()
                assert(rsum.classes >= 1 and rsum.methods >= 2)
                assert(orion.rtti.getVTableRva("cGcMockShip") == 0x4BC9A38)
                assert(orion.rtti.getMethodRva("cGcMockShip", 3) == 0x123400)
                local ist, iret = orion.rtti.invokeVTable("cGcMockShip", 3, 0x20000, { 7 }, true)
                assert(ist == 0 and iret == 0x20001)
                local hslot = orion.rtti.hookVTable("mock_vt_hook", "cGcMockShip", 4, orion.unsafe.HOOK_OBSERVER)
                assert(hslot == 0)

                assert(orion.prober.attach("cGcMockShip", 4) >= 1)
                orion.prober.setTag("SHIP_TAKEOFF")
                assert(orion.prober.ingest("PROBE_cGcMockShip_3|rcx=0x20000") == true)
                local conf = orion.prober.confirmed()
                assert(#conf == 1 and conf[1].className == "cGcMockShip" and conf[1].tags[1] == "SHIP_TAKEOFF")
                assert(orion.prober.detachAll() >= 1)

                -- 6. Delta live array patching + Unsafe invokeNative + VTableGuard
                assert(orion.delta.appendLiveArray(0x30000, "ABCD1234") == 1)
                assert(orion.delta.restoreLiveArrays() == 1)
                local st2, ret2 = orion.unsafe.invokeNative(0x140050000, { 100 }, {}, true)
                assert(st2 == 0 and ret2 == 101)
                local h2 = orion.unsafe.installDynamicHook("mul_hook", 0x5555, 14, orion.unsafe.HOOK_MULTIPLY_ARG1_I32, 2, 1.0)
                assert(h2 == 0)
                assert(orion.unsafe.setDynamicHookVTableGuard(h2, 0x4BC9A38) == true)
                assert(orion.unsafe.removeDynamicHook(h2) == true)

                -- 7. Inspect stats, selftest & live command execution
                local eq = orion.inspect.eventQueueStats()
                assert(eq.dropped == 0)
                local ov = orion.inspect.overlayStats()
                assert(ov.hookInstalled == true)
                local st = orion.inspect.selftest()
                assert(st.orion_version == "5.0.0-luau")
                local cmdRes = orion.inspect.execCommand("mods")
                assert(cmdRes.ok == true and cmdRes.count >= 1)

                -- 8. Event System 2.0 derived events + wildcard + predicate + history
                orion.events.on("UNITS_CHANGED", function(ev)
                    if ev.delta == 500 then sawUnits = true end
                end)
                orion.events.on("STORM_STARTED", function(_ev)
                    sawStorm = true
                end)
                orion.events.on("*", function(_ev)
                    sawWildcard += 1
                end)
                orion.events.on("UNITS_CHANGED", function(_ev)
                    sawFiltered += 1
                end, function(ev)
                    return (ev.delta or 0) > 1000
                end)
            end

            function Mod.onUnload()
                assert(sawUnits == true, "UNITS_CHANGED derived event must fire")
                assert(sawStorm == true, "STORM_STARTED derived event must fire")
                assert(sawWildcard >= 2, "Wildcard listener must fire")
                assert(sawFiltered == 0, "Predicate must filter out delta=500")
                assert(#orion.events.history(10) >= 2, "Event history must be recorded")
            end

            return Mod
        )");

        std::string err;
        ORION_TEST_ASSERT(host.ApproveModPackage(mod_dir, {"unsafe.memory", "unsafe.hooks"}, err));
        ORION_TEST_ASSERT(host.LoadDevMod(mod_dir, err) && "Full parity mod must load");

        // Prime baseline state
        host.StepOnce(0.016, 1);
        // Trigger derived events: UNITS_CHANGED (+500) and STORM_STARTED
        api.player_.units += 500;
        api.telemetry_.is_storm = true;
        // Also test external JSONL inspector command
        WriteFile(tmp_root / "telemetry7" / "inspector_cmd.jsonl", R"({"id":"c1","cmd":"overlay on"})" "\n");
        host.StepOnce(0.016, 2);

        ORION_TEST_ASSERT(host.IsInspectorOverlayVisible() == true && "Inspector JSONL command must enable overlay");
        ORION_TEST_ASSERT(fs::exists(tmp_root / "telemetry7" / "inspector_out.jsonl"));
        host.UnloadMod("full_parity");
    }

    std::cout << "[TEST 8] API v2 Expansion (Phases 1-4: Uniforms, Input+, Camera/W2S, Notifications, Inventory, Ship/MT, Save/Missions, Entities/Raycast/Weather, Base/Render)...\n";
    {
        orion::contract::MockOrionApiV1 api;
        api.mock_keys_down_.insert(0x11); // CONTROL
        api.mock_keys_down_.insert(0x75); // F6
        api.mock_gamepad_.connected = true;
        api.mock_gamepad_.right_trigger = 0.75f;
        orion::luau::OrionLuauHost host(&api, tmp_root / "storage8");

        auto mod_dir = tmp_root / "v2_expansion_mod";
        WriteFile(mod_dir / "orion_mod.json",
                  R"({"id":"v2_expansion","version":"2.0.0","api_version":"1.0","entry":"main"})");
        WriteFile(mod_dir / "src" / "main.luau", R"(
            local orion = require("@orion/_native")
            local Mod = {}
            function Mod.onBoot()
                -- Phase 1: Shader Uniforms, Extended Input, Camera/Transform, Notifications
                assert(orion.capabilities.has("shaders.uniforms") == true)
                assert(orion.shaders.setUniform("rt_params", 1.25, 1.0, 0.85, 0.8) == true)
                local u = orion.shaders.getUniform("rt_params")
                assert(u ~= nil and math.abs(u.x - 1.25) < 0.01 and math.abs(u.z - 0.85) < 0.01)

                assert(orion.input.isKeyDown(orion.input.Keys.CONTROL) == true)
                assert(orion.input.isComboDown({ orion.input.Keys.CONTROL, orion.input.Keys.F6 }) == true)
                local gp = orion.input.getGamepad(0)
                assert(gp.connected == true and math.abs(gp.rightTrigger - 0.75) < 0.01)
                orion.input.setActionBlocked("fire", true)

                assert(orion.transform.teleport(0, 0, 0) == true)
                assert(orion.transform.applyImpulse(3, 4, 0) == true)
                local tf = orion.transform.getPlayer()
                assert(tf.valid == true and math.abs(tf.speed - 5.0) < 0.05)

                local cam = orion.camera.get()
                assert(cam.valid == true and cam.fov > 0)
                local proj = orion.camera.worldToScreen(0, 1.75, 15)
                assert(proj.visible == true and math.abs(proj.x - 50.0) < 1.0 and math.abs(proj.y - 50.0) < 1.0)

                orion.notifications.show("Orion v2", "All 4 phases active", 3.0, "success")
                assert(orion.notifications.addWaypoint("wp1", "Target", 0, 2, 15, 0x00E5FFFF) == true)
                assert(orion.notifications.removeWaypoint("wp1") == true)

                -- Phase 2: Inventory, Ship, MultiTool, Save, Missions
                assert(orion.inventory.addItem("exosuit", "GOLD", 500) == true)
                assert(orion.inventory.hasItem("exosuit", "GOLD", 500) == true)
                assert(orion.inventory.removeItem("exosuit", "GOLD", 200) == true)
                assert(orion.inventory.hasItem("exosuit", "GOLD", 300) == true)
                assert(orion.inventory.unlockRecipe("WARP_CELL") == true)
                assert(orion.inventory.hasRecipe("WARP_CELL") == true)
                assert(#orion.inventory.getSlots("exosuit") >= 3)

                assert(orion.ship.setFuel("hyperdrive", 88.5) == true)
                local sh = orion.ship.get()
                assert(sh.valid == true and math.abs(sh.hyperdriveFuel - 88.5) < 0.1)
                assert(orion.ship.summon() == true)

                assert(orion.multitool.setAmmo(42) == true)
                local mt = orion.multitool.get()
                assert(mt.valid == true and mt.ammo == 42)

                local sv = orion.save.getMetadata()
                assert(sv.valid == true and sv.gameMode == "Normal")
                local ms = orion.missions.getActive()
                assert(ms.valid == true and #ms.title > 0)

                -- Phase 3: Entities, Physics Raycast, Scene Spawn, Weather R/W
                local ents = orion.entities.list("sentinel", 100)
                assert(#ents >= 1 and ents[1].hostile == true)
                assert(orion.entities.damage(ents[1].id, 25) == true)
                local hit = orion.physics.raycast(0, 1.5, 0, 0, 0, 1, 50)
                assert(hit.hit == true and hit.entityId == ents[1].id)

                local sid = orion.entities.spawnScene("MODELS/ORION/TURRET.SCENE.MBIN", 5, 0, 5, 0, 0, 0)
                assert(sid > 0)
                assert(orion.entities.despawnScene(sid) == true)

                assert(orion.environment.setTimeOfDay(18.5) == true)
                assert(math.abs(orion.environment.getTimeOfDay() - 18.5) < 0.01)
                assert(orion.environment.freezeTime(true) == true)
                assert(orion.environment.setStorm(true, 0.9) == true)
                assert(orion.environment.setGravity(0.5) == true)
                assert(orion.environment.setFog(0.3) == true)

                -- Phase 4: Base Building & Render Targets
                local bases = orion.base.list()
                assert(#bases >= 1)
                local pid = orion.base.placePart(bases[1].id, "SOLAR_PANEL", 2, 0, 2, 0)
                assert(pid > 0)
                local pwr = orion.base.getPowerStats(bases[1].id)
                assert(pwr.valid == true and pwr.generatedKp >= 100)
                assert(orion.base.removePart(bases[1].id, pid) == true)

                local rt = orion.render.getTargetInfo()
                assert(rt.width > 0 and rt.height > 0 and rt.uniformCount >= 1)

                orion.shaders.clearUniforms()
                orion.runtime.log("INFO", "V2_ALL_4_PHASES_OK")
            end
            return Mod
        )");

        std::string err;
        ORION_TEST_ASSERT(host.LoadDevMod(mod_dir, err) && "v2 expansion mod must load");
        bool saw_v2 = false;
        for (const auto& l : api.logs_) {
            if (l.find("V2_ALL_4_PHASES_OK") != std::string::npos) saw_v2 = true;
        }
        if (!saw_v2) {
            for (const auto& l : api.logs_) std::cerr << "LOG: " << l << "\n";
        }
        ORION_TEST_ASSERT(saw_v2 && "All 4 API expansion phases must pass");
        host.UnloadMod("v2_expansion");
    }

    std::cout << "[TEST 9] Single-File Hotfix System (orion_offsets.ini)...\n";
    {
        auto ini_path = tmp_root / "orion_offsets_test.ini";
        WriteFile(ini_path, R"(
            [Meta]
            enabled = true
            safe_mode = false
            orion_version = 5.0.0
            target_pe_timestamp = 0x12345678

            [Hooks]
            ngui_ui = true
            ship_mesh_refresh = false

            [AOB]
            ngui_layer_ctor = 48 89 ?? 24

            [RVA]
            gApplication = 0x7001234

            [Offsets]
            gapp_player_state = 0x710000
        )");

        auto& cfg = orion::reflection::OffsetsConfig::Instance();
        ORION_TEST_ASSERT(cfg.LoadFromFile(ini_path.string(), 0x12345678) == true);
        ORION_TEST_ASSERT(cfg.IsHookEnabled("ngui_ui", true) == true);
        ORION_TEST_ASSERT(cfg.IsHookEnabled("ship_mesh_refresh", true) == false);
        std::vector<int16_t> pat;
        ORION_TEST_ASSERT(cfg.GetAOB("ngui_layer_ctor", pat) == true && pat.size() == 4 && pat[2] == -1 && pat[0] == 0x48);
        uintptr_t rva = 0;
        ORION_TEST_ASSERT(cfg.GetRVA("gApplication", rva) == true && rva == 0x7001234);
        size_t off = 0;
        ORION_TEST_ASSERT(cfg.GetOffset("gapp_player_state", off) == true && off == 0x710000);

        // Stale PE timestamp must ignore RVA/offset/AOB overrides safely
        ORION_TEST_ASSERT(cfg.LoadFromFile(ini_path.string(), 0x99999999) == true);
        ORION_TEST_ASSERT(cfg.GetRVA("gApplication", rva) == false);
        ORION_TEST_ASSERT(cfg.GetOffset("gapp_player_state", off) == false);
        cfg.Reset();
    }

    std::cout << "[TEST 11] Granular unsafe.memory / unsafe.hooks isolation...\n";
    {
        orion::contract::MockOrionApiV1 api;
        orion::luau::OrionLuauHost host(&api, tmp_root / "storage_iso");

        // Mod requests ONLY unsafe.memory
        auto mem_dir = tmp_root / "iso_mem_mod";
        WriteFile(mem_dir / "orion_mod.json",
                  R"({"id":"iso_mem","version":"1.0.0","api_version":"1.0","entry":"main","permissions":["unsafe.memory"]})");
        WriteFile(mem_dir / "src" / "main.luau", R"(
            local orion = require("@orion/_native")
            local Mod = {}
            function Mod.onBoot()
                assert(orion.unsafe ~= nil, "unsafe table must exist for unsafe.memory")
                assert(orion.unsafe.safeReadInt32 ~= nil, "safeReadInt32 must be exposed")
                assert(orion.unsafe.installDynamicHook == nil, "installDynamicHook must NOT be exposed without unsafe.hooks")
                local ok_hook, _ = pcall(function()
                    orion.rtti.hookVTable("h", "cGcMock", 0)
                end)
                assert(not ok_hook, "rtti.hookVTable must be denied when only unsafe.memory is approved")
                orion.runtime.log("INFO", "ISO_MEM_OK")
            end
            return Mod
        )");
        std::string err;
        ORION_TEST_ASSERT(host.ApproveModPackage(mem_dir, {"unsafe.memory", "unsafe.hooks"}, err));
        ORION_TEST_ASSERT(host.LoadDevMod(mem_dir, err));
        bool saw_mem = false;
        for (const auto& l : api.logs_) if (l.find("ISO_MEM_OK") != std::string::npos) saw_mem = true;
        ORION_TEST_ASSERT(saw_mem && "unsafe.memory isolation check must pass");

        // Mod requests BOTH, but host approves ONLY unsafe.hooks
        auto hooks_dir = tmp_root / "iso_hooks_mod";
        WriteFile(hooks_dir / "orion_mod.json",
                  R"({"id":"iso_hooks","version":"1.0.0","api_version":"1.0","entry":"main","permissions":["unsafe.memory","unsafe.hooks"]})");
        WriteFile(hooks_dir / "src" / "main.luau", R"(
            local orion = require("@orion/_native")
            local Mod = {}
            function Mod.onBoot()
                assert(orion.unsafe ~= nil, "unsafe table must exist for unsafe.hooks")
                assert(orion.unsafe.installDynamicHook ~= nil, "installDynamicHook must be exposed")
                assert(orion.unsafe.safeReadInt32 == nil, "safeReadInt32 must NOT be exposed without memory approval")
                local ok_mem, _ = pcall(function()
                    orion.delta.restoreLiveArrays()
                end)
                assert(not ok_mem, "delta.restoreLiveArrays must be denied when only unsafe.hooks is approved")
                orion.runtime.log("INFO", "ISO_HOOKS_OK")
            end
            return Mod
        )");
        ORION_TEST_ASSERT(host.ApproveModPackage(hooks_dir, {"unsafe.hooks"}, err));
        ORION_TEST_ASSERT(host.LoadDevMod(hooks_dir, err));
        bool saw_hooks = false;
        for (const auto& l : api.logs_) if (l.find("ISO_HOOKS_OK") != std::string::npos) saw_hooks = true;
        ORION_TEST_ASSERT(saw_hooks && "unsafe.hooks isolation check must pass");
    }

    std::cout << "[TEST 12] RFC-8259 JSON escapes & PointerValidator protection checks...\n";
    {
        orion::luau::ModManifest m;
        std::string jerr;
        std::string json = R"({
            "id": "json_test",
            "name": "Line1\nLine2\t\"Quoted\" \u0041",
            "permissions": ["unsafe.\"ignored\"", "unsafe.memory"],
            "sha256_tree": {"a/b.luauc": "deadbeef"}
        })";
        ORION_TEST_ASSERT(orion::luau::ParseManifestJson(json, m, jerr));
        ORION_TEST_ASSERT(m.name == "Line1\nLine2\t\"Quoted\" A");
        ORION_TEST_ASSERT(m.permissions.size() == 2 && m.permissions.count("unsafe.memory") == 1);
        ORION_TEST_ASSERT(m.sha256_tree["a/b.luauc"] == "deadbeef");

        int stack_var = 123;
        ORION_TEST_ASSERT(orion::memory::IsReadableRegion(reinterpret_cast<uintptr_t>(&stack_var), sizeof(stack_var)));
        ORION_TEST_ASSERT(!orion::memory::IsReadableRegion(0x0, 4));
    }

    std::cout << "[TEST 13] Native extension dev loading, ABI check & path-traversal rejection...\n";
    {
        orion::contract::MockOrionApiV1 api;
        orion::luau::OrionLuauHost host(&api, tmp_root / "storage_ext");
        auto ext_src = GetExecutableDir() / "orion_test_ext.dll";
        if (!fs::exists(ext_src)) {
            ext_src = fs::current_path() / "runtime" / "tests" / "orion_test_ext.dll";
        }
        ORION_TEST_ASSERT(fs::exists(ext_src) && "orion_test_ext.dll must exist alongside test executable");
        auto ext_mod = tmp_root / "ext_mod";
        fs::create_directories(ext_mod / "bin");
        fs::copy_file(ext_src, ext_mod / "bin" / "orion_test_ext.dll", fs::copy_options::overwrite_existing);
        WriteFile(ext_mod / "orion_mod.json",
                  R"({"id":"ext_test","version":"1.0.0","api_version":"1.0","entry":"main","permissions":["native.extension"],"native_extensions":["../escape.dll","bin/orion_test_ext.dll"]})");
        WriteFile(ext_mod / "src" / "main.luau", R"(
            local orion = require("@orion/_native")
            local Mod = {}
            function Mod.onBoot()
                assert(orion.ext ~= nil and type(orion.ext.dummyPing) == "function", "dummyPing extension fn must exist")
                orion.ext.dummyPing()
                orion.runtime.log("INFO", "EXT_PING_OK")
            end
            return Mod
        )");
        std::string err;
        ORION_TEST_ASSERT(host.ApproveModPackage(ext_mod, {"native.extension"}, err));
        ORION_TEST_ASSERT(host.LoadDevMod(ext_mod, err));
        bool saw_escape_warn = false;
        bool saw_ping_ok = false;
        for (const auto& l : api.logs_) {
            if (l.find("unsafe path") != std::string::npos) saw_escape_warn = true;
            if (l.find("EXT_PING_OK") != std::string::npos) saw_ping_ok = true;
        }
        ORION_TEST_ASSERT(saw_escape_warn && "Path traversal in native_extensions must be rejected");
        ORION_TEST_ASSERT(saw_ping_ok && "Approved native extension must execute dummyPing");

        // Also verify OrionLuauHost rejects extension missing OrionExt_AbiVersion
        auto no_abi_src = GetExecutableDir() / "orion_test_ext_no_abi.dll";
        ORION_TEST_ASSERT(fs::exists(no_abi_src));
        auto no_abi_mod = tmp_root / "ext_no_abi_mod";
        fs::create_directories(no_abi_mod / "bin");
        fs::copy_file(no_abi_src, no_abi_mod / "bin" / "orion_test_ext_no_abi.dll", fs::copy_options::overwrite_existing);
        WriteFile(no_abi_mod / "orion_mod.json",
                  R"({"id":"ext_no_abi","version":"1.0.0","api_version":"1.0","entry":"main","permissions":["native.extension"],"native_extensions":["bin/orion_test_ext_no_abi.dll"]})");
        WriteFile(no_abi_mod / "src" / "main.luau", "return {}");
        ORION_TEST_ASSERT(host.ApproveModPackage(no_abi_mod, {"native.extension"}, err));
        ORION_TEST_ASSERT(host.LoadDevMod(no_abi_mod, err));
        bool saw_abi_reject = false;
        for (const auto& l : api.logs_) {
            if (l.find("Missing mandatory OrionExt_AbiVersion") != std::string::npos) saw_abi_reject = true;
        }
        ORION_TEST_ASSERT(saw_abi_reject && "OrionLuauHost must reject extension missing OrionExt_AbiVersion");
    }

    std::cout << "[TEST 14] @orion/v1 NMS Service-Oriented API (Exosuit, Starship, Exocraft, World, Environment, HudService, SaveService, TweenService, GameGlobals)...\n";
    {
        orion::contract::MockOrionApiV1 api;
        orion::luau::OrionLuauHost host(&api, tmp_root / "storage_v1");

        auto mod_dir = tmp_root / "orion_v1_nms_mod";
        WriteFile(mod_dir / "orion_mod.json",
                  R"({"id":"orion_v1_nms","version":"1.0.0","api_version":"1.0","entry":"main","max_frame_budget_ms":10.0})");
        WriteFile(mod_dir / "src" / "main.luau", R"(
            local nms = require("@orion/v1")
            local Player = nms:GetService("Player")
            local Exosuit = nms:GetService("Exosuit")
            local Starship = nms:GetService("Starship")
            local Exocraft = nms:GetService("Exocraft")
            local RunService = nms:GetService("RunService")
            local World = nms:GetService("World")
            local Environment = nms:GetService("Environment")
            local TweenService = nms:GetService("TweenService")
            local HudService = nms:GetService("HudService")
            local SaveService = nms:GetService("SaveService")
            local ShaderService = nms:GetService("ShaderService")
            local BuildingService = nms:GetService("BuildingService")
            local InventoryService = nms:GetService("InventoryService")
            local CollectionService = nms:GetService("CollectionService")
            local Debris = nms:GetService("Debris")
            local GameGlobals = nms:GetService("GameGlobals")
            local Vector3 = nms.Vector3
            local Color3 = nms.Color3
            local TweenInfo = nms.TweenInfo
            local Enum = nms.Enum
            local task = nms.task

            local Mod = {}
            local heartbeatCount = 0
            local propChangedVal = 0
            local tweenDone = false
            local delayedRan = false
            local debrisDestroyed = false

            function Mod.onBoot()
                assert(nms.Version == "1.0.0")
                assert(nms.Exosuit == Exosuit)
                assert(#nms:ListServices() >= 18)

                -- Vector3 & Color3 math
                local a = Vector3.new(3, 4, 0)
                assert(math.abs(a.Magnitude - 5.0) < 0.001)
                local c = Color3.fromRGB(0, 229, 255)
                assert(c:ToRGBA(1) == 0x00E5FFFF)

                -- Exosuit speed & property-changed signal
                Exosuit:GetPropertyChangedSignal("RunSpeed"):Connect(function(v)
                    propChangedVal = v
                end)
                Exosuit.RunSpeed = 32
                Exosuit.WalkSpeed = 16
                Exosuit.JetpackMaxSpeed = 40
                assert(math.abs(Exosuit.RunSpeed - 32) < 0.01)
                assert(math.abs(propChangedVal - 32) < 0.01)
                Exosuit:EnableInfiniteSprint(true)
                assert(math.abs(Exosuit.StaminaRate - 0.0) < 0.01)

                -- Starship, Camera, Exocraft, Building, Environment, Inventory, Save, Shader
                Starship.HoverMaxSpeed = 120
                assert(math.abs(Starship.HoverMaxSpeed - 120) < 0.01)
                assert(Starship:SetFuel("hyperdrive", 95) == true)

                World.Camera.FieldOfView = 105
                assert(math.abs(World.Camera.FieldOfView - 105) < 0.01)

                Exocraft.MechJetpackMaxSpeed = 45
                assert(math.abs(Exocraft.MechJetpackMaxSpeed - 45) < 0.01)

                BuildingService.MaxPlanetBaseRadius = 2500
                assert(math.abs(BuildingService.MaxPlanetBaseRadius - 2500) < 0.01)

                Environment.ClockTime = 16.5
                assert(math.abs(Environment.ClockTime - 16.5) < 0.05)
                assert(Environment:SetStorm(true, 0.75) == true)
                assert(Environment:ClearStorm() == true)

                assert(InventoryService:AddItem("GOLD", 250) == true)
                assert(InventoryService:HasItem("GOLD", 250) == true)

                local meta = SaveService:GetMetadata()
                assert(meta.valid == true)
                assert(SaveService:Write("v2_flag", "ok") == true)
                assert(SaveService:Read("v2_flag", "none") == "ok")

                assert(ShaderService:SetUniform("v2_test", 1, 2, 3, 4) == true)
                ShaderService:ClearUniforms()

                -- Verified NMS UI: Vulkan Overlay + Toasts + Waypoints + @orion/screen
                HudService:Notify("Orion v2", "Ready", "success", 2)
                assert(HudService:AddWaypoint("v2wp", "Base", Vector3.new(10, 2, 20), c) == true)
                assert(HudService:RemoveWaypoint("v2wp") == true)
                HudService:SetOverlayVisible(true)
                HudService:BeginFrame()
                HudService:DrawRect(10, 10, 120, 40, c)
                HudService:DrawText(16, 20, "NMS v2 HUD", c, 1.0)
                HudService:EndFrame()
                HudService:SetOverlayVisible(false)

                -- Raycast & Teleport
                assert(Player:Teleport(Vector3.new(0, 0, 0)) == true)
                local hit = World:Raycast(Vector3.new(0, 1.5, 0), Vector3.new(0, 0, 1), 50)
                assert(hit ~= nil and hit.EntityId > 0)

                -- CollectionService
                local dummy = { Name = "Beacon1" }
                CollectionService:AddTag(dummy, "OrionMarker")
                assert(CollectionService:HasTag(dummy, "OrionMarker") == true)
                assert(#CollectionService:GetTagged("OrionMarker") == 1)

                -- GameGlobals dynamic proxy
                GameGlobals.gravitygun.PushPower = 999
                assert(math.abs(GameGlobals.gravitygun.PushPower - 999) < 0.01)

                -- TweenService, RunService.Heartbeat, task.delay, Debris
                RunService.Heartbeat:Connect(function(dt, tick)
                    heartbeatCount += 1
                end)

                local tw = TweenService:Create(Exosuit, TweenInfo.new(0.05, Enum.EasingStyle.Quad, Enum.EasingDirection.Out), { RunSpeed = 64 })
                tw.Completed:Once(function(status)
                    if status == "Completed" then tweenDone = true end
                end)
                tw:Play()

                task.delay(0.03, function()
                    delayedRan = true
                end)

                Debris:AddItem({ Destroy = function() debrisDestroyed = true end }, 0.04)

                require("@orion/_native").runtime.log("INFO", "V2_BOOT_OK")
            end

            function Mod.onUnload()
                assert(heartbeatCount >= 5, "Heartbeat must have fired")
                assert(tweenDone == true, "Tween must have completed")
                assert(math.abs(Exosuit.RunSpeed - 64) < 0.5, "Tween must have reached 64")
                assert(delayedRan == true, "task.delay must have executed")
                assert(debrisDestroyed == true, "Debris must have destroyed item")
                nms:Shutdown()
                require("@orion/_native").runtime.log("INFO", "V2_SHUTDOWN_OK")
            end

            return Mod
        )");

        std::string err;
        if (!host.LoadDevMod(mod_dir, err)) {
            std::cerr << "LoadDevMod error: " << err << "\n";
            for (const auto& l : api.logs_) std::cerr << "LOG: " << l << "\n";
        }
        ORION_TEST_ASSERT(err.empty() && "@orion/v1 mod must load cleanly");
        for (int i = 1; i <= 6; ++i) {
            host.StepOnce(0.016, i);
        }
        host.UnloadMod("orion_v1_nms");

        bool saw_boot = false, saw_shutdown = false;
        for (const auto& l : api.logs_) {
            if (l.find("V2_BOOT_OK") != std::string::npos) saw_boot = true;
            if (l.find("V2_SHUTDOWN_OK") != std::string::npos) saw_shutdown = true;
        }
        ORION_TEST_ASSERT(saw_boot && saw_shutdown && "@orion/v1 full lifecycle must pass");
    }

    std::cout << "[TEST 15] Strict JSON Parser (S8: duplicate keys, invalid escapes, trailing garbage, depth bomb, type mismatch)...\n";
    {
        orion::luau::ModManifest m;
        std::string jerr;
        nlohmann::json parsed;

        // Valid escapes + EscapeJsonStr control char escaping
        std::string ctrl_sample = std::string("a\b\f\n\r\t\"\\") + std::string(1, '\x01') + std::string(1, '\x1f');
        std::string escaped = orion::luau::EscapeJsonStr(ctrl_sample);
        ORION_TEST_ASSERT(escaped.find("\\b") != std::string::npos);
        ORION_TEST_ASSERT(escaped.find("\\f") != std::string::npos);
        ORION_TEST_ASSERT(escaped.find("\\u0001") != std::string::npos);
        ORION_TEST_ASSERT(escaped.find("\\u001f") != std::string::npos);
        ORION_TEST_ASSERT(orion::luau::StrictParseJson("{\"s\":\"" + escaped + "\"}", parsed, jerr));
        ORION_TEST_ASSERT(parsed["s"].get<std::string>() == ctrl_sample);

        // Duplicate top-level and nested keys rejected
        ORION_TEST_ASSERT(!orion::luau::ParseManifestJson(R"({"id":"a","id":"b"})", m, jerr));
        ORION_TEST_ASSERT(jerr.find("Duplicate") != std::string::npos);
        ORION_TEST_ASSERT(!orion::luau::ParseManifestJson(R"({"id":"a","sha256_tree":{"x":"1","x":"2"}})", m, jerr));
        ORION_TEST_ASSERT(jerr.find("Duplicate") != std::string::npos);

        // Invalid escapes, control chars, trailing garbage, unclosed structures
        const std::string bad_hex_esc = R"({"id":"a\x41"})";
        const std::string bad_q_esc = R"({"id":"a\q"})";
        const std::string bad_u_esc = R"({"id":"a\u12"})";
        const std::string bad_ctrl = "{\"id\":\"a\x07\"}";
        const std::string bad_trail = R"({"id":"a"} garbage)";
        const std::string bad_nest = R"({"id":"a","permissions":["x"})";
        const std::string bad_trunc = R"({"id":"a",)";
        ORION_TEST_ASSERT(!orion::luau::ParseManifestJson(bad_hex_esc, m, jerr));
        ORION_TEST_ASSERT(!orion::luau::ParseManifestJson(bad_q_esc, m, jerr));
        ORION_TEST_ASSERT(!orion::luau::ParseManifestJson(bad_u_esc, m, jerr));
        ORION_TEST_ASSERT(!orion::luau::ParseManifestJson(bad_ctrl, m, jerr));
        ORION_TEST_ASSERT(!orion::luau::ParseManifestJson(bad_trail, m, jerr));
        ORION_TEST_ASSERT(!orion::luau::ParseManifestJson(bad_nest, m, jerr));
        ORION_TEST_ASSERT(!orion::luau::ParseManifestJson(bad_trunc, m, jerr));

        // Depth bomb rejected
        std::string deep(100, '[');
        deep += "1";
        deep += std::string(100, ']');
        ORION_TEST_ASSERT(!orion::luau::StrictParseJson(deep, parsed, jerr, 64));

        // Type mismatches rejected
        ORION_TEST_ASSERT(!orion::luau::ParseManifestJson(R"({"id":123})", m, jerr));
        ORION_TEST_ASSERT(!orion::luau::ParseManifestJson(R"({"id":"a","permissions":"unsafe.memory"})", m, jerr));
        ORION_TEST_ASSERT(!orion::luau::ParseManifestJson(R"({"id":"a","sha256_tree":[]})", m, jerr));

        // TryPushStrictJson rejects malformed JSON, PushSimpleJsonObject preserves {} on empty/whitespace
        lua_State* L = luaL_newstate();
        ORION_TEST_ASSERT(L != nullptr);
        std::string lerr;
        const std::string dup_k = R"({"k":1,"k":2})";
        const std::string bad_k_esc = R"({"k":"bad\q"})";
        ORION_TEST_ASSERT(!orion::luau::TryPushStrictJson(L, dup_k, lerr));
        ORION_TEST_ASSERT(!orion::luau::TryPushStrictJson(L, bad_k_esc, lerr));
        ORION_TEST_ASSERT(orion::luau::TryPushStrictJson(L, R"({"k":42})", lerr));
        ORION_TEST_ASSERT(lua_istable(L, -1));
        lua_pop(L, 1);
        orion::luau::PushSimpleJsonObject(L, "   \t\n  ");
        ORION_TEST_ASSERT(lua_istable(L, -1));
        lua_close(L);
    }

    std::cout << "[TEST 16] Prober & Hook Isolation (S1, S6: allow_unsafe_hooks, detachOwn vs detachAll, unintercept)...\n";
    {
        orion::contract::MockOrionApiV1 api;
        orion::luau::OrionLuauHost host(&api, tmp_root / "storage_prober");
        host.Rtti().RegisterSyntheticClass("ship", "cGcShipB", 0x4BC1000, 8, {{1, 0x111000}});
        host.Rtti().RegisterSyntheticClass("ship", "cGcShipC", 0x4BC2000, 8, {{1, 0x222000}});

        // Mod without unsafe.hooks: all prober methods + rtti.unintercept must fail
        auto no_hooks_dir = tmp_root / "prober_no_hooks";
        WriteFile(no_hooks_dir / "orion_mod.json",
                  R"({"id":"prober_no_hooks","version":"1.0.0","api_version":"1.0","entry":"main"})");
        WriteFile(no_hooks_dir / "src" / "main.luau", R"(
            local orion = require("@orion/_native")
            local Mod = {}
            function Mod.onBoot()
                local ok1 = pcall(function() orion.prober.attach("cGcShipB", 4) end)
                local ok2 = pcall(function() orion.prober.setTag("TAG") end)
                local ok3 = pcall(function() orion.prober.ingest("PROBE_cGcShipB_1|rcx=0x1") end)
                local ok4 = pcall(function() orion.prober.confirmed() end)
                local ok5 = pcall(function() orion.prober.detachOwn() end)
                local ok6 = pcall(function() orion.prober.detachAll() end)
                local ok7 = pcall(function() orion.rtti.unintercept(1) end)
                assert(not ok1 and not ok2 and not ok3 and not ok4 and not ok5 and not ok6 and not ok7)
                orion.runtime.log("INFO", "PROBER_DENIED_OK")
            end
            return Mod
        )");
        std::string err;
        ORION_TEST_ASSERT(host.LoadDevMod(no_hooks_dir, err));
        bool saw_denied = false;
        for (const auto& l : api.logs_) if (l.find("PROBER_DENIED_OK") != std::string::npos) saw_denied = true;
        ORION_TEST_ASSERT(saw_denied);

        // Two authorized mods: detachOwn only removes caller's probes; unintercept cannot remove another mod's intercept
        auto mod_c_dir = tmp_root / "prober_mod_c";
        WriteFile(mod_c_dir / "orion_mod.json",
                  R"({"id":"prober_mod_c","version":"1.0.0","api_version":"1.0","entry":"main","permissions":["unsafe.hooks"]})");
        WriteFile(mod_c_dir / "src" / "main.luau", R"(
            local orion = require("@orion/_native")
            local Mod = {}
            function Mod.onBoot()
                assert(orion.prober.attach("cGcShipC", 4) == 1)
                local id = orion.rtti.intercept("cGcShipC", 1, { before = function(_ctx) end })
                orion.services.register("mod_c.intercept_id", function() return { id = id } end)
                orion.services.register("mod_c.check_probe", function()
                    orion.prober.setTag("TAG_C")
                    local ing = orion.prober.ingest("PROBE_cGcShipC_1|rcx=0x200")
                    local conf = orion.prober.confirmed()
                    return { ing = ing, count = #conf, cls = (#conf > 0 and conf[1].className or "") }
                end)
                orion.services.register("mod_c.detach_all", function()
                    return { removed = orion.prober.detachAll() }
                end)
            end
            return Mod
        )");
        ORION_TEST_ASSERT(host.ApproveModPackage(mod_c_dir, {"unsafe.hooks"}, err));
        ORION_TEST_ASSERT(host.LoadDevMod(mod_c_dir, err));

        auto mod_b_dir = tmp_root / "prober_mod_b";
        WriteFile(mod_b_dir / "orion_mod.json",
                  R"({"id":"prober_mod_b","version":"1.0.0","api_version":"1.0","entry":"main","permissions":["unsafe.hooks"]})");
        WriteFile(mod_b_dir / "src" / "main.luau", R"(
            local orion = require("@orion/_native")
            local Mod = {}
            function Mod.onBoot()
                assert(orion.prober.attach("cGcShipB", 4) == 1)
                local c_info = orion.services.call("mod_c.intercept_id", {})
                assert(c_info ~= nil and c_info.id > 0)
                assert(orion.rtti.unintercept(c_info.id) == false, "Cannot unintercept another mod's intercept")

                local own_removed = orion.prober.detachOwn()
                assert(own_removed == 1, "detachOwn must remove only mod B's probe")
                assert(orion.prober.ingest("PROBE_cGcShipB_1|rcx=0x100") == false, "Mod B's probe must be detached")

                local c_res = orion.services.call("mod_c.check_probe", {})
                assert(c_res ~= nil and c_res.ing == true and c_res.count == 1 and c_res.cls == "cGcShipC")

                local all_res = orion.services.call("mod_c.detach_all", {})
                assert(all_res ~= nil and all_res.removed == 1)
                assert(orion.prober.ingest("PROBE_cGcShipC_1|rcx=0x300") == false)
                orion.runtime.log("INFO", "PROBER_ISOLATION_OK")
            end
            return Mod
        )");
        ORION_TEST_ASSERT(host.ApproveModPackage(mod_b_dir, {"unsafe.hooks"}, err));
        ORION_TEST_ASSERT(host.LoadDevMod(mod_b_dir, err));
        bool saw_iso = false;
        for (const auto& l : api.logs_) if (l.find("PROBER_ISOLATION_OK") != std::string::npos) saw_iso = true;
        ORION_TEST_ASSERT(saw_iso);
    }

    std::cout << "[TEST 17] Composite Capability Approval Persistence & Hash/Version Invalidation (S2)...\n";
    {
        fs::path approvals_path = tmp_root / "test_mod_approvals.json";
        std::wstring approvals_w = approvals_path.wstring();
        SetTestEnvVar(L"ORION_APPROVALS_PATH", approvals_w.c_str());

        auto comp_dir = tmp_root / "composite_mod";
        WriteFile(comp_dir / "orion_mod.json",
                  R"({"id":"comp_mod","version":"1.0.0","api_version":"1.0","entry":"main","permissions":["unsafe.memory","unsafe.hooks"]})");
        WriteFile(comp_dir / "src" / "main.luau", R"(
            local orion = require("@orion/_native")
            local Mod = {}
            function Mod.onBoot()
                local mem_ok = (orion.unsafe ~= nil and orion.unsafe.safeReadInt32 ~= nil)
                local hook_ok = (orion.unsafe ~= nil and orion.unsafe.installDynamicHook ~= nil)
                orion.runtime.log("INFO", "COMP_STATE mem=" .. tostring(mem_ok) .. " hook=" .. tostring(hook_ok))
            end
            return Mod
        )");

        {
            orion::contract::MockOrionApiV1 api;
            orion::luau::OrionLuauHost host(&api, tmp_root / "storage_comp1");
            std::string err;
            ORION_TEST_ASSERT(host.ApproveModPackage(comp_dir, {"unsafe.memory"}, err));
            ORION_TEST_ASSERT(host.LoadDevMod(comp_dir, err));
            bool matched = false;
            for (const auto& l : api.logs_) if (l.find("COMP_STATE mem=true hook=false") != std::string::npos) matched = true;
            ORION_TEST_ASSERT(matched && "Approved unsafe.memory must work while unapproved unsafe.hooks is denied");
        }

        // Verify persisted schema_version & approvals across a brand-new host instance
        ORION_TEST_ASSERT(fs::exists(approvals_path));
        {
            std::ifstream af(approvals_path, std::ios::binary);
            std::ostringstream ss;
            ss << af.rdbuf();
            nlohmann::json aj;
            std::string aerr;
            ORION_TEST_ASSERT(orion::luau::StrictParseJson(ss.str(), aj, aerr));
            ORION_TEST_ASSERT(aj["schema_version"] == "1.0.0");
            ORION_TEST_ASSERT(aj["approvals"].is_array() && aj["approvals"].size() == 1);
            ORION_TEST_ASSERT(aj["approvals"][0]["package_sha256"].get<std::string>().size() == 64);

            orion::contract::MockOrionApiV1 api;
            orion::luau::OrionLuauHost host_reloaded(&api, tmp_root / "storage_comp2");
            std::string err;
            ORION_TEST_ASSERT(host_reloaded.LoadDevMod(comp_dir, err));
            bool matched = false;
            for (const auto& l : api.logs_) if (l.find("COMP_STATE mem=true hook=false") != std::string::npos) matched = true;
            ORION_TEST_ASSERT(matched && "Persisted approval must survive new OrionLuauHost instance");
        }

        // 1-byte tamper in main.luau invalidates package_sha256 approval
        WriteFile(comp_dir / "src" / "main.luau", R"(
            local orion = require("@orion/_native")
            local Mod = {}
            function Mod.onBoot()
                local mem_ok = (orion.unsafe ~= nil and orion.unsafe.safeReadInt32 ~= nil)
                local hook_ok = (orion.unsafe ~= nil and orion.unsafe.installDynamicHook ~= nil)
                orion.runtime.log("INFO", "COMP_STATE mem=" .. tostring(mem_ok) .. " hook=" .. tostring(hook_ok) .. " ")
            end
            return Mod
        )");
        {
            orion::contract::MockOrionApiV1 api;
            orion::luau::OrionLuauHost host_tamper(&api, tmp_root / "storage_comp3");
            std::string err;
            ORION_TEST_ASSERT(host_tamper.LoadDevMod(comp_dir, err));
            bool denied = false;
            for (const auto& l : api.logs_) if (l.find("COMP_STATE mem=false hook=false") != std::string::npos) denied = true;
            ORION_TEST_ASSERT(denied && "1-byte source change must invalidate composite approval");
        }

        // api_version bump invalidates approval even if source is restored
        WriteFile(comp_dir / "src" / "main.luau", R"(
            local orion = require("@orion/_native")
            local Mod = {}
            function Mod.onBoot()
                local mem_ok = (orion.unsafe ~= nil and orion.unsafe.safeReadInt32 ~= nil)
                local hook_ok = (orion.unsafe ~= nil and orion.unsafe.installDynamicHook ~= nil)
                orion.runtime.log("INFO", "COMP_STATE mem=" .. tostring(mem_ok) .. " hook=" .. tostring(hook_ok))
            end
            return Mod
        )");
        WriteFile(comp_dir / "orion_mod.json",
                  R"({"id":"comp_mod","version":"1.0.0","api_version":"1.1","entry":"main","permissions":["unsafe.memory","unsafe.hooks"]})");
        {
            orion::contract::MockOrionApiV1 api;
            orion::luau::OrionLuauHost host_ver(&api, tmp_root / "storage_comp4");
            std::string err;
            ORION_TEST_ASSERT(host_ver.LoadDevMod(comp_dir, err));
            bool denied = false;
            for (const auto& l : api.logs_) if (l.find("COMP_STATE mem=false hook=false") != std::string::npos) denied = true;
            ORION_TEST_ASSERT(denied && "api_version change must invalidate composite approval");
        }

        SetTestEnvVar(L"ORION_APPROVALS_PATH", nullptr);
    }

    std::cout << "[TEST 18] Native Extension UnloadAll SEH & Mandatory OrionExt_AbiVersion (S3)...\n";
    {
        fs::path exe_dir = GetExecutableDir();
        fs::path no_abi_dll = exe_dir / "orion_test_ext_no_abi.dll";
        fs::path crash_dll = exe_dir / "orion_test_ext_crash_shutdown.dll";
        ORION_TEST_ASSERT(fs::exists(no_abi_dll) && "orion_test_ext_no_abi.dll must be built");
        ORION_TEST_ASSERT(fs::exists(crash_dll) && "orion_test_ext_crash_shutdown.dll must be built");

        orion::extensions::OrionExtHostAPI_v1 ext_api{};
        ext_api.abi_version = orion::extensions::ORION_EXT_ABI_VERSION;
        ext_api.mod_id = "ext_seh_test";
        ext_api.host_ctx = nullptr;
        ext_api.log_fn = [](const char*, const char*, const char*) {};
        ext_api.register_luau_fn = [](void*, const char*, int (*)(lua_State*)) -> bool { return true; };

        orion::extensions::NativeExtensionHost ext_host;
        std::string err;
        ORION_TEST_ASSERT(!ext_host.LoadForMod("ext_seh_test", no_abi_dll.string(), ext_api, err));
        ORION_TEST_ASSERT(err.find("OrionExt_AbiVersion") != std::string::npos);
        ORION_TEST_ASSERT(ext_host.LoadedCount() == 0);

        ORION_TEST_ASSERT(ext_host.LoadForMod("ext_seh_test", crash_dll.string(), ext_api, err));
        ORION_TEST_ASSERT(ext_host.LoadedCount() == 1);
        ext_host.UnloadAll(); // Must survive Access Violation in OrionExt_Shutdown via CallShutdownGuarded
        ORION_TEST_ASSERT(ext_host.LoadedCount() == 0);
    }

    std::cout << "[TEST 19] Injector DLL Identity Validation (S5: canonical path, SHA-256, PE headers, remote export)...\n";
    {
        fs::path valid_dll = GetExecutableDir() / "orion_test_ext.dll";
        ORION_TEST_ASSERT(fs::exists(valid_dll));

        // Canonical path equivalence vs distinct copy
        fs::path dotdot_path = valid_dll.parent_path() / ".." / valid_dll.parent_path().filename() / "orion_test_ext.dll";
        ORION_TEST_ASSERT(orion::bootstrap::AreCanonicalPathsEqual(valid_dll.wstring(), dotdot_path.wstring()));

        fs::path copied_dll = tmp_root / "copy_orion_test_ext.dll";
        fs::copy_file(valid_dll, copied_dll, fs::copy_options::overwrite_existing);
        ORION_TEST_ASSERT(!orion::bootstrap::AreCanonicalPathsEqual(valid_dll.wstring(), copied_dll.wstring()));

        std::string sha_orig, sha_copy;
        ORION_TEST_ASSERT(orion::bootstrap::ComputeFileSha256Hex(valid_dll.wstring(), sha_orig));
        ORION_TEST_ASSERT(orion::bootstrap::ComputeFileSha256Hex(copied_dll.wstring(), sha_copy));
        ORION_TEST_ASSERT(sha_orig == sha_copy);

        // Live in-process validation using LoadLibraryW + GetCurrentProcess()
        HMODULE hLoaded = LoadLibraryW(valid_dll.wstring().c_str());
        ORION_TEST_ASSERT(hLoaded != nullptr);

        auto remote_mod = orion::bootstrap::FindRemoteModuleInfo(GetCurrentProcessId(), L"orion_test_ext.dll");
        ORION_TEST_ASSERT(remote_mod.found && remote_mod.base == reinterpret_cast<uintptr_t>(hLoaded));

        orion::bootstrap::PeIdentity remote_pe{};
        std::string val_err;
        ORION_TEST_ASSERT(orion::bootstrap::ValidateRemoteDllIdentity(
            GetCurrentProcess(), remote_mod, valid_dll.wstring(), "OrionExt_Init", remote_pe, val_err));
        ORION_TEST_ASSERT(remote_pe.valid && remote_pe.export_rva > 0);

        // Mismatch 1: canonical path mismatch (same bytes, different path)
        ORION_TEST_ASSERT(!orion::bootstrap::ValidateRemoteDllIdentity(
            GetCurrentProcess(), remote_mod, copied_dll.wstring(), "OrionExt_Init", remote_pe, val_err));
        ORION_TEST_ASSERT(val_err.find("path mismatch") != std::string::npos);

        // Mismatch 2: tampered copy (SHA-256 + PE TimeDateStamp mismatch)
        {
            std::fstream pf(copied_dll, std::ios::in | std::ios::out | std::ios::binary);
            IMAGE_DOS_HEADER dos{};
            pf.read(reinterpret_cast<char*>(&dos), sizeof(dos));
            ORION_TEST_ASSERT(dos.e_magic == IMAGE_DOS_SIGNATURE);
            std::streamoff ts_off = static_cast<std::streamoff>(dos.e_lfanew) +
                                    static_cast<std::streamoff>(offsetof(IMAGE_NT_HEADERS64, FileHeader)) +
                                    static_cast<std::streamoff>(offsetof(IMAGE_FILE_HEADER, TimeDateStamp));
            pf.seekg(ts_off, std::ios::beg);
            uint32_t ts = 0;
            pf.read(reinterpret_cast<char*>(&ts), sizeof(ts));
            ts ^= 0x12345678U;
            pf.seekp(ts_off, std::ios::beg);
            pf.write(reinterpret_cast<const char*>(&ts), sizeof(ts));
        }
        ORION_TEST_ASSERT(orion::bootstrap::ComputeFileSha256Hex(copied_dll.wstring(), sha_copy));
        ORION_TEST_ASSERT(sha_orig != sha_copy);

        auto spoofed_remote = remote_mod;
        spoofed_remote.exe_path = copied_dll.wstring();
        ORION_TEST_ASSERT(!orion::bootstrap::ValidateRemoteDllIdentity(
            GetCurrentProcess(), spoofed_remote, copied_dll.wstring(), "OrionExt_Init", remote_pe, val_err));
        ORION_TEST_ASSERT(val_err.find("TimeDateStamp") != std::string::npos);

        // Mismatch 3: missing export
        ORION_TEST_ASSERT(!orion::bootstrap::ValidateRemoteDllIdentity(
            GetCurrentProcess(), remote_mod, valid_dll.wstring(), "Orion_MissingExport", remote_pe, val_err));

        FreeLibrary(hLoaded);
    }

    std::cout << "[TEST 20] ModAlloc Overflow & osize Guard (C1)...\n";
    {
        orion::luau::LuauModInstance mod;
        mod.max_memory_bytes = 1024;
        mod.allocated_bytes = 100;

        // ptr == nullptr with non-zero Luau type tag in osize MUST NOT subtract osize
        void* p = orion::luau::internal::ModAlloc(&mod, nullptr, 6 /*LUA_TTABLE*/, 4);
        ORION_TEST_ASSERT(p != nullptr);
        ORION_TEST_ASSERT(mod.allocated_bytes == 104);

        // Overflow checks near SIZE_MAX must fail cleanly without wrapping allocated_bytes
        ORION_TEST_ASSERT(orion::luau::internal::ModAlloc(&mod, p, 4, (std::numeric_limits<size_t>::max)()) == nullptr);
        ORION_TEST_ASSERT(mod.allocated_bytes == 104);
        ORION_TEST_ASSERT(orion::luau::internal::ModAlloc(&mod, nullptr, 8, (std::numeric_limits<size_t>::max)()) == nullptr);
        ORION_TEST_ASSERT(mod.allocated_bytes == 104);

        // Shrink and free
        void* p2 = orion::luau::internal::ModAlloc(&mod, p, 4, 2);
        ORION_TEST_ASSERT(p2 != nullptr);
        ORION_TEST_ASSERT(mod.allocated_bytes == 102);

        ORION_TEST_ASSERT(orion::luau::internal::ModAlloc(&mod, p2, 2, 0) == nullptr);
        ORION_TEST_ASSERT(mod.allocated_bytes == 100);
        ORION_TEST_ASSERT(orion::luau::internal::ModAlloc(&mod, nullptr, 99, 0) == nullptr);
        ORION_TEST_ASSERT(mod.allocated_bytes == 100);
    }

    std::cout << "[TEST 21] @orion/v1 runtime.log & global print routing...\n";
    {
        orion::contract::MockOrionApiV1 api;
        orion::luau::OrionLuauHost host(&api, tmp_root / "storage_print");

        auto mod_dir = tmp_root / "orion_v1_print_mod";
        WriteFile(mod_dir / "orion_mod.json",
                  R"({"id":"orion_v1_print","version":"1.0.0","api_version":"1.0","entry":"main"})");
        WriteFile(mod_dir / "src" / "main.luau", R"(
            local orion = require("@orion/v1")
            local Mod = {}
            function Mod.onBoot()
                orion.runtime.log("INFO", "hello_runtime_log")
                print("hello_print", 42, true)
                local p = orion:GetService("Player")
                assert(type(p.Units) == "number")
                assert(type(p:GetSnapshot()) == "table")
                local u = orion:GetService("UniverseService")
                assert(type(u:GetSnapshot()) == "table")
                local env = orion:GetService("Environment")
                assert(type(env:GetTelemetry()) == "table")
                assert(type(env:GetBiome()) == "table")
            end
            return Mod
        )");

        std::string err;
        ORION_TEST_ASSERT(host.LoadDevMod(mod_dir, err));
        bool saw_runtime_log = false;
        bool saw_print = false;
        for (const auto& l : api.logs_) {
            if (l.find("hello_runtime_log") != std::string::npos) saw_runtime_log = true;
            if (l.find("hello_print\t42\ttrue") != std::string::npos) saw_print = true;
        }
        ORION_TEST_ASSERT(saw_runtime_log && "@orion/v1 must expose orion.runtime.log");
        ORION_TEST_ASSERT(saw_print && "global print() must route to host logger");
    }

    std::cout << "[TEST 22] InlineDetour x64 RIP-relative instruction relocation...\n";
    {
        uint8_t* fn_mem = reinterpret_cast<uint8_t*>(
            VirtualAlloc(nullptr, 128, MEM_COMMIT | MEM_RESERVE, PAGE_EXECUTE_READWRITE));
        ORION_TEST_ASSERT(fn_mem != nullptr);
        // Function at fn_mem:
        //   0x00: 48 8D 05 29 00 00 00   lea rax, [rip + 0x29] -> points to fn_mem + 0x30
        //   0x07: 90 90 90 90 90 90 90   7x nop (total 14 bytes)
        //   0x0E: C3                     ret
        static const uint8_t kOrigCode[] = {
            0x48, 0x8D, 0x05, 0x29, 0x00, 0x00, 0x00,
            0x90, 0x90, 0x90, 0x90, 0x90, 0x90, 0x90,
            0xC3
        };
        std::memcpy(fn_mem, kOrigCode, sizeof(kOrigCode));
        uintptr_t expected_ptr = reinterpret_cast<uintptr_t>(fn_mem + 0x30);

        // Detour stub at fn_mem + 0x60: simply returns 0x1234 (B8 34 12 00 00 C3)
        uint8_t* detour_mem = fn_mem + 0x60;
        static const uint8_t kDetourCode[] = { 0xB8, 0x34, 0x12, 0x00, 0x00, 0xC3 };
        std::memcpy(detour_mem, kDetourCode, sizeof(kDetourCode));

        orion::core::HookEntry entry{};
        void* tramp_ptr = nullptr;
        ORION_TEST_ASSERT(orion::core::InstallDetour(
            reinterpret_cast<uintptr_t>(fn_mem), detour_mem, 14, entry, &tramp_ptr, nullptr));
        ORION_TEST_ASSERT(tramp_ptr != nullptr);

        using FnType = uintptr_t(*)();
        auto fn_detoured = reinterpret_cast<FnType>(fn_mem);
        auto fn_tramp = reinterpret_cast<FnType>(tramp_ptr);
        ORION_TEST_ASSERT(fn_detoured() == 0x1234);
        ORION_TEST_ASSERT(fn_tramp() == expected_ptr && "Trampoline must relocate RIP-relative LEA");

        orion::core::RemoveDetour(entry, nullptr);
        ORION_TEST_ASSERT(fn_detoured() == expected_ptr);
        VirtualFree(fn_mem, 0, MEM_RELEASE);
    }

    // -------------------------------------------------------------------------
    // TEST 23: ModHealthRegistry Update Detection, Quarantine & RTTI Fallback
    // -------------------------------------------------------------------------
    std::cout << "[TEST 23] ModHealthRegistry update detection, quarantine & RTTI fallback...\n";
    {
        auto& hr = orion::diagnostics::ModHealthRegistry::Instance();
        hr.Reset();
        const fs::path health_dir = tmp_root / "health_test";
        orion::diagnostics::ExecutableFingerprint fp1{0x11111111u, 0x200000u, 0xABCDEF01ULL, true};
        ORION_TEST_ASSERT(!hr.BeginSession(health_dir.string(), fp1, "5.0.0.1"));
        ORION_TEST_ASSERT(!hr.IsNmsUpdated());

        hr.QuarantineMod("broken_mod", "BOOT_ERROR", "syntax error at line 1", "main.luau");
        hr.RecordModHealthy("good_mod");
        hr.FlushReport();
        ORION_TEST_ASSERT(hr.IsQuarantined("broken_mod"));
        ORION_TEST_ASSERT(fs::exists(health_dir / "mod_health_report.json"));
        ORION_TEST_ASSERT(fs::exists(health_dir / "quarantined_mods.json"));

        // Re-enter same NMS version -> quarantine persists
        ORION_TEST_ASSERT(!hr.BeginSession(health_dir.string(), fp1, "5.0.0.1"));
        ORION_TEST_ASSERT(hr.IsQuarantined("broken_mod"));

        // NMS updates (different PE timestamp & hash) -> nms_updated=true & quarantine cleared
        orion::diagnostics::ExecutableFingerprint fp2{0x22222222u, 0x210000u, 0xABCDEF02ULL, true};
        ORION_TEST_ASSERT(hr.BeginSession(health_dir.string(), fp2, "5.0.0.2"));
        ORION_TEST_ASSERT(hr.IsNmsUpdated());
        ORION_TEST_ASSERT(!hr.IsQuarantined("broken_mod"));
        hr.Reset();

        // RTTI class & field fallback
        orion::luau::OrionLuauRtti rtti;
        rtti.RegisterSyntheticClass("player", "cGcPlayerState", 0x123400, 10, {{2, 0x567800}});
        rtti.RegisterClassAlias("cGcPlayerStateLegacy", "cGcPlayerState");
        ORION_TEST_ASSERT(rtti.GetVTableRva("cGcPlayerStateLegacy") == 0x123400);
        ORION_TEST_ASSERT(rtti.GetMethodRva("GcPlayerState", 2) == 0x567800);

        rtti.RegisterFieldAlias("mHealthOld", "miHealth");
        std::string resolved_field;
        ORION_TEST_ASSERT(rtti.ResolveFieldWithFallback("mHealthOld", {"miHealth", "miShield"}, resolved_field));
        ORION_TEST_ASSERT(resolved_field == "miHealth");
        ORION_TEST_ASSERT(rtti.ResolveFieldWithFallback("m_Shield", {"miHealth", "Shield"}, resolved_field));
        ORION_TEST_ASSERT(resolved_field == "Shield");
    }

    fs::remove_all(tmp_root);
    std::cout << "[ALL TESTS PASSED] Orion NLM Runtime verified!\n";
    return 0;
    } catch (const std::exception& ex) {
        std::cerr << "[TEST FAILURE] " << ex.what() << "\n";
        return 1;
    }
}
