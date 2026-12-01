using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Media.Media3D;
using HelixToolkit.Wpf;
using ICSharpCode.AvalonEdit;
using Microsoft.Win32;
using OrionStudio.Core.Models;
using OrionStudio.Core.Services;
using OrionStudio.Core.ViewModels;

namespace OrionStudio.UI.Views;

public partial class WorkspaceView : UserControl
{
    private GridLength _savedBottomPanelHeight = new(170);
    private WorkspaceViewModel? _boundVm;

    public WorkspaceView()
    {
        InitializeComponent();
        DataContextChanged += OnWorkspaceDataContextChanged;
        PreviewKeyDown += OnWorkspacePreviewKeyDown;
    }

    private void OnWorkspacePreviewKeyDown(object sender, KeyEventArgs e)
    {
        if (e.Key == Key.D &&
            (Keyboard.Modifiers & (ModifierKeys.Control | ModifierKeys.Shift)) == (ModifierKeys.Control | ModifierKeys.Shift) &&
            DataContext is WorkspaceViewModel vm)
        {
            vm.ToggleDeveloperModeCommand.Execute(null);
            if (vm.IsDeveloperMode)
            {
                vm.IsBottomPanelVisible = true;
                vm.ActiveOutputTabIndex = 4;
            }
            e.Handled = true;
        }
    }

    private void OnWorkspaceDataContextChanged(object sender, DependencyPropertyChangedEventArgs e)
    {
        if (_boundVm is not null)
        {
            _boundVm.PropertyChanged -= OnWorkspaceVmPropertyChanged;
            _boundVm.FilteredDevConsoleLines.CollectionChanged -= OnDevConsoleLinesChanged;
        }
        _boundVm = e.NewValue as WorkspaceViewModel;
        if (_boundVm is not null)
        {
            _boundVm.PropertyChanged += OnWorkspaceVmPropertyChanged;
            _boundVm.FilteredDevConsoleLines.CollectionChanged += OnDevConsoleLinesChanged;
            ApplyBottomPanelRowHeight(_boundVm.IsBottomPanelVisible);
        }
    }

    private void OnDevConsoleLinesChanged(object? sender, System.Collections.Specialized.NotifyCollectionChangedEventArgs e)
    {
        if (_boundVm is not null && _boundVm.DevAutoScroll && DevConsoleListBox is not null && DevConsoleListBox.Items.Count > 0)
        {
            DevConsoleListBox.ScrollIntoView(DevConsoleListBox.Items[^1]);
        }
    }

    private void OnWorkspaceVmPropertyChanged(object? sender, System.ComponentModel.PropertyChangedEventArgs e)
    {
        if (e.PropertyName == nameof(WorkspaceViewModel.IsBottomPanelVisible) && _boundVm is not null)
            ApplyBottomPanelRowHeight(_boundVm.IsBottomPanelVisible);
    }

    private void ApplyBottomPanelRowHeight(bool isVisible)
    {
        if (BottomPanelRow is null) return;
        if (!isVisible)
        {
            if (BottomPanelRow.Height.Value > 40)
                _savedBottomPanelHeight = BottomPanelRow.Height;
            BottomPanelRow.Height = new GridLength(28);
        }
        else
        {
            BottomPanelRow.Height = _savedBottomPanelHeight.Value > 40
                ? _savedBottomPanelHeight
                : new GridLength(170);
        }
    }

    private void OnProjectTreeDoubleClick(object sender, MouseButtonEventArgs e)
    {
        if (DataContext is WorkspaceViewModel vm && sender is TreeView tv && tv.SelectedItem is ProjectTreeNode node)
            vm.OpenProjectNode(node);
    }

    private void OnWorkspaceAssetDoubleClick(object sender, MouseButtonEventArgs e)
    {
        if (DataContext is WorkspaceViewModel vm && sender is ListBox lb && lb.SelectedItem is OrionStudio.Core.Models.ModWorkspaceAssetItem item)
            vm.OpenWorkspaceAssetCommand.Execute(item);
    }

    private void OnWorkspaceTreeDoubleClick(object sender, MouseButtonEventArgs e)
    {
        if (DataContext is WorkspaceViewModel vm && sender is TreeView tv && tv.SelectedItem is ModWorkspaceNode node && node.Item is not null)
            vm.OpenWorkspaceAssetCommand.Execute(node.Item);
    }

    private void OnWorkspaceOpenClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is WorkspaceViewModel vm && WorkspaceTreeView?.SelectedItem is ModWorkspaceNode node && node.Item is not null)
            vm.OpenWorkspaceAssetCommand.Execute(node.Item);
    }

    private void OnWorkspaceCopyVPathClick(object sender, RoutedEventArgs e)
    {
        if (WorkspaceTreeView?.SelectedItem is ModWorkspaceNode node && !string.IsNullOrEmpty(node.VPath))
            OrionStudio.UI.Services.SafeClipboard.TrySetText(node.VPath);
    }

    private void OnPakFolderRightClick(object sender, MouseButtonEventArgs e)
    {
        if (e.OriginalSource is DependencyObject dep)
        {
            var tvi = FindVisualParent<TreeViewItem>(dep);
            if (tvi is not null)
            {
                tvi.IsSelected = true;
                tvi.Focus();
            }
        }
    }

    private PakFolderNode? GetSelectedPakFolder()
    {
        return PakFoldersTreeView?.SelectedItem as PakFolderNode;
    }

    private void OnPakFolderAddRecursiveClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is WorkspaceViewModel vm && GetSelectedPakFolder() is PakFolderNode node)
            _ = vm.AddPakFolderToProjectAsync(node.Prefix, recursive: true);
    }

    private void OnPakFolderAddFlatClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is WorkspaceViewModel vm && GetSelectedPakFolder() is PakFolderNode node)
            _ = vm.AddPakFolderToProjectAsync(node.Prefix, recursive: false);
    }

    private void OnPakFolderExpandAllClick(object sender, RoutedEventArgs e)
    {
        if (GetSelectedPakFolder() is PakFolderNode node)
            node.SetExpandedRecursive(true);
    }

    private void OnPakFolderCollapseAllClick(object sender, RoutedEventArgs e)
    {
        if (GetSelectedPakFolder() is PakFolderNode node)
            node.SetExpandedRecursive(false);
    }

    private void OnPakFolderCopyPathClick(object sender, RoutedEventArgs e)
    {
        if (GetSelectedPakFolder() is PakFolderNode node)
            OrionStudio.UI.Services.SafeClipboard.TrySetText(node.Prefix);
    }

    private void OnProjectTreeSelectedItemChanged(object sender, RoutedPropertyChangedEventArgs<object> e)
    {
        if (DataContext is WorkspaceViewModel vm && e.NewValue is ProjectTreeNode node)
            vm.SelectProjectNode(node);
    }

    private void OnCopySelectedVPathClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is WorkspaceViewModel vm && !string.IsNullOrWhiteSpace(vm.SelectedFileInfo.NmsVPath))
            OrionStudio.UI.Services.SafeClipboard.TrySetText(vm.SelectedFileInfo.NmsVPath);
    }

    private void OnOpenConverterClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is WorkspaceViewModel vm)
            vm.OpenConverterTab();
    }

    private void OnPakFolderSelected(object sender, RoutedPropertyChangedEventArgs<object> e)
    {
        if (DataContext is WorkspaceViewModel vm && e.NewValue is PakFolderNode node)
            vm.NavigatePakPrefix(node.Prefix);
    }

    private void OnCopyPakBreadcrumbClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is WorkspaceViewModel vm)
            OrionStudio.UI.Services.SafeClipboard.TrySetText(string.IsNullOrWhiteSpace(vm.SelectedPakPrefix) ? "PCBANKS/" : vm.SelectedPakPrefix);
    }

    private void OnPakFileDoubleClick(object sender, MouseButtonEventArgs e)
    {
        if (DataContext is WorkspaceViewModel vm && sender is DataGrid dg && dg.SelectedItem is PakFileEntry entry)
            vm.PreviewPakFileCommand.Execute(entry);
    }

    private void OnAddCheckedPakClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is not WorkspaceViewModel vm) return;
        var checkedItems = vm.FilteredPakFiles.Where(f => f.IsChecked).ToList();
        vm.AddPakEntriesToProjectCommand.Execute(checkedItems);
    }

    private void OnApiItemDoubleClick(object sender, MouseButtonEventArgs e)
    {
        if (DataContext is WorkspaceViewModel vm && sender is ListBox lb && lb.SelectedItem is ApiNamespaceItem item)
            vm.InsertApiSnippetCommand.Execute(item);
    }

    private void OnBrowse3DModelClick(object sender, RoutedEventArgs e)
    {
        if (sender is FrameworkElement fe && fe.DataContext is ModelConverterViewModel convVm)
        {
            var dlg = new OpenFileDialog
            {
                Filter = "3D Models|*.glb;*.gltf;*.fbx;*.obj;*.stl;*.zip|All Files|*.*",
                Title = "Select 3D Model to Convert to NMS 1:1"
            };
            if (dlg.ShowDialog() == true)
            {
                convVm.SourceModelPath = dlg.FileName;
                var stem = System.IO.Path.GetFileNameWithoutExtension(dlg.FileName).ToUpperInvariant().Replace(' ', '_');
                if (convVm.ModelId == "CUSTOM_MODEL" || string.IsNullOrWhiteSpace(convVm.ModelId))
                    convVm.ModelId = stem;
                if (convVm.DisplayName == "Custom Orion Model" || string.IsNullOrWhiteSpace(convVm.DisplayName))
                    convVm.DisplayName = System.IO.Path.GetFileNameWithoutExtension(dlg.FileName);
            }
        }
    }

    private void OnBrowseDiffuseTexClick(object sender, RoutedEventArgs e)
    {
        if (sender is FrameworkElement fe && fe.DataContext is ModelConverterViewModel convVm)
        {
            var dlg = new OpenFileDialog { Filter = "Images|*.png;*.jpg;*.jpeg;*.tga;*.bmp;*.webp;*.dds|All Files|*.*", Title = "Select Diffuse / Albedo Texture" };
            if (dlg.ShowDialog() == true) convVm.DiffuseTexturePath = dlg.FileName;
        }
    }

    private void OnBrowseNormalTexClick(object sender, RoutedEventArgs e)
    {
        if (sender is FrameworkElement fe && fe.DataContext is ModelConverterViewModel convVm)
        {
            var dlg = new OpenFileDialog { Filter = "Images|*.png;*.jpg;*.jpeg;*.tga;*.bmp;*.webp;*.dds|All Files|*.*", Title = "Select Normal Map Texture" };
            if (dlg.ShowDialog() == true) convVm.NormalTexturePath = dlg.FileName;
        }
    }

    private void OnBrowseMasksTexClick(object sender, RoutedEventArgs e)
    {
        if (sender is FrameworkElement fe && fe.DataContext is ModelConverterViewModel convVm)
        {
            var dlg = new OpenFileDialog { Filter = "Images|*.png;*.jpg;*.jpeg;*.tga;*.bmp;*.webp;*.dds|All Files|*.*", Title = "Select Masks / Roughness Texture" };
            if (dlg.ShowDialog() == true) convVm.MasksTexturePath = dlg.FileName;
        }
    }

    private void OnBrowseTexturesDirClick(object sender, RoutedEventArgs e)
    {
        if (sender is FrameworkElement fe && fe.DataContext is ModelConverterViewModel convVm)
        {
            var dlg = new OpenFolderDialog { Title = "Select Folder Containing PBR Textures" };
            if (dlg.ShowDialog() == true) convVm.TexturesDirectory = dlg.FolderName;
        }
    }

    private async void OnNewFileClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is not WorkspaceViewModel vm) return;
        if (vm.ActiveProject is null)
        {
            MessageBox.Show("Open or create a project first before creating a new script file.", "New File", MessageBoxButton.OK, MessageBoxImage.Information);
            return;
        }
        var ext = vm.GetPrimaryFileExtension();
        var defaultDir = vm.GetDefaultNewFileDirectory();
        System.IO.Directory.CreateDirectory(defaultDir);
        var filter = ext switch
        {
            ".py" => "Python Mod Script (*.py)|*.py|All Files (*.*)|*.*",
            ".cs" => "C# Mod Script (*.cs)|*.cs|All Files (*.*)|*.*",
            ".lua" => "AMUMSS Lua Script (*.lua)|*.lua|All Files (*.*)|*.*",
            _ => "Luau Script (*.luau)|*.luau|Python Script (*.py)|*.py|C# Script (*.cs)|*.cs|Lua Script (*.lua)|*.lua|All Files (*.*)|*.*"
        };
        var dlg = new SaveFileDialog
        {
            Title = $"Create New File ({vm.ActiveBackendLabel})",
            InitialDirectory = defaultDir,
            Filter = filter,
            FileName = $"new_module{ext}"
        };
        if (dlg.ShowDialog() == true)
            await vm.CreateNewSourceFileAsync(dlg.FileName);
    }

    private void OnSetPyMhfModsFolderClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is not WorkspaceViewModel vm) return;
        var dlg = new OpenFolderDialog
        {
            Title = "Select pyMHF / NMS.py Mods Folder",
            InitialDirectory = vm.GetPyMhfModsFolder()
        };
        if (dlg.ShowDialog() == true)
            vm.SetPyMhfModsFolder(dlg.FolderName);
    }

    private void OnProjectTreeKeyDown(object sender, KeyEventArgs e)
    {
        if (e.Key == Key.F2)
        {
            RenameSelectedProjectNode();
            e.Handled = true;
        }
    }

    private void OnCtxRenameNodeClick(object sender, RoutedEventArgs e) => RenameSelectedProjectNode();

    private void RenameSelectedProjectNode()
    {
        if (DataContext is not WorkspaceViewModel vm) return;
        var node = GetSelectedProjectNode();
        if (node is null || string.IsNullOrWhiteSpace(node.FullPath)) return;
        var currentName = System.IO.Path.GetFileName(node.FullPath.TrimEnd('\\', '/'));
        if (string.IsNullOrWhiteSpace(currentName)) return;

        var isFolder = System.IO.Directory.Exists(node.FullPath);
        var prompt = new Window
        {
            Title = isFolder ? "Rename Folder" : "Rename File",
            Width = 380,
            Height = 148,
            WindowStartupLocation = WindowStartupLocation.CenterOwner,
            Owner = Window.GetWindow(this),
            ResizeMode = ResizeMode.NoResize,
            Background = new SolidColorBrush(Color.FromRgb(0x14, 0x16, 0x1B)),
            Foreground = Brushes.White
        };

        var root = new StackPanel { Margin = new Thickness(16) };
        root.Children.Add(new TextBlock
        {
            Text = isFolder ? "New folder name:" : "New file name:",
            FontSize = 11.5,
            Foreground = new SolidColorBrush(Color.FromRgb(0x94, 0xA3, 0xB8)),
            Margin = new Thickness(0, 0, 0, 6)
        });

        var box = new TextBox
        {
            Text = currentName,
            Background = new SolidColorBrush(Color.FromRgb(0x1B, 0x1E, 0x26)),
            Foreground = Brushes.White,
            CaretBrush = Brushes.White,
            BorderBrush = new SolidColorBrush(Color.FromRgb(0x38, 0xBD, 0xF8)),
            BorderThickness = new Thickness(1),
            Padding = new Thickness(8, 5, 8, 5),
            FontFamily = new FontFamily("Cascadia Code, Consolas"),
            FontSize = 12
        };
        root.Children.Add(box);

        var btns = new StackPanel { Orientation = Orientation.Horizontal, HorizontalAlignment = HorizontalAlignment.Right, Margin = new Thickness(0, 12, 0, 0) };
        var cancelBtn = new Button { Content = "Cancel", Width = 76, Padding = new Thickness(8, 4, 8, 4), Margin = new Thickness(0, 0, 8, 0), IsCancel = true };
        var okBtn = new Button { Content = "Rename", Width = 84, Padding = new Thickness(8, 4, 8, 4), IsDefault = true, Background = new SolidColorBrush(Color.FromRgb(0x25, 0x63, 0xEB)), Foreground = Brushes.White, BorderThickness = new Thickness(0) };
        okBtn.Click += (_, _) => prompt.DialogResult = true;
        btns.Children.Add(cancelBtn);
        btns.Children.Add(okBtn);
        root.Children.Add(btns);
        prompt.Content = root;

        prompt.Loaded += (_, _) =>
        {
            box.Focus();
            var dotIdx = !isFolder ? currentName.IndexOf('.') : -1;
            if (dotIdx > 0) box.Select(0, dotIdx);
            else box.SelectAll();
        };

        if (prompt.ShowDialog() == true && !string.IsNullOrWhiteSpace(box.Text))
            vm.RenameProjectNode(node, box.Text.Trim());
    }

    private ProjectTreeNode? GetSelectedProjectNode()
        => ProjectTreeView.SelectedItem as ProjectTreeNode;

    private async void OnCreateNewMbinClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is not WorkspaceViewModel vm) return;
        var templates = new[]
        {
            "cGcProductTable", "cGcTechnologyTable", "cTkMaterialData", "cTkSceneNodeData",
            "cTkAnimMetadata", "cGcBaseBuildingTable", "cGcGenericMissionSequence", "cGcCustomisationDescriptorGroups"
        };
        var choice = templates[0];
        var dlg = new SaveFileDialog
        {
            Title = "Create New NMS .MBIN (from Schema Template)",
            Filter = "Product Table (cGcProductTable)|*.MBIN|Technology Table (cGcTechnologyTable)|*.MBIN|Material (cTkMaterialData)|*.MBIN|Scene (cTkSceneNodeData)|*.MBIN|Animation (cTkAnimMetadata)|*.MBIN|Base Building (cGcBaseBuildingTable)|*.MBIN",
            FileName = "CUSTOM_TABLE.MBIN"
        };
        if (dlg.ShowDialog() == true)
        {
            var idx = Math.Clamp(dlg.FilterIndex - 1, 0, templates.Length - 1);
            choice = templates[idx];
            await vm.CreateNewMbinFromTemplateAsync(choice, System.IO.Path.GetFileName(dlg.FileName));
        }
    }

    private async void OnImportTextureClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is not WorkspaceViewModel vm) return;
        var dlg = new OpenFileDialog
        {
            Title = "Import Texture (Auto-Convert to NMS .DDS)",
            Filter = "Diffuse / Albedo (DXT1)|*.png;*.jpg;*.jpeg;*.tga;*.bmp;*.webp|Normal Map (ATI2)|*.png;*.jpg;*.jpeg;*.tga;*.bmp;*.webp|UI Icon (BGRA8)|*.png;*.jpg;*.jpeg;*.tga;*.bmp;*.webp"
        };
        if (dlg.ShowDialog() == true)
        {
            var kind = dlg.FilterIndex switch { 2 => "normal", 3 => "icon", _ => "diffuse" };
            var size = dlg.FilterIndex == 3 ? 256 : 1024;
            await vm.ImportTextureToProjectAsync(dlg.FileName, kind, size);
        }
    }

    private void OnCtxPreviewAssetClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is WorkspaceViewModel vm && GetSelectedProjectNode() is { IsFolder: false } node)
            vm.PreviewLocalFile(node.FullPath);
    }

    private void OnPreviewConverterModelClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is WorkspaceViewModel vm && sender is FrameworkElement fe && fe.DataContext is ModelConverterViewModel convVm &&
            !string.IsNullOrWhiteSpace(convVm.SourceModelPath) && System.IO.File.Exists(convVm.SourceModelPath))
        {
            vm.PreviewLocalFile(convVm.SourceModelPath);
        }
    }

    private void OnOpenConverterPreviewSheetClick(object sender, RoutedEventArgs e)
    {
        if (sender is FrameworkElement fe && fe.DataContext is ModelConverterViewModel convVm &&
            !string.IsNullOrWhiteSpace(convVm.PreviewSheetPath) && System.IO.File.Exists(convVm.PreviewSheetPath))
        {
            System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(convVm.PreviewSheetPath) { UseShellExecute = true });
        }
    }

    private void OnAttachAnimFileClick(object sender, RoutedEventArgs e)
    {
        if (sender is FrameworkElement fe && fe.DataContext is ModelConverterViewModel convVm)
        {
            var dlg = new Microsoft.Win32.OpenFileDialog
            {
                Title = "Attach External Animation (.FBX / .GLB / .GLTF)",
                Filter = "3D Animation Files (*.fbx;*.glb;*.gltf)|*.fbx;*.glb;*.gltf|All Files (*.*)|*.*",
                Multiselect = true
            };
            if (dlg.ShowDialog() == true)
            {
                foreach (var fp in dlg.FileNames)
                {
                    if (!convVm.AttachedAnimFiles.Contains(fp))
                        convVm.AttachedAnimFiles.Add(fp);
                }
            }
        }
    }

    private async void OnAttachAnimToCompiledSceneClick(object sender, RoutedEventArgs e)
    {
        if (sender is FrameworkElement fe && fe.DataContext is ModelConverterViewModel convVm && convVm.HasCompiledScene)
        {
            var dlg = new Microsoft.Win32.OpenFileDialog
            {
                Title = "Attach Animation to Compiled .SCENE.MBIN",
                Filter = "Animation Files (*.fbx;*.glb;*.gltf;*.mbin)|*.fbx;*.glb;*.gltf;*.mbin|All Files (*.*)|*.*"
            };
            if (dlg.ShowDialog() == true)
                await convVm.AttachAnimToCompiledSceneAsync(dlg.FileName);
        }
    }

    private void OnConverterModelDrop(object sender, DragEventArgs e)
    {
        if (sender is not FrameworkElement fe || fe.DataContext is not ModelConverterViewModel convVm) return;
        if (!e.Data.GetDataPresent(DataFormats.FileDrop)) return;
        if (e.Data.GetData(DataFormats.FileDrop) is not string[] files || files.Length == 0) return;

        foreach (var path in files)
        {
            if (System.IO.Directory.Exists(path))
            {
                convVm.TexturesDirectory = path;
                continue;
            }
            var ext = System.IO.Path.GetExtension(path).ToLowerInvariant();
            if (ext is ".glb" or ".gltf" or ".fbx" or ".obj" or ".stl" or ".zip")
                convVm.SourceModelPath = path;
            else if (ext is ".png" or ".jpg" or ".jpeg" or ".tga")
                convVm.DiffuseTexturePath = path;
        }
    }

    private static HelixViewport3D? FindConverterViewport(object sender)
    {
        if (sender is not DependencyObject d) return null;
        DependencyObject? cur = d;
        while (cur is not null)
        {
            if (cur is Grid g)
            {
                var vp = g.Children.OfType<HelixViewport3D>().FirstOrDefault();
                if (vp is not null) return vp;
            }
            cur = VisualTreeHelper.GetParent(cur);
        }
        return null;
    }

    private void OnConverterCameraFitClick(object sender, RoutedEventArgs e)
        => FindConverterViewport(sender)?.ZoomExtents(180);

    private void OnConverterCameraFrontClick(object sender, RoutedEventArgs e)
    {
        var vp = FindConverterViewport(sender);
        if (vp?.Camera is PerspectiveCamera cam)
        {
            cam.Position = new Point3D(4.2, 1.6, 0.0);
            cam.LookDirection = new Vector3D(-4.2, -0.4, 0.0);
            cam.UpDirection = new Vector3D(0, 1, 0);
            vp.ZoomExtents(180);
        }
    }

    private void OnConverterCameraTopClick(object sender, RoutedEventArgs e)
    {
        var vp = FindConverterViewport(sender);
        if (vp?.Camera is PerspectiveCamera cam)
        {
            cam.Position = new Point3D(0.0, 5.5, 0.01);
            cam.LookDirection = new Vector3D(0.0, -5.5, -0.01);
            cam.UpDirection = new Vector3D(0, 0, -1);
            vp.ZoomExtents(180);
        }
    }

    private readonly AssetInspectorService _localInspector = new();
    private CancellationTokenSource? _converterPreviewCts;
    private bool _suppressViewportReload;
    private string? _lastAutoTexModelPath;
    private string? _lastAutoDiffuse;
    private string? _lastAutoNormal;
    private string? _lastAutoMasks;

    private void OnConverterViewportLoaded(object sender, RoutedEventArgs e)
    {
        if (sender is not HelixViewport3D vp || vp.DataContext is not ModelConverterViewModel convVm) return;
        _ = RenderConverterModelIntoViewportAsync(vp, convVm);
        convVm.PropertyChanged += (_, args) =>
        {
            if (_suppressViewportReload) return;
            if (args.PropertyName is nameof(ModelConverterViewModel.SourceModelPath)
                or nameof(ModelConverterViewModel.DiffuseTexturePath)
                or nameof(ModelConverterViewModel.TargetHeight)
                or nameof(ModelConverterViewModel.RotateXDeg)
                or nameof(ModelConverterViewModel.RotateYDeg))
            {
                Dispatcher.Invoke(() => _ = RenderConverterModelIntoViewportAsync(vp, convVm));
            }
        };
    }

    private async Task RenderConverterModelIntoViewportAsync(HelixViewport3D vp, ModelConverterViewModel convVm)
    {
        var hostVisual = vp.Children.OfType<ModelVisual3D>().LastOrDefault();
        if (hostVisual is null) return;

        if (string.IsNullOrWhiteSpace(convVm.SourceModelPath) || !System.IO.File.Exists(convVm.SourceModelPath))
        {
            var mb = new MeshBuilder(false, false);
            mb.AddBox(new Point3D(0, 0.725, 0), 1.0, 1.45, 1.0);
            var mat = new DiffuseMaterial(new SolidColorBrush(Color.FromArgb(140, 59, 130, 246)));
            hostVisual.Content = new GeometryModel3D(mb.ToMesh(), mat) { BackMaterial = mat };
            return;
        }

        _converterPreviewCts?.Cancel();
        var cts = new CancellationTokenSource();
        _converterPreviewCts = cts;
        var ct = cts.Token;

        var modelPath = convVm.SourceModelPath;
        var ext = System.IO.Path.GetExtension(modelPath).ToLowerInvariant();
        var cli = (Application.Current as App)?.Services.GetService(typeof(OrionCliService)) as OrionCliService;

        // Use Python Orion toolchain (`preview-model`) for .FBX/.GLB/.GLTF/.OBJ/.STL/.ZIP so real meshes, UVs & embedded textures render!
        if (cli is not null && cli.IsSdkAvailable && ext is ".fbx" or ".glb" or ".gltf" or ".obj" or ".stl" or ".zip")
        {
            convVm.StatusSummary = $"Loading 3D preview for {System.IO.Path.GetFileName(modelPath)}...";
            try
            {
                var hash = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(
                    System.Text.Encoding.UTF8.GetBytes($"v2_uvfix|{modelPath}|{System.IO.File.GetLastWriteTimeUtc(modelPath).Ticks}|{convVm.TargetHeight:F2}|{convVm.RotateXDeg:F1}|{convVm.RotateYDeg:F1}")))[..12];
                var outDir = System.IO.Path.Combine(System.IO.Path.GetTempPath(), "OrionStudioConverterPreview", hash);
                System.IO.Directory.CreateDirectory(outDir);

                var hStr = (convVm.TargetHeight > 0.05 ? convVm.TargetHeight : 1.6).ToString(System.Globalization.CultureInfo.InvariantCulture);
                var rxStr = convVm.RotateXDeg.ToString(System.Globalization.CultureInfo.InvariantCulture);
                var ryStr = convVm.RotateYDeg.ToString(System.Globalization.CultureInfo.InvariantCulture);

                var res = await cli.RunOrionAsync(["preview-model", modelPath, "--out-dir", outDir, "--height", hStr, "--rotate-x", rxStr, "--rotate-y", ryStr], null, ct);
                if (ct.IsCancellationRequested) return;

                if (res.ExitCode == 0)
                {
                    var jsonLine = res.StdOut.Split(['\r', '\n'], StringSplitOptions.RemoveEmptyEntries)
                        .LastOrDefault(l => l.TrimStart().StartsWith("{"));
                    if (!string.IsNullOrWhiteSpace(jsonLine))
                    {
                        using var doc = System.Text.Json.JsonDocument.Parse(jsonLine);
                        var root = doc.RootElement;
                        var embDiff = root.TryGetProperty("embedded_diffuse", out var edEl) ? (edEl.GetString() ?? "") : "";
                        var embNorm = root.TryGetProperty("embedded_normal", out var enEl) ? (enEl.GetString() ?? "") : "";
                        var embMask = root.TryGetProperty("embedded_masks", out var emEl) ? (emEl.GetString() ?? "") : "";
                        var foundTexDir = root.TryGetProperty("textures_dir", out var tdEl) ? (tdEl.GetString() ?? "") : "";
                        var isMultiMat = root.TryGetProperty("multi_material", out var mmEl) && mmEl.GetBoolean();
                        var embCount = root.TryGetProperty("embedded_texture_count", out var ecEl) ? ecEl.GetInt32() : 0;

                        // Auto-populate PBR texture fields from embedded/sidecar textures when switching to a new model
                        if (!string.Equals(_lastAutoTexModelPath, modelPath, StringComparison.OrdinalIgnoreCase))
                        {
                            _lastAutoTexModelPath = modelPath;
                            _suppressViewportReload = true;
                            try
                            {
                                if (!string.IsNullOrWhiteSpace(foundTexDir) && System.IO.Directory.Exists(foundTexDir))
                                {
                                    convVm.TexturesDirectory = foundTexDir;
                                }
                                if (!isMultiMat)
                                {
                                    if (!string.IsNullOrWhiteSpace(embDiff) && System.IO.File.Exists(embDiff) &&
                                        (string.IsNullOrWhiteSpace(convVm.DiffuseTexturePath) || convVm.DiffuseTexturePath == _lastAutoDiffuse))
                                    {
                                        _lastAutoDiffuse = embDiff;
                                        convVm.DiffuseTexturePath = embDiff;
                                    }
                                    if (!string.IsNullOrWhiteSpace(embNorm) && System.IO.File.Exists(embNorm) &&
                                        (string.IsNullOrWhiteSpace(convVm.NormalTexturePath) || convVm.NormalTexturePath == _lastAutoNormal))
                                    {
                                        _lastAutoNormal = embNorm;
                                        convVm.NormalTexturePath = embNorm;
                                    }
                                    if (!string.IsNullOrWhiteSpace(embMask) && System.IO.File.Exists(embMask) &&
                                        (string.IsNullOrWhiteSpace(convVm.MasksTexturePath) || convVm.MasksTexturePath == _lastAutoMasks))
                                    {
                                        _lastAutoMasks = embMask;
                                        convVm.MasksTexturePath = embMask;
                                    }
                                }
                            }
                            finally
                            {
                                _suppressViewportReload = false;
                            }
                        }

                        if (root.TryGetProperty("mesh_json_path", out var mjEl) &&
                            mjEl.GetString() is string meshJsonPath && System.IO.File.Exists(meshJsonPath))
                        {
                            var jsonText = await System.IO.File.ReadAllTextAsync(meshJsonPath, ct);
                            if (ct.IsCancellationRequested) return;
                            using var meshDoc = System.Text.Json.JsonDocument.Parse(jsonText);
                            var mr = meshDoc.RootElement;
                            int vCount = mr.TryGetProperty("vertex_count", out var vc) ? vc.GetInt32() : 0;
                            int tCount = mr.TryGetProperty("triangle_count", out var tc) ? tc.GetInt32() : 0;
                            string fmt = mr.TryGetProperty("format", out var fEl) ? (fEl.GetString() ?? ext.ToUpperInvariant()) : ext.ToUpperInvariant();

                            var group = new Model3DGroup();
                            bool isManualOverride = !string.IsNullOrWhiteSpace(convVm.DiffuseTexturePath) &&
                                                    !string.Equals(convVm.DiffuseTexturePath, _lastAutoDiffuse, StringComparison.OrdinalIgnoreCase) &&
                                                    System.IO.File.Exists(convVm.DiffuseTexturePath) &&
                                                    !convVm.DiffuseTexturePath.EndsWith(".dds", StringComparison.OrdinalIgnoreCase);

                            BitmapImage? manualBmp = null;
                            if (isManualOverride)
                            {
                                manualBmp = new BitmapImage();
                                manualBmp.BeginInit();
                                manualBmp.CacheOption = BitmapCacheOption.OnLoad;
                                manualBmp.UriSource = new Uri(convVm.DiffuseTexturePath);
                                manualBmp.EndInit();
                                manualBmp.Freeze();
                            }

                            static ImageBrush CreateUvBrush(BitmapSource bmp) => new(bmp)
                            {
                                Viewport = new Rect(0, 0, 1, 1),
                                ViewportUnits = BrushMappingMode.Absolute,
                                Viewbox = new Rect(0, 0, 1, 1),
                                ViewboxUnits = BrushMappingMode.RelativeToBoundingBox,
                                TileMode = TileMode.Tile,
                                Stretch = Stretch.Fill
                            };

                            var rigSubmeshes = new List<(string Name, int Verts, int Tris, string ParentBone)>();
                            if (mr.TryGetProperty("submeshes", out var smArr) && smArr.ValueKind == System.Text.Json.JsonValueKind.Array)
                            {
                                foreach (var sm in smArr.EnumerateArray())
                                {
                                    var smName = sm.TryGetProperty("name", out var snEl) ? (snEl.GetString() ?? "MESH") : "MESH";
                                    var smParentBone = sm.TryGetProperty("parent_bone", out var pbEl) ? (pbEl.GetString() ?? "") : "";
                                    var smPos = sm.GetProperty("positions").EnumerateArray().Select(x => x.GetSingle()).ToArray();
                                    var smIdx = sm.GetProperty("indices").EnumerateArray().Select(x => x.GetInt32()).ToArray();
                                    var smVerts = sm.TryGetProperty("vertices", out var svEl) ? svEl.GetInt32() : smPos.Length / 3;
                                    var smTris = sm.TryGetProperty("triangles", out var stEl) ? stEl.GetInt32() : smIdx.Length / 3;
                                    rigSubmeshes.Add((smName, smVerts, smTris, smParentBone));
                                    var smUvs = sm.TryGetProperty("uvs", out var uvEl) ? uvEl.EnumerateArray().Select(x => x.GetSingle()).ToArray() : [];
                                    var diffPng = sm.TryGetProperty("diffuse_png", out var dpEl) ? (dpEl.GetString() ?? "") : "";
                                    var baseRgba = sm.TryGetProperty("base_rgba", out var brEl) ? brEl.EnumerateArray().Select(x => x.GetSingle()).ToArray() : [0.38f, 0.65f, 0.98f, 1.0f];

                                    if (smPos.Length < 9 || smIdx.Length < 3) continue;
                                    var mesh = new MeshGeometry3D();
                                    for (int i = 0; i + 2 < smPos.Length; i += 3)
                                        mesh.Positions.Add(new Point3D(smPos[i], smPos[i + 1], smPos[i + 2]));
                                    foreach (var idx in smIdx)
                                        mesh.TriangleIndices.Add(idx);
                                    for (int i = 0; i + 1 < smUvs.Length; i += 2)
                                        mesh.TextureCoordinates.Add(new Point(smUvs[i], smUvs[i + 1]));

                                    Material mat;
                                    string texToUse = isManualOverride ? convVm.DiffuseTexturePath : (!string.IsNullOrWhiteSpace(diffPng) ? diffPng : convVm.DiffuseTexturePath);
                                    if (isManualOverride && manualBmp is not null)
                                    {
                                        var mg = new MaterialGroup();
                                        mg.Children.Add(new DiffuseMaterial(CreateUvBrush(manualBmp)));
                                        mg.Children.Add(new SpecularMaterial(Brushes.White, 24));
                                        mat = mg;
                                    }
                                    else if (!string.IsNullOrWhiteSpace(texToUse) && System.IO.File.Exists(texToUse) &&
                                             !texToUse.EndsWith(".dds", StringComparison.OrdinalIgnoreCase))
                                    {
                                        var bmp = new BitmapImage();
                                        bmp.BeginInit();
                                        bmp.CacheOption = BitmapCacheOption.OnLoad;
                                        bmp.UriSource = new Uri(texToUse);
                                        bmp.EndInit();
                                        bmp.Freeze();
                                        var mg = new MaterialGroup();
                                        mg.Children.Add(new DiffuseMaterial(CreateUvBrush(bmp)));
                                        mg.Children.Add(new SpecularMaterial(Brushes.White, 24));
                                        mat = mg;
                                    }
                                    else
                                    {
                                        byte r = (byte)Math.Clamp((int)(baseRgba.ElementAtOrDefault(0) * 255), 0, 255);
                                        byte g = (byte)Math.Clamp((int)(baseRgba.ElementAtOrDefault(1) * 255), 0, 255);
                                        byte b = (byte)Math.Clamp((int)(baseRgba.ElementAtOrDefault(2) * 255), 0, 255);
                                        var mg = new MaterialGroup();
                                        mg.Children.Add(new DiffuseMaterial(new SolidColorBrush(Color.FromRgb(r, g, b))));
                                        mg.Children.Add(new SpecularMaterial(new SolidColorBrush(Color.FromArgb(140, 226, 232, 240)), 32));
                                        mat = mg;
                                    }
                                    group.Children.Add(new GeometryModel3D(mesh, mat) { BackMaterial = mat });
                                }
                            }

                            if (group.Children.Count > 0)
                            {
                                var rigBones = new List<string>();
                                if (mr.TryGetProperty("bones", out var bArr) && bArr.ValueKind == System.Text.Json.JsonValueKind.Array)
                                {
                                    foreach (var bEl in bArr.EnumerateArray())
                                    {
                                        var bn = bEl.TryGetProperty("name", out var bnEl) ? (bnEl.GetString() ?? "") : "";
                                        if (!string.IsNullOrWhiteSpace(bn)) rigBones.Add(bn);
                                    }
                                }
                                var rigClips = new List<string>();
                                if (mr.TryGetProperty("anim_clips", out var cArr) && cArr.ValueKind == System.Text.Json.JsonValueKind.Array)
                                {
                                    foreach (var cEl in cArr.EnumerateArray())
                                    {
                                        var cn = cEl.TryGetProperty("name", out var cnEl) ? (cnEl.GetString() ?? "") : "";
                                        var fc = cEl.TryGetProperty("frame_count", out var fcEl) ? fcEl.GetInt32() : 0;
                                        if (!string.IsNullOrWhiteSpace(cn)) rigClips.Add($"{cn} ({fc}f)");
                                    }
                                }
                                convVm.LoadRigFromMeshMetadata(rigBones, rigSubmeshes, rigClips);
                                convVm.ModelStatsBadge = $"{fmt} • {vCount:N0} verts • {tCount:N0} tris • {rigSubmeshes.Count} submeshes • {rigBones.Count} bones • {rigClips.Count} clips";
                                hostVisual.Content = group;
                                var texInfo = embCount > 0 ? $" • {embCount} embedded tex auto-included" : "";
                                convVm.StatusSummary = $"Preview loaded: {System.IO.Path.GetFileName(modelPath)} • {vCount:N0} verts • {tCount:N0} tris ({fmt}){texInfo}";
                                vp.ZoomExtents(150);
                                return;
                            }
                        }
                    }
                }
                else if (!string.IsNullOrWhiteSpace(res.StdErr))
                {
                    convVm.StatusSummary = $"FBX/3D decode warning: {res.StdErr.Trim().Split('\n').LastOrDefault()}";
                }
            }
            catch (OperationCanceledException)
            {
                return;
            }
            catch (Exception ex)
            {
                convVm.StatusSummary = $"Preview warning: {ex.Message}";
            }
        }

        // Synchronous fallback for OBJ/STL if SDK is not linked
        try
        {
            var meshData = _localInspector.Inspect3DFile(modelPath);
            if (meshData.Positions.Length < 9 || meshData.TriangleIndices.Length < 3) return;

            double minX = double.MaxValue, minY = double.MaxValue, minZ = double.MaxValue;
            double maxX = double.MinValue, maxY = double.MinValue, maxZ = double.MinValue;
            for (int i = 0; i + 2 < meshData.Positions.Length; i += 3)
            {
                double x = meshData.Positions[i], y = meshData.Positions[i + 1], z = meshData.Positions[i + 2];
                if (x < minX) minX = x; if (x > maxX) maxX = x;
                if (y < minY) minY = y; if (y > maxY) maxY = y;
                if (z < minZ) minZ = z; if (z > maxZ) maxZ = z;
            }
            double cx = (minX + maxX) * 0.5;
            double cz = (minZ + maxZ) * 0.5;
            double spanY = Math.Max(1e-4, maxY - minY);
            double scale = (convVm.TargetHeight > 0.05 ? convVm.TargetHeight : 1.6) / spanY;

            var mesh = new MeshGeometry3D();
            for (int i = 0; i + 2 < meshData.Positions.Length; i += 3)
            {
                mesh.Positions.Add(new Point3D(
                    (meshData.Positions[i] - cx) * scale,
                    (meshData.Positions[i + 1] - minY) * scale,
                    (meshData.Positions[i + 2] - cz) * scale));
                mesh.TextureCoordinates.Add(new Point(
                    (meshData.Positions[i] - minX) / Math.Max(1e-4, maxX - minX),
                    1.0 - (meshData.Positions[i + 1] - minY) / spanY));
            }
            foreach (var idx in meshData.TriangleIndices)
                mesh.TriangleIndices.Add(idx);

            Material mat = new MaterialGroup
            {
                Children =
                {
                    new DiffuseMaterial(new SolidColorBrush(Color.FromRgb(96, 165, 250))),
                    new SpecularMaterial(new SolidColorBrush(Color.FromArgb(140, 226, 232, 240)), 32)
                }
            };

            var geom = new GeometryModel3D(mesh, mat) { BackMaterial = mat };
            var xform = new Transform3DGroup();
            if (Math.Abs(convVm.RotateXDeg) > 0.01)
                xform.Children.Add(new RotateTransform3D(new AxisAngleRotation3D(new Vector3D(1, 0, 0), convVm.RotateXDeg)));
            if (Math.Abs(convVm.RotateYDeg) > 0.01)
                xform.Children.Add(new RotateTransform3D(new AxisAngleRotation3D(new Vector3D(0, 1, 0), convVm.RotateYDeg)));
            geom.Transform = xform;

            hostVisual.Content = geom;
            convVm.StatusSummary = $"Preview loaded: {System.IO.Path.GetFileName(modelPath)} • {meshData.VertexCount:N0} verts • {meshData.TriangleCount:N0} tris ({meshData.FormatLabel})";
            vp.ZoomExtents(150);
        }
        catch (Exception ex)
        {
            convVm.StatusSummary = $"Preview warning: {ex.Message}";
        }
    }

    private async void OnCtxDecompileMbinClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is WorkspaceViewModel vm && GetSelectedProjectNode() is { IsFolder: false } node)
            await vm.DecompileMbinFileAsync(node.FullPath);
    }

    private async void OnCtxCompileMxmlClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is WorkspaceViewModel vm && GetSelectedProjectNode() is { IsFolder: false } node)
            await vm.CompileMxmlFileAsync(node.FullPath);
    }

    private async void OnCtxReplaceFileClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is not WorkspaceViewModel vm || GetSelectedProjectNode() is not { IsFolder: false } node) return;
        var dlg = new OpenFileDialog
        {
            Title = $"Replace {node.Name} (backup saved automatically)",
            Filter = "All Supported Assets|*.mbin;*.mxml;*.dds;*.png;*.jpg;*.glb;*.fbx;*.obj;*.wem|All Files|*.*"
        };
        if (dlg.ShowDialog() == true)
            await vm.ReplaceProjectFileAsync(node.FullPath, dlg.FileName);
    }

    private async void OnCtxRevertFileClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is WorkspaceViewModel vm && GetSelectedProjectNode() is { IsFolder: false } node)
            await vm.RevertProjectFileAsync(node.FullPath);
    }

    private void OnCtxOpenInConverterClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is WorkspaceViewModel vm && GetSelectedProjectNode() is { IsFolder: false } node)
            vm.OpenConverterTab(node.FullPath);
    }

    private void OnCtxOpenAudioConverterClick(object sender, RoutedEventArgs e)
    {
        var targetPath = GetSelectedProjectNode() is { IsFolder: false } node ? node.FullPath : null;
        var win = new Dialogs.AudioConverterWindow(targetPath) { Owner = Window.GetWindow(this) };
        win.ShowDialog();
    }

    private void OnCtxRemoveFileClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is WorkspaceViewModel vm && GetSelectedProjectNode() is { IsFolder: false } node)
            vm.RemoveProjectFile(node.FullPath);
    }

    private TextEditor? _activeLuauEditor;

    private void OnOpenColorPickerClick(object sender, RoutedEventArgs e)
    {
        if (_activeLuauEditor is not null)
            OrionStudio.UI.Services.LuauEditorEnhancer.OpenColorPickerForEditor(_activeLuauEditor);
    }

    private sealed class EditorBindingState
    {
        public bool IsSyncing;
        public System.ComponentModel.INotifyPropertyChanged? CurrentVm;
        public System.ComponentModel.PropertyChangedEventHandler? Handler;
    }

    private void OnLuauEditorLoaded(object sender, RoutedEventArgs e)
    {
        if (sender is not TextEditor ed) return;
        _activeLuauEditor = ed;

        if (ed.Tag is not EditorBindingState state)
        {
            state = new EditorBindingState();
            ed.Tag = state;
            ed.GotFocus += (_, _) => _activeLuauEditor = ed;
            ed.TextChanged += (_, _) =>
            {
                if (!state.IsSyncing && ed.DataContext is LuauDocumentViewModel currentVm)
                    currentVm.CodeText = ed.Text;
            };
            ed.DataContextChanged += (_, _) => SyncLuauEditorToContext(ed, state);
            if (Application.Current is App app && app.Services.GetService(typeof(OrionStudio.Core.Services.StudioSettingsService)) is OrionStudio.Core.Services.StudioSettingsService settings)
                OrionStudio.UI.Services.LuauEditorEnhancer.Attach(ed, settings);

            AttachPowerTools(ed, () =>
            {
                if (ed.DataContext is LuauDocumentViewModel lvm)
                {
                    var ext = System.IO.Path.GetExtension(lvm.FilePath ?? "").ToLowerInvariant();
                    if (ext == ".exml" || ext == ".mxml" || ext == ".xml") return "xml";
                    if (ext == ".json") return "json";
                    if (ext == ".py") return "py";
                    if (ext == ".glsl" || ext == ".frag" || ext == ".vert" || ext == ".hlsl") return "glsl";
                }
                return "luau";
            });
        }

        SyncLuauEditorToContext(ed, state);
    }

    private static void SyncLuauEditorToContext(TextEditor ed, EditorBindingState state)
    {
        if (state.CurrentVm is not null && state.Handler is not null)
        {
            state.CurrentVm.PropertyChanged -= state.Handler;
            state.CurrentVm = null;
            state.Handler = null;
        }

        if (ed.DataContext is not LuauDocumentViewModel vm) return;

        state.IsSyncing = true;
        try
        {
            ed.SyntaxHighlighting = ICSharpCode.AvalonEdit.Highlighting.HighlightingManager.Instance.GetDefinition(vm.SyntaxHighlightingName)
                ?? ICSharpCode.AvalonEdit.Highlighting.HighlightingManager.Instance.GetDefinition("Luau");
            if (ed.Text != vm.CodeText)
                ed.Text = vm.CodeText;
        }
        finally
        {
            state.IsSyncing = false;
        }

        System.ComponentModel.PropertyChangedEventHandler handler = (_, args) =>
        {
            if (args.PropertyName == nameof(LuauDocumentViewModel.CodeText) && !state.IsSyncing && ed.Text != vm.CodeText)
            {
                state.IsSyncing = true;
                try { ed.Text = vm.CodeText; }
                finally { state.IsSyncing = false; }
            }
        };
        vm.PropertyChanged += handler;
        state.CurrentVm = vm;
        state.Handler = handler;
    }

    private void OnDeltaEditorLoaded(object sender, RoutedEventArgs e)
    {
        if (sender is not TextEditor ed) return;

        if (ed.Tag is not EditorBindingState state)
        {
            state = new EditorBindingState();
            ed.Tag = state;
            ed.TextChanged += (_, _) =>
            {
                if (!state.IsSyncing && ed.DataContext is DataDeltaDocumentViewModel currentVm)
                    currentVm.DocumentText = ed.Text;
            };
            ed.DataContextChanged += (_, _) => SyncDeltaEditorToContext(ed, state);
            AttachPowerTools(ed, () => "json");
        }

        SyncDeltaEditorToContext(ed, state);
    }

    private static void SyncDeltaEditorToContext(TextEditor ed, EditorBindingState state)
    {
        if (state.CurrentVm is not null && state.Handler is not null)
        {
            state.CurrentVm.PropertyChanged -= state.Handler;
            state.CurrentVm = null;
            state.Handler = null;
        }

        if (ed.DataContext is not DataDeltaDocumentViewModel vm) return;

        state.IsSyncing = true;
        try
        {
            if (ed.Text != vm.DocumentText)
                ed.Text = vm.DocumentText;
        }
        finally
        {
            state.IsSyncing = false;
        }

        System.ComponentModel.PropertyChangedEventHandler handler = (_, args) =>
        {
            if (args.PropertyName == nameof(DataDeltaDocumentViewModel.DocumentText) && !state.IsSyncing && ed.Text != vm.DocumentText)
            {
                state.IsSyncing = true;
                try { ed.Text = vm.DocumentText; }
                finally { state.IsSyncing = false; }
            }
        };
        vm.PropertyChanged += handler;
        state.CurrentVm = vm;
        state.Handler = handler;
    }

    private void OnShaderEditorLoaded(object sender, RoutedEventArgs e)
    {
        if (sender is not TextEditor ed) return;

        if (ed.Tag is not EditorBindingState state)
        {
            state = new EditorBindingState();
            ed.Tag = state;
            ed.TextChanged += (_, _) =>
            {
                if (!state.IsSyncing && ed.DataContext is ShaderLabDocumentViewModel currentVm)
                    currentVm.GlslCode = ed.Text;
            };
            ed.DataContextChanged += (_, _) => SyncShaderEditorToContext(ed, state);
            AttachPowerTools(ed, () => "glsl");
        }

        SyncShaderEditorToContext(ed, state);
    }

    private void AttachPowerTools(TextEditor ed, Func<string> getCommentStyle)
    {
        OrionStudio.UI.Controls.FindReplaceOverlay? overlay = null;
        TextBlock? caretLabel = null;
        if (ed.Parent is Grid parentGrid)
        {
            overlay = parentGrid.Children.OfType<OrionStudio.UI.Controls.FindReplaceOverlay>().FirstOrDefault();
            foreach (var border in parentGrid.Children.OfType<Border>())
            {
                if (border.Child is DockPanel dp)
                    caretLabel = dp.Children.OfType<TextBlock>().FirstOrDefault(tb => Equals(tb.Tag, "CaretStatus"));
            }
        }
        OrionStudio.UI.Services.CodeEditorPowerTools.Attach(
            ed,
            overlay,
            getCommentStyle,
            (ln, col) =>
            {
                if (caretLabel is not null)
                    caretLabel.Text = $"Ln {ln}, Col {col}  |  UTF-8";
            },
            () => OpenFindInFilesDialog(ed.SelectedText));
    }

    private void OpenFindInFilesDialog(string? initialQuery = null)
    {
        if (DataContext is not WorkspaceViewModel vm || vm.ActiveProject is null) return;
        var win = new Dialogs.FindInFilesWindow(vm.ActiveProject.RootDirectory, (path, line) =>
        {
            vm.OpenFile(path);
            if (_activeLuauEditor is not null)
            {
                Dispatcher.BeginInvoke(() =>
                {
                    var targetLine = Math.Clamp(line, 1, _activeLuauEditor.LineCount);
                    _activeLuauEditor.TextArea.Caret.Line = targetLine;
                    _activeLuauEditor.ScrollToLine(targetLine);
                    _activeLuauEditor.Focus();
                });
            }
        }, initialQuery)
        {
            Owner = Window.GetWindow(this)
        };
        win.Show();
    }

    private void OnFindInFilesClick(object sender, RoutedEventArgs e)
        => OpenFindInFilesDialog(_activeLuauEditor?.SelectedText);

    private void OnOpenVisualPropertyEditorClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is not WorkspaceViewModel vm || vm.ActiveDocument is null) return;
        var path = vm.ActiveDocument.FilePath;
        if (string.IsNullOrWhiteSpace(path) || !System.IO.File.Exists(path) ||
            !(path.EndsWith(".exml", StringComparison.OrdinalIgnoreCase) || path.EndsWith(".mxml", StringComparison.OrdinalIgnoreCase) || path.EndsWith(".xml", StringComparison.OrdinalIgnoreCase)))
        {
            MessageBox.Show(Window.GetWindow(this), "Open an .EXML or .MXML file first to use the Visual Property Editor.", "Visual Property Editor", MessageBoxButton.OK, MessageBoxImage.Information);
            return;
        }
        var dlg = new Dialogs.ExmlPropertyEditorWindow(path) { Owner = Window.GetWindow(this) };
        if (dlg.ShowDialog() == true)
        {
            vm.OpenFile(path);
        }
    }

    private static void SyncShaderEditorToContext(TextEditor ed, EditorBindingState state)
    {
        if (state.CurrentVm is not null && state.Handler is not null)
        {
            state.CurrentVm.PropertyChanged -= state.Handler;
            state.CurrentVm = null;
            state.Handler = null;
        }

        if (ed.DataContext is not ShaderLabDocumentViewModel vm) return;

        state.IsSyncing = true;
        try
        {
            if (ed.Text != vm.GlslCode)
                ed.Text = vm.GlslCode;
        }
        finally
        {
            state.IsSyncing = false;
        }

        System.ComponentModel.PropertyChangedEventHandler handler = (_, args) =>
        {
            if (args.PropertyName == nameof(ShaderLabDocumentViewModel.GlslCode) && !state.IsSyncing && ed.Text != vm.GlslCode)
            {
                state.IsSyncing = true;
                try { ed.Text = vm.GlslCode; }
                finally { state.IsSyncing = false; }
            }
        };
        vm.PropertyChanged += handler;
        state.CurrentVm = vm;
        state.Handler = handler;
    }

    private void OnInstallModeDropdownClick(object sender, RoutedEventArgs e)
    {
        if (sender is Button btn && btn.ContextMenu is not null)
        {
            btn.ContextMenu.PlacementTarget = btn;
            btn.ContextMenu.Placement = System.Windows.Controls.Primitives.PlacementMode.Bottom;
            btn.ContextMenu.IsOpen = true;
        }
    }

    private async void OnOpen3DPreviewShortcutClick(object sender, RoutedEventArgs e)
    {
        var dlg = new Microsoft.Win32.OpenFileDialog
        {
            Title = "Open 3D / .SCENE.MBIN / .DDS File",
            Filter = "NMS & 3D Assets (*.SCENE.MBIN;*.GEOMETRY.MBIN.PC;*.glb;*.gltf;*.fbx;*.obj;*.stl;*.dds)|*.SCENE.MBIN;*.GEOMETRY.MBIN.PC;*.glb;*.gltf;*.fbx;*.obj;*.stl;*.dds|All Files (*.*)|*.*"
        };
        if (dlg.ShowDialog() == true)
        {
            var pv = new AssetPreviewViewModel();
            pv.LoadFromLocalFile(dlg.FileName);
            var win = new OrionStudio.UI.Views.Dialogs.AssetPreviewWindow(pv) { Owner = Window.GetWindow(this) };
            win.Show();
            var cli = (Application.Current as App)?.Services.GetService(typeof(OrionCliService)) as OrionCliService ?? new OrionCliService();
            await pv.LoadLocal3DModelAsync(dlg.FileName, cli);
            win.RefreshAfterAsyncLoad();
        }
    }

    private HelixViewport3D? _animEditorViewport;
    private AnimationEditorViewModel? _animEditorVm;
    private readonly List<(MeshGeometry3D Mesh, int VertexCount)> _animEditorSubmeshes = [];
    private List<float[]> _animEditorFrames = [];
    private System.Windows.Threading.DispatcherTimer? _animEditorTimer;
    private bool _suppressAnimSliderUpdate;

    private async void OnAnimEditorOpenSceneClick(object sender, RoutedEventArgs e)
    {
        if (sender is not FrameworkElement fe || fe.DataContext is not AnimationEditorViewModel animVm) return;
        var dlg = new Microsoft.Win32.OpenFileDialog
        {
            Title = "Open Compiled NMS .SCENE.MBIN",
            Filter = "NMS Scene (*.SCENE.MBIN)|*.SCENE.MBIN|All MBIN Files (*.MBIN)|*.MBIN"
        };
        if (dlg.ShowDialog() == true)
            await animVm.LoadSceneAsync(dlg.FileName);
    }

    private async void OnAnimEditorAttachFileClick(object sender, RoutedEventArgs e)
    {
        if (sender is not FrameworkElement fe || fe.DataContext is not AnimationEditorViewModel animVm) return;
        var dlg = new Microsoft.Win32.OpenFileDialog
        {
            Title = "Attach Animation (.FBX / .GLB / .ANIM.MBIN)",
            Filter = "Animation Files (*.fbx;*.glb;*.gltf;*.mbin)|*.fbx;*.glb;*.gltf;*.mbin|All Files (*.*)|*.*"
        };
        if (dlg.ShowDialog() == true)
            await animVm.AttachExternalAnimAsync(dlg.FileName);
    }

    private void OnAnimEditorViewportLoaded(object sender, RoutedEventArgs e)
    {
        if (sender is not HelixViewport3D vp || vp.DataContext is not AnimationEditorViewModel animVm) return;
        _animEditorViewport = vp;
        _animEditorVm = animVm;
        animVm.ScenePreviewRequested += (_, scPath) => Dispatcher.Invoke(() => _ = RenderAnimEditorSceneAsync(vp, animVm, scPath, animVm.SelectedClip?.Name));
        animVm.ClipPreviewRequested += (_, clipName) =>
        {
            if (animVm.HasSceneLoaded)
                Dispatcher.Invoke(() => _ = RenderAnimEditorSceneAsync(vp, animVm, animVm.ScenePath, clipName));
        };
        animVm.SkeletonOverlayChanged += (_, _) => Dispatcher.Invoke(() => RenderAnimEditorSkeletonOverlay(vp, animVm));
        if (animVm.HasSceneLoaded)
            _ = RenderAnimEditorSceneAsync(vp, animVm, animVm.ScenePath, animVm.SelectedClip?.Name);
    }

    private readonly List<(string Name, string Parent, Point3D WorldPos)> _animEditorJointPositions = [];

    private void RenderAnimEditorSkeletonOverlay(HelixViewport3D vp, AnimationEditorViewModel animVm)
    {
        var visuals = vp.Children.OfType<ModelVisual3D>().ToList();
        if (visuals.Count < 2) return;
        var skelVisual = visuals.Last();
        if (!animVm.ShowSkeletonOverlay || _animEditorJointPositions.Count == 0)
        {
            skelVisual.Content = null;
            return;
        }
        var skelGroup = new Model3DGroup();
        var byName = _animEditorJointPositions.ToDictionary(j => j.Name, j => j.WorldPos, StringComparer.OrdinalIgnoreCase);
        var boneMat = new DiffuseMaterial(new SolidColorBrush(Color.FromRgb(251, 191, 36)));
        var jointMat = new DiffuseMaterial(new SolidColorBrush(Color.FromRgb(56, 189, 248)));
        var selMat = new DiffuseMaterial(new SolidColorBrush(Color.FromRgb(74, 222, 128)));
        var selectedName = animVm.SelectedBone?.Name ?? string.Empty;

        var lineMesh = new MeshBuilder(false, false);
        foreach (var (name, parent, pos) in _animEditorJointPositions)
        {
            if (!string.IsNullOrEmpty(parent) && byName.TryGetValue(parent, out var pPos) && (pPos - pos).Length > 0.002)
                lineMesh.AddCylinder(pPos, pos, 0.012, 6);

            var isSel = string.Equals(name, selectedName, StringComparison.OrdinalIgnoreCase);
            var jm = new MeshBuilder(false, false);
            jm.AddSphere(pos, isSel ? 0.042 : 0.022, 8, 8);
            var mat = isSel ? selMat : jointMat;
            skelGroup.Children.Add(new GeometryModel3D(jm.ToMesh(), mat));
        }
        var lines = lineMesh.ToMesh();
        if (lines.Positions.Count > 0)
            skelGroup.Children.Add(new GeometryModel3D(lines, boneMat));

        skelVisual.Content = skelGroup;
    }

    private async Task RenderAnimEditorSceneAsync(HelixViewport3D vp, AnimationEditorViewModel animVm, string scenePath, string? clipName)
    {
        var hostVisual = vp.Children.OfType<ModelVisual3D>().FirstOrDefault();
        if (hostVisual is null || string.IsNullOrWhiteSpace(scenePath) || !System.IO.File.Exists(scenePath)) return;
        var cli = (Application.Current as App)?.Services.GetService(typeof(OrionCliService)) as OrionCliService;
        if (cli is null || !cli.IsSdkAvailable) return;

        var outDir = System.IO.Path.Combine(System.IO.Path.GetTempPath(), "OrionStudioAnimEditorPreview",
            Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(
                System.Text.Encoding.UTF8.GetBytes($"{scenePath}|{clipName}|{System.IO.File.GetLastWriteTimeUtc(scenePath).Ticks}")))[..12]);
        System.IO.Directory.CreateDirectory(outDir);

        var args = new List<string> { "preview-nms-local", scenePath, "--out-dir", outDir };
        if (!string.IsNullOrWhiteSpace(clipName))
        {
            args.Add("--anim");
            args.Add(clipName);
        }

        var res = await cli.RunOrionAsync(args.ToArray(), null);
        if (res.ExitCode != 0) return;

        var meshJsonPath = System.IO.Path.Combine(outDir, "mesh.json");
        if (!System.IO.File.Exists(meshJsonPath)) return;

        using var doc = System.Text.Json.JsonDocument.Parse(await System.IO.File.ReadAllTextAsync(meshJsonPath));
        var root = doc.RootElement;

        _animEditorSubmeshes.Clear();
        _animEditorFrames.Clear();
        var group = new Model3DGroup();

        if (root.TryGetProperty("submeshes", out var smArr) && smArr.ValueKind == System.Text.Json.JsonValueKind.Array)
        {
            foreach (var sm in smArr.EnumerateArray())
            {
                if (!sm.TryGetProperty("positions", out var posEl) || !sm.TryGetProperty("indices", out var idxEl)) continue;
                var posList = posEl.EnumerateArray().Select(x => x.GetDouble()).ToArray();
                var idxList = idxEl.EnumerateArray().Select(x => x.GetInt32()).ToArray();
                var uvsList = sm.TryGetProperty("uvs", out var uvEl) ? uvEl.EnumerateArray().Select(x => x.GetDouble()).ToArray() : [];

                var mesh = new MeshGeometry3D();
                for (int i = 0; i + 2 < posList.Length; i += 3)
                    mesh.Positions.Add(new Point3D(posList[i], posList[i + 1], posList[i + 2]));
                foreach (var ix in idxList)
                    mesh.TriangleIndices.Add(ix);
                for (int i = 0; i + 1 < uvsList.Length; i += 2)
                    mesh.TextureCoordinates.Add(new Point(uvsList[i], uvsList[i + 1]));

                Material mat = new DiffuseMaterial(new SolidColorBrush(Color.FromRgb(185, 200, 220)));
                if (sm.TryGetProperty("diffuse_png", out var pngEl) && pngEl.GetString() is string pngPath && System.IO.File.Exists(pngPath))
                {
                    var bmp = new System.Windows.Media.Imaging.BitmapImage();
                    bmp.BeginInit();
                    bmp.CacheOption = System.Windows.Media.Imaging.BitmapCacheOption.OnLoad;
                    bmp.UriSource = new Uri(pngPath);
                    bmp.EndInit();
                    bmp.Freeze();
                    mat = new DiffuseMaterial(new ImageBrush(bmp) { ViewportUnits = BrushMappingMode.Absolute });
                }

                group.Children.Add(new GeometryModel3D(mesh, mat) { BackMaterial = mat });
                _animEditorSubmeshes.Add((mesh, posList.Length / 3));
            }
        }

        if (root.TryGetProperty("frames", out var framesEl) && framesEl.ValueKind == System.Text.Json.JsonValueKind.Array)
        {
            foreach (var f in framesEl.EnumerateArray())
                _animEditorFrames.Add(f.EnumerateArray().Select(x => (float)x.GetDouble()).ToArray());
        }

        _animEditorJointPositions.Clear();
        if (root.TryGetProperty("joints", out var jointsEl) && jointsEl.ValueKind == System.Text.Json.JsonValueKind.Array)
        {
            foreach (var j in jointsEl.EnumerateArray())
            {
                var jname = j.TryGetProperty("name", out var jn) ? jn.GetString() ?? "" : "";
                var jparent = j.TryGetProperty("parent", out var jp) ? jp.GetString() ?? "" : "";
                if (j.TryGetProperty("pos", out var posArr) && posArr.ValueKind == System.Text.Json.JsonValueKind.Array)
                {
                    var coords = posArr.EnumerateArray().Select(x => x.GetDouble()).ToArray();
                    if (coords.Length >= 3)
                        _animEditorJointPositions.Add((jname, jparent, new Point3D(coords[0], coords[1], coords[2])));
                }
            }
        }

        hostVisual.Content = group;
        RenderAnimEditorSkeletonOverlay(vp, animVm);
        vp.ZoomExtents(160);

        if (_animEditorFrames.Count > 1)
        {
            _suppressAnimSliderUpdate = true;
            animVm.TimelineMaxFrames = _animEditorFrames.Count - 1;
            animVm.CurrentFrame = 0;
            _suppressAnimSliderUpdate = false;
            StartAnimEditorTimer(animVm);
        }
    }

    private void StartAnimEditorTimer(AnimationEditorViewModel animVm)
    {
        _animEditorTimer?.Stop();
        _animEditorTimer = new System.Windows.Threading.DispatcherTimer
        {
            Interval = TimeSpan.FromMilliseconds(45)
        };
        _animEditorTimer.Tick += (_, _) =>
        {
            if (!animVm.IsPlaying || _animEditorFrames.Count == 0) return;
            var next = (animVm.CurrentFrame + 1) % _animEditorFrames.Count;
            _suppressAnimSliderUpdate = true;
            animVm.CurrentFrame = next;
            _suppressAnimSliderUpdate = false;
            ApplyAnimEditorFrame(next);
        };
        animVm.IsPlaying = true;
        _animEditorTimer.Start();
    }

    private void ApplyAnimEditorFrame(int frameIndex)
    {
        if (frameIndex < 0 || frameIndex >= _animEditorFrames.Count || _animEditorSubmeshes.Count == 0) return;
        var pos = _animEditorFrames[frameIndex];
        int offset = 0;
        foreach (var (smMesh, vcount) in _animEditorSubmeshes)
        {
            int needed = vcount * 3;
            if (offset + needed > pos.Length) break;
            var col = new Point3DCollection(vcount);
            for (int i = 0; i < needed; i += 3)
                col.Add(new Point3D(pos[offset + i], pos[offset + i + 1], pos[offset + i + 2]));
            smMesh.Positions = col;
            offset += needed;
        }
    }

    private void OnAnimEditorPlayPauseClick(object sender, RoutedEventArgs e)
    {
        if (_animEditorVm is null) return;
        _animEditorVm.IsPlaying = !_animEditorVm.IsPlaying;
        if (_animEditorVm.IsPlaying && _animEditorFrames.Count > 1 && _animEditorTimer is null)
            StartAnimEditorTimer(_animEditorVm);
    }

    private void OnAnimEditorStopClick(object sender, RoutedEventArgs e)
    {
        if (_animEditorVm is null) return;
        _animEditorVm.IsPlaying = false;
        _suppressAnimSliderUpdate = true;
        _animEditorVm.CurrentFrame = 0;
        _suppressAnimSliderUpdate = false;
        ApplyAnimEditorFrame(0);
    }

    private void OnAnimEditorSliderChanged(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        if (_suppressAnimSliderUpdate) return;
        ApplyAnimEditorFrame((int)Math.Round(e.NewValue));
    }

    // === Log Copy & Click-to-Jump Debugging Helpers ===

    private static string FormatLogObject(object? item) => item switch
    {
        LogEntry le => le.FormattedLine,
        TestLogLine tl => tl.Formatted,
        DevConsoleLine dl => dl.Formatted,
        _ => item?.ToString() ?? string.Empty
    };

    private ListBox? GetActiveLogListBox(object sender)
    {
        if (sender is ListBox lb) return lb;
        if (sender is MenuItem mi && mi.Parent is ContextMenu cm && cm.PlacementTarget is ListBox target)
            return target;
        return DataContext is WorkspaceViewModel vm && vm.ActiveOutputTabIndex == 1
            ? TestLogsListBox
            : MainLogsListBox;
    }

    private void OnCopyAllMainLogsClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is not WorkspaceViewModel vm || vm.VisibleLogs.Count == 0) return;
        if (OrionStudio.UI.Services.SafeClipboard.TrySetText(string.Join(Environment.NewLine, vm.VisibleLogs.Select(l => l.FormattedLine))))
            vm.AppendLog(LogSeverity.Success, $"Copied {vm.VisibleLogs.Count} log line(s) to clipboard.");
        else
            vm.AppendLog(LogSeverity.Warning, "Clipboard busy — could not copy logs.");
    }

    private void OnCopyAllTestLogsClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is not WorkspaceViewModel vm || vm.TestLogs.Count == 0) return;
        if (OrionStudio.UI.Services.SafeClipboard.TrySetText(string.Join(Environment.NewLine, vm.TestLogs.Select(l => l.Formatted))))
            vm.AppendLog(LogSeverity.Success, $"Copied {vm.TestLogs.Count} test log line(s) to clipboard.");
        else
            vm.AppendLog(LogSeverity.Warning, "Clipboard busy — could not copy test logs.");
    }

    private void OnCopyAllDevLogsClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is not WorkspaceViewModel vm || vm.FilteredDevConsoleLines.Count == 0) return;
        if (OrionStudio.UI.Services.SafeClipboard.TrySetText(string.Join(Environment.NewLine, vm.FilteredDevConsoleLines.Select(l => l.Formatted))))
            vm.AppendLog(LogSeverity.Success, $"Copied {vm.FilteredDevConsoleLines.Count} dev console line(s) to clipboard.");
        else
            vm.AppendLog(LogSeverity.Warning, "Clipboard busy — could not copy dev console logs.");
    }

    private void OnDevConsoleInputKeyDown(object sender, KeyEventArgs e)
    {
        if (e.Key == Key.Enter && DataContext is WorkspaceViewModel vm)
        {
            vm.SendDevConsoleCommandCommand.Execute(null);
            e.Handled = true;
        }
    }

    private void OnCopySelectedLogsClick(object sender, RoutedEventArgs e)
    {
        var lb = GetActiveLogListBox(sender);
        if (lb is null || lb.SelectedItems.Count == 0) return;
        var lines = lb.SelectedItems.Cast<object>().Select(FormatLogObject).Where(s => !string.IsNullOrEmpty(s));
        var text = string.Join(Environment.NewLine, lines);
        if (!string.IsNullOrEmpty(text))
            OrionStudio.UI.Services.SafeClipboard.TrySetText(text);
    }

    private void OnLogListKeyDown(object sender, KeyEventArgs e)
    {
        if (e.Key == Key.C && (Keyboard.Modifiers & ModifierKeys.Control) == ModifierKeys.Control)
        {
            OnCopySelectedLogsClick(sender, e);
            e.Handled = true;
        }
    }

    private void OnLogListDoubleClick(object sender, MouseButtonEventArgs e)
    {
        if (sender is ListBox lb && lb.SelectedItem is not null)
            TryJumpOrCopyLogLine(FormatLogObject(lb.SelectedItem));
    }

    private void OnJumpToSelectedLogClick(object sender, RoutedEventArgs e)
    {
        var lb = GetActiveLogListBox(sender);
        if (lb?.SelectedItem is not null)
            TryJumpOrCopyLogLine(FormatLogObject(lb.SelectedItem));
    }

    private void TryJumpOrCopyLogLine(string lineText)
    {
        if (string.IsNullOrWhiteSpace(lineText) || DataContext is not WorkspaceViewModel vm) return;

        string? fileRef = null;
        int lineNum = 0;

        // 1. Python traceback: File "C:\path\mod.py", line 42
        var mPyTrace = System.Text.RegularExpressions.Regex.Match(lineText, @"File\s+""([^""]+)"",\s+line\s+(\d+)", System.Text.RegularExpressions.RegexOptions.IgnoreCase);
        if (mPyTrace.Success)
        {
            fileRef = mPyTrace.Groups[1].Value;
            int.TryParse(mPyTrace.Groups[2].Value, out lineNum);
        }

        // 2. C# MSBuild: path\File.cs(42,10): error CS...
        if (lineNum == 0)
        {
            var mCs = System.Text.RegularExpressions.Regex.Match(lineText, @"([A-Za-z]:\\[^\(\r\n]+?\.(?:cs|py|luau|lua)|[^\s:\(\""]+?\.(?:cs|py|luau|lua))\((\d+)(?:,\d+)?\)", System.Text.RegularExpressions.RegexOptions.IgnoreCase);
            if (mCs.Success)
            {
                fileRef = mCs.Groups[1].Value;
                int.TryParse(mCs.Groups[2].Value, out lineNum);
            }
        }

        // 3. Python / Luau / generic: file.py:42 or file.luau:42:5
        if (lineNum == 0)
        {
            var mColon = System.Text.RegularExpressions.Regex.Match(lineText, @"([A-Za-z]:\\[^:\r\n]+?\.(?:py|cs|luau|lua)|[^\s:\""]+?\.(?:py|cs|luau|lua)):(\d+)", System.Text.RegularExpressions.RegexOptions.IgnoreCase);
            if (mColon.Success)
            {
                fileRef = mColon.Groups[1].Value;
                int.TryParse(mColon.Groups[2].Value, out lineNum);
            }
        }

        // 4. Fallback: "line 42" in currently open editor
        if (lineNum == 0)
        {
            var mLineOnly = System.Text.RegularExpressions.Regex.Match(lineText, @"\bline\s+(\d+)\b", System.Text.RegularExpressions.RegexOptions.IgnoreCase);
            if (mLineOnly.Success)
                int.TryParse(mLineOnly.Groups[1].Value, out lineNum);
        }

        string? resolvedPath = ResolveProjectFile(fileRef, vm.ActiveProject?.RootDirectory);
        if (!string.IsNullOrEmpty(resolvedPath))
            vm.OpenFile(resolvedPath);

        if (lineNum > 0)
        {
            Dispatcher.BeginInvoke(System.Windows.Threading.DispatcherPriority.Background, () =>
            {
                if (_activeLuauEditor is null || _activeLuauEditor.Document is null) return;
                var targetLine = Math.Clamp(lineNum, 1, _activeLuauEditor.Document.LineCount);
                var docLine = _activeLuauEditor.Document.GetLineByNumber(targetLine);
                _activeLuauEditor.Select(docLine.Offset, docLine.Length);
                _activeLuauEditor.ScrollToLine(targetLine);
                _activeLuauEditor.Focus();
            });
            return;
        }

        // No file/line found -> copy line to clipboard for quick pasting/debugging
        if (OrionStudio.UI.Services.SafeClipboard.TrySetText(lineText))
            vm.AppendLog(LogSeverity.Debug, "Copied selected log line to clipboard.");
    }

    private static string? ResolveProjectFile(string? fileRef, string? rootDir)
    {
        if (string.IsNullOrWhiteSpace(fileRef)) return null;
        if (System.IO.File.Exists(fileRef)) return fileRef;
        if (!string.IsNullOrWhiteSpace(rootDir) && System.IO.Directory.Exists(rootDir))
        {
            var combined = System.IO.Path.Combine(rootDir, fileRef);
            if (System.IO.File.Exists(combined)) return combined;
            var fileName = System.IO.Path.GetFileName(fileRef);
            var match = System.IO.Directory.EnumerateFiles(rootDir, fileName, System.IO.SearchOption.AllDirectories).FirstOrDefault();
            if (!string.IsNullOrEmpty(match)) return match;
        }
        return null;
    }

    // === Project Explorer Drag & Drop (External Files/Folders + Internal Move) ===
    private Point _treeDragStart;
    private ProjectTreeNode? _treeDraggedNode;
    private const string InternalNodeDragFormat = "OrionStudio.ProjectTreeNode";

    private void OnProjectTreePreviewMouseDown(object sender, MouseButtonEventArgs e)
    {
        _treeDragStart = e.GetPosition(null);
        _treeDraggedNode = FindVisualParent<TreeViewItem>(e.OriginalSource as DependencyObject)?.DataContext as ProjectTreeNode;
    }

    private void OnProjectTreePreviewMouseMove(object sender, MouseEventArgs e)
    {
        if (e.LeftButton != MouseButtonState.Pressed || _treeDraggedNode is null) return;
        if (string.IsNullOrWhiteSpace(_treeDraggedNode.FullPath)) return;
        var pos = e.GetPosition(null);
        if (Math.Abs(pos.X - _treeDragStart.X) < SystemParameters.MinimumHorizontalDragDistance &&
            Math.Abs(pos.Y - _treeDragStart.Y) < SystemParameters.MinimumVerticalDragDistance)
            return;

        var data = new DataObject(InternalNodeDragFormat, _treeDraggedNode);
        DragDrop.DoDragDrop(ProjectTreeView, data, DragDropEffects.Move);
        _treeDraggedNode = null;
    }

    private void OnProjectTreeDragOver(object sender, DragEventArgs e)
    {
        if (e.Data.GetDataPresent(InternalNodeDragFormat))
            e.Effects = DragDropEffects.Move;
        else if (e.Data.GetDataPresent(DataFormats.FileDrop))
            e.Effects = DragDropEffects.Copy;
        else
            e.Effects = DragDropEffects.None;
        e.Handled = true;
    }

    private void OnProjectTreeDrop(object sender, DragEventArgs e)
    {
        if (DataContext is not WorkspaceViewModel vm || vm.ActiveProject is null) return;

        var targetNode = FindVisualParent<TreeViewItem>(e.OriginalSource as DependencyObject)?.DataContext as ProjectTreeNode;

        if (e.Data.GetDataPresent(InternalNodeDragFormat) &&
            e.Data.GetData(InternalNodeDragFormat) is ProjectTreeNode dragged &&
            !string.IsNullOrWhiteSpace(dragged.FullPath))
        {
            // Dropping onto empty space in the tree cancels the drag instead of moving the item out to project root (hidden from Explorer).
            if (targetNode is null)
            {
                e.Handled = true;
                return;
            }
            var targetDir = ResolveDropTargetDirectory(targetNode, vm.ActiveProject.RootDirectory);
            try
            {
                var srcFull = System.IO.Path.GetFullPath(dragged.FullPath);
                var dstDirFull = System.IO.Path.GetFullPath(targetDir);
                var name = System.IO.Path.GetFileName(srcFull.TrimEnd('\\', '/'));
                var dstPath = System.IO.Path.Combine(dstDirFull, name);

                if (string.Equals(srcFull, dstPath, StringComparison.OrdinalIgnoreCase))
                {
                    e.Handled = true;
                    return;
                }

                if (System.IO.Directory.Exists(srcFull))
                {
                    if (dstDirFull.StartsWith(srcFull + System.IO.Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
                    {
                        vm.AppendLog(LogSeverity.Warning, "Cannot move a folder into itself.");
                        e.Handled = true;
                        return;
                    }
                    System.IO.Directory.Move(srcFull, dstPath);
                    vm.UpdateOpenTabsPathPrefix(srcFull, dstPath);
                    vm.AppendLog(LogSeverity.Success, $"Moved folder '{name}' → {System.IO.Path.GetRelativePath(vm.ActiveProject.RootDirectory, dstDirFull)}");
                }
                else if (System.IO.File.Exists(srcFull))
                {
                    System.IO.Directory.CreateDirectory(dstDirFull);
                    System.IO.File.Move(srcFull, dstPath, overwrite: true);
                    vm.UpdateOpenTabsPathPrefix(srcFull, dstPath);
                    vm.AppendLog(LogSeverity.Success, $"Moved '{name}' → {System.IO.Path.GetRelativePath(vm.ActiveProject.RootDirectory, dstDirFull)}");
                }
                vm.RefreshProjectTree();
            }
            catch (Exception ex)
            {
                vm.AppendLog(LogSeverity.Error, $"Move failed: {ex.Message}");
            }
            e.Handled = true;
            return;
        }

        var fileDropDir = ResolveDropTargetDirectory(targetNode, vm.ActiveProject.RootDirectory);
        if (e.Data.GetDataPresent(DataFormats.FileDrop) &&
            e.Data.GetData(DataFormats.FileDrop) is string[] droppedPaths &&
            droppedPaths.Length > 0)
        {
            int copied = 0;
            foreach (var src in droppedPaths)
            {
                try
                {
                    if (System.IO.Directory.Exists(src))
                    {
                        var folderName = System.IO.Path.GetFileName(src.TrimEnd('\\', '/'));
                        var dstFolder = System.IO.Path.Combine(fileDropDir, folderName);
                        CopyDirectoryRecursive(src, dstFolder);
                        copied++;
                    }
                    else if (System.IO.File.Exists(src))
                    {
                        System.IO.Directory.CreateDirectory(fileDropDir);
                        var dstFile = System.IO.Path.Combine(fileDropDir, System.IO.Path.GetFileName(src));
                        System.IO.File.Copy(src, dstFile, overwrite: true);
                        copied++;
                    }
                }
                catch (Exception ex)
                {
                    vm.AppendLog(LogSeverity.Error, $"Import failed for '{System.IO.Path.GetFileName(src)}': {ex.Message}");
                }
            }
            if (copied > 0)
            {
                vm.RefreshProjectTree();
                vm.AppendLog(LogSeverity.Success, $"Imported {copied} item(s) into {System.IO.Path.GetRelativePath(vm.ActiveProject.RootDirectory, fileDropDir)}.");
            }
            e.Handled = true;
        }
    }

    private static string ResolveDropTargetDirectory(ProjectTreeNode? node, string projectRoot)
    {
        if (node is not null && !string.IsNullOrWhiteSpace(node.FullPath))
        {
            if (node.IsFolder && System.IO.Directory.Exists(node.FullPath))
                return node.FullPath;
            var parent = System.IO.Path.GetDirectoryName(node.FullPath);
            if (!string.IsNullOrEmpty(parent) && System.IO.Directory.Exists(parent))
                return parent;
        }
        return projectRoot;
    }

    private static void CopyDirectoryRecursive(string sourceDir, string destDir)
    {
        System.IO.Directory.CreateDirectory(destDir);
        foreach (var file in System.IO.Directory.GetFiles(sourceDir))
            System.IO.File.Copy(file, System.IO.Path.Combine(destDir, System.IO.Path.GetFileName(file)), overwrite: true);
        foreach (var sub in System.IO.Directory.GetDirectories(sourceDir))
            CopyDirectoryRecursive(sub, System.IO.Path.Combine(destDir, System.IO.Path.GetFileName(sub)));
    }

    private static T? FindVisualParent<T>(DependencyObject? child) where T : DependencyObject
    {
        while (child is not null)
        {
            if (child is T found) return found;
            child = VisualTreeHelper.GetParent(child);
        }
        return null;
    }
}
