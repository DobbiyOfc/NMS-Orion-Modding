// Headless verification suite for Orion NLM Runtime:
// 1. Sandbox isolation (no io/os.execute, parent require blocked, orion.unsafe denied by default)
// 2. Selective Luau CodeGen + Versioned API v1 + Capability Degradation
// 3. Budgeted Scheduler (UI event-driven, Interval, Cooperative Async Coroutine, CPU Watchdog)
// 4. Closed .orionmod bytecode loading & SHA-256 tamper rejection
// 5. NaniteHud pilot mod end-to-end simulation (hotkey -> button -> nanites -> storage)

#include <cassert>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>

#include "native/api_contract/MockOrionApiV1.h"
#include "native/luau/OrionLuauHost.h"
#include "native/reflection/OrionOffsetsConfig.h"

namespace fs = std::filesystem;

static void WriteFile(const fs::path& p, const std::string& content) {
    fs::create_directories(p.parent_path());
    std::ofstream f(p, std::ios::binary);
    f << content;
}

int main(int argc, char** argv) {
    fs::path tmp_root = fs::temp_directory_path() / "orion_luau_test_run";
    fs::remove_all(tmp_root);
    fs::create_directories(tmp_root);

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
        assert(host.LoadDevMod(mod_dir, err) && "Sandbox mod should load");
        bool saw_ok = false;
        for (const auto& l : api.logs_) {
            if (l.find("SANDBOX_OK") != std::string::npos) saw_ok = true;
        }
        if (!saw_ok) {
            for (const auto& l : api.logs_) std::cerr << "LOG: " << l << "\n";
        }
        assert(saw_ok && "Sandbox checks must pass");

        // Now approve unsafe and verify access works
        host.ApproveUnsafeForMod("sandbox_test", true);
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
        assert(host.ReloadMod("sandbox_test", err));
        bool saw_unsafe = false;
        for (const auto& l : api.logs_) if (l.find("UNSAFE_APPROVED_OK") != std::string::npos) saw_unsafe = true;
        assert(saw_unsafe && "Approved unsafe access must succeed");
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
        assert(host.LoadDevMod(mod_dir, err));
        host.StepOnce(0.016, 1);
        host.StepOnce(0.016, 2);

        const auto* st = host.GetModStats("sched_test");
        assert(st != nullptr && st->budget_overruns >= 1 && "Watchdog must catch runaway infinite loop");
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
        assert(host.LoadDevMod(mod_dir, err));
        assert(api.player_.nanites == 250 && "Nanites must not change when capability unavailable");
    }

    if (argc >= 2 && fs::exists(argv[1])) {
        std::cout << "[TEST 4] Closed .orionmod pilot (NaniteHud.orionmod)...\n";
        orion::contract::MockOrionApiV1 api;
        orion::luau::OrionLuauHost host(&api, tmp_root / "storage4");

        std::string err;
        assert(host.LoadClosedMod(argv[1], err) && "Closed NaniteHud.orionmod must load and pass SHA-256");

        // Simulate hotkey L -> layer visible
        api.SimulateHotkey(0x4C);
        host.StepOnce(0.016, 1);
        assert(api.layers_["nanite_hud"].visible == true);

        // Simulate clicking BTN_NANITES -> awards 1000 nanites + saves storage
        api.SimulateButtonClick("nanite_hud", "BTN_NANITES");
        host.StepOnce(0.016, 2);
        assert(api.player_.nanites == 1250 && "NaniteHud should award 1000 nanites");
        assert(api.layer_texts_["nanite_hud::TXT_TOTAL"] == "Total: 1000");

        // Verify SHA-256 / CRC32 tamper rejection on modified copy
        fs::path tampered = tmp_root / "tampered.orionmod";
        fs::copy_file(argv[1], tampered, fs::copy_options::overwrite_existing);
        {
            std::fstream tf(tampered, std::ios::in | std::ios::out | std::ios::binary);
            tf.seekg(0, std::ios::end);
            auto fsz = tf.tellg();
            assert(fsz > 80);
            tf.seekp(fsz / 2, std::ios::beg);
            char junk = 0x55;
            tf.write(&junk, 1);
        }
        std::string tamper_err;
        orion::luau::OrionLuauHost host2(&api, tmp_root / "storage5");
        assert(!host2.LoadClosedMod(tampered, tamper_err) && "Tampered .orionmod MUST be rejected");
    }

    std::cout << "[TEST 5] Full v1 Parity (3D audio, shaders, assets, diagnostics, mod stats, unsafe pointer chain)...\n";
    {
        orion::contract::MockOrionApiV1 api;
        orion::luau::OrionLuauHost host(&api, tmp_root / "storage5");
        host.ApproveUnsafeForMod("parity_test", true);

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
        assert(host.LoadDevMod(mod_dir, err) && "Parity mod must load and pass all v1 checks");
        assert(api.shader_overrides_[123456] == 14 && "Shader override must be registered");
    }

    // TEST 6: Load ALL closed .orionmod packages in mods/ simultaneously
    if (argc >= 3 && fs::is_directory(argv[2])) {
        std::cout << "[TEST 6] Multi-mod closed .orionmod discovery & live simulation (" << argv[2] << ")...\n";
        orion::contract::MockOrionApiV1 api;
        orion::luau::OrionLuauHost host(&api, tmp_root / "storage6");
        int loaded = host.DiscoverMods(argv[2]);
        std::cout << "  -> Loaded " << loaded << " closed .orionmod packages\n";
        assert(loaded == 7 && "Expected all 7 migrated .orionmod packages to load cleanly");

        // Trigger hotkeys across all 7 mods simultaneously (L, K, F6, F7, F8, F9, F10, F12)
        for (int vk : {0x4C, 0x4B, 0x75, 0x76, 0x77, 0x78, 0x79, 0x7B}) {
            api.SimulateHotkey(vk);
        }
        api.PushEvent("TURRET_TARGET_DETECTED", R"({"x":10,"y":5,"z":20})");
        api.SimulateButtonClick("ut_terminal", "BTN_AN_SCAN");
        for (int f = 1; f <= 12; ++f) {
            host.StepOnce(0.016, f);
        }
        assert(api.layers_["nanite_hud"].visible == true);
        assert(api.layers_["ut_terminal"].visible == true);
        // Ensure zero ERROR logs across all 7 mods
        for (const auto& l : api.logs_) {
            if (l.find("[ERROR]") != std::string::npos) {
                std::cerr << "Unexpected mod error: " << l << "\n";
                assert(false && "No errors allowed across all 7 migrated mods");
            }
        }
    }

    std::cout << "[TEST 7] Full Python->Luau Feature Parity (Nested JSON, Event 2.0, Globals Batch, Domains, RTTI/Prober, Delta, Inspector, InvokeNative)...\n";
    {
        orion::contract::MockOrionApiV1 api;
        orion::luau::OrionLuauHost host(&api, tmp_root / "storage7");
        host.SetTelemetryDir(tmp_root / "telemetry7");
        host.ApproveUnsafeForMod("full_parity", true);
        host.Rtti().RegisterSyntheticClass("ship", "cGcMockShip", 0x4BC9A38, 16, {{3, 0x123400}, {4, 0x123480}});

        auto mod_dir = tmp_root / "full_parity_mod";
        WriteFile(mod_dir / "orion_mod.json",
                  R"({"id":"full_parity","version":"1.0.0","api_version":"1.0","entry":"main","permissions":["unsafe.memory","unsafe.hooks"]})");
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
        assert(host.LoadDevMod(mod_dir, err) && "Full parity mod must load");

        // Prime baseline state
        host.StepOnce(0.016, 1);
        // Trigger derived events: UNITS_CHANGED (+500) and STORM_STARTED
        api.player_.units += 500;
        api.telemetry_.is_storm = true;
        // Also test external JSONL inspector command
        WriteFile(tmp_root / "telemetry7" / "inspector_cmd.jsonl", R"({"id":"c1","cmd":"overlay on"})" "\n");
        host.StepOnce(0.016, 2);

        assert(host.IsInspectorOverlayVisible() == true && "Inspector JSONL command must enable overlay");
        assert(fs::exists(tmp_root / "telemetry7" / "inspector_out.jsonl"));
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
        assert(host.LoadDevMod(mod_dir, err) && "v2 expansion mod must load");
        bool saw_v2 = false;
        for (const auto& l : api.logs_) {
            if (l.find("V2_ALL_4_PHASES_OK") != std::string::npos) saw_v2 = true;
        }
        if (!saw_v2) {
            for (const auto& l : api.logs_) std::cerr << "LOG: " << l << "\n";
        }
        assert(saw_v2 && "All 4 API expansion phases must pass");
        host.UnloadMod("v2_expansion");
    }

    std::cout << "[TEST 9] Single-File Hotfix System (orion_offsets.ini)...\n";
    {
        auto ini_path = tmp_root / "orion_offsets_test.ini";
        WriteFile(ini_path, R"(
            [Meta]
            enabled = true
            safe_mode = false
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
        assert(cfg.LoadFromFile(ini_path.string(), 0x12345678) == true);
        assert(cfg.IsHookEnabled("ngui_ui", true) == true);
        assert(cfg.IsHookEnabled("ship_mesh_refresh", true) == false);
        std::vector<int16_t> pat;
        assert(cfg.GetAOB("ngui_layer_ctor", pat) == true && pat.size() == 4 && pat[2] == -1 && pat[0] == 0x48);
        uintptr_t rva = 0;
        assert(cfg.GetRVA("gApplication", rva) == true && rva == 0x7001234);
        size_t off = 0;
        assert(cfg.GetOffset("gapp_player_state", off) == true && off == 0x710000);

        // Stale PE timestamp must ignore RVA/offset/AOB overrides safely
        assert(cfg.LoadFromFile(ini_path.string(), 0x99999999) == true);
        assert(cfg.GetRVA("gApplication", rva) == false);
        assert(cfg.GetOffset("gapp_player_state", off) == false);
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
        host.ApproveUnsafeMemoryForMod("iso_mem", true);
        host.ApproveUnsafeHooksForMod("iso_mem", true); // Even if host approves hooks, manifest didn't request it
        std::string err;
        assert(host.LoadDevMod(mem_dir, err));
        bool saw_mem = false;
        for (const auto& l : api.logs_) if (l.find("ISO_MEM_OK") != std::string::npos) saw_mem = true;
        assert(saw_mem && "unsafe.memory isolation check must pass");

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
        host.ApproveUnsafeHooksForMod("iso_hooks", true);
        assert(host.LoadDevMod(hooks_dir, err));
        bool saw_hooks = false;
        for (const auto& l : api.logs_) if (l.find("ISO_HOOKS_OK") != std::string::npos) saw_hooks = true;
        assert(saw_hooks && "unsafe.hooks isolation check must pass");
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
        assert(orion::luau::ParseManifestJson(json, m, jerr));
        assert(m.name == "Line1\nLine2\t\"Quoted\" A");
        assert(m.permissions.size() == 2 && m.permissions.count("unsafe.memory") == 1);
        assert(m.sha256_tree["a/b.luauc"] == "deadbeef");

        int stack_var = 123;
        assert(orion::memory::IsReadableRegion(reinterpret_cast<uintptr_t>(&stack_var), sizeof(stack_var)));
        assert(!orion::memory::IsReadableRegion(0x0, 4));
    }

    std::cout << "[TEST 13] Native extension dev loading, ABI check & path-traversal rejection...\n";
    {
        orion::contract::MockOrionApiV1 api;
        orion::luau::OrionLuauHost host(&api, tmp_root / "storage_ext");
        auto ext_src = fs::current_path() / "runtime" / "tests" / "orion_test_ext.dll";
        if (fs::exists(ext_src)) {
            auto ext_mod = tmp_root / "ext_mod";
            fs::create_directories(ext_mod / "bin");
            fs::copy_file(ext_src, ext_mod / "bin" / "orion_test_ext.dll", fs::copy_options::overwrite_existing);
            WriteFile(ext_mod / "orion_mod.json",
                      R"({"id":"ext_test","version":"1.0.0","api_version":"1.0","entry":"main","permissions":["native.extension"],"native_extensions":["../escape.dll","bin/orion_test_ext.dll"]})");
            WriteFile(ext_mod / "src" / "main.luau", "return {}");
            host.ApproveExtensionsForMod("ext_test", true);
            std::string err;
            assert(host.LoadDevMod(ext_mod, err));
            bool saw_escape_warn = false;
            for (const auto& l : api.logs_) {
                if (l.find("unsafe path") != std::string::npos) saw_escape_warn = true;
            }
            assert(saw_escape_warn && "Path traversal in native_extensions must be rejected");
        }
    }

    std::cout << "[TEST 14] @orion/v1 NMS Service-Oriented API (Exosuit, Starship, Exocraft, World, Environment, HudService, SaveService, TweenService, GameGlobals)...\n";
    {
        orion::contract::MockOrionApiV1 api;
        orion::luau::OrionLuauHost host(&api, tmp_root / "storage_v1");

        auto mod_dir = tmp_root / "orion_v1_nms_mod";
        WriteFile(mod_dir / "orion_mod.json",
                  R"({"id":"orion_v1_nms","version":"1.0.0","api_version":"1.0","entry":"main"})");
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
        assert(err.empty() && "@orion/v1 mod must load cleanly");
        for (int i = 1; i <= 6; ++i) {
            host.StepOnce(0.016, i);
        }
        host.UnloadMod("orion_v1_nms");

        bool saw_boot = false, saw_shutdown = false;
        for (const auto& l : api.logs_) {
            if (l.find("V2_BOOT_OK") != std::string::npos) saw_boot = true;
            if (l.find("V2_SHUTDOWN_OK") != std::string::npos) saw_shutdown = true;
        }
        if (!saw_boot || !saw_shutdown) {
            for (const auto& l : api.logs_) std::cerr << "LOG: " << l << "\n";
            std::cerr << "[FAIL] @orion/v1 full lifecycle did not pass!\n";
            return 1;
        }
        assert(saw_boot && saw_shutdown && "@orion/v1 full lifecycle must pass");
    }

    fs::remove_all(tmp_root);
    std::cout << "[ALL TESTS PASSED] Orion NLM Runtime verified!\n";
    return 0;
}
