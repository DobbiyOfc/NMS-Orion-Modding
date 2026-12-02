using System;
using System.Collections.ObjectModel;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Threading;
using Microsoft.Win32;
using NAudio.Wave;
using OrionStudio.Core.Services;

namespace OrionStudio.UI.Views.Dialogs;

public sealed class AudioFileItem
{
    public required string FilePath { get; set; }
    public required string Name { get; set; }
    public required string Extension { get; set; }
    public long SizeBytes { get; set; }
    public string FormattedSize => SizeBytes < 1024 ? $"{SizeBytes} B" :
        SizeBytes < 1024 * 1024 ? $"{SizeBytes / 1024.0:F1} KB" : $"{SizeBytes / (1024.0 * 1024.0):F2} MB";
    public string Status { get; set; } = "Ready";
    public string? DecodedWavPath { get; set; }
}

public partial class AudioConverterWindow : Window
{
    private readonly AudioConversionService _conversionService = new();
    private readonly ObservableCollection<AudioFileItem> _filesQueue = [];
    private readonly DispatcherTimer _playbackTimer;

    private WaveOutEvent? _waveOut;
    private AudioFileReader? _audioReader;
    private AudioFileItem? _currentlyPlayingItem;
    private bool _isSeeking;
    private bool _isDisposed;

    public AudioConverterWindow(string? initialFilePath = null)
    {
        InitializeComponent();
        AudioFilesGrid.ItemsSource = _filesQueue;

        _playbackTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(50) };
        _playbackTimer.Tick += OnPlaybackTimerTick;

        // Atualiza status das ferramentas
        Wav2WemStatusLabel.Text = _conversionService.HasExternalWav2Wem ? "wav2wem: Orion C++ ✓" : "wav2wem: Built-in (Orion MIT) ✓";
        Wav2WemStatusLabel.Foreground = _conversionService.CanEncodeWem ? System.Windows.Media.Brushes.LightGreen : System.Windows.Media.Brushes.Salmon;

        VgmstreamStatusLabel.Text = _conversionService.CanDecodeWem ? "vgmstream: OK ✓" : "vgmstream: Missing ⚠";
        VgmstreamStatusLabel.Foreground = _conversionService.CanDecodeWem ? System.Windows.Media.Brushes.LightGreen : System.Windows.Media.Brushes.Salmon;

        FfmpegStatusLabel.Text = _conversionService.CanUseFfmpeg ? "ffmpeg: OK ✓" : "ffmpeg: Optional ⚠";
        FfmpegStatusLabel.Foreground = _conversionService.CanUseFfmpeg ? System.Windows.Media.Brushes.LightGreen : System.Windows.Media.Brushes.Khaki;

        OutputDirTextBox.Text = Environment.GetFolderPath(Environment.SpecialFolder.MyMusic);

        Closed += (_, _) =>
        {
            _isDisposed = true;
            _playbackTimer.Stop();
            StopPlayback();
        };

        if (!string.IsNullOrWhiteSpace(initialFilePath) && File.Exists(initialFilePath))
        {
            AddFile(initialFilePath);
            if (_filesQueue.Count > 0)
            {
                AudioFilesGrid.SelectedIndex = 0;
            }
        }
    }

    private void AddFile(string path)
    {
        if (!File.Exists(path)) return;
        var ext = Path.GetExtension(path).ToLowerInvariant();
        if (ext is not (".wav" or ".mp3" or ".ogg" or ".flac" or ".wem" or ".aac" or ".m4a"))
            return;

        if (_filesQueue.Any(f => string.Equals(f.FilePath, path, StringComparison.OrdinalIgnoreCase)))
            return;

        var fi = new FileInfo(path);
        _filesQueue.Add(new AudioFileItem
        {
            FilePath = path,
            Name = fi.Name,
            Extension = ext.ToUpperInvariant().TrimStart('.'),
            SizeBytes = fi.Length,
            Status = "Ready"
        });

        QueueCountLabel.Text = $"{_filesQueue.Count} files";
    }

    private void OnAddFilesClick(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFileDialog
        {
            Title = "Select Audio Files",
            Filter = "Audio Files (*.wav;*.mp3;*.ogg;*.flac;*.wem)|*.wav;*.mp3;*.ogg;*.flac;*.wem|All Files (*.*)|*.*",
            Multiselect = true
        };

        if (dlg.ShowDialog() == true)
        {
            foreach (var file in dlg.FileNames)
                AddFile(file);
        }
    }

    private void OnAddFolderClick(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFolderDialog { Title = "Select Folder Containing Audio Files" };
        if (dlg.ShowDialog() == true)
        {
            try
            {
                var files = Directory.GetFiles(dlg.FolderName, "*.*", SearchOption.AllDirectories);
                foreach (var file in files)
                    AddFile(file);
            }
            catch (Exception ex)
            {
                MessageBox.Show($"Error reading folder: {ex.Message}", "Audio Converter", MessageBoxButton.OK, MessageBoxImage.Warning);
            }
        }
    }

    private void OnClearListClick(object sender, RoutedEventArgs e)
    {
        StopPlayback();
        _filesQueue.Clear();
        QueueCountLabel.Text = "0 files";
    }

    private void OnFilesDragOver(object sender, DragEventArgs e)
    {
        if (e.Data.GetDataPresent(DataFormats.FileDrop))
            e.Effects = DragDropEffects.Copy;
        else
            e.Effects = DragDropEffects.None;
        e.Handled = true;
    }

    private void OnFilesDrop(object sender, DragEventArgs e)
    {
        if (e.Data.GetDataPresent(DataFormats.FileDrop) && e.Data.GetData(DataFormats.FileDrop) is string[] files)
        {
            foreach (var path in files)
            {
                if (File.Exists(path))
                {
                    AddFile(path);
                }
                else if (Directory.Exists(path))
                {
                    try
                    {
                        var dirFiles = Directory.GetFiles(path, "*.*", SearchOption.AllDirectories);
                        foreach (var f in dirFiles)
                            AddFile(f);
                    }
                    catch { /* ignore */ }
                }
            }
        }
    }

    private void OnAudioFileSelected(object sender, SelectionChangedEventArgs e)
    {
        if (AudioFilesGrid.SelectedItem is AudioFileItem item)
        {
            CurrentTrackTitle.Text = item.Name;
            CurrentTrackDetails.Text = $"{item.Extension} • {item.FormattedSize} • Path: {item.FilePath}";
            PrepareAudioForPlayback(item);
        }
    }

    private void PrepareAudioForPlayback(AudioFileItem item)
    {
        StopPlayback();
        _currentlyPlayingItem = item;

        var playPath = item.FilePath;
        var ext = Path.GetExtension(item.FilePath).ToLowerInvariant();

        if (ext == ".wem")
        {
            PlayerStateLabel.Text = "Decoding WEM...";
            _ = Task.Run(async () =>
            {
                var decoded = await _conversionService.DecodeWemToWavAsync(item.FilePath);
                if (_isDisposed) return;
                Dispatcher.Invoke(() =>
                {
                    if (_currentlyPlayingItem == item && !string.IsNullOrEmpty(decoded) && File.Exists(decoded))
                    {
                        item.DecodedWavPath = decoded;
                        InitAudioReader(decoded);
                        PlayerStateLabel.Text = "Ready (WEM Decoded)";
                    }
                    else
                    {
                        PlayerStateLabel.Text = "Decoded WEM error";
                    }
                });
            });
            return;
        }

        InitAudioReader(playPath);
        PlayerStateLabel.Text = "Ready";
    }

    private void InitAudioReader(string path)
    {
        try
        {
            _audioReader = new AudioFileReader(path) { Volume = (float)VolumeSlider.Value };
            _waveOut = new WaveOutEvent();
            _waveOut.Init(_audioReader);
            _waveOut.PlaybackStopped += OnPlaybackStopped;

            AudioSeekSlider.Maximum = _audioReader.TotalTime.TotalSeconds;
            AudioSeekSlider.Value = 0;
            TimeLabel.Text = $"00:00 / {_audioReader.TotalTime:mm\\:ss}";
            PlayPauseButton.Content = "▶ Play";
        }
        catch (Exception ex)
        {
            PlayerStateLabel.Text = $"Playback init error: {ex.Message}";
        }
    }

    private void OnPlaybackStopped(object? sender, StoppedEventArgs e)
    {
        if (_isDisposed) return;
        Dispatcher.BeginInvoke(() =>
        {
            if (LoopToggle.IsChecked == true && _audioReader != null && _waveOut != null)
            {
                _audioReader.Position = 0;
                _waveOut.Play();
            }
            else
            {
                PlayerStateLabel.Text = "Stopped";
                PlayPauseButton.Content = "▶ Play";
                _playbackTimer.Stop();
                if (_audioReader != null)
                {
                    _audioReader.Position = 0;
                    AudioSeekSlider.Value = 0;
                    TimeLabel.Text = $"00:00 / {_audioReader.TotalTime:mm\\:ss}";
                }
            }
        });
    }

    private void OnPlaybackTimerTick(object? sender, EventArgs e)
    {
        if (_isSeeking || _audioReader == null) return;
        AudioSeekSlider.Value = _audioReader.CurrentTime.TotalSeconds;
        TimeLabel.Text = $"{_audioReader.CurrentTime:mm\\:ss} / {_audioReader.TotalTime:mm\\:ss}";
    }

    private void OnPlayPauseClick(object sender, RoutedEventArgs e)
    {
        if (_waveOut == null)
        {
            if (AudioFilesGrid.SelectedItem is AudioFileItem item)
            {
                PrepareAudioForPlayback(item);
            }
            else return;
        }

        if (_waveOut is not null && _waveOut.PlaybackState == PlaybackState.Playing)
        {
            _waveOut.Pause();
            _playbackTimer.Stop();
            PlayPauseButton.Content = "▶ Play";
            PlayerStateLabel.Text = "Paused";
        }
        else if (_waveOut != null)
        {
            _waveOut.Play();
            _playbackTimer.Start();
            PlayPauseButton.Content = "⏸ Pause";
            PlayerStateLabel.Text = "Playing";
        }
    }

    private void StopPlayback()
    {
        _playbackTimer.Stop();
        if (_waveOut != null)
        {
            try
            {
                _waveOut.PlaybackStopped -= OnPlaybackStopped;
                _waveOut.Stop();
                _waveOut.Dispose();
            }
            catch { /* ignore */ }
            _waveOut = null;
        }
        if (_audioReader != null)
        {
            try { _audioReader.Dispose(); } catch { /* ignore */ }
            _audioReader = null;
        }
        PlayPauseButton.Content = "▶ Play";
        PlayerStateLabel.Text = "Stopped";
        AudioSeekSlider.Value = 0;
    }

    private void OnStopClick(object sender, RoutedEventArgs e) => StopPlayback();

    private void OnLoopChanged(object sender, RoutedEventArgs e) { /* loop flag is read dynamically */ }

    private void OnVolumeChanged(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        if (_audioReader != null)
            _audioReader.Volume = (float)e.NewValue;
    }

    private void OnSeekStarted(object sender, MouseButtonEventArgs e) => _isSeeking = true;

    private void OnSeekCompleted(object sender, MouseButtonEventArgs e)
    {
        if (_audioReader != null)
        {
            _audioReader.CurrentTime = TimeSpan.FromSeconds(AudioSeekSlider.Value);
        }
        _isSeeking = false;
    }



    private void OnBrowseOutputDirClick(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFolderDialog { Title = "Select Output Folder for Converted Audio" };
        if (dlg.ShowDialog() == true)
        {
            OutputDirTextBox.Text = dlg.FolderName;
        }
    }

    private void AppendLog(string message)
    {
        LogTextBox.AppendText($"[{DateTime.Now:HH:mm:ss}] {message}\n");
        LogTextBox.ScrollToEnd();
    }

    private async void OnStartConversionClick(object sender, RoutedEventArgs e)
    {
        if (_filesQueue.Count == 0)
        {
            MessageBox.Show("Adicione pelo menos um arquivo de áudio na fila antes de converter.", "Audio Converter", MessageBoxButton.OK, MessageBoxImage.Warning);
            return;
        }

        var outDir = OutputDirTextBox.Text.Trim();
        if (string.IsNullOrWhiteSpace(outDir))
        {
            MessageBox.Show("Especifique um diretório de saída válido.", "Audio Converter", MessageBoxButton.OK, MessageBoxImage.Warning);
            return;
        }

        Directory.CreateDirectory(outDir);
        bool toWem = FormatWemRadio.IsChecked == true;

        ConversionProgressBar.Value = 0;
        ConversionProgressBar.Maximum = _filesQueue.Count;
        StatusMessageText.Text = "Iniciando conversão...";
        AppendLog($"Iniciando lote de conversão ({_filesQueue.Count} arquivos) -> Formato: {(toWem ? ".WEM (Wwise)" : ".WAV")}...");

        int successCount = 0;
        int failCount = 0;

        for (int i = 0; i < _filesQueue.Count; i++)
        {
            var item = _filesQueue[i];
            item.Status = "Converting...";
            AudioFilesGrid.Items.Refresh();

            var baseName = Path.GetFileNameWithoutExtension(item.FilePath);
            var destPath = Path.Combine(outDir, toWem ? $"{baseName}.wem" : $"{baseName}.wav");

            AudioConversionResult res;
            if (toWem)
            {
                res = await _conversionService.ConvertAudioToWemAsync(item.FilePath, destPath);
            }
            else
            {
                if (Path.GetExtension(item.FilePath).Equals(".wem", StringComparison.OrdinalIgnoreCase))
                {
                    res = await _conversionService.ConvertWemToWavAsync(item.FilePath, destPath);
                }
                else
                {
                    // Usa Decode ou FFMPEG para WAV
                    res = await _conversionService.ConvertWemToWavAsync(item.FilePath, destPath);
                }
            }

            if (res.Success)
            {
                item.Status = "OK ✓";
                successCount++;
                AppendLog($"[OK] {item.Name} -> {Path.GetFileName(destPath)}");
            }
            else
            {
                item.Status = "Error ⚠";
                failCount++;
                AppendLog($"[ERRO] {item.Name}: {res.Message}");
            }

            ConversionProgressBar.Value = i + 1;
            StatusMessageText.Text = $"Convertido {i + 1} de {_filesQueue.Count} (Sucessos: {successCount}, Falhas: {failCount})";
            AudioFilesGrid.Items.Refresh();
        }

        AppendLog($"Lote concluído! Total: {successCount} sucessos, {failCount} falhas.");
        MessageBox.Show($"Conversão concluída!\n\nSucessos: {successCount}\nFalhas: {failCount}\n\nArquivos salvos em:\n{outDir}", "Audio Converter", MessageBoxButton.OK, MessageBoxImage.Information);
    }

    private void OnCloseClick(object sender, RoutedEventArgs e) => Close();
}
