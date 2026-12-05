using System.IO;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Threading;
using Microsoft.Win32;
using OrionStudio.Core.Models;
using OrionStudio.Core.Services;
using OrionStudio.Core.ViewModels;
using OrionStudio.UI.Views.Dialogs;

namespace OrionStudio.UI.Views;

public partial class MainWindow : Window
{
    private readonly MainWindowViewModel _vm;
    private readonly AssetInspectorService _inspector;
    private readonly OrionCliService _cli;
    private readonly DispatcherTimer _mcpActivityTimer;
    private long _mcpActivityOffset;

    public MainWindow(MainWindowViewModel vm, AssetInspectorService inspector, OrionCliService cli)
    {
        InitializeComponent();
        _vm = vm;
        _inspector = inspector;
        _cli = cli;
        DataContext = vm;
        WorkspaceViewControl.Visibility = vm.IsBackstageVisible ? Visibility.Collapsed : Visibility.Visible;

        vm.PropertyChanged += (_, e) =>
        {
            if (e.PropertyName == nameof(MainWindowViewModel.IsBackstageVisible))
            {
                WorkspaceViewControl.Visibility = vm.IsBackstageVisible ? Visibility.Collapsed : Visibility.Visible;
            }
        };

        vm.Backstage.NewProjectDialogRequested += OnNewProjectDialogRequested;
        vm.Workspace.AssetPreviewRequested += OnAssetPreviewRequested;
        vm.Workspace.OperationFeedbackRequested += (_, opState) =>
        {
            var dlg = new ActionStatusDialog(opState) { Owner = this };
            dlg.Show();
        };
        vm.Workspace.ModGuardRequested += (_, reason) =>
        {
            Dispatcher.Invoke(() => OpenModGuardWindow(reason));
        };
        vm.Workspace.ModManifestEditorRequested += (_, _) =>
        {
            Dispatcher.Invoke(OpenModManifestEditorWindow);
        };

        Loaded += (_, _) =>
        {
            var settings = Application.Current is App app
                ? app.Services.GetService(typeof(StudioSettingsService)) as StudioSettingsService
                : null;
            if (settings is not null)
            {
                OrionStudio.UI.Services.FastPreviewService.SetCacheRoot(settings.Current.GetEffectivePreviewCacheDir());
                settings.SettingsChanged += (_, _) =>
                    OrionStudio.UI.Services.FastPreviewService.SetCacheRoot(settings.Current.GetEffectivePreviewCacheDir());

                var isCaptureMode = Environment.GetCommandLineArgs().Any(a => a.Equals("--capture-screens", StringComparison.OrdinalIgnoreCase));
                if (!isCaptureMode && !settings.Current.OnboardingCompleted)
                    ShowSetupWizard(settings);
            }
        };

        var actPath = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
            "OrionStudio",
            "mcp_activity.jsonl");
        if (File.Exists(actPath))
            _mcpActivityOffset = new FileInfo(actPath).Length;

        _mcpActivityTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(750) };
        _mcpActivityTimer.Tick += (_, _) => PollMcpActivity(actPath);
        _mcpActivityTimer.Start();
        Closed += (_, _) => _mcpActivityTimer.Stop();
    }

    private void PollMcpActivity(string actPath)
    {
        if (!_vm.Backstage.McpNotifyUi || !File.Exists(actPath)) return;
        try
        {
            var len = new FileInfo(actPath).Length;
            if (len < _mcpActivityOffset) _mcpActivityOffset = 0;
            if (len == _mcpActivityOffset) return;

            using var fs = new FileStream(actPath, FileMode.Open, FileAccess.Read, FileShare.ReadWrite);
            fs.Seek(_mcpActivityOffset, SeekOrigin.Begin);
            using var sr = new StreamReader(fs);
            string? line;
            while ((line = sr.ReadLine()) is not null)
            {
                if (string.IsNullOrWhiteSpace(line)) continue;
                try
                {
                    using var doc = JsonDocument.Parse(line);
                    var root = doc.RootElement;
                    var summary = root.TryGetProperty("summary", out var s) ? s.GetString() : "MCP action";
                    var ok = !root.TryGetProperty("ok", out var o) || o.GetBoolean();
                    var danger = root.TryGetProperty("danger", out var d) && d.GetBoolean();
                    var prefix = danger ? "[DANGER] AI" : (ok ? "AI" : "AI (Error)");
                    _vm.ShowToast($"{prefix}: {summary}");
                    _vm.Workspace.AppendLog(
                        ok ? (danger ? LogSeverity.Warning : LogSeverity.Debug) : LogSeverity.Error,
                        $"[MCP {prefix}] {summary}");
                }
                catch
                {
                    // Ignore malformed line
                }
            }
            _mcpActivityOffset = fs.Position;
        }
        catch
        {
            // Ignore transient file lock
        }
    }

    private void ShowSetupWizard(StudioSettingsService? settings = null)
    {
        settings ??= Application.Current is App app
            ? app.Services.GetService(typeof(StudioSettingsService)) as StudioSettingsService
            : null;
        if (settings is null) return;
        SetupWizardOverlay.Initialize(_vm, settings, _cli);
        SetupWizardOverlay.Visibility = Visibility.Visible;
        SetupWizardOverlay.PlayEntranceAnimation();
    }

    private void OnOpenSetupWizardClick(object sender, RoutedEventArgs e) => ShowSetupWizard();

    private sealed record PaletteCommandItem(string Title, string Category, Action Execute);
    private List<PaletteCommandItem> _paletteCommands = [];

    private void OnWindowPreviewKeyDown(object sender, System.Windows.Input.KeyEventArgs e)
    {
        if (e.Key == System.Windows.Input.Key.F8)
        {
            OpenModGuardWindow("Opened via F8");
            e.Handled = true;
        }
        else if (e.Key == System.Windows.Input.Key.F5)
        {
            _vm.Workspace.SmartTestInGameCommand.Execute(null);
            e.Handled = true;
        }
        else if (e.Key == System.Windows.Input.Key.F6 && _vm.Workspace.IsOrionBackend)
        {
            _vm.Workspace.PackOrionModCommand.Execute(null);
            e.Handled = true;
        }
        else if (e.Key == System.Windows.Input.Key.K && (System.Windows.Input.Keyboard.Modifiers & System.Windows.Input.ModifierKeys.Control) != 0)
        {
            OpenCommandPalette();
            e.Handled = true;
        }
        else if (e.Key == System.Windows.Input.Key.Escape && CommandPaletteOverlay.Visibility == Visibility.Visible)
        {
            CommandPaletteOverlay.Visibility = Visibility.Collapsed;
            e.Handled = true;
        }
    }

    private void OnToolsHubClick(object sender, RoutedEventArgs e)
    {
        ToolsHubPopup.DataContext = DataContext;
        ToolsHubPopup.IsOpen = !ToolsHubPopup.IsOpen;
    }

    private void OnCloseToolsHubClick(object sender, RoutedEventArgs e) => ToolsHubPopup.IsOpen = false;
    private void OnOpenAnyAssetFromHubClick(object sender, RoutedEventArgs e) { ToolsHubPopup.IsOpen = false; OnOpenAnyAssetMenuClick(sender, e); }
    private void OnOpenAudioFromHubClick(object sender, RoutedEventArgs e) { ToolsHubPopup.IsOpen = false; OnOpenAudioConverterClick(sender, e); }
    private void OnOpenAssetReplacerFromHubClick(object sender, RoutedEventArgs e) { ToolsHubPopup.IsOpen = false; OpenAssetReplacerWindow(); }
    private void OnOpenSaveFromHubClick(object sender, RoutedEventArgs e) { ToolsHubPopup.IsOpen = false; OnOpenSaveEditorClick(sender, e); }
    private void OnMergeModsFromHubClick(object sender, RoutedEventArgs e) { ToolsHubPopup.IsOpen = false; OnMergeModsMenuClick(sender, e); }

    private void OnOpenCommandPaletteClick(object sender, RoutedEventArgs e) => OpenCommandPalette();

    private void OpenCommandPalette()
    {
        _paletteCommands = BuildPaletteCommands();
        CommandPaletteOverlay.Visibility = Visibility.Visible;
        CommandPaletteInput.Text = string.Empty;
        CommandPaletteList.ItemsSource = _paletteCommands;
        if (CommandPaletteList.Items.Count > 0) CommandPaletteList.SelectedIndex = 0;
        CommandPaletteInput.Focus();
    }

    private List<PaletteCommandItem> BuildPaletteCommands() =>
    [
        new("⚡ Test in Game / Deploy & Hot Reload (F5)", "Workflow", () => _vm.Workspace.SmartTestInGameCommand.Execute(null)),
        new("✓ Validate Project (3-Layer Check)", "Workflow", () => _vm.Workspace.ValidateProjectCommand.Execute(null)),
        new("🧪 Run Full Test Suite", "Workflow", () => _vm.Workspace.RunAdvancedTestsCommand.Execute(null)),
        new("📦 Pack .orionmod (F6)", "Build", () => _vm.Workspace.PackOrionModCommand.Execute(null)),
        new("💾 Save All Open Documents (Ctrl+S)", "Project", () => _vm.Workspace.SaveAllCommand.Execute(null)),
        new("⚙ Edit Mod Manifest (orion_mod.json)", "Project", OpenModManifestEditorWindow),
        new("📁 Toggle Project Explorer", "View", () => _vm.Workspace.ToggleProjectExplorerCommand.Execute(null)),
        new("📦 Asset Browser (PCBANKS)", "Assets & 3D", () => _vm.Backstage.RequestAssetBrowserCommand.Execute(null)),
        new("🧊 3D Importer / Converter", "Assets & 3D", () => _vm.Backstage.RequestConverterCommand.Execute(null)),
        new("🎬 Animation Editor (3D Rig & Keyframes)", "Assets & 3D", () => _vm.Workspace.OpenAnimationEditorCommand.Execute(null)),
        new("👁 Open 3D / DDS / NMS Previewer...", "Assets & 3D", () => OnOpenAnyAssetMenuClick(this, new RoutedEventArgs())),
        new("🎵 Audio Player & WEM Converter", "Assets & 3D", () => OnOpenAudioConverterClick(this, new RoutedEventArgs())),
        new("🔄 NMS Asset Replacer (Audio / Texture / Decal / 3D)", "Assets & 3D", () => OpenAssetReplacerWindow()),
        new("🔎 Game Data Browser (Localization / Catalog)", "Data", () => _vm.OpenGameResearchCommand.Execute(null)),
        new("🧬 Schema & Type Inspector (RTTI)", "Data", () => _vm.OpenRttiExplorerCommand.Execute(null)),
        new("⚡ Data Query Console", "Data", () => _vm.OpenQueryRunnerCommand.Execute(null)),
        new("💾 Save Editor (.hg & Orion Mods)", "Data", () => OnOpenSaveEditorClick(this, new RoutedEventArgs())),
        new("📘 API Catalog (@orion/v1)", "Data", () => _vm.OpenApiCatalogCommand.Execute(null)),
        new("🛡 Mod Guard — Conflict & Crash Auditor (F8)", "Runtime", () => OpenModGuardWindow()),
        new("⚔ Mod Conflicts Monitor (GAMEDATA/MODS)", "Runtime", () => _vm.OpenModConflictsCommand.Execute(null)),
        new("🔀 Merge Mods (MBIN Conflict)", "Runtime", () => OnMergeModsMenuClick(this, new RoutedEventArgs())),
        new("🩺 Schema Compatibility Check", "Runtime", () => _vm.OpenOodCheckerCommand.Execute(null)),
        new("🔄 Sync OrionReflect", "Runtime", () => _vm.SyncReflectCommand.Execute(null)),
        new("🧩 Extensions & Plugins", "Settings", () => _vm.ShowBackstageCommand.Execute("Plugins")),
        new("🤖 MCP Server & AI Setup", "Settings", () => _vm.ShowBackstageCommand.Execute("Mcp")),
        new("⚙ Studio Settings", "Settings", () => _vm.ShowBackstageCommand.Execute("Settings")),
        new("✨ First-Time Setup Wizard", "Settings", () => ShowSetupWizard()),
        new("🏠 Home / Welcome", "Navigation", () => _vm.ShowBackstageCommand.Execute("Welcome")),
    ];

    private void OnCommandPaletteBackdropClick(object sender, System.Windows.Input.MouseButtonEventArgs e)
    {
        if (e.OriginalSource == CommandPaletteOverlay)
            CommandPaletteOverlay.Visibility = Visibility.Collapsed;
    }

    private void OnCommandPaletteTextChanged(object sender, TextChangedEventArgs e)
    {
        var q = CommandPaletteInput.Text.Trim();
        var filtered = string.IsNullOrEmpty(q)
            ? _paletteCommands
            : _paletteCommands.Where(c => c.Title.Contains(q, StringComparison.OrdinalIgnoreCase)
                                       || c.Category.Contains(q, StringComparison.OrdinalIgnoreCase)).ToList();
        CommandPaletteList.ItemsSource = filtered;
        if (CommandPaletteList.Items.Count > 0) CommandPaletteList.SelectedIndex = 0;
    }

    private void OnCommandPaletteKeyDown(object sender, System.Windows.Input.KeyEventArgs e)
    {
        if (e.Key == System.Windows.Input.Key.Down && CommandPaletteList.Items.Count > 0)
        {
            CommandPaletteList.SelectedIndex = Math.Min(CommandPaletteList.Items.Count - 1, CommandPaletteList.SelectedIndex + 1);
            CommandPaletteList.ScrollIntoView(CommandPaletteList.SelectedItem);
            e.Handled = true;
        }
        else if (e.Key == System.Windows.Input.Key.Up && CommandPaletteList.Items.Count > 0)
        {
            CommandPaletteList.SelectedIndex = Math.Max(0, CommandPaletteList.SelectedIndex - 1);
            CommandPaletteList.ScrollIntoView(CommandPaletteList.SelectedItem);
            e.Handled = true;
        }
        else if (e.Key == System.Windows.Input.Key.Enter)
        {
            ExecuteSelectedPaletteItem();
            e.Handled = true;
        }
        else if (e.Key == System.Windows.Input.Key.Escape)
        {
            CommandPaletteOverlay.Visibility = Visibility.Collapsed;
            e.Handled = true;
        }
    }

    private void OnCommandPaletteItemDoubleClick(object sender, System.Windows.Input.MouseButtonEventArgs e)
        => ExecuteSelectedPaletteItem();

    private void ExecuteSelectedPaletteItem()
    {
        if (CommandPaletteList.SelectedItem is not PaletteCommandItem item) return;
        CommandPaletteOverlay.Visibility = Visibility.Collapsed;
        item.Execute();
    }

    private void OnOpenModGuardClick(object sender, RoutedEventArgs e) => OpenModGuardWindow();

    private void OnOpenSaveEditorClick(object sender, RoutedEventArgs e)
    {
        var settings = Application.Current is App app
            ? app.Services.GetService(typeof(StudioSettingsService)) as StudioSettingsService
            : null;
        var gameDir = settings?.Current.NmsGameDir ?? _vm.Backstage.NmsGameDir;
        var win = new SaveEditorWindow(gameDir, _cli.RepoRoot) { Owner = this };
        win.ShowDialog();
    }

    private void OnOpenAudioConverterClick(object sender, RoutedEventArgs e)
    {
        var win = new AudioConverterWindow { Owner = this };
        win.ShowDialog();
    }

    public void OpenAssetReplacerWindow(string? initialTargetVPath = null)
    {
        if (Application.Current is not App app) return;
        var replacer = app.Services.GetService(typeof(NmsAssetReplacerService)) as NmsAssetReplacerService;
        var pakBrowser = app.Services.GetService(typeof(PakBrowserService)) as PakBrowserService;
        var audio = app.Services.GetService(typeof(AudioConversionService)) as AudioConversionService;
        if (replacer is null || pakBrowser is null || audio is null) return;
        var win = new AssetReplacerWindow(replacer, pakBrowser, audio, _vm.Workspace, initialTargetVPath) { Owner = this };
        win.Show();
    }

    public async void OpenSmartReplaceStudio(string targetVPath, string? initialSourcePath = null, OrionStudio.Core.Models.ReplaceRecipe? existingRecipe = null)
    {
        if (Application.Current is not App app) return;
        var replacer = app.Services.GetService(typeof(NmsAssetReplacerService)) as NmsAssetReplacerService;
        if (replacer is null) return;

        if (_vm.Workspace.ActiveProject is null)
        {
            MessageBox.Show(this, "Abra ou crie um projeto de mod antes de iniciar o Replace.", "Replace in Project", MessageBoxButton.OK, MessageBoxImage.Information);
            return;
        }

        var normVPath = NmsAssetReplacerService.NormalizeVPath(targetVPath);
        if (string.IsNullOrWhiteSpace(normVPath)) return;

        var settings = app.Services.GetService(typeof(StudioSettingsService)) as StudioSettingsService;
        var gameDir = settings?.Current.NmsGameDir ?? _vm.Backstage.NmsGameDir ?? string.Empty;
        var projectRoot = _vm.Workspace.ActiveProject.RootDirectory;

        var statusTextBlock = new TextBlock
        {
            Text = $"Preparando e decompilando {Path.GetFileName(normVPath)}...",
            Foreground = new System.Windows.Media.SolidColorBrush(System.Windows.Media.Color.FromRgb(226, 232, 240)),
            FontSize = 12.5,
            TextWrapping = TextWrapping.Wrap,
            Margin = new Thickness(0, 0, 0, 12)
        };
        var progressWin = new Window
        {
            Title = "Orion Studio — Decompiling Asset",
            Owner = this,
            Width = 440,
            Height = 140,
            WindowStartupLocation = WindowStartupLocation.CenterOwner,
            WindowStyle = WindowStyle.ToolWindow,
            ResizeMode = ResizeMode.NoResize,
            Background = new System.Windows.Media.SolidColorBrush(System.Windows.Media.Color.FromRgb(18, 22, 31)),
            Content = new StackPanel
            {
                Margin = new Thickness(18),
                VerticalAlignment = VerticalAlignment.Center,
                Children =
                {
                    statusTextBlock,
                    new ProgressBar
                    {
                        IsIndeterminate = true,
                        Height = 8,
                        Foreground = new System.Windows.Media.SolidColorBrush(System.Windows.Media.Color.FromRgb(56, 189, 248)),
                        Background = new System.Windows.Media.SolidColorBrush(System.Windows.Media.Color.FromRgb(30, 41, 59))
                    }
                }
            }
        };

        IReadOnlyList<MeshSubmeshData>? vanillaSubmeshes = null;
        string? vanillaTexPng = null;
        string? vanillaMxml = null;

        progressWin.Show();
        try
        {
            var destInProject = Path.Combine(projectRoot, normVPath.Replace('/', Path.DirectorySeparatorChar));
            if (existingRecipe is null && !File.Exists(destInProject) && _cli.IsSdkAvailable && !string.IsNullOrWhiteSpace(gameDir))
            {
                statusTextBlock.Text = $"Colocando no projeto: {normVPath}...";
                var addArgs = new List<string> { "asset", "add", projectRoot, normVPath, "--game-dir", gameDir };
                var addRes = await _cli.RunOrionAsync(addArgs.ToArray(), _vm.Workspace.AppendLog);
                if (addRes.ExitCode == 0)
                    _vm.Workspace.RefreshProjectTree();
            }

            if (_cli.IsSdkAvailable && !string.IsNullOrWhiteSpace(gameDir))
            {
                statusTextBlock.Text = $"Decompilando {Path.GetFileName(normVPath)}...";
                var previewVm = new AssetPreviewViewModel();
                var pakEntry = new PakFileEntry
                {
                    ArchivePath = normVPath,
                    Name = Path.GetFileName(normVPath)
                };
                await previewVm.LoadFromPakEntryAsync(pakEntry, _cli, gameDir);
                vanillaSubmeshes = previewVm.Submeshes;
                vanillaTexPng = previewVm.DdsPreviewPngPath;
                vanillaMxml = previewVm.MxmlText;
            }
        }
        finally
        {
            if (progressWin.IsVisible)
                progressWin.Close();
        }

        var win = new SmartReplaceStudioWindow(
            replacer,
            _vm.Workspace,
            targetVPath,
            initialSourcePath,
            existingRecipe,
            vanillaSubmeshes,
            vanillaTexPng,
            vanillaMxml)
        { Owner = this };
        win.ShowDialog();
    }

    private void OpenModGuardWindow(string? reason = null)
    {
        var settings = Application.Current is App app
            ? app.Services.GetService(typeof(StudioSettingsService)) as StudioSettingsService
            : null;
        var gameDir = settings?.Current.NmsGameDir ?? _vm.Backstage.NmsGameDir;
        var win = new ModGuardWindow(gameDir, _cli.RepoRoot, reason) { Owner = this };
        win.Show();
    }

    private void OpenModManifestEditorWindow()
    {
        var editorVm = _vm.Workspace.CreateModManifestEditorViewModel();
        if (editorVm is null)
        {
            MessageBox.Show(this, "Open or create a mod project first to edit its orion_mod.json.", "Mod Manifest Editor", MessageBoxButton.OK, MessageBoxImage.Information);
            return;
        }

        var win = new ModManifestWindow(editorVm) { Owner = this };
        if (win.ShowDialog() == true && !string.IsNullOrWhiteSpace(win.SavedManifestPath))
        {
            _vm.Workspace.OnModManifestSaved(win.SavedManifestPath);
            if (_vm.Workspace.ActiveProject is not null)
                _vm.WindowTitle = $"{_vm.Workspace.ActiveProject.Name} — NMS Orion Studio";
            _vm.ShowToast("Saved orion_mod.json");
        }
        else if (win.OpenRawRequested)
        {
            _vm.IsBackstageVisible = false;
            _vm.Workspace.OpenFile(editorVm.ManifestPath);
        }
    }

    private void OnWindowDragOver(object sender, DragEventArgs e)
    {
        if (e.Data.GetDataPresent(DataFormats.FileDrop))
            e.Effects = DragDropEffects.Copy;
        else
            e.Effects = DragDropEffects.None;
        e.Handled = true;
    }

    private async void OnWindowDrop(object sender, DragEventArgs e)
    {
        if (e.Handled || !e.Data.GetDataPresent(DataFormats.FileDrop)) return;
        if (e.Data.GetData(DataFormats.FileDrop) is not string[] paths || paths.Length == 0) return;

        foreach (var path in paths)
        {
            if (Directory.Exists(path))
            {
                await _vm.Backstage.OpenProjectPathAsync(path);
                _vm.IsBackstageVisible = false;
                break;
            }
            if (!File.Exists(path)) continue;

            var name = Path.GetFileName(path);
            var ext = Path.GetExtension(path).ToLowerInvariant();
            if (ext is ".orionproj" or ".orionmod" or ".csproj" || string.Equals(name, "orion_mod.json", StringComparison.OrdinalIgnoreCase))
            {
                try
                {
                    await _vm.Backstage.OpenProjectPathAsync(path);
                    _vm.IsBackstageVisible = false;
                }
                catch (Exception ex)
                {
                    MessageBox.Show(this, ex.Message, "Cannot Open Project", MessageBoxButton.OK, MessageBoxImage.Warning);
                }
                break;
            }

            _vm.IsBackstageVisible = false;
            _vm.Workspace.OpenFile(path);
        }
        e.Handled = true;
    }

    private void OnDropdownButtonClick(object sender, RoutedEventArgs e)
    {
        if (sender is Button btn && btn.ContextMenu is ContextMenu menu)
        {
            menu.PlacementTarget = btn;
            menu.Placement = PlacementMode.Bottom;
            menu.DataContext = DataContext;
            menu.IsOpen = true;
        }
    }

    private async void OnOpenProjectMenuClick(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFolderDialog
        {
            Title = "Open Any Mod Folder (with or without orion_mod.json)"
        };
        if (dlg.ShowDialog() == true)
            await _vm.Backstage.OpenProjectPathAsync(dlg.FolderName);
    }

    private async void OnOpenOrionModMenuClick(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFileDialog
        {
            Filter = "Orion Mod Packages|*.orionmod|All Files|*.*",
            Title = "Open / Unpack .orionmod Package for Editing"
        };
        if (dlg.ShowDialog() != true) return;
        try
        {
            await _vm.Backstage.OpenProjectPathAsync(dlg.FileName);
        }
        catch (Exception ex)
        {
            MessageBox.Show(this, ex.Message, "Cannot Open .orionmod", MessageBoxButton.OK, MessageBoxImage.Warning);
        }
    }

    private void OnOpenAnyAssetMenuClick(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFileDialog
        {
            Filter = "NMS & 3D Assets|*.fbx;*.glb;*.gltf;*.obj;*.stl;*.scene.mbin;*.geometry.mbin.pc;*.geometry.mbin;*.dds;*.mbin;*.mxml;*.ogg;*.wav;*.wem|All Files|*.*",
            Title = "Open 3D Model, NMS Geometry/Scene, DDS, or MBIN for Preview"
        };
        if (dlg.ShowDialog() != true) return;

        var previewVm = new AssetPreviewViewModel(_inspector);
        previewVm.LoadFromLocalFile(dlg.FileName);
        var win = new AssetPreviewWindow(previewVm, _inspector) { Owner = this };
        if (IsLocal3DSourceFile(dlg.FileName) && _cli.IsSdkAvailable)
        {
            _ = LoadLocal3DAndRefreshAsync(previewVm, win, dlg.FileName);
        }
        win.ShowDialog();
    }

    private static bool IsLocal3DSourceFile(string path)
    {
        var lower = path.ToLowerInvariant();
        if (lower.EndsWith(".scene.mbin") || lower.EndsWith(".geometry.mbin.pc") || lower.EndsWith(".geometry.data.mbin.pc") || lower.EndsWith(".geometry.mbin"))
            return true;
        var ext = Path.GetExtension(lower);
        return ext is ".fbx" or ".glb" or ".gltf" or ".obj" or ".stl" or ".zip";
    }

    public void OpenOrionForge(OrionStudio.Core.Models.AssetBrowserItem? initialItem = null)
    {
        var vm = new OrionForgeViewModel(_vm.Workspace.AllPakEntries, _cli, _vm.Backstage.NmsGameDir, _vm.Workspace.ActiveProject);
        var win = new OrionForgeWindow(vm, initialItem) { Owner = this };
        win.OpenSmartReplaceRequested += (_, vpath) => OpenSmartReplaceStudio(vpath);
        win.ProjectScriptsUpdated += (_, _) => _vm.Workspace.RefreshProjectTree();
        win.Show();
    }

    private void WireAssemblyPatchSave(AssetPreviewWindow win, AssetPreviewViewModel vm)
    {
        win.SaveAssemblyPatchRequested += (_, _) =>
        {
            var projRoot = _vm.Workspace.ActiveProject?.RootDirectory;
            if (string.IsNullOrWhiteSpace(projRoot) || !Directory.Exists(projRoot))
            {
                OrionStudio.UI.Services.SafeClipboard.TrySetText(vm.BuildOrionLuauPatchSnippet());
                vm.AssemblyStatusText = "ℹ No active project — patch copied to clipboard.";
                return;
            }
            vm.SaveAssemblyPatchToProject(projRoot);
            _vm.Workspace.RefreshProjectTree();
        };
    }

    private async Task LoadLocal3DAndRefreshAsync(AssetPreviewViewModel vm, AssetPreviewWindow win, string localPath)
    {
        try
        {
            await vm.LoadLocal3DModelAsync(localPath, _cli);
            Dispatcher.Invoke(win.RefreshAfterAsyncLoad);
            _ = OrionStudio.UI.Services.FastPreviewService.SaveHighQualityPreviewFromOpenedAssetAsync(vm, localPath);
        }
        catch (Exception ex)
        {
            Dispatcher.Invoke(() =>
            {
                vm.MeshSummaryText = $"Preview error: {ex.Message}";
                win.RefreshAfterAsyncLoad();
            });
        }
    }

    private async void OnBuildDataModMenuClick(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFileDialog
        {
            Filter = "Orion Data Manifest|*.json|All Files|*.*",
            Title = "Select Declarative Mod Manifest for build-data"
        };
        if (dlg.ShowDialog() != true) return;
        _vm.IsBackstageVisible = false;
        await _cli.RunOrionAsync(["build-data", dlg.FileName], _vm.Workspace.AppendLog);
    }

    private async void OnMergeModsMenuClick(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFolderDialog { Title = "Select Mod Folders to Merge (orion merge)", Multiselect = true };
        if (dlg.ShowDialog() != true || dlg.FolderNames.Length == 0) return;
        _vm.IsBackstageVisible = false;
        var outDir = Path.Combine(Path.GetDirectoryName(dlg.FolderNames[0])!, "MergedOrionMod");

        var op = new OrionStudio.Core.Models.StudioOperationState
        {
            Title = "Merge Mods (MBIN Conflict Resolver)",
            Subtitle = $"{dlg.FolderNames.Length} mod folder(s) → {Path.GetFileName(outDir)}"
        };
        var stepScan = new OrionStudio.Core.Models.OperationStepItem { Title = "1. Inspect selected mod folders", Detail = string.Join(", ", dlg.FolderNames.Select(Path.GetFileName)) };
        var stepMerge = new OrionStudio.Core.Models.OperationStepItem { Title = "2. Resolve MBIN & asset conflicts", Detail = "Running orion merge..." };
        op.Steps.Add(stepScan);
        op.Steps.Add(stepMerge);

        var statusWin = new ActionStatusDialog(op) { Owner = this };
        statusWin.Show();

        stepScan.SetSuccess($"{dlg.FolderNames.Length} folder(s) queued.");
        stepMerge.SetRunning("Merging files into " + outDir);

        var args = dlg.FolderNames.Concat(["--out", outDir]).ToArray();
        var res = await _cli.RunOrionAsync(["merge", .. args], (sev, msg) =>
        {
            _vm.Workspace.AppendLog(sev, msg);
            op.AddLog(msg);
        });

        if (res.ExitCode == 0)
        {
            stepMerge.SetSuccess("Merge completed cleanly.");
            op.Complete(true, $"Merged {dlg.FolderNames.Length} mod(s) into {outDir}", outDir);
        }
        else
        {
            stepMerge.SetError($"orion merge exited with code {res.ExitCode}");
            op.Complete(false, $"Merge failed (exit {res.ExitCode}). Check the log output above.", outDir);
        }
    }

    private async void OnCompileShaderMenuClick(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFileDialog
        {
            Filter = "GLSL Shader|*.glsl;*.frag;*.vert;*.comp|All Files|*.*",
            Title = "Select GLSL #version 450 Shader to Compile to SPIR-V"
        };
        if (dlg.ShowDialog() != true) return;
        _vm.IsBackstageVisible = false;
        var outSpv = Path.ChangeExtension(dlg.FileName, ".spv");
        await _cli.RunOrionAsync(["compile-shader", dlg.FileName, outSpv], _vm.Workspace.AppendLog);
    }

    private async void OnNewProjectDialogRequested(object? sender, EventArgs e)
    {
        var dlg = new NewProjectDialog(_vm.Backstage.ActiveModBackendId) { Owner = this };
        if (dlg.ShowDialog() == true)
        {
            await _vm.Backstage.CreateProjectAsync(dlg.ProjectName, dlg.LocationPath, dlg.AuthorName, dlg.SelectedTemplate, dlg.SelectedBackendPluginId);
        }
    }

    private void OnAssetPreviewRequested(object? sender, AssetPreviewRequest req)
    {
        var vm = new AssetPreviewViewModel(_inspector);
        if (req.HudModel is not null)
        {
            vm.LoadFromHudModel(req.HudModel);
            var win = new AssetPreviewWindow(vm, _inspector) { Owner = this };
            WireAssemblyPatchSave(win, vm);
            win.ShowDialog();
            return;
        }

        if (!string.IsNullOrWhiteSpace(req.LocalFilePath) && File.Exists(req.LocalFilePath))
        {
            var localPath = req.LocalFilePath;
            // If file came from assets/pcbanks/, use the full Asset Browser PCBANKS preview pipeline (textures, anims, UI render, decoded WEM!)
            var projRoot = _vm.Workspace.ActiveProject?.RootDirectory;
            if (!string.IsNullOrEmpty(projRoot))
            {
                var pcbanksRoot = Path.Combine(projRoot, "assets", "pcbanks");
                if (localPath.StartsWith(pcbanksRoot, StringComparison.OrdinalIgnoreCase))
                {
                    var vpath = Path.GetRelativePath(pcbanksRoot, localPath).Replace('\\', '/');
                    var lower = vpath.ToLowerInvariant();
                    var cat = lower.EndsWith(".dds") ? "DDS"
                        : lower.EndsWith(".wem") || lower.EndsWith(".ogg") || lower.EndsWith(".wav") ? "AUDIO"
                        : lower.EndsWith(".geometry.mbin.pc") || lower.EndsWith(".geometry.mbin") || lower.EndsWith(".scene.mbin") || lower.EndsWith(".anim.mbin") ? "3D"
                        : vpath.StartsWith("UI/", StringComparison.OrdinalIgnoreCase) && lower.EndsWith(".mbin") ? "UI"
                        : "MBIN";
                    var synEntry = new OrionStudio.Core.Models.PakFileEntry
                    {
                        Name = Path.GetFileName(vpath),
                        ArchivePath = vpath,
                        FolderPath = Path.GetDirectoryName(vpath)?.Replace('\\', '/') ?? "",
                        PakArchiveName = "Project (PCBANKS)",
                        Category = cat,
                        Kind = cat.ToLowerInvariant()
                    };
                    var pakWin = new AssetPreviewWindow(vm, _inspector) { Owner = this };
                    WireAssemblyPatchSave(pakWin, vm);
                    pakWin.SwitchAnimClipRequested += (_, animVpath) => _ = LoadPakAndRefreshAsync(vm, pakWin, synEntry, animVpath);
                    pakWin.RefreshUiPreviewRequested += (_, hiddenPaths) => _ = LoadPakAndRefreshAsync(vm, pakWin, synEntry, null, hiddenPaths);
                    pakWin.RegenerateProceduralAudioRequested += (_, seed) => _ = LoadPakAndRefreshAsync(vm, pakWin, synEntry, null, null, seed);
                    _ = LoadPakAndRefreshAsync(vm, pakWin, synEntry);
                    pakWin.ShowDialog();
                    return;
                }
            }

            vm.LoadFromLocalFile(localPath);
            var localWin = new AssetPreviewWindow(vm, _inspector) { Owner = this };
            WireAssemblyPatchSave(localWin, vm);
            localWin.ReplaceRequested += async (_, _) => await HandleInlineReplaceAsync(vm, localWin, localPath, isLocalFile: true);
            if (IsLocal3DSourceFile(localPath) && _cli.IsSdkAvailable)
            {
                _ = LoadLocal3DAndRefreshAsync(vm, localWin, localPath);
            }
            else if (localPath.EndsWith(".mbin", StringComparison.OrdinalIgnoreCase) &&
                !localPath.EndsWith(".geometry.mbin.pc", StringComparison.OrdinalIgnoreCase) &&
                !localPath.EndsWith(".geometry.mbin", StringComparison.OrdinalIgnoreCase) &&
                !localPath.EndsWith(".scene.mbin", StringComparison.OrdinalIgnoreCase) &&
                _cli.IsSdkAvailable)
            {
                _ = Task.Run(async () =>
                {
                    var tmpMxml = Path.Combine(Path.GetTempPath(), $"orion_prev_{Guid.NewGuid():N}.MXML");
                    var res = await _cli.RunOrionAsync(["mbin", "decompile", localPath, "--out", tmpMxml]);
                    if (res.ExitCode == 0 && File.Exists(tmpMxml))
                    {
                        var xml = await File.ReadAllTextAsync(tmpMxml);
                        try { File.Delete(tmpMxml); } catch { /* ignore */ }
                        Dispatcher.Invoke(() =>
                        {
                            vm.MxmlText = xml;
                            localWin.RefreshAfterAsyncLoad();
                        });
                    }
                });
            }
            localWin.ShowDialog();
            return;
        }

        if (req.PakEntry is not null)
        {
            var win = new AssetPreviewWindow(vm, _inspector) { Owner = this };
            WireAssemblyPatchSave(win, vm);
            win.AddToProjectRequested += async (_, _) =>
            {
                vm.AddToProjectStatus = "Extracting to project...";
                var (ok, msg) = await _vm.Workspace.AddPakEntriesWithFeedbackAsync(new[] { req.PakEntry });
                vm.AddToProjectStatus = ok ? $"✓ {msg}" : $"⚠ {msg}";
            };
            win.ExportOrganizedRequested += async (_, vpath) => await HandleExportOrganizedAsync(vm, win, vpath);
            win.ReplaceRequested += async (_, _) => await HandleInlineReplaceAsync(vm, win, req.PakEntry.ArchivePath, isLocalFile: false);
            win.SwitchAnimClipRequested += (_, animVpath) => _ = LoadPakAndRefreshAsync(vm, win, req.PakEntry, animVpath);
            win.RefreshUiPreviewRequested += (_, hiddenPaths) => _ = LoadPakAndRefreshAsync(vm, win, req.PakEntry, null, hiddenPaths);
            win.RegenerateProceduralAudioRequested += (_, seed) => _ = LoadPakAndRefreshAsync(vm, win, req.PakEntry, null, null, seed);
            _ = LoadPakAndRefreshAsync(vm, win, req.PakEntry);
            win.ShowDialog();
            return;
        }
    }

    private async Task HandleInlineReplaceAsync(AssetPreviewViewModel vm, AssetPreviewWindow win, string targetPathOrVPath, bool isLocalFile)
    {
        if (Application.Current is not App app) return;
        var replacer = app.Services.GetService(typeof(NmsAssetReplacerService)) as NmsAssetReplacerService;
        if (replacer is null) return;

        var ext = Path.GetExtension(targetPathOrVPath).ToLowerInvariant();
        var filter = ext switch
        {
            ".wem" or ".wav" or ".mp3" or ".ogg" or ".flac" => "Audio Files|*.mp3;*.wav;*.ogg;*.flac;*.wem|All Files|*.*",
            ".bnk" => "Wwise SoundBank|*.bnk|All Files|*.*",
            ".xml" => "XML Files|*.xml|All Files|*.*",
            ".dds" or ".png" or ".jpg" or ".jpeg" or ".tga" => "Image / DDS Files|*.png;*.jpg;*.jpeg;*.tga;*.dds|All Files|*.*",
            _ when targetPathOrVPath.EndsWith(".scene.mbin", StringComparison.OrdinalIgnoreCase) || ext is ".glb" or ".fbx" or ".obj" or ".stl"
                => "3D Models|*.glb;*.fbx;*.obj;*.stl;*.scene.mbin|All Files|*.*",
            _ => "All Supported|*.mp3;*.wav;*.ogg;*.flac;*.wem;*.png;*.jpg;*.jpeg;*.tga;*.dds;*.glb;*.fbx;*.obj;*.stl;*.mbin;*.exml;*.mxml|All Files|*.*"
        };

        var dlg = new Microsoft.Win32.OpenFileDialog
        {
            Title = $"Replace {Path.GetFileName(targetPathOrVPath)}",
            Filter = filter
        };
        if (dlg.ShowDialog(win) != true) return;

        var projRoot = _vm.Workspace.ActiveProject?.RootDirectory;
        if (string.IsNullOrWhiteSpace(projRoot) || !Directory.Exists(projRoot))
        {
            MessageBox.Show(win, "Open or create a mod project first.", "Replace Asset", MessageBoxButton.OK, MessageBoxImage.Information);
            return;
        }

        string targetVPath;
        if (isLocalFile)
        {
            var fullTarget = Path.GetFullPath(targetPathOrVPath);
            var fullRoot = Path.GetFullPath(projRoot).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
            targetVPath = fullTarget.StartsWith(fullRoot, StringComparison.OrdinalIgnoreCase)
                ? Path.GetRelativePath(projRoot, fullTarget).Replace('\\', '/')
                : NmsAssetReplacerService.NormalizeVPath(targetPathOrVPath);
        }
        else
        {
            targetVPath = NmsAssetReplacerService.NormalizeVPath(targetPathOrVPath);
        }

        vm.AddToProjectStatus = "Converting & replacing...";
        var res = await replacer.ReplaceAssetAsync(projRoot, targetVPath, dlg.FileName, 1024, (sev, msg) => _vm.Workspace.AppendLog(sev, msg));
        if (!res.Success)
        {
            vm.AddToProjectStatus = $"⚠ {res.Message}";
            MessageBox.Show(win, res.Message, "Replace Failed", MessageBoxButton.OK, MessageBoxImage.Warning);
            return;
        }

        vm.AddToProjectStatus = "✓ Replaced! Refreshing...";
        _vm.Workspace.RefreshProjectTree();

        var refreshPath = isLocalFile ? targetPathOrVPath : res.OutputPath;
        if (File.Exists(refreshPath))
        {
            vm.LoadFromLocalFile(refreshPath);
            if (IsLocal3DSourceFile(refreshPath) && _cli.IsSdkAvailable)
                await LoadLocal3DAndRefreshAsync(vm, win, refreshPath);
            else
                win.RefreshAfterAsyncLoad();
        }
        vm.AddToProjectStatus = "✓ Replaced & updated!";
    }

    private async Task LoadPakAndRefreshAsync(
        AssetPreviewViewModel vm,
        AssetPreviewWindow win,
        OrionStudio.Core.Models.PakFileEntry entry,
        string? animOverride = null,
        string? hiddenUiPaths = null,
        int audioSeed = 0)
    {
        try
        {
            await vm.LoadFromPakEntryAsync(entry, _cli, _vm.Backstage.NmsGameDir, animOverride, hiddenUiPaths, audioSeed);
            win.RefreshAfterAsyncLoad();
            _ = OrionStudio.UI.Services.FastPreviewService.SaveHighQualityPreviewFromOpenedAssetAsync(vm, entry.ArchivePath);
        }
        catch (Exception ex)
        {
            vm.IsLoading = false;
            vm.AudioStatusNote = $"Failed to load asset: {ex.Message}";
        }
    }

    private async Task HandleExportOrganizedAsync(AssetPreviewViewModel vm, AssetPreviewWindow owner, string vpath)
    {
        var defaultDir = _vm.Workspace.ActiveProject?.RootDirectory;
        var dlg = new OrionStudio.UI.Views.Dialogs.ExportAssetDialog(vpath, defaultDir) { Owner = owner };
        if (dlg.ShowDialog() != true || dlg.ResultOptions is not { } opt)
            return;

        vm.AddToProjectStatus = "Exporting organized files...";
        var args = new List<string> { "export-asset", opt.Vpath, "--out-dir", opt.OutputDir };
        if (!string.IsNullOrWhiteSpace(_vm.Backstage.NmsGameDir))
        {
            args.Add("--game-dir");
            args.Add(_vm.Backstage.NmsGameDir);
        }
        if (!opt.Organized) args.Add("--flat-pcbanks");
        if (!opt.CreateSubfolder) args.Add("--no-subfolder");
        if (!opt.IncludeGeometry) args.Add("--no-geometry");
        if (!opt.IncludeMaterials) args.Add("--no-materials");
        if (!opt.IncludeAnimations) args.Add("--no-animations");
        if (opt.ConvertDdsToPng) args.Add("--dds-to-png");
        if (opt.DecompileMxml) args.Add("--to-mxml");

        var res = await _cli.RunOrionAsync(args.ToArray());
        vm.AddToProjectStatus = res.ExitCode == 0
            ? $"✓ Exported to {opt.OutputDir}"
            : $"⚠ Export error: {res.StdErr.Trim()}";
    }

    private void OnLocateGameFolderClick(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFolderDialog { Title = "Select No Man's Sky Installation Folder" };
        if (dlg.ShowDialog() == true)
        {
            _vm.Backstage.NmsGameDir = dlg.FolderName;
            _vm.Backstage.SaveSettingsCommand.Execute(null);
            GameFolderLabel.Text = $"NMS: {Path.GetFileName(dlg.FolderName)}";
            _vm.Workspace.RefreshPakIndexCommand.Execute(null);
        }
    }

    private void OnMinimizeClick(object sender, RoutedEventArgs e) => WindowState = WindowState.Minimized;
    private void OnMaximizeClick(object sender, RoutedEventArgs e) =>
        WindowState = WindowState == WindowState.Maximized ? WindowState.Normal : WindowState.Maximized;
    private void OnCloseClick(object sender, RoutedEventArgs e) => Close();
}
