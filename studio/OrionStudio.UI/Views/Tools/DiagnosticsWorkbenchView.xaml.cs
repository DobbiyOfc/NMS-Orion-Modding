using System.Windows.Controls;
using System.Windows.Input;
using OrionStudio.Core.Services;
using OrionStudio.Core.ViewModels;

namespace OrionStudio.UI.Views.Tools;

public partial class DiagnosticsWorkbenchView : UserControl
{
    public DiagnosticsWorkbenchView() => InitializeComponent();

    private void OnConflictOwnerDoubleClick(object sender, MouseButtonEventArgs e)
    {
        if (DataContext is DiagnosticsWorkbenchViewModel vm && sender is ListBox lb && lb.SelectedItem is ConflictModOwner owner)
            vm.OpenConflictDiffCommand.Execute(owner);
    }

    private void OnOodItemDoubleClick(object sender, MouseButtonEventArgs e)
    {
        if (DataContext is DiagnosticsWorkbenchViewModel vm)
            vm.OpenSelectedOodDiffCommand.Execute(null);
    }
}
