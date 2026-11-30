using System.Windows.Controls;
using System.Windows.Input;
using OrionStudio.Core.Services;
using OrionStudio.Core.ViewModels;

namespace OrionStudio.UI.Views.Tools;

public partial class GameResearchView : UserControl
{
    public GameResearchView() => InitializeComponent();

    private void OnItemDoubleClick(object sender, MouseButtonEventArgs e)
    {
        if (DataContext is GameResearchViewModel vm && sender is DataGrid dg && dg.SelectedItem is ResearchItemRow row && !string.IsNullOrWhiteSpace(row.IconDds))
            vm.OpenPakAssetCommand.Execute(row.IconDds);
    }

    private void OnTextHitDoubleClick(object sender, MouseButtonEventArgs e)
    {
        if (DataContext is GameResearchViewModel vm && sender is DataGrid dg && dg.SelectedItem is SearchTextHitRow hit)
            vm.OpenPakAssetCommand.Execute(hit.VPath);
    }

    private void OnDdsItemDoubleClick(object sender, MouseButtonEventArgs e)
    {
        if (DataContext is GameResearchViewModel vm && sender is ListBox lb && lb.SelectedItem is SearchDdsItemRow item)
            vm.OpenPakAssetCommand.Execute(item.VPath);
    }
}
