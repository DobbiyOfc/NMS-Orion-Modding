using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Xml;
using ICSharpCode.AvalonEdit.Highlighting;
using ICSharpCode.AvalonEdit.Highlighting.Xshd;
using Microsoft.Extensions.DependencyInjection;
using OrionStudio.Core.Services;
using OrionStudio.Core.ViewModels;
using OrionStudio.UI.Views;

namespace OrionStudio.UI;

public partial class App : Application
{
    public IServiceProvider Services { get; }

    public App()
    {
        var sc = new ServiceCollection();
        sc.AddSingleton<StudioSettingsService>();
        sc.AddSingleton<OrionCliService>();
        sc.AddSingleton<ProjectService>();
        sc.AddSingleton<PakBrowserService>();
        sc.AddSingleton<LuauAnalysisService>();
        sc.AddSingleton<HudCodeParserService>();
        sc.AddSingleton<ModelConverterService>();
        sc.AddSingleton<RuntimeIpcService>();
        sc.AddSingleton<ReflectAutopilotService>();
        sc.AddSingleton<SaveGuardService>();
        sc.AddSingleton<PluginManagerService>();
        sc.AddSingleton<McpService>();
        sc.AddSingleton<AssetInspectorService>();
        sc.AddSingleton<AudioConversionService>();
        sc.AddSingleton<NmsAssetReplacerService>();

        sc.AddSingleton<BackstageViewModel>();
        sc.AddSingleton<WorkspaceViewModel>();
        sc.AddSingleton<MainWindowViewModel>();
        sc.AddSingleton<MainWindow>();
        Services = sc.BuildServiceProvider();
    }

    protected override async void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);
        EventManager.RegisterClassHandler(
            typeof(UIElement),
            UIElement.PreviewMouseWheelEvent,
            new MouseWheelEventHandler(OnGlobalPreviewMouseWheel),
            handledEventsToo: false);
        DispatcherUnhandledException += (_, args) =>
        {
            MessageBox.Show($"Orion Studio error:\n{args.Exception.Message}", "Orion Studio", MessageBoxButton.OK, MessageBoxImage.Error);
            args.Handled = true;
        };
        RegisterSyntax("Luau", "Syntax/Luau.xshd", [".luau", ".lua"]);
        RegisterSyntax("Python", "Syntax/Python.xshd", [".py"]);
        RegisterSyntax("CSharpDark", "Syntax/CSharpDark.xshd", [".cs"]);
        RegisterSyntax("JsonDelta", "Syntax/JsonDelta.xshd", [".json"]);
        RegisterSyntax("Glsl", "Syntax/Glsl.xshd", [".glsl"]);

        var settings = Services.GetRequiredService<StudioSettingsService>();
        var cli = Services.GetRequiredService<OrionCliService>();
        if (!string.IsNullOrWhiteSpace(settings.Current.OrionSdkRoot))
            cli.Configure(settings.Current.OrionSdkRoot, settings.Current.UseSdkIntegration);
        else
            cli.UseSdkIntegration = settings.Current.UseSdkIntegration;

        if (e.Args.Any(a => a.Equals("--mod-guard", StringComparison.OrdinalIgnoreCase)))
        {
            var crashArg = e.Args.FirstOrDefault(a => a.StartsWith("--crash-code=", StringComparison.OrdinalIgnoreCase));
            var reason = crashArg is not null
                ? $"NMS.exe crashed ({crashArg["--crash-code=".Length..]})"
                : (e.Args.Any(a => a.Equals("--from-game", StringComparison.OrdinalIgnoreCase))
                    ? "Opened via F8 in No Man's Sky"
                    : "Standalone Mod Guard");
            var mg = new Views.Dialogs.ModGuardWindow(settings.Current.NmsGameDir, cli.RepoRoot, reason);
            mg.Show();
            return;
        }

        var win = Services.GetRequiredService<MainWindow>();
        var vm = Services.GetRequiredService<MainWindowViewModel>();

        var idx = Array.IndexOf(e.Args, "--capture-screens");
        if (idx >= 0 && idx + 1 < e.Args.Length)
        {
            await UiVerificationRunner.RunAsync(win, vm, e.Args[idx + 1]);
            return;
        }

        win.Show();
    }

    protected override void OnExit(ExitEventArgs e)
    {
        OrionForgeViewModel.ClearSessionCache();
        base.OnExit(e);
    }

    private static void RegisterSyntax(string name, string resourceRelPath, string[] extensions)
    {
        var uri = new Uri($"pack://application:,,,/OrionStudio;component/{resourceRelPath}");
        var streamInfo = GetResourceStream(uri);
        if (streamInfo is null) return;
        using var reader = XmlReader.Create(streamInfo.Stream);
        var def = HighlightingLoader.Load(reader, HighlightingManager.Instance);
        HighlightingManager.Instance.RegisterHighlighting(name, extensions, def);
    }

    private static void OnGlobalPreviewMouseWheel(object sender, MouseWheelEventArgs e)
    {
        if ((Keyboard.Modifiers & ModifierKeys.Shift) != ModifierKeys.Shift || e.Delta == 0)
            return;

        var current = e.OriginalSource as DependencyObject;
        while (current is not null)
        {
            if (current is ScrollViewer sv && sv.ScrollableWidth > 0)
            {
                var step = -e.Delta / 120.0 * 48.0;
                var target = Math.Clamp(sv.HorizontalOffset + step, 0, sv.ScrollableWidth);
                sv.ScrollToHorizontalOffset(target);
                e.Handled = true;
                return;
            }

            current = current is Visual || current is System.Windows.Media.Media3D.Visual3D
                ? VisualTreeHelper.GetParent(current)
                : LogicalTreeHelper.GetParent(current);
        }
    }
}
