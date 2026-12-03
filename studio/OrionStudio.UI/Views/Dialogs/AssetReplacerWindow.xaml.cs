using System.Diagnostics;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media.Imaging;
using Microsoft.Win32;
using NAudio.Vorbis;
using NAudio.Wave;
using OrionStudio.Core.Models;
using OrionStudio.Core.Services;
using OrionStudio.Core.ViewModels;

namespace OrionStudio.UI.Views.Dialogs;

public partial class AssetReplacerWindow : Window
{
    private readonly NmsAssetReplacerService _replacer;
    private readonly PakBrowserService _pakBrowser;
    private readonly AudioConversionService _audio;
    private readonly WorkspaceViewModel _workspace;
    private IReadOnlyList<PakFileEntry> _allEntries = [];

    private WaveOutEvent? _waveOut;
    private WaveStream? _audioStream;
    private WemAudioSpec? _targetAudioSpec;
    private WemAudioSpec? _sourceAudioSpec;
    private string _lastProbedTargetVPath = string.Empty;
    private CancellationTokenSource? _probeCts;

    public AssetReplacerWindow(
        NmsAssetReplacerService replacer,
        PakBrowserService pakBrowser,
        AudioConversionService audio,
        WorkspaceViewModel workspace,
        string? initialTargetVPath = null)
    {
        InitializeComponent();
        _replacer = replacer;
        _pakBrowser = pakBrowser;
        _audio = audio;
        _workspace = workspace;

        var proj = _workspace.ActiveProject;
        ProjectBadgeText.Text = proj is not null ? $"Active Mod: {proj.Name}" : "No Mod Project Open";

        if (!string.IsNullOrWhiteSpace(initialTargetVPath))
            TargetVPathBox.Text = NmsAssetReplacerService.NormalizeVPath(initialTargetVPath);

        Loaded += async (_, _) =>
        {
            RefreshActiveReplacements();
            await LoadPakEntriesAsync(forceRefresh: false);
        };
        Closing += (_, _) => StopAudioPreview();
    }

    private async Task LoadPakEntriesAsync(bool forceRefresh)
    {
        StatusText.Text = "Loading PCBANKS asset index...";
        if (forceRefresh || _pakBrowser.IsIndexStale())
        {
            await _pakBrowser.RefreshIndexAsync((sev, msg) => _workspace.AppendLog(sev, msg));
        }
        _allEntries = await _pakBrowser.LoadIndexAsync();
        ApplyFilter();
        StatusText.Text = _allEntries.Count > 0
            ? $"Loaded {_allEntries.Count:N0} NMS assets from PCBANKS."
            : "PCBANKS index is empty. Click 'Refresh Index' (or type a virtual path directly).";
    }

    private void ApplyFilter()
    {
        if (PakResultsList is null) return;
        var q = PakSearchBox.Text.Trim();
        var results = _allEntries.Where(e =>
        {
            var vp = e.ArchivePath;
            if (FilterAudioRadio.IsChecked == true &&
                !(vp.EndsWith(".wem", StringComparison.OrdinalIgnoreCase) || vp.EndsWith(".bnk", StringComparison.OrdinalIgnoreCase)))
                return false;
            if (FilterTexRadio.IsChecked == true && !vp.EndsWith(".dds", StringComparison.OrdinalIgnoreCase))
                return false;
            if (Filter3dRadio.IsChecked == true && !vp.EndsWith(".scene.mbin", StringComparison.OrdinalIgnoreCase))
                return false;
            if (FilterDataRadio.IsChecked == true &&
                !(vp.EndsWith(".mbin", StringComparison.OrdinalIgnoreCase) && !vp.EndsWith(".scene.mbin", StringComparison.OrdinalIgnoreCase)))
                return false;

            return string.IsNullOrEmpty(q) ||
                   vp.Contains(q, StringComparison.OrdinalIgnoreCase) ||
                   e.Name.Contains(q, StringComparison.OrdinalIgnoreCase);
        }).Take(250).ToList();

        PakResultsList.ItemsSource = results;
    }

    private void RefreshActiveReplacements()
    {
        var root = _workspace.ActiveProject?.RootDirectory ?? string.Empty;
        ActiveReplacementsList.ItemsSource = _replacer.LoadReplacements(root);
    }

    private void UpdatePlanAndPreview()
    {
        if (PlanPreviewText is null) return;
        UpdateSourceFilePreview(SourceFileBox.Text);
        PlanPreviewText.Text = NmsAssetReplacerService.DescribePlan(
            TargetVPathBox.Text,
            SourceFileBox.Text,
            _targetAudioSpec,
            _sourceAudioSpec);
        _ = UpdateTargetAudioProfileAsync(TargetVPathBox.Text);
    }

    private async Task UpdateTargetAudioProfileAsync(string rawTargetVPath)
    {
        if (TargetAudioProfilePanel is null || TargetAudioProfileText is null) return;

        var vpath = NmsAssetReplacerService.NormalizeVPath(rawTargetVPath);
        if (string.Equals(vpath, _lastProbedTargetVPath, StringComparison.OrdinalIgnoreCase))
            return;
        _lastProbedTargetVPath = vpath;

        _probeCts?.Cancel();
        _probeCts = new CancellationTokenSource();
        var ct = _probeCts.Token;

        _targetAudioSpec = null;

        if (vpath.EndsWith(".bnk", StringComparison.OrdinalIgnoreCase))
        {
            TargetAudioProfileText.Text = "⚠ Wwise SoundBank (.BNK) container — cannot be replaced by a .WAV/.MP3/.WEM. Select a .WEM file inside AUDIO/ instead.";
            TargetAudioProfilePanel.Visibility = Visibility.Visible;
            PlanPreviewText.Text = NmsAssetReplacerService.DescribePlan(vpath, SourceFileBox.Text, null, _sourceAudioSpec);
            return;
        }

        if (!vpath.EndsWith(".wem", StringComparison.OrdinalIgnoreCase))
        {
            TargetAudioProfilePanel.Visibility = Visibility.Collapsed;
            return;
        }

        TargetAudioProfileText.Text = "Inspecting original NMS .WEM profile (Mono/Stereo, Sample Rate, Wwise format)...";
        TargetAudioProfilePanel.Visibility = Visibility.Visible;

        var spec = await _replacer.ProbeTargetWemAsync(vpath, ct);
        if (ct.IsCancellationRequested) return;

        _targetAudioSpec = spec;
        if (spec is { IsValidRiff: true })
        {
            var loopText = spec.HasLoopPoints ? " • Looping (smpl)" : string.Empty;
            TargetAudioProfileText.Text =
                $"Original NMS WEM: {spec.ChannelLabel} • {spec.SampleRate:N0} Hz • {spec.FormatName} • {spec.DurationFormatted}{loopText} (auto-match active)";
        }
        else
        {
            TargetAudioProfileText.Text =
                "Original NMS WEM profile unavailable (configure NMS Game Directory in Settings to auto-detect Mono/Stereo & Sample Rate).";
        }

        PlanPreviewText.Text = NmsAssetReplacerService.DescribePlan(vpath, SourceFileBox.Text, _targetAudioSpec, _sourceAudioSpec);
    }

    private static WemAudioSpec? InspectSourceAudioSpec(string path)
    {
        var ext = Path.GetExtension(path).ToLowerInvariant();
        if (ext is ".wem" or ".wav")
        {
            var spec = AudioConversionService.InspectWemOrWavHeader(path);
            return spec.IsValidRiff ? spec : null;
        }

        try
        {
            using WaveStream reader = ext == ".ogg"
                ? new VorbisWaveReader(path)
                : new AudioFileReader(path);
            var wf = reader.WaveFormat;
            return new WemAudioSpec(
                true,
                wf.Channels,
                wf.SampleRate,
                1,
                (ushort)wf.BitsPerSample,
                0,
                (uint)wf.AverageBytesPerSecond,
                0,
                reader.TotalTime.TotalSeconds,
                false,
                0,
                0,
                ext.TrimStart('.').ToUpperInvariant());
        }
        catch
        {
            return null;
        }
    }

    private void UpdateSourceFilePreview(string path)
    {
        StopAudioPreview();
        _sourceAudioSpec = null;
        SourcePreviewPanel.Visibility = Visibility.Collapsed;
        SourceImagePreview.Visibility = Visibility.Collapsed;
        SourceImagePreview.Source = null;
        PlaySourceAudioButton.Visibility = Visibility.Collapsed;

        if (string.IsNullOrWhiteSpace(path) || !File.Exists(path))
            return;

        var ext = Path.GetExtension(path).ToLowerInvariant();
        var sizeKb = Math.Max(1, new FileInfo(path).Length / 1024);

        if (ext is ".png" or ".jpg" or ".jpeg" or ".bmp")
        {
            try
            {
                var bmp = new BitmapImage();
                bmp.BeginInit();
                bmp.CacheOption = BitmapCacheOption.OnLoad;
                bmp.UriSource = new Uri(path, UriKind.Absolute);
                bmp.EndInit();
                SourceImagePreview.Source = bmp;
                SourceImagePreview.Visibility = Visibility.Visible;
                SourcePreviewTitle.Text = Path.GetFileName(path);
                SourcePreviewMeta.Text = $"Image • {bmp.PixelWidth}×{bmp.PixelHeight} px • {sizeKb:N0} KB";
                SourcePreviewPanel.Visibility = Visibility.Visible;
            }
            catch { }
        }
        else if (ext is ".mp3" or ".wav" or ".ogg" or ".flac" or ".wem")
        {
            _sourceAudioSpec = InspectSourceAudioSpec(path);
            SourcePreviewTitle.Text = Path.GetFileName(path);
            SourcePreviewMeta.Text = _sourceAudioSpec is { IsValidRiff: true }
                ? $"{_sourceAudioSpec.FormatName} • {_sourceAudioSpec.ChannelLabel} • {_sourceAudioSpec.SampleRate:N0} Hz • {_sourceAudioSpec.DurationFormatted} • {sizeKb:N0} KB"
                : $"Audio ({ext.TrimStart('.').ToUpperInvariant()}) • {sizeKb:N0} KB";
            PlaySourceAudioButton.Visibility = Visibility.Visible;
            SourcePreviewPanel.Visibility = Visibility.Visible;
        }
        else
        {
            SourcePreviewTitle.Text = Path.GetFileName(path);
            SourcePreviewMeta.Text = $"{ext.TrimStart('.').ToUpperInvariant()} file • {sizeKb:N0} KB";
            SourcePreviewPanel.Visibility = Visibility.Visible;
        }
    }

    private async void OnPlaySourceAudioClick(object sender, RoutedEventArgs e)
    {
        if (_waveOut is not null)
        {
            StopAudioPreview();
            return;
        }

        var path = SourceFileBox.Text.Trim();
        if (!File.Exists(path)) return;

        try
        {
            var playPath = path;
            if (Path.GetExtension(path).Equals(".wem", StringComparison.OrdinalIgnoreCase))
            {
                PlaySourceAudioButton.Content = "Decoding...";
                PlaySourceAudioButton.IsEnabled = false;
                var decoded = await _audio.DecodeWemToWavAsync(path);
                PlaySourceAudioButton.IsEnabled = true;
                if (string.IsNullOrEmpty(decoded) || !File.Exists(decoded))
                {
                    PlaySourceAudioButton.Content = "▶ Play Audio";
                    StatusText.Text = "Could not decode .WEM for preview (vgmstream not found).";
                    return;
                }
                playPath = decoded;
            }

            _audioStream = Path.GetExtension(playPath).Equals(".ogg", StringComparison.OrdinalIgnoreCase)
                ? new VorbisWaveReader(playPath)
                : new AudioFileReader(playPath);
            _waveOut = new WaveOutEvent();
            _waveOut.Init(_audioStream);
            _waveOut.PlaybackStopped += (_, _) => Dispatcher.Invoke(StopAudioPreview);
            _waveOut.Play();
            PlaySourceAudioButton.Content = "⏹ Stop";
        }
        catch (Exception ex)
        {
            StopAudioPreview();
            StatusText.Text = $"Audio preview error: {ex.Message}";
        }
    }

    private void StopAudioPreview()
    {
        if (_waveOut is not null)
        {
            try { _waveOut.Stop(); _waveOut.Dispose(); } catch { }
            _waveOut = null;
        }
        if (_audioStream is not null)
        {
            try { _audioStream.Dispose(); } catch { }
            _audioStream = null;
        }
        if (PlaySourceAudioButton is not null)
            PlaySourceAudioButton.Content = "▶ Play Audio";
    }

    private void OnFilterChanged(object sender, RoutedEventArgs e) => ApplyFilter();
    private void OnSearchChanged(object sender, TextChangedEventArgs e) => ApplyFilter();
    private void OnInputsChanged(object sender, TextChangedEventArgs e) => UpdatePlanAndPreview();

    private void OnPakSelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (PakResultsList.SelectedItem is PakFileEntry entry)
            TargetVPathBox.Text = entry.ArchivePath;
    }

    private async void OnRefreshPakClick(object sender, RoutedEventArgs e)
    {
        await LoadPakEntriesAsync(forceRefresh: true);
    }

    private void OnPreviewOriginalClick(object sender, RoutedEventArgs e)
    {
        var vpath = NmsAssetReplacerService.NormalizeVPath(TargetVPathBox.Text);
        if (string.IsNullOrWhiteSpace(vpath))
        {
            StatusText.Text = "Select or enter an NMS virtual path first.";
            return;
        }
        _workspace.OpenPakEntryByVPath(vpath);
    }

    private void OnBrowseSourceClick(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFileDialog
        {
            Title = "Select Replacement File (Audio, Image/DDS, 3D Model, or MBIN/EXML)",
            Filter = "All Supported|*.mp3;*.wav;*.ogg;*.flac;*.wem;*.png;*.jpg;*.jpeg;*.tga;*.dds;*.glb;*.fbx;*.obj;*.stl;*.mbin;*.exml;*.mxml|Audio|*.mp3;*.wav;*.ogg;*.flac;*.wem|Images & DDS|*.png;*.jpg;*.jpeg;*.tga;*.dds|3D Models|*.glb;*.fbx;*.obj;*.stl|All Files|*.*"
        };
        if (dlg.ShowDialog(this) == true)
            SourceFileBox.Text = dlg.FileName;
    }

    private void OnSourceDragOver(object sender, DragEventArgs e)
    {
        e.Effects = e.Data.GetDataPresent(DataFormats.FileDrop) ? DragDropEffects.Copy : DragDropEffects.None;
        e.Handled = true;
    }

    private void OnSourceDrop(object sender, DragEventArgs e)
    {
        if (e.Data.GetData(DataFormats.FileDrop) is string[] files && files.Length > 0)
            SourceFileBox.Text = files[0];
    }

    private async void OnReplaceClick(object sender, RoutedEventArgs e)
    {
        await ExecuteReplaceAsync(deployAfter: false);
    }

    private async void OnReplaceAndDeployClick(object sender, RoutedEventArgs e)
    {
        await ExecuteReplaceAsync(deployAfter: true);
    }

    private async Task ExecuteReplaceAsync(bool deployAfter)
    {
        var root = _workspace.ActiveProject?.RootDirectory ?? string.Empty;
        if (string.IsNullOrWhiteSpace(root))
        {
            MessageBox.Show(this, "Open or create a mod project first.", "NMS Asset Replacer", MessageBoxButton.OK, MessageBoxImage.Information);
            return;
        }

        int texSize = 1024;
        if (TextureSizeBox.SelectedItem is ComboBoxItem cbi && int.TryParse(cbi.Content?.ToString(), out var parsed))
            texSize = parsed;

        ReplaceButton.IsEnabled = false;
        ReplaceAndDeployButton.IsEnabled = false;
        StatusText.Text = "Converting and applying replacement...";
        try
        {
            var res = await _replacer.ReplaceAssetAsync(
                root,
                TargetVPathBox.Text,
                SourceFileBox.Text,
                texSize,
                (sev, msg) => _workspace.AppendLog(sev, msg),
                targetAudioSpec: _targetAudioSpec);

            StatusText.Text = res.Message;
            if (res.Success)
            {
                RefreshActiveReplacements();
                _workspace.RefreshProjectTree();
                if (deployAfter)
                {
                    StatusText.Text = "Replaced! Deploying & launching No Man's Sky...";
                    _workspace.SmartTestInGameCommand.Execute(null);
                }
            }
            else
            {
                MessageBox.Show(this, res.Message, "Replacement Failed", MessageBoxButton.OK, MessageBoxImage.Warning);
            }
        }
        finally
        {
            ReplaceButton.IsEnabled = true;
            ReplaceAndDeployButton.IsEnabled = true;
        }
    }

    private void OnRevertClick(object sender, RoutedEventArgs e)
    {
        var root = _workspace.ActiveProject?.RootDirectory ?? string.Empty;
        if (sender is Button btn && btn.Tag is string vpath && _replacer.RevertReplacement(root, vpath))
        {
            RefreshActiveReplacements();
            _workspace.RefreshProjectTree();
            StatusText.Text = $"Reverted replacement: {vpath}";
        }
    }

    private void OnOpenProjectFolderClick(object sender, RoutedEventArgs e)
    {
        var root = _workspace.ActiveProject?.RootDirectory ?? string.Empty;
        if (!string.IsNullOrWhiteSpace(root) && Directory.Exists(root))
            Process.Start(new ProcessStartInfo("explorer.exe", $"\"{root}\"") { UseShellExecute = true });
    }

    private void OnCloseClick(object sender, RoutedEventArgs e) => Close();
}
