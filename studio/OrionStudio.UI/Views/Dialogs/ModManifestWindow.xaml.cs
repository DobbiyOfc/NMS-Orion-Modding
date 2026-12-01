using System.Windows;
using OrionStudio.Core.ViewModels;

namespace OrionStudio.UI.Views.Dialogs;

public partial class ModManifestWindow : Window
{
    private readonly ModManifestEditorViewModel _vm;

    public bool OpenRawRequested { get; private set; }
    public string? SavedManifestPath { get; private set; }

    public ModManifestWindow(ModManifestEditorViewModel vm)
    {
        InitializeComponent();
        _vm = vm;
        DataContext = vm;
    }

    private void OnSaveClick(object sender, RoutedEventArgs e)
    {
        if (_vm.HasValidationError)
        {
            MessageBox.Show(this, _vm.ValidationMessage, "Invalid Manifest", MessageBoxButton.OK, MessageBoxImage.Warning);
            return;
        }

        SavedManifestPath = _vm.Save();
        DialogResult = true;
        Close();
    }

    private void OnOpenRawClick(object sender, RoutedEventArgs e)
    {
        OpenRawRequested = true;
        DialogResult = false;
        Close();
    }

    private void OnCancelClick(object sender, RoutedEventArgs e)
    {
        DialogResult = false;
        Close();
    }
}
