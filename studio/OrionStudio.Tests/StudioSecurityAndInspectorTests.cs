using System.IO.Compression;
using System.Text;
using OrionStudio.Core.Services;
using Xunit;

namespace OrionStudio.Tests;

public sealed class StudioSecurityAndInspectorTests
{
    private static string FindRepoRoot()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir is not null)
        {
            if (File.Exists(Path.Combine(dir.FullName, "VERSION")) &&
                Directory.Exists(Path.Combine(dir.FullName, "api")))
                return dir.FullName;
            dir = dir.Parent;
        }
        throw new DirectoryNotFoundException("Could not locate repo root with api/api-schema.json");
    }

    [Fact]
    public void ModApprovalStore_BindsApprovalsToPackageSha256_AndEmitsSandboxWarnings()
    {
        var tmp = Directory.CreateTempSubdirectory("orion_modguard_");
        try
        {
            var approvalsPath = Path.Combine(tmp.FullName, "mod_approvals.json");
            var pkgPath = Path.Combine(tmp.FullName, "sample.orionmod");
            using (var zip = ZipFile.Open(pkgPath, ZipArchiveMode.Create))
            {
                var mf = zip.CreateEntry("manifest.json");
                using (var w = new StreamWriter(mf.Open(), Encoding.UTF8))
                    w.Write("{\"id\":\"sample_mod\",\"api_version\":\"1.0\",\"profile\":\"hybrid\",\"permissions\":[\"unsafe.memory\"]}");
                var bc = zip.CreateEntry("bytecode/main.luauc");
                using (var bw = new BinaryWriter(bc.Open()))
                    bw.Write(new byte[] { 1, 2, 3, 4 });
                var ast = zip.CreateEntry("assets/HUD.EXML");
                using (var aw = new StreamWriter(ast.Open(), Encoding.UTF8))
                    aw.Write("<Data />");
            }

            var store = new ModApprovalStore();
            var before = store.InspectPackage(pkgPath, approvalsPath);
            Assert.Equal("sample_mod", before.ModId);
            Assert.Equal("Hybrid (Data + OrionCore)", before.Category);
            Assert.False(before.IsApprovedForCurrentHash);
            Assert.Contains("unsafe.memory", before.SandboxWarningBanner);

            store.SaveApproval("sample_mod", before.PackageSha256, "1.0", new[] { "unsafe.memory" }, approvalsPath);
            var after = store.InspectPackage(pkgPath, approvalsPath);
            Assert.True(after.IsApprovedForCurrentHash);

            // Tamper package -> SHA-256 changes -> approval invalidated
            File.AppendAllText(pkgPath, "\x00");
            var tampered = store.InspectPackage(pkgPath, approvalsPath);
            Assert.False(tampered.IsApprovedForCurrentHash);

            Assert.Contains("Full native NMS.exe process access with no VM isolation",
                ModApprovalStore.BuildSandboxWarning(new[] { "native.extension" }),
                StringComparison.OrdinalIgnoreCase);
        }
        finally
        {
            tmp.Delete(true);
        }
    }

    [Fact]
    public void CapabilityInspector_DiagnosesStableExperimentalAndUnsafeTiers()
    {
        var schemaPath = Path.Combine(FindRepoRoot(), "api", "api-schema.json");
        var inspector = new CapabilityInspectorService();

        var unprivileged = inspector.Inspect(schemaPath, Array.Empty<string>(), "1.2.0", allowExperimental: true);
        var prober = unprivileged.Single(d => d.Name == "prober" && d.Kind == "Namespace");
        var runtimeNs = unprivileged.Single(d => d.Name == "runtime" && d.Kind == "Namespace");
        Assert.False(prober.IsAvailable);
        Assert.Contains("unsafe.hooks", prober.Reason);
        Assert.True(runtimeNs.IsAvailable);
        Assert.Equal("stable", runtimeNs.Tier);

        var privileged = inspector.Inspect(schemaPath, new[] { "unsafe.hooks" }, "1.2.0", allowExperimental: false);
        Assert.True(privileged.Single(d => d.Name == "prober").IsAvailable);
        Assert.False(privileged.Single(d => d.Name == "shaders").IsAvailable);

        var badVer = inspector.Inspect(schemaPath, new[] { "unsafe.hooks" }, "2.0.0", allowExperimental: true);
        Assert.All(badVer, d => Assert.False(d.IsAvailable));
    }

    [Fact]
    public void BridgeHealthService_BackupsAndRestoresByteExact()
    {
        var tmp = Directory.CreateTempSubdirectory("orion_bridge_");
        try
        {
            var target = Path.Combine(tmp.FullName, "GCPLAYERGLOBALS.GLOBAL.EXML");
            var originalBytes = Encoding.UTF8.GetBytes("<Data template=\"GcPlayerGlobals\"><Property name=\"RunSpeed\" value=\"10\" /></Data>\n");
            File.WriteAllBytes(target, originalBytes);

            var svc = new BridgeHealthService();
            Assert.Equal(3, BridgeHealthService.GetTestedCompatibilityTable().Count);

            var backup = svc.BackupOriginalFile(target);
            Assert.True(File.Exists(backup));

            File.WriteAllText(target, "<Data>MODIFIED</Data>");
            svc.RecordBridgeCommand("AMUMSS", "BuildMod", target, backupCreated: true, exitCode: 0);
            Assert.Single(svc.CommandLog);

            Assert.True(svc.RestoreOriginalFile(target));
            Assert.False(File.Exists(backup));
            Assert.Equal(originalBytes, File.ReadAllBytes(target));
        }
        finally
        {
            tmp.Delete(true);
        }
    }
}
