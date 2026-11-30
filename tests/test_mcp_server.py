import unittest
from pathlib import Path

from sdk.mcp.orion_mcp_server import OrionMcpServer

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

    def test_api_docs_guide_and_resource(self) -> None:
        guide = self.server._dispatch_tool("orion_api_docs", {"module": "guide"})
        self.assertIn("THIS IS NOT ROBLOX STUDIO", guide["guide"])
        self.assertIn("orion.player.setSpeed", guide["guide"])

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


if __name__ == "__main__":
    unittest.main()
