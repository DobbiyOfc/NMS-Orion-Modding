using System.Collections.Concurrent;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using OrionStudio.Core.Models;
using OrionStudio.Core.Services;
using Pfim;

namespace OrionStudio.UI.Services;

public sealed class FastPreviewService
{
    private const int ThumbSize = 128;
    private const int MaxMemoryCacheItems = 250;
    private static readonly ConcurrentDictionary<string, ImageSource> RealMemoryCache = new(StringComparer.OrdinalIgnoreCase);
    private static readonly ConcurrentDictionary<FastPreviewKind, ImageSource> PlaceholderCache = new();
    private static readonly SemaphoreSlim LocalWorkerGate = new(Math.Clamp(Environment.ProcessorCount / 2, 2, 4), Math.Clamp(Environment.ProcessorCount / 2, 2, 4));

    private static void CacheInMemory(string key, ImageSource img)
    {
        if (RealMemoryCache.Count >= MaxMemoryCacheItems)
        {
            foreach (var oldKey in RealMemoryCache.Keys.Take(60))
                RealMemoryCache.TryRemove(oldKey, out _);
        }
        RealMemoryCache[key] = img;
    }

    private static OrionCliService? _cli;
    private static Func<string?>? _getGameDir;
    private static string? _customCacheRoot;

    public static void ConfigureContext(OrionCliService? cli, Func<string?>? getGameDir)
    {
        _cli = cli;
        _getGameDir = getGameDir;
    }

    public static void SetCacheRoot(string? cacheDir)
    {
        _customCacheRoot = string.IsNullOrWhiteSpace(cacheDir) ? null : cacheDir.Trim();
    }

    public static string CacheRoot =>
        !string.IsNullOrWhiteSpace(_customCacheRoot)
            ? _customCacheRoot!
            : Path.Combine(AppContext.BaseDirectory, "PreviewCache");

    public static bool HasAnyCachedPreviews()
    {
        try
        {
            return Directory.Exists(CacheRoot) &&
                   Directory.EnumerateFiles(CacheRoot, "*.png", SearchOption.AllDirectories).Any();
        }
        catch
        {
            return false;
        }
    }

    public static ImageSource? TryGetCached(string key)
    {
        if (string.IsNullOrWhiteSpace(key)) return null;
        return RealMemoryCache.TryGetValue(key, out var img) ? img : null;
    }

    public static bool HasDiskCachedPreview(AssetBrowserItem item)
    {
        var key = $"{item.PreviewKind}:{item.PreviewKey}";
        if (RealMemoryCache.ContainsKey(key)) return true;
        return File.Exists(GetDiskCachePath(item.PreviewKind, item.PreviewKey));
    }

    public static async Task<ImageSource?> CachePreviewFromBatchJsonAsync(
        AssetBrowserItem item,
        JsonElement root,
        CancellationToken ct = default)
    {
        var key = $"{item.PreviewKind}:{item.PreviewKey}";
        var diskPath = GetDiskCachePath(item.PreviewKind, item.PreviewKey);
        var mode = root.TryGetProperty("mode", out var mEl) ? mEl.GetString() : null;

        BitmapSource? thumb = null;
        if (root.TryGetProperty("png_path", out var pngEl) && pngEl.GetString() is string pngPath && File.Exists(pngPath))
        {
            thumb = LoadBitmapFromFile(pngPath);
        }
        else if (mode == "DDS" && root.TryGetProperty("file_path", out var ddsEl) && ddsEl.GetString() is string ddsPath && File.Exists(ddsPath))
        {
            thumb = await Task.Run(() => DecodeDdsThumbnail(ddsPath), ct);
        }
        else if (root.TryGetProperty("mesh_json", out var mjEl) && mjEl.GetString() is string mjPath && File.Exists(mjPath))
        {
            var json = await File.ReadAllTextAsync(mjPath, ct);
            using var mdoc = JsonDocument.Parse(json);
            var mr = mdoc.RootElement;
            if (mr.TryGetProperty("submeshes", out var smEl) && smEl.ValueKind == JsonValueKind.Array && smEl.GetArrayLength() > 0)
            {
                thumb = await Task.Run(() => RenderTexturedSubmeshesThumbnail(mr), ct);
            }
            if (thumb is null)
            {
                var mesh = ParseMeshFromPreviewJson(mr);
                if (mesh.Positions.Length >= 9)
                {
                    thumb = await Application.Current.Dispatcher.InvokeAsync(
                        () => RenderMesh3DRasterThumbnail(mesh),
                        System.Windows.Threading.DispatcherPriority.Background,
                        ct);
                }
            }
        }
        else if (mode == "AUDIO" && root.TryGetProperty("waveform", out var wfEl) && wfEl.ValueKind == JsonValueKind.Array)
        {
            var bars = wfEl.EnumerateArray().Select(x => x.GetDouble()).ToArray();
            if (bars.Length > 0)
            {
                thumb = await Application.Current.Dispatcher.InvokeAsync(
                    () => RenderStylizedFastPreview(item, bars),
                    System.Windows.Threading.DispatcherPriority.Background,
                    ct);
            }
        }

        if (thumb is not null)
        {
            if (!thumb.IsFrozen) thumb.Freeze();
            RealMemoryCache[key] = thumb;
            _ = Task.Run(() => SaveToDiskCache(diskPath, thumb), CancellationToken.None);
        }
        return thumb;
    }

    public static ImageSource GetInstantPlaceholder(AssetBrowserItem item)
    {
        if (item.PreviewKind == FastPreviewKind.Audio)
            return RenderStylizedFastPreview(item, null);

        return PlaceholderCache.GetOrAdd(item.PreviewKind, _ => RenderStylizedFastPreview(item, null));
    }

    public static event Action<string>? PreviewUpdated;

    public static async Task SaveHighQualityPreviewFromOpenedAssetAsync(
        OrionStudio.Core.ViewModels.AssetPreviewViewModel vm,
        string archivePath)
    {
        if (string.IsNullOrWhiteSpace(archivePath)) return;
        try
        {
            BitmapSource? generated = null;
            var primaryKind = AssetCuratedOrganizerService.InferPreviewKind(archivePath);

            if (vm.PreviewMode == "3D" && vm.Submeshes is { Count: > 0 })
            {
                var submeshes = vm.Submeshes.Select(s => (
                    pos: s.Positions,
                    idx: s.Indices,
                    uvs: s.Uvs,
                    tex: !string.IsNullOrWhiteSpace(s.DiffusePngPath) && File.Exists(s.DiffusePngPath)
                        ? LoadTexturePixels(s.DiffusePngPath)
                        : null,
                    r: s.BaseRgba is { Length: >= 3 } ? s.BaseRgba[0] : 0.72f,
                    g: s.BaseRgba is { Length: >= 3 } ? s.BaseRgba[1] : 0.80f,
                    b: s.BaseRgba is { Length: >= 3 } ? s.BaseRgba[2] : 0.88f
                )).ToList();

                generated = await Task.Run(() => RasterizeSubmeshTuples(submeshes));
                primaryKind = FastPreviewKind.Object3D;
            }
            else if (vm.PreviewMode == "3D" && vm.MeshData is { Positions.Length: >= 9 })
            {
                generated = await Application.Current.Dispatcher.InvokeAsync(
                    () => RenderMesh3DRasterThumbnail(vm.MeshData),
                    System.Windows.Threading.DispatcherPriority.Background);
                primaryKind = FastPreviewKind.Object3D;
            }
            else if (vm.PreviewMode == "UI" && !string.IsNullOrWhiteSpace(vm.UiPreviewPngPath) && File.Exists(vm.UiPreviewPngPath))
            {
                generated = LoadBitmapFromFile(vm.UiPreviewPngPath);
                primaryKind = FastPreviewKind.Gui;
            }
            else if (vm.PreviewMode == "DDS" && !string.IsNullOrWhiteSpace(vm.DdsPreviewPngPath) && File.Exists(vm.DdsPreviewPngPath))
            {
                generated = LoadBitmapFromFile(vm.DdsPreviewPngPath);
                primaryKind = FastPreviewKind.Dds;
            }

            if (generated is null) return;
            if (!generated.IsFrozen) generated.Freeze();

            // Cache under both Object3D and inferred kind so both Objects and Files views show it immediately,
            // and propagate to sibling .scene.mbin / .geometry.mbin.pc / .geometry.mbin paths with the same stem.
            var kinds = primaryKind == FastPreviewKind.Object3D
                ? new[] { FastPreviewKind.Object3D, FastPreviewKind.Model3D }
                : new[] { primaryKind };

            var targetPaths = new List<string> { archivePath };
            if (primaryKind == FastPreviewKind.Object3D)
            {
                var stem = OrionStudio.Core.Services.AssetCuratedOrganizerService.ExtractObjectStem(archivePath);
                if (!string.IsNullOrWhiteSpace(stem))
                {
                    foreach (var siblingExt in new[] { ".scene.mbin", ".geometry.mbin.pc", ".geometry.mbin", ".geometry.data.mbin.pc" })
                    {
                        var upperSibling = (stem + siblingExt).ToUpperInvariant();
                        if (!string.Equals(upperSibling, archivePath, StringComparison.OrdinalIgnoreCase))
                            targetPaths.Add(upperSibling);
                    }
                }
            }

            foreach (var targetPath in targetPaths)
            {
                foreach (var k in kinds)
                {
                    var key = $"{k}:{targetPath}";
                    CacheInMemory(key, generated);
                }
            }

            var diskPath = GetDiskCachePath(kinds[0], archivePath);
            await Task.Run(() => SaveToDiskCache(diskPath, generated));

            foreach (var targetPath in targetPaths)
                PreviewUpdated?.Invoke(targetPath);
        }
        catch
        {
            // Non-critical preview cache save
        }
    }

    public static async Task<ImageSource> GetOrCreatePreviewAsync(
        AssetBrowserItem item,
        CancellationToken ct = default)
    {
        var key = $"{item.PreviewKind}:{item.PreviewKey}";
        if (RealMemoryCache.TryGetValue(key, out var cached))
            return cached;

        var diskPath = GetDiskCachePath(item.PreviewKind, item.PreviewKey);
        if (File.Exists(diskPath))
        {
            var fromDisk = LoadBitmapFromFile(diskPath);
            if (fromDisk is not null)
            {
                CacheInMemory(key, fromDisk);
                return fromDisk;
            }
        }

        ct.ThrowIfCancellationRequested();

        // 1. Local project files (DDS, PNG, JPG, 3D, Audio)
        if (item.IsLocalProjectFile && !string.IsNullOrWhiteSpace(item.LocalFilePath) && File.Exists(item.LocalFilePath))
        {
            await LocalWorkerGate.WaitAsync(ct);
            try
            {
                if (RealMemoryCache.TryGetValue(key, out cached)) return cached;

                var ext = Path.GetExtension(item.LocalFilePath).ToLowerInvariant();
                BitmapSource? generated = ext switch
                {
                    ".dds" => await Task.Run(() => DecodeDdsThumbnail(item.LocalFilePath), ct),
                    ".png" or ".jpg" or ".jpeg" or ".bmp" => await Task.Run(() => LoadBitmapFromFile(item.LocalFilePath), ct),
                    ".obj" or ".stl" or ".glb" or ".gltf" or ".fbx" => await RenderLocal3DThumbnailAsync(item.LocalFilePath, ct),
                    _ => null
                };

                if (generated is not null)
                {
                    if (!generated.IsFrozen) generated.Freeze();
                    CacheInMemory(key, generated);
                    _ = Task.Run(() => SaveToDiskCache(diskPath, generated), CancellationToken.None);
                    return generated;
                }
            }
            finally
            {
                LocalWorkerGate.Release();
            }
        }

        // Do NOT auto-extract PCBANKS items in background; only show cached previews or instant placeholders
        // until the user explicitly opens a 3D/asset in the Previewer.
        return await Application.Current.Dispatcher.InvokeAsync(
            () => RenderStylizedFastPreview(item, null),
            System.Windows.Threading.DispatcherPriority.Background,
            ct);
    }

    private static async Task<BitmapSource?> ExtractRealPakThumbnailAsync(
        string vpath,
        string gameDir,
        AssetBrowserItem item,
        CancellationToken ct)
    {
        if (_cli is null) return null;

        var hash = Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(vpath.ToLowerInvariant())))[..12];
        var outDir = Path.Combine(Path.GetTempPath(), "OrionStudioPakCache", hash);
        Directory.CreateDirectory(outDir);

        using var linkedCts = CancellationTokenSource.CreateLinkedTokenSource(ct);
        linkedCts.CancelAfter(TimeSpan.FromSeconds(12));

        var res = await _cli.RunOrionAsync(["preview-pak", vpath, "--out-dir", outDir, "--game-dir", gameDir], null, linkedCts.Token);
        if (res.ExitCode != 0) return null;

        var jsonLine = res.StdOut.Split(['\r', '\n'], StringSplitOptions.RemoveEmptyEntries)
            .LastOrDefault(l => l.TrimStart().StartsWith("{"));
        if (string.IsNullOrWhiteSpace(jsonLine)) return null;

        using var doc = JsonDocument.Parse(jsonLine);
        var root = doc.RootElement;
        var mode = root.TryGetProperty("mode", out var mEl) ? mEl.GetString() : null;

        if (root.TryGetProperty("png_path", out var pngEl) && pngEl.GetString() is string pngPath && File.Exists(pngPath))
            return LoadBitmapFromFile(pngPath);

        if (root.TryGetProperty("sprite_png", out var spEl) && spEl.GetString() is string spPath && File.Exists(spPath))
            return LoadBitmapFromFile(spPath);

        if (mode == "DDS" && root.TryGetProperty("file_path", out var ddsEl) && ddsEl.GetString() is string ddsPath && File.Exists(ddsPath))
            return await Task.Run(() => DecodeDdsThumbnail(ddsPath), ct);

        if (mode == "3D" && root.TryGetProperty("mesh_result", out var mr) && mr.ValueKind == JsonValueKind.Object)
        {
            if (mr.TryGetProperty("submeshes", out var smEl) && smEl.ValueKind == JsonValueKind.Array && smEl.GetArrayLength() > 0)
            {
                var texThumb = await Task.Run(() => RenderTexturedSubmeshesThumbnail(mr), ct);
                if (texThumb is not null) return texThumb;
            }
            var mesh = ParseMeshFromPreviewJson(mr);
            if (mesh.Positions.Length >= 9)
            {
                return await Application.Current.Dispatcher.InvokeAsync(
                    () => RenderMesh3DRasterThumbnail(mesh),
                    System.Windows.Threading.DispatcherPriority.Background,
                    ct);
            }
        }

        if (mode == "AUDIO" && root.TryGetProperty("waveform", out var wfEl) && wfEl.ValueKind == JsonValueKind.Array)
        {
            var bars = wfEl.EnumerateArray().Select(x => x.GetDouble()).ToArray();
            if (bars.Length > 0)
            {
                return await Application.Current.Dispatcher.InvokeAsync(
                    () => RenderStylizedFastPreview(item, bars),
                    System.Windows.Threading.DispatcherPriority.Background,
                    ct);
            }
        }

        return null;
    }

    private static async Task<BitmapSource?> RenderLocal3DThumbnailAsync(string path, CancellationToken ct)
    {
        var inspector = new AssetInspectorService();
        var mesh = await Task.Run(() => inspector.Inspect3DFile(path), ct);
        if (mesh.Positions.Length < 9) return null;
        return await Application.Current.Dispatcher.InvokeAsync(
            () => RenderMesh3DRasterThumbnail(mesh),
            System.Windows.Threading.DispatcherPriority.Background,
            ct);
    }

    private static Mesh3DData ParseMeshFromPreviewJson(JsonElement mr)
    {
        var positions = mr.TryGetProperty("positions", out var posEl) && posEl.ValueKind == JsonValueKind.Array
            ? posEl.EnumerateArray().Select(x => x.GetSingle()).ToArray()
            : Array.Empty<float>();
        var indices = mr.TryGetProperty("indices", out var idxEl) && idxEl.ValueKind == JsonValueKind.Array
            ? idxEl.EnumerateArray().Select(x => x.GetInt32()).ToArray()
            : Array.Empty<int>();
        return new Mesh3DData(positions, indices, positions.Length / 3, indices.Length / 3, 1, "3D", "", false);
    }

    private sealed record TexBuffer(byte[] Pixels, int Width, int Height);

    private static BitmapSource? RenderTexturedSubmeshesThumbnail(JsonElement mr)
    {
        if (!mr.TryGetProperty("submeshes", out var smEl) || smEl.ValueKind != JsonValueKind.Array)
            return null;

        var submeshes = new List<(float[] pos, int[] idx, float[] uvs, TexBuffer? tex, float r, float g, float b)>();
        double minX = double.MaxValue, maxX = double.MinValue;
        double minY = double.MaxValue, maxY = double.MinValue;
        double minZ = double.MaxValue, maxZ = double.MinValue;

        foreach (var sm in smEl.EnumerateArray())
        {
            var pos = sm.TryGetProperty("positions", out var pEl) && pEl.ValueKind == JsonValueKind.Array
                ? pEl.EnumerateArray().Select(x => x.GetSingle()).ToArray()
                : Array.Empty<float>();
            var idx = sm.TryGetProperty("indices", out var iEl) && iEl.ValueKind == JsonValueKind.Array
                ? iEl.EnumerateArray().Select(x => x.GetInt32()).ToArray()
                : Array.Empty<int>();
            if (pos.Length < 9 || idx.Length < 3) continue;

            var uvs = sm.TryGetProperty("uvs", out var uEl) && uEl.ValueKind == JsonValueKind.Array
                ? uEl.EnumerateArray().Select(x => x.GetSingle()).ToArray()
                : Array.Empty<float>();

            var diffPath = sm.TryGetProperty("diffuse_png", out var dEl) ? dEl.GetString() : null;
            TexBuffer? tex = !string.IsNullOrWhiteSpace(diffPath) && File.Exists(diffPath) ? LoadTexturePixels(diffPath) : null;

            float br = 0.72f, bg = 0.80f, bb = 0.88f;
            if (sm.TryGetProperty("base_rgba", out var cEl) && cEl.ValueKind == JsonValueKind.Array && cEl.GetArrayLength() >= 3)
            {
                var arr = cEl.EnumerateArray().Select(x => x.GetSingle()).ToArray();
                br = arr[0]; bg = arr[1]; bb = arr[2];
            }

            for (int i = 0; i + 2 < pos.Length; i += 3)
            {
                if (pos[i] < minX) minX = pos[i]; if (pos[i] > maxX) maxX = pos[i];
                if (pos[i + 1] < minY) minY = pos[i + 1]; if (pos[i + 1] > maxY) maxY = pos[i + 1];
                if (pos[i + 2] < minZ) minZ = pos[i + 2]; if (pos[i + 2] > maxZ) maxZ = pos[i + 2];
            }
            submeshes.Add((pos, idx, uvs, tex, br, bg, bb));
        }

        if (submeshes.Count == 0) return null;
        return RasterizeSubmeshTuples(submeshes);
    }

    private static BitmapSource? RasterizeSubmeshTuples(
        List<(float[] pos, int[] idx, float[] uvs, TexBuffer? tex, float r, float g, float b)> submeshes)
    {
        if (submeshes.Count == 0) return null;

        double minX = double.MaxValue, maxX = double.MinValue;
        double minY = double.MaxValue, maxY = double.MinValue;
        double minZ = double.MaxValue, maxZ = double.MinValue;

        foreach (var (pos, _, _, _, _, _, _) in submeshes)
        {
            for (int i = 0; i + 2 < pos.Length; i += 3)
            {
                if (pos[i] < minX) minX = pos[i]; if (pos[i] > maxX) maxX = pos[i];
                if (pos[i + 1] < minY) minY = pos[i + 1]; if (pos[i + 1] > maxY) maxY = pos[i + 1];
                if (pos[i + 2] < minZ) minZ = pos[i + 2]; if (pos[i + 2] > maxZ) maxZ = pos[i + 2];
            }
        }

        double cx = (minX + maxX) * 0.5, cy = (minY + maxY) * 0.5, cz = (minZ + maxZ) * 0.5;
        double span = Math.Max(0.001, Math.Max(maxX - minX, Math.Max(maxY - minY, maxZ - minZ)));
        double scale = (ThumbSize * 0.72) / span;

        const double cosY = 0.819, sinY = 0.574;
        const double cosX = 0.906, sinX = 0.423;

        var fb = new byte[ThumbSize * ThumbSize * 4];
        var zb = new double[ThumbSize * ThumbSize];
        Array.Fill(zb, double.NegativeInfinity);

        // Dark gradient background
        for (int y = 0; y < ThumbSize; y++)
        {
            double t = y / (double)(ThumbSize - 1);
            byte r = (byte)(15 - t * 6);
            byte g = (byte)(23 - t * 10);
            byte b = (byte)(38 - t * 17);
            for (int x = 0; x < ThumbSize; x++)
            {
                int o = (y * ThumbSize + x) * 4;
                fb[o] = b; fb[o + 1] = g; fb[o + 2] = r; fb[o + 3] = 255;
            }
        }

        foreach (var (pos, idx, uvs, tex, br, bg, bb) in submeshes)
        {
            int vc = pos.Length / 3;
            var px = new double[vc];
            var py = new double[vc];
            var pz = new double[vc];

            for (int i = 0; i < vc; i++)
            {
                double x = (pos[i * 3] - cx) * scale;
                double y = (pos[i * 3 + 1] - cy) * scale;
                double z = (pos[i * 3 + 2] - cz) * scale;
                double rx = x * cosY - z * sinY;
                double rz = x * sinY + z * cosY;
                double ry = y * cosX - rz * sinX;
                double rz2 = y * sinX + rz * cosX;
                px[i] = ThumbSize * 0.5 + rx;
                py[i] = ThumbSize * 0.52 - ry;
                pz[i] = rz2;
            }

            bool hasUv = tex is not null && uvs.Length >= vc * 2;
            int triTotal = idx.Length / 3;
            for (int t = 0; t < triTotal; t++)
            {
                int a = idx[t * 3], b = idx[t * 3 + 1], c = idx[t * 3 + 2];
                if ((uint)a >= vc || (uint)b >= vc || (uint)c >= vc) continue;

                double x0 = px[a], y0 = py[a], z0 = pz[a];
                double x1 = px[b], y1 = py[b], z1 = pz[b];
                double x2 = px[c], y2 = py[c], z2 = pz[c];

                double area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0);
                if (Math.Abs(area) < 0.05) continue;

                double ux = x1 - x0, uy = y1 - y0, uz = z1 - z0;
                double vx = x2 - x0, vy = y2 - y0, vz = z2 - z0;
                double nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
                double len = Math.Sqrt(nx * nx + ny * ny + nz * nz);
                double shade = len > 1e-6 ? Math.Clamp(0.35 + 0.65 * Math.Abs((nx * 0.35 - ny * 0.55 + nz * 0.75) / len), 0.3, 1.0) : 0.7;

                int minPx = Math.Max(0, (int)Math.Floor(Math.Min(x0, Math.Min(x1, x2))));
                int maxPx = Math.Min(ThumbSize - 1, (int)Math.Ceiling(Math.Max(x0, Math.Max(x1, x2))));
                int minPy = Math.Max(0, (int)Math.Floor(Math.Min(y0, Math.Min(y1, y2))));
                int maxPy = Math.Min(ThumbSize - 1, (int)Math.Ceiling(Math.Max(y0, Math.Max(y1, y2))));

                double invArea = 1.0 / area;
                for (int pyi = minPy; pyi <= maxPy; pyi++)
                {
                    double sy = pyi + 0.5;
                    for (int pxi = minPx; pxi <= maxPx; pxi++)
                    {
                        double sx = pxi + 0.5;
                        double w0 = ((x1 - sx) * (y2 - sy) - (x2 - sx) * (y1 - sy)) * invArea;
                        double w1 = ((x2 - sx) * (y0 - sy) - (x0 - sx) * (y2 - sy)) * invArea;
                        double w2 = 1.0 - w0 - w1;
                        if (w0 < -0.001 || w1 < -0.001 || w2 < -0.001) continue;

                        double z = w0 * z0 + w1 * z1 + w2 * z2;
                        int pi = pyi * ThumbSize + pxi;
                        if (z <= zb[pi]) continue;
                        zb[pi] = z;

                        byte cr, cg, cb;
                        if (hasUv && tex is not null)
                        {
                            double u = w0 * uvs[a * 2] + w1 * uvs[b * 2] + w2 * uvs[c * 2];
                            double v = w0 * uvs[a * 2 + 1] + w1 * uvs[b * 2 + 1] + w2 * uvs[c * 2 + 1];
                            u -= Math.Floor(u);
                            v -= Math.Floor(v);
                            int tx = Math.Clamp((int)(u * (tex.Width - 1)), 0, tex.Width - 1);
                            int ty = Math.Clamp((int)(v * (tex.Height - 1)), 0, tex.Height - 1);
                            int to = (ty * tex.Width + tx) * 4;
                            cb = (byte)Math.Clamp(tex.Pixels[to] * shade, 0, 255);
                            cg = (byte)Math.Clamp(tex.Pixels[to + 1] * shade, 0, 255);
                            cr = (byte)Math.Clamp(tex.Pixels[to + 2] * shade, 0, 255);
                        }
                        else
                        {
                            cr = (byte)Math.Clamp(br * 255.0 * shade, 0, 255);
                            cg = (byte)Math.Clamp(bg * 255.0 * shade, 0, 255);
                            cb = (byte)Math.Clamp(bb * 255.0 * shade, 0, 255);
                        }

                        int fo = pi * 4;
                        fb[fo] = cb; fb[fo + 1] = cg; fb[fo + 2] = cr; fb[fo + 3] = 255;
                    }
                }
            }
        }

        var bmp = BitmapSource.Create(ThumbSize, ThumbSize, 96, 96, PixelFormats.Bgra32, null, fb, ThumbSize * 4);
        bmp.Freeze();
        return bmp;
    }

    private static TexBuffer? LoadTexturePixels(string path)
    {
        try
        {
            var bi = new BitmapImage();
            bi.BeginInit();
            bi.CacheOption = BitmapCacheOption.OnLoad;
            bi.DecodePixelWidth = 256;
            bi.UriSource = new Uri(path, UriKind.Absolute);
            bi.EndInit();

            var conv = new FormatConvertedBitmap(bi, PixelFormats.Bgra32, null, 0);
            int w = conv.PixelWidth, h = conv.PixelHeight;
            var pixels = new byte[w * h * 4];
            conv.CopyPixels(pixels, w * 4, 0);
            return new TexBuffer(pixels, w, h);
        }
        catch
        {
            return null;
        }
    }

    /// <summary>
    /// Deterministic offscreen 3D software rasterizer using DrawingVisual (never depends on an active HWND).
    /// </summary>
    private static BitmapSource RenderMesh3DRasterThumbnail(Mesh3DData data)
    {
        int vertCount = data.Positions.Length / 3;
        double minX = double.MaxValue, maxX = double.MinValue;
        double minY = double.MaxValue, maxY = double.MinValue;
        double minZ = double.MaxValue, maxZ = double.MinValue;

        for (int i = 0; i < vertCount; i++)
        {
            double x = data.Positions[i * 3], y = data.Positions[i * 3 + 1], z = data.Positions[i * 3 + 2];
            if (x < minX) minX = x; if (x > maxX) maxX = x;
            if (y < minY) minY = y; if (y > maxY) maxY = y;
            if (z < minZ) minZ = z; if (z > maxZ) maxZ = z;
        }

        double cx = (minX + maxX) * 0.5;
        double cy = (minY + maxY) * 0.5;
        double cz = (minZ + maxZ) * 0.5;
        double span = Math.Max(0.001, Math.Max(maxX - minX, Math.Max(maxY - minY, maxZ - minZ)));
        double scale = (ThumbSize * 0.72) / span;

        // Isometric-style rotation (~35 deg yaw, ~25 deg pitch)
        const double cosY = 0.819, sinY = 0.574;
        const double cosX = 0.906, sinX = 0.423;

        var projX = new double[vertCount];
        var projY = new double[vertCount];
        var projZ = new double[vertCount];

        for (int i = 0; i < vertCount; i++)
        {
            double x = (data.Positions[i * 3] - cx) * scale;
            double y = (data.Positions[i * 3 + 1] - cy) * scale;
            double z = (data.Positions[i * 3 + 2] - cz) * scale;

            double rx = x * cosY - z * sinY;
            double rz = x * sinY + z * cosY;
            double ry = y * cosX - rz * sinX;
            double rz2 = y * sinX + rz * cosX;

            projX[i] = ThumbSize * 0.5 + rx;
            projY[i] = ThumbSize * 0.52 - ry;
            projZ[i] = rz2;
        }

        int triTotal = data.TriangleIndices.Length / 3;
        int stride = Math.Max(1, triTotal / 12000);
        var tris = new List<(int a, int b, int c, double z, double shade)>(Math.Min(triTotal, 12000));

        for (int t = 0; t < triTotal; t += stride)
        {
            int a = data.TriangleIndices[t * 3];
            int b = data.TriangleIndices[t * 3 + 1];
            int c = data.TriangleIndices[t * 3 + 2];
            if ((uint)a >= vertCount || (uint)b >= vertCount || (uint)c >= vertCount) continue;

            double ux = projX[b] - projX[a], uy = projY[b] - projY[a], uz = projZ[b] - projZ[a];
            double vx = projX[c] - projX[a], vy = projY[c] - projY[a], vz = projZ[c] - projZ[a];
            double nx = uy * vz - uz * vy;
            double ny = uz * vx - ux * vz;
            double nz = ux * vy - uy * vx;
            double len = Math.Sqrt(nx * nx + ny * ny + nz * nz);
            if (len < 1e-6) continue;

            double shade = Math.Clamp(0.32 + 0.68 * Math.Abs((nx * 0.35 - ny * 0.55 + nz * 0.75) / len), 0.25, 1.0);
            double zAvg = (projZ[a] + projZ[b] + projZ[c]) / 3.0;
            tris.Add((a, b, c, zAvg, shade));
        }

        tris.Sort((p, q) => p.z.CompareTo(q.z));

        var visual = new DrawingVisual();
        using (var dc = visual.RenderOpen())
        {
            dc.DrawRectangle(
                new LinearGradientBrush(Color.FromRgb(15, 23, 38), Color.FromRgb(9, 13, 21), 90),
                null,
                new Rect(0, 0, ThumbSize, ThumbSize));

            foreach (var (a, b, c, _, shade) in tris)
            {
                byte r = (byte)Math.Clamp(85 + shade * 115, 0, 255);
                byte g = (byte)Math.Clamp(135 + shade * 105, 0, 255);
                byte bl = (byte)Math.Clamp(175 + shade * 80, 0, 255);
                var brush = new SolidColorBrush(Color.FromRgb(r, g, bl));

                var geo = new StreamGeometry();
                using (var ctx = geo.Open())
                {
                    ctx.BeginFigure(new Point(projX[a], projY[a]), true, true);
                    ctx.LineTo(new Point(projX[b], projY[b]), false, false);
                    ctx.LineTo(new Point(projX[c], projY[c]), false, false);
                }
                geo.Freeze();
                var edgePen = new Pen(brush, 0.6);
                dc.DrawGeometry(brush, edgePen, geo);
            }
        }

        var rtb = new RenderTargetBitmap(ThumbSize, ThumbSize, 96, 96, PixelFormats.Pbgra32);
        rtb.Render(visual);
        rtb.Freeze();
        return rtb;
    }

    private static BitmapSource? DecodeDdsThumbnail(string ddsPath)
    {
        try
        {
            using var image = Pfimage.FromFile(ddsPath);
            var format = image.Format switch
            {
                Pfim.ImageFormat.Rgba32 => PixelFormats.Bgra32,
                Pfim.ImageFormat.Rgb24 => PixelFormats.Bgr24,
                Pfim.ImageFormat.R5g5b5 => PixelFormats.Bgr555,
                Pfim.ImageFormat.R5g6b5 => PixelFormats.Bgr565,
                Pfim.ImageFormat.Rgba16 => PixelFormats.Bgra32,
                _ => PixelFormats.Bgra32
            };

            var handle = GCHandle.Alloc(image.Data, GCHandleType.Pinned);
            try
            {
                var bmp = BitmapSource.Create(
                    image.Width,
                    image.Height,
                    96,
                    96,
                    format,
                    null,
                    handle.AddrOfPinnedObject(),
                    image.DataLen,
                    image.Stride);

                var scale = Math.Min((double)ThumbSize / bmp.PixelWidth, (double)ThumbSize / bmp.PixelHeight);
                if (scale < 1.0)
                {
                    var scaled = new TransformedBitmap(bmp, new ScaleTransform(scale, scale));
                    scaled.Freeze();
                    return scaled;
                }

                bmp.Freeze();
                return bmp;
            }
            finally
            {
                handle.Free();
            }
        }
        catch
        {
            return null;
        }
    }

    private static BitmapSource? LoadBitmapFromFile(string path)
    {
        try
        {
            var bi = new BitmapImage();
            bi.BeginInit();
            bi.CacheOption = BitmapCacheOption.OnLoad;
            bi.DecodePixelWidth = ThumbSize;
            bi.UriSource = new Uri(path, UriKind.Absolute);
            bi.EndInit();
            bi.Freeze();
            return bi;
        }
        catch
        {
            return null;
        }
    }

    private static BitmapSource RenderStylizedFastPreview(AssetBrowserItem item, double[]? realWaveform)
    {
        var visual = new DrawingVisual();
        using (var dc = visual.RenderOpen())
        {
            var rect = new Rect(0, 0, ThumbSize, ThumbSize);
            var (bgTop, bgBot, accent) = item.PreviewKind switch
            {
                FastPreviewKind.Object3D => (Color.FromRgb(14, 24, 38), Color.FromRgb(9, 14, 22), Color.FromRgb(56, 189, 248)),
                FastPreviewKind.Model3D => (Color.FromRgb(16, 26, 40), Color.FromRgb(10, 15, 24), Color.FromRgb(125, 211, 252)),
                FastPreviewKind.Audio => (Color.FromRgb(32, 16, 32), Color.FromRgb(16, 10, 20), Color.FromRgb(244, 114, 182)),
                FastPreviewKind.Gui => (Color.FromRgb(24, 18, 40), Color.FromRgb(13, 11, 24), Color.FromRgb(167, 139, 250)),
                FastPreviewKind.Dds => (Color.FromRgb(16, 30, 26), Color.FromRgb(10, 18, 16), Color.FromRgb(74, 222, 128)),
                _ => (Color.FromRgb(22, 26, 34), Color.FromRgb(14, 16, 22), Color.FromRgb(148, 163, 184))
            };

            dc.DrawRectangle(new LinearGradientBrush(bgTop, bgBot, 90), null, rect);

            var pen = new Pen(new SolidColorBrush(Color.FromArgb(190, accent.R, accent.G, accent.B)), 1.6);
            var softBrush = new SolidColorBrush(Color.FromArgb(45, accent.R, accent.G, accent.B));

            if (item.PreviewKind is FastPreviewKind.Object3D or FastPreviewKind.Model3D)
            {
                var top = new StreamGeometry();
                using (var ctx = top.Open())
                {
                    ctx.BeginFigure(new Point(64, 24), true, true);
                    ctx.LineTo(new Point(98, 42), true, true);
                    ctx.LineTo(new Point(64, 60), true, true);
                    ctx.LineTo(new Point(30, 42), true, true);
                }
                dc.DrawGeometry(softBrush, pen, top);

                var left = new StreamGeometry();
                using (var ctx = left.Open())
                {
                    ctx.BeginFigure(new Point(30, 42), true, true);
                    ctx.LineTo(new Point(64, 60), true, true);
                    ctx.LineTo(new Point(64, 98), true, true);
                    ctx.LineTo(new Point(30, 80), true, true);
                }
                dc.DrawGeometry(null, pen, left);

                var right = new StreamGeometry();
                using (var ctx = right.Open())
                {
                    ctx.BeginFigure(new Point(98, 42), true, true);
                    ctx.LineTo(new Point(64, 60), true, true);
                    ctx.LineTo(new Point(64, 98), true, true);
                    ctx.LineTo(new Point(98, 80), true, true);
                }
                dc.DrawGeometry(softBrush, pen, right);
            }
            else if (item.PreviewKind == FastPreviewKind.Audio)
            {
                var barBrush = new SolidColorBrush(Color.FromArgb(225, accent.R, accent.G, accent.B));
                if (realWaveform is { Length: > 0 })
                {
                    int count = Math.Min(16, realWaveform.Length);
                    for (int i = 0; i < count; i++)
                    {
                        var sample = realWaveform[i * realWaveform.Length / count];
                        var h = Math.Clamp(sample * 82.0, 10.0, 86.0);
                        dc.DrawRoundedRectangle(barBrush, null, new Rect(16 + i * 6, 64 - h / 2, 3.5, h), 1.5, 1.5);
                    }
                }
                else
                {
                    var hash = Math.Abs(item.Name.GetHashCode());
                    for (int i = 0; i < 16; i++)
                    {
                        var h = 14 + ((hash >> (i % 16)) & 0x1F) * 1.8;
                        dc.DrawRoundedRectangle(barBrush, null, new Rect(16 + i * 6, 64 - h / 2, 3.5, h), 1.5, 1.5);
                    }
                }
            }
            else if (item.PreviewKind == FastPreviewKind.Gui)
            {
                dc.DrawRoundedRectangle(softBrush, pen, new Rect(22, 28, 84, 72), 6, 6);
                dc.DrawLine(pen, new Point(22, 46), new Point(106, 46));
                dc.DrawRoundedRectangle(null, pen, new Rect(30, 56, 30, 32), 3, 3);
                dc.DrawRoundedRectangle(null, pen, new Rect(68, 56, 30, 14), 3, 3);
                dc.DrawRoundedRectangle(null, pen, new Rect(68, 74, 30, 14), 3, 3);
            }
            else
            {
                dc.DrawRoundedRectangle(softBrush, pen, new Rect(30, 28, 68, 72), 6, 6);
                dc.DrawLine(pen, new Point(42, 50), new Point(86, 50));
                dc.DrawLine(pen, new Point(42, 64), new Point(78, 64));
                dc.DrawLine(pen, new Point(42, 78), new Point(70, 78));
            }
        }

        var rtb = new RenderTargetBitmap(ThumbSize, ThumbSize, 96, 96, PixelFormats.Pbgra32);
        rtb.Render(visual);
        rtb.Freeze();
        return rtb;
    }

    private static void SaveToDiskCache(string diskPath, BitmapSource bmp)
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(diskPath)!);
            var encoder = new PngBitmapEncoder();
            encoder.Frames.Add(BitmapFrame.Create(bmp));
            using var fs = File.Create(diskPath);
            encoder.Save(fs);
        }
        catch
        {
            // Non-critical cache write failure
        }
    }

    private static string GetDiskCachePath(FastPreviewKind kind, string previewKey)
    {
        var categoryDir = kind switch
        {
            FastPreviewKind.Object3D or FastPreviewKind.Model3D => "3D Objects",
            FastPreviewKind.Gui => "GUIs",
            FastPreviewKind.Dds => "Textures",
            FastPreviewKind.Audio => "Audio",
            _ => "Data"
        };

        var norm = (previewKey ?? "unknown").Replace('\\', '/').Trim().TrimStart('/');

        // If local absolute path (e.g. C:/...), hash it cleanly under Local/<name>_<hash>.png
        if (Path.IsPathRooted(norm) || norm.Contains(':'))
        {
            var hx = Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(norm.ToLowerInvariant())))[..10];
            var fileName = StripCompoundExtensions(Path.GetFileName(norm));
            return Path.Combine(CacheRoot, categoryDir, "Local", $"{SanitizeSegment(fileName)}_{hx}.png");
        }

        var lower = norm.ToLowerInvariant();
        if (lower.StartsWith("models/common/")) norm = norm["models/common/".Length..];
        else if (lower.StartsWith("models/")) norm = norm["models/".Length..];
        else if (lower.StartsWith("textures/ui/")) norm = norm["textures/ui/".Length..];
        else if (lower.StartsWith("textures/")) norm = norm["textures/".Length..];
        else if (lower.StartsWith("ui/")) norm = norm["ui/".Length..];
        else if (lower.StartsWith("audio/")) norm = norm["audio/".Length..];

        var parts = norm.Split('/', StringSplitOptions.RemoveEmptyEntries);
        if (parts.Length == 0)
            return Path.Combine(CacheRoot, categoryDir, "item.png");

        var safeDirs = parts.Take(parts.Length - 1).Select(SanitizeSegment).ToArray();
        var stem = SanitizeSegment(StripCompoundExtensions(parts[^1]));
        var relDir = safeDirs.Length > 0 ? Path.Combine(safeDirs) : string.Empty;
        return string.IsNullOrEmpty(relDir)
            ? Path.Combine(CacheRoot, categoryDir, $"{stem}.png")
            : Path.Combine(CacheRoot, categoryDir, relDir, $"{stem}.png");
    }

    private static string StripCompoundExtensions(string fileName)
    {
        string[] exts = [".geometry.data.mbin.pc", ".geometry.mbin.pc", ".geometry.mbin", ".scene.mbin", ".material.mbin", ".mbin.pc", ".mbin", ".dds", ".wem", ".ogg", ".wav", ".png", ".jpg"];
        var lower = fileName.ToLowerInvariant();
        foreach (var ext in exts)
        {
            if (lower.EndsWith(ext, StringComparison.Ordinal) && fileName.Length > ext.Length)
                return fileName[..^ext.Length];
        }
        return Path.GetFileNameWithoutExtension(fileName);
    }

    private static string SanitizeSegment(string s)
    {
        var invalid = Path.GetInvalidFileNameChars();
        var clean = new string(s.Select(c => invalid.Contains(c) ? '_' : c).ToArray()).Trim();
        return string.IsNullOrWhiteSpace(clean) ? "_" : clean;
    }
}
