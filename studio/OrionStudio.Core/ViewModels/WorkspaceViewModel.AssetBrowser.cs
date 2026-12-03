using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using OrionStudio.Core.Models;
using OrionStudio.Core.Services;

namespace OrionStudio.Core.ViewModels;

public sealed partial class WorkspaceViewModel
{
    public void NavigatePakPrefix(string prefix, bool recordHistory = true)
    {
        var norm = (prefix ?? string.Empty).Trim().Trim('/');
        if (recordHistory && !string.Equals(SelectedPakPrefix, norm, StringComparison.OrdinalIgnoreCase))
        {
            if (_pakHistoryIndex < _pakHistory.Count - 1)
                _pakHistory.RemoveRange(_pakHistoryIndex + 1, _pakHistory.Count - _pakHistoryIndex - 1);
            _pakHistory.Add(norm);
            _pakHistoryIndex = _pakHistory.Count - 1;
        }
        SelectedPakPrefix = norm;
        PakBreadcrumbPath = string.IsNullOrEmpty(norm) ? "PCBANKS /" : $"PCBANKS / {norm.Replace("/", " / ")}";
        OnPropertyChanged(nameof(CanPakNavigateBack));
        OnPropertyChanged(nameof(CanPakNavigateForward));
        ApplyPakFilter();
    }

    [RelayCommand]
    private void PakNavigateBack()
    {
        if (_pakHistoryIndex <= 0) return;
        _pakHistoryIndex--;
        NavigatePakPrefix(_pakHistory[_pakHistoryIndex], recordHistory: false);
    }

    [RelayCommand]
    private void PakNavigateForward()
    {
        if (_pakHistoryIndex >= _pakHistory.Count - 1) return;
        _pakHistoryIndex++;
        NavigatePakPrefix(_pakHistory[_pakHistoryIndex], recordHistory: false);
    }

    [RelayCommand]
    private void PakNavigateRoot() => NavigatePakPrefix(string.Empty);

    public void OpenPakEntryByVPath(string vpath)
    {
        var norm = vpath.Replace('\\', '/').TrimStart('/').ToLowerInvariant();
        var match = _allPakEntries.FirstOrDefault(e => e.ArchivePath.Equals(norm, StringComparison.OrdinalIgnoreCase));
        if (match is not null)
        {
            AssetPreviewRequested?.Invoke(this, new AssetPreviewRequest(match, null));
            return;
        }
        var synthetic = new PakFileEntry
        {
            Name = Path.GetFileName(norm),
            ArchivePath = norm,
            FolderPath = Path.GetDirectoryName(norm)?.Replace('\\', '/') ?? "",
            Category = norm.EndsWith(".dds") ? "DDS" : (norm.EndsWith(".scene.mbin") || norm.EndsWith(".geometry.mbin.pc") ? "3D" : "MBIN"),
            Kind = Path.GetExtension(norm).TrimStart('.'),
            PakArchiveName = "PCBANKS"
        };
        AssetPreviewRequested?.Invoke(this, new AssetPreviewRequest(synthetic, null));
    }

    public async Task LoadPakIndexAsync()
    {
        if (_pakBrowser.IsIndexStale() && _cli.IsSdkAvailable)
        {
            PakFilterSummary = "Indexing PCBANKS from No Man's Sky...";
            await _pakBrowser.RefreshIndexAsync(AppendLog);
        }
        _allPakEntries = await _pakBrowser.LoadIndexAsync();
        PakFolders.Clear();
        foreach (var node in _pakBrowser.BuildFolderTreeFromEntries(_allPakEntries))
            PakFolders.Add(node);
        ApplyPakFilter();
    }

    public void ApplyPakFilter()
    {
        var q = PakSearchQuery.Trim();
        var matches = new List<PakFileEntry>();

        foreach (var entry in _allPakEntries)
        {
            if (SelectedPakPrefix == "__GLOBALS__")
            {
                if (!entry.ArchivePath.EndsWith(".GLOBAL.MBIN", StringComparison.OrdinalIgnoreCase))
                    continue;
            }
            else if (SelectedPakPrefix.StartsWith("__AUDIO_PATH__:", StringComparison.Ordinal))
            {
                if (!PakBrowserService.IsAudioBrowserEntry(entry))
                    continue;
                var targetFolder = SelectedPakPrefix["__AUDIO_PATH__:".Length..];
                if (!string.IsNullOrEmpty(targetFolder))
                {
                    var vfolder = PakBrowserService.GetAudioVirtualFolder(entry);
                    if (!vfolder.Equals(targetFolder, StringComparison.OrdinalIgnoreCase) &&
                        !vfolder.StartsWith(targetFolder + "/", StringComparison.OrdinalIgnoreCase))
                    {
                        continue;
                    }
                }
            }
            else if (SelectedPakPrefix.StartsWith("__AUDIO_CAT__:", StringComparison.Ordinal))
            {
                if (!PakBrowserService.IsAudioBrowserEntry(entry))
                    continue;
                var targetCat = SelectedPakPrefix["__AUDIO_CAT__:".Length..];
                if (!string.IsNullOrEmpty(targetCat) &&
                    !string.Equals(PakBrowserService.CategorizeAudioEntry(entry), targetCat, StringComparison.OrdinalIgnoreCase))
                {
                    continue;
                }
            }
            else if (!string.IsNullOrEmpty(SelectedPakPrefix) &&
                     !entry.ArchivePath.StartsWith(SelectedPakPrefix, StringComparison.OrdinalIgnoreCase))
            {
                continue;
            }

            if (!string.IsNullOrEmpty(q) &&
                !entry.ArchivePath.Contains(q, StringComparison.OrdinalIgnoreCase) &&
                !entry.Kind.Contains(q, StringComparison.OrdinalIgnoreCase) &&
                !entry.AudioAlias.Contains(q, StringComparison.OrdinalIgnoreCase))
                continue;

            matches.Add(entry);
        }

        FilteredPakFiles = new ObservableCollection<PakFileEntry>(matches);
        PakFilterSummary = $"Showing {matches.Count:N0} of {_allPakEntries.Count:N0} files";
    }

    [RelayCommand]
    private async Task RefreshPakIndexAsync()
    {
        AppendLog(LogSeverity.Important, "Refreshing PCBANKS index...");
        await _pakBrowser.RefreshIndexAsync(AppendLog);
        await LoadPakIndexAsync();
        AppendLog(LogSeverity.Success, $"Asset Browser indexed {_allPakEntries.Count:N0} PCBANKS entries.");
    }

    [RelayCommand]
    private async Task AddPakEntriesToProjectAsync(IReadOnlyList<PakFileEntry> entries)
        => await AddPakEntriesWithFeedbackAsync(entries);

    [RelayCommand]
    private void SelectPakFolder(PakFolderNode? node)
    {
        if (node is not null) SelectedPakPrefix = node.Prefix;
    }

    public void PreviewLocalFile(string fullPath)
    {
        if (string.IsNullOrWhiteSpace(fullPath) || !File.Exists(fullPath)) return;
        AssetPreviewRequested?.Invoke(this, new AssetPreviewRequest(null, null, fullPath));
    }

    [RelayCommand]
    private void PreviewPakFile(PakFileEntry? entry)
    {
        if (entry is null) return;
        AssetPreviewRequested?.Invoke(this, new AssetPreviewRequest(entry, null));
    }

}
