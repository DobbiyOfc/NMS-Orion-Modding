namespace OrionStudio.Core.Services;

/// <summary>
/// Real-time FileSystemWatcher on GAMEDATA/MODS that debounces filesystem changes
/// and triggers a conflict rescan so Orion Studio can display a live "Conflicts (N)" badge.
/// </summary>
public sealed class ModConflictsWatcherService : IDisposable
{
    private FileSystemWatcher? _watcher;
    private Timer? _debounceTimer;
    private string _watchedDir = string.Empty;

    public event EventHandler? ModsFolderChanged;

    public void Watch(string? gameDir)
    {
        Stop();
        if (string.IsNullOrWhiteSpace(gameDir)) return;
        var modsDir = Path.Combine(gameDir.Trim(), "GAMEDATA", "MODS");
        if (!Directory.Exists(modsDir)) return;

        _watchedDir = modsDir;
        try
        {
            _watcher = new FileSystemWatcher(modsDir)
            {
                IncludeSubdirectories = true,
                NotifyFilter = NotifyFilters.FileName | NotifyFilters.DirectoryName | NotifyFilters.LastWrite,
                EnableRaisingEvents = true
            };
            _watcher.Created += OnChange;
            _watcher.Deleted += OnChange;
            _watcher.Renamed += OnChange;
            _watcher.Changed += OnChange;
        }
        catch
        {
            Stop();
        }
    }

    private void OnChange(object sender, FileSystemEventArgs e)
    {
        _debounceTimer?.Dispose();
        _debounceTimer = new Timer(_ => ModsFolderChanged?.Invoke(this, EventArgs.Empty), null, 450, Timeout.Infinite);
    }

    public void Stop()
    {
        _debounceTimer?.Dispose();
        _debounceTimer = null;
        if (_watcher is not null)
        {
            _watcher.EnableRaisingEvents = false;
            _watcher.Dispose();
            _watcher = null;
        }
        _watchedDir = string.Empty;
    }

    public void Dispose() => Stop();
}
