using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using Microsoft.Win32;
using OrionStudio.Core.Models;
using OrionStudio.Core.ViewModels;

namespace OrionStudio.UI.Views;

public partial class BackstageView : UserControl
{
    public BackstageView() => InitializeComponent();

    private async void OnRecentCardClick(object sender, MouseButtonEventArgs e)
    {
        if (DataContext is BackstageViewModel vm && sender is FrameworkElement fe && fe.DataContext is RecentProjectEntry entry)
            await vm.OpenRecentProjectCommand.ExecuteAsync(entry);
    }

    private async void OnOpenExistingClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is not BackstageViewModel vm) return;
        var dlg = new OpenFolderDialog
        {
            Title = "Open Any Mod Folder (Orion / EXML / MBIN / AMUMSS / NMS.py)"
        };
        if (dlg.ShowDialog() == true)
            await vm.OpenProjectPathAsync(dlg.FolderName);
    }

    private async void OnOpenOrionModClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is not BackstageViewModel vm) return;
        var dlg = new OpenFileDialog
        {
            Filter = "Orion Mod Packages|*.orionmod|All Files|*.*",
            Title = "Open / Unpack .orionmod Package for Editing"
        };
        if (dlg.ShowDialog() != true) return;
        try
        {
            await vm.OpenProjectPathAsync(dlg.FileName);
        }
        catch (Exception ex)
        {
            MessageBox.Show(Window.GetWindow(this), ex.Message, "Cannot Open .orionmod", MessageBoxButton.OK, MessageBoxImage.Warning);
        }
    }

    private async void OnImportModFolderClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is not BackstageViewModel vm) return;
        var dlg = new OpenFolderDialog
        {
            Title = "Import Existing Mod Folder (AMUMSS / NMS.py / Orion)"
        };
        if (dlg.ShowDialog() == true)
            await vm.OpenProjectPathAsync(dlg.FolderName);
    }

    private void OnImportCustomPluginClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is not BackstageViewModel vm) return;
        var dlg = new OpenFolderDialog
        {
            Title = "Select Community Plugin Folder (containing orion_plugin.json)"
        };
        if (dlg.ShowDialog() != true) return;
        var svc = new OrionStudio.Core.Plugins.DynamicCommunityPluginService();
        var (ok, msg, _) = svc.ImportPluginFolder(dlg.FolderName);
        vm.RefreshPlugins();
        vm.StatusMessage = ok ? $"✓ {msg}" : $"✗ {msg}";
    }

    private void OnCreateCustomPluginTemplateClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is not BackstageViewModel vm) return;
        var dlg = new OpenFolderDialog
        {
            Title = "Select Folder to Create Starter orion_plugin.json"
        };
        if (dlg.ShowDialog() != true) return;
        var svc = new OrionStudio.Core.Plugins.DynamicCommunityPluginService();
        var outPath = svc.ScaffoldStarterPlugin(dlg.FolderName);
        vm.StatusMessage = $"✓ Created starter plugin manifest: {outPath}";
        System.Diagnostics.Process.Start("explorer.exe", $"/select,\"{outPath}\"");
    }

    private void OnOpenPluginFolderClick(object sender, RoutedEventArgs e)
    {
        if (sender is FrameworkElement fe && fe.DataContext is PluginEntry plugin &&
            !string.IsNullOrWhiteSpace(plugin.InstallFolder) && System.IO.Directory.Exists(plugin.InstallFolder))
        {
            System.Diagnostics.Process.Start("explorer.exe", plugin.InstallFolder);
        }
    }

    private void OnInstallCommunityPluginClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is not BackstageViewModel vm) return;
        if (sender is not FrameworkElement fe || fe.DataContext is not PluginEntry plugin) return;
        var dlg = new OrionStudio.UI.Views.Dialogs.PluginInstallWizardDialog(plugin, vm.NmsGameDir)
        {
            Owner = Window.GetWindow(this)
        };
        if (dlg.ShowDialog() == true)
        {
            plugin.IsInstalled = true;
            plugin.IsEnabled = true;
            vm.RefreshPlugins();
        }
    }

    private void OnCopyMcpJsonClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is not BackstageViewModel vm) return;
        vm.McpStatusMessage = OrionStudio.UI.Services.SafeClipboard.TrySetText(vm.McpGeneratedJson)
            ? "Copied MCP JSON config to clipboard!"
            : "Clipboard busy — please try again.";
    }

    private void OnBrowseNmsDirClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is not BackstageViewModel vm) return;
        var dlg = new OpenFolderDialog
        {
            Title = "Select No Man's Sky Installation Folder"
        };
        if (dlg.ShowDialog() == true)
            vm.NmsGameDir = dlg.FolderName;
    }

    private void OnBrowsePreviewCacheDirClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is not BackstageViewModel vm) return;
        var dlg = new OpenFolderDialog { Title = "Select Preview Cache Storage Folder" };
        if (dlg.ShowDialog() == true)
        {
            vm.PreviewCacheDir = dlg.FolderName;
            OrionStudio.UI.Services.FastPreviewService.SetCacheRoot(dlg.FolderName);
        }
    }

    private void OnOpenPreviewCacheFolderClick(object sender, RoutedEventArgs e)
    {
        var dir = (DataContext as BackstageViewModel)?.PreviewCacheDir;
        if (string.IsNullOrWhiteSpace(dir))
            dir = OrionStudio.UI.Services.FastPreviewService.CacheRoot;
        System.IO.Directory.CreateDirectory(dir);
        System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo
        {
            FileName = dir,
            UseShellExecute = true
        });
    }

    private void OnBrowseSdkDirClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is not BackstageViewModel vm) return;
        var dlg = new OpenFolderDialog
        {
            Title = "Select Orion SDK Folder (Optional)"
        };
        if (dlg.ShowDialog() == true)
            vm.OrionSdkRoot = dlg.FolderName;
    }
}
