using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Media.Media3D;
using System.Windows.Threading;
using Microsoft.Win32;
using NAudio.Wave;
using OrionStudio.Core.Services;
using OrionStudio.Core.ViewModels;
using Pfim;

namespace OrionStudio.UI.Views.Dialogs;

public partial class AssetPreviewWindow : Window
{
    private readonly AssetPreviewViewModel _vm;
    private readonly AssetInspectorService _inspector;
    private readonly DispatcherTimer _animTimer;
    private readonly DispatcherTimer _vfxTimer;
    private WaveOutEvent? _waveOut;
    private AudioFileReader? _audioReader;
    private string? _loadedAudioPath;
    private bool _isWindowClosed;
    private readonly Random _rng = new();
    private readonly List<(FrameworkElement Visual, double BaseSize, double X, double Y, double Vx, double Vy, double Age, double MaxAge, int FrameOffset)> _particles = [];
    private readonly Stack<Image> _vfxSpritePool = [];
    private readonly Stack<System.Windows.Shapes.Ellipse> _vfxGlowPool = [];
    private BitmapSource? _ddsFullBitmap;
    private BitmapSource? _vfxSpriteBitmap;
    private BitmapSource[] _vfxFlipbookFrames = [];
    private RadialGradientBrush? _vfxCachedGlowBrush;
    private MeshGeometry3D? _activeMeshGeometry;
    private Model3DGroup? _rootAssemblyGroup;
    private readonly List<(GeometryModel3D Model, Material OriginalMat, int Index)> _partModels = [];
    private bool _suppressClipEvent;
    private bool _isSeekingAudio;
    private double _vfxSpawnAccum;
    private int _bg3DMode; // 0 = Black, 1 = White, 2 = Checkered

    public event EventHandler<string>? SwitchAnimClipRequested;
    public event EventHandler<string>? AddToProjectRequested;
    public event EventHandler<string>? ExportOrganizedRequested;
    public event EventHandler<string>? RefreshUiPreviewRequested;
    public event EventHandler<int>? RegenerateProceduralAudioRequested;
    public event EventHandler? ReplaceRequested;
    public event EventHandler? SaveAssemblyPatchRequested;

    public AssetPreviewWindow(AssetPreviewViewModel vm, AssetInspectorService? inspector = null)
    {
        InitializeComponent();
        _vm = vm;
        _inspector = inspector ?? new AssetInspectorService();
        DataContext = vm;

        _animTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(33) };
        _animTimer.Tick += OnAnimTimerTick;
        _vfxTimer = new DispatcherTimer { Interval = TimeSpan.FromMilliseconds(16) };
        _vfxTimer.Tick += OnVfxTimerTick;
        vm.PropertyChanged += (_, e) =>
        {
            if (e.PropertyName == nameof(AssetPreviewViewModel.CurrentAnimFrame))
                ApplyAnimationFrame(vm.CurrentAnimFrame);
            else if (e.PropertyName is nameof(AssetPreviewViewModel.WholeModelScale) or nameof(AssetPreviewViewModel.WholeModelRotY) or nameof(AssetPreviewViewModel.ExplodeFactor))
                ApplyLiveAssemblyTransformsAndMaterials();
        };
        Closed += (_, _) =>
        {
            _isWindowClosed = true;
            _animTimer.Stop();
            _vfxTimer.Stop();
            DisposeAudioPlayer();
        };

        ApplyActivePane();
    }

    private void DisposeAudioPlayer()
    {
        try
        {
            if (_waveOut is not null)
            {
                _waveOut.PlaybackStopped -= OnWaveOutPlaybackStopped;
                _waveOut.Stop();
                _waveOut.Dispose();
                _waveOut = null;
            }
        }
        catch { /* ignore */ }
        try
        {
            _audioReader?.Dispose();
            _audioReader = null;
        }
        catch { /* ignore */ }
        _loadedAudioPath = null;
    }

    private void OpenAudioFileSafe(string path)
    {
        DisposeAudioPlayer();
        try
        {
            _audioReader = new AudioFileReader(path);
            _waveOut = new WaveOutEvent();
            _waveOut.PlaybackStopped += OnWaveOutPlaybackStopped;
            _waveOut.Init(_audioReader);
            _loadedAudioPath = path;
        }
        catch (Exception ex)
        {
            DisposeAudioPlayer();
            _vm.IsAudioPlaying = false;
            _vm.AudioStatusNote = $"Audio playback error: {ex.Message}";
        }
    }

    private void OnWaveOutPlaybackStopped(object? sender, StoppedEventArgs e)
    {
        if (_isWindowClosed) return;
        Dispatcher.BeginInvoke(() =>
        {
            if (_isWindowClosed) return;
            if (e.Exception is not null)
            {
                _vm.IsAudioPlaying = false;
                _vm.AudioStatusNote = $"Audio error: {e.Exception.Message}";
                return;
            }
            if (_vm.IsAudioPlaying && _vm.IsAudioLooping && _audioReader is not null && _waveOut is not null)
            {
                try
                {
                    _audioReader.Position = 0;
                    _waveOut.Play();
                }
                catch
                {
                    _vm.IsAudioPlaying = false;
                }
            }
            else if (_audioReader is not null && _audioReader.Position >= _audioReader.Length)
            {
                _vm.IsAudioPlaying = false;
                _audioReader.Position = 0;
                _vm.UpdateAudioProgress(0, _audioReader.TotalTime.TotalSeconds);
            }
        });
    }

    public void RefreshAfterAsyncLoad()
    {
        if (_isWindowClosed) return;
        _suppressClipEvent = true;
        try
        {
            if (_vm.PreviewMode == "AUDIO" && !string.IsNullOrWhiteSpace(_vm.PlayableAudioPath) && File.Exists(_vm.PlayableAudioPath))
            {
                OpenAudioFileSafe(_vm.PlayableAudioPath);
                if (_vm.IsAudioPlaying && _waveOut is not null)
                    _waveOut.Play();
            }
            ApplyActivePane();
            if (_vm.HasAnimation || _vm.IsFlipbookPlaying || _vm.IsAudioPlaying)
                _animTimer.Start();
            else
                _animTimer.Stop();

            if (_vm.PreviewMode == "VFX")
            {
                _vfxSpriteBitmap = !string.IsNullOrWhiteSpace(_vm.VfxSpritePngPath) && File.Exists(_vm.VfxSpritePngPath)
                    ? TintSpriteBitmap(LoadBitmapNoLock(_vm.VfxSpritePngPath), _vm.VfxColorMiddle)
                    : null;
                VfxSpritePreviewImage.Source = _vfxSpriteBitmap;
                _vfxFlipbookFrames = BuildPreSlicedFlipbookFrames(_vfxSpriteBitmap);
                _vfxCachedGlowBrush = BuildCachedGlowBrush(_vm.VfxColorMiddle);
                ClearVfxParticles();
                if (_vm.IsVfxPlaying) _vfxTimer.Start();
            }
            else
            {
                _vfxTimer.Stop();
            }
        }
        finally
        {
            _suppressClipEvent = false;
        }
    }

    private void OnAnimTimerTick(object? sender, EventArgs e)
    {
        if (_vm.PreviewMode == "DDS" && _vm.IsFlipbookPlaying && _ddsFullBitmap is not null && (_vm.FlipbookCols > 1 || _vm.FlipbookRows > 1))
        {
            int total = _vm.FlipbookCols * _vm.FlipbookRows;
            _vm.FlipbookFrameIndex = (_vm.FlipbookFrameIndex + 1) % total;
            ApplyFlipbookFrame(_vm.FlipbookFrameIndex);
        }

        if (_vm.PreviewMode == "AUDIO" && _vm.IsAudioPlaying && !_isSeekingAudio && _audioReader is not null)
        {
            _vm.UpdateAudioProgress(_audioReader.CurrentTime.TotalSeconds, _audioReader.TotalTime.TotalSeconds);
        }

        if (_vm.IsAnimPlaying && _vm.HasAnimation && _vm.TotalAnimFrames > 1)
            _vm.CurrentAnimFrame = (_vm.CurrentAnimFrame + 1) % _vm.TotalAnimFrames;
    }

    private void ApplyFlipbookFrame(int frameIdx)
    {
        if (_ddsFullBitmap is null) return;
        int cols = Math.Max(1, _vm.FlipbookCols);
        int rows = Math.Max(1, _vm.FlipbookRows);
        int cw = Math.Max(1, _ddsFullBitmap.PixelWidth / cols);
        int ch = Math.Max(1, _ddsFullBitmap.PixelHeight / rows);
        int col = frameIdx % cols;
        int row = (frameIdx / cols) % rows;
        DdsBitmapImage.Source = new CroppedBitmap(_ddsFullBitmap, new Int32Rect(col * cw, row * ch, cw, ch));
    }

    private void OnVfxTimerTick(object? sender, EventArgs e)
    {
        if (_vm.PreviewMode != "VFX" || !_vm.IsVfxPlaying || VfxCanvas.ActualWidth <= 10 || VfxCanvas.ActualHeight <= 10)
            return;

        const double dt = 0.016;
        _vfxSpawnAccum += Math.Max(1.0, _vm.VfxEmissionRate) * dt;
        double cx = VfxCanvas.ActualWidth * 0.5;
        double cy = _vm.VfxSpreadDeg >= 180.0 ? VfxCanvas.ActualHeight * 0.52 : VfxCanvas.ActualHeight * 0.68;
        int maxCount = Math.Clamp(_vm.VfxMaxCount, 1, 140);
        int spawnedThisTick = 0;

        while (_vfxSpawnAccum >= 1.0 && _particles.Count < maxCount && spawnedThisTick < 8)
        {
            _vfxSpawnAccum -= 1.0;
            spawnedThisTick++;
            double spreadRad = Math.Clamp(_vm.VfxSpreadDeg, 5.0, 360.0) * Math.PI / 180.0;
            double angle = (_rng.NextDouble() - 0.5) * spreadRad;
            double speed = (35.0 + _rng.NextDouble() * 75.0) * Math.Clamp(_vm.VfxSpeed, 0.25, 4.0);
            double size = _vm.VfxParticleSize * (0.75 + _rng.NextDouble() * 0.55);

            FrameworkElement vis;
            if (_vfxFlipbookFrames.Length > 0)
            {
                var img = _vfxSpritePool.Count > 0
                    ? _vfxSpritePool.Pop()
                    : new Image { Stretch = Stretch.Uniform, IsHitTestVisible = false, RenderTransformOrigin = new Point(0.5, 0.5) };
                img.Width = size;
                img.Height = size;
                img.RenderTransform = new RotateTransform(_rng.NextDouble() * 360.0);
                img.Source = _vfxFlipbookFrames[0];
                img.Visibility = Visibility.Visible;
                vis = img;
            }
            else
            {
                var el = _vfxGlowPool.Count > 0
                    ? _vfxGlowPool.Pop()
                    : new System.Windows.Shapes.Ellipse { IsHitTestVisible = false };
                el.Width = size * 1.35;
                el.Height = size * 1.35;
                el.Fill = _vfxCachedGlowBrush;
                el.Visibility = Visibility.Visible;
                vis = el;
            }

            if (!VfxCanvas.Children.Contains(vis))
                VfxCanvas.Children.Add(vis);
            _particles.Add((vis, size, cx, cy, Math.Sin(angle) * speed, -Math.Cos(angle) * speed, 0.0, Math.Max(0.2, _vm.VfxParticleLife), _rng.Next(0, Math.Max(1, _vfxFlipbookFrames.Length))));
        }

        int totalFrames = _vfxFlipbookFrames.Length;
        double fps = Math.Max(1.0, _vm.FlipbookFps);
        double mid = Math.Clamp(_vm.VfxMidLifeRatio, 0.05, 0.95);
        double aStart = Math.Clamp(_vm.VfxColorStart.ElementAtOrDefault(3), 0.0, 1.0);
        double aMid = Math.Clamp(_vm.VfxColorMiddle.ElementAtOrDefault(3), 0.0, 1.0);
        double aEnd = Math.Clamp(_vm.VfxColorEnd.ElementAtOrDefault(3), 0.0, 1.0);
        double s0 = Math.Max(0.2, _vm.VfxSizeCurve.ElementAtOrDefault(0));
        double s1 = Math.Max(0.2, _vm.VfxSizeCurve.ElementAtOrDefault(1));
        double s2 = Math.Max(0.2, _vm.VfxSizeCurve.ElementAtOrDefault(2));

        for (int i = _particles.Count - 1; i >= 0; i--)
        {
            var p = _particles[i];
            double age = p.Age + dt;
            if (age >= p.MaxAge)
            {
                p.Visual.Visibility = Visibility.Collapsed;
                if (p.Visual is Image pooledImg) _vfxSpritePool.Push(pooledImg);
                else if (p.Visual is System.Windows.Shapes.Ellipse pooledEl) _vfxGlowPool.Push(pooledEl);
                _particles.RemoveAt(i);
                continue;
            }
            double t = age / p.MaxAge;
            double nx = p.X + p.Vx * dt;
            double ny = p.Y + p.Vy * dt;
            double nvy = p.Vy - (_vm.VfxGravity * 75.0 * dt);

            double alpha = t <= mid
                ? aStart + (aMid - aStart) * (t / mid)
                : aMid + (aEnd - aMid) * ((t - mid) / Math.Max(0.01, 1.0 - mid));

            double sizeMul = (t <= mid ? s0 + (s1 - s0) * (t / mid) : s1 + (s2 - s1) * ((t - mid) / Math.Max(0.01, 1.0 - mid))) / s0;
            double curSize = Math.Clamp(p.BaseSize * Math.Clamp(sizeMul, 0.5, 2.5), 8.0, 128.0);

            if (p.Visual is Image img && totalFrames > 0)
            {
                img.Width = curSize;
                img.Height = curSize;
                if (totalFrames > 1)
                {
                    int frame = (p.FrameOffset + (int)(age * fps)) % totalFrames;
                    img.Source = _vfxFlipbookFrames[frame];
                }
            }
            else
            {
                p.Visual.Width = curSize * 1.35;
                p.Visual.Height = curSize * 1.35;
            }

            Canvas.SetLeft(p.Visual, nx - p.Visual.Width * 0.5);
            Canvas.SetTop(p.Visual, ny - p.Visual.Height * 0.5);
            p.Visual.Opacity = Math.Clamp(alpha, 0.0, 1.0);
            _particles[i] = (p.Visual, p.BaseSize, nx, ny, p.Vx, nvy, age, p.MaxAge, p.FrameOffset);
        }
    }

    private void OnToggleVfxPauseClick(object sender, RoutedEventArgs e)
    {
        _vm.IsVfxPlaying = !_vm.IsVfxPlaying;
        if (_vm.IsVfxPlaying) _vfxTimer.Start();
        else _vfxTimer.Stop();
    }

    private void OnClearVfxClick(object sender, RoutedEventArgs e) => ClearVfxParticles();

    private void ClearVfxParticles()
    {
        _vfxSpawnAccum = 0;
        _particles.Clear();
        _vfxSpritePool.Clear();
        _vfxGlowPool.Clear();
        VfxCanvas.Children.Clear();
    }

    private BitmapSource[] BuildPreSlicedFlipbookFrames(BitmapSource? sheet)
    {
        if (sheet is null) return [];
        int cols = Math.Max(1, _vm.FlipbookCols);
        int rows = Math.Max(1, _vm.FlipbookRows);
        if (cols <= 1 && rows <= 1) return [sheet];

        int cw = Math.Max(1, sheet.PixelWidth / cols);
        int ch = Math.Max(1, sheet.PixelHeight / rows);
        var frames = new BitmapSource[cols * rows];
        for (int r = 0; r < rows; r++)
        {
            for (int c = 0; c < cols; c++)
            {
                var crop = new CroppedBitmap(sheet, new Int32Rect(c * cw, r * ch, cw, ch));
                crop.Freeze();
                frames[r * cols + c] = crop;
            }
        }
        return frames;
    }

    private static RadialGradientBrush BuildCachedGlowBrush(float[] rgba)
    {
        byte r = (byte)Math.Clamp((int)(rgba.ElementAtOrDefault(0) * 255), 0, 255);
        byte g = (byte)Math.Clamp((int)(rgba.ElementAtOrDefault(1) * 255), 0, 255);
        byte b = (byte)Math.Clamp((int)(rgba.ElementAtOrDefault(2) * 255), 0, 255);
        var glow = new RadialGradientBrush
        {
            GradientOrigin = new Point(0.5, 0.5),
            Center = new Point(0.5, 0.5),
            RadiusX = 0.5,
            RadiusY = 0.5
        };
        glow.GradientStops.Add(new GradientStop(Color.FromArgb(255, 255, 255, 255), 0.0));
        glow.GradientStops.Add(new GradientStop(Color.FromArgb(215, r, g, b), 0.35));
        glow.GradientStops.Add(new GradientStop(Color.FromArgb(0, r, g, b), 1.0));
        glow.Freeze();
        return glow;
    }

    private static BitmapSource TintSpriteBitmap(BitmapSource src, float[] rgba)
    {
        double rMul = Math.Clamp(rgba.ElementAtOrDefault(0), 0.0f, 1.5f);
        double gMul = Math.Clamp(rgba.ElementAtOrDefault(1), 0.0f, 1.5f);
        double bMul = Math.Clamp(rgba.ElementAtOrDefault(2), 0.0f, 1.5f);
        if (Math.Abs(rMul - 1.0) < 0.02 && Math.Abs(gMul - 1.0) < 0.02 && Math.Abs(bMul - 1.0) < 0.02)
            return src;

        var conv = new FormatConvertedBitmap(src, PixelFormats.Bgra32, null, 0);
        int w = conv.PixelWidth;
        int h = conv.PixelHeight;
        int stride = w * 4;
        var buf = new byte[h * stride];
        conv.CopyPixels(buf, stride, 0);
        for (int i = 0; i < buf.Length; i += 4)
        {
            buf[i] = (byte)Math.Clamp((int)(buf[i] * bMul), 0, 255);
            buf[i + 1] = (byte)Math.Clamp((int)(buf[i + 1] * gMul), 0, 255);
            buf[i + 2] = (byte)Math.Clamp((int)(buf[i + 2] * rMul), 0, 255);
        }
        var tinted = BitmapSource.Create(w, h, 96, 96, PixelFormats.Bgra32, null, buf, stride);
        tinted.Freeze();
        return tinted;
    }

    private BitmapSource CropVfxFlipbookFrame(BitmapSource sheet, int frameIdx)
    {
        int cols = Math.Max(1, _vm.FlipbookCols);
        int rows = Math.Max(1, _vm.FlipbookRows);
        if (cols <= 1 && rows <= 1) return sheet;
        int cw = Math.Max(1, sheet.PixelWidth / cols);
        int ch = Math.Max(1, sheet.PixelHeight / rows);
        int col = frameIdx % cols;
        int row = (frameIdx / cols) % rows;
        return new CroppedBitmap(sheet, new Int32Rect(col * cw, row * ch, cw, ch));
    }

    private readonly List<(MeshGeometry3D Mesh, int VertexCount)> _animatedSubmeshes = new();

    private void ApplyAnimationFrame(int frameIndex)
    {
        if (frameIndex < 0 || frameIndex >= _vm.AnimationFrames.Count)
            return;
        var pos = _vm.AnimationFrames[frameIndex];
        if (_animatedSubmeshes.Count > 0)
        {
            int offset = 0;
            foreach (var (smMesh, vcount) in _animatedSubmeshes)
            {
                int needed = vcount * 3;
                if (offset + needed > pos.Length)
                    break;
                var col = new Point3DCollection(vcount);
                for (int i = 0; i < needed; i += 3)
                    col.Add(new Point3D(pos[offset + i], pos[offset + i + 1], pos[offset + i + 2]));
                smMesh.Positions = col;
                offset += needed;
            }
            return;
        }
        if (_activeMeshGeometry is null)
            return;
        var singleCol = new Point3DCollection(pos.Length / 3);
        for (int i = 0; i + 2 < pos.Length; i += 3)
            singleCol.Add(new Point3D(pos[i], pos[i + 1], pos[i + 2]));
        _activeMeshGeometry.Positions = singleCol;
    }

    private void ApplyActivePane()
    {
        UiPreviewPane.Visibility = Visibility.Collapsed;
        MxmlPreviewBox.Visibility = Visibility.Collapsed;
        AudioPreviewPane.Visibility = Visibility.Collapsed;
        DdsPreviewPane.Visibility = Visibility.Collapsed;
        Mesh3DPreviewPane.Visibility = Visibility.Collapsed;
        VfxPreviewPane.Visibility = Visibility.Collapsed;

        if (_vm.IsMxmlViewActive) MxmlPreviewBox.Visibility = Visibility.Visible;
        else if (_vm.PreviewMode == "UI")
        {
            UiPreviewPane.Visibility = Visibility.Visible;
            if (_vm.HasUiPreviewImage && File.Exists(_vm.UiPreviewPngPath))
                UiBitmapImage.Source = LoadBitmapNoLock(_vm.UiPreviewPngPath);
            else
                RenderLuauUiCanvas();
        }
        else if (_vm.PreviewMode == "MBIN") MxmlPreviewBox.Visibility = Visibility.Visible;
        else if (_vm.PreviewMode == "AUDIO") AudioPreviewPane.Visibility = Visibility.Visible;
        else if (_vm.PreviewMode == "VFX") VfxPreviewPane.Visibility = Visibility.Visible;
        else if (_vm.PreviewMode == "DDS")
        {
            DdsPreviewPane.Visibility = Visibility.Visible;
            TryLoadDdsBitmap();
        }
        else
        {
            Mesh3DPreviewPane.Visibility = Visibility.Visible;
            RenderMesh3D();
        }
    }

    private void RenderMesh3D()
    {
        _animatedSubmeshes.Clear();
        _partModels.Clear();
        _rootAssemblyGroup = null;
        if (_vm.Submeshes.Count > 0)
        {
            var group = new Model3DGroup();
            for (int smIdx = 0; smIdx < _vm.Submeshes.Count; smIdx++)
            {
                var sm = _vm.Submeshes[smIdx];
                if (sm.Positions.Length < 3 || sm.Indices.Length < 3) continue;
                var smMesh = new MeshGeometry3D();
                for (int i = 0; i + 2 < sm.Positions.Length; i += 3)
                    smMesh.Positions.Add(new Point3D(sm.Positions[i], sm.Positions[i + 1], sm.Positions[i + 2]));
                foreach (var idx in sm.Indices)
                    smMesh.TriangleIndices.Add(idx);
                for (int i = 0; i + 1 < sm.Uvs.Length; i += 2)
                    smMesh.TextureCoordinates.Add(new Point(sm.Uvs[i], sm.Uvs[i + 1]));

                Material mat;
                if (!string.IsNullOrWhiteSpace(sm.DiffusePngPath) && File.Exists(sm.DiffusePngPath))
                {
                    var imgBrush = new ImageBrush(LoadBitmapNoLock(sm.DiffusePngPath))
                    {
                        Viewport = new Rect(0, 0, 1, 1),
                        ViewportUnits = BrushMappingMode.Absolute,
                        Viewbox = new Rect(0, 0, 1, 1),
                        ViewboxUnits = BrushMappingMode.RelativeToBoundingBox,
                        TileMode = TileMode.Tile,
                        Stretch = Stretch.Fill
                    };
                    var mg = new MaterialGroup();
                    mg.Children.Add(new DiffuseMaterial(imgBrush));
                    mg.Children.Add(new SpecularMaterial(Brushes.White, 24));
                    mat = mg;
                }
                else
                {
                    byte r = (byte)Math.Clamp((int)(sm.BaseRgba.ElementAtOrDefault(0) * 255), 0, 255);
                    byte g = (byte)Math.Clamp((int)(sm.BaseRgba.ElementAtOrDefault(1) * 255), 0, 255);
                    byte b = (byte)Math.Clamp((int)(sm.BaseRgba.ElementAtOrDefault(2) * 255), 0, 255);
                    var mg = new MaterialGroup();
                    mg.Children.Add(new DiffuseMaterial(new SolidColorBrush(Color.FromRgb(r, g, b))));
                    mg.Children.Add(new SpecularMaterial(Brushes.White, 30));
                    mat = mg;
                }
                var geo = new GeometryModel3D(smMesh, mat) { BackMaterial = mat };
                group.Children.Add(geo);
                _partModels.Add((geo, mat, smIdx));
                _animatedSubmeshes.Add((smMesh, sm.Positions.Length / 3));
            }

            foreach (var part in _vm.SceneParts)
                part.PropertyChanged += (_, _) => ApplyLiveAssemblyTransformsAndMaterials();

            _rootAssemblyGroup = group;
            _activeMeshGeometry = null;
            MeshHostVisual.Content = group;
            ApplyLiveAssemblyTransformsAndMaterials();
            Viewport3D.ZoomExtents();
            return;
        }

        var data = _vm.MeshData ?? AssetInspectorService.CreateBoxFallback("3D Preview", _vm.MeshSummaryText);
        var mesh = new MeshGeometry3D();

        for (int i = 0; i + 2 < data.Positions.Length; i += 3)
            mesh.Positions.Add(new Point3D(data.Positions[i], data.Positions[i + 1], data.Positions[i + 2]));

        foreach (var idx in data.TriangleIndices)
            mesh.TriangleIndices.Add(idx);

        var brush = data.IsWireframeFallback
            ? new SolidColorBrush(Color.FromRgb(124, 58, 237))
            : new SolidColorBrush(Color.FromRgb(56, 189, 248));

        var matGroup = new MaterialGroup();
        matGroup.Children.Add(new DiffuseMaterial(brush));
        matGroup.Children.Add(new SpecularMaterial(Brushes.White, 40));

        var model = new GeometryModel3D(mesh, matGroup) { BackMaterial = matGroup };
        _activeMeshGeometry = mesh;
        MeshHostVisual.Content = model;
        Viewport3D.ZoomExtents();
    }

    private static BitmapImage LoadBitmapNoLock(string path)
    {
        var bmp = new BitmapImage();
        bmp.BeginInit();
        bmp.CacheOption = BitmapCacheOption.OnLoad;
        bmp.UriSource = new Uri(path, UriKind.Absolute);
        bmp.EndInit();
        bmp.Freeze();
        return bmp;
    }

    private void TryLoadDdsBitmap()
    {
        if (!string.IsNullOrWhiteSpace(_vm.DdsPreviewPngPath) && File.Exists(_vm.DdsPreviewPngPath))
        {
            _ddsFullBitmap = LoadBitmapNoLock(_vm.DdsPreviewPngPath);
            if (_vm.FlipbookCols > 1 || _vm.FlipbookRows > 1)
                ApplyFlipbookFrame(0);
            else
                DdsBitmapImage.Source = _ddsFullBitmap;
            return;
        }
        if (string.IsNullOrWhiteSpace(_vm.SourceFilePath) || !File.Exists(_vm.SourceFilePath))
            return;

        try
        {
            using var image = Pfimage.FromFile(_vm.SourceFilePath);
            var format = image.Format switch
            {
                ImageFormat.Rgba32 => PixelFormats.Bgra32,
                ImageFormat.Rgb24 => PixelFormats.Bgr24,
                ImageFormat.Rgb8 => PixelFormats.Gray8,
                _ => PixelFormats.Bgra32
            };
            var bmp = BitmapSource.Create(image.Width, image.Height, 96, 96, format, null, image.Data, image.Stride);
            bmp.Freeze();
            _ddsFullBitmap = bmp;
            if (_vm.FlipbookCols > 1 || _vm.FlipbookRows > 1)
                ApplyFlipbookFrame(0);
            else
                DdsBitmapImage.Source = bmp;
        }
        catch
        {
            // Keep fallback icon if DDS compression variant cannot be decoded
        }
    }

    private void OnAudioPlayPauseClick(object sender, RoutedEventArgs e)
    {
        if (string.IsNullOrWhiteSpace(_vm.PlayableAudioPath) || !File.Exists(_vm.PlayableAudioPath))
            return;
        try
        {
            if (_vm.IsAudioPlaying)
            {
                _vm.IsAudioPlaying = false;
                _waveOut?.Pause();
            }
            else
            {
                if (_waveOut is null || _audioReader is null || _loadedAudioPath != _vm.PlayableAudioPath)
                    OpenAudioFileSafe(_vm.PlayableAudioPath);
                if (_waveOut is not null)
                {
                    if (_audioReader is not null && _audioReader.Position >= _audioReader.Length)
                        _audioReader.Position = 0;
                    _vm.IsAudioPlaying = true;
                    _waveOut.Play();
                    _animTimer.Start();
                }
            }
        }
        catch (Exception ex)
        {
            _vm.IsAudioPlaying = false;
            _vm.AudioStatusNote = $"Playback failed: {ex.Message}";
        }
    }

    private void OnAudioLoopClick(object sender, RoutedEventArgs e) => _vm.IsAudioLooping = !_vm.IsAudioLooping;

    private async void OnExportAsWavClick(object sender, RoutedEventArgs e)
    {
        var src = !string.IsNullOrEmpty(_vm.PlayableAudioPath) && File.Exists(_vm.PlayableAudioPath)
            ? _vm.PlayableAudioPath
            : _vm.SourceFilePath;

        if (string.IsNullOrEmpty(src) || !File.Exists(src))
        {
            MessageBox.Show("Nenhum áudio válido carregado para exportar.", "Audio Export", MessageBoxButton.OK, MessageBoxImage.Warning);
            return;
        }

        var dlg = new SaveFileDialog
        {
            Title = "Export Audio as Standard .WAV",
            Filter = "WAV Audio (*.wav)|*.wav",
            FileName = $"{Path.GetFileNameWithoutExtension(_vm.Title)}.wav"
        };

        if (dlg.ShowDialog() == true)
        {
            try
            {
                if (src.EndsWith(".wav", StringComparison.OrdinalIgnoreCase))
                {
                    File.Copy(src, dlg.FileName, overwrite: true);
                }
                else
                {
                    await _vm.AudioService.ConvertWemToWavAsync(src, dlg.FileName);
                }
                MessageBox.Show($"Áudio exportado com sucesso para:\n{dlg.FileName}", "Audio Export", MessageBoxButton.OK, MessageBoxImage.Information);
            }
            catch (Exception ex)
            {
                MessageBox.Show($"Falha ao exportar áudio: {ex.Message}", "Audio Export", MessageBoxButton.OK, MessageBoxImage.Error);
            }
        }
    }

    private async void OnConvertToWemClick(object sender, RoutedEventArgs e)
    {
        var src = !string.IsNullOrEmpty(_vm.PlayableAudioPath) && File.Exists(_vm.PlayableAudioPath)
            ? _vm.PlayableAudioPath
            : _vm.SourceFilePath;

        if (string.IsNullOrEmpty(src) || !File.Exists(src))
        {
            MessageBox.Show("Nenhum áudio válido carregado para converter.", "WEM Converter", MessageBoxButton.OK, MessageBoxImage.Warning);
            return;
        }

        var dlg = new SaveFileDialog
        {
            Title = "Save as Wwise .WEM (for No Man's Sky)",
            Filter = "Wwise WEM (*.wem)|*.wem",
            FileName = $"{Path.GetFileNameWithoutExtension(_vm.Title)}.wem"
        };

        if (dlg.ShowDialog() == true)
        {
            var res = await _vm.AudioService.ConvertAudioToWemAsync(src, dlg.FileName);
            if (res.Success)
            {
                MessageBox.Show($"Áudio convertido para WEM com sucesso!\n\nSalvo em:\n{dlg.FileName}", "WEM Converter", MessageBoxButton.OK, MessageBoxImage.Information);
            }
            else
            {
                MessageBox.Show($"Erro na conversão para WEM:\n{res.Message}", "WEM Converter", MessageBoxButton.OK, MessageBoxImage.Error);
            }
        }
    }

    private void OnAudioSeekStarted(object sender, MouseButtonEventArgs e) => _isSeekingAudio = true;

    private void OnAudioSeekCompleted(object sender, MouseButtonEventArgs e)
    {
        _isSeekingAudio = false;
        if (_audioReader is not null)
        {
            try
            {
                _audioReader.CurrentTime = TimeSpan.FromSeconds(Math.Clamp(_vm.AudioPositionSeconds, 0.0, _audioReader.TotalTime.TotalSeconds));
                _vm.UpdateAudioProgress(_audioReader.CurrentTime.TotalSeconds, _audioReader.TotalTime.TotalSeconds);
            }
            catch { /* ignore */ }
        }
    }

    private void OnAudioPitchChanged(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        // Pitch UI binding preserved safely without WPF MediaPlayer SpeedRatio crashes
    }

    private void OnNewAudioSeedClick(object sender, RoutedEventArgs e)
    {
        int nextSeed = _vm.AudioSeed + 1;
        _vm.AudioSeed = nextSeed;
        _vm.IsAudioPlaying = true;
        RegenerateProceduralAudioRequested?.Invoke(this, nextSeed);
    }

    private void OnAudioTrackSelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (_suppressClipEvent || _vm.IsLoading) return;
        if (sender is ComboBox cb && cb.SelectedItem is AudioTrackChoice track)
        {
            _vm.AudioSeed = track.Index;
            _vm.IsAudioPlaying = true;
            RegenerateProceduralAudioRequested?.Invoke(this, track.Index);
        }
    }

    private void OnToggleMxmlClick(object sender, RoutedEventArgs e) => ApplyActivePane();

    private static Brush ParseBrush(string hex, Color fallback)
    {
        try
        {
            if (!string.IsNullOrWhiteSpace(hex))
                return (SolidColorBrush)new BrushConverter().ConvertFromString(hex)!;
        }
        catch { /* fallback */ }
        return new SolidColorBrush(fallback);
    }

    private void RenderLuauUiCanvas()
    {
        if (LuauUiCanvas is null) return;
        LuauUiCanvas.Children.Clear();

        const double cw = 1600.0;
        const double ch = 900.0;

        // Subtle 16:9 safe-area guide frame
        var safeRect = new System.Windows.Shapes.Rectangle
        {
            Width = cw * 0.94,
            Height = ch * 0.92,
            Stroke = new SolidColorBrush(Color.FromArgb(40, 148, 163, 184)),
            StrokeThickness = 1,
            StrokeDashArray = [6, 4]
        };
        Canvas.SetLeft(safeRect, cw * 0.03);
        Canvas.SetTop(safeRect, ch * 0.04);
        LuauUiCanvas.Children.Add(safeRect);

        foreach (var w in _vm.HudModel.Widgets)
        {
            if (w.IsHidden) continue;

            double x = (w.X / 100.0) * cw;
            double y = (w.Y / 100.0) * ch;
            double width = Math.Max(24.0, (w.W / 100.0) * cw);
            double height = Math.Max(20.0, (w.H / 100.0) * ch);

            var bg = ParseBrush(w.BgHex, Color.FromArgb(200, 15, 23, 42));
            var border = ParseBrush(w.BorderHex, Color.FromRgb(56, 189, 248));
            var fg = ParseBrush(w.TextHex, Colors.White);

            if (w.Kind == "panel")
            {
                var panel = new Border
                {
                    Width = width,
                    Height = height,
                    Background = bg,
                    BorderBrush = border,
                    BorderThickness = new Thickness(1.5),
                    CornerRadius = new CornerRadius(4),
                    Child = string.IsNullOrWhiteSpace(w.Text) ? null : new Border
                    {
                        VerticalAlignment = VerticalAlignment.Top,
                        Background = new SolidColorBrush(Color.FromArgb(45, 56, 189, 248)),
                        Padding = new Thickness(12, 6, 12, 6),
                        Child = new TextBlock
                        {
                            Text = w.Text,
                            Foreground = fg,
                            FontWeight = FontWeights.SemiBold,
                            FontSize = 15
                        }
                    }
                };
                Canvas.SetLeft(panel, x);
                Canvas.SetTop(panel, y);
                LuauUiCanvas.Children.Add(panel);
            }
            else if (w.Kind is "slider" or "bar")
            {
                var grid = new Grid();
                var track = new Border
                {
                    Background = bg,
                    BorderBrush = border,
                    BorderThickness = new Thickness(1),
                    CornerRadius = new CornerRadius(3)
                };
                var fill = new Border
                {
                    Width = Math.Max(4.0, (width - 4.0) * Math.Clamp(w.FillPct, 0.0, 1.0)),
                    HorizontalAlignment = HorizontalAlignment.Left,
                    Background = w.Kind == "slider"
                        ? new SolidColorBrush(Color.FromArgb(140, 45, 212, 191))
                        : new SolidColorBrush(Color.FromArgb(180, 251, 191, 36)),
                    CornerRadius = new CornerRadius(2),
                    Margin = new Thickness(2)
                };
                var dock = new DockPanel { Margin = new Thickness(10, 0, 10, 0), VerticalAlignment = VerticalAlignment.Center };
                if (!string.IsNullOrWhiteSpace(w.SubText))
                {
                    var valTxt = new TextBlock { Text = w.SubText, Foreground = Brushes.White, FontSize = 13, FontWeight = FontWeights.SemiBold, VerticalAlignment = VerticalAlignment.Center };
                    DockPanel.SetDock(valTxt, Dock.Right);
                    dock.Children.Add(valTxt);
                }
                dock.Children.Add(new TextBlock { Text = w.Text, Foreground = fg, FontSize = 13, VerticalAlignment = VerticalAlignment.Center, TextTrimming = TextTrimming.CharacterEllipsis });

                grid.Children.Add(track);
                grid.Children.Add(fill);
                grid.Children.Add(dock);
                var container = new Border { Width = width, Height = height, Child = grid };
                Canvas.SetLeft(container, x);
                Canvas.SetTop(container, y);
                LuauUiCanvas.Children.Add(container);
            }
            else if (w.Kind is "button" or "badge" or "toggle")
            {
                var btn = new Border
                {
                    Width = width,
                    Height = height,
                    Background = bg,
                    BorderBrush = border,
                    BorderThickness = new Thickness(1.2),
                    CornerRadius = new CornerRadius(3),
                    Padding = new Thickness(8, 2, 8, 2),
                    Child = new TextBlock
                    {
                        Text = w.Kind == "toggle" ? $"[✓] {w.Text}" : w.Text,
                        Foreground = fg,
                        FontSize = 13,
                        FontWeight = FontWeights.SemiBold,
                        HorizontalAlignment = HorizontalAlignment.Center,
                        VerticalAlignment = VerticalAlignment.Center,
                        TextTrimming = TextTrimming.CharacterEllipsis
                    }
                };
                Canvas.SetLeft(btn, x);
                Canvas.SetTop(btn, y);
                LuauUiCanvas.Children.Add(btn);
            }
            else if (w.Kind == "rect")
            {
                var r = new Border { Width = width, Height = height, Background = bg, BorderBrush = border, BorderThickness = new Thickness(1) };
                Canvas.SetLeft(r, x);
                Canvas.SetTop(r, y);
                LuauUiCanvas.Children.Add(r);
            }
            else
            {
                var lbl = new TextBlock
                {
                    Text = w.Text,
                    Foreground = fg,
                    FontSize = 15,
                    FontWeight = FontWeights.Medium,
                    MaxWidth = width,
                    TextTrimming = TextTrimming.CharacterEllipsis
                };
                Canvas.SetLeft(lbl, x);
                Canvas.SetTop(lbl, y);
                LuauUiCanvas.Children.Add(lbl);
            }
        }
    }

    private void OnToggleUiNodeHideClick(object sender, RoutedEventArgs e)
    {
        if (sender is Button btn && btn.Tag is UiTreeNode node)
        {
            node.IsHidden = !node.IsHidden;
            if (!_vm.HasUiPreviewImage && _vm.HudModel.Widgets.Count > 0)
            {
                if (string.Equals(node.Id, _vm.HudModel.LayerName, StringComparison.OrdinalIgnoreCase))
                {
                    foreach (var w in _vm.HudModel.Widgets) w.IsHidden = node.IsHidden;
                    foreach (var ch in node.Children) ch.IsHidden = node.IsHidden;
                }
                else
                {
                    var match = _vm.HudModel.Widgets.FirstOrDefault(w => string.Equals(w.Id, node.Id, StringComparison.OrdinalIgnoreCase));
                    if (match is not null) match.IsHidden = node.IsHidden;
                }
                RenderLuauUiCanvas();
                return;
            }
            var hiddenPaths = _vm.CollectHiddenUiPaths();
            RefreshUiPreviewRequested?.Invoke(this, hiddenPaths);
        }
    }

    private async void OnOpen3DModelClick(object sender, RoutedEventArgs e)
    {
        var dlg = new OpenFileDialog
        {
            Filter = "3D & NMS Models|*.fbx;*.glb;*.gltf;*.obj;*.stl;*.geometry.mbin.pc;*.geometry.mbin;*.scene.mbin|All Files|*.*",
            Title = "Open 3D or NMS Model in Preview"
        };
        if (dlg.ShowDialog() != true) return;

        _vm.LoadFromLocalFile(dlg.FileName);
        ApplyActivePane();

        var ext = Path.GetExtension(dlg.FileName).ToLowerInvariant();
        if (ext is ".fbx" or ".glb" or ".gltf" or ".obj" or ".stl" or ".zip" &&
            Application.Current is App app &&
            app.Services.GetService(typeof(OrionCliService)) is OrionCliService cli &&
            cli.IsSdkAvailable)
        {
            await _vm.LoadLocal3DModelAsync(dlg.FileName, cli);
            RefreshAfterAsyncLoad();
        }
    }

    private void OnAnimClipSelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (_suppressClipEvent || _vm.IsLoading) return;
        if (sender is ComboBox cb && cb.SelectedItem is AnimClipChoice clip && !string.IsNullOrWhiteSpace(clip.Vpath))
            SwitchAnimClipRequested?.Invoke(this, clip.Vpath);
    }

    private void OnAddToProjectClick(object sender, RoutedEventArgs e)
    {
        if (!string.IsNullOrWhiteSpace(_vm.PakArchivePath))
            AddToProjectRequested?.Invoke(this, _vm.PakArchivePath);
    }

    private void OnExportOrganizedClick(object sender, RoutedEventArgs e)
    {
        if (!string.IsNullOrWhiteSpace(_vm.PakArchivePath))
            ExportOrganizedRequested?.Invoke(this, _vm.PakArchivePath);
    }

    private void OnReplaceAssetClick(object sender, RoutedEventArgs e) => ReplaceRequested?.Invoke(this, EventArgs.Empty);

    private void OnCopyElementId(object sender, MouseButtonEventArgs e)
    {
        if (sender is ListBox lb && lb.SelectedItem is string id)
            OrionStudio.UI.Services.SafeClipboard.TrySetText(id.Split(' ')[0]);
    }

    private void OnCycle3DBackgroundClick(object sender, RoutedEventArgs e)
    {
        _bg3DMode = (_bg3DMode + 1) % 3;
        switch (_bg3DMode)
        {
            case 0: // Black
                Viewport3D.Background = new SolidColorBrush(Color.FromRgb(16, 18, 22));
                ViewportGridLines.Fill = new SolidColorBrush(Color.FromRgb(36, 40, 52));
                Btn3DBackground.Content = "BG: Black";
                break;
            case 1: // White
                Viewport3D.Background = new SolidColorBrush(Color.FromRgb(245, 247, 250));
                ViewportGridLines.Fill = new SolidColorBrush(Color.FromRgb(203, 213, 225));
                Btn3DBackground.Content = "BG: White";
                break;
            case 2: // Checkered (PNG transparency grid)
                var group = new DrawingGroup();
                group.Children.Add(new GeometryDrawing(new SolidColorBrush(Color.FromRgb(229, 231, 235)), null, new RectangleGeometry(new Rect(0, 0, 2, 2))));
                var darkSq = new GeometryGroup();
                darkSq.Children.Add(new RectangleGeometry(new Rect(0, 0, 1, 1)));
                darkSq.Children.Add(new RectangleGeometry(new Rect(1, 1, 1, 1)));
                group.Children.Add(new GeometryDrawing(new SolidColorBrush(Color.FromRgb(190, 196, 206)), null, darkSq));
                Viewport3D.Background = new DrawingBrush(group)
                {
                    TileMode = TileMode.Tile,
                    Viewport = new Rect(0, 0, 24, 24),
                    ViewportUnits = BrushMappingMode.Absolute
                };
                ViewportGridLines.Fill = new SolidColorBrush(Color.FromRgb(100, 116, 139));
                Btn3DBackground.Content = "BG: Checkered";
                break;
        }
    }

    private void OnGenerateAmumssPatchClick(object sender, RoutedEventArgs e)
        => CopyPatchForBackend(OrionStudio.Core.Plugins.ProjectBackendResolver.AmumssLua);

    private void OnGenerateNmsPyPatchClick(object sender, RoutedEventArgs e)
        => CopyPatchForBackend(OrionStudio.Core.Plugins.ProjectBackendResolver.NmsPy);

    private void OnGenerateOrionLuauPatchClick(object sender, RoutedEventArgs e)
        => CopyPatchForBackend(OrionStudio.Core.Plugins.ProjectBackendResolver.OrionLuau);

    private void CopyPatchForBackend(string backendId)
    {
        if (MxmlPreviewBox is null) return;
        var caretIdx = Math.Clamp(MxmlPreviewBox.CaretIndex, 0, MxmlPreviewBox.Text.Length);
        var oneBasedLine = MxmlPreviewBox.GetLineIndexFromCharacterIndex(caretIdx) + 1;
        var gen = new MbinPatchGeneratorService();
        var res = gen.GeneratePatchFromMxmlLine(_vm.MxmlText, oneBasedLine, _vm.Subpath, backendId);
        OrionStudio.UI.Services.SafeClipboard.TrySetText(res.GeneratedCode);
        _vm.AddToProjectStatus = res.Ok
            ? $"✓ Copied {backendId} patch for '{res.PropertyName}' to clipboard!"
            : "ℹ Place cursor on a <Property name=\"...\" /> line first.";
    }

    private void ApplyLiveAssemblyTransformsAndMaterials()
    {
        if (_rootAssemblyGroup is null || _partModels.Count == 0) return;

        var rootGroup = new Transform3DGroup();
        rootGroup.Children.Add(new ScaleTransform3D(_vm.WholeModelScale, _vm.WholeModelScale, _vm.WholeModelScale));
        rootGroup.Children.Add(new RotateTransform3D(new AxisAngleRotation3D(new Vector3D(0, 1, 0), _vm.WholeModelRotY)));
        _rootAssemblyGroup.Transform = rootGroup;

        bool anySolo = _vm.SceneParts.Any(p => p.IsSolo);
        _rootAssemblyGroup.Children.Clear();

        foreach (var (model, originalMat, idx) in _partModels)
        {
            if (idx < 0 || idx >= _vm.SceneParts.Count)
            {
                _rootAssemblyGroup.Children.Add(model);
                continue;
            }

            var part = _vm.SceneParts[idx];
            bool visible = anySolo ? part.IsSolo : part.IsVisible;
            if (!visible) continue;

            var partTf = new Transform3DGroup();
            partTf.Children.Add(new ScaleTransform3D(part.PartScale, part.PartScale, part.PartScale, part.CenterX, part.CenterY, part.CenterZ));
            double explodeDist = _vm.ExplodeFactor * 2.5;
            partTf.Children.Add(new TranslateTransform3D(
                part.OffsetX + part.ExplodeDirX * explodeDist,
                part.OffsetY + part.ExplodeDirY * explodeDist,
                part.OffsetZ + part.ExplodeDirZ * explodeDist));
            model.Transform = partTf;

            if (!string.IsNullOrWhiteSpace(part.TintHex))
            {
                try
                {
                    var color = (Color)ColorConverter.ConvertFromString(part.TintHex);
                    var tinted = new MaterialGroup();
                    tinted.Children.Add(new DiffuseMaterial(new SolidColorBrush(color)));
                    tinted.Children.Add(new SpecularMaterial(Brushes.White, 30));
                    model.Material = tinted;
                    model.BackMaterial = tinted;
                }
                catch
                {
                    model.Material = originalMat;
                    model.BackMaterial = originalMat;
                }
            }
            else
            {
                model.Material = originalMat;
                model.BackMaterial = originalMat;
            }

            _rootAssemblyGroup.Children.Add(model);
        }
    }

    private void OnResetAssemblyClick(object sender, RoutedEventArgs e)
    {
        _vm.ResetAssemblyEdits();
        ApplyLiveAssemblyTransformsAndMaterials();
    }

    private void OnShowAllPartsClick(object sender, RoutedEventArgs e)
    {
        foreach (var p in _vm.SceneParts)
        {
            p.IsVisible = true;
            p.IsSolo = false;
        }
        ApplyLiveAssemblyTransformsAndMaterials();
    }

    private void OnPartSoloClick(object sender, RoutedEventArgs e)
    {
        ApplyLiveAssemblyTransformsAndMaterials();
    }

    private void OnPartTintClick(object sender, RoutedEventArgs e)
    {
        if (_vm.SelectedScenePart is null || sender is not Button btn) return;
        _vm.SelectedScenePart.TintHex = btn.Tag as string ?? string.Empty;
        ApplyLiveAssemblyTransformsAndMaterials();
    }

    private void OnRandomVariantClick(object sender, RoutedEventArgs e)
    {
        _vm.AssembleProceduralVariant(randomize: true);
        ApplyLiveAssemblyTransformsAndMaterials();
    }

    private void OnCopyAssemblyPatchClick(object sender, RoutedEventArgs e)
    {
        var code = _vm.BuildOrionLuauPatchSnippet();
        OrionStudio.UI.Services.SafeClipboard.TrySetText(code);
        _vm.AssemblyStatusText = "✓ Copied Orion Luau assembly patch to clipboard!";
    }

    private void OnSaveAssemblyPatchClick(object sender, RoutedEventArgs e)
    {
        SaveAssemblyPatchRequested?.Invoke(this, EventArgs.Empty);
    }

    private void OnCloseClick(object sender, RoutedEventArgs e) => Close();
}
