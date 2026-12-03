import tempfile
import unittest
from pathlib import Path

from sdk.mcp.orion_mcp_server import OrionMcpServer, lint_luau_source, lint_project_luau

ROOT = Path(__file__).resolve().parent.parent


class TestOrionMcpServer(unittest.TestCase):
    def setUp(self) -> None:
        self.server = OrionMcpServer(repo_root=ROOT)

    def test_initialize_warns_not_roblox(self) -> None:
        resp = self.server.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertIsNotNone(resp)
        instructions = resp["result"]["instructions"]
        self.assertIn("NOT Roblox Studio", instructions)
        self.assertIn("@orion/v1", instructions)
        self.assertIn("prompts", resp["result"]["capabilities"])

    def test_api_docs_guide_and_resource(self) -> None:
        guide = self.server._dispatch_tool("orion_api_docs", {"module": "guide"})
        self.assertIn("THIS IS NOT ROBLOX STUDIO", guide["guide"])
        self.assertIn("Exosuit:SetSpeedProfile", guide["guide"])

        services = self.server._dispatch_tool("orion_api_docs", {"module": "services"})
        self.assertIn("Exosuit", services["services"])
        self.assertIn("HudService", services["services"])

        search_all = self.server._dispatch_tool("orion_api_docs", {"module": "all", "query": "SetSpeedProfile"})
        self.assertGreater(search_all["count"], 0)

        resources = self.server._list_resources()
        uris = {r["uri"] for r in resources}
        self.assertIn("orion://guide/ai-quickstart", uris)

        res = self.server._read_resource("orion://guide/ai-quickstart")
        self.assertIn("THIS IS NOT ROBLOX STUDIO", res["contents"][0]["text"])

    def test_list_projects(self) -> None:
        res = self.server._dispatch_tool("orion_list_projects", {})
        ids = {p["id"] for p in res["projects"]}
        self.assertIn("superspeed_flashmode", ids)
        self.assertIn("orion_hypercanes", ids)

    def test_lint_catches_roblox_apis_and_invalid_services(self) -> None:
        bad_code = """
        --!strict
        -- Comment mentioning game:GetService("Players") should be ignored!
        local note = "String mentioning Instance.new('Part') should be ignored!"
        local Players = game:GetService("Players")
        local p = workspace:FindFirstChild("Hero")
        local ui = Instance.new("ScreenGui")
        local nms = require("@orion/v1")
        local badSvc = nms:GetService("UserInputService")
        orion.player.setSpeed(50, 20, 20, 5)
        task.wait(1)
        """
        res = lint_luau_source(bad_code, "src/main.luau")
        self.assertFalse(res["passed"])
        codes = {e["code"] for e in res["errors"]}
        self.assertIn("ROBLOX_GAME_GLOBAL", codes)
        self.assertIn("ROBLOX_WORKSPACE", codes)
        self.assertIn("ROBLOX_INSTANCE_METHOD", codes)
        self.assertIn("ROBLOX_INSTANCE_NEW", codes)
        self.assertIn("ROBLOX_PLAYER_HUMANOID", codes)
        self.assertIn("INVALID_ORION_SERVICE", codes)
        self.assertIn("DEPRECATED_ORION_DOT_API", codes)
        warn_codes = {w["code"] for w in res["warnings"]}
        self.assertIn("UNBOUND_TASK_GLOBAL", warn_codes)
        # Ensure comments & strings did NOT trigger on lines 3-4
        self.assertTrue(all(e["line"] >= 5 for e in res["errors"]))

    def test_lint_all_existing_sdk_projects_clean(self) -> None:
        projects_dir = ROOT / "sdk" / "projects"
        for proj in sorted(projects_dir.iterdir()):
            if proj.is_dir():
                res = lint_project_luau(proj)
                self.assertTrue(res["passed"], f"{proj.name} failed lint: {res['errors']}")

    def test_write_edit_diagnostics_and_build_block(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / "TestMod"
            srv = OrionMcpServer(repo_root=ROOT, project_dir=proj)
            srv._dispatch_tool("orion_create_mod", {"name": "TestMod", "out_dir": td})
            w_res = srv._dispatch_tool("orion_write_file", {
                "path": "src/main.luau",
                "content": "--!strict\nlocal nms = require(\"@orion/v1\")\nlocal p = game:GetService(\"Players\")\nreturn {}\n",
            })
            self.assertIn("luau_diagnostics", w_res)
            self.assertFalse(w_res["luau_diagnostics"]["passed"])

            b_res = srv._dispatch_tool("orion_build_mod", {})
            self.assertFalse(b_res["passed"])
            self.assertEqual(b_res.get("blocked_by"), "luau_lint")

            e_res = srv._dispatch_tool("orion_edit_file", {
                "path": "src/main.luau",
                "target": "local p = game:GetService(\"Players\")",
                "replacement": "local Player = nms:GetService(\"Player\")",
            })
            self.assertTrue(e_res["ok"])
            self.assertIn("snippet", e_res)
            self.assertNotIn("luau_diagnostics", e_res)

    def test_prompts_list_and_get(self) -> None:
        plist = self.server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "prompts/list", "params": {}})
        names = {p["name"] for p in plist["result"]["prompts"]}
        self.assertIn("create-orion-mod", names)
        self.assertIn("port-from-roblox", names)
        pget = self.server.handle_request({
            "jsonrpc": "2.0",
            "id": 3,
            "method": "prompts/get",
            "params": {"name": "create-orion-mod", "arguments": {"goal": "Super jump"}},
        })
        self.assertIn("NOT Roblox Studio", pget["result"]["messages"][0]["content"]["text"])

    def test_config_tool_danger_delete_logs_and_launch_status(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            proj = Path(td) / "CfgMod"
            srv = OrionMcpServer(repo_root=ROOT, project_dir=proj, notify_ui=False)
            srv._dispatch_tool("orion_create_mod", {"name": "CfgMod", "out_dir": td})

            cfg = srv._dispatch_tool("orion_config_tool", {
                "action": "patch",
                "config": "orion_mod.json",
                "updates": {"version": "2.1.0", "max_frame_budget_ms": 0.8},
            })
            self.assertTrue(cfg["ok"])
            self.assertEqual(cfg["data"]["version"], "2.1.0")

            # Deleting a directory without confirm_danger=True must raise PermissionError
            (proj / "temp_dir").mkdir()
            with self.assertRaises(PermissionError):
                srv._dispatch_tool("orion_manage_files", {"action": "delete", "path": "temp_dir"})
            del_res = srv._dispatch_tool("orion_manage_files", {"action": "delete", "path": "temp_dir", "confirm_danger": True})
            self.assertTrue(del_res["ok"])
            self.assertTrue(del_res["danger"])

            status = srv._dispatch_tool("orion_launch_game", {"mode": "status"})
            self.assertIn("manual_action_required", status)
            self.assertIn("CANNOT click 'Play'", status["manual_action_required"])

            logs = srv._dispatch_tool("orion_logs", {"source": "selftest"})
            self.assertIn("orion_selftest", logs)


if __name__ == "__main__":
    unittest.main()
