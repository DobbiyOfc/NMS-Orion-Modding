using System.Globalization;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Media.Media3D;
using HelixToolkit.Wpf;
using Microsoft.Win32;
using OrionStudio.Core.Models;
using OrionStudio.Core.Services;
using OrionStudio.Core.ViewModels;

namespace OrionStudio.UI.Views.Dialogs;

public partial class SmartReplaceStudioWindow : Window
{
    private readonly NmsAssetReplacerService _replacer;
    private readonly WorkspaceViewModel _workspace;
    private readonly AssetInspectorService _inspector = new();
    private readonly ReplaceRecipeService _recipeService = new();

    private readonly string _targetVPath;
    private readonly NmsReplacementKind _kind;
    private readonly ReplaceRecipe _recipe;
    private string _sourceFilePath = string.Empty;
    private bool _isUpdatingFields;

    private Mesh3DData? _userMeshData;
    private Mesh3DData? _ghostMeshData;
    private readonly IReadOnlyList<MeshSubmeshData>? _vanillaSubmeshes;
    private readonly string? _vanillaTexPngPath;
    private readonly string? _vanillaMxml;

    public bool WasApplied { get; private set; }

    public SmartReplaceStudioWindow(
        NmsAssetReplacerService replacer,
        WorkspaceViewModel workspace,
        string targetVPath,
        string? initialSourcePath = null,
        ReplaceRecipe? existingRecipe = null,
        IReadOnlyList<MeshSubmeshData>? vanillaSubmeshes = null,
        string? vanillaTexPngPath = null,
        string? vanillaMxml = null)
    {
        _isUpdatingFields = true;
        InitializeComponent();
        _isUpdatingFields = false;
        _replacer = replacer;
        _workspace = workspace;
        _vanillaSubmeshes = vanillaSubmeshes;
        _vanillaTexPngPath = vanillaTexPngPath;
        _vanillaMxml = vanillaMxml;
        _targetVPath = NmsAssetReplacerService.NormalizeVPath(targetVPath);
        _kind = NmsAssetReplacerService.DetectKind(_targetVPath);

        _recipe = existingRecipe ?? new ReplaceRecipe
        {
            TargetVPath = _targetVPath,
            DisplayName = Path.GetFileNameWithoutExtension(_targetVPath),
            CategoryTag = ReplaceRecipeService.InferCategoryTag(_targetVPath),
            Hardpoints = _kind == NmsReplacementKind.Model3D
                ? ReplaceRecipeService.GetDefaultHardpointsForTarget(_targetVPath)
                : []
        };

        HeaderTitleText.Text = $"Replace in Project: {_recipe.DisplayName}";
        HeaderTargetText.Text = _targetVPath;
        CategoryTagText.Text = _recipe.CategoryTag;

        var src = !string.IsNullOrWhiteSpace(initialSourcePath) ? initialSourcePath : _recipe.SourceFilePath;
        if (!string.IsNullOrWhiteSpace(src) && File.Exists(src))
            LoadSourceFile(src);

        ConfigureAdaptiveLayout();
        UpdatePreflightStatus();
    }

    private void ConfigureAdaptiveLayout()
    {
        Studio3DPanel.Visibility = _kind == NmsReplacementKind.Model3D ? Visibility.Visible : Visibility.Collapsed;
        TexturePanel.Visibility = _kind == NmsReplacementKind.TextureOrDecal ? Visibility.Visible : Visibility.Collapsed;
        AudioPanel.Visibility = _kind == NmsReplacementKind.Audio ? Visibility.Visible : Visibility.Collapsed;

        if (_kind != NmsReplacementKind.Model3D)
        {
            Step2Badge.Visibility = Visibility.Collapsed;
            if (_kind == NmsReplacementKind.TextureOrDecal && !string.IsNullOrWhiteSpace(_vanillaTexPngPath) && File.Exists(_vanillaTexPngPath))
            {
                try
                {
                    var bi = new BitmapImage();
                    bi.BeginInit();
                    bi.CacheOption = BitmapCacheOption.OnLoad;
                    bi.UriSource = new Uri(_vanillaTexPngPath, UriKind.Absolute);
                    bi.EndInit();
                    VanillaTexImage.Source = bi;
                }
                catch { }
            }
            if (_kind == NmsReplacementKind.DataOrMbin)
                TexturePanel.Visibility = Visibility.Visible;
            return;
        }

        _isUpdatingFields = true;
        ModelScaleBox.Text = _recipe.ModelScale.ToString("0.###", CultureInfo.InvariantCulture);
        ModelRotYBox.Text = _recipe.ModelRotY.ToString("0.#", CultureInfo.InvariantCulture);
        _isUpdatingFields = false;

        _ghostMeshData = _inspector.Inspect3DFile(string.Empty); // Clean wireframe bounds reference
        BuildFrontArrow();
        RefreshGhostVisual();
        RefreshHardpointsList();
        RenderHardpointsAndFx();
        if (_userMeshData is null && _vanillaSubmeshes is { Count: > 0 })
            Viewport3D.ZoomExtents(200);
    }

    private void OnBrowseSourceClick(object sender, RoutedEventArgs e)
    {
        var filter = _kind switch
        {
            NmsReplacementKind.Model3D => "3D Models|*.glb;*.gltf;*.fbx;*.obj;*.stl|All Files|*.*",
            NmsReplacementKind.TextureOrDecal => "Images & Textures|*.png;*.jpg;*.jpeg;*.dds;*.bmp|All Files|*.*",
            NmsReplacementKind.Audio => "Audio Files|*.mp3;*.wav;*.ogg;*.flac;*.wem|All Files|*.*",
            _ => "All Files|*.*"
        };
        var dlg = new OpenFileDialog { Filter = filter, Title = "Select Replacement File" };
        if (dlg.ShowDialog() == true)
            LoadSourceFile(dlg.FileName);
    }

    private void OnWindowDrop(object sender, DragEventArgs e)
    {
        if (e.Data.GetDataPresent(DataFormats.FileDrop) &&
            e.Data.GetData(DataFormats.FileDrop) is string[] files &&
            files.Length > 0 &&
            File.Exists(files[0]))
        {
            LoadSourceFile(files[0]);
        }
    }

    private void LoadSourceFile(string path)
    {
        _sourceFilePath = path;
        _recipe.SourceFilePath = path;

        SourcePathBox.Text = path;
        TexSourceBox.Text = path;
        AudioSourceBox.Text = path;

        if (_kind == NmsReplacementKind.Model3D)
        {
            _userMeshData = _inspector.Inspect3DFile(path);
            RenderUserModel();
            Viewport3D.ZoomExtents(250);
        }
        else if (_kind == NmsReplacementKind.TextureOrDecal)
        {
            try
            {
                var bi = new BitmapImage();
                bi.BeginInit();
                bi.CacheOption = BitmapCacheOption.OnLoad;
                bi.UriSource = new Uri(path, UriKind.Absolute);
                bi.EndInit();
                ReplacementTexImage.Source = bi;
            }
            catch
            {
                ReplacementTexImage.Source = null;
            }
        }
        else if (_kind == NmsReplacementKind.Audio)
        {
            AudioSpecSummary.Text = $"Selected: {Path.GetFileName(path)} ({new FileInfo(path).Length / 1024.0:N1} KB) — ready to convert & replace {_targetVPath}.";
        }

        UpdatePreflightStatus();
    }

    private void BuildFrontArrow()
    {
        var group = new Model3DGroup();
        var mb = new MeshBuilder();
        mb.AddArrow(new Point3D(0, 0.05, 1.5), new Point3D(0, 0.05, 4.2), 0.14, 3.0, 12);
        var mat = new DiffuseMaterial(new SolidColorBrush(Color.FromArgb(200, 56, 189, 248)));
        group.Children.Add(new GeometryModel3D(mb.ToMesh(), mat));
        FrontArrowVisual.Content = group;
    }

    private void RefreshGhostVisual()
    {
        if (GhostVanillaCheck is null || GhostModelVisual is null) return;
        if (GhostVanillaCheck.IsChecked != true || (_ghostMeshData is null && (_vanillaSubmeshes is null || _vanillaSubmeshes.Count == 0)))
        {
            GhostModelVisual.Content = null;
            return;
        }

        if (_vanillaSubmeshes is { Count: > 0 })
        {
            var group = new Model3DGroup();
            var mat = new DiffuseMaterial(new SolidColorBrush(Color.FromArgb(72, 56, 189, 248)));
            foreach (var sm in _vanillaSubmeshes)
            {
                if (sm.Positions is null || sm.Positions.Length < 3 || sm.Indices is null || sm.Indices.Length < 3)
                    continue;
                var mesh = new MeshGeometry3D();
                for (int i = 0; i + 2 < sm.Positions.Length; i += 3)
                    mesh.Positions.Add(new Point3D(sm.Positions[i], sm.Positions[i + 1], sm.Positions[i + 2]));
                for (int i = 0; i < sm.Indices.Length; i++)
                    mesh.TriangleIndices.Add(sm.Indices[i]);
                group.Children.Add(new GeometryModel3D(mesh, mat) { BackMaterial = mat });
            }
            if (group.Children.Count > 0)
            {
                GhostModelVisual.Content = group;
                return;
            }
        }

        var mb = new MeshBuilder();
        mb.AddBox(new Point3D(0, 0.8, 0), 3.2, 1.6, 5.2);
        var fallbackMat = new DiffuseMaterial(new SolidColorBrush(Color.FromArgb(42, 56, 189, 248)));
        GhostModelVisual.Content = new GeometryModel3D(mb.ToMesh(), fallbackMat) { BackMaterial = fallbackMat };
    }

    private void RenderUserModel()
    {
        if (_userMeshData is null || _userMeshData.Positions.Length < 3)
        {
            UserModelVisual.Content = null;
            return;
        }

        var mesh = new MeshGeometry3D();
        for (int i = 0; i + 2 < _userMeshData.Positions.Length; i += 3)
            mesh.Positions.Add(new Point3D(_userMeshData.Positions[i], _userMeshData.Positions[i + 1], _userMeshData.Positions[i + 2]));

        for (int i = 0; i < _userMeshData.TriangleIndices.Length; i++)
            mesh.TriangleIndices.Add(_userMeshData.TriangleIndices[i]);

        var mat = new DiffuseMaterial(new SolidColorBrush(Color.FromRgb(203, 213, 225)));
        var geo = new GeometryModel3D(mesh, mat) { BackMaterial = mat };

        var tGroup = new Transform3DGroup();
        tGroup.Children.Add(new ScaleTransform3D(_recipe.ModelScale, _recipe.ModelScale, _recipe.ModelScale));
        tGroup.Children.Add(new RotateTransform3D(new AxisAngleRotation3D(new Vector3D(0, 1, 0), _recipe.ModelRotY)));
        tGroup.Children.Add(new TranslateTransform3D(0, _recipe.ModelOffsetY, 0));
        geo.Transform = tGroup;

        UserModelVisual.Content = geo;
    }

    private void RenderHardpointsAndFx()
    {
        if (_recipe is null || HardpointsListBox is null || TestFxToggle is null || HardpointsVisual is null || EffectsVisual is null)
            return;

        var hpGroup = new Model3DGroup();
        var fxGroup = new Model3DGroup();
        var selected = HardpointsListBox.SelectedItem as ReplaceHardpoint;
        var showFx = TestFxToggle.IsChecked == true;

        foreach (var hp in _recipe.Hardpoints)
        {
            var isSel = ReferenceEquals(hp, selected);
            var color = hp.Kind switch
            {
                HardpointKind.Thruster => Color.FromRgb(251, 146, 60),
                HardpointKind.LaserMuzzle => Color.FromRgb(56, 189, 248),
                HardpointKind.CockpitOrGrip => Color.FromRgb(74, 222, 128),
                _ => Color.FromRgb(250, 204, 21)
            };

            var mb = new MeshBuilder();
            mb.AddSphere(new Point3D(hp.X, hp.Y, hp.Z), isSel ? 0.22 : 0.15, 16, 12);
            var mat = new EmissiveMaterial(new SolidColorBrush(color));
            hpGroup.Children.Add(new GeometryModel3D(mb.ToMesh(), mat));

            if (showFx)
            {
                var yawRad = hp.RotY * Math.PI / 180.0;
                var dir = new Vector3D(Math.Sin(yawRad), 0, Math.Cos(yawRad));

                if (hp.Kind == HardpointKind.Thruster)
                {
                    var fxMb = new MeshBuilder();
                    var p0 = new Point3D(hp.X, hp.Y, hp.Z);
                    var p1 = p0 + dir * 2.4;
                    fxMb.AddCone(p0, dir, 0.26, 0.02, 2.4, true, false, 14);
                    var fxMat = new EmissiveMaterial(new SolidColorBrush(Color.FromArgb(190, 251, 146, 60)));
                    fxGroup.Children.Add(new GeometryModel3D(fxMb.ToMesh(), fxMat));
                }
                else if (hp.Kind == HardpointKind.LaserMuzzle)
                {
                    var fxMb = new MeshBuilder();
                    var p0 = new Point3D(hp.X, hp.Y, hp.Z);
                    var p1 = p0 + dir * 6.0;
                    fxMb.AddCylinder(p0, p1, 0.055, 10);
                    var fxMat = new EmissiveMaterial(new SolidColorBrush(Color.FromArgb(220, 56, 189, 248)));
                    fxGroup.Children.Add(new GeometryModel3D(fxMb.ToMesh(), fxMat));
                }
            }
        }

        HardpointsVisual.Content = hpGroup;
        EffectsVisual.Content = fxGroup;
    }

    private void RefreshHardpointsList(ReplaceHardpoint? selectItem = null)
    {
        var current = selectItem ?? HardpointsListBox.SelectedItem as ReplaceHardpoint;
        HardpointsListBox.ItemsSource = null;
        HardpointsListBox.ItemsSource = _recipe.Hardpoints;
        if (current is not null && _recipe.Hardpoints.Contains(current))
            HardpointsListBox.SelectedItem = current;
        else if (_recipe.Hardpoints.Count > 0)
            HardpointsListBox.SelectedIndex = 0;
    }

    private void OnHardpointSelected(object sender, SelectionChangedEventArgs e)
    {
        if (HardpointsListBox.SelectedItem is not ReplaceHardpoint hp)
        {
            SelectedHpPanel.IsEnabled = false;
            return;
        }

        SelectedHpPanel.IsEnabled = true;
        SelectedHpTitle.Text = $"{hp.IconGlyph} {hp.Name}";

        _isUpdatingFields = true;
        HpXBox.Text = hp.X.ToString("0.###", CultureInfo.InvariantCulture);
        HpYBox.Text = hp.Y.ToString("0.###", CultureInfo.InvariantCulture);
        HpZBox.Text = hp.Z.ToString("0.###", CultureInfo.InvariantCulture);
        HpRotYBox.Text = hp.RotY.ToString("0.#", CultureInfo.InvariantCulture);
        _isUpdatingFields = false;

        RenderHardpointsAndFx();
    }

    private void OnHardpointCoordChanged(object sender, TextChangedEventArgs e)
    {
        if (_isUpdatingFields || _recipe is null || HardpointsListBox?.SelectedItem is not ReplaceHardpoint hp) return;
        if (double.TryParse(HpXBox.Text, NumberStyles.Float, CultureInfo.InvariantCulture, out var x)) hp.X = x;
        if (double.TryParse(HpYBox.Text, NumberStyles.Float, CultureInfo.InvariantCulture, out var y)) hp.Y = y;
        if (double.TryParse(HpZBox.Text, NumberStyles.Float, CultureInfo.InvariantCulture, out var z)) hp.Z = z;
        if (double.TryParse(HpRotYBox.Text, NumberStyles.Float, CultureInfo.InvariantCulture, out var ry)) hp.RotY = ry;
        RenderHardpointsAndFx();
    }

    private void OnModelTransformTextChanged(object sender, TextChangedEventArgs e)
    {
        if (_isUpdatingFields || _recipe is null || ModelScaleBox is null || ModelRotYBox is null) return;
        if (double.TryParse(ModelScaleBox.Text, NumberStyles.Float, CultureInfo.InvariantCulture, out var s))
            _recipe.ModelScale = Math.Clamp(s, 0.01, 100.0);
        if (double.TryParse(ModelRotYBox.Text, NumberStyles.Float, CultureInfo.InvariantCulture, out var ry))
            _recipe.ModelRotY = ry;
        RenderUserModel();
    }

    private void OnViewportMouseDown(object sender, MouseButtonEventArgs e)
    {
        if (PickOnMeshToggle.IsChecked != true || HardpointsListBox.SelectedItem is not ReplaceHardpoint hp)
            return;

        var pos = e.GetPosition(Viewport3D);
        var hits = Viewport3DHelper.FindHits(Viewport3D.Viewport, pos);
        var hit = hits?.FirstOrDefault(h => h.Visual == UserModelVisual) ?? hits?.FirstOrDefault();
        if (hit is null) return;

        hp.X = Math.Round(hit.Position.X, 3);
        hp.Y = Math.Round(hit.Position.Y, 3);
        hp.Z = Math.Round(hit.Position.Z, 3);

        _isUpdatingFields = true;
        HpXBox.Text = hp.X.ToString("0.###", CultureInfo.InvariantCulture);
        HpYBox.Text = hp.Y.ToString("0.###", CultureInfo.InvariantCulture);
        HpZBox.Text = hp.Z.ToString("0.###", CultureInfo.InvariantCulture);
        _isUpdatingFields = false;

        PickOnMeshToggle.IsChecked = false;
        RenderHardpointsAndFx();
        e.Handled = true;
    }

    private void OnPickModeChanged(object sender, RoutedEventArgs e)
    {
        Viewport3D.Cursor = PickOnMeshToggle.IsChecked == true ? Cursors.Cross : Cursors.Arrow;
    }

    private void OnTestFxChanged(object sender, RoutedEventArgs e)
    {
        if (_isUpdatingFields) return;
        RenderHardpointsAndFx();
    }

    private void OnGhostChanged(object sender, RoutedEventArgs e)
    {
        if (_isUpdatingFields) return;
        RefreshGhostVisual();
    }

    private void OnAutoFitClick(object sender, RoutedEventArgs e)
    {
        if (_userMeshData is null || _userMeshData.Positions.Length < 3) return;
        double minX = double.MaxValue, maxX = double.MinValue;
        double minY = double.MaxValue, maxY = double.MinValue;
        double minZ = double.MaxValue, maxZ = double.MinValue;

        for (int i = 0; i + 2 < _userMeshData.Positions.Length; i += 3)
        {
            minX = Math.Min(minX, _userMeshData.Positions[i]);
            maxX = Math.Max(maxX, _userMeshData.Positions[i]);
            minY = Math.Min(minY, _userMeshData.Positions[i + 1]);
            maxY = Math.Max(maxY, _userMeshData.Positions[i + 1]);
            minZ = Math.Min(minZ, _userMeshData.Positions[i + 2]);
            maxZ = Math.Max(maxZ, _userMeshData.Positions[i + 2]);
        }

        var span = Math.Max(0.001, Math.Max(maxX - minX, Math.Max(maxY - minY, maxZ - minZ)));
        _recipe.ModelScale = Math.Round(5.0 / span, 3);
        _recipe.ModelOffsetY = Math.Round(-minY * _recipe.ModelScale, 3);

        _isUpdatingFields = true;
        ModelScaleBox.Text = _recipe.ModelScale.ToString("0.###", CultureInfo.InvariantCulture);
        _isUpdatingFields = false;
        RenderUserModel();
        Viewport3D.ZoomExtents(250);
    }

    private void OnFlip180Click(object sender, RoutedEventArgs e)
    {
        _recipe.ModelRotY = (_recipe.ModelRotY + 180) % 360;
        _isUpdatingFields = true;
        ModelRotYBox.Text = _recipe.ModelRotY.ToString("0.#", CultureInfo.InvariantCulture);
        _isUpdatingFields = false;
        RenderUserModel();
    }

    private void OnRot90Click(object sender, RoutedEventArgs e)
    {
        _recipe.ModelRotY = (_recipe.ModelRotY + 90) % 360;
        _isUpdatingFields = true;
        ModelRotYBox.Text = _recipe.ModelRotY.ToString("0.#", CultureInfo.InvariantCulture);
        _isUpdatingFields = false;
        RenderUserModel();
    }

    private void OnAddThrusterClick(object sender, RoutedEventArgs e) => AddHardpoint("Thruster", HardpointKind.Thruster, "Thruster_Custom", 0, 0.3, -2.0, 180);
    private void OnAddLaserClick(object sender, RoutedEventArgs e) => AddHardpoint("Laser Muzzle", HardpointKind.LaserMuzzle, "Weapons_Custom", 0, 0.2, 2.0, 0);
    private void OnAddSeatClick(object sender, RoutedEventArgs e) => AddHardpoint("Cockpit / Grip", HardpointKind.CockpitOrGrip, "CockpitPos", 0, 0.5, 0, 0);

    private void AddHardpoint(string name, HardpointKind kind, string node, double x, double y, double z, double rotY)
    {
        var hp = new ReplaceHardpoint { Name = name, Kind = kind, NodeName = node, X = x, Y = y, Z = z, RotY = rotY };
        _recipe.Hardpoints.Add(hp);
        RefreshHardpointsList(hp);
        RenderHardpointsAndFx();
        UpdatePreflightStatus();
    }

    private void OnMirrorHardpointClick(object sender, RoutedEventArgs e)
    {
        if (HardpointsListBox.SelectedItem is not ReplaceHardpoint hp) return;
        var mirrored = ReplaceRecipeService.CreateMirroredHardpoint(hp);
        var existing = _recipe.Hardpoints.FirstOrDefault(h => h.Name.Equals(mirrored.Name, StringComparison.OrdinalIgnoreCase));
        if (existing is not null)
        {
            existing.X = mirrored.X;
            existing.Y = mirrored.Y;
            existing.Z = mirrored.Z;
            existing.RotY = mirrored.RotY;
            RefreshHardpointsList(existing);
        }
        else
        {
            _recipe.Hardpoints.Add(mirrored);
            RefreshHardpointsList(mirrored);
        }
        RenderHardpointsAndFx();
        UpdatePreflightStatus();
    }

    private void OnRemoveHardpointClick(object sender, RoutedEventArgs e)
    {
        if (HardpointsListBox.SelectedItem is not ReplaceHardpoint hp) return;
        _recipe.Hardpoints.Remove(hp);
        RefreshHardpointsList();
        RenderHardpointsAndFx();
        UpdatePreflightStatus();
    }

    private void UpdatePreflightStatus()
    {
        if (_workspace.ActiveProject is null)
        {
            PreflightStatusText.Text = "⚠ Open a mod project first to apply replacements.";
            ApplyButton.IsEnabled = false;
            return;
        }

        ApplyButton.IsEnabled = !string.IsNullOrWhiteSpace(_sourceFilePath) && File.Exists(_sourceFilePath);
        if (!ApplyButton.IsEnabled)
        {
            PreflightStatusText.Text = "Select or drag & drop your replacement file to continue.";
            return;
        }

        PreflightStatusText.Text = _kind == NmsReplacementKind.Model3D
            ? $"✅ Ready: {Path.GetFileName(_sourceFilePath)} • {_recipe.Hardpoints.Count} hardpoints configured"
            : $"✅ Ready: {Path.GetFileName(_sourceFilePath)} → {_targetVPath}";
    }

    private async void OnApplyClick(object sender, RoutedEventArgs e)
    {
        if (_workspace.ActiveProject is null || string.IsNullOrWhiteSpace(_sourceFilePath) || !File.Exists(_sourceFilePath))
            return;

        ApplyButton.IsEnabled = false;
        PreflightStatusText.Text = "Applying replacement...";

        try
        {
            var projectRoot = _workspace.ActiveProject.RootDirectory;
            var res = await _replacer.ReplaceAssetAsync(projectRoot, _targetVPath, _sourceFilePath, onLog: _workspace.AppendLog);
            if (!res.Success)
            {
                MessageBox.Show(res.Message, "Replace in Project", MessageBoxButton.OK, MessageBoxImage.Warning);
                ApplyButton.IsEnabled = true;
                UpdatePreflightStatus();
                return;
            }

            _recipe.GeneratedFiles.Clear();
            if (!string.IsNullOrWhiteSpace(res.OutputPath))
                _recipe.GeneratedFiles.Add(Path.GetRelativePath(projectRoot, res.OutputPath).Replace('\\', '/'));

            if (_kind == NmsReplacementKind.Model3D && _recipe.Hardpoints.Count > 0)
            {
                var hpRel = ReplaceRecipeService.WriteHardpointsScenePatchExml(projectRoot, _recipe);
                _recipe.GeneratedFiles.Add(hpRel);
            }

            _recipe.IsEnabled = true;
            _recipeService.SaveRecipe(projectRoot, _recipe);
            _workspace.RefreshProjectTree();
            _workspace.RefreshAssetBrowserTree();

            WasApplied = true;
            DialogResult = true;
        }
        catch (Exception ex)
        {
            MessageBox.Show($"Failed to apply replacement:\n{ex.Message}", "Replace in Project", MessageBoxButton.OK, MessageBoxImage.Error);
            ApplyButton.IsEnabled = true;
            UpdatePreflightStatus();
        }
    }

    private void OnCancelClick(object sender, RoutedEventArgs e) => DialogResult = false;
}
