namespace OrionStudio.Core.Services;

public sealed record BridgeCompatibilityInfo(
    string BridgeName,
    string TestedVersion,
    string ExecutionMode,
    string BackupPolicy,
    string SupportBoundary);

public sealed record BridgeCommandLogEntry(
    DateTime TimestampUtc,
    string BridgeName,
    string Command,
    string TargetPath,
    bool BackupCreated,
    int ExitCode);

/// <summary>
/// Tracks external community bridge compatibility (AMUMSS, NMS.py, NMSDK),
/// logs executed bridge commands, and performs byte-exact .orion_orig backup &amp; restore (L2).
/// </summary>
public sealed class BridgeHealthService
{
    private readonly List<BridgeCommandLogEntry> _commandLog = new();

    public IReadOnlyList<BridgeCommandLogEntry> CommandLog => _commandLog;

    public static IReadOnlyList<BridgeCompatibilityInfo> GetTestedCompatibilityTable() =>
    [
        new("AMUMSS", "5.5+", "Out-of-process CLI (GAMEDATA\\MODS)", ".orion_orig backup before patch", "Report Orion bridge issues to Orion"),
        new("NMS.py / pyMHF", "0.x / latest", "Out-of-process Python bridge", ".orion_orig backup before hook/script", "Report Orion bridge issues to Orion"),
        new("NMSDK", "Blender 3.6–4.x", "Out-of-process Blender export", ".orion_orig backup on scene overwrite", "Report Orion bridge issues to Orion")
    ];

    public string BackupOriginalFile(string targetFilePath)
    {
        if (!File.Exists(targetFilePath))
            throw new FileNotFoundException("Target file for bridge backup not found", targetFilePath);

        var backupPath = targetFilePath + ".orion_orig";
        if (!File.Exists(backupPath))
            File.Copy(targetFilePath, backupPath, overwrite: false);
        return backupPath;
    }

    public bool RestoreOriginalFile(string targetFilePath)
    {
        var backupPath = targetFilePath + ".orion_orig";
        if (!File.Exists(backupPath))
            return false;

        File.Copy(backupPath, targetFilePath, overwrite: true);
        File.Delete(backupPath);
        return true;
    }

    public void RecordBridgeCommand(string bridgeName, string command, string targetPath, bool backupCreated, int exitCode)
    {
        _commandLog.Add(new BridgeCommandLogEntry(
            DateTime.UtcNow,
            bridgeName,
            command,
            targetPath,
            backupCreated,
            exitCode));
    }
}
