using System.Collections.ObjectModel;
using System.Windows;
using System.Windows.Controls;
using OrionStudio.Core.Services;

namespace OrionStudio.UI.Views.Dialogs;

public partial class ModGuardWindow : Window
{
    private readonly ModGuardService _guard = new();
    private readonly ModApprovalStore _approvalStore = new();
    private readonly CapabilityInspectorService _capInspector = new();
    private readonly string _nmsGameDir;
    private readonly string? _orionRepoRoot;
    private readonly ObservableCollection<UniversalModEntry> _mods = [];
    private readonly ObservableCollection<ModAuditIssue> _issues = [];

    public ModGuardWindow(string nmsGameDir, string? orionRepoRoot, string? triggerReason = null)
    {
        InitializeComponent();
        _nmsGameDir = nmsGameDir;
        _orionRepoRoot = orionRepoRoot;
        ModsListBox.ItemsSource = _mods;
        IssuesListBox.ItemsSource = _issues;

        Loaded += (_, _) =>
        {
            RunAudit(triggerReason);
        };
    }

    private void RunAudit(string? triggerReason = null)
    {
        var report = _guard.RunFullAudit(_nmsGameDir, _orionRepoRoot);
        _mods.Clear();
        foreach (var m in report.Mods) _mods.Add(m);
        _issues.Clear();
        foreach (var i in report.Issues) _issues.Add(i);

        LogsTextBox.Text = report.LogLines.Count > 0
            ? string.Join(Environment.NewLine, report.LogLines)
            : "No recent runtime or crash logs found.";

        var enabledCount = report.Mods.Count(m => m.IsEnabled);
        var errCount = report.Issues.Count(i => i.Severity == "ERROR");
        var warnCount = report.Issues.Count(i => i.Severity == "WARN");
        var prefix = string.IsNullOrWhiteSpace(triggerReason) ? "" : $"{triggerReason} • ";
        SummaryText.Text = $"{prefix}{enabledCount}/{report.Mods.Count} mods enabled • {errCount} error(s) • {warnCount} warning(s)";
    }

    private void OnModToggleClick(object sender, RoutedEventArgs e)
    {
        if (sender is CheckBox cb && cb.DataContext is UniversalModEntry entry)
        {
            var next = !entry.IsEnabled;
            var (ok, msg) = _guard.SetModEnabled(entry, next, _nmsGameDir);
            cb.IsChecked = entry.IsEnabled;
            FooterStatus.Text = ok ? $"✓ {msg}" : $"✕ {msg}";
        }
    }

    private void OnDisableAllClick(object sender, RoutedEventArgs e)
    {
        int count = 0;
        foreach (var m in _mods.Where(x => x.IsEnabled).ToList())
        {
            var (ok, _) = _guard.SetModEnabled(m, false, _nmsGameDir);
            if (ok) count++;
        }
        FooterStatus.Text = $"✓ Disabled {count} mod(s) (Safe Boot ready).";
        RunAudit("Safe Boot applied");
    }

    private void OnEnableAllClick(object sender, RoutedEventArgs e)
    {
        int count = 0;
        foreach (var m in _mods.Where(x => !x.IsEnabled).ToList())
        {
            var (ok, _) = _guard.SetModEnabled(m, true, _nmsGameDir);
            if (ok) count++;
        }
        FooterStatus.Text = $"✓ Re-enabled {count} mod(s).";
        RunAudit();
    }

    private void OnRefreshClick(object sender, RoutedEventArgs e) => RunAudit();

    private void OnModSelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (ModsListBox.SelectedItem is not UniversalModEntry entry) return;
        if (!entry.FullPath.EndsWith(".orionmod", StringComparison.OrdinalIgnoreCase) &&
            !entry.FullPath.EndsWith(".orionmod.disabled", StringComparison.OrdinalIgnoreCase))
        {
            FooterStatus.Text = $"[{entry.Backend}] {entry.Name} — {entry.LocationHint}";
            return;
        }
        try
        {
            var info = _approvalStore.InspectPackage(entry.FullPath);
            var sigText = info.IsSigned ? $"Signed ({info.PublisherPubKey[..Math.Min(12, info.PublisherPubKey.Length)]}...)" : "Unsigned";
            var appText = info.IsApprovedForCurrentHash ? "Approved" : "Approval Required";
            FooterStatus.Text = $"{info.Category} • {sigText} • {appText} • {info.SandboxWarningBanner}";
        }
        catch (Exception ex)
        {
            FooterStatus.Text = $"⚠ Could not inspect package: {ex.Message}";
        }
    }

    private void OnApproveSelectedPackageClick(object sender, RoutedEventArgs e)
    {
        if (ModsListBox.SelectedItem is not UniversalModEntry entry ||
            (!entry.FullPath.EndsWith(".orionmod", StringComparison.OrdinalIgnoreCase) &&
             !entry.FullPath.EndsWith(".orionmod.disabled", StringComparison.OrdinalIgnoreCase)))
        {
            FooterStatus.Text = "Select a .orionmod package in the list first.";
            return;
        }

        try
        {
            var info = _approvalStore.InspectPackage(entry.FullPath);
            var perms = info.RequestedPermissions.Count > 0 ? string.Join(", ", info.RequestedPermissions) : "(none)";
            var sigLabel = info.IsSigned ? $"SIGNED ({info.PublisherPubKey[..Math.Min(16, info.PublisherPubKey.Length)]}...)" : "UNSIGNED";
            var prompt =
                $"Mod: {info.ModId} ({info.Category})\n" +
                $"API: v{info.ApiVersion} | Signature: {sigLabel}\n" +
                $"SHA-256: {info.PackageSha256}\n" +
                $"Requested Capabilities: {perms}\n\n" +
                $"{info.SandboxWarningBanner}\n\n" +
                "Approve these capabilities for this exact SHA-256 hash?";

            if (MessageBox.Show(this, prompt, "Mod Guard — Capability Approval", MessageBoxButton.YesNo, MessageBoxImage.Warning) == MessageBoxResult.Yes)
            {
                _approvalStore.SaveApproval(info.ModId, info.PackageSha256, info.ApiVersion, info.RequestedPermissions);
                FooterStatus.Text = $"✓ Approved {info.ModId} for SHA-256 {info.PackageSha256[..12]}...";
            }
        }
        catch (Exception ex)
        {
            FooterStatus.Text = $"✕ Approval failed: {ex.Message}";
        }
    }

    private void OnInspectApiAndBridgesClick(object sender, RoutedEventArgs e)
    {
        _issues.Clear();
        foreach (var b in BridgeHealthService.GetTestedCompatibilityTable())
        {
            _issues.Add(new ModAuditIssue("INFO", "BRIDGE", $"{b.BridgeName} ({b.TestedVersion})",
                $"{b.ExecutionMode} • {b.BackupPolicy} • {b.SupportBoundary}", "#38BDF8"));
        }

        var schemaPath = string.IsNullOrEmpty(_orionRepoRoot)
            ? string.Empty
            : System.IO.Path.Combine(_orionRepoRoot, "api", "api-schema.json");
        if (!string.IsNullOrEmpty(schemaPath) && System.IO.File.Exists(schemaPath))
        {
            var diags = _capInspector.Inspect(schemaPath, Array.Empty<string>(), "1.0", allowExperimental: true);
            foreach (var d in diags.Where(x => !x.IsAvailable || x.Tier == "unsafe"))
            {
                _issues.Add(new ModAuditIssue("WARN", "API", $"{d.Kind}: {d.Name} [{d.Tier}]", d.Reason, "#FBBF24"));
            }
        }
        FooterStatus.Text = "✓ Loaded bridge compatibility table and @orion/v1 capability diagnostics.";
    }

    private void OnCopyAllClick(object sender, RoutedEventArgs e)
    {
        var sb = new System.Text.StringBuilder();
        sb.AppendLine("=== ORION MOD GUARD AUDIT ===");
        sb.AppendLine(SummaryText.Text);
        sb.AppendLine("\n--- ISSUES ---");
        foreach (var i in _issues) sb.AppendLine(i.Formatted);
        sb.AppendLine("\n--- MODS ---");
        foreach (var m in _mods) sb.AppendLine($"[{(m.IsEnabled ? "ON " : "OFF")}] [{m.Backend}] {m.Name} ({m.ConflictBadge})");
        sb.AppendLine("\n--- LOGS ---");
        sb.AppendLine(LogsTextBox.Text);
        FooterStatus.Text = OrionStudio.UI.Services.SafeClipboard.TrySetText(sb.ToString())
            ? "✓ Copied full audit report, mod list, and logs to clipboard."
            : "⚠ Clipboard busy — please try again.";
    }

    private void OnCloseClick(object sender, RoutedEventArgs e) => Close();
}
