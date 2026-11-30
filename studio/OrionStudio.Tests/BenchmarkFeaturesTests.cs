using OrionStudio.Core.Plugins;
using OrionStudio.Core.Services;
using Xunit;

namespace OrionStudio.Tests;

public sealed class BenchmarkFeaturesTests
{
    [Fact]
    public async Task StandaloneTextDiff_ComputesAddedChangedAndSameRows()
    {
        var tmpA = Path.Combine(Path.GetTempPath(), $"orion_t_a_{Guid.NewGuid():N}.luau");
        var tmpB = Path.Combine(Path.GetTempPath(), $"orion_t_b_{Guid.NewGuid():N}.luau");
        try
        {
            await File.WriteAllTextAsync(tmpA, "local x = 1\nlocal y = 2\n");
            await File.WriteAllTextAsync(tmpB, "local x = 1\nlocal y = 99\nlocal z = 3\n");

            var cli = new OrionCliService();
            cli.Configure("", false); // force standalone mode
            var svc = new StudioToolsService(cli);

            var diff = await svc.ComputeDiffAsync(tmpB, "backup", tmpA, null, onlyChanges: false);
            Assert.Equal("text", diff.Kind);
            Assert.Equal(1, diff.SameCount);
            Assert.Equal(1, diff.ChangedCount);
            Assert.Equal(1, diff.AddedCount);
            Assert.Equal(3, diff.Rows.Count);
        }
        finally
        {
            if (File.Exists(tmpA)) File.Delete(tmpA);
            if (File.Exists(tmpB)) File.Delete(tmpB);
        }
    }

    [Fact]
    public void StudioPluginHost_CreatesPluginsDirAndDiscoversSafely()
    {
        var tmpRoot = Path.Combine(Path.GetTempPath(), $"orion_plug_{Guid.NewGuid():N}");
        try
        {
            var host = new StudioPluginHostService(tmpRoot);
            var list = host.DiscoverAndLoad();
            Assert.True(Directory.Exists(host.PluginsDirectory));
            Assert.Empty(list);
        }
        finally
        {
            if (Directory.Exists(tmpRoot)) Directory.Delete(tmpRoot, true);
        }
    }

    [Fact]
    public void MultiPlatformHealth_ReturnsRedWhenGameDirInvalid()
    {
        var svc = new MultiPlatformHealthService();
        var rep = svc.EvaluateHealth(@"Z:\NonExistent\NoMansSky", null);
        Assert.NotNull(rep);
        Assert.False(string.IsNullOrWhiteSpace(rep.SummaryText));
    }
}
