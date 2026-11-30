using System.Windows;
using Microsoft.Win32;
using OrionStudio.Core.Models;
using OrionStudio.Core.Plugins;

namespace OrionStudio.UI.Views.Dialogs;

public partial class PluginInstallWizardDialog : Window
{
    private readonly PluginEntry _plugin;
    private readonly string _nmsGameDir;
    private readonly CommunityPluginInstallerService _installer = new();

    public bool DidInstall { get; private set; }

    public PluginInstallWizardDialog(PluginEntry plugin, string nmsGameDir)
    {
        InitializeComponent();
        _plugin = plugin;
        _nmsGameDir = nmsGameDir;
        Title = $"Install {plugin.Name}";
        PluginTitleText.Text = plugin.Name;
        PluginDescText.Text = plugin.Description;
        RefreshPrereqs();
    }

    private void RefreshPrereqs()
    {
        PrereqsList.ItemsSource = _installer.CheckPrerequisites(_plugin.Id);
    }

    private void AppendLog(string msg)
    {
        Dispatcher.Invoke(() =>
        {
            LogBox.AppendText($"\n{msg}");
            LogBox.ScrollToEnd();
        });
    }

    private async void OnAutoInstallClick(object sender, RoutedEventArgs e)
    {
        AutoInstallBtn.IsEnabled = false;
        LogBox.Text = $"Starting automatic install for {_plugin.Name}...";
        try
        {
            var (ok, msg) = await _installer.AutoDownloadFromGitHubAsync(
                _plugin.Id, _plugin.RepoUrl, _nmsGameDir, AppendLog);
            AppendLog(ok ? $"✓ SUCCESS: {msg}" : $"✗ ERROR: {msg}");
            if (ok) DidInstall = true;
            RefreshPrereqs();
        }
        catch (Exception ex)
        {
            AppendLog($"✗ ERROR: {ex.Message}");
        }
        finally
        {
            AutoInstallBtn.IsEnabled = true;
        }
    }

    private void OnOpenGitHubClick(object sender, RoutedEventArgs e)
    {
        if (!string.IsNullOrWhiteSpace(_plugin.RepoUrl))
            System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(_plugin.RepoUrl) { UseShellExecute = true });
    }

    private async void OnSelectZipClick(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFileDialog
        {
            Title = $"Select {_plugin.Name} Release .ZIP",
            Filter = "ZIP Archive (*.zip)|*.zip|All Files (*.*)|*.*"
        };
        if (dlg.ShowDialog() != true) return;

        LogBox.Text = $"Installing {_plugin.Name} from {dlg.FileName}...";
        var (ok, msg) = await _installer.InstallManualZipAsync(_plugin.Id, dlg.FileName, _plugin.RepoUrl, _nmsGameDir, AppendLog);
        AppendLog(ok ? $"✓ SUCCESS: {msg}" : $"✗ ERROR: {msg}");
        if (ok) DidInstall = true;
        RefreshPrereqs();
    }

    private async void OnLinkFolderClick(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFolderDialog { Title = $"Select Existing {_plugin.Name} Folder" };
        if (dlg.ShowDialog() != true) return;

        LogBox.Text = $"Linking {_plugin.Name} -> {dlg.FolderName}...";
        var (ok, msg) = await _installer.LinkExistingFolderAsync(_plugin.Id, dlg.FolderName, _plugin.RepoUrl, _nmsGameDir, AppendLog);
        AppendLog(ok ? $"✓ SUCCESS: {msg}" : $"✗ ERROR: {msg}");
        if (ok) DidInstall = true;
        RefreshPrereqs();
    }

    private void OnCloseClick(object sender, RoutedEventArgs e)
    {
        DialogResult = DidInstall;
        Close();
    }
}
