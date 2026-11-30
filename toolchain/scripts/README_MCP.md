# OrionCore MCP Servers

- **Official Modder SDK MCP Server:** `sdk/mcp/orion_mcp_server.py`
- **DevOps & Build-Testing MCP Server:** `toolchain/scripts/orion_mcp.py`

## MCP Client Configuration

Add this entry to your MCP servers config:

```json
{
  "mcpServers": {
    "orion-sdk": {
      "command": "<ORION_ROOT>\\.venv\\Scripts\\python.exe",
      "args": ["<ORION_ROOT>\\sdk\\mcp\\orion_mcp_server.py"],
      "env": {
        "PYTHONPATH": "<ORION_ROOT>"
      }
    },
    "orion-devops": {
      "command": "<ORION_ROOT>\\.venv\\Scripts\\python.exe",
      "args": ["<ORION_ROOT>\\toolchain\\scripts\\orion_mcp.py"],
      "env": {
        "PYTHONPATH": "<ORION_ROOT>"
      }
    }
  }
}
```

## Available DevOps Tools (`toolchain/scripts/orion_mcp.py`)

- `orion_autopilot(exe_path, isolated)` — Run Orion Update Autopilot v5.0 on current or historical `NMS.exe`.
- `orion_discover(command, target)` — On-demand `strings`, `xrefs`, `callers`, `aob` discovery.
- `orion_validate()` — Run full validation suite (`toolchain/scripts/validate.py`).
- `orion_build_dll()` — Compile `OrionCore.dll` and native targets via `build.bat`.
- `orion_read_selftest()` — Read live `orion_selftest.json`.
- `nms_download_depot(manifest_id, username, dest_dir, exe_only)` — Download historical builds using DepotDownloader's saved `-remember-password` session.
- `nms_switch_build("old" | "current")` — Safely swap `No Man's Sky` between OLD and CURRENT builds without losing either.

