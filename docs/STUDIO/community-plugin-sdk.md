# Community Plugin SDK (`orion_plugin.json`)

Orion Studio supports **declarative community plugins** without requiring Studio recompilation or GPL/AGPL code coupling.

Any folder placed in `%APPDATA%\OrionStudio\plugins\<plugin-id>\` (or imported via **Plugins → + Import Plugin**) with an `orion_plugin.json` manifest is automatically discovered and integrated into:
- **Community Plugins** manager (marked with `Unofficial Connection`)
- **New Project** dialog (when `switches_mod_backend` is `true`)
- **Test Runner & Logs** (`check`, `build`, `test`)
- **API Browser** (`api_catalog`)
- **PCBANKS Browser → Insert Reference** (`asset_snippet_template`)
- **Mod Guard (`F8`)** (`telemetry.log_file`)

---

## Manifest Schema (`orion_plugin.json`)

```json
{
  "schema_version": "1.0",
  "id": "my-community-tool",
  "name": "My Community Tool",
  "version": "1.0.0",
  "author": "YourName",
  "description": "Custom CLI or modding backend for No Man's Sky.",
  "repo_url": "https://github.com/yourname/your-tool",
  "capability_badge": "Mod Backend",
  "switches_mod_backend": true,
  "primary_extension": ".txt",
  "syntax_highlighting": "Luau",
  "build_button_label": "Run My Tool",
  "asset_snippet_template": "// {engine_class}: {vpath}\n",
  "commands": {
    "check": { "exe": "python", "args": "check.py \"{active_file}\"", "cwd": "{plugin_dir}" },
    "build": { "exe": "python", "args": "build.py \"{project_dir}\"", "cwd": "{plugin_dir}" },
    "install": { "exe": "python", "args": "install.py \"{project_dir}\" \"{nms_dir}\"", "cwd": "{plugin_dir}" },
    "launch": { "exe": "cmd.exe", "args": "/c start \"\" \"{nms_dir}\\Binaries\\NMS.exe\"", "cwd": "{nms_dir}", "detached": true },
    "test": { "exe": "python", "args": "-m unittest discover -s tests -v", "cwd": "{project_dir}" }
  },
  "templates": [
    {
      "id": "example",
      "label": "Starter Mod",
      "relative_path": "source/{mod_id}.txt",
      "content": "# {mod_name} by {author}\n"
    }
  ],
  "api_catalog": [
    {
      "namespace": "MyTool",
      "signature": "patch_mbin(vpath)",
      "snippet": "patch_mbin(\"GCPLAYERGLOBALS.GLOBAL.MBIN\")"
    }
  ],
  "telemetry": {
    "log_file": "{plugin_dir}/plugin.log"
  }
}
```

## Available Placeholders
- `{project_dir}`: Active mod project root directory
- `{active_file}`: Currently focused editor file path
- `{plugin_dir}`: Installed plugin directory (`%APPDATA%\OrionStudio\plugins\<id>`)
- `{nms_dir}`: Configured No Man's Sky game directory
- `{mod_id}` / `{mod_name}` / `{author}`: Active project metadata
- `{vpath}`, `{file_name}`, `{full_path}`, `{engine_class}`, `{symbol}`: Used in `asset_snippet_template`
