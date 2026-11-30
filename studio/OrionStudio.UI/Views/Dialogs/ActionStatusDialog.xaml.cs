using System.Diagnostics;
using System.IO;
using System.Windows;
using OrionStudio.Core.Models;

namespace OrionStudio.UI.Views.Dialogs;

public partial class ActionStatusDialog : Window
{
    public ActionStatusDialog(StudioOperationState state)
    {
        InitializeComponent();
        DataContext = state;
    }

    private void OnOpenFolderClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is not StudioOperationState state || string.IsNullOrWhiteSpace(state.OutputPath))
            return;

        var target = File.Exists(state.OutputPath)
            ? Path.GetDirectoryName(state.OutputPath)
            : state.OutputPath;

        if (!string.IsNullOrWhiteSpace(target) && Directory.Exists(target))
        {
            Process.Start(new ProcessStartInfo
            {
                FileName = target,
                UseShellExecute = true
            });
        }
    }

    private void OnCloseClick(object sender, RoutedEventArgs e) => Close();
}
