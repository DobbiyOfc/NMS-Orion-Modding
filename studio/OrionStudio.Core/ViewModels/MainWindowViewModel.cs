using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using OrionStudio.Core.Models;
using OrionStudio.Core.Services;

namespace OrionStudio.Core.ViewModels;

public sealed partial class MainWindowViewModel : ObservableObject
{
    private readonly ReflectAutopilotService _reflect;
    private readonly OrionCliService _cli;
    private readonly MultiPlatformHealthService _health = new();

    public BackstageViewModel Backstage { get; }
    public WorkspaceViewModel Workspace { get; }

    [ObservableProperty] private bool _isBackstageVisible = true;
    [ObservableProperty] private string _windowTitle = "NMS Orion Studio";
    [ObservableProperty] private ReflectStatusInfo _reflectStatus = new();
    [ObservableProperty] private string _statusToast = string.Empty;
    [ObservableProperty] private bool _isToastVisible;
    [ObservableProperty] private string _healthBadgeColor = "#4ADE80";
    [ObservableProperty] private string _healthSummaryText = "NMS: Checking...";
    [ObservableProperty] private string _healthTooltip = "Click to locate No Man's Sky directory";
    [ObservableProperty] private string _detectedPlatform = "Steam";

    public MainWindowViewModel(
        BackstageViewModel backstage,
        WorkspaceViewModel workspace,
        ReflectAutopilotService reflect,
        OrionCliService cli)
    {
        Backstage = backstage;
        Workspace = workspace;
        _reflect = reflect;
        _cli = cli;

        ReflectStatus = _reflect.CheckStatus();
        RefreshHealth();
        Backstage.ProjectOpened += OnProjectOpened;
        Backstage.ContinueToEditorRequested += (_, _) => IsBackstageVisible = false;
        Backstage.OpenAssetBrowserRequested += (_, _) =>
        {
            IsBackstageVisible = false;
            Workspace.IsAssetBrowserVisible = true;
        };
        Backstage.OpenConverterRequested += (_, _) =>
        {
            IsBackstageVisible = false;
            Workspace.OpenConverterTab();
        };
        Workspace.ReturnHomeRequested += (_, _) =>
        {
            Backstage.SelectedPage = BackstagePage.Welcome;
            IsBackstageVisible = true;
        };
    }

    private void OnProjectOpened(object? sender, OrionProject project)
    {
        WindowTitle = $"{project.Name} — NMS Orion Studio";
        Backstage.LoadMcpConfig(project.RootDirectory);
        Workspace.LoadProject(project);
        IsBackstageVisible = false;
    }

    [RelayCommand]
    private void ShowBackstage(string? page)
    {
        if (Enum.TryParse<BackstagePage>(page, true, out var parsed))
            Backstage.SelectedPage = parsed;
        IsBackstageVisible = true;
    }

    [RelayCommand]
    private void ContinueToEditor() => IsBackstageVisible = false;

    public void RefreshHealth()
    {
        var rep = _health.EvaluateHealth(Backstage.NmsGameDir, _cli.SdkRoot);
        DetectedPlatform = rep.Platform;
        HealthSummaryText = rep.SummaryText;
        HealthTooltip = rep.TooltipDetails;
        HealthBadgeColor = rep.Level switch
        {
            HealthLevel.Green => "#22C55E",
            HealthLevel.Yellow => "#FBBF24",
            _ => "#EF4444"
        };
    }

    [RelayCommand]
    private void LaunchNmsDirect()
    {
        RefreshHealth();
        if (_health.LaunchNms(Backstage.NmsGameDir, DetectedPlatform))
            ShowToast($"Launching No Man's Sky ({DetectedPlatform})...");
        else
            ShowToast("Could not launch NMS.exe — check Settings.");
    }

    [RelayCommand]
    private void OpenModConflicts()
    {
        IsBackstageVisible = false;
        Workspace.OpenDiagnosticsWorkbench(0);
    }

    [RelayCommand]
    private void OpenOodChecker()
    {
        IsBackstageVisible = false;
        Workspace.OpenDiagnosticsWorkbench(1);
    }

    [RelayCommand]
    private void OpenBuildDryRun()
    {
        IsBackstageVisible = false;
        Workspace.OpenDiagnosticsWorkbench(2);
    }

    [RelayCommand]
    private void OpenRttiExplorer()
    {
        IsBackstageVisible = false;
        Workspace.OpenRttiExplorer();
    }

    [RelayCommand]
    private void OpenGameResearch()
    {
        IsBackstageVisible = false;
        Workspace.OpenGameResearch();
    }

    [RelayCommand]
    private void OpenQueryRunner()
    {
        IsBackstageVisible = false;
        Workspace.OpenQueryRunner();
    }

    [RelayCommand]
    private async Task SyncReflectAsync()
    {
        try
        {
            Workspace.AppendLog(LogSeverity.Important, "Running OrionAutoSync v2.0 (orion sync)...");
            var res = await _reflect.RunAutoSyncAsync(false, Workspace.AppendLog);
            ReflectStatus = _reflect.CheckStatus();
            ShowToast(res.ExitCode == 0 ? "OrionReflect: VERIFIED" : "OrionReflect sync finished with warnings.");
        }
        catch (Exception ex)
        {
            Workspace.AppendLog(LogSeverity.Error, $"OrionReflect error: {ex.Message}");
            ShowToast("OrionReflect sync failed.");
        }
    }

    [RelayCommand]
    private async Task CheckActiveProjectAsync()
    {
        if (Workspace.ActiveProject is null)
        {
            ShowToast("Open a project first to run Check.");
            return;
        }
        IsBackstageVisible = false;
        Workspace.AppendLog(LogSeverity.Important, $"Checking {Workspace.ActiveProject.Name}...");
        var res = await _cli.RunOrionAsync(["check", Workspace.ActiveProject.RootDirectory], Workspace.AppendLog);
        ShowToast(res.ExitCode == 0 ? "Luau & Manifest Check: OK" : "Check completed with warnings.");
    }

    [RelayCommand]
    private async Task ExportStandaloneAsync() => await ExportModAsync("standalone");

    [RelayCommand]
    private async Task ExportManagerAsync() => await ExportModAsync("manager");

    private async Task ExportModAsync(string mode)
    {
        if (Workspace.ActiveProject is null)
        {
            ShowToast("Open a project first to export.");
            return;
        }
        IsBackstageVisible = false;
        Workspace.AppendLog(LogSeverity.Important, $"Exporting {Workspace.ActiveProject.Name} ({mode})...");
        if (_cli.IsSdkAvailable)
            await _cli.RunOrionAsync(["export", Workspace.ActiveProject.RootDirectory, "--mode", mode], Workspace.AppendLog);
        else
            await Workspace.PackOrionModCommand.ExecuteAsync(null);
        ShowToast($"Export ({mode}) finished.");
    }

    [RelayCommand]
    private void OpenApiCatalog()
    {
        IsBackstageVisible = false;
        Workspace.IsApiBrowserVisible = true;
        Workspace.IsAssetBrowserVisible = false;
    }

    public void ShowToast(string msg)
    {
        StatusToast = msg;
        IsToastVisible = true;
    }
}
