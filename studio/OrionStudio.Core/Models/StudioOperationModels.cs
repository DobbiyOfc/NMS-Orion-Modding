using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;

namespace OrionStudio.Core.Models;

public sealed partial class OperationStepItem : ObservableObject
{
    public string Title { get; init; } = string.Empty;
    [ObservableProperty] private string _detail = string.Empty;
    [ObservableProperty] private string _statusIcon = "○";
    [ObservableProperty] private string _statusColorHex = "#6B7280";

    public void SetRunning(string? detail = null)
    {
        StatusIcon = "⏳";
        StatusColorHex = "#38BDF8";
        if (detail is not null) Detail = detail;
    }

    public void SetSuccess(string? detail = null)
    {
        StatusIcon = "✓";
        StatusColorHex = "#4ADE80";
        if (detail is not null) Detail = detail;
    }

    public void SetWarning(string? detail = null)
    {
        StatusIcon = "⚠";
        StatusColorHex = "#FBBF24";
        if (detail is not null) Detail = detail;
    }

    public void SetError(string? detail = null)
    {
        StatusIcon = "✕";
        StatusColorHex = "#F87171";
        if (detail is not null) Detail = detail;
    }
}

public sealed partial class StudioOperationState : ObservableObject
{
    private readonly SynchronizationContext? _uiContext = SynchronizationContext.Current;

    public string Title { get; init; } = string.Empty;
    public string Subtitle { get; init; } = string.Empty;

    [ObservableProperty] private bool _isRunning = true;
    [ObservableProperty] private string _statusLabel = "RUNNING";
    [ObservableProperty] private string _statusBadgeHex = "#2563EB";
    [ObservableProperty] private string _summary = "Working...";
    [ObservableProperty] private string _outputPath = string.Empty;
    [ObservableProperty] private bool _hasOutputPath;

    public ObservableCollection<OperationStepItem> Steps { get; } = [];
    public ObservableCollection<string> LogLines { get; } = [];

    private void RunOnUi(Action action)
    {
        if (_uiContext is not null && SynchronizationContext.Current != _uiContext)
            _uiContext.Post(_ => action(), null);
        else
            action();
    }

    public void AddLog(string line)
    {
        if (string.IsNullOrWhiteSpace(line)) return;
        var clean = line.TrimEnd();
        RunOnUi(() => LogLines.Add(clean));
    }

    public void Complete(bool success, string summary, string? outputPath = null, bool warning = false)
    {
        RunOnUi(() =>
        {
            IsRunning = false;
            Summary = summary;
            if (!string.IsNullOrWhiteSpace(outputPath))
            {
                OutputPath = outputPath;
                HasOutputPath = true;
            }
            if (success && !warning)
            {
                StatusLabel = "SUCCESS";
                StatusBadgeHex = "#16A34A";
            }
            else if (warning)
            {
                StatusLabel = "WARNING";
                StatusBadgeHex = "#D97706";
            }
            else
            {
                StatusLabel = "FAILED";
                StatusBadgeHex = "#DC2626";
            }
        });
    }
}
