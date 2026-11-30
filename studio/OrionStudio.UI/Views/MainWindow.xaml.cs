using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using Microsoft.Win32;
using OrionStudio.Core.Services;
using OrionStudio.Core.ViewModels;
using OrionStudio.UI.Views.Dialogs;

namespace OrionStudio.UI.Views;

public partial class MainWindow : Window
{
    private readonly MainWindowViewModel _vm;
    private readonly AssetInspectorService _inspector;
    private readonly OrionCliService _cli;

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
    }

    private void OnWindowPreviewKeyDown(object sender, System.Windows.Input.KeyEventArgs e)
    {
        if (e.Key == System.Windows.Input.Key.F8)
        {
            OpenModGuardWindow("Opened via F8");
            e.Handled = true;
        }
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

    private void OpenModGuardWindow(string? reason = null)
    {
        var settings = Application.Current is App app
            ? app.Services.GetService(typeof(StudioSettingsService)) as StudioSettingsService
            : null;
        var gameDir = settings?.Current.NmsGameDir ?? _vm.Backstage.NmsGameDir;
        var win = new ModGuardWindow(gameDir, _cli.RepoRoot, reason) { Owner = this };
        win.Show();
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
            if (ext is ".orionproj" or ".csproj" || string.Equals(name, "orion_mod.json", StringComparison.OrdinalIgnoreCase))
            {
                await _vm.Backstage.OpenProjectPathAsync(path);
                _vm.IsBackstageVisible = false;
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
        var dlg = new OpenFileDialog
        {
            Filter = "Orion Project|project.orionproj;orion_mod.json|All Files|*.*",
            Title = "Open Orion Mod Project"
        };
        if (dlg.ShowDialog() == true)
            await _vm.Backstage.OpenProjectPathAsync(dlg.FileName);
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

    private async Task LoadLocal3DAndRefreshAsync(AssetPreviewViewModel vm, AssetPreviewWindow win, string localPath)
    {
        try
        {
            await vm.LoadLocal3DModelAsync(localPath, _cli);
            Dispatcher.Invoke(win.RefreshAfterAsyncLoad);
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
            win.AddToProjectRequested += async (_, _) =>
            {
                vm.AddToProjectStatus = "Extracting to project...";
                var (ok, msg) = await _vm.Workspace.AddPakEntriesWithFeedbackAsync(new[] { req.PakEntry });
                vm.AddToProjectStatus = ok ? $"✓ {msg}" : $"⚠ {msg}";
            };
            win.ExportOrganizedRequested += async (_, vpath) => await HandleExportOrganizedAsync(vm, win, vpath);
            win.SwitchAnimClipRequested += (_, animVpath) => _ = LoadPakAndRefreshAsync(vm, win, req.PakEntry, animVpath);
            win.RefreshUiPreviewRequested += (_, hiddenPaths) => _ = LoadPakAndRefreshAsync(vm, win, req.PakEntry, null, hiddenPaths);
            win.RegenerateProceduralAudioRequested += (_, seed) => _ = LoadPakAndRefreshAsync(vm, win, req.PakEntry, null, null, seed);
            _ = LoadPakAndRefreshAsync(vm, win, req.PakEntry);
            win.ShowDialog();
            return;
        }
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
