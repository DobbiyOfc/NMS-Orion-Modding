using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using OrionStudio.Core.Models;
using OrionStudio.Core.ViewModels;
using OrionStudio.UI.Services;
using OrionStudio.UI.Views;

namespace OrionStudio.UI.Controls;

public static class FastPreviewBehavior
{
    private static readonly DependencyProperty PendingCtsProperty =
        DependencyProperty.RegisterAttached("PendingCts", typeof(CancellationTokenSource), typeof(FastPreviewBehavior));

    private static readonly List<WeakReference<Image>> ActiveImages = new();

    static FastPreviewBehavior()
    {
        FastPreviewService.PreviewUpdated += OnPreviewUpdated;
    }

    private static void OnPreviewUpdated(string archivePath)
    {
        Application.Current?.Dispatcher.BeginInvoke(() =>
        {
            for (int i = ActiveImages.Count - 1; i >= 0; i--)
            {
                if (!ActiveImages[i].TryGetTarget(out var img))
                {
                    ActiveImages.RemoveAt(i);
                    continue;
                }
                var item = GetAssetItem(img);
                if (item is null) continue;
                if (string.Equals(item.PreviewKey, archivePath, StringComparison.OrdinalIgnoreCase) ||
                    string.Equals(item.PrimaryPakEntry?.ArchivePath, archivePath, StringComparison.OrdinalIgnoreCase))
                {
                    var cached = FastPreviewService.TryGetCached($"{item.PreviewKind}:{item.PreviewKey}");
                    if (cached is not null)
                        img.Source = cached;
                }
            }
        });
    }

    public static readonly DependencyProperty AssetItemProperty =
        DependencyProperty.RegisterAttached(
            "AssetItem",
            typeof(AssetBrowserItem),
            typeof(FastPreviewBehavior),
            new PropertyMetadata(null, OnAssetItemChanged));

    public static AssetBrowserItem? GetAssetItem(DependencyObject obj) => (AssetBrowserItem?)obj.GetValue(AssetItemProperty);
    public static void SetAssetItem(DependencyObject obj, AssetBrowserItem? value) => obj.SetValue(AssetItemProperty, value);

    private static async void OnAssetItemChanged(DependencyObject d, DependencyPropertyChangedEventArgs e)
    {
        if (d is not Image img) return;

        if (img.GetValue(PendingCtsProperty) is CancellationTokenSource prev)
        {
            prev.Cancel();
            prev.Dispose();
            img.SetValue(PendingCtsProperty, null);
        }

        if (e.NewValue is not AssetBrowserItem item)
        {
            img.Source = null;
            return;
        }

        if (ActiveImages.Count > 120)
            ActiveImages.RemoveAll(wr => !wr.TryGetTarget(out _));

        if (!ActiveImages.Any(wr => wr.TryGetTarget(out var t) && ReferenceEquals(t, img)))
            ActiveImages.Add(new WeakReference<Image>(img));

        var cacheKey = $"{item.PreviewKind}:{item.PreviewKey}";
        var fast = FastPreviewService.TryGetCached(cacheKey);
        if (fast is not null)
        {
            img.Source = fast;
            return;
        }

        // Show instant placeholder immediately so thumbnails are NEVER blank while queued
        img.Source = FastPreviewService.GetInstantPlaceholder(item);
        var cts = new CancellationTokenSource();
        img.SetValue(PendingCtsProperty, cts);

        try
        {
            var bmp = await FastPreviewService.GetOrCreatePreviewAsync(item, cts.Token);
            if (!cts.IsCancellationRequested && ReferenceEquals(GetAssetItem(img), item))
                img.Source = bmp;
        }
        catch (OperationCanceledException)
        {
            // Recycled or scrolled out of view
        }
        catch
        {
            // Ignore non-critical preview errors
        }
    }
}

public partial class AssetBrowserPanel : UserControl
{
    public static readonly DependencyProperty GridSideTrayMaxWidthProperty =
        DependencyProperty.Register(
            nameof(GridSideTrayMaxWidth),
            typeof(double),
            typeof(AssetBrowserPanel),
            new PropertyMetadata(320.0));

    public double GridSideTrayMaxWidth
    {
        get => (double)GetValue(GridSideTrayMaxWidthProperty);
        set => SetValue(GridSideTrayMaxWidthProperty, value);
    }

    private double _savedSidebarWidth = 195;
    private WorkspaceViewModel? _hookedVm;

    public AssetBrowserPanel()
    {
        InitializeComponent();
        DataContextChanged += (_, _) => HookSidebarVisibility();
        Loaded += (_, _) =>
        {
            HookSidebarVisibility();
            if (Application.Current is App app)
            {
                var cli = app.Services.GetService(typeof(OrionStudio.Core.Services.OrionCliService)) as OrionStudio.Core.Services.OrionCliService;
                var settings = app.Services.GetService(typeof(OrionStudio.Core.Services.StudioSettingsService)) as OrionStudio.Core.Services.StudioSettingsService;
                FastPreviewService.ConfigureContext(cli, () => settings?.Current.NmsGameDir);
            }
        };
    }

    private void HookSidebarVisibility()
    {
        if (ReferenceEquals(_hookedVm, Vm)) return;
        if (_hookedVm is not null)
            _hookedVm.PropertyChanged -= OnVmPropertyChanged;
        _hookedVm = Vm;
        if (_hookedVm is not null)
            _hookedVm.PropertyChanged += OnVmPropertyChanged;
        ApplySidebarColumnWidth();
    }

    private void OnVmPropertyChanged(object? sender, System.ComponentModel.PropertyChangedEventArgs e)
    {
        if (e.PropertyName == nameof(WorkspaceViewModel.IsAssetSidebarVisible))
            Dispatcher.Invoke(ApplySidebarColumnWidth);
    }

    private void ApplySidebarColumnWidth()
    {
        if (SidebarCol is null || Vm is null) return;
        if (Vm.IsAssetSidebarVisible)
        {
            SidebarCol.Width = new GridLength(Math.Max(140, _savedSidebarWidth));
        }
        else
        {
            if (SidebarCol.Width.IsAbsolute && SidebarCol.Width.Value > 0)
                _savedSidebarWidth = SidebarCol.Width.Value;
            SidebarCol.Width = new GridLength(0);
        }
        UpdateResponsiveColumns(ActualWidth);
    }

    private void OnPanelSizeChanged(object sender, SizeChangedEventArgs e)
        => UpdateResponsiveColumns(e.NewSize.Width);

    private void UpdateResponsiveColumns(double w)
    {
        if (w <= 0) return;

        // Dynamically adapt toolbar labels when narrow
        var compact = w < 560;
        SortButton.Content = compact ? "⇅" : "⇅ Sort";
        FilterButton.Content = compact ? "▽" : "▽ Filter";

        // Dynamically adapt sidebar max width so content area always has room
        if (SidebarCol is not null && Vm?.IsAssetSidebarVisible == true)
        {
            SidebarCol.MaxWidth = Math.Max(140, w * 0.42);
            if (SidebarCol.Width.IsAbsolute && SidebarCol.Width.Value > SidebarCol.MaxWidth)
                SidebarCol.Width = new GridLength(SidebarCol.MaxWidth);
        }

        // Dynamically adapt ListView columns and Grid SideTray max width based on available content width
        var contentW = w - (Vm?.IsAssetSidebarVisible == true && SidebarCol is not null ? SidebarCol.ActualWidth : 0);
        GridSideTrayMaxWidth = Math.Max(140, contentW - 160);
        if (ContextCol is not null)
            ContextCol.Visibility = contentW >= 430 ? Visibility.Visible : Visibility.Collapsed;
        if (StatusCol is not null)
            StatusCol.Visibility = contentW >= 340 ? Visibility.Visible : Visibility.Collapsed;
        if (TypeCol is not null)
            TypeCol.Visibility = contentW >= 260 ? Visibility.Visible : Visibility.Collapsed;
    }

    private WorkspaceViewModel? Vm => DataContext as WorkspaceViewModel;

    private AssetBrowserItem? SelectedAssetItem =>
        Vm?.IsAssetGridView == true
            ? AssetGridListBox.SelectedItem as AssetBrowserItem
            : AssetListGrid.SelectedItem as AssetBrowserItem;

    private void OnNavNodeSelected(object sender, RoutedPropertyChangedEventArgs<object> e)
    {
        if (Vm is not null && e.NewValue is AssetBrowserNavNode node)
            Vm.SelectAssetNavNode(node);
    }

    private static DependencyObject? GetParentObject(DependencyObject obj)
    {
        if (obj is System.Windows.Media.Visual or System.Windows.Media.Media3D.Visual3D)
            return System.Windows.Media.VisualTreeHelper.GetParent(obj);
        return LogicalTreeHelper.GetParent(obj);
    }

    private void OnItemDoubleClick(object sender, MouseButtonEventArgs e)
    {
        if (Vm is null) return;

        AssetBrowserItem? clickedItem = null;
        if (e.OriginalSource is DependencyObject dep)
        {
            var cur = dep;
            while (cur is not null && !ReferenceEquals(cur, sender))
            {
                // Do not treat double-clicks on buttons, scrollbars, or column headers as item open
                if (cur is System.Windows.Controls.Primitives.ButtonBase ||
                    cur is System.Windows.Controls.Primitives.ScrollBar ||
                    cur is System.Windows.Controls.Primitives.DataGridColumnHeader)
                {
                    return;
                }

                if (cur is FrameworkElement fe && fe.DataContext is AssetBrowserItem ctx)
                {
                    if (ctx.IsExpandedChild)
                    {
                        Vm.DrillIntoAssetObject(ctx);
                        e.Handled = true;
                        return;
                    }
                    clickedItem ??= ctx;
                }

                if (cur is DataGridRow or ListBoxItem)
                    break;

                cur = GetParentObject(cur);
            }
        }

        var target = clickedItem ?? SelectedAssetItem;
        if (target is not null)
        {
            Vm.DrillIntoAssetObject(target);
            e.Handled = true;
        }
    }

    private void OnChildItemClick(object sender, MouseButtonEventArgs e)
    {
        if (e.ClickCount == 2 && Vm is not null && sender is FrameworkElement fe && fe.DataContext is AssetBrowserItem child)
        {
            Vm.DrillIntoAssetObject(child);
            e.Handled = true;
        }
    }

    private void OnSortButtonClick(object sender, RoutedEventArgs e)
    {
        if (SortButton.ContextMenu is { } cm)
        {
            cm.PlacementTarget = SortButton;
            cm.IsOpen = true;
        }
    }

    private void OnSortOptionClick(object sender, RoutedEventArgs e)
    {
        if (Vm is null || sender is not MenuItem mi || mi.Tag is not string tag) return;
        if (Enum.TryParse<AssetBrowserSortMode>(tag, out var mode))
            Vm.AssetSortMode = mode;
    }

    private void OnFilterButtonClick(object sender, RoutedEventArgs e)
    {
        if (FilterButton.ContextMenu is { } cm)
        {
            cm.PlacementTarget = FilterButton;
            cm.IsOpen = true;
        }
    }

    private void OnFilterOptionClick(object sender, RoutedEventArgs e)
    {
        if (Vm is null || sender is not MenuItem mi || mi.Tag is not string tag) return;
        if (Enum.TryParse<AssetBrowserFilterType>(tag, out var filter))
            Vm.AssetFilterType = filter;
    }

    private void OnImportReplaceClick(object sender, RoutedEventArgs e)
    {
        var item = SelectedAssetItem;
        var vpath = item?.PrimaryPakEntry?.ArchivePath ?? (item?.IsLocalProjectFile == false ? item?.SubPath : null);
        if (Window.GetWindow(this) is MainWindow main)
        {
            if (!string.IsNullOrWhiteSpace(vpath))
                main.OpenSmartReplaceStudio(vpath);
            else
                main.OpenAssetReplacerWindow(null);
        }
    }

    private void OnContextMenuOpened(object sender, RoutedEventArgs e)
    {
        if (sender is not ContextMenu cm) return;
        var isRecipe = SelectedAssetItem?.ReplaceRecipeId is not null;
        var vis = isRecipe ? Visibility.Visible : Visibility.Collapsed;
        foreach (var obj in cm.Items)
        {
            if (obj is FrameworkElement fe && fe.Name is "RecipeSeparator" or "EditRecipeMenuItem" or "ToggleRecipeMenuItem" or "RevertRecipeMenuItem")
                fe.Visibility = vis;
        }
    }

    private void OnContextOpenClick(object sender, RoutedEventArgs e)
    {
        if (Vm is null || SelectedAssetItem is not { } item) return;
        if (item.IsObjectGroup && item.PrimaryPakEntry is not null)
            Vm.PreviewPakFileCommand.Execute(item.PrimaryPakEntry);
        else
            Vm.DrillIntoAssetObject(item);
    }

    private void OnContextInsertClick(object sender, RoutedEventArgs e)
    {
        if (Vm is not null && SelectedAssetItem is { } item)
            Vm.InsertAssetItemToProjectCommand.Execute(item);
    }

    private void OnQuickReplaceItemClick(object sender, RoutedEventArgs e)
    {
        e.Handled = true;
        var item = (sender as FrameworkElement)?.DataContext as AssetBrowserItem ?? SelectedAssetItem;
        if (item is null) return;

        if (item.ReplaceRecipeId is not null && Vm?.ActiveProject is not null)
        {
            var recipe = new OrionStudio.Core.Services.ReplaceRecipeService()
                .LoadRecipes(Vm.ActiveProject.RootDirectory)
                .FirstOrDefault(r => r.Id.Equals(item.ReplaceRecipeId, StringComparison.OrdinalIgnoreCase));
            if (recipe is not null && Window.GetWindow(this) is MainWindow mainEdit)
            {
                mainEdit.OpenSmartReplaceStudio(recipe.TargetVPath, recipe.SourceFilePath, recipe);
                return;
            }
        }

        var vpath = item.PrimaryPakEntry?.ArchivePath ?? item.SubPath;
        if (Window.GetWindow(this) is MainWindow main && !string.IsNullOrWhiteSpace(vpath))
            main.OpenSmartReplaceStudio(vpath);
    }

    private void OnContextReplaceClick(object sender, RoutedEventArgs e)
    {
        var item = SelectedAssetItem;
        if (item is null) return;
        if (item.ReplaceRecipeId is not null)
        {
            OnContextEditRecipeClick(sender, e);
            return;
        }
        var vpath = item.PrimaryPakEntry?.ArchivePath ?? item.SubPath;
        if (Window.GetWindow(this) is MainWindow main && !string.IsNullOrWhiteSpace(vpath))
            main.OpenSmartReplaceStudio(vpath);
    }

    private void OnContextEditRecipeClick(object sender, RoutedEventArgs e)
    {
        if (Vm?.ActiveProject is null || SelectedAssetItem?.ReplaceRecipeId is not string recipeId) return;
        var recipe = new OrionStudio.Core.Services.ReplaceRecipeService()
            .LoadRecipes(Vm.ActiveProject.RootDirectory)
            .FirstOrDefault(r => r.Id.Equals(recipeId, StringComparison.OrdinalIgnoreCase));
        if (recipe is not null && Window.GetWindow(this) is MainWindow main)
            main.OpenSmartReplaceStudio(recipe.TargetVPath, recipe.SourceFilePath, recipe);
    }

    private void OnContextToggleRecipeClick(object sender, RoutedEventArgs e)
    {
        if (Vm is not null && SelectedAssetItem is { } item)
            Vm.ToggleReplaceRecipeEnabledCommand.Execute(item);
    }

    private void OnContextRevertRecipeClick(object sender, RoutedEventArgs e)
    {
        if (Vm is not null && SelectedAssetItem is { } item)
            Vm.RevertReplaceRecipeCommand.Execute(item);
    }

    private void OnAssetDropReplace(object sender, DragEventArgs e)
    {
        if (!e.Data.GetDataPresent(DataFormats.FileDrop) ||
            e.Data.GetData(DataFormats.FileDrop) is not string[] files ||
            files.Length == 0)
            return;

        var item = SelectedAssetItem;
        var vpath = item?.PrimaryPakEntry?.ArchivePath ?? item?.SubPath;
        if (string.IsNullOrWhiteSpace(vpath)) return;

        if (Window.GetWindow(this) is MainWindow main)
            main.OpenSmartReplaceStudio(vpath, files[0]);
    }

    private void OnContextCopyPathClick(object sender, RoutedEventArgs e)
    {
        if (SelectedAssetItem is { } item)
            SafeClipboard.TrySetText(string.IsNullOrWhiteSpace(item.SubPath) ? item.Name : item.SubPath);
    }
}
