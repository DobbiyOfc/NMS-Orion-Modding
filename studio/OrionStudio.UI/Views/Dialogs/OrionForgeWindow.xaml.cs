using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Media.Media3D;
using OrionStudio.Core.Models;
using OrionStudio.Core.Services;
using OrionStudio.Core.ViewModels;
using OrionStudio.UI.Services;

namespace OrionStudio.UI.Views.Dialogs;

public partial class OrionForgeWindow : Window
{
    private readonly OrionForgeViewModel _vm;
    private readonly List<(GeometryModel3D Model, Material OriginalMat, int SubmeshIndex, double Cx, double Cy, double Cz, double Dx, double Dy, double Dz)> _submeshModels = [];
    private Model3DGroup? _rootGroup;

    public event EventHandler<string>? OpenSmartReplaceRequested;
    public event EventHandler? ProjectScriptsUpdated;

    public OrionForgeWindow(OrionForgeViewModel vm, AssetBrowserItem? initialItem = null)
    {
        InitializeComponent();
        _vm = vm;
        DataContext = vm;

        _vm.SceneLoaded += (_, _) => Dispatcher.Invoke(Rebuild3DScene);
        _vm.AssemblyVisualChanged += (_, _) => Dispatcher.Invoke(ApplyLiveForgeVisuals);

        if (initialItem is not null)
        {
            _vm.SelectedHangarItem = initialItem;
            _ = _vm.LoadHangarItemAsync(initialItem);
        }
        else if (_vm.HangarItems.Count > 0)
        {
            _vm.SelectedHangarItem = _vm.HangarItems[0];
            _ = _vm.LoadHangarItemAsync(_vm.HangarItems[0]);
        }
    }

    private void OnHangarSelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (HangarListBox.SelectedItem is AssetBrowserItem item && !_vm.IsLoading)
            _ = _vm.LoadHangarItemAsync(item);
    }

    private void Rebuild3DScene()
    {
        _submeshModels.Clear();
        var group = new Model3DGroup();
        var submeshes = _vm.LoadedSubmeshes;

        if (submeshes.Count == 0)
        {
            ForgeHostVisual.Content = null;
            _rootGroup = null;
            return;
        }

        double gx = 0, gy = 0, gz = 0;
        long totalV = 0;
        foreach (var sm in submeshes)
        {
            for (int i = 0; i + 2 < sm.Positions.Length; i += 3)
            {
                gx += sm.Positions[i];
                gy += sm.Positions[i + 1];
                gz += sm.Positions[i + 2];
                totalV++;
            }
        }
        if (totalV > 0) { gx /= totalV; gy /= totalV; gz /= totalV; }

        for (int idx = 0; idx < submeshes.Count; idx++)
        {
            var sm = submeshes[idx];
            if (sm.Positions.Length < 3 || sm.Indices.Length < 3) continue;

            var mesh = new MeshGeometry3D();
            double cx = 0, cy = 0, cz = 0;
            int vc = sm.Positions.Length / 3;
            for (int i = 0; i + 2 < sm.Positions.Length; i += 3)
            {
                float x = sm.Positions[i], y = sm.Positions[i + 1], z = sm.Positions[i + 2];
                cx += x; cy += y; cz += z;
                mesh.Positions.Add(new Point3D(x, y, z));
            }
            if (vc > 0) { cx /= vc; cy /= vc; cz /= vc; }

            foreach (var tri in sm.Indices) mesh.TriangleIndices.Add(tri);
            for (int i = 0; i + 1 < sm.Uvs.Length; i += 2)
                mesh.TextureCoordinates.Add(new Point(sm.Uvs[i], sm.Uvs[i + 1]));

            Material mat = CreateOriginalMaterial(sm);
            var geo = new GeometryModel3D(mesh, mat) { BackMaterial = mat };

            double dx = cx - gx, dy = cy - gy, dz = cz - gz;
            double len = Math.Sqrt(dx * dx + dy * dy + dz * dz);
            if (len < 0.001) { dx = 0; dy = 0.5 + idx * 0.1; dz = 0; len = Math.Abs(dy); }

            _submeshModels.Add((geo, mat, idx, cx, cy, cz, dx / len, dy / len, dz / len));
            group.Children.Add(geo);
        }

        _rootGroup = group;
        ForgeHostVisual.Content = group;
        ApplyLiveForgeVisuals();
        ForgeViewport3D.ZoomExtents();
    }

    private static Material CreateOriginalMaterial(MeshSubmeshData sm)
    {
        if (!string.IsNullOrWhiteSpace(sm.DiffusePngPath) && File.Exists(sm.DiffusePngPath))
        {
            var bmp = new BitmapImage();
            bmp.BeginInit();
            bmp.CacheOption = BitmapCacheOption.OnLoad;
            bmp.UriSource = new Uri(sm.DiffusePngPath, UriKind.Absolute);
            bmp.EndInit();
            bmp.Freeze();

            var brush = new ImageBrush(bmp)
            {
                Viewport = new Rect(0, 0, 1, 1),
                ViewportUnits = BrushMappingMode.Absolute,
                Viewbox = new Rect(0, 0, 1, 1),
                ViewboxUnits = BrushMappingMode.RelativeToBoundingBox,
                TileMode = TileMode.Tile,
                Stretch = Stretch.Fill
            };
            var mg = new MaterialGroup();
            mg.Children.Add(new DiffuseMaterial(brush));
            mg.Children.Add(new SpecularMaterial(Brushes.White, 24));
            return mg;
        }

        byte r = (byte)Math.Clamp((int)(sm.BaseRgba.ElementAtOrDefault(0) * 255), 0, 255);
        byte g = (byte)Math.Clamp((int)(sm.BaseRgba.ElementAtOrDefault(1) * 255), 0, 255);
        byte b = (byte)Math.Clamp((int)(sm.BaseRgba.ElementAtOrDefault(2) * 255), 0, 255);
        var fallback = new MaterialGroup();
        fallback.Children.Add(new DiffuseMaterial(new SolidColorBrush(Color.FromRgb(r, g, b))));
        fallback.Children.Add(new SpecularMaterial(Brushes.White, 28));
        return fallback;
    }

    private void ApplyLiveForgeVisuals()
    {
        if (_rootGroup is null || _submeshModels.Count == 0) return;

        var rootTf = new Transform3DGroup();
        rootTf.Children.Add(new ScaleTransform3D(_vm.WholeScale, _vm.WholeScale, _vm.WholeScale));
        rootTf.Children.Add(new RotateTransform3D(new AxisAngleRotation3D(new Vector3D(0, 1, 0), _vm.WholeRotY)));
        _rootGroup.Transform = rootTf;

        // Build map of active submesh -> owning slot
        var activeSlotMap = new Dictionary<int, ProceduralSlotGroup>();
        foreach (var slot in _vm.Slots)
        {
            if (!slot.IsActiveForParent || slot.SelectedOption is not { } opt) continue;
            foreach (var idx in opt.SubmeshIndices)
                activeSlotMap[idx] = slot;
        }

        _rootGroup.Children.Clear();
        foreach (var (model, origMat, smIdx, cx, cy, cz, dx, dy, dz) in _submeshModels)
        {
            if (!activeSlotMap.TryGetValue(smIdx, out var slot))
                continue;

            var tf = new Transform3DGroup();
            tf.Children.Add(new ScaleTransform3D(slot.Scale, slot.Scale, slot.Scale, cx, cy, cz));
            double exp = _vm.ExplodeFactor * 2.5;
            tf.Children.Add(new TranslateTransform3D(
                slot.OffsetX + dx * exp,
                slot.OffsetY + dy * exp,
                slot.OffsetZ + dz * exp));
            model.Transform = tf;

            string layerHex = slot.PaintLayer switch
            {
                "Secondary" => _vm.SecondaryHex,
                "Accent" => _vm.AccentHex,
                "Emission" => _vm.EmissionHex,
                _ => _vm.PrimaryHex
            };

            if (!string.IsNullOrWhiteSpace(layerHex))
            {
                model.Material = BuildPaintedMaterial(layerHex, _vm.FinishMode, slot.PaintLayer == "Emission");
                model.BackMaterial = model.Material;
            }
            else
            {
                model.Material = origMat;
                model.BackMaterial = origMat;
            }

            _rootGroup.Children.Add(model);
        }
    }

    private static Material BuildPaintedMaterial(string hex, PaintFinishMode finish, bool isEmission)
    {
        try
        {
            var color = (Color)ColorConverter.ConvertFromString(hex);
            var mg = new MaterialGroup();
            mg.Children.Add(new DiffuseMaterial(new SolidColorBrush(color)));
            if (isEmission)
            {
                mg.Children.Add(new EmissiveMaterial(new SolidColorBrush(color)));
            }
            else
            {
                double specPower = finish switch
                {
                    PaintFinishMode.Metallic => 72,
                    PaintFinishMode.Matte => 8,
                    PaintFinishMode.Stealth => 4,
                    _ => 28
                };
                var specBrush = finish == PaintFinishMode.Stealth
                    ? new SolidColorBrush(Color.FromRgb(45, 55, 72))
                    : Brushes.White;
                mg.Children.Add(new SpecularMaterial(specBrush, specPower));
            }
            return mg;
        }
        catch
        {
            return new DiffuseMaterial(Brushes.LightGray);
        }
    }

    private void OnViewportMouseDown(object sender, MouseButtonEventArgs e)
    {
        var pos = e.GetPosition(ForgeViewport3D);
        var hit = VisualTreeHelper.HitTest(ForgeViewport3D, pos) as RayMeshGeometry3DHitTestResult;
        if (hit?.ModelHit is not GeometryModel3D hitGeo) return;

        var entry = _submeshModels.FirstOrDefault(m => ReferenceEquals(m.Model, hitGeo));
        if (entry.Model is null) return;

        foreach (var slot in _vm.Slots)
        {
            if (slot.SelectedOption is { } opt && opt.SubmeshIndices.Contains(entry.SubmeshIndex))
            {
                _vm.SelectedSlot = slot;
                _vm.StatusText = $"Selected slot: {slot.DisplayName} ({opt.DisplayName})";
                break;
            }
        }
    }

    private async void OnSlotPrevClick(object sender, RoutedEventArgs e)
    {
        if ((sender as FrameworkElement)?.Tag is ProceduralSlotGroup slot)
        {
            slot.PrevOption();
            _vm.SelectedSlot = slot;
            await _vm.EnsureSlotOptionLoadedAsync(slot);
            ApplyLiveForgeVisuals();
        }
    }

    private async void OnSlotNextClick(object sender, RoutedEventArgs e)
    {
        if ((sender as FrameworkElement)?.Tag is ProceduralSlotGroup slot)
        {
            slot.NextOption();
            _vm.SelectedSlot = slot;
            await _vm.EnsureSlotOptionLoadedAsync(slot);
            ApplyLiveForgeVisuals();
        }
    }

    private void OnLayerColorClick(object sender, RoutedEventArgs e)
    {
        if ((sender as FrameworkElement)?.Tag is not string tag) return;
        var parts = tag.Split(':');
        if (parts.Length != 2) return;
        switch (parts[0])
        {
            case "Primary": _vm.PrimaryHex = parts[1]; break;
            case "Secondary": _vm.SecondaryHex = parts[1]; break;
            case "Accent": _vm.AccentHex = parts[1]; break;
            case "Emission": _vm.EmissionHex = parts[1]; break;
        }
    }

    private void OnFinishClick(object sender, RoutedEventArgs e)
    {
        if ((sender as FrameworkElement)?.Tag is string tag && Enum.TryParse<PaintFinishMode>(tag, out var mode))
            _vm.FinishMode = mode;
    }

    private void OnToggleExplodeClick(object sender, RoutedEventArgs e)
        => _vm.ExplodeFactor = _vm.ExplodeFactor > 0.1 ? 0.0 : 0.75;

    private void OnResetCameraClick(object sender, RoutedEventArgs e)
        => ForgeViewport3D.ZoomExtents();

    private async void OnOptionCardClick(object sender, MouseButtonEventArgs e)
    {
        if ((sender as FrameworkElement)?.Tag is not ProceduralSlotOption opt) return;
        var owningSlot = _vm.Slots.FirstOrDefault(s => s.Options.Contains(opt));
        if (owningSlot is null) return;

        int idx = owningSlot.Options.IndexOf(opt);
        if (idx >= 0)
        {
            owningSlot.SelectedIndex = idx;
            _vm.SelectedSlot = owningSlot;
            await _vm.EnsureSlotOptionLoadedAsync(owningSlot);
            ApplyLiveForgeVisuals();
        }
    }

    private void OnReplaceOptionClick(object sender, RoutedEventArgs e)
    {
        e.Handled = true;
        if ((sender as FrameworkElement)?.Tag is not ProceduralSlotOption opt) return;
        var target = string.IsNullOrWhiteSpace(opt.ReferencePath) ? _vm.ActiveVPath : opt.ReferencePath;
        if (!string.IsNullOrWhiteSpace(target))
            OpenSmartReplaceRequested?.Invoke(this, target);
    }

    private void OnExpandAllSlotsClick(object sender, RoutedEventArgs e) => SetAllSlotsExpanded(true);
    private void OnCollapseAllSlotsClick(object sender, RoutedEventArgs e) => SetAllSlotsExpanded(false);

    private void SetAllSlotsExpanded(bool expanded)
    {
        if (SlotsItemsControl is null) return;
        for (int i = 0; i < SlotsItemsControl.Items.Count; i++)
        {
            if (SlotsItemsControl.ItemContainerGenerator.ContainerFromIndex(i) is DependencyObject container)
            {
                var exp = FindVisualChild<Expander>(container);
                if (exp is not null) exp.IsExpanded = expanded;
            }
        }
    }

    private static T? FindVisualChild<T>(DependencyObject parent) where T : DependencyObject
    {
        for (int i = 0; i < VisualTreeHelper.GetChildrenCount(parent); i++)
        {
            var child = VisualTreeHelper.GetChild(parent, i);
            if (child is T typed) return typed;
            var res = FindVisualChild<T>(child);
            if (res is not null) return res;
        }
        return null;
    }

    private void OnReplaceSlotClick(object sender, RoutedEventArgs e)
    {
        var target = _vm.SelectedSlot?.SelectedOption?.ReferencePath;
        if (string.IsNullOrWhiteSpace(target)) target = _vm.ActiveVPath;
        if (!string.IsNullOrWhiteSpace(target))
            OpenSmartReplaceRequested?.Invoke(this, target);
    }

    private void OnReplaceWholeClick(object sender, RoutedEventArgs e)
    {
        if (!string.IsNullOrWhiteSpace(_vm.ActiveVPath))
            OpenSmartReplaceRequested?.Invoke(this, _vm.ActiveVPath);
    }

    private void OnSaveBlueprintClick(object sender, RoutedEventArgs e)
        => _vm.SaveCurrentBlueprint();

    private void OnBlueprintDoubleClick(object sender, MouseButtonEventArgs e)
    {
        if ((sender as ListBox)?.SelectedItem is ForgeBlueprint bp)
            _vm.ApplyBlueprint(bp);
    }

    private void OnExportModClick(object sender, RoutedEventArgs e)
    {
        var (saved, pathOrCode) = _vm.ExportAsNmsMod();
        if (saved)
            ProjectScriptsUpdated?.Invoke(this, EventArgs.Empty);
        else
            SafeClipboard.TrySetText(pathOrCode);
    }

    private void OnCloseClick(object sender, RoutedEventArgs e) => Close();
}
