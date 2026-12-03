"""Orion Studio & NLM SDK — Model Context Protocol (MCP) Server.

Pure-Python stdlib JSON-RPC 2.0 stdio server exposing Orion SDK tools and
@orion/v1 type resources to MCP clients (Antigravity, Claude Desktop, Cursor,
VS Code Copilot, Windsurf, etc.).

Supports both standard newline-delimited JSON-RPC (MCP stdio) and
Content-Length framed JSON-RPC.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

MCP_PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "orion-studio"
SERVER_VERSION = "5.0.0"

AI_QUICKSTART_GUIDE = """# Orion NLM SDK — AI Developer Guide (No Man's Sky Luau)

## CRITICAL: THIS IS NOT ROBLOX STUDIO!
Orion NLM runs inside **No Man's Sky (`NMS.exe`)** via `OrionCore.dll` using an embedded **Luau VM** (`@orion/v1`).
Orion uses a **Service-Oriented API** (`nms:GetService("...")`, `Vector3`, `Color3`, `Enum`) that *looks* similar to Roblox, **but Roblox globals and Instance trees DO NOT EXIST** and will crash with `attempt to index nil`:
- NO `game`, `game:GetService(...)`, `workspace`, `script`, `Instance.new(...)`
- NO `:FindFirstChild(...)`, `:WaitForChild(...)`, `:GetChildren()`, `:GetDescendants()`, `:Destroy()`, `:Clone()`
- NO `Players`, `LocalPlayer`, `Humanoid`, `UserInputService`, `ReplicatedStorage`, `StarterGui`, `ScreenGui`, `TextLabel`, `RemoteEvent`, `UDim2`, `CFrame`
- NO bare global `task` or `wait()` — use `local task = nms.task` (`task.spawn`, `task.wait`)

### Roblox -> Orion NLM (`@orion/v1`) Translation Table:
| Roblox (WRONG — WILL CRASH) | Orion NLM `@orion/v1` (CORRECT) |
|---|---|
| `game:GetService("RunService")` | `local nms = require("@orion/v1"); local RunService = nms:GetService("RunService")` |
| `game:GetService("Players").LocalPlayer` | `local Player = nms:GetService("Player"); local Exosuit = nms:GetService("Exosuit")` |
| `game:GetService("UserInputService")` | `local InputService = nms:GetService("InputService")` |
| `UserInputService:IsKeyDown(Enum.KeyCode.LeftShift)` | `InputService:IsKeyDown(nms.Enum.KeyCode.LeftShift)` |
| `UserInputService.InputBegan:Connect(...)` | `InputService:BindAction("MyAction", nms.Enum.KeyCode.F8, fn)` or `InputService.InputBegan:Connect(...)` |
| `Humanoid.WalkSpeed = 48` | `Exosuit:SetSpeedProfile(48, 24, 28, 5)` / `Exosuit:ResetAll()` |
| `task.wait(1)` (global) | `local task = nms.task; task.wait(1)` |
| `workspace` | `local World = nms:GetService("World")` |
| `ScreenGui` / `TextLabel` | `HudService:BeginFrame()` / `DrawRect` / `DrawText` / `EndFrame()` or `require("@orion/screen")` |
| `StarterGui:SetCore("SendNotification", ...)` | `HudService:Notify("Title", "Message", "info", 3.0)` |
| `RemoteEvent` | `local sig = nms.Signal.new()` |

### Available `@orion/v1` Services (`nms:GetService(name)` or `nms.<Name>`):
`Player`, `Exosuit`, `Starship`, `Exocraft`, `World`, `Environment`, `RunService`, `InputService`,
`SoundService`, `TweenService`, `HudService`, `SaveService`, `ShaderService`, `BuildingService`,
`UniverseService`, `InventoryService`, `CollectionService`, `Debris`, `GameGlobals`.

---

## Mod Project Structure & Lifecycle
Every Orion mod has:
- `orion_mod.json` (manifest):
  ```json
  {
    "id": "my_mod",
    "name": "MyMod",
    "version": "1.0.0",
    "author": "Developer",
    "api_version": "1.0",
    "entry": "main",
    "max_frame_budget_ms": 0.5,
    "max_memory_mb": 32,
    "permissions": []
  }
  ```
- `src/main.luau` (entrypoint returning a module table):
  ```lua
  --!strict
  local nms = require("@orion/v1")
  local HudService = nms:GetService("HudService")
  local GameGlobals = nms:GetService("GameGlobals")

  local Mod = {}

  function Mod.onBoot()
      nms.runtime.log("INFO", "MyMod booted")
      HudService:Notify("MyMod", "Loaded (@orion/v1)", "success", 3.0)
  end

  function Mod.onUnload()
      -- Always restore modified globals / clean up state here
      GameGlobals:RestoreAll()
      nms:Shutdown()
  end

  return Mod
  ```
- Submodules in `src/` are imported with relative paths: `local helper = require("./helper")` (no `.luau` extension).

---

## How-To Recipes (`@orion/v1`)

### 1. Player Speed / SuperSpeed (Exosuit)
```lua
local nms = require("@orion/v1")
local Exosuit = nms:GetService("Exosuit")

-- Set ground run, ground walk, jetpack max speed, jetpack fill rate
Exosuit:SetSpeedProfile(48.0, 24.0, 28.0, 5.0)
-- Or set individual properties:
Exosuit.RunSpeed = 48.0
Exosuit:EnableInfiniteSprint(true)
-- Restore on unload:
Exosuit:ResetAll()
```

### 2. Hotkeys & Per-Frame Input
```lua
local nms = require("@orion/v1")
local InputService = nms:GetService("InputService")
local RunService = nms:GetService("RunService")
local Enum = nms.Enum

InputService:BindAction("ToggleFeature", Enum.KeyCode.F8, function()
    nms.runtime.log("INFO", "F8 pressed!")
end)

RunService.RenderStepped:Connect(function(dt: number)
    if InputService:IsKeyDown(Enum.KeyCode.LeftShift) then
        -- active while Shift is held
    end
end)
```

### 3. Vulkan 2D Overlay HUD (Zero .MBIN Required)
```lua
local nms = require("@orion/v1")
local HudService = nms:GetService("HudService")
local RunService = nms:GetService("RunService")
local Color3 = nms.Color3

local bg = Color3.fromHex("#13161E"):ToRGBA(0.88)
local accent = Color3.fromHex("#38BDF8"):ToRGBA(1.0)

HudService:SetOverlayVisible(true)
RunService.RenderStepped:Connect(function(_dt: number)
    HudService:BeginFrame()
    HudService:DrawRect(32, 32, 300, 96, bg)
    HudService:DrawText(46, 46, "ORION HUD", accent, 1.0)
    HudService:EndFrame()
end)
```

### 4. Environment Events, Player Snapshot & Persistent Save
```lua
local nms = require("@orion/v1")
local Environment = nms:GetService("Environment")
local Player = nms:GetService("Player")
local SaveService = nms:GetService("SaveService")

Environment.LocationChanged:Connect(function(loc: string)
    nms:GetService("HudService"):Notify("Orion", "Entered: " .. tostring(loc), "info", 3.0)
end)

local snap = Player:GetSnapshot()
SaveService:Write("last_location", Player.Location)
```

### 5. Build, Check & Install Workflow
1. Write/edit `src/*.luau` and `orion_mod.json`.
2. Call `orion_check_mod` to validate manifest, Luau bytecode compilation, AND anti-Roblox API lint.
3. Call `orion_build_mod` to compile `.orionmod` (must include `bytecode/main.luauc`).
4. Call `orion_install_mod` to deploy to `<NMS>\\GAMEDATA\\MODS`.
"""

VALID_ORION_SERVICES: dict[str, str] = {
    "Player": "Player stats, position, velocity, teleport, units/nanites, snapshot",
    "Exosuit": "Walk/run/jetpack/swim speed, SetSpeedProfile, infinite sprint/jetpack",
    "Starship": "Ship health, shield, hover/pulse/boost speeds, fuel, Summon",
    "Exocraft": "Exocraft boost, mech jetpack, mining laser",
    "World": "World info, Raycast, SpawnScene, ListEntities, Camera, Scanner",
    "Environment": "ClockTime, Temperature, Biome, SetStorm, FreezeTime, LocationChanged/StormChanged",
    "RunService": "Heartbeat, RenderStepped, Stepped, BindToRenderStep, IsInWorld",
    "InputService": "BindAction, IsKeyDown, IsComboDown, InputBegan/InputEnded, BlockGameAction",
    "SoundService": "PlayAsset, Play3D, PlayNativeSFX, MuteVanillaMusic, SetVolume",
    "TweenService": "Create(target, TweenInfo, goals) -> Tween",
    "HudService": "Notify, BeginFrame/DrawRect/DrawText/EndFrame, AddWaypoint, NguiLayer",
    "SaveService": "Write(key, val), Read(key, default), GetMetadata, GetActiveMission",
    "ShaderService": "SetUniform, GetUniform, ClearUniforms, GetRenderTargetInfo",
    "BuildingService": "Base complexity/radius/powerline globals",
    "UniverseService": "Galaxy, SystemId, PortalAddress, PlanetIndex, SetWantedLevel",
    "InventoryService": "GetSlots, AddItem, RemoveItem, HasItem, UnlockRecipe",
    "CollectionService": "AddTag, RemoveTag, HasTag, GetTagged, tag signals",
    "Debris": "AddItem(item, lifetimeSec)",
    "GameGlobals": "ListDomains, ListFields, Search, RestoreAll, GetDiff",
}

ROBLOX_SERVICE_SUGGESTIONS: dict[str, str] = {
    "Players": "Player (singular) or Exosuit",
    "UserInputService": "InputService",
    "ContextActionService": "InputService",
    "Workspace": "World",
    "Lighting": "Environment",
    "StarterGui": "HudService (or require('@orion/screen'))",
    "StarterPlayer": "Player / Exosuit",
    "ReplicatedStorage": "SaveService or nms.Signal.new() (Orion is local/single-player)",
    "ServerStorage": "SaveService (Orion is local/single-player)",
    "ServerScriptService": "src/*.luau modules (Orion has no client/server split)",
    "HttpService": "Not available in offline Orion Luau sandbox",
    "PathfindingService": "Not available in Orion NLM",
    "PhysicsService": "Not available in Orion NLM",
}

_ROBLOX_CODE_RULES: list[tuple[str, str, str, str]] = [
    (
        "ROBLOX_GAME_GLOBAL",
        "error",
        r"(?<![.:])\bgame\s*[:.]",
        "Roblox global 'game' does not exist in Orion NLM. Use `local nms = require(\"@orion/v1\")` and `nms:GetService(\"...\")`.",
    ),
    (
        "ROBLOX_WORKSPACE",
        "error",
        r"(?<![.:])\bworkspace\b",
        "Roblox global 'workspace' does not exist in Orion NLM. Use `local World = nms:GetService(\"World\")`.",
    ),
    (
        "ROBLOX_SCRIPT_GLOBAL",
        "error",
        r"(?<![.:])\bscript\s*[:.]",
        "Roblox 'script' Instance does not exist in Orion NLM. Use relative `require(\"./submodule\")`.",
    ),
    (
        "ROBLOX_INSTANCE_NEW",
        "error",
        r"\bInstance\s*\.\s*new\b",
        "Roblox 'Instance.new' does not exist in Orion NLM. Use `HudService` / `require(\"@orion/screen\")` for UI, or `World:SpawnScene(...)` for 3D scenes.",
    ),
    (
        "ROBLOX_INSTANCE_METHOD",
        "error",
        r":\s*(?:FindFirstChild|FindFirstChildOfClass|FindFirstChildWhichIsA|WaitForChild|GetChildren|GetDescendants|IsA|Clone|Destroy)\s*\(",
        "Roblox Instance tree methods (:FindFirstChild/:WaitForChild/:GetChildren/:Destroy) do not exist in Orion NLM.",
    ),
    (
        "ROBLOX_PLAYER_HUMANOID",
        "error",
        r"(?<![.:])\b(?:Players|LocalPlayer|Humanoid|HumanoidRootPart|CharacterAdded)\b",
        "Roblox Players/LocalPlayer/Humanoid do not exist in Orion NLM. Use `nms:GetService(\"Player\")` and `nms:GetService(\"Exosuit\")`.",
    ),
    (
        "ROBLOX_INPUT_GLOBAL",
        "error",
        r"(?<![.:])\b(?:UserInputService|ContextActionService)\b",
        "Roblox UserInputService/ContextActionService do not exist as globals. Use `local InputService = nms:GetService(\"InputService\")`.",
    ),
    (
        "ROBLOX_SERVICES",
        "error",
        r"(?<![.:])\b(?:ReplicatedStorage|ServerStorage|ServerScriptService|StarterGui|StarterPack|StarterPlayer|Lighting)\b",
        "Roblox service does not exist in Orion NLM. Check `orion_api_docs(module=\"services\")` for valid @orion/v1 services.",
    ),
    (
        "ROBLOX_UI_TYPES",
        "error",
        r"(?<![.:])\b(?:ScreenGui|BillboardGui|SurfaceGui|TextLabel|TextButton|ImageLabel|ScrollingFrame)\b",
        "Roblox GUI instances do not exist in Orion NLM. Use `HudService:DrawRect`/`DrawText` or `require(\"@orion/screen\")`.",
    ),
    (
        "ROBLOX_REMOTES",
        "error",
        r"(?<![.:])\b(?:RemoteEvent|RemoteFunction|BindableEvent|BindableFunction)\b",
        "Roblox Remote/Bindable events do not exist in Orion NLM. Use `nms.Signal.new()` for local events.",
    ),
    (
        "ROBLOX_MATH_TYPES",
        "error",
        r"(?<![.:])\b(?:UDim2|UDim|CFrame|BrickColor)\b",
        "Roblox UDim2/CFrame/BrickColor do not exist in Orion NLM. Use `nms.Vector3`, `nms.Color3`, and screen coordinates.",
    ),
    (
        "DEPRECATED_ORION_DOT_API",
        "error",
        r"\borion\.(?:scheduler|player|input|globals|events|notifications|world)\.",
        "Old/non-existent `orion.<module>` dot-API detected. Use `@orion/v1` services: `nms:GetService(\"RunService\"|\"Exosuit\"|\"InputService\"|\"GameGlobals\"|\"Environment\"|\"HudService\"|\"World\")`.",
    ),
    (
        "ROBLOX_WAIT_GLOBAL",
        "warning",
        r"(?<![.:])\bwait\s*\(",
        "Bare global `wait()` is a legacy Roblox pattern. Use `local task = nms.task; task.wait(...)`.",
    ),
]


def _strip_luau_comments_and_strings(source: str) -> str:
    """Replace Luau comments and string literals with spaces while preserving newlines."""
    out: list[str] = []
    i = 0
    n = len(source)
    while i < n:
        ch = source[i]
        if source.startswith("--[", i):
            j = i + 3
            while j < n and source[j] == "=":
                j += 1
            if j < n and source[j] == "[":
                eq_count = j - (i + 3)
                close_tok = "]" + ("=" * eq_count) + "]"
                end = source.find(close_tok, j + 1)
                end = n if end == -1 else end + len(close_tok)
                out.append("\n" * source[i:end].count("\n"))
                i = end
                continue
        if source.startswith("--", i):
            end = source.find("\n", i)
            if end == -1:
                i = n
            else:
                out.append("\n")
                i = end + 1
            continue
        if ch == "[" and i + 1 < n and source[i + 1] in ("[", "="):
            j = i + 1
            while j < n and source[j] == "=":
                j += 1
            if j < n and source[j] == "[":
                eq_count = j - (i + 1)
                close_tok = "]" + ("=" * eq_count) + "]"
                end = source.find(close_tok, j + 1)
                end = n if end == -1 else end + len(close_tok)
                out.append(" " + ("\n" * source[i:end].count("\n")) + " ")
                i = end
                continue
        if ch in ('"', "'", "`"):
            quote = ch
            j = i + 1
            while j < n:
                if source[j] == "\\":
                    j += 2
                    continue
                if source[j] == "\n":
                    out.append("\n")
                if source[j] == quote:
                    j += 1
                    break
                j += 1
            out.append(" ")
            i = j
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def lint_luau_source(source: str, rel_path: str = "script.luau") -> dict[str, Any]:
    """Static guardrail linter catching Roblox APIs, invalid GetService names, and legacy patterns."""
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    stripped = _strip_luau_comments_and_strings(source)
    stripped_lines = stripped.splitlines()
    raw_lines = source.splitlines()

    for line_no, s_line in enumerate(stripped_lines, 1):
        snippet = raw_lines[line_no - 1].strip()[:140] if line_no <= len(raw_lines) else ""
        for code, severity, pattern, message in _ROBLOX_CODE_RULES:
            if re.search(pattern, s_line):
                item = {"file": rel_path, "line": line_no, "code": code, "message": message, "snippet": snippet}
                if severity == "error":
                    errors.append(item)
                else:
                    warnings.append(item)

        if re.search(r"(?<![.:])\btask\.(?:wait|spawn|delay|defer|cancel)\s*\(", s_line):
            if not re.search(r"\blocal\s+task\b", stripped) and ".task" not in stripped:
                warnings.append({
                    "file": rel_path,
                    "line": line_no,
                    "code": "UNBOUND_TASK_GLOBAL",
                    "message": "Global 'task' may be nil in Orion; bind `local task = nms.task` from `require(\"@orion/v1\")`.",
                    "snippet": snippet,
                })

    for line_no, r_line in enumerate(raw_lines, 1):
        code_part = r_line.split("--", 1)[0]
        for m in re.finditer(r':\s*GetService\s*\(\s*["\']([^"\']+)["\']\s*\)', code_part):
            svc = m.group(1)
            if svc not in VALID_ORION_SERVICES and svc != "Ship":
                hint = ROBLOX_SERVICE_SUGGESTIONS.get(svc)
                msg = (
                    f"Unknown Orion service '{svc}' in :GetService(\"{svc}\"). "
                    + (f"Did you mean `{hint}`? " if hint else "")
                    + f"Valid services: {', '.join(sorted(VALID_ORION_SERVICES.keys()))}."
                )
                errors.append({
                    "file": rel_path,
                    "line": line_no,
                    "code": "INVALID_ORION_SERVICE",
                    "message": msg,
                    "snippet": r_line.strip()[:140],
                })

    norm_name = rel_path.replace("\\", "/").lower()
    if norm_name.endswith("main.luau"):
        if "@orion/v1" not in source and "require(" not in source:
            warnings.append({
                "file": rel_path,
                "line": 1,
                "code": "MISSING_ORION_REQUIRE",
                "message": "Entrypoint main.luau should start with `local nms = require(\"@orion/v1\")`.",
                "snippet": "",
            })
        if not re.search(r"\breturn\s+(?:\w+|\{)", stripped):
            warnings.append({
                "file": rel_path,
                "line": max(1, len(raw_lines)),
                "code": "MISSING_MODULE_RETURN",
                "message": "Orion mod entrypoint must return a module table (e.g. `return Mod`) with `onBoot` / `onUnload`.",
                "snippet": "",
            })

    return {
        "passed": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
    }


def lint_project_luau(project_dir: Path) -> dict[str, Any]:
    """Lint all .luau files (excluding .orion/*.d.luau) in a project."""
    all_errors: list[dict[str, Any]] = []
    all_warnings: list[dict[str, Any]] = []
    files_checked = 0
    for luau_file in sorted(project_dir.rglob("*.luau")):
        if ".orion" in luau_file.parts or luau_file.name.endswith(".d.luau"):
            continue
        files_checked += 1
        rel = str(luau_file.relative_to(project_dir)).replace("\\", "/")
        res = lint_luau_source(luau_file.read_text(encoding="utf-8", errors="replace"), rel)
        all_errors.extend(res["errors"])
        all_warnings.extend(res["warnings"])
    return {
        "passed": len(all_errors) == 0,
        "files_checked": files_checked,
        "errors": all_errors,
        "warnings": all_warnings,
    }


TOOL_DEFINITIONS: list[dict[str, Any]] = [
    {
        "name": "orion_project_info",
        "category": "READ",
        "description": "Read orion_mod.json, .luaurc, and source/asset file tree for an Orion Luau mod project.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_dir": {"type": "string", "description": "Path to mod project directory (defaults to configured project)."}
            },
        },
    },
    {
        "name": "orion_list_projects",
        "category": "READ",
        "description": "List all Orion Luau mod projects discovered under sdk/projects/.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "orion_api_docs",
        "category": "READ",
        "description": "Read the Orion NLM AI Quickstart Guide (NOT Roblox Studio!), list all 19 @orion/v1 services, or search orion.v1.d.luau and orion.screen.d.luau. Call with module='guide' or module='services' before writing any Luau mod.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Optional keyword/symbol to search (e.g. 'Exosuit', 'SetSpeedProfile', 'HudService', 'InputService')."},
                "module": {"type": "string", "enum": ["guide", "services", "v1", "screen", "all"], "description": "Doc/type source: 'guide' (AI Quickstart & Roblox->Orion Table), 'services' (compact index of all 19 @orion/v1 services), 'v1' (@orion/v1 types), 'screen' (HUD types), 'all' (search both v1 & screen)."},
            },
        },
    },
    {
        "name": "orion_pak_inspect",
        "category": "READ",
        "description": "Inspect, list, or search No Man's Sky HGPAK v2 .pak archives in GAMEDATA/PCBANKS.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["info", "list", "search"], "description": "Inspection action."},
                "pak_file": {"type": "string", "description": "Optional .pak path (or PCBANKS filename)."},
                "pattern": {"type": "string", "description": "Search glob/substring pattern."},
                "limit": {"type": "integer", "description": "Max entries to return (default 60)."},
            },
            "required": ["action"],
        },
    },
    {
        "name": "orion_save_backups",
        "category": "READ",
        "description": "List SaveGuard backups or create a safety snapshot of %APPDATA%\\HelloGames\\NMS.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "create"], "description": "Action to perform."},
                "tag": {"type": "string", "description": "Optional backup tag when creating a snapshot."},
            },
            "required": ["action"],
        },
    },
    {
        "name": "orion_check_mod",
        "category": "READ",
        "description": "Validate orion_mod.json manifest, run Luau bytecode compile check, AND run the Anti-Roblox / Orion @orion/v1 API linter.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_dir": {"type": "string", "description": "Mod project directory (defaults to configured project)."}
            },
        },
    },
    {
        "name": "orion_build_mod",
        "category": "BUILD",
        "description": "Compile .luau sources to .luauc bytecode and package a .orionmod bundle.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_dir": {"type": "string", "description": "Mod project directory (defaults to configured project)."},
                "debug": {"type": "boolean", "description": "Include debug symbols in .luauc."},
            },
        },
    },
    {
        "name": "orion_convert_3d",
        "category": "BUILD",
        "description": "Convert GLB/FBX/OBJ/STL 3D model + PBR textures into NMS .SCENE/.GEOMETRY/.ANIM.MBIN + .DDS.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "model_path": {"type": "string", "description": "Path to input 3D model (.glb, .fbx, .obj, .stl)."},
                "asset_id": {"type": "string", "description": "NMS asset identifier (e.g. CUSTOM_SHIP_01)."},
                "out_dir": {"type": "string", "description": "Output directory for generated NMS files."},
                "height": {"type": "number", "description": "Target height in meters (default 2.0)."},
                "collision": {"type": "string", "enum": ["box", "hull", "mesh", "none"], "description": "Collision shape."},
            },
            "required": ["model_path", "asset_id", "out_dir"],
        },
    },
    {
        "name": "orion_compile_shader",
        "category": "BUILD",
        "description": "Compile a GLSL #version 450 shader to Vulkan SPIR-V (.spv) using glslang.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "input_glsl": {"type": "string", "description": "Input .glsl/.frag/.vert file path."},
                "output_spv": {"type": "string", "description": "Output .spv file path."},
            },
            "required": ["input_glsl", "output_spv"],
        },
    },
    {
        "name": "orion_live_inspect",
        "category": "LIVE_IPC",
        "description": "Read live OrionCore.dll runtime snapshot from running NMS.exe or send a console command (requires allow_live_ipc).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "cmd": {"type": "string", "description": "Optional runtime console command to execute in NMS.exe."},
                "timeout": {"type": "number", "description": "IPC timeout in seconds (default 3.0)."},
            },
        },
    },
    # === Extended Authoring, File Organization, 3D/Texture, Image Viewing & Multi-Backend Tools ===
    {
        "name": "orion_create_mod",
        "category": "WRITE",
        "description": "Scaffold a new mod project for Orion Luau, NMS.py (Python/pyMHF), NMSMB (C#), or AMUMSS (Lua) with empty or example template.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "Mod project name (e.g. MyJetpackMod)."},
                "out_dir": {"type": "string", "description": "Parent directory where the project folder will be created."},
                "backend": {"type": "string", "enum": ["orion-luau", "nms-py", "nmsmb-csharp", "amumss-lua"], "description": "Target mod backend (default: orion-luau)."},
                "template": {"type": "string", "enum": ["empty", "example"], "description": "Starter template (default: example)."},
                "author": {"type": "string", "description": "Mod author name (default: Developer)."},
            },
            "required": ["name", "out_dir"],
        },
    },
    {
        "name": "orion_read_file",
        "category": "READ",
        "description": "Read text contents of any code, manifest, MXML, or JSON file (with optional start_line/end_line).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Absolute path or path relative to active project."},
                "start_line": {"type": "integer", "description": "1-based start line (optional)."},
                "end_line": {"type": "integer", "description": "1-based end line inclusive (optional)."},
            },
            "required": ["path"],
        },
    },
    {
        "name": "orion_write_file",
        "category": "WRITE",
        "description": "Create or overwrite a code/config file (.luau, .py, .cs, .lua, .json, .mxml, .glsl, etc.), auto-creating parent directories.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Absolute path or path relative to active project."},
                "content": {"type": "string", "description": "Full text content to write."},
            },
            "required": ["path", "content"],
        },
    },
    {
        "name": "orion_edit_file",
        "category": "WRITE",
        "description": "Edit an existing text/code file by replacing an exact target substring with replacement text.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Absolute path or path relative to active project."},
                "target": {"type": "string", "description": "Exact existing text to replace."},
                "replacement": {"type": "string", "description": "Replacement text."},
                "replace_all": {"type": "boolean", "description": "Replace all occurrences (default: false, replaces first)."},
            },
            "required": ["path", "target", "replacement"],
        },
    },
    {
        "name": "orion_manage_files",
        "category": "WRITE",
        "description": "Organize project folders and files: list, mkdir, move, rename, copy, or delete (DANGER: deleting a folder requires confirm_danger=true).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["list", "mkdir", "move", "rename", "copy", "delete"], "description": "File/folder operation."},
                "path": {"type": "string", "description": "Source/target path (absolute or relative to active project)."},
                "destination": {"type": "string", "description": "Destination path for move, rename, or copy."},
                "recursive": {"type": "boolean", "description": "For list: recursively list all files and folders (default false)."},
                "confirm_danger": {"type": "boolean", "description": "Required true when deleting a directory."},
            },
            "required": ["action", "path"],
        },
    },
    {
        "name": "orion_view_image",
        "category": "READ",
        "description": "Inspect an image or NMS .DDS texture visually (returns native MCP PNG image content + dimensions/metadata).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Path to .png, .jpg, .webp, .tga, .bmp, or .dds file."},
                "max_size": {"type": "integer", "description": "Max width/height in pixels for resizing (default: 1024)."},
            },
            "required": ["path"],
        },
    },
    {
        "name": "orion_preview_3d",
        "category": "READ",
        "description": "Render a 3D preview sheet of a .glb/.fbx/.obj/.scene.mbin model and return the PNG image directly.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "model_path": {"type": "string", "description": "Path to 3D model or .SCENE.MBIN."},
                "height": {"type": "number", "description": "Preview height scale in meters (default: 1.6)."},
            },
            "required": ["model_path"],
        },
    },
    {
        "name": "orion_convert_texture",
        "category": "BUILD",
        "description": "Convert PNG/JPG/TGA image to NMS-compatible .DDS texture (diffuse DXT1, normal ATI2, or icon BGRA8).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "input_image": {"type": "string", "description": "Input image path."},
                "output_dds": {"type": "string", "description": "Output .DDS file path."},
                "kind": {"type": "string", "enum": ["diffuse", "normal", "icon"], "description": "Texture type (default: diffuse)."},
                "size": {"type": "integer", "description": "Output square resolution (default: 1024, or 256 for icons)."},
            },
            "required": ["input_image", "output_dds"],
        },
    },
    {
        "name": "orion_mbin_tool",
        "category": "BUILD",
        "description": "Decompile NMS .MBIN to .MXML or compile .MXML back to .MBIN using OrionMBIN.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["decompile", "compile"], "description": "Conversion direction."},
                "input_path": {"type": "string", "description": "Input .MBIN or .MXML path."},
                "output_path": {"type": "string", "description": "Optional output path."},
            },
            "required": ["action", "input_path"],
        },
    },
    {
        "name": "orion_run_tests",
        "category": "BUILD",
        "description": "Run syntax checks, builds, and unit tests for Orion Luau, NMS.py (Python), NMSMB (C#), or AMUMSS (Lua) projects.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_dir": {"type": "string", "description": "Project directory to test."},
                "backend": {"type": "string", "enum": ["auto", "orion-luau", "nms-py", "nmsmb-csharp", "amumss-lua"], "description": "Backend (default: auto-detect)."},
            },
        },
    },
    {
        "name": "orion_install_mod",
        "category": "BUILD",
        "description": "Install/deploy a mod (.orionmod, .py, .pak, or built C# output) to NMS GAMEDATA/MODS or nms-py/mods.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_dir": {"type": "string", "description": "Mod project directory."},
                "game_dir": {"type": "string", "description": "Optional No Man's Sky root directory."},
            },
        },
    },
    {
        "name": "orion_audit_mods",
        "category": "READ",
        "description": "List all installed mods across Orion, NMS.py, AMUMSS, and GAMEDATA/MODS, check for file conflicts, and inspect recent runtime logs.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "game_dir": {"type": "string", "description": "Optional No Man's Sky root directory."},
            },
        },
    },
    {
        "name": "orion_grep_search",
        "category": "READ",
        "description": "Fast regex or literal text search across a project/folder (returns file, line number, and matching lines + optional context).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Text or regex pattern to search for."},
                "path": {"type": "string", "description": "Directory or file to search (defaults to active project)."},
                "is_regex": {"type": "boolean", "description": "Treat query as regex (default: false)."},
                "case_sensitive": {"type": "boolean", "description": "Case-sensitive search (default: false)."},
                "include_ext": {"type": "array", "items": {"type": "string"}, "description": "Optional extensions filter (e.g. ['.py', '.luau', '.cs'])."},
                "max_results": {"type": "integer", "description": "Max matching lines to return (default: 60)."},
            },
            "required": ["query"],
        },
    },
    {
        "name": "orion_find_files",
        "category": "READ",
        "description": "Find files/folders by glob or substring pattern across a project or directory.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "pattern": {"type": "string", "description": "Glob pattern (e.g. '*.py', '*SCENE.MBIN') or substring."},
                "path": {"type": "string", "description": "Root directory to search (defaults to active project)."},
                "max_results": {"type": "integer", "description": "Max results to return (default: 80)."},
            },
            "required": ["pattern"],
        },
    },
    {
        "name": "orion_multi_edit",
        "category": "WRITE",
        "description": "Atomically apply multiple non-adjacent search-and-replace edits to a single file in one call (rolls back if any target is missing).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Absolute or project-relative file path."},
                "edits": {
                    "type": "array",
                    "description": "List of {target, replacement, replace_all?} edits.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "target": {"type": "string"},
                            "replacement": {"type": "string"},
                            "replace_all": {"type": "boolean"},
                        },
                        "required": ["target", "replacement"],
                    },
                },
            },
            "required": ["path", "edits"],
        },
    },
    {
        "name": "orion_launch_game",
        "category": "BUILD",
        "description": "Launch No Man's Sky (steam/direct/pymhf) or check running status. NOTE: Launches NMS.exe only — MCP CANNOT click Play or load a save slot.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "mode": {"type": "string", "enum": ["auto", "steam", "direct", "pymhf", "status"], "description": "Launch mode or 'status' to check if NMS.exe is running (default: auto)."},
                "game_dir": {"type": "string", "description": "Optional No Man's Sky installation root."},
                "pymhf_mods_dir": {"type": "string", "description": "Optional custom mods folder when mode='pymhf'."},
            },
        },
    },
    {
        "name": "orion_scene_tool",
        "category": "BUILD",
        "description": "Inspect or edit 3D models & NMS .SCENE.MBIN files: inspect submeshes/bones/animations, add locators/lights, edit transforms, attach/link/delete animations, or auto-rig.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["inspect-model", "scene-inspect", "scene-edit"], "description": "3D model or scene operation."},
                "target": {"type": "string", "description": "Path to .SCENE.MBIN or 3D model (.glb/.fbx/.obj)."},
                "mod_root": {"type": "string", "description": "Optional mod root directory."},
                "add_locator": {"type": "string", "description": "Name of locator node to add (scene-edit)."},
                "add_light": {"type": "string", "description": "Name of light node to add (scene-edit)."},
                "set_transform": {"type": "string", "description": "Node name to update transform (scene-edit)."},
                "parent": {"type": "string", "description": "Parent node name."},
                "pos": {"type": "string", "description": "Position 'x,y,z'."},
                "rot": {"type": "string", "description": "Rotation 'rx,ry,rz'."},
                "scale": {"type": "string", "description": "Scale 'sx,sy,sz'."},
                "attach_anim": {"type": "array", "items": {"type": "string"}, "description": "Animation .ANIM.MBIN or FBX/GLB path(s) to attach."},
                "link_anim": {"type": "string", "description": "Link an existing animation path."},
                "delete_anim": {"type": "string", "description": "Animation name to remove."},
                "anim_name": {"type": "string", "description": "Animation clip name."},
                "anim_type": {"type": "string", "description": "Animation type (default: Loop)."},
                "speed": {"type": "number", "description": "Animation playback speed (default: 1.0)."},
                "auto_rig": {"type": "boolean", "description": "Auto-rig skeletal/animation bindings."},
            },
            "required": ["action", "target"],
        },
    },
    {
        "name": "orion_project_assets",
        "category": "BUILD",
        "description": "Manage mod project assets: add/extract vanilla NMS assets from PCBANKS, check status, sync on NMS update, list/revert replacements, or validate asset references.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["add", "extract", "status", "build", "sync", "replace-list", "replace-revert", "validate-assets"], "description": "Asset management action."},
                "project_dir": {"type": "string", "description": "Mod project directory (defaults to active project)."},
                "vpaths": {"type": "array", "items": {"type": "string"}, "description": "NMS virtual paths (for add/extract/replace-revert)."},
                "folder": {"type": "string", "description": "PCBANKS folder to add (for action='add')."},
                "with_deps": {"type": "boolean", "description": "Include dependencies (default: true)."},
                "game_dir": {"type": "string", "description": "Optional No Man's Sky installation root."},
            },
            "required": ["action"],
        },
    },
    {
        "name": "orion_config_tool",
        "category": "WRITE",
        "description": "Read or safely update Orion Studio JSON configs (orion_mod.json, .luaurc, orion_mcp.json, project.orionproj).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["read", "patch"], "description": "Read or merge-patch a JSON config."},
                "config": {"type": "string", "enum": ["orion_mod.json", ".luaurc", "orion_mcp.json", "project.orionproj"], "description": "Target config file."},
                "project_dir": {"type": "string", "description": "Mod project directory (defaults to active project)."},
                "updates": {"type": "object", "description": "Key-value pairs to merge into the config (for action='patch')."},
            },
            "required": ["action", "config"],
        },
    },
    {
        "name": "orion_exml_tool",
        "category": "BUILD",
        "description": "Author NMS data/EXML mods: generate minimal 5.58+ EXML patches, patch-gen from JSON overrides, LocTable.MXML localization, or additive items.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["exml-patch", "patch-gen", "loctable", "add-item"], "description": "EXML/LocTable action."},
                "project_dir": {"type": "string", "description": "Mod project directory (defaults to active project)."},
                "source": {"type": "string", "description": "Source .MBIN/.MXML or original MXML path."},
                "modified": {"type": "string", "description": "Modified MXML path (for exml-patch)."},
                "output_path": {"type": "string", "description": "Output .EXML/.MXML path."},
                "ops_json": {"type": "string", "description": "JSON string/file of field overrides (patch-gen) or LocTable entries (loctable)."},
                "item_id": {"type": "string", "description": "Item ID (for add-item)."},
                "item_name": {"type": "string", "description": "Display name (for add-item)."},
                "item_desc": {"type": "string", "description": "Description (for add-item)."},
            },
            "required": ["action"],
        },
    },
    {
        "name": "orion_pack_export",
        "category": "BUILD",
        "description": "Package and export a complete mod: pack loose files into HGPAK v2 .pak, build-data, or export player-ready Standalone / ModManager bundle.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": ["pack", "build-data", "export"], "description": "Packaging/export action."},
                "project_dir": {"type": "string", "description": "Mod project directory (defaults to active project)."},
                "out_path": {"type": "string", "description": "Output .pak path (for pack)."},
                "mode": {"type": "string", "enum": ["standalone", "manager"], "description": "Export mode (for export, default: standalone)."},
            },
            "required": ["action"],
        },
    },
    {
        "name": "orion_logs",
        "category": "READ",
        "description": "Read Orion Luau runtime logs, selftest telemetry, MCP activity logs, NMS game/crash logs, and run Orion Doctor/Health diagnostics.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "source": {"type": "string", "enum": ["all", "orion_luau", "selftest", "mcp_activity", "nms_crash", "doctor", "health"], "description": "Log/diagnostic source (default: all)."},
                "tail_lines": {"type": "integer", "description": "Number of recent lines to return per log (default: 60)."},
                "game_dir": {"type": "string", "description": "Optional No Man's Sky installation root."},
            },
        },
    },
]


class OrionMcpServer:
    """MCP JSON-RPC 2.0 stdio server backed by Orion NLM SDK."""

    def __init__(
        self,
        repo_root: Path = ROOT,
        project_dir: Path | None = None,
        game_dir: Path | None = None,
        read_only: bool = False,
        allow_live_ipc: bool = False,
        enabled_tools: set[str] | None = None,
        server_name: str = SERVER_NAME,
        notify_ui: bool = True,
    ) -> None:
        self.repo_root = repo_root.resolve()
        self.project_dir = project_dir.resolve() if project_dir else None
        self.game_dir = game_dir.resolve() if game_dir else None
        self.read_only = read_only
        self.allow_live_ipc = allow_live_ipc
        self.enabled_tools = enabled_tools
        self.server_name = server_name
        self.notify_ui = notify_ui
        self._load_project_mcp_config()

    def _load_project_mcp_config(self) -> None:
        candidates: list[Path] = []
        if self.project_dir:
            candidates.append(self.project_dir / "orion_mcp.json")
        candidates.append(self.repo_root / "sdk" / "mcp" / "orion_mcp.json")
        for cfg_path in candidates:
            if cfg_path.is_file():
                try:
                    data = json.loads(cfg_path.read_text(encoding="utf-8"))
                    if self.enabled_tools is None and isinstance(data.get("enabled_tools"), list):
                        self.enabled_tools = {str(t) for t in data["enabled_tools"]}
                    if not self.read_only and bool(data.get("read_only", False)):
                        self.read_only = True
                    if not self.allow_live_ipc and bool(data.get("allow_live_ipc", False)):
                        self.allow_live_ipc = True
                    if "notify_ui" in data:
                        self.notify_ui = bool(data["notify_ui"])
                    if self.game_dir is None and data.get("nms_game_dir"):
                        self.game_dir = Path(data["nms_game_dir"])
                    if self.project_dir is None and data.get("target_project_dir"):
                        p = Path(data["target_project_dir"])
                        if p.exists():
                            self.project_dir = p.resolve()
                except Exception:
                    pass
                break

    def _active_tools(self) -> list[dict[str, Any]]:
        tools: list[dict[str, Any]] = []
        for t in TOOL_DEFINITIONS:
            name = t["name"]
            if self.enabled_tools is not None and name not in self.enabled_tools:
                continue
            if self.read_only and t["category"] in ("BUILD", "WRITE"):
                continue
            if not self.allow_live_ipc and t["category"] == "LIVE_IPC":
                continue
            tools.append(
                {
                    "name": name,
                    "description": t["description"],
                    "inputSchema": t["inputSchema"],
                }
            )
        return tools

    def _resolve_project(self, arg_dir: str | None) -> Path:
        if arg_dir:
            return Path(arg_dir).resolve()
        if self.project_dir:
            return self.project_dir
        projects_root = self.repo_root / "sdk" / "projects"
        if projects_root.is_dir():
            for child in sorted(projects_root.iterdir()):
                if (child / "orion_mod.json").is_file():
                    return child.resolve()
        return self.repo_root

    def _run_cli(self, cli_args: list[str]) -> dict[str, Any]:
        cli_py = self.repo_root / "sdk" / "cli" / "orion_cli.py"
        env = os.environ.copy()
        env["PYTHONPATH"] = str(self.repo_root)
        proc = subprocess.run(
            [sys.executable, str(cli_py), *cli_args],
            cwd=str(self.repo_root),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        return {
            "exit_code": proc.returncode,
            "stdout": proc.stdout.strip(),
            "stderr": proc.stderr.strip(),
        }

    @staticmethod
    def _activity_log_path() -> Path:
        appdata = os.environ.get("APPDATA")
        base = Path(appdata) / "OrionStudio" if appdata else Path(tempfile.gettempdir()) / "OrionStudio"
        return base / "mcp_activity.jsonl"

    def _emit_activity(self, tool_name: str, args: dict[str, Any], ok: bool, error: str = "") -> None:
        if not self.notify_ui:
            return
        try:
            import datetime
            tool_meta = next((t for t in TOOL_DEFINITIONS if t["name"] == tool_name), {})
            cat = tool_meta.get("category", "READ")
            is_danger = (tool_name == "orion_manage_files" and str(args.get("action", "")).lower() in ("delete", "move"))
            target_hint = args.get("path") or args.get("target") or args.get("config") or args.get("action") or args.get("mode") or ""
            summary = f"{tool_name}" + (f" ({target_hint})" if target_hint else "")
            entry = {
                "ts": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "tool": tool_name,
                "category": "DANGER" if is_danger else cat,
                "danger": is_danger,
                "ok": ok,
                "summary": summary[:160],
                "error": error[:160] if error else "",
            }
            p = self._activity_log_path()
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open("a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception:
            pass

    def _call_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        allowed_names = {t["name"] for t in self._active_tools()}
        if name not in allowed_names:
            self._emit_activity(name, args, ok=False, error="Tool disabled by policy")
            return {
                "isError": True,
                "content": [{"type": "text", "text": f"Tool '{name}' is disabled by current Orion MCP policy (read_only={self.read_only}, allow_live_ipc={self.allow_live_ipc})."}],
            }

        try:
            result = self._dispatch_tool(name, args)
            self._emit_activity(name, args, ok=True)
            if isinstance(result, dict) and "_mcp_content" in result:
                return {"content": result["_mcp_content"]}
            if isinstance(result, dict) and name in (
                "orion_project_info", "orion_check_mod", "orion_build_mod",
                "orion_create_mod", "orion_write_file", "orion_edit_file", "orion_multi_edit",
            ):
                result.setdefault(
                    "orion_env_hint",
                    "Orion Studio (No Man's Sky @orion/v1 — NOT Roblox). Use nms:GetService(...), never game/workspace/Instance.new.",
                )
            text = json.dumps(result, indent=2, ensure_ascii=False) if isinstance(result, (dict, list)) else str(result)
            return {"content": [{"type": "text", "text": text}]}
        except Exception as exc:
            self._emit_activity(name, args, ok=False, error=str(exc))
            return {"isError": True, "content": [{"type": "text", "text": f"Error in {name}: {exc}"}]}

    def _dispatch_tool(self, name: str, args: dict[str, Any]) -> Any:
        if name == "orion_project_info":
            proj = self._resolve_project(args.get("project_dir"))
            manifest_path = proj / "orion_mod.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
            luaurc_path = proj / ".luaurc"
            luaurc = json.loads(luaurc_path.read_text(encoding="utf-8")) if luaurc_path.is_file() else None
            files = [
                str(p.relative_to(proj)).replace("\\", "/")
                for p in sorted(proj.rglob("*"))
                if p.is_file() and ".git" not in p.parts
            ][:120]
            backend = (
                "orion-luau" if manifest_path.is_file() or any(f.endswith(".luau") for f in files)
                else ("nmsmb-csharp" if any(f.endswith(".csproj") for f in files)
                else ("nms-py" if any(f.endswith(".py") for f in files)
                else ("amumss-lua" if any(f.endswith(".lua") for f in files) else "unknown")))
            )
            return {
                "project_dir": str(proj),
                "backend": backend,
                "manifest": manifest,
                "luaurc": luaurc,
                "files": files,
            }

        if name == "orion_list_projects":
            root = self.repo_root / "sdk" / "projects"
            items = []
            if root.is_dir():
                for d in sorted(root.iterdir()):
                    mf = d / "orion_mod.json"
                    if mf.is_file():
                        data = json.loads(mf.read_text(encoding="utf-8"))
                        items.append({"id": data.get("id", d.name), "name": data.get("name", d.name), "version": data.get("version", "1.0.0"), "path": str(d)})
            return {"projects": items}

        if name == "orion_api_docs":
            mod = str(args.get("module") or ("all" if args.get("query") else "v1")).lower()
            if mod == "guide":
                return {"guide": AI_QUICKSTART_GUIDE}
            if mod == "services":
                return {
                    "note": "Orion NLM @orion/v1 Services (No Man's Sky — NOT Roblox!). Access via `local nms = require(\"@orion/v1\"); local Svc = nms:GetService(\"Name\")`.",
                    "services": VALID_ORION_SERVICES,
                    "roblox_avoid": ROBLOX_SERVICE_SUGGESTIONS,
                }
            target_files = (
                ["orion.v1.d.luau", "orion.screen.d.luau"]
                if mod == "all"
                else ["orion.screen.d.luau" if mod == "screen" else "orion.v1.d.luau"]
            )
            query = (args.get("query") or "").strip().lower()
            if not query:
                fpath = self.repo_root / "sdk" / "luau" / "types" / target_files[0]
                if not fpath.is_file():
                    return {"error": f"Type file not found: {fpath}"}
                lines = fpath.read_text(encoding="utf-8", errors="replace").splitlines()
                return {
                    "note": "Orion NLM SDK for No Man's Sky (NOT Roblox Studio). Use module='guide' for AI Quickstart or module='services' for all 19 services.",
                    "file": str(fpath),
                    "total_lines": len(lines),
                    "services": list(VALID_ORION_SERVICES.keys()),
                    "preview": "\n".join(lines[:240]),
                }
            matches: list[dict[str, Any]] = []
            for fname in target_files:
                fpath = self.repo_root / "sdk" / "luau" / "types" / fname
                if not fpath.is_file():
                    continue
                lines = fpath.read_text(encoding="utf-8", errors="replace").splitlines()
                for idx, line in enumerate(lines, 1):
                    if query in line.lower():
                        start = max(0, idx - 2)
                        end = min(len(lines), idx + 5)
                        matches.append({"file": fname, "line": idx, "snippet": "\n".join(lines[start:end])})
                        if len(matches) >= 30:
                            break
                if len(matches) >= 30:
                    break
            return {"module": mod, "query": query, "count": len(matches), "matches": matches}

        if name == "orion_pak_inspect":
            cli_args = ["pak", args["action"]]
            if args.get("pak_file"):
                cli_args.append(args["pak_file"])
            if args.get("pattern"):
                cli_args.extend(["--pattern", args["pattern"]])
            if args.get("limit"):
                cli_args.extend(["--limit", str(args["limit"])])
            return self._run_cli(cli_args)

        if name == "orion_save_backups":
            if args["action"] == "list":
                return self._run_cli(["list-saves"])
            if self.read_only:
                raise PermissionError("Cannot create save backup in read-only mode.")
            tag = args.get("tag") or "mcp_snapshot"
            return self._run_cli(["backup-saves", "--tag", tag])

        if name == "orion_check_mod":
            proj = self._resolve_project(args.get("project_dir"))
            cli_res = self._run_cli(["check", str(proj)])
            lint_res = lint_project_luau(proj)
            passed = cli_res["exit_code"] == 0 and lint_res["passed"]
            return {
                "passed": passed,
                "project_dir": str(proj),
                "cli": cli_res,
                "luau_lint": lint_res,
            }

        if name == "orion_build_mod":
            proj = self._resolve_project(args.get("project_dir"))
            lint_res = lint_project_luau(proj)
            if not lint_res["passed"]:
                return {
                    "passed": False,
                    "blocked_by": "luau_lint",
                    "message": "Build blocked: Roblox or invalid Orion API usage detected. Fix the errors in `luau_lint.errors` first.",
                    "luau_lint": lint_res,
                }
            cli_args = ["build", str(proj)]
            if args.get("debug"):
                cli_args.append("--debug")
            cli_res = self._run_cli(cli_args)
            return {
                "passed": cli_res["exit_code"] == 0,
                "cli": cli_res,
                "luau_lint": lint_res,
            }

        if name == "orion_convert_3d":
            cli_args = [
                "convert",
                args["model_path"],
                "--id",
                args["asset_id"],
                "--out",
                args["out_dir"],
                "--height",
                str(args.get("height", 2.0)),
                "--collision",
                args.get("collision", "box"),
            ]
            return self._run_cli(cli_args)

        if name == "orion_compile_shader":
            return self._run_cli(["compile-shader", args["input_glsl"], args["output_spv"]])

        if name == "orion_live_inspect":
            cli_args = ["inspect", "--timeout", str(args.get("timeout", 3.0))]
            if args.get("cmd"):
                if self.read_only:
                    raise PermissionError("Cannot send live console command in read-only mode.")
                cli_args.extend(["--cmd", args["cmd"]])
            return self._run_cli(cli_args)

        if name == "orion_create_mod":
            return self._tool_create_mod(args)

        if name == "orion_read_file":
            return self._tool_read_file(args)

        if name == "orion_write_file":
            return self._tool_write_file(args)

        if name == "orion_edit_file":
            return self._tool_edit_file(args)

        if name == "orion_manage_files":
            return self._tool_manage_files(args)

        if name == "orion_view_image":
            return self._tool_view_image(args)

        if name == "orion_preview_3d":
            return self._tool_preview_3d(args)

        if name == "orion_convert_texture":
            return self._tool_convert_texture(args)

        if name == "orion_mbin_tool":
            return self._tool_mbin_tool(args)

        if name == "orion_run_tests":
            return self._tool_run_tests(args)

        if name == "orion_install_mod":
            return self._tool_install_mod(args)

        if name == "orion_audit_mods":
            return self._tool_audit_mods(args)

        if name == "orion_grep_search":
            return self._tool_grep_search(args)

        if name == "orion_find_files":
            return self._tool_find_files(args)

        if name == "orion_multi_edit":
            return self._tool_multi_edit(args)

        if name == "orion_launch_game":
            return self._tool_launch_game(args)

        if name == "orion_scene_tool":
            return self._tool_scene_tool(args)

        if name == "orion_project_assets":
            return self._tool_project_assets(args)

        if name == "orion_config_tool":
            return self._tool_config_tool(args)

        if name == "orion_exml_tool":
            return self._tool_exml_tool(args)

        if name == "orion_pack_export":
            return self._tool_pack_export(args)

        if name == "orion_logs":
            return self._tool_logs(args)

        raise ValueError(f"Unknown tool: {name}")

    def _resolve_path(self, raw_path: str) -> Path:
        p = Path(raw_path)
        base = (self.project_dir if self.project_dir else self.repo_root).resolve()
        resolved = p.resolve() if p.is_absolute() else (base / p).resolve()
        allowed_roots = [self.repo_root.resolve()]
        if self.project_dir:
            allowed_roots.append(self.project_dir.resolve())
        if not any(resolved == r or resolved.is_relative_to(r) for r in allowed_roots):
            raise PermissionError(f"Path escapes allowed workspace roots: {raw_path}")
        return resolved

    def _tool_create_mod(self, args: dict[str, Any]) -> dict[str, Any]:
        mod_name = str(args["name"]).strip()
        out_dir = Path(args["out_dir"]).resolve()
        backend = str(args.get("backend", "orion-luau")).strip().lower()
        template = str(args.get("template", "example")).strip().lower()
        author = str(args.get("author", "Developer")).strip() or "Developer"
        safe = re.sub(r"[^A-Za-z0-9_]", "_", mod_name) or "OrionMod"
        mod_id = safe.lower()
        proj_dir = out_dir / mod_name
        proj_dir.mkdir(parents=True, exist_ok=True)
        created: list[str] = []

        if backend == "orion-luau":
            (proj_dir / "src").mkdir(parents=True, exist_ok=True)
            (proj_dir / ".orion").mkdir(parents=True, exist_ok=True)
            for d_name in ("orion.v1.d.luau", "orion.screen.d.luau"):
                types_src = self.repo_root / "sdk" / "luau" / "types" / d_name
                types_dst = proj_dir / ".orion" / d_name
                if types_src.is_file():
                    shutil.copy2(types_src, types_dst)
                elif d_name == "orion.v1.d.luau":
                    types_dst.write_text("declare orion: any\n", encoding="utf-8")
            (proj_dir / ".luaurc").write_text(
                json.dumps(
                    {
                        "languageMode": "strict",
                        "aliases": {
                            "orion": ".orion/orion.v1.d.luau",
                            "orion/v1": ".orion/orion.v1.d.luau",
                            "orion/screen": ".orion/orion.screen.d.luau",
                        },
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            (proj_dir / "orion_mod.json").write_text(
                json.dumps({"id": mod_id, "name": mod_name, "version": "1.0.0", "api_version": "1.0", "author": author, "entry": "main", "codegen": []}, indent=2),
                encoding="utf-8",
            )
            main_luau = (
                "--!strict\n"
                "local nms = require(\"@orion/v1\")\n"
                "local HudService = nms:GetService(\"HudService\")\n"
                "local GameGlobals = nms:GetService(\"GameGlobals\")\n\n"
                "local Mod = {}\n\n"
                "function Mod.onBoot()\n"
                f"    nms.runtime.log(\"INFO\", \"[{mod_name}] Booted (@orion/v1)\")\n"
                f"    HudService:Notify(\"{mod_name}\", \"Loaded\", \"info\", 2.5)\n"
                "end\n\n"
                "function Mod.onUnload()\n"
                "    GameGlobals:RestoreAll()\n"
                "    nms:Shutdown()\n"
                "end\n\n"
                "return Mod\n"
            )
            (proj_dir / "src" / "main.luau").write_text(main_luau, encoding="utf-8")
            created.extend(["orion_mod.json", ".luaurc", "src/main.luau"])
        elif backend == "nms-py":
            (proj_dir / "source").mkdir(parents=True, exist_ok=True)
            py_path = proj_dir / "source" / f"{mod_id}.py"
            if template == "empty":
                py_code = f"# {mod_name} by {author}\nfrom pymhf import Mod\n\n\nclass {safe}(Mod):\n    __author__ = \"{author}\"\n    __description__ = \"{mod_name}\"\n    __version__ = \"1.0.0\"\n"
            else:
                py_code = (
                    f"# {mod_name} by {author}\nfrom pymhf import Mod\nfrom pymhf.gui.decorators import gui_button\n\n\n"
                    f"class {safe}(Mod):\n    __author__ = \"{author}\"\n    __description__ = \"{mod_name}\"\n    __version__ = \"1.0.0\"\n\n"
                    f"    @gui_button(\"Run {mod_name}\")\n    def on_run(self):\n        print(\"[{safe}] Triggered!\")\n"
                )
            py_path.write_text(py_code, encoding="utf-8")
            created.append(f"source/{mod_id}.py")
        elif backend == "nmsmb-csharp":
            (proj_dir / "source").mkdir(parents=True, exist_ok=True)
            csproj = f"<Project Sdk=\"Microsoft.NET.Sdk\">\n  <PropertyGroup>\n    <TargetFramework>net8.0</TargetFramework>\n    <Nullable>enable</Nullable>\n  </PropertyGroup>\n</Project>\n"
            (proj_dir / f"{safe}.csproj").write_text(csproj, encoding="utf-8")
            cs_code = f"using System;\n\nnamespace {safe}\n{{\n    public class {safe}Mod\n    {{\n        public void Execute()\n        {{\n            Console.WriteLine(\"[{safe}] Execute()\");\n        }}\n    }}\n}}\n"
            (proj_dir / "source" / f"{safe}Mod.cs").write_text(cs_code, encoding="utf-8")
            created.extend([f"{safe}.csproj", f"source/{safe}Mod.cs"])
        elif backend == "amumss-lua":
            (proj_dir / "ModScript").mkdir(parents=True, exist_ok=True)
            lua_code = (
                f"-- {mod_name}\nNMS_MOD_DEFINITION_CONTAINER = {{\n"
                f"    [\"MOD_FILENAME\"] = \"{safe}.pak\",\n"
                f"    [\"MOD_AUTHOR\"] = \"{author}\",\n"
                f"    [\"NMS_VERSION\"] = \"5.x\",\n"
                f"    [\"MODIFICATIONS\"] = {{}}\n}}\n"
            )
            (proj_dir / "ModScript" / f"{safe}.lua").write_text(lua_code, encoding="utf-8")
            created.append(f"ModScript/{safe}.lua")

        proj_meta = {
            "Name": mod_name,
            "ModId": mod_id,
            "RootDirectory": ".",
            "SourceRoot": "src" if backend == "orion-luau" else ("ModScript" if backend == "amumss-lua" else "source"),
            "BackendPluginId": backend,
        }
        (proj_dir / "project.orionproj").write_text(json.dumps(proj_meta, indent=2), encoding="utf-8")
        created.append("project.orionproj")
        return {"ok": True, "project_dir": str(proj_dir), "backend": backend, "created_files": created}

    def _tool_read_file(self, args: dict[str, Any]) -> dict[str, Any]:
        p = self._resolve_path(args["path"])
        if not p.is_file():
            raise FileNotFoundError(f"File not found: {p}")
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        start = max(1, int(args.get("start_line") or 1))
        end = min(len(lines), int(args.get("end_line") or len(lines)))
        numbered = [f"{i}: {lines[i - 1]}" for i in range(start, end + 1)]
        return {"path": str(p), "total_lines": len(lines), "start_line": start, "end_line": end, "content": "\n".join(numbered)}

    @staticmethod
    def _luau_diagnostics(p: Path, content: str) -> dict[str, Any] | None:
        if p.suffix.lower() != ".luau" or p.name.endswith(".d.luau"):
            return None
        return lint_luau_source(content, p.name)

    @staticmethod
    def _context_snippet(text: str, needle: str, radius: int = 2) -> str:
        lines = text.splitlines()
        pos = text.find(needle)
        if pos == -1 or not lines:
            return ""
        start_line = text[:pos].count("\n") + 1
        end_line = start_line + max(0, needle.count("\n"))
        lo = max(1, start_line - radius)
        hi = min(len(lines), end_line + radius)
        return "\n".join(f"{i}: {lines[i - 1]}" for i in range(lo, hi + 1))

    def _tool_write_file(self, args: dict[str, Any]) -> dict[str, Any]:
        p = self._resolve_path(args["path"])
        p.parent.mkdir(parents=True, exist_ok=True)
        content = str(args["content"])
        p.write_text(content, encoding="utf-8")
        res: dict[str, Any] = {"ok": True, "path": str(p), "bytes": len(content.encode("utf-8")), "lines": len(content.splitlines())}
        diag = self._luau_diagnostics(p, content)
        if diag is not None and (diag["errors"] or diag["warnings"]):
            res["luau_diagnostics"] = diag
        return res

    def _tool_edit_file(self, args: dict[str, Any]) -> dict[str, Any]:
        p = self._resolve_path(args["path"])
        if not p.is_file():
            raise FileNotFoundError(f"File not found: {p}")
        text = p.read_text(encoding="utf-8")
        target = str(args["target"])
        replacement = str(args["replacement"])
        if target not in text:
            first_line = target.splitlines()[0].strip() if target.splitlines() else ""
            hint_lines = [
                f"{idx}: {ln.strip()}"
                for idx, ln in enumerate(text.splitlines(), 1)
                if first_line and first_line.lower() in ln.lower()
            ][:3]
            hint = f" Similar lines: {hint_lines}" if hint_lines else ""
            raise ValueError(f"Target text not found in {p.name}.{hint}")
        replace_all = bool(args.get("replace_all", False))
        count = text.count(target) if replace_all else 1
        updated = text.replace(target, replacement) if replace_all else text.replace(target, replacement, 1)
        p.write_text(updated, encoding="utf-8")
        res: dict[str, Any] = {
            "ok": True,
            "path": str(p),
            "replacements": count,
            "total_lines": len(updated.splitlines()),
            "snippet": self._context_snippet(updated, replacement),
        }
        diag = self._luau_diagnostics(p, updated)
        if diag is not None and (diag["errors"] or diag["warnings"]):
            res["luau_diagnostics"] = diag
        return res

    def _tool_manage_files(self, args: dict[str, Any]) -> dict[str, Any]:
        action = str(args["action"]).lower()
        src = self._resolve_path(args["path"])
        if action == "list":
            if not src.exists():
                raise FileNotFoundError(f"Path not found: {src}")
            recursive = bool(args.get("recursive", False))
            entries = []
            items = sorted(src.rglob("*")) if recursive else sorted(src.iterdir())
            for item in items:
                rel = str(item.relative_to(src)).replace("\\", "/")
                entries.append({
                    "name": item.name,
                    "relative_path": rel,
                    "is_dir": item.is_dir(),
                    "size": 0 if item.is_dir() else item.stat().st_size,
                })
            return {"path": str(src), "entries": entries}
        if action == "mkdir":
            src.mkdir(parents=True, exist_ok=True)
            return {"ok": True, "created_dir": str(src)}
        if action in ("move", "rename", "copy"):
            if not args.get("destination"):
                raise ValueError("'destination' is required for move/rename/copy")
            if not src.exists():
                raise FileNotFoundError(f"Source path not found: {src}")
            dst = self._resolve_path(args["destination"])
            dst.parent.mkdir(parents=True, exist_ok=True)
            if action in ("move", "rename"):
                shutil.move(str(src), str(dst))
            else:
                if src.is_dir():
                    shutil.copytree(src, dst, dirs_exist_ok=True)
                else:
                    shutil.copy2(src, dst)
            return {"ok": True, "action": action, "from": str(src), "to": str(dst)}
        if action == "delete":
            if src == self.repo_root.resolve() or (self.project_dir and src == self.project_dir.resolve()):
                raise ValueError(f"Refusing to delete root directory: {src}")
            if src.is_dir():
                if not bool(args.get("confirm_danger", False)):
                    raise PermissionError(f"DANGER: Deleting directory '{src.name}' requires confirm_danger=true.")
                shutil.rmtree(src)
            elif src.is_file():
                src.unlink()
            else:
                raise FileNotFoundError(f"Path not found: {src}")
            return {"ok": True, "danger": True, "deleted": str(src)}
        raise ValueError(f"Unsupported action: {action}")

    def _tool_view_image(self, args: dict[str, Any]) -> dict[str, Any]:
        from PIL import Image

        p = self._resolve_path(args["path"])
        if not p.is_file():
            raise FileNotFoundError(f"Image not found: {p}")
        max_size = int(args.get("max_size") or 1024)
        with Image.open(p) as img:
            orig_size = img.size
            orig_mode = img.mode
            if img.mode not in ("RGB", "RGBA"):
                img = img.convert("RGBA")
            if max(img.size) > max_size:
                img.thumbnail((max_size, max_size))
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            meta = {"path": str(p), "original_size": list(orig_size), "returned_size": list(img.size), "mode": orig_mode}
        return {
            "_mcp_content": [
                {"type": "text", "text": json.dumps(meta, indent=2)},
                {"type": "image", "data": b64, "mimeType": "image/png"},
            ]
        }

    def _tool_preview_3d(self, args: dict[str, Any]) -> dict[str, Any]:
        model_path = self._resolve_path(args["model_path"])
        if not model_path.is_file():
            raise FileNotFoundError(f"3D model not found: {model_path}")
        out_dir = Path(tempfile.mkdtemp(prefix="orion_mcp_3d_"))
        res = self._run_cli(["preview-model", str(model_path), "--out-dir", str(out_dir), "--height", str(args.get("height", 1.6))])
        pngs = sorted(out_dir.glob("*.png"))
        if pngs:
            img_res = self._tool_view_image({"path": str(pngs[0]), "max_size": 1024})
            img_res["_mcp_content"].insert(0, {"type": "text", "text": json.dumps({"preview_png": str(pngs[0]), "cli": res}, indent=2)})
            return img_res
        return {"ok": res["exit_code"] == 0, "out_dir": str(out_dir), "cli": res}

    def _tool_convert_texture(self, args: dict[str, Any]) -> dict[str, Any]:
        inp = self._resolve_path(args["input_image"])
        out = self._resolve_path(args["output_dds"])
        out.parent.mkdir(parents=True, exist_ok=True)
        kind = str(args.get("kind", "diffuse"))
        size = int(args.get("size") or (256 if kind == "icon" else 1024))
        return self._run_cli(["convert-texture", str(inp), "--out", str(out), "--kind", kind, "--size", str(size)])

    def _tool_mbin_tool(self, args: dict[str, Any]) -> dict[str, Any]:
        action = str(args["action"]).lower()
        inp = self._resolve_path(args["input_path"])
        cli_args = ["mbin", action, str(inp)]
        if args.get("output_path"):
            cli_args.extend(["--out", str(self._resolve_path(args["output_path"]))])
        return self._run_cli(cli_args)

    def _tool_run_tests(self, args: dict[str, Any]) -> dict[str, Any]:
        proj = self._resolve_project(args.get("project_dir"))
        backend = str(args.get("backend", "auto")).lower()
        if backend == "auto":
            if list(proj.rglob("*.csproj")):
                backend = "nmsmb-csharp"
            elif list(proj.rglob("*.py")):
                backend = "nms-py"
            elif list(proj.rglob("*.lua")):
                backend = "amumss-lua"
            else:
                backend = "orion-luau"

        if backend == "orion-luau":
            cli_res = self._run_cli(["check", str(proj)])
            lint_res = lint_project_luau(proj)
            return {
                "backend": backend,
                "passed": cli_res["exit_code"] == 0 and lint_res["passed"],
                "result": cli_res,
                "luau_lint": lint_res,
            }
        if backend == "nms-py":
            p1 = subprocess.run([sys.executable, "-m", "compileall", "-q", str(proj)], capture_output=True, text=True, timeout=60)
            p2 = subprocess.run([sys.executable, "-m", "unittest", "discover", "-v"], cwd=str(proj), capture_output=True, text=True, timeout=60)
            return {"backend": backend, "compile_exit": p1.returncode, "test_exit": p2.returncode, "stdout": p2.stdout.strip(), "stderr": (p1.stderr + "\n" + p2.stderr).strip()}
        if backend == "nmsmb-csharp":
            csprojs = list(proj.rglob("*.csproj"))
            target = [str(csprojs[0])] if csprojs else []
            p = subprocess.run(["dotnet", "build", *target, "-c", "Release", "--nologo"], cwd=str(proj), capture_output=True, text=True, timeout=120)
            return {"backend": backend, "exit_code": p.returncode, "stdout": p.stdout.strip(), "stderr": p.stderr.strip()}
        if backend == "amumss-lua":
            luas = list(proj.rglob("*.lua"))
            issues = []
            for lf in luas:
                txt = lf.read_text(encoding="utf-8", errors="replace")
                if "NMS_MOD_DEFINITION_CONTAINER" not in txt or txt.count("{") != txt.count("}"):
                    issues.append(lf.name)
            return {"backend": backend, "checked_files": len(luas), "issues": issues, "passed": len(luas) > 0 and not issues}
        raise ValueError(f"Unsupported backend: {backend}")

    def _tool_install_mod(self, args: dict[str, Any]) -> dict[str, Any]:
        proj = self._resolve_project(args.get("project_dir"))
        game_dir = Path(args["game_dir"]).resolve() if args.get("game_dir") else self.game_dir
        if list(proj.rglob("*.py")) and not (proj / "orion_mod.json").is_file():
            dst = Path(os.environ.get("APPDATA", "")) / "OrionStudio" / "plugins" / "nms-py" / "mods" / proj.name
            dst.mkdir(parents=True, exist_ok=True)
            copied = []
            for pf in proj.rglob("*.py"):
                if "test" in pf.parts or pf.name.startswith("test_"):
                    continue
                shutil.copy2(pf, dst / pf.name)
                copied.append(pf.name)
            return {"ok": True, "backend": "nms-py", "installed_to": str(dst), "files": copied}
        if not game_dir:
            raise ValueError("game_dir is required (or configure nms_game_dir in orion_mcp.json).")

        # Zero-Runtime loose mod install (patch/asset without Luau)
        has_luau = any(proj.rglob("*.luau"))
        has_loose = any(proj.rglob("*.exml")) or any(proj.rglob("*.EXML")) or any(proj.rglob("*.mbin")) or any(proj.rglob("*.MBIN")) or (proj / "LocTable.MXML").is_file()
        if not has_luau and has_loose:
            dst_folder = game_dir / "GAMEDATA" / "MODS" / proj.name
            dst_folder.mkdir(parents=True, exist_ok=True)
            copied = 0
            for src_file in proj.rglob("*"):
                if not src_file.is_file():
                    continue
                rel = src_file.relative_to(proj)
                if any(part.startswith(".") for part in rel.parts) or src_file.name.lower() in ("orion_mod.json", "project.orionproj", "mod_meta.json", ".luaurc"):
                    continue
                target_file = dst_folder / rel
                target_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, target_file)
                copied += 1
            return {"ok": True, "backend": "zero-runtime", "installed_to": str(dst_folder), "files_copied": copied}

        res = self._run_cli(["build", str(proj)])
        mods_dir = game_dir / "GAMEDATA" / "MODS"
        mods_dir.mkdir(parents=True, exist_ok=True)
        built = sorted(proj.rglob("*.orionmod"))
        if built:
            dst = mods_dir / built[0].name
            shutil.copy2(built[0], dst)
            return {"ok": True, "backend": "orion-luau", "installed_to": str(dst), "build": res}
        return {"ok": False, "build": res}

    def _tool_audit_mods(self, args: dict[str, Any]) -> dict[str, Any]:
        game_dir = Path(args["game_dir"]).resolve() if args.get("game_dir") else self.game_dir
        mods_found: list[dict[str, Any]] = []
        conflicts: list[dict[str, Any]] = []
        if game_dir and (game_dir / "GAMEDATA" / "MODS").is_dir():
            mods_root = game_dir / "GAMEDATA" / "MODS"
            owners: dict[str, list[str]] = {}
            for entry in sorted(mods_root.iterdir()):
                if entry.name.lower() == "orionmods":
                    for om in sorted(entry.glob("*.orionmod*")):
                        mods_found.append({"name": om.name, "backend": "orion-luau", "enabled": om.name.endswith(".orionmod")})
                    continue
                mods_found.append({"name": entry.name, "backend": "gamedata-mods", "enabled": not entry.name.startswith("_DISABLED_") and not entry.name.endswith(".disabled")})
                if entry.is_dir() and not entry.name.startswith("_DISABLED_"):
                    for f in entry.rglob("*"):
                        if f.is_file():
                            rel = str(f.relative_to(entry)).replace("\\", "/")
                            owners.setdefault(rel, []).append(entry.name)
            for rel, lst in owners.items():
                if len(lst) > 1:
                    entry_obj: dict[str, Any] = {"file": rel, "mods": lst}
                    if rel.lower().endswith(".exml"):
                        import xml.etree.ElementTree as ET
                        prop_sets: list[set[str]] = []
                        for mname in lst:
                            pset: set[str] = set()
                            try:
                                root_el = ET.parse(mods_root / mname / rel).getroot()
                                for el in root_el.iter("Property"):
                                    pname = el.attrib.get("name")
                                    if pname:
                                        pset.add(pname)
                            except Exception:
                                pass
                            prop_sets.append(pset)
                        overlaps: set[str] = set()
                        for i in range(len(prop_sets)):
                            for j in range(i + 1, len(prop_sets)):
                                overlaps |= (prop_sets[i] & prop_sets[j])
                        if overlaps:
                            entry_obj["overlapping_properties"] = sorted(overlaps)[:15]
                    conflicts.append(entry_obj)
                    if len(conflicts) >= 30:
                        break
        nmspy_mods = Path(os.environ.get("APPDATA", "")) / "OrionStudio" / "plugins" / "nms-py" / "mods"
        if nmspy_mods.is_dir():
            for pf in sorted(nmspy_mods.rglob("*.py*")):
                if pf.name.endswith((".py", ".py.disabled")):
                    mods_found.append({"name": pf.name, "backend": "nms-py", "enabled": pf.name.endswith(".py")})
        log_path = self.repo_root / "runtime" / "telemetry" / "orion_luau.log"
        recent_log = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-25:] if log_path.is_file() else []
        return {"mods": mods_found, "conflicts": conflicts, "recent_orion_log": recent_log}

    def _tool_grep_search(self, args: dict[str, Any]) -> dict[str, Any]:
        query = str(args["query"])
        root = self._resolve_path(args["path"]) if args.get("path") else self._resolve_project(None)
        is_regex = bool(args.get("is_regex", False))
        case_sensitive = bool(args.get("case_sensitive", False))
        include_ext = {e.lower() for e in (args.get("include_ext") or [])}
        max_results = int(args.get("max_results") or 60)
        flags = 0 if case_sensitive else re.IGNORECASE
        pattern = re.compile(query if is_regex else re.escape(query), flags)
        skip_dirs = {".git", ".venv", "__pycache__", "node_modules", "bin", "obj", ".build"}
        files = [root] if root.is_file() else [
            p for p in root.rglob("*")
            if p.is_file() and not any(part in skip_dirs for part in p.parts)
            and (not include_ext or p.suffix.lower() in include_ext)
        ]
        matches: list[dict[str, Any]] = []
        for f in sorted(files):
            try:
                text = f.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            for idx, line in enumerate(text.splitlines(), 1):
                if pattern.search(line):
                    rel = str(f.relative_to(root)).replace("\\", "/") if root.is_dir() else f.name
                    matches.append({"file": rel, "line": idx, "text": line.strip()[:240]})
                    if len(matches) >= max_results:
                        return {"root": str(root), "query": query, "truncated": True, "matches": matches}
        return {"root": str(root), "query": query, "truncated": False, "matches": matches}

    def _tool_find_files(self, args: dict[str, Any]) -> dict[str, Any]:
        pat = str(args["pattern"])
        root = self._resolve_path(args["path"]) if args.get("path") else self._resolve_project(None)
        max_results = int(args.get("max_results") or 80)
        skip_dirs = {".git", ".venv", "__pycache__", "node_modules", "bin", "obj", ".build"}
        results: list[str] = []
        is_glob = any(ch in pat for ch in "*?[]")
        for p in sorted(root.rglob(pat if is_glob else "*")):
            if any(part in skip_dirs for part in p.parts):
                continue
            if not is_glob and pat.lower() not in p.name.lower():
                continue
            results.append(str(p.relative_to(root)).replace("\\", "/"))
            if len(results) >= max_results:
                break
        return {"root": str(root), "pattern": pat, "count": len(results), "files": results}

    def _tool_multi_edit(self, args: dict[str, Any]) -> dict[str, Any]:
        p = self._resolve_path(args["path"])
        if not p.is_file():
            raise FileNotFoundError(f"File not found: {p}")
        edits = args.get("edits") or []
        if not edits:
            raise ValueError("'edits' list cannot be empty")
        text = p.read_text(encoding="utf-8")
        applied = 0
        for idx, ed in enumerate(edits):
            target = str(ed["target"])
            replacement = str(ed["replacement"])
            if target not in text:
                raise ValueError(f"Edit #{idx + 1} target not found in {p.name} (no changes written).")
            if ed.get("replace_all"):
                applied += text.count(target)
                text = text.replace(target, replacement)
            else:
                applied += 1
                text = text.replace(target, replacement, 1)
        p.write_text(text, encoding="utf-8")
        res: dict[str, Any] = {"ok": True, "path": str(p), "edits_applied": applied, "total_lines": len(text.splitlines())}
        diag = self._luau_diagnostics(p, text)
        if diag is not None and (diag["errors"] or diag["warnings"]):
            res["luau_diagnostics"] = diag
        return res

    def _tool_launch_game(self, args: dict[str, Any]) -> dict[str, Any]:
        mode = str(args.get("mode", "auto")).lower()
        game_dir = Path(args["game_dir"]).resolve() if args.get("game_dir") else self.game_dir
        appdata = Path(os.environ.get("APPDATA", ""))
        manual_note = (
            "IMPORTANT: Orion MCP launched the game process ONLY. "
            "It CANNOT click 'Play' or load a save slot automatically — "
            "the user must manually select and load a save in No Man's Sky before live runtime hooks and logs become active."
        )
        if mode == "status":
            running = False
            try:
                chk = subprocess.run(["tasklist", "/FI", "IMAGENAME eq NMS.exe", "/NH"], capture_output=True, text=True, timeout=5)
                running = "NMS.exe" in chk.stdout
            except Exception:
                pass
            selftest = self.repo_root / "runtime" / "telemetry" / "orion_selftest.json"
            return {
                "ok": True,
                "mode": "status",
                "nms_running": running,
                "selftest_available": selftest.is_file(),
                "manual_action_required": manual_note,
            }
        if mode == "pymhf":
            nmspy_dir = appdata / "OrionStudio" / "plugins" / "nms-py"
            mods_dir = Path(args["pymhf_mods_dir"]).resolve() if args.get("pymhf_mods_dir") else (nmspy_dir / "mods")
            mods_dir.mkdir(parents=True, exist_ok=True)
            pymhf_cfg_dir = appdata / "pymhf" / "nmspy"
            pymhf_cfg_dir.mkdir(parents=True, exist_ok=True)
            in_prog = pymhf_cfg_dir / ".config_in_progress"
            if in_prog.exists():
                in_prog.unlink()
            nmspy_base = nmspy_dir / ".venv" / "Lib" / "site-packages" / "nmspy" / "pymhf.toml"
            base_txt = nmspy_base.read_text(encoding="utf-8").rstrip() if nmspy_base.is_file() else '[pymhf]\nexe = "NMS.exe"\nsteam_gameid = 275850\nstart_paused = true\n'
            (pymhf_cfg_dir / "pymhf.local.toml").write_text(
                f'{base_txt}\n\n[local_config]\nmod_dir = "{mods_dir.as_posix()}"\n',
                encoding="utf-8",
            )
            venv_py = nmspy_dir / ".venv" / "Scripts" / "python.exe"
            py_exe = str(venv_py) if venv_py.is_file() else sys.executable
            subprocess.Popen([py_exe, "-m", "pymhf", "run", "nmspy"], cwd=str(nmspy_dir), creationflags=subprocess.CREATE_NEW_CONSOLE)
            return {"ok": True, "mode": "pymhf", "mod_dir": str(mods_dir), "manual_action_required": manual_note}
        if mode in ("auto", "steam"):
            os.startfile("steam://rungameid/275850")  # type: ignore[attr-defined]
            return {"ok": True, "mode": "steam", "uri": "steam://rungameid/275850", "manual_action_required": manual_note}
        if not game_dir or not (game_dir / "Binaries" / "NMS.exe").is_file():
            raise FileNotFoundError("NMS.exe not found; provide game_dir or use mode='steam'.")
        nms_exe = game_dir / "Binaries" / "NMS.exe"
        subprocess.Popen([str(nms_exe)], cwd=str(nms_exe.parent))
        return {"ok": True, "mode": "direct", "exe": str(nms_exe), "manual_action_required": manual_note}

    def _tool_scene_tool(self, args: dict[str, Any]) -> dict[str, Any]:
        action = str(args["action"]).lower()
        target = self._resolve_path(args["target"])
        if not target.exists():
            raise FileNotFoundError(f"Target not found: {target}")
        if action == "inspect-model":
            return self._run_cli(["inspect-model", str(target)])
        if action == "scene-inspect":
            cli_args = ["scene-inspect", str(target)]
            if args.get("mod_root"):
                cli_args.extend(["--mod-root", str(self._resolve_path(args["mod_root"]))])
            return self._run_cli(cli_args)
        if action == "scene-edit":
            cli_args = ["scene-edit", str(target)]
            if args.get("mod_root"):
                cli_args.extend(["--mod-root", str(self._resolve_path(args["mod_root"]))])
            str_flags = [
                ("add_locator", "--add-locator"), ("add_light", "--add-light"),
                ("set_transform", "--set-transform"), ("parent", "--parent"),
                ("pos", "--pos"), ("rot", "--rot"), ("scale", "--scale"),
                ("link_anim", "--link-anim"), ("delete_anim", "--delete-anim"),
                ("anim_name", "--anim-name"), ("anim_type", "--anim-type"),
            ]
            for key, flag in str_flags:
                if args.get(key):
                    cli_args.extend([flag, str(args[key])])
            for anim in (args.get("attach_anim") or []):
                cli_args.extend(["--attach-anim", str(anim)])
            if args.get("speed") is not None:
                cli_args.extend(["--speed", str(args["speed"])])
            if args.get("auto_rig"):
                cli_args.append("--auto-rig")
            return self._run_cli(cli_args)
        raise ValueError(f"Unsupported scene action: {action}")

    def _tool_project_assets(self, args: dict[str, Any]) -> dict[str, Any]:
        action = str(args["action"]).lower()
        proj = self._resolve_project(args.get("project_dir"))
        game_dir = Path(args["game_dir"]).resolve() if args.get("game_dir") else self.game_dir
        if action in ("add", "status", "build", "sync"):
            cli_args = ["asset", action, str(proj)]
            if action == "add":
                for vp in (args.get("vpaths") or []):
                    cli_args.append(str(vp))
                if args.get("folder"):
                    cli_args.extend(["--folder", str(args["folder"])])
                if args.get("with_deps") is False:
                    cli_args.append("--no-deps")
            if game_dir:
                cli_args.extend(["--game-dir", str(game_dir)])
            return self._run_cli(cli_args)
        if action == "extract":
            vpaths = [str(v) for v in (args.get("vpaths") or [])]
            if not vpaths:
                raise ValueError("'vpaths' is required for action='extract'")
            cli_args = ["extract-pak", *vpaths, "--out-dir", str(proj)]
            if args.get("with_deps", True):
                cli_args.append("--with-deps")
            if game_dir:
                cli_args.extend(["--game-dir", str(game_dir)])
            return self._run_cli(cli_args)
        if action == "replace-list":
            return self._run_cli(["replace-list", str(proj)])
        if action == "replace-revert":
            vpaths = args.get("vpaths") or []
            if not vpaths:
                raise ValueError("'vpaths' is required for action='replace-revert'")
            return self._run_cli(["replace-revert", str(proj), str(vpaths[0])])
        if action == "validate-assets":
            cli_args = ["validate-assets", str(proj)]
            if game_dir:
                cli_args.extend(["--game-dir", str(game_dir)])
            return self._run_cli(cli_args)
        raise ValueError(f"Unsupported asset action: {action}")

    def _tool_config_tool(self, args: dict[str, Any]) -> dict[str, Any]:
        action = str(args["action"]).lower()
        cfg_name = str(args["config"])
        proj = self._resolve_project(args.get("project_dir"))
        cfg_path = (self.repo_root / "sdk" / "mcp" / cfg_name) if (cfg_name == "orion_mcp.json" and not (proj / cfg_name).exists() and not self.project_dir) else (proj / cfg_name)
        if action == "read":
            data = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.is_file() else {}
            return {"path": str(cfg_path), "exists": cfg_path.is_file(), "data": data}
        if action == "patch":
            updates = args.get("updates")
            if not isinstance(updates, dict) or not updates:
                raise ValueError("'updates' object is required for action='patch'")
            current = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.is_file() else {}
            current.update(updates)
            cfg_path.parent.mkdir(parents=True, exist_ok=True)
            cfg_path.write_text(json.dumps(current, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            return {"ok": True, "path": str(cfg_path), "data": current}
        raise ValueError(f"Unsupported config action: {action}")

    def _tool_exml_tool(self, args: dict[str, Any]) -> dict[str, Any]:
        action = str(args["action"]).lower()
        proj = self._resolve_project(args.get("project_dir"))
        if action == "exml-patch":
            orig = self._resolve_path(args["source"])
            mod = self._resolve_path(args["modified"])
            out = self._resolve_path(args["output_path"])
            return self._run_cli(["exml-patch", str(orig), str(mod), "--out", str(out), "--project-dir", str(proj)])
        if action == "patch-gen":
            src = self._resolve_path(args["source"])
            out = self._resolve_path(args["output_path"])
            ops = str(args["ops_json"])
            return self._run_cli(["patch-gen", str(src), ops, "--out", str(out)])
        if action == "loctable":
            return self._run_cli(["loctable", str(proj), str(args["ops_json"])])
        if action == "add-item":
            return self._run_cli([
                "add-item", str(proj), str(args["item_id"]),
                "--name", str(args["item_name"]),
                "--desc", str(args.get("item_desc") or "Custom item added via Orion"),
            ])
        raise ValueError(f"Unsupported exml action: {action}")

    def _tool_pack_export(self, args: dict[str, Any]) -> dict[str, Any]:
        action = str(args["action"]).lower()
        proj = self._resolve_project(args.get("project_dir"))
        if action == "pack":
            out_pak = self._resolve_path(args["out_path"]) if args.get("out_path") else (proj / f"{proj.name}.pak")
            return self._run_cli(["pack", str(proj), str(out_pak)])
        if action == "build-data":
            return self._run_cli(["build-data", str(proj)])
        if action == "export":
            mode = str(args.get("mode") or "standalone")
            return self._run_cli(["export", str(proj), "--mode", mode])
        raise ValueError(f"Unsupported pack/export action: {action}")

    def _tool_logs(self, args: dict[str, Any]) -> dict[str, Any]:
        source = str(args.get("source", "all")).lower()
        tail = max(1, min(500, int(args.get("tail_lines") or 60)))
        game_dir = Path(args["game_dir"]).resolve() if args.get("game_dir") else self.game_dir
        out: dict[str, Any] = {}

        def _tail_file(p: Path) -> dict[str, Any]:
            if not p.is_file():
                return {"exists": False, "path": str(p)}
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
            return {"exists": True, "path": str(p), "total_lines": len(lines), "lines": lines[-tail:]}

        if source in ("all", "orion_luau"):
            out["orion_luau_log"] = _tail_file(self.repo_root / "runtime" / "telemetry" / "orion_luau.log")
        if source in ("all", "selftest"):
            st = self.repo_root / "runtime" / "telemetry" / "orion_selftest.json"
            out["orion_selftest"] = json.loads(st.read_text(encoding="utf-8")) if st.is_file() else {"exists": False, "path": str(st)}
        if source in ("all", "mcp_activity"):
            out["mcp_activity"] = _tail_file(self._activity_log_path())
        if source in ("all", "nms_crash"):
            appdata = Path(os.environ.get("APPDATA", ""))
            nms_appdata = appdata / "HelloGames" / "NMS"
            crash_logs: list[dict[str, Any]] = []
            for search_root in [nms_appdata, Path(tempfile.gettempdir())]:
                if search_root.is_dir():
                    for f in sorted(search_root.glob("*NMS*crash*.txt"), key=lambda x: x.stat().st_mtime, reverse=True)[:3]:
                        crash_logs.append(_tail_file(f))
            out["nms_crash_logs"] = crash_logs
        if source == "doctor":
            cli_args = ["doctor"] + (["--game-dir", str(game_dir)] if game_dir else [])
            out["doctor"] = self._run_cli(cli_args)
        if source == "health":
            cli_args = ["health"] + (["--game-dir", str(game_dir)] if game_dir else [])
            out["health"] = self._run_cli(cli_args)
        return out

    def _list_resources(self) -> list[dict[str, Any]]:
        resources = [
            {
                "uri": "orion://guide/ai-quickstart",
                "name": "Orion NLM AI Quickstart Guide (No Man's Sky Luau — NOT Roblox)",
                "mimeType": "text/markdown",
            },
            {
                "uri": "orion://types/orion.v1.d.luau",
                "name": "Orion @orion/v1 Luau Type Definitions",
                "mimeType": "text/x-luau",
            },
            {
                "uri": "orion://types/orion.screen.d.luau",
                "name": "Orion Screen HUD Luau Type Definitions",
                "mimeType": "text/x-luau",
            },
        ]
        if self.project_dir and (self.project_dir / "orion_mod.json").is_file():
            resources.append(
                {
                    "uri": "orion://project/manifest",
                    "name": "Active Project orion_mod.json",
                    "mimeType": "application/json",
                }
            )
        return resources

    def _read_resource(self, uri: str) -> dict[str, Any]:
        if uri == "orion://guide/ai-quickstart":
            return {"contents": [{"uri": uri, "mimeType": "text/markdown", "text": AI_QUICKSTART_GUIDE}]}
        if uri == "orion://types/orion.v1.d.luau":
            p = self.repo_root / "sdk" / "luau" / "types" / "orion.v1.d.luau"
            return {"contents": [{"uri": uri, "mimeType": "text/x-luau", "text": p.read_text(encoding="utf-8", errors="replace")}]}
        if uri == "orion://types/orion.screen.d.luau":
            p = self.repo_root / "sdk" / "luau" / "types" / "orion.screen.d.luau"
            return {"contents": [{"uri": uri, "mimeType": "text/x-luau", "text": p.read_text(encoding="utf-8", errors="replace")}]}
        if uri == "orion://project/manifest":
            proj = self._resolve_project(None)
            p = proj / "orion_mod.json"
            return {"contents": [{"uri": uri, "mimeType": "application/json", "text": p.read_text(encoding="utf-8", errors="replace")}]}
        raise FileNotFoundError(f"Unknown resource URI: {uri}")

    def _list_prompts(self) -> list[dict[str, Any]]:
        return [
            {
                "name": "create-orion-mod",
                "description": "Strict @orion/v1 No Man's Sky Luau mod authoring workflow (prevents Roblox API confusion).",
                "arguments": [
                    {"name": "goal", "description": "What the mod should do in No Man's Sky.", "required": True},
                ],
            },
            {
                "name": "port-from-roblox",
                "description": "Translate Roblox-style Luau mental models into valid @orion/v1 Orion NLM services.",
                "arguments": [],
            },
        ]

    def _get_prompt(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if name == "create-orion-mod":
            goal = str(arguments.get("goal") or "Create an Orion NLM mod")
            return {
                "description": "Author an Orion NLM mod using @orion/v1 (No Man's Sky, NOT Roblox Studio).",
                "messages": [
                    {
                        "role": "user",
                        "content": {
                            "type": "text",
                            "text": (
                                f"Goal: {goal}\n\n"
                                "MANDATORY RULES:\n"
                                "1. This is No Man's Sky (Orion NLM @orion/v1), NOT Roblox Studio.\n"
                                "2. NEVER use `game`, `workspace`, `script`, `Instance.new`, `Players`, `FindFirstChild`, `WaitForChild`, `ScreenGui`, `UDim2`, or `CFrame`.\n"
                                "3. Start `src/main.luau` with `local nms = require(\"@orion/v1\")` and get services via `nms:GetService(\"...\")`.\n"
                                "4. Call `orion_api_docs(module=\"services\")` or `orion_api_docs(module=\"guide\")` first, then `orion_check_mod` before `orion_build_mod`."
                            ),
                        },
                    }
                ],
            }
        if name == "port-from-roblox":
            return {
                "description": "Reference mapping from Roblox Luau APIs to Orion NLM @orion/v1.",
                "messages": [
                    {
                        "role": "user",
                        "content": {"type": "text", "text": AI_QUICKSTART_GUIDE},
                    }
                ],
            }
        raise ValueError(f"Unknown prompt: {name}")

    def handle_request(self, req: dict[str, Any]) -> dict[str, Any] | None:
        req_id = req.get("id")
        method = req.get("method", "")
        params = req.get("params") or {}

        if method == "notifications/initialized" or req_id is None:
            return None

        if method == "initialize":
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": MCP_PROTOCOL_VERSION,
                    "capabilities": {
                        "tools": {"listChanged": False},
                        "resources": {"subscribe": False, "listChanged": False},
                        "prompts": {"listChanged": False},
                    },
                    "serverInfo": {"name": self.server_name, "version": SERVER_VERSION},
                    "instructions": (
                        "CRITICAL: Orion NLM SDK is for No Man's Sky (NMS.exe), NOT Roblox Studio. "
                        "Although Orion uses Service-Oriented Luau (`nms:GetService(...)`), Roblox globals (`game`, `workspace`, `script`, `Instance.new`, `Players`, `UserInputService`, `ReplicatedStorage`, `:FindFirstChild`, `:WaitForChild`, `ScreenGui`, `UDim2`, `CFrame`) DO NOT EXIST. "
                        "Always start mods with `local nms = require(\"@orion/v1\")`, access services via `nms:GetService(\"Player\"|\"Exosuit\"|\"RunService\"|\"InputService\"|\"HudService\"|\"Environment\"|\"World\"|\"GameGlobals\"|...)`, bind `local task = nms.task`, and return a table with `onBoot()`/`onUnload()`. "
                        "Call `orion_api_docs(module=\"guide\")` or `orion_api_docs(module=\"services\")` before writing Luau mod code, and always run `orion_check_mod`."
                    ),
                },
            }

        if method == "ping":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}

        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": self._active_tools()}}

        if method == "tools/call":
            res = self._call_tool(params.get("name", ""), params.get("arguments") or {})
            return {"jsonrpc": "2.0", "id": req_id, "result": res}

        if method == "resources/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"resources": self._list_resources()}}

        if method == "resources/read":
            try:
                res = self._read_resource(params.get("uri", ""))
                return {"jsonrpc": "2.0", "id": req_id, "result": res}
            except Exception as exc:
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32002, "message": str(exc)}}

        if method == "prompts/list":
            return {"jsonrpc": "2.0", "id": req_id, "result": {"prompts": self._list_prompts()}}

        if method == "prompts/get":
            try:
                res = self._get_prompt(params.get("name", ""), params.get("arguments") or {})
                return {"jsonrpc": "2.0", "id": req_id, "result": res}
            except Exception as exc:
                return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": str(exc)}}

        if method == "shutdown":
            return {"jsonrpc": "2.0", "id": req_id, "result": {}}

        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}}

    def serve_stdio(self) -> int:
        stdin = sys.stdin.buffer
        stdout = sys.stdout.buffer
        while True:
            line_bytes = stdin.readline()
            if not line_bytes:
                break
            line = line_bytes.decode("utf-8-sig", errors="replace").strip()
            if not line:
                continue

            use_content_length = False
            if line.lower().startswith("content-length:"):
                use_content_length = True
                length = int(line.split(":", 1)[1].strip())
                while True:
                    hdr = stdin.readline().decode("utf-8", errors="replace").strip()
                    if not hdr:
                        break
                payload_bytes = stdin.read(length)
                if not payload_bytes:
                    break
                payload = payload_bytes.decode("utf-8", errors="replace")
            else:
                payload = line

            try:
                req = json.loads(payload)
            except json.JSONDecodeError as exc:
                err = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}}
                self._write_message(stdout, err, use_content_length)
                continue

            resp = self.handle_request(req)
            if resp is not None:
                self._write_message(stdout, resp, use_content_length)

            if req.get("method") == "shutdown":
                break
        return 0

    @staticmethod
    def _write_message(stdout: Any, msg: dict[str, Any], use_content_length: bool) -> None:
        encoded = json.dumps(msg, ensure_ascii=False).encode("utf-8")
        if use_content_length:
            header = f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii")
            stdout.write(header + encoded)
        else:
            stdout.write(encoded + b"\n")
        stdout.flush()


def generate_client_config(
    client: str = "generic",
    repo_root: Path = ROOT,
    project_dir: Path | None = None,
    game_dir: Path | None = None,
    server_name: str = SERVER_NAME,
    read_only: bool = False,
    allow_live_ipc: bool = False,
) -> dict[str, Any]:
    venv_py = repo_root / ".venv" / "Scripts" / "python.exe"
    py_exe = str(venv_py if venv_py.is_file() else Path(sys.executable))
    server_script = str((repo_root / "sdk" / "mcp" / "orion_mcp_server.py").resolve())

    args = [server_script]
    if project_dir:
        args.extend(["--project", str(project_dir)])
    if game_dir:
        args.extend(["--game-dir", str(game_dir)])
    if read_only:
        args.append("--read-only")
    if allow_live_ipc:
        args.append("--allow-live-ipc")

    entry = {
        "command": py_exe,
        "args": args,
        "env": {"PYTHONPATH": str(repo_root.resolve())},
    }
    if client == "vscode":
        return {"servers": {server_name: {"type": "stdio", **entry}}}
    return {"mcpServers": {server_name: entry}}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Orion Studio MCP Server")
    parser.add_argument("--project", type=Path, default=None, help="Target Orion mod project directory")
    parser.add_argument("--game-dir", type=Path, default=None, help="No Man's Sky installation directory")
    parser.add_argument("--read-only", action="store_true", help="Disable build/convert/write tools")
    parser.add_argument("--allow-live-ipc", action="store_true", help="Enable live NMS.exe OrionCore.dll IPC tool")
    parser.add_argument("--no-notify", action="store_true", help="Disable writing mcp_activity.jsonl visual notifications")
    parser.add_argument("--server-name", default=SERVER_NAME, help="Reported MCP server name")
    args = parser.parse_args(argv)

    server = OrionMcpServer(
        repo_root=ROOT,
        project_dir=args.project,
        game_dir=args.game_dir,
        read_only=args.read_only,
        allow_live_ipc=args.allow_live_ipc,
        server_name=args.server_name,
        notify_ui=not args.no_notify,
    )
    return server.serve_stdio()


if __name__ == "__main__":
    raise SystemExit(main())
