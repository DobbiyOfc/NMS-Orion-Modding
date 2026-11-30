using System.IO;
using System.Windows;
using System.Windows.Controls;
using Microsoft.Win32;

namespace OrionStudio.UI.Views.Dialogs;

public sealed record OrganizedExportOptions(
    string Vpath,
    string OutputDir,
    bool Organized,
    bool CreateSubfolder,
    bool IncludeGeometry,
    bool IncludeMaterials,
    bool IncludeAnimations,
    bool ConvertDdsToPng,
    bool DecompileMxml);

public partial class ExportAssetDialog : Window
{
    private readonly string _vpath;

    public OrganizedExportOptions? ResultOptions { get; private set; }

    public ExportAssetDialog(string vpath, string? defaultDir = null)
    {
        InitializeComponent();
        _vpath = vpath;
        AssetPathText.Text = vpath;
        OutputDirBox.Text = string.IsNullOrWhiteSpace(defaultDir)
            ? Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "NMS_Exports")
            : defaultDir;
    }

    private void OnBrowseClick(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFolderDialog { Title = "Select Destination Folder" };
        if (dlg.ShowDialog(this) == true)
            OutputDirBox.Text = dlg.FolderName;
    }

    private void OnCancelClick(object sender, RoutedEventArgs e)
    {
        DialogResult = false;
        Close();
    }

    private void OnExportClick(object sender, RoutedEventArgs e)
    {
        if (string.IsNullOrWhiteSpace(OutputDirBox.Text))
            return;

        bool organized = (OrgModeBox.SelectedItem as ComboBoxItem)?.Tag?.ToString() != "pcbanks";
        ResultOptions = new OrganizedExportOptions(
            _vpath,
            OutputDirBox.Text.Trim(),
            organized,
            ChkSubfolder.IsChecked == true,
            ChkGeometry.IsChecked == true,
            ChkMaterials.IsChecked == true,
            ChkAnimations.IsChecked == true,
            ChkDdsToPng.IsChecked == true,
            ChkToMxml.IsChecked == true);
        DialogResult = true;
        Close();
    }
}
