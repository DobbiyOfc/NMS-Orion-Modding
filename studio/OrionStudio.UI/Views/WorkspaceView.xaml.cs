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

    private static ICSharpCode.AvalonEdit.TextEditor? FindFocusedTextEditor()
    {
        var cur = Keyboard.FocusedElement as DependencyObject;
        while (cur is not null)
        {
            if (cur is ICSharpCode.AvalonEdit.TextEditor te) return te;
            cur = System.Windows.Media.VisualTreeHelper.GetParent(cur) ?? LogicalTreeHelper.GetParent(cur);
        }
        return null;
    }

    private void OnWorkspacePreviewKeyDown(object sender, KeyEventArgs e)
    {
        var mods = Keyboard.Modifiers;
        bool ctrl = (mods & ModifierKeys.Control) != 0;
        bool shift = (mods & ModifierKeys.Shift) != 0;

        if (e.Key == Key.D && ctrl && shift && DataContext is WorkspaceViewModel devVm)
        {
            devVm.ToggleDeveloperModeCommand.Execute(null);
            if (devVm.IsDeveloperMode)
            {
                devVm.IsBottomPanelVisible = true;
                devVm.ActiveOutputTabIndex = 4;
            }
            e.Handled = true;
            return;
        }

        if (DataContext is not WorkspaceViewModel vm) return;

        // Animation Editor global shortcuts (Ctrl+Z, Ctrl+Y, Ctrl+Shift+Z, Ctrl+S, Delete)
        if (vm.ActiveDocument is AnimationEditorViewModel animVm)
        {
            bool inTextBox = Keyboard.FocusedElement is TextBox;
            if (ctrl && e.Key == Key.Z && !shift)
            {
                animVm.UndoCommand.Execute(null);
                ApplyAnimEditorFrame(animVm.CurrentFrame);
                e.Handled = true;
                return;
            }
            if (ctrl && (e.Key == Key.Y || (e.Key == Key.Z && shift)))
            {
                animVm.RedoCommand.Execute(null);
                ApplyAnimEditorFrame(animVm.CurrentFrame);
                e.Handled = true;
                return;
            }
            if (ctrl && e.Key == Key.S)
            {
                animVm.CompileAndSaveAnimationsCommand.Execute(null);
                e.Handled = true;
                return;
            }
            if (!inTextBox && e.Key == Key.Delete)
            {
                animVm.DeleteKeyframeAtCurrentFrameCommand.Execute(null);
                ApplyAnimEditorFrame(animVm.CurrentFrame);
                e.Handled = true;
                return;
            }
        }

        // Code Editor shortcuts (Ctrl+Z, Ctrl+Y, Ctrl+Shift+Z, Ctrl+S)
        var focusedEditor = FindFocusedTextEditor() ?? (vm.ActiveDocument is LuauDocumentViewModel ? _activeLuauEditor : null);
        if (focusedEditor is not null && ctrl)
        {
            if (e.Key == Key.Z && !shift)
            {
                if (focusedEditor.CanUndo) focusedEditor.Undo();
                e.Handled = true;
                return;
            }
            if (e.Key == Key.Y || (e.Key == Key.Z && shift))
            {
                if (focusedEditor.CanRedo) focusedEditor.Redo();
                e.Handled = true;
                return;
            }
            if (e.Key == Key.S)
            {
                vm.SaveAllCommand.Execute(null);
                e.Handled = true;
                return;
            }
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

    private void OnPakPreviewMenuClick(object sender, RoutedEventArgs e)
    {
        if (DataContext is WorkspaceViewModel vm && PakFilesGrid.SelectedItem is PakFileEntry entry)
            vm.PreviewPakFileCommand.Execute(entry);
    }

    private void OnPakReplaceAssetClick(object sender, RoutedEventArgs e)
    {
        var initialVPath = (PakFilesGrid.SelectedItem as PakFileEntry)?.ArchivePath;
        if (Window.GetWindow(this) is MainWindow main)
            main.OpenAssetReplacerWindow(initialVPath);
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
    private ModelVisual3D? _animMeshVisual;
    private ModelVisual3D? _animOutlineVisual;
    private ModelVisual3D? _animSkeletonVisual;
    private ModelVisual3D? _animGizmoVisual;
    private readonly List<(MeshGeometry3D Mesh, int VertexCount, string ParentBone, Point3D[] RestPositions)> _animEditorSubmeshes = [];
    private List<float[]> _animEditorFrames = [];
    private List<List<(string Name, string Parent, Point3D WorldPos)>> _animEditorJointFrames = [];
    private List<int> _animEditorSampledIndices = [];
    private readonly List<(string Name, string Parent, Point3D WorldPos)> _animEditorRestJointPositions = [];
    private double _animEditorFps = 30.0;
    private System.Windows.Threading.DispatcherTimer? _animEditorTimer;
    private CancellationTokenSource? _animPreviewCts;
    private bool _suppressAnimSliderUpdate;

    // 3D Gizmo interaction state
    private char _activeGizmoAxis = '\0'; // 'X', 'Y', 'Z', or '\0'
    private bool _isDraggingGizmo;
    private Point _gizmoLastMousePos;
    private double _animEditorModelRadius = 1.5;
    private readonly List<(char Axis, MeshGeometry3D Mesh)> _animGizmoAxes = [];
    private readonly List<(char Axis, List<Point3D> Points)> _animGizmoSamplePoints = [];

    private async void OnAnimEditorOpenSceneClick(object sender, RoutedEventArgs e)
    {
        if (sender is not FrameworkElement fe || fe.DataContext is not AnimationEditorViewModel animVm) return;
        var dlg = new Microsoft.Win32.OpenFileDialog
        {
            Title = "Open Compiled .SCENE.MBIN or 3D Model (.GLB/.FBX/.OBJ/.STL)",
            Filter = "All Supported Models (*.SCENE.MBIN;*.glb;*.gltf;*.fbx;*.obj;*.stl)|*.SCENE.MBIN;*.glb;*.gltf;*.fbx;*.obj;*.stl|NMS Scene (*.SCENE.MBIN)|*.SCENE.MBIN|3D Models (*.glb;*.gltf;*.fbx;*.obj;*.stl)|*.glb;*.gltf;*.fbx;*.obj;*.stl|All Files (*.*)|*.*"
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
        if (_animMeshVisual is null || !vp.Children.Contains(_animMeshVisual))
        {
            _animMeshVisual = new ModelVisual3D();
            _animOutlineVisual = new ModelVisual3D();
            _animSkeletonVisual = new ModelVisual3D();
            _animGizmoVisual = new ModelVisual3D();
            vp.Children.Add(_animMeshVisual);
            vp.Children.Add(_animOutlineVisual);
            vp.Children.Add(_animSkeletonVisual);
            vp.Children.Add(_animGizmoVisual);
        }
        animVm.ScenePreviewRequested += (_, scPath) => Dispatcher.Invoke(() => _ = RenderAnimEditorSceneAsync(vp, animVm, scPath, animVm.SelectedClip?.Name));
        animVm.ClipPreviewRequested += (_, clipName) =>
        {
            if (animVm.HasSceneLoaded)
                Dispatcher.Invoke(() => _ = RenderAnimEditorSceneAsync(vp, animVm, animVm.ScenePath, clipName));
        };
        animVm.DraftPreviewRequested += (_, draftPath) =>
        {
            if (animVm.HasSceneLoaded)
                Dispatcher.Invoke(() => _ = RenderAnimEditorSceneAsync(vp, animVm, animVm.ScenePath, null, draftPath));
        };
        animVm.SkeletonOverlayChanged += (_, _) => Dispatcher.Invoke(() =>
        {
            RenderAnimEditorSkeletonOverlay(vp, animVm);
            RenderAnimEditorGizmo(vp, animVm);
        });
        animVm.GizmoModeChanged += (_, _) => Dispatcher.Invoke(() => RenderAnimEditorGizmo(vp, animVm));
        animVm.InteractivePoseChanged += (_, _) => Dispatcher.Invoke(() => ApplyInteractiveBonePose(vp, animVm));
        animVm.PropertyChanged += (_, args) =>
        {
            if (args.PropertyName == nameof(AnimationEditorViewModel.PlaybackSpeed) && _animEditorTimer is not null)
            {
                _animEditorTimer.Interval = TimeSpan.FromMilliseconds(Math.Max(16, 1000.0 / (_animEditorFps * Math.Max(0.1, animVm.PlaybackSpeed))));
            }
        };
        if (animVm.HasSceneLoaded)
            _ = RenderAnimEditorSceneAsync(vp, animVm, animVm.ScenePath, animVm.SelectedClip?.Name);
    }

    private readonly List<(string Name, string Parent, Point3D WorldPos)> _animEditorJointPositions = [];

    private void RenderAnimEditorSkeletonOverlay(HelixViewport3D vp, AnimationEditorViewModel animVm)
    {
        if (_animSkeletonVisual is null) return;
        var skelVisual = _animSkeletonVisual;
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

    private async Task RenderAnimEditorSceneAsync(HelixViewport3D vp, AnimationEditorViewModel animVm, string scenePath, string? clipName, string? draftSpecsPath = null)
    {
        var hostVisual = _animMeshVisual;
        if (hostVisual is null || string.IsNullOrWhiteSpace(scenePath) || !System.IO.File.Exists(scenePath)) return;
        var cli = (Application.Current as App)?.Services.GetService(typeof(OrionCliService)) as OrionCliService;
        if (cli is null || !cli.IsSdkAvailable) return;

        _animPreviewCts?.Cancel();
        _animPreviewCts = new CancellationTokenSource();
        var ct = _animPreviewCts.Token;

        animVm.IsViewportLoading = true;
        animVm.LoadingMessage = string.IsNullOrWhiteSpace(clipName)
            ? $"2/2 Decoding {System.IO.Path.GetFileName(scenePath)}..."
            : $"2/2 Decoding {System.IO.Path.GetFileName(scenePath)} & baking '{clipName}'...";
        try
        {
            var draftStamp = !string.IsNullOrWhiteSpace(draftSpecsPath) ? DateTime.UtcNow.Ticks.ToString() : "";
            var outDir = System.IO.Path.Combine(System.IO.Path.GetTempPath(), "OrionStudioAnimEditorPreview",
                Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(
                    System.Text.Encoding.UTF8.GetBytes($"{scenePath}|{clipName}|{draftStamp}|{System.IO.File.GetLastWriteTimeUtc(scenePath).Ticks}")))[..12]);
            System.IO.Directory.CreateDirectory(outDir);

            var args = new List<string> { "preview-nms-local", scenePath, "--out-dir", outDir, "--max-frames", "48" };
            if (!string.IsNullOrWhiteSpace(clipName))
            {
                args.Add("--anim");
                args.Add(clipName);
            }
            if (!string.IsNullOrWhiteSpace(draftSpecsPath) && System.IO.File.Exists(draftSpecsPath))
            {
                args.Add("--draft-specs");
                args.Add(draftSpecsPath);
            }

            var res = await cli.RunOrionAsync(args.ToArray(), null, ct);
            if (ct.IsCancellationRequested) return;
            if (res.ExitCode != 0)
            {
                animVm.StatusSummary = $"✗ Preview failed: {res.StdErr.Trim()}";
                return;
            }

            animVm.LoadingMessage = "3/3 Building 3D mesh & textures...";
            var meshJsonPath = System.IO.Path.Combine(outDir, "mesh.json");
            if (!System.IO.File.Exists(meshJsonPath)) return;

            using var doc = System.Text.Json.JsonDocument.Parse(await System.IO.File.ReadAllTextAsync(meshJsonPath, ct));
            var root = doc.RootElement;

            _animEditorSubmeshes.Clear();
            _animEditorFrames.Clear();
            _animEditorJointFrames.Clear();
            _animEditorSampledIndices.Clear();
            var group = new Model3DGroup();

            if (root.TryGetProperty("skinning_mode", out var skEl) && skEl.GetString() is string skMode && !string.IsNullOrWhiteSpace(skMode))
                animVm.SkinningModeBadge = skMode;

            _animEditorFps = root.TryGetProperty("fps", out var fpsEl) ? Math.Max(1.0, fpsEl.GetDouble()) : 30.0;
            int totalFrameCount = root.TryGetProperty("frame_count", out var fcEl) ? fcEl.GetInt32() : 0;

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
                    if (sm.TryGetProperty("base_rgba", out var rgbaEl) && rgbaEl.ValueKind == System.Text.Json.JsonValueKind.Array)
                    {
                        var c = rgbaEl.EnumerateArray().Select(x => x.GetDouble()).ToArray();
                        if (c.Length >= 3)
                        {
                            byte r = (byte)Math.Clamp(c[0] * 255.0, 20, 255);
                            byte g = (byte)Math.Clamp(c[1] * 255.0, 20, 255);
                            byte b = (byte)Math.Clamp(c[2] * 255.0, 20, 255);
                            mat = new DiffuseMaterial(new SolidColorBrush(Color.FromRgb(r, g, b)));
                        }
                    }
                    if (sm.TryGetProperty("diffuse_png", out var pngEl) && pngEl.GetString() is string pngPath && System.IO.File.Exists(pngPath))
                    {
                        var bmp = new System.Windows.Media.Imaging.BitmapImage();
                        bmp.BeginInit();
                        bmp.CacheOption = System.Windows.Media.Imaging.BitmapCacheOption.OnLoad;
                        bmp.UriSource = new Uri(pngPath);
                        bmp.EndInit();
                        bmp.Freeze();

                        var brush = new ImageBrush(bmp)
                        {
                            Viewport = new Rect(0, 0, 1, 1),
                            ViewportUnits = BrushMappingMode.Absolute,
                            Viewbox = new Rect(0, 0, 1, 1),
                            ViewboxUnits = BrushMappingMode.RelativeToBoundingBox,
                            TileMode = TileMode.Tile
                        };
                        var mg = new MaterialGroup();
                        mg.Children.Add(new DiffuseMaterial(brush));
                        mg.Children.Add(new SpecularMaterial(Brushes.White, 24));
                        mat = mg;
                    }

                    var pbone = sm.TryGetProperty("parent_bone", out var pbEl) ? pbEl.GetString() ?? "" : "";
                    var restPts = new Point3D[mesh.Positions.Count];
                    mesh.Positions.CopyTo(restPts, 0);
                    group.Children.Add(new GeometryModel3D(mesh, mat) { BackMaterial = mat });
                    _animEditorSubmeshes.Add((mesh, posList.Length / 3, pbone, restPts));
                }
            }

            if (root.TryGetProperty("frames", out var framesEl) && framesEl.ValueKind == System.Text.Json.JsonValueKind.Array)
            {
                foreach (var f in framesEl.EnumerateArray())
                    _animEditorFrames.Add(f.EnumerateArray().Select(x => (float)x.GetDouble()).ToArray());
            }

            if (root.TryGetProperty("sampled_frame_indices", out var sfiEl) && sfiEl.ValueKind == System.Text.Json.JsonValueKind.Array)
            {
                foreach (var idx in sfiEl.EnumerateArray())
                    _animEditorSampledIndices.Add(idx.GetInt32());
            }

            if (root.TryGetProperty("joint_frames", out var jfEl) && jfEl.ValueKind == System.Text.Json.JsonValueKind.Array)
            {
                foreach (var frameArr in jfEl.EnumerateArray())
                {
                    var jlist = new List<(string Name, string Parent, Point3D WorldPos)>();
                    foreach (var j in frameArr.EnumerateArray())
                    {
                        var jname = j.TryGetProperty("name", out var jn) ? jn.GetString() ?? "" : "";
                        var jparent = j.TryGetProperty("parent", out var jp) ? jp.GetString() ?? "" : "";
                        if (j.TryGetProperty("pos", out var posArr) && posArr.ValueKind == System.Text.Json.JsonValueKind.Array)
                        {
                            var coords = posArr.EnumerateArray().Select(x => x.GetDouble()).ToArray();
                            if (coords.Length >= 3)
                                jlist.Add((jname, jparent, new Point3D(coords[0], coords[1], coords[2])));
                        }
                    }
                    _animEditorJointFrames.Add(jlist);
                }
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

            _animEditorRestJointPositions.Clear();
            _animEditorRestJointPositions.AddRange(_animEditorJointPositions);

            var bounds = group.Bounds;
            double diag = bounds.IsEmpty ? 2.0 : Math.Sqrt(bounds.SizeX * bounds.SizeX + bounds.SizeY * bounds.SizeY + bounds.SizeZ * bounds.SizeZ);
            _animEditorModelRadius = Math.Clamp(diag * 0.5, 0.5, 10.0);

            hostVisual.Content = group;
            RenderAnimEditorSkeletonOverlay(vp, animVm);
            RenderAnimEditorGizmo(vp, animVm);
            vp.ZoomExtents(160);

            if (_animEditorFrames.Count > 1)
            {
                _suppressAnimSliderUpdate = true;
                animVm.TimelineMaxFrames = totalFrameCount > 1 ? totalFrameCount - 1 : (_animEditorFrames.Count - 1);
                animVm.CurrentFrame = 0;
                _suppressAnimSliderUpdate = false;
                StartAnimEditorTimer(animVm);
            }
            else
            {
                _animEditorTimer?.Stop();
                animVm.IsPlaying = false;
            }
        }
        catch (OperationCanceledException)
        {
            // Superseded by newer clip/model selection
        }
        catch (Exception ex)
        {
            animVm.StatusSummary = $"✗ 3D Viewport error: {ex.Message}";
        }
        finally
        {
            animVm.IsViewportLoading = false;
            if (!string.IsNullOrWhiteSpace(draftSpecsPath) && System.IO.File.Exists(draftSpecsPath))
            {
                try { System.IO.File.Delete(draftSpecsPath); } catch { /* ignore */ }
            }
        }
    }

    private void StartAnimEditorTimer(AnimationEditorViewModel animVm)
    {
        _animEditorTimer?.Stop();
        _animEditorTimer = new System.Windows.Threading.DispatcherTimer
        {
            Interval = TimeSpan.FromMilliseconds(Math.Max(16, 1000.0 / (_animEditorFps * Math.Max(0.1, animVm.PlaybackSpeed))))
        };
        _animEditorTimer.Tick += (_, _) =>
        {
            if (!animVm.IsPlaying || _animEditorFrames.Count == 0) return;
            int maxF = Math.Max(1, animVm.TimelineMaxFrames);
            int next = animVm.CurrentFrame + 1;
            if (next > maxF)
            {
                if (!animVm.LoopPlayback)
                {
                    animVm.IsPlaying = false;
                    return;
                }
                next = 0;
            }
            _suppressAnimSliderUpdate = true;
            animVm.CurrentFrame = next;
            _suppressAnimSliderUpdate = false;
            ApplyAnimEditorFrame(next);
        };
        animVm.IsPlaying = true;
        _animEditorTimer.Start();
    }

    private int ResolveSampledFrameIndex(int realFrame)
    {
        if (_animEditorFrames.Count == 0) return -1;
        if (_animEditorSampledIndices.Count != _animEditorFrames.Count)
            return Math.Clamp(realFrame, 0, _animEditorFrames.Count - 1);
        int bestIdx = 0;
        int bestDist = int.MaxValue;
        for (int i = 0; i < _animEditorSampledIndices.Count; i++)
        {
            int d = Math.Abs(_animEditorSampledIndices[i] - realFrame);
            if (d < bestDist)
            {
                bestDist = d;
                bestIdx = i;
            }
        }
        return bestIdx;
    }

    private void ApplyAnimEditorFrame(int realFrameIndex)
    {
        if (_animEditorVm is not null && _animEditorVm.HasUnbakedEdits && _animEditorViewport is not null)
        {
            ApplyInterpolatedTracksAtFrame(_animEditorViewport, _animEditorVm, realFrameIndex);
            return;
        }
        int sampleIdx = ResolveSampledFrameIndex(realFrameIndex);
        if (sampleIdx < 0 || sampleIdx >= _animEditorFrames.Count || _animEditorSubmeshes.Count == 0) return;
        var pos = _animEditorFrames[sampleIdx];
        int offset = 0;
        foreach (var (smMesh, vcount, _, _) in _animEditorSubmeshes)
        {
            int needed = vcount * 3;
            if (offset + needed > pos.Length) break;
            var col = new Point3DCollection(vcount);
            for (int i = 0; i < needed; i += 3)
                col.Add(new Point3D(pos[offset + i], pos[offset + i + 1], pos[offset + i + 2]));
            smMesh.Positions = col;
            offset += needed;
        }
        if (sampleIdx < _animEditorJointFrames.Count && _animEditorViewport is not null && _animEditorVm is not null)
        {
            _animEditorJointPositions.Clear();
            _animEditorJointPositions.AddRange(_animEditorJointFrames[sampleIdx]);
            RenderAnimEditorSkeletonOverlay(_animEditorViewport, _animEditorVm);
            RenderAnimEditorGizmo(_animEditorViewport, _animEditorVm);
        }
    }

    private void ApplyInterpolatedTracksAtFrame(HelixViewport3D vp, AnimationEditorViewModel animVm, int frame)
    {
        if (_animEditorSubmeshes.Count == 0) return;

        // Compute per-joint transform (and compose parent -> child FK when AffectChildBones is enabled)
        var jointWorldTransforms = new Dictionary<string, Transform3D>(StringComparer.OrdinalIgnoreCase);
        foreach (var j in animVm.Joints)
        {
            Transform3D localTf = Transform3D.Identity;
            if (animVm.TryEvaluateBoneTransformAtFrame(j.Name, frame, out var rx, out var ry, out var rz, out var px, out var py, out var pz, out var sx, out var sy, out var sz))
            {
                var restJoint = _animEditorRestJointPositions.FirstOrDefault(rj => string.Equals(rj.Name, j.Name, StringComparison.OrdinalIgnoreCase));
                var pivot = !string.IsNullOrEmpty(restJoint.Name) ? restJoint.WorldPos : new Point3D(j.PosX, j.PosY, j.PosZ);
                var deltaTrans = new Vector3D(px - j.PosX, py - j.PosY, pz - j.PosZ);

                var tg = new Transform3DGroup();
                tg.Children.Add(new ScaleTransform3D(sx, sy, sz, pivot.X, pivot.Y, pivot.Z));
                tg.Children.Add(new RotateTransform3D(new AxisAngleRotation3D(new Vector3D(1, 0, 0), rx), pivot));
                tg.Children.Add(new RotateTransform3D(new AxisAngleRotation3D(new Vector3D(0, 1, 0), ry), pivot));
                tg.Children.Add(new RotateTransform3D(new AxisAngleRotation3D(new Vector3D(0, 0, 1), rz), pivot));
                tg.Children.Add(new TranslateTransform3D(deltaTrans));
                localTf = tg;
            }

            if (animVm.AffectChildBones &&
                !string.IsNullOrEmpty(j.Parent) &&
                jointWorldTransforms.TryGetValue(j.Parent, out var parentTf) &&
                !ReferenceEquals(parentTf, Transform3D.Identity))
            {
                var composed = new Transform3DGroup();
                composed.Children.Add(localTf);
                composed.Children.Add(parentTf);
                jointWorldTransforms[j.Name] = composed;
            }
            else
            {
                jointWorldTransforms[j.Name] = localTf;
            }
        }

        for (int i = 0; i < _animEditorJointPositions.Count; i++)
        {
            var cur = _animEditorJointPositions[i];
            var rest = _animEditorRestJointPositions.FirstOrDefault(rj => string.Equals(rj.Name, cur.Name, StringComparison.OrdinalIgnoreCase));
            var basePos = !string.IsNullOrEmpty(rest.Name) ? rest.WorldPos : cur.WorldPos;
            if (jointWorldTransforms.TryGetValue(cur.Name, out var jtf) && !ReferenceEquals(jtf, Transform3D.Identity))
                _animEditorJointPositions[i] = (cur.Name, cur.Parent, jtf.Transform(basePos));
            else
                _animEditorJointPositions[i] = (cur.Name, cur.Parent, basePos);
        }

        var rootFallbackBone = animVm.Tracks.FirstOrDefault(t => t.BoneName.Contains("ROOT", StringComparison.OrdinalIgnoreCase) && t.AnimMode == "keyframes")?.BoneName;

        foreach (var (smMesh, _, pbone, restPts) in _animEditorSubmeshes)
        {
            string targetBone = !string.IsNullOrEmpty(pbone) ? pbone : (animVm.SelectedBone?.Name ?? "");
            Transform3D? tf = null;
            if (!string.IsNullOrEmpty(targetBone) && jointWorldTransforms.TryGetValue(targetBone, out var foundTf))
                tf = foundTf;
            else if (!string.IsNullOrEmpty(rootFallbackBone) && jointWorldTransforms.TryGetValue(rootFallbackBone, out var rootTf))
                tf = rootTf;

            if (tf is null || ReferenceEquals(tf, Transform3D.Identity))
            {
                smMesh.Positions = new Point3DCollection(restPts);
                continue;
            }

            var col = new Point3DCollection(restPts.Length);
            for (int i = 0; i < restPts.Length; i++)
                col.Add(tf.Transform(restPts[i]));
            smMesh.Positions = col;
        }
        RenderAnimEditorSkeletonOverlay(vp, animVm);
        RenderAnimEditorGizmo(vp, animVm);
    }

    private void RenderAnimEditorOutline(AnimationEditorViewModel animVm)
    {
        if (_animOutlineVisual is null) return;
        if (animVm.SelectedBone is null || _animEditorSubmeshes.Count == 0)
        {
            _animOutlineVisual.Content = null;
            return;
        }

        string boneName = animVm.SelectedBone.Name;
        var affectedBones = animVm.GetAffectedBoneNames(boneName);
        bool isRoot = animVm.AffectChildBones && boneName.Contains("ROOT", StringComparison.OrdinalIgnoreCase);
        double thickness = Math.Clamp(_animEditorModelRadius * 0.015, 0.008, 0.045);

        var outlineBrush = new SolidColorBrush(Color.FromRgb(255, 200, 40));
        var outlineMat = new MaterialGroup();
        outlineMat.Children.Add(new DiffuseMaterial(outlineBrush));
        outlineMat.Children.Add(new EmissiveMaterial(outlineBrush));

        var group = new Model3DGroup();
        foreach (var (smMesh, _, pbone, _) in _animEditorSubmeshes)
        {
            bool match = isRoot || affectedBones.Contains(pbone) || (animVm.AffectChildBones && string.IsNullOrEmpty(pbone));
            if (!match) continue;

            var positions = smMesh.Positions;
            var indices = smMesh.TriangleIndices;
            int count = positions.Count;
            if (count == 0 || indices.Count < 3) continue;

            var norms = new Vector3D[count];
            for (int i = 0; i + 2 < indices.Count; i += 3)
            {
                int i0 = indices[i], i1 = indices[i + 1], i2 = indices[i + 2];
                if ((uint)i0 >= (uint)count || (uint)i1 >= (uint)count || (uint)i2 >= (uint)count) continue;
                var fn = Vector3D.CrossProduct(positions[i1] - positions[i0], positions[i2] - positions[i0]);
                norms[i0] += fn;
                norms[i1] += fn;
                norms[i2] += fn;
            }

            var inflated = new Point3DCollection(count);
            for (int i = 0; i < count; i++)
            {
                var n = norms[i];
                if (n.LengthSquared > 1e-12)
                    n.Normalize();
                else
                    n = new Vector3D(0, 1, 0);
                inflated.Add(positions[i] + n * thickness);
            }

            var outlineMesh = new MeshGeometry3D
            {
                Positions = inflated,
                TriangleIndices = indices
            };
            group.Children.Add(new GeometryModel3D(outlineMesh, null) { BackMaterial = outlineMat });
        }

        _animOutlineVisual.Content = group.Children.Count > 0 ? group : null;
    }

    private void RenderAnimEditorGizmo(HelixViewport3D vp, AnimationEditorViewModel animVm)
    {
        RenderAnimEditorOutline(animVm);
        if (_animGizmoVisual is null) return;
        var gizmoVisual = _animGizmoVisual;
        _animGizmoAxes.Clear();
        _animGizmoSamplePoints.Clear();

        if (animVm.SelectedBone is null || animVm.ActiveTool == "Select")
        {
            gizmoVisual.Content = null;
            return;
        }

        var center = new Point3D(animVm.DetailLocX, animVm.DetailLocY, animVm.DetailLocZ);
        var found = _animEditorJointPositions.FirstOrDefault(j => string.Equals(j.Name, animVm.SelectedBone.Name, StringComparison.OrdinalIgnoreCase));
        if (!string.IsNullOrEmpty(found.Name))
            center = found.WorldPos;

        var group = new Model3DGroup();
        double gizmoScale = Math.Clamp(_animEditorModelRadius * 0.65, 0.55, 3.2);
        double rad = gizmoScale * 0.032;

        Material MakeAxisMat(char axis)
        {
            bool hot = _activeGizmoAxis == axis;
            var col = axis switch
            {
                'X' => hot ? Color.FromRgb(255, 160, 160) : Color.FromRgb(248, 68, 68),
                'Y' => hot ? Color.FromRgb(160, 255, 185) : Color.FromRgb(34, 211, 94),
                _ => hot ? Color.FromRgb(165, 210, 255) : Color.FromRgb(59, 150, 255),
            };
            var mg = new MaterialGroup();
            mg.Children.Add(new DiffuseMaterial(new SolidColorBrush(col)));
            mg.Children.Add(new EmissiveMaterial(new SolidColorBrush(col)));
            return mg;
        }

        if (animVm.ActiveTool == "Move")
        {
            void AddArrow(char axis, Vector3D dir)
            {
                var mb = new MeshBuilder(false, false);
                var tip = center + dir * gizmoScale;
                mb.AddArrow(center, tip, rad * 2.4, 3.2, 12);
                mb.AddSphere(tip, rad * 2.4, 10, 10);
                var m = mb.ToMesh();
                _animGizmoAxes.Add((axis, m));
                var pts = new List<Point3D>();
                for (int i = 1; i <= 10; i++)
                    pts.Add(center + dir * (gizmoScale * i / 10.0));
                _animGizmoSamplePoints.Add((axis, pts));
                group.Children.Add(new GeometryModel3D(m, MakeAxisMat(axis)));
            }
            AddArrow('X', new Vector3D(1, 0, 0));
            AddArrow('Y', new Vector3D(0, 1, 0));
            AddArrow('Z', new Vector3D(0, 0, 1));
        }
        else if (animVm.ActiveTool == "Rotate")
        {
            void AddRing(char axis, Vector3D u, Vector3D v)
            {
                var mb = new MeshBuilder(false, false);
                int segs = 36;
                double r = gizmoScale * 0.92;
                var pts = new List<Point3D>(segs + 1);
                for (int i = 0; i <= segs; i++)
                {
                    double a = 2.0 * Math.PI * i / segs;
                    pts.Add(center + u * (r * Math.Cos(a)) + v * (r * Math.Sin(a)));
                }
                mb.AddTube(pts, rad * 1.4, 10, false);
                // Add visible grabber handle spheres at 0° and 90° on the ring
                mb.AddSphere(pts[0], rad * 2.2, 10, 10);
                mb.AddSphere(pts[segs / 4], rad * 2.2, 10, 10);
                var m = mb.ToMesh();
                _animGizmoAxes.Add((axis, m));
                _animGizmoSamplePoints.Add((axis, pts));
                group.Children.Add(new GeometryModel3D(m, MakeAxisMat(axis)));
            }
            AddRing('X', new Vector3D(0, 1, 0), new Vector3D(0, 0, 1));
            AddRing('Y', new Vector3D(1, 0, 0), new Vector3D(0, 0, 1));
            AddRing('Z', new Vector3D(1, 0, 0), new Vector3D(0, 1, 0));
        }

        gizmoVisual.Content = group;
    }

    private void ApplyInteractiveBonePose(HelixViewport3D vp, AnimationEditorViewModel animVm)
    {
        if (animVm.SelectedBone is null || _animEditorSubmeshes.Count == 0) return;
        animVm.IsPlaying = false;

        var boneName = animVm.SelectedBone.Name;
        var restJoint = _animEditorRestJointPositions.FirstOrDefault(j => string.Equals(j.Name, boneName, StringComparison.OrdinalIgnoreCase));
        var pivot = !string.IsNullOrEmpty(restJoint.Name)
            ? restJoint.WorldPos
            : new Point3D(animVm.SelectedBone.PosX, animVm.SelectedBone.PosY, animVm.SelectedBone.PosZ);

        var deltaTrans = new Vector3D(
            animVm.DetailLocX - animVm.SelectedBone.PosX,
            animVm.DetailLocY - animVm.SelectedBone.PosY,
            animVm.DetailLocZ - animVm.SelectedBone.PosZ);

        var rotGroup = new Transform3DGroup();
        rotGroup.Children.Add(new ScaleTransform3D(animVm.DetailScaleX, animVm.DetailScaleY, animVm.DetailScaleZ, pivot.X, pivot.Y, pivot.Z));
        rotGroup.Children.Add(new RotateTransform3D(new AxisAngleRotation3D(new Vector3D(1, 0, 0), animVm.KeyframeRotX), pivot));
        rotGroup.Children.Add(new RotateTransform3D(new AxisAngleRotation3D(new Vector3D(0, 1, 0), animVm.KeyframeRotY), pivot));
        rotGroup.Children.Add(new RotateTransform3D(new AxisAngleRotation3D(new Vector3D(0, 0, 1), animVm.KeyframeRotZ), pivot));
        rotGroup.Children.Add(new TranslateTransform3D(deltaTrans));

        var affectedBones = animVm.GetAffectedBoneNames(boneName);
        bool isRoot = animVm.AffectChildBones && boneName.Contains("ROOT", StringComparison.OrdinalIgnoreCase);
        foreach (var (smMesh, _, pbone, restPts) in _animEditorSubmeshes)
        {
            bool match = isRoot || affectedBones.Contains(pbone) || (animVm.AffectChildBones && string.IsNullOrEmpty(pbone));
            if (!match)
            {
                smMesh.Positions = new Point3DCollection(restPts);
                continue;
            }
            var col = new Point3DCollection(restPts.Length);
            for (int i = 0; i < restPts.Length; i++)
                col.Add(rotGroup.Transform(restPts[i]));
            smMesh.Positions = col;
        }

        // Update selected bone (and child bone) marker positions
        for (int i = 0; i < _animEditorJointPositions.Count; i++)
        {
            var cur = _animEditorJointPositions[i];
            var rj = _animEditorRestJointPositions.FirstOrDefault(j => string.Equals(j.Name, cur.Name, StringComparison.OrdinalIgnoreCase));
            var basePos = !string.IsNullOrEmpty(rj.Name) ? rj.WorldPos : cur.WorldPos;
            _animEditorJointPositions[i] = affectedBones.Contains(cur.Name)
                ? (cur.Name, cur.Parent, rotGroup.Transform(basePos))
                : (cur.Name, cur.Parent, basePos);
        }
        RenderAnimEditorSkeletonOverlay(vp, animVm);
        RenderAnimEditorGizmo(vp, animVm);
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

    private bool _isScrubbingRuler;

    private void ScrubDopeSheetAtPoint(FrameworkElement ruler, Point pt)
    {
        if (_animEditorVm is null || ruler.ActualWidth <= 1) return;
        _animEditorVm.IsPlaying = false;
        double frac = Math.Clamp(pt.X / ruler.ActualWidth, 0.0, 1.0);
        int frame = (int)Math.Round(frac * Math.Max(1, _animEditorVm.TimelineMaxFrames));
        _animEditorVm.CurrentFrame = frame;
        ApplyAnimEditorFrame(frame);
    }

    private void OnDopeSheetRulerMouseDown(object sender, System.Windows.Input.MouseButtonEventArgs e)
    {
        if (sender is not FrameworkElement fe || e.ChangedButton != System.Windows.Input.MouseButton.Left) return;
        _isScrubbingRuler = true;
        fe.CaptureMouse();
        ScrubDopeSheetAtPoint(fe, e.GetPosition(fe));
    }

    private void OnDopeSheetRulerMouseMove(object sender, System.Windows.Input.MouseEventArgs e)
    {
        if (!_isScrubbingRuler || sender is not FrameworkElement fe) return;
        ScrubDopeSheetAtPoint(fe, e.GetPosition(fe));
    }

    private void OnDopeSheetRulerMouseUp(object sender, System.Windows.Input.MouseButtonEventArgs e)
    {
        if (!_isScrubbingRuler || sender is not FrameworkElement fe) return;
        _isScrubbingRuler = false;
        fe.ReleaseMouseCapture();
    }

    private Grid? _dopeSheetRulerGrid;
    private bool _isDraggingKeyframe;
    private int _dragKeyframeCurrentFrame;
    private string _dragKeyframeBoneName = string.Empty;
    private bool _dragKeyframeUndoPushed;

    private void OnDopeSheetRulerGridLoaded(object sender, RoutedEventArgs e)
    {
        if (sender is Grid g)
            _dopeSheetRulerGrid = g;
    }

    private void OnDopeSheetKeyframeClick(object sender, System.Windows.Input.MouseButtonEventArgs e)
    {
        if (_animEditorVm is null || sender is not FrameworkElement fe || fe.DataContext is not DopeSheetKeyframe kf) return;
        _animEditorVm.IsPlaying = false;
        if (!string.IsNullOrEmpty(kf.BoneName))
            _animEditorVm.SelectBoneByName(kf.BoneName);
        _animEditorVm.CurrentFrame = kf.Frame;
        ApplyAnimEditorFrame(kf.Frame);

        if (_dopeSheetRulerGrid is not null)
        {
            _isDraggingKeyframe = true;
            _dragKeyframeCurrentFrame = kf.Frame;
            _dragKeyframeBoneName = kf.BoneName;
            _dragKeyframeUndoPushed = false;
            _dopeSheetRulerGrid.CaptureMouse();
        }
        e.Handled = true;
    }

    private void OnDopeSheetRulerGridMouseMove(object sender, System.Windows.Input.MouseEventArgs e)
    {
        if (!_isDraggingKeyframe || _animEditorVm is null || _dopeSheetRulerGrid is null || _dopeSheetRulerGrid.ActualWidth <= 1) return;
        var pt = e.GetPosition(_dopeSheetRulerGrid);
        double frac = Math.Clamp(pt.X / _dopeSheetRulerGrid.ActualWidth, 0.0, 1.0);
        int targetFrame = (int)Math.Round(frac * Math.Max(1, _animEditorVm.TimelineMaxFrames));
        if (targetFrame != _dragKeyframeCurrentFrame)
        {
            _dragKeyframeCurrentFrame = _animEditorVm.MoveKeyframe(
                _dragKeyframeBoneName,
                _dragKeyframeCurrentFrame,
                targetFrame,
                recordUndo: !_dragKeyframeUndoPushed);
            _dragKeyframeUndoPushed = true;
            ApplyAnimEditorFrame(_dragKeyframeCurrentFrame);
        }
        e.Handled = true;
    }

    private void OnDopeSheetRulerGridMouseUp(object sender, System.Windows.Input.MouseButtonEventArgs e)
    {
        if (!_isDraggingKeyframe) return;
        _isDraggingKeyframe = false;
        _dopeSheetRulerGrid?.ReleaseMouseCapture();
        e.Handled = true;
    }

    private void OnDopeSheetBoneRowClick(object sender, System.Windows.Input.MouseButtonEventArgs e)
    {
        if (_animEditorVm is null || sender is not FrameworkElement fe || fe.DataContext is not DopeSheetRow row) return;
        _animEditorVm.SelectBoneByName(row.BoneName);
        if (_animEditorViewport is not null)
        {
            RenderAnimEditorSkeletonOverlay(_animEditorViewport, _animEditorVm);
            RenderAnimEditorGizmo(_animEditorViewport, _animEditorVm);
        }
    }

    private void OnAnimEditorViewportMouseDown(object sender, System.Windows.Input.MouseButtonEventArgs e)
    {
        if (sender is not HelixViewport3D vp || _animEditorVm is null) return;
        if (e.ChangedButton != System.Windows.Input.MouseButton.Left) return;
        var pt = e.GetPosition(vp);
        if (!vp.Viewport.Point2DtoPoint3D(pt, out var pointNear, out var pointFar)) return;

        var origin = pointNear;
        var dir = pointFar - pointNear;
        if (dir.LengthSquared < 1e-12) return;
        dir.Normalize();

        // 1. Check 3D Gizmo ray proximity first (works even if mesh occludes part of the gizmo!)
        if (_animGizmoSamplePoints.Count > 0 && _animEditorVm.ActiveTool is "Move" or "Rotate")
        {
            char bestAxis = '\0';
            double bestAxisDist = Math.Clamp(_animEditorModelRadius * 0.14, 0.08, 0.45);
            foreach (var (axis, pts) in _animGizmoSamplePoints)
            {
                foreach (var gp in pts)
                {
                    var v = gp - origin;
                    double proj = Vector3D.DotProduct(v, dir);
                    if (proj < 0) continue;
                    double d = (gp - (origin + dir * proj)).Length;
                    if (d < bestAxisDist)
                    {
                        bestAxisDist = d;
                        bestAxis = axis;
                    }
                }
            }
            if (bestAxis != '\0')
            {
                _activeGizmoAxis = bestAxis;
                _isDraggingGizmo = true;
                _gizmoLastMousePos = pt;
                _animEditorVm.BeginGizmoDrag();
                vp.IsRotationEnabled = false;
                vp.CaptureMouse();
                RenderAnimEditorGizmo(vp, _animEditorVm);
                e.Handled = true;
                return;
            }
        }

        if (_animEditorJointPositions.Count == 0) return;

        // 2. Otherwise pick closest joint to click ray
        string? bestName = null;
        double bestDist = Math.Clamp(_animEditorModelRadius * 0.2, 0.18, 0.5);
        foreach (var (name, _, pos) in _animEditorJointPositions)
        {
            var v = pos - origin;
            double proj = Vector3D.DotProduct(v, dir);
            if (proj < 0) continue;
            var closest = origin + dir * proj;
            double d = (pos - closest).Length;
            if (d < bestDist)
            {
                bestDist = d;
                bestName = name;
            }
        }
        if (!string.IsNullOrEmpty(bestName))
        {
            _animEditorVm.SelectBoneByName(bestName);
            RenderAnimEditorSkeletonOverlay(vp, _animEditorVm);
            RenderAnimEditorGizmo(vp, _animEditorVm);
        }
    }

    private void OnAnimEditorViewportMouseMove(object sender, System.Windows.Input.MouseEventArgs e)
    {
        if (!_isDraggingGizmo || _animEditorVm is null || sender is not HelixViewport3D vp) return;
        var pt = e.GetPosition(vp);
        double dx = pt.X - _gizmoLastMousePos.X;
        double dy = pt.Y - _gizmoLastMousePos.Y;
        _gizmoLastMousePos = pt;

        double delta = (dx - dy * 0.7);
        if (_animEditorVm.ActiveTool == "Move")
        {
            var center = new Point3D(_animEditorVm.DetailLocX, _animEditorVm.DetailLocY, _animEditorVm.DetailLocZ);
            if (_animEditorVm.SelectedBone is not null)
            {
                var found = _animEditorJointPositions.FirstOrDefault(j => string.Equals(j.Name, _animEditorVm.SelectedBone.Name, StringComparison.OrdinalIgnoreCase));
                if (!string.IsNullOrEmpty(found.Name))
                    center = found.WorldPos;
            }
            var axisDir = _activeGizmoAxis switch
            {
                'X' => new Vector3D(1, 0, 0),
                'Y' => new Vector3D(0, 1, 0),
                _ => new Vector3D(0, 0, 1)
            };
            var p0 = vp.Viewport.Point3DtoPoint2D(center);
            var p1 = vp.Viewport.Point3DtoPoint2D(center + axisDir);
            var screenAxis = p1 - p0;
            double step = screenAxis.LengthSquared > 4.0
                ? Math.Clamp((dx * screenAxis.X + dy * screenAxis.Y) / screenAxis.LengthSquared, -5.0, 5.0)
                : (dx - dy) * 0.005;

            _animEditorVm.ApplyInteractiveDelta(
                _activeGizmoAxis == 'X' ? step : 0,
                _activeGizmoAxis == 'Y' ? step : 0,
                _activeGizmoAxis == 'Z' ? step : 0,
                0, 0, 0);
        }
        else if (_animEditorVm.ActiveTool == "Rotate")
        {
            double deg = delta * 0.65;
            _animEditorVm.ApplyInteractiveDelta(
                0, 0, 0,
                _activeGizmoAxis == 'X' ? deg : 0,
                _activeGizmoAxis == 'Y' ? deg : 0,
                _activeGizmoAxis == 'Z' ? deg : 0);
        }
        e.Handled = true;
    }

    private void OnAnimEditorViewportMouseUp(object sender, System.Windows.Input.MouseButtonEventArgs e)
    {
        if (!_isDraggingGizmo || sender is not HelixViewport3D vp) return;
        _isDraggingGizmo = false;
        _activeGizmoAxis = '\0';
        vp.ReleaseMouseCapture();
        vp.IsRotationEnabled = true;
        if (_animEditorVm is not null)
        {
            _animEditorVm.EndGizmoDrag();
            RenderAnimEditorGizmo(vp, _animEditorVm);
        }
    }

    private void OnAnimEditorDragOver(object sender, DragEventArgs e)
    {
        if (e.Data.GetDataPresent(DataFormats.FileDrop))
            e.Effects = DragDropEffects.Copy;
        else
            e.Effects = DragDropEffects.None;
        e.Handled = true;
    }

    private async void OnAnimEditorDrop(object sender, DragEventArgs e)
    {
        if (_animEditorVm is null || !e.Data.GetDataPresent(DataFormats.FileDrop)) return;
        if (e.Data.GetData(DataFormats.FileDrop) is not string[] files || files.Length == 0) return;
        var path = files[0];
        var upper = path.ToUpperInvariant();
        if (upper.EndsWith(".ANIM.MBIN") && _animEditorVm.CanCompileScene)
        {
            await _animEditorVm.AttachExternalAnimAsync(path);
        }
        else if (upper.EndsWith(".SCENE.MBIN") || upper.EndsWith(".GLB") || upper.EndsWith(".GLTF") || upper.EndsWith(".FBX") || upper.EndsWith(".OBJ") || upper.EndsWith(".STL"))
        {
            await _animEditorVm.LoadSceneAsync(path);
        }
    }

    private void OnAnimEditorKeyDown(object sender, System.Windows.Input.KeyEventArgs e)
    {
        if (_animEditorVm is null) return;
        if (System.Windows.Input.Keyboard.FocusedElement is TextBox) return;
        bool shift = System.Windows.Input.Keyboard.Modifiers.HasFlag(System.Windows.Input.ModifierKeys.Shift);
        switch (e.Key)
        {
            case System.Windows.Input.Key.Q:
                _animEditorVm.SetActiveToolCommand.Execute("Select");
                e.Handled = true;
                break;
            case System.Windows.Input.Key.W:
                _animEditorVm.SetActiveToolCommand.Execute("Move");
                e.Handled = true;
                break;
            case System.Windows.Input.Key.E:
                _animEditorVm.SetActiveToolCommand.Execute("Rotate");
                e.Handled = true;
                break;
            case System.Windows.Input.Key.Space:
                OnAnimEditorPlayPauseClick(sender, e);
                e.Handled = true;
                break;
            case System.Windows.Input.Key.Left:
                _animEditorVm.StepFrameCommand.Execute(shift ? "-5" : "-1");
                ApplyAnimEditorFrame(_animEditorVm.CurrentFrame);
                e.Handled = true;
                break;
            case System.Windows.Input.Key.Right:
                _animEditorVm.StepFrameCommand.Execute(shift ? "5" : "1");
                ApplyAnimEditorFrame(_animEditorVm.CurrentFrame);
                e.Handled = true;
                break;
            case System.Windows.Input.Key.K:
                _animEditorVm.AddKeyframeAtCurrentFrameCommand.Execute(null);
                e.Handled = true;
                break;
            case System.Windows.Input.Key.F:
                _animEditorViewport?.ZoomExtents(160);
                e.Handled = true;
                break;
        }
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
