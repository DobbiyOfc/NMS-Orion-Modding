using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using OrionStudio.Core.Services;
using OrionStudio.Core.ViewModels;

namespace OrionStudio.UI.Views.Tools;

public partial class RttiExplorerView : UserControl
{
    public RttiExplorerView() => InitializeComponent();

    private void OnFieldDoubleClick(object sender, MouseButtonEventArgs e)
    {
        if (DataContext is RttiExplorerViewModel vm && sender is DataGrid dg && dg.SelectedItem is RttiFieldModel field && !string.IsNullOrWhiteSpace(field.ClassName))
            vm.NavigateToClassCommand.Execute(field.ClassName);
    }

    private void OnParentRefDoubleClick(object sender, MouseButtonEventArgs e)
    {
        if (DataContext is RttiExplorerViewModel vm && sender is DataGrid dg && dg.SelectedItem is RttiParentRefModel pref)
            vm.NavigateToClassCommand.Execute(pref.ParentClass);
    }

    private void OnTopMbinDoubleClick(object sender, MouseButtonEventArgs e)
    {
        if (DataContext is RttiExplorerViewModel vm && sender is ListBox lb && lb.SelectedItem is string vpath)
            vm.OpenTopMbinCommand.Execute(vpath);
    }

    private void OnCopySnippetClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is RttiExplorerViewModel vm && !string.IsNullOrWhiteSpace(vm.LuauSnippetText))
            OrionStudio.UI.Services.SafeClipboard.TrySetText(vm.LuauSnippetText);
    }
}
