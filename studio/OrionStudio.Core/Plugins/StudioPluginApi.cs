using System.Reflection;

namespace OrionStudio.Core.Plugins;

/// <summary>
/// Public extensibility contract for external Orion Studio plugins placed in ./Plugins/*.dll.
/// Plugins can contribute custom viewers, differs, research providers, or toolbar actions.
/// </summary>
public interface IOrionStudioPlugin
{
    string Id { get; }
    string Name { get; }
    string Version { get; }
    string Author { get; }
    string Description { get; }
    IReadOnlyList<string> Capabilities { get; }
    void Initialize(IOrionStudioPluginContext context);
}

public interface IOrionStudioPluginContext
{
    string StudioDirectory { get; }
    string PluginsDirectory { get; }
    void Log(string message);
}

public sealed record LoadedStudioPluginInfo(
    string Id,
    string Name,
    string Version,
    string Author,
    string Description,
    string AssemblyPath,
    IReadOnlyList<string> Capabilities,
    bool IsLoaded,
    string StatusMessage);

public sealed class StudioPluginHostService
{
    private readonly List<LoadedStudioPluginInfo> _loaded = [];
    public IReadOnlyList<LoadedStudioPluginInfo> LoadedPlugins => _loaded;
    public string PluginsDirectory { get; }

    public StudioPluginHostService(string? baseDirectory = null)
    {
        var root = string.IsNullOrWhiteSpace(baseDirectory) ? AppContext.BaseDirectory : baseDirectory;
        PluginsDirectory = Path.Combine(root, "Plugins");
    }

    public IReadOnlyList<LoadedStudioPluginInfo> DiscoverAndLoad(Action<string>? log = null)
    {
        _loaded.Clear();
        Directory.CreateDirectory(PluginsDirectory);

        var ctx = new PluginContext(Path.GetDirectoryName(PluginsDirectory) ?? AppContext.BaseDirectory, PluginsDirectory, log);

        foreach (var dllPath in Directory.EnumerateFiles(PluginsDirectory, "*.dll", SearchOption.TopDirectoryOnly))
        {
            try
            {
                var asm = Assembly.LoadFrom(dllPath);
                var pluginTypes = asm.GetTypes()
                    .Where(t => !t.IsAbstract && !t.IsInterface && typeof(IOrionStudioPlugin).IsAssignableFrom(t))
                    .ToList();

                foreach (var pt in pluginTypes)
                {
                    if (Activator.CreateInstance(pt) is IOrionStudioPlugin inst)
                    {
                        inst.Initialize(ctx);
                        _loaded.Add(new LoadedStudioPluginInfo(
                            inst.Id,
                            inst.Name,
                            inst.Version,
                            inst.Author,
                            inst.Description,
                            dllPath,
                            inst.Capabilities,
                            true,
                            "Loaded"));
                        log?.Invoke($"[PluginHost] Loaded plugin: {inst.Name} v{inst.Version} ({Path.GetFileName(dllPath)})");
                    }
                }
            }
            catch (Exception ex)
            {
                _loaded.Add(new LoadedStudioPluginInfo(
                    Path.GetFileNameWithoutExtension(dllPath),
                    Path.GetFileName(dllPath),
                    "—",
                    "Unknown",
                    "Failed to load external plugin assembly.",
                    dllPath,
                    [],
                    false,
                    $"Load error: {ex.Message}"));
            }
        }

        return _loaded;
    }

    private sealed class PluginContext(string studioDir, string pluginsDir, Action<string>? log) : IOrionStudioPluginContext
    {
        public string StudioDirectory { get; } = studioDir;
        public string PluginsDirectory { get; } = pluginsDir;
        public void Log(string message) => log?.Invoke(message);
    }
}
