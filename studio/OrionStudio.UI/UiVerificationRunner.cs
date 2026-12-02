using System.IO;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using OrionStudio.Core.Models;
using OrionStudio.Core.Services;
using OrionStudio.Core.ViewModels;
using OrionStudio.UI.Views;
using OrionStudio.UI.Views.Dialogs;

namespace OrionStudio.UI;

/// <summary>
/// Built-in WPF visual verification &amp; screenshot harness covering every screen,
/// editor tab, drawer, dialog, and 5-mode AssetPreviewWindow of OrionStudio.exe.
/// Usage: OrionStudio.exe --capture-screens &lt;output_dir&gt;
/// </summary>
public static class UiVerificationRunner
{
    public static async Task RunAsync(MainWindow win, MainWindowViewModel vm, string outputDir)
    {
        Directory.CreateDirectory(outputDir);
        win.Width = 1440;
        win.Height = 900;
        win.WindowState = WindowState.Normal;
        win.Show();
        await WaitRenderAsync();

        // 1. Welcome
        vm.ShowBackstageCommand.Execute("Welcome");
        await WaitRenderAsync();
        CaptureWindow(win, Path.Combine(outputDir, "wpf_01_welcome.png"));

        // 2. Plugins
        vm.ShowBackstageCommand.Execute("Plugins");
        await WaitRenderAsync();
        CaptureWindow(win, Path.Combine(outputDir, "wpf_02_plugins.png"));

        // 3. Settings
        vm.ShowBackstageCommand.Execute("Settings");
        await WaitRenderAsync();
        CaptureWindow(win, Path.Combine(outputDir, "wpf_03_settings.png"));

        // 4. NewProjectDialog
        var newDlg = new NewProjectDialog { Owner = win };
        newDlg.Show();
        await WaitRenderAsync();
        CaptureWindow(newDlg, Path.Combine(outputDir, "wpf_09_new_project_dialog.png"));
        newDlg.Close();

        // 5. Workspace - Luau Editor + 2-Pane Asset Browser (Project Explorer collapsed!)
        var firstRecent = vm.Backstage.RecentProjects.FirstOrDefault();
        if (firstRecent is not null)
            await vm.Backstage.OpenRecentProjectCommand.ExecuteAsync(firstRecent);
        else
            vm.ContinueToEditorCommand.Execute(null);
        await WaitRenderAsync();
        CaptureWindow(win, Path.Combine(outputDir, "wpf_04_workspace_luau.png"));

        // 6. Empty Watermark Canvas + Project Explorer Expanded
        vm.Workspace.CloseAllDocumentsCommand.Execute(null);
        vm.Workspace.IsProjectExplorerVisible = true;
        await WaitRenderAsync();
        CaptureWindow(win, Path.Combine(outputDir, "wpf_05_workspace_empty_and_explorer.png"));

        // 7. 3D & Anim -> NMS Converter
        vm.Workspace.IsProjectExplorerVisible = false;
        vm.Workspace.IsAssetBrowserVisible = false;
        vm.Workspace.OpenConverterTab();
        await WaitRenderAsync();
        CaptureWindow(win, Path.Combine(outputDir, "wpf_06_3d_nms_converter.png"));

        // 8. 3D & .DDS Inspector
        var ddsVm = new ModelAndDdsViewerViewModel("DROID_R2.GEOMETRY / .DDS", "DROID_R2.GEOMETRY.MBIN.PC");
        vm.Workspace.OpenDocuments.Add(ddsVm);
        vm.Workspace.ActiveDocument = ddsVm;
        await WaitRenderAsync();
        CaptureWindow(win, Path.Combine(outputDir, "wpf_12_3d_dds_inspector.png"));

        // 9. MBIN Delta Editor
        var deltaVm = new DataDeltaDocumentViewModel(
            "ITEMTABLE.mbin_delta.json",
            "ITEMTABLE.mbin_delta.json",
            """
            {
              "target": "METADATA/REALITY/TABLES/NMS_REALITY_GCPRODUCTTABLE.MBIN",
              "operations": [
                { "op": "clone_entry", "source_id": "HYPERFUEL1", "new_id": "ORION_CORE_CELL", "set": { "BaseValue": 45000 } }
              ]
            }
            """,
            vm.Workspace.AppendLog);
        vm.Workspace.OpenDocuments.Add(deltaVm);
        vm.Workspace.ActiveDocument = deltaVm;
        await WaitRenderAsync();
        CaptureWindow(win, Path.Combine(outputDir, "wpf_10_mbin_delta_editor.png"));

        // 10. Vulkan Shader Lab
        var shaderVm = new ShaderLabDocumentViewModel(
            "cel_shading.glsl",
            "cel_shading.glsl",
            """
            #version 450
            layout(location = 0) in vec2 vUV;
            layout(location = 0) out vec4 outColor;
            layout(binding = 0) uniform sampler2D uSceneColor;
            void main() {
                vec4 col = texture(uSceneColor, vUV);
                outColor = vec4(floor(col.rgb * 5.0 + 0.5) / 5.0, col.a);
            }
            """,
            new ModelConverterService(new OrionCliService()),
            vm.Workspace.AppendLog);
        vm.Workspace.OpenDocuments.Add(shaderVm);
        vm.Workspace.ActiveDocument = shaderVm;
        await WaitRenderAsync();
        CaptureWindow(win, Path.Combine(outputDir, "wpf_11_shader_lab.png"));

        // 11. API @orion/v1 Drawer + Live Runtime Tab
        vm.Workspace.ToggleApiBrowserCommand.Execute(null);
        vm.Workspace.ActiveOutputTabIndex = 1;
        await WaitRenderAsync();
        CaptureWindow(win, Path.Combine(outputDir, "wpf_13_api_browser_and_live_runtime.png"));

        // 12-16. All 5 Modes of AssetPreviewWindow
        await CapturePreviewAsync(win, Path.Combine(outputDir, "wpf_07_code_hud_preview_popup.png"), pv =>
        {
            var hud = new HudCodeParserService().ParseFromLuau("""
                orion.ui.registerLayer("HUD_TERMINAL", "UI/HUD_TERMINAL.MBIN", { captureMouse = true })
                orion.ui.setText("HUD_TERMINAL", "TITLE_TXT", "ORION FIELD TERMINAL")
                orion.ui.setText("HUD_TERMINAL", "BIOME_TXT", "BIOME: TOXIC • TEMP: 68.4°C • RAD: 2.1")
                orion.ui.bindButton("HUD_TERMINAL", "SCAN_BTN", { x = 0.33, y = 0.54, w = 0.16, h = 0.06 }, function() end)
                """, "HUD_Terminal.luau");
            pv.LoadFromHudModel(hud);
        });

        await CapturePreviewAsync(win, Path.Combine(outputDir, "wpf_08_nms_ui_preview_popup.png"), pv =>
            pv.LoadFromPakEntry(new PakFileEntry { Name = "QUICKMENU.MBIN", FolderPath = "UI", Category = "UI", PakArchiveName = "NMSARC.MetadataEtc.pak" }));

        await CapturePreviewAsync(win, Path.Combine(outputDir, "wpf_14_preview_audio.png"), pv =>
            pv.LoadFromPakEntry(new PakFileEntry { Name = "NMS_MUSIC_SPACE_01.WEM", FolderPath = "AUDIO/WWISE", Category = "AUDIO", PakArchiveName = "NMSARC.Audio.pak" }));

        await CapturePreviewAsync(win, Path.Combine(outputDir, "wpf_15_preview_dds.png"), pv =>
            pv.LoadFromPakEntry(new PakFileEntry { Name = "DROID_R2_DIFFUSE.DDS", FolderPath = "TEXTURES/COMMON/ROBOTS", Category = "DDS", Kind = "dds (bc1)", PakArchiveName = "NMSARC.TexBase.pak" }));

        await CapturePreviewAsync(win, Path.Combine(outputDir, "wpf_16_preview_3d.png"), pv =>
            pv.LoadFromPakEntry(new PakFileEntry { Name = "DROID_R2.GEOMETRY.MBIN.PC", FolderPath = "MODELS/COMMON/ROBOTS", Category = "3D", PakArchiveName = "NMSARC.Entity.pak" }));

        await CapturePreviewAsync(win, Path.Combine(outputDir, "wpf_17_preview_mbin.png"), pv =>
            pv.LoadFromPakEntry(new PakFileEntry { Name = "NMS_REALITY_GCPRODUCTTABLE.MBIN", ArchivePath = "METADATA/REALITY/TABLES/NMS_REALITY_GCPRODUCTTABLE.MBIN", FolderPath = "METADATA/REALITY/TABLES", Category = "MBIN", PakArchiveName = "NMSARC.MetadataEtc.pak" }));

        // 17. NMS Asset Replacer & Audio WEM Converter
        if (System.Windows.Application.Current is App app)
        {
            var replacer = app.Services.GetService(typeof(NmsAssetReplacerService)) as NmsAssetReplacerService;
            var pakBrowser = app.Services.GetService(typeof(PakBrowserService)) as PakBrowserService;
            var audio = app.Services.GetService(typeof(AudioConversionService)) as AudioConversionService;
            if (replacer is not null && pakBrowser is not null && audio is not null)
            {
                var repWin = new AssetReplacerWindow(replacer, pakBrowser, audio, vm.Workspace, "AUDIO/WINDOWS/1030112.WEM") { Owner = win };
                repWin.Show();
                await WaitRenderAsync();
                CaptureWindow(repWin, Path.Combine(outputDir, "wpf_18_asset_replacer.png"));
                repWin.Close();
            }
        }

        var audioWin = new AudioConverterWindow { Owner = win };
        audioWin.Show();
        await WaitRenderAsync();
        CaptureWindow(audioWin, Path.Combine(outputDir, "wpf_19_audio_converter.png"));
        audioWin.Close();

        var localSceneMarker = Path.Combine(outputDir, "test_scene_preview.txt");
        if (File.Exists(localSceneMarker))
        {
            var scenePath = File.ReadAllText(localSceneMarker).Trim();
            if (File.Exists(scenePath))
            {
                var pv = new AssetPreviewViewModel();
                pv.LoadFromLocalFile(scenePath);
                var dlg = new AssetPreviewWindow(pv) { Owner = win };
                dlg.Show();
                await pv.LoadLocal3DModelAsync(scenePath, new OrionCliService());
                dlg.RefreshAfterAsyncLoad();
                await WaitRenderAsync();
                CaptureWindow(dlg, Path.Combine(outputDir, "wpf_18_local_nms_scene_preview.png"));
                dlg.Close();
            }
        }

        var convertMarker = Path.Combine(outputDir, "test_convert_and_view.txt");
        if (File.Exists(convertMarker))
        {
            var modelPath = File.ReadAllText(convertMarker).Trim();
            if (File.Exists(modelPath))
            {
                vm.Workspace.IsProjectExplorerVisible = false;
                vm.Workspace.IsAssetBrowserVisible = false;
                vm.Workspace.OpenConverterTab();
                await WaitRenderAsync();
                if (vm.Workspace.ActiveDocument is ModelConverterViewModel convVm)
                {
                    convVm.ModelId = "MOUNTED_TURRET";
                    convVm.DisplayName = "Mounted Turret";
                    convVm.TargetHeight = 2.0;
                    convVm.TextureSize = 512;
                    convVm.OutputDirectory = Path.Combine(outputDir, "mounted_turret_mod");
                    convVm.SourceModelPath = modelPath;
                    for (int w = 0; w < 60 && convVm.SubmeshBindings.Count == 0; w++)
                        await Task.Delay(250);
                    await WaitRenderAsync();
                    CaptureWindow(win, Path.Combine(outputDir, "mounted_01_studio_converter.png"));

                    await convVm.ConvertToNmsCommand.ExecuteAsync(null);
                    await WaitRenderAsync();
                    CaptureWindow(win, Path.Combine(outputDir, "mounted_02_studio_converted.png"));

                    if (convVm.HasCompiledScene)
                    {
                        var pv = new AssetPreviewViewModel();
                        pv.LoadFromLocalFile(convVm.CompiledScenePath);
                        var dlg = new AssetPreviewWindow(pv) { Owner = win };
                        dlg.Show();
                        await pv.LoadLocal3DModelAsync(convVm.CompiledScenePath, new OrionCliService());
                        dlg.RefreshAfterAsyncLoad();
                        await WaitRenderAsync();
                        CaptureWindow(dlg, Path.Combine(outputDir, "mounted_03_studio_viewer.png"));
                        dlg.Close();
                    }
                }
            }
        }

        var animE2eMarker = Path.Combine(outputDir, "test_anim_editor_e2e.txt");
        if (File.Exists(animE2eMarker))
        {
            var modelPath = File.ReadAllText(animE2eMarker).Trim();
            if (File.Exists(modelPath))
            {
                vm.Workspace.IsProjectExplorerVisible = false;
                vm.Workspace.IsAssetBrowserVisible = false;
                vm.Workspace.OpenConverterTab();
                await WaitRenderAsync();
                if (vm.Workspace.ActiveDocument is ModelConverterViewModel convVm)
                {
                    convVm.ModelId = "MOUNTED_TURRET";
                    convVm.DisplayName = "Mounted Turret";
                    convVm.TargetHeight = 2.0;
                    convVm.TextureSize = 512;
                    convVm.OutputDirectory = Path.Combine(outputDir, "mounted_turret_anim_e2e");
                    convVm.SourceModelPath = modelPath;
                    for (int w = 0; w < 60 && convVm.SubmeshBindings.Count == 0; w++)
                        await Task.Delay(250);
                    await WaitRenderAsync();

                    await convVm.ConvertToNmsCommand.ExecuteAsync(null);
                    await WaitRenderAsync();
                    CaptureWindow(win, Path.Combine(outputDir, "anim_e2e_01_converter_topbar.png"));

                    if (convVm.HasCompiledScene)
                    {
                        convVm.OpenInAnimationEditorCommand.Execute(null);
                        await WaitRenderAsync();
                        if (vm.Workspace.ActiveDocument is AnimationEditorViewModel animVm)
                        {
                            for (int w = 0; w < 40 && animVm.Joints.Count == 0; w++)
                                await Task.Delay(250);
                            animVm.Tracks.Clear();
                            animVm.ApplyPresetCommand.Execute("turret_sweep");
                            animVm.ApplyPresetCommand.Execute("barrel_recoil");
                            await animVm.CompileAndSaveAnimationsCommand.ExecuteAsync(null);
                            for (int w = 0; w < 40 && animVm.ExistingClips.Count == 0; w++)
                                await Task.Delay(250);
                            await Task.Delay(1200);
                            await WaitRenderAsync();
                            CaptureWindow(win, Path.Combine(outputDir, "anim_e2e_02_animation_editor.png"));
                        }
                    }
                }
            }
        }

        var customSceneMarker = Path.Combine(outputDir, "test_local_scene_preview.txt");
        if (File.Exists(customSceneMarker))
        {
            var scenePath = File.ReadAllText(customSceneMarker).Trim();
            if (File.Exists(scenePath))
            {
                var pv = new AssetPreviewViewModel();
                pv.LoadFromLocalFile(scenePath);
                var dlg = new AssetPreviewWindow(pv) { Owner = win };
                dlg.Show();
                await pv.LoadLocal3DModelAsync(scenePath, new OrionCliService());
                dlg.RefreshAfterAsyncLoad();
                await WaitRenderAsync();
                CaptureWindow(dlg, Path.Combine(outputDir, "local_scene_viewer.png"));
                dlg.Close();
            }
        }

        Application.Current.Shutdown(0);
    }

    private static async Task CapturePreviewAsync(Window owner, string outPath, Action<AssetPreviewViewModel> setup)
    {
        var pv = new AssetPreviewViewModel();
        setup(pv);
        var dlg = new AssetPreviewWindow(pv) { Owner = owner };
        dlg.Show();
        await WaitRenderAsync();
        CaptureWindow(dlg, outPath);
        dlg.Close();
    }

    private static async Task WaitRenderAsync()
    {
        await Application.Current.Dispatcher.InvokeAsync(() => { }, DispatcherPriority.Render);
        await Task.Delay(320);
    }

    private static void CaptureWindow(Window target, string outPath)
    {
        var dpi = VisualTreeHelper.GetDpi(target);
        int w = Math.Max(1, (int)(target.ActualWidth * dpi.DpiScaleX));
        int h = Math.Max(1, (int)(target.ActualHeight * dpi.DpiScaleY));
        var rtb = new RenderTargetBitmap(w, h, dpi.PixelsPerInchX, dpi.PixelsPerInchY, PixelFormats.Pbgra32);
        rtb.Render(target);
        var enc = new PngBitmapEncoder();
        enc.Frames.Add(BitmapFrame.Create(rtb));
        using var fs = File.Create(outPath);
        enc.Save(fs);
    }
}
