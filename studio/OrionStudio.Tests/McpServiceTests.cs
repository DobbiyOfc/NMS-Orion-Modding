using OrionStudio.Core.Services;
using Xunit;

namespace OrionStudio.Tests;

public class McpServiceTests
{
    [Fact]
    public void GenerateClientJson_ProducesValidClientSchemas()
    {
        var cli = new OrionCliService();
        var mcp = new McpService(cli);
        var cfg = new McpProjectConfig
        {
            ServerName = "orion-studio",
            TargetProjectDir = Path.Combine(cli.RepoRoot, "sdk", "projects", "ActiveProbeMod"),
            NmsGameDir = @"C:\Games\No Man's Sky",
            ReadOnly = true,
            AllowLiveIpc = false
        };

        var claudeJson = mcp.GenerateClientJson("claude", cfg);
        Assert.Contains("\"mcpServers\"", claudeJson);
        Assert.Contains("--read-only", claudeJson);

        var vscodeJson = mcp.GenerateClientJson("vscode", cfg);
        Assert.Contains("\"servers\"", vscodeJson);
        Assert.Contains("\"type\": \"stdio\"", vscodeJson);

        var traeJson = mcp.GenerateClientJson("trae", cfg);
        Assert.Contains("\"mcpServers\"", traeJson);
        Assert.Contains("orion_trae_mcp.cmd", traeJson);
    }

    [Fact]
    public async Task TestHandshakeAsync_SucceedsAgainstSdkServer()
    {
        var cli = new OrionCliService();
        var mcp = new McpService(cli);
        var tempProj = Directory.CreateTempSubdirectory("orion_mcp_test_");
        try
        {
            var cfg = new McpProjectConfig
            {
                ServerName = "orion-studio",
                TargetProjectDir = tempProj.FullName,
                NmsGameDir = @"C:\Games\No Man's Sky",
                ReadOnly = false,
                AllowLiveIpc = false,
                EnabledTools = mcp.CreateDefaultTools().Select(t => t.Id).ToList()
            };

            var res = await mcp.TestHandshakeAsync(cfg);
            Assert.True(res.Success, res.RawOutput);
            Assert.Equal(31, res.ToolCount);
        }
        finally
        {
            tempProj.Delete(true);
        }
    }
}
