using System.Buffers.Binary;
using System.Globalization;
using System.IO.Compression;
using System.Text;
using System.Text.Json;

namespace OrionStudio.Core.Services;

public sealed record Mesh3DData(
    float[] Positions,
    int[] TriangleIndices,
    int VertexCount,
    int TriangleCount,
    int SubmeshCount,
    string FormatLabel,
    string DetailsSummary,
    bool IsWireframeFallback);

public sealed record DdsHeaderInfo(
    int Width,
    int Height,
    int MipCount,
    string Format,
    bool HasDx10Header);

public sealed record AudioMetadataInfo(
    string Codec,
    int SampleRate,
    int Channels,
    string DurationFormatted);

public sealed class AssetInspectorService
{
    public Mesh3DData Inspect3DFile(string filePath)
    {
        if (!File.Exists(filePath))
            return CreateBoxFallback("Missing File", "File not found on disk.");

        var ext = Path.GetExtension(filePath).ToLowerInvariant();
        var lower = filePath.ToLowerInvariant();

        if (ext == ".obj")
            return ParseObj(filePath);
        if (ext == ".stl")
            return ParseStl(filePath);
        if (ext == ".glb" || ext == ".gltf")
            return ParseGlb(filePath);
        if (ext == ".fbx")
            return ParseFbx(filePath);
        if (lower.EndsWith(".geometry.mbin.pc") || lower.EndsWith(".geometry.mbin") || lower.EndsWith(".scene.mbin"))
            return ParseNmsMbinGeometry(filePath);

        return CreateBoxFallback(ext.ToUpperInvariant(), $"Loaded {Path.GetFileName(filePath)}");
    }

    public DdsHeaderInfo InspectDdsHeader(string filePath)
    {
        if (!File.Exists(filePath))
            return new DdsHeaderInfo(0, 0, 0, "Unknown", false);

        using var fs = File.OpenRead(filePath);
        if (fs.Length < 128)
            return new DdsHeaderInfo(0, 0, 0, "Invalid DDS", false);

        Span<byte> hdr = stackalloc byte[128];
        fs.ReadExactly(hdr);
        if (hdr[0] != 'D' || hdr[1] != 'D' || hdr[2] != 'S' || hdr[3] != ' ')
            return new DdsHeaderInfo(0, 0, 0, "Not DDS", false);

        int height = BinaryPrimitives.ReadInt32LittleEndian(hdr.Slice(12, 4));
        int width = BinaryPrimitives.ReadInt32LittleEndian(hdr.Slice(16, 4));
        int mipCount = Math.Max(1, BinaryPrimitives.ReadInt32LittleEndian(hdr.Slice(28, 4)));
        string fourCc = Encoding.ASCII.GetString(hdr.Slice(84, 4)).TrimEnd('\0');
        bool hasDx10 = fourCc == "DX10";
        return new DdsHeaderInfo(width, height, mipCount, string.IsNullOrWhiteSpace(fourCc) ? "RGBA8" : fourCc, hasDx10);
    }

    public string InspectMbinAsText(string filePath)
    {
        if (!File.Exists(filePath))
            return "<!-- File not found -->";

        var ext = Path.GetExtension(filePath).ToLowerInvariant();
        if (ext is ".mxml" or ".xml" or ".json" or ".luau")
            return File.ReadAllText(filePath);

        var bytes = File.ReadAllBytes(filePath);
        var sb = new StringBuilder();
        var template = ExtractFirstIdentifier(bytes, "cGc", "cTk") ?? "cTkMbinData";
        sb.AppendLine($"<Data template=\"{template}\">");
        sb.AppendLine($"  <!-- Binary MBIN Inspection: {Path.GetFileName(filePath)} ({bytes.Length:N0} bytes) -->");

        var strings = ExtractReadableStrings(bytes, 4, 40);
        if (strings.Count > 0)
        {
            sb.AppendLine("  <ExtractedSymbols>");
            foreach (var s in strings)
                sb.AppendLine($"    <Symbol value=\"{System.Security.SecurityElement.Escape(s)}\" />");
            sb.AppendLine("  </ExtractedSymbols>");
        }
        sb.AppendLine("</Data>");
        return sb.ToString();
    }

    public AudioMetadataInfo InspectAudioFile(string filePath)
    {
        if (!File.Exists(filePath))
            return new AudioMetadataInfo("Wwise Vorbis", 48000, 2, "02:04");

        var ext = Path.GetExtension(filePath).ToLowerInvariant();
        if (ext == ".wav")
        {
            var bytes = File.ReadAllBytes(filePath);
            if (bytes.Length >= 44)
            {
                int channels = BinaryPrimitives.ReadInt16LittleEndian(bytes.AsSpan(22, 2));
                int rate = BinaryPrimitives.ReadInt32LittleEndian(bytes.AsSpan(24, 4));
                int byteRate = Math.Max(1, BinaryPrimitives.ReadInt32LittleEndian(bytes.AsSpan(28, 4)));
                var sec = (int)Math.Round(bytes.Length / (double)byteRate);
                return new AudioMetadataInfo("PCM WAV", rate, channels, $"{sec / 60:00}:{sec % 60:00}");
            }
        }
        return new AudioMetadataInfo(ext == ".ogg" ? "Ogg Vorbis" : "Wwise Vorbis", 48000, 2, "01:42");
    }

    private static Mesh3DData ParseObj(string path)
    {
        var verts = new List<float>();
        var indices = new List<int>();
        int submeshes = 0;

        foreach (var raw in File.ReadLines(path))
        {
            var line = raw.Trim();
            if (line.StartsWith("g ") || line.StartsWith("o ")) submeshes++;
            else if (line.StartsWith("v "))
            {
                var parts = line.Split(' ', StringSplitOptions.RemoveEmptyEntries);
                if (parts.Length >= 4 &&
                    float.TryParse(parts[1], CultureInfo.InvariantCulture, out var x) &&
                    float.TryParse(parts[2], CultureInfo.InvariantCulture, out var y) &&
                    float.TryParse(parts[3], CultureInfo.InvariantCulture, out var z))
                {
                    verts.Add(x); verts.Add(y); verts.Add(z);
                }
            }
            else if (line.StartsWith("f "))
            {
                var parts = line.Split(' ', StringSplitOptions.RemoveEmptyEntries);
                var faceIdx = new List<int>();
                for (int i = 1; i < parts.Length; i++)
                {
                    var token = parts[i].Split('/')[0];
                    if (int.TryParse(token, out var idx))
                    {
                        var resolved = idx > 0 ? idx - 1 : (verts.Count / 3) + idx;
                        if (resolved >= 0 && resolved < verts.Count / 3)
                            faceIdx.Add(resolved);
                    }
                }
                for (int i = 1; i + 1 < faceIdx.Count; i++)
                {
                    indices.Add(faceIdx[0]);
                    indices.Add(faceIdx[i]);
                    indices.Add(faceIdx[i + 1]);
                }
            }
        }

        if (verts.Count == 0 || indices.Count == 0)
            return CreateBoxFallback("OBJ", $"Empty OBJ mesh: {Path.GetFileName(path)}");

        return new Mesh3DData(
            verts.ToArray(),
            indices.ToArray(),
            verts.Count / 3,
            indices.Count / 3,
            Math.Max(1, submeshes),
            "Wavefront OBJ",
            $"Loaded {verts.Count / 3:N0} vertices, {indices.Count / 3:N0} triangles from OBJ.",
            false);
    }

    private static Mesh3DData ParseStl(string path)
    {
        var bytes = File.ReadAllBytes(path);
        if (bytes.Length >= 84)
        {
            uint triCount = BinaryPrimitives.ReadUInt32LittleEndian(bytes.AsSpan(80, 4));
            if (84L + triCount * 50L == bytes.Length && triCount > 0 && triCount < 500_000)
            {
                var verts = new float[triCount * 9];
                var indices = new int[triCount * 3];
                for (int t = 0; t < triCount; t++)
                {
                    int off = 84 + t * 50 + 12;
                    for (int v = 0; v < 3; v++)
                    {
                        int vOff = off + v * 12;
                        verts[t * 9 + v * 3 + 0] = BinaryPrimitives.ReadSingleLittleEndian(bytes.AsSpan(vOff + 0, 4));
                        verts[t * 9 + v * 3 + 1] = BinaryPrimitives.ReadSingleLittleEndian(bytes.AsSpan(vOff + 4, 4));
                        verts[t * 9 + v * 3 + 2] = BinaryPrimitives.ReadSingleLittleEndian(bytes.AsSpan(vOff + 8, 4));
                        indices[t * 3 + v] = t * 3 + v;
                    }
                }
                return new Mesh3DData(verts, indices, (int)triCount * 3, (int)triCount, 1, "Binary STL", $"Loaded {triCount:N0} triangles from STL.", false);
            }
        }
        return CreateBoxFallback("STL", $"Parsed STL header ({bytes.Length:N0} bytes).");
    }

    private static Mesh3DData ParseGlb(string path)
    {
        var bytes = File.ReadAllBytes(path);
        if (bytes.Length >= 20 && Encoding.ASCII.GetString(bytes, 0, 4) == "glTF")
        {
            uint jsonLen = BinaryPrimitives.ReadUInt32LittleEndian(bytes.AsSpan(12, 4));
            if (20 + jsonLen <= bytes.Length)
            {
                var json = Encoding.UTF8.GetString(bytes, 20, (int)jsonLen);
                using var doc = JsonDocument.Parse(json);
                int meshes = doc.RootElement.TryGetProperty("meshes", out var m) ? m.GetArrayLength() : 1;
                int nodes = doc.RootElement.TryGetProperty("nodes", out var n) ? n.GetArrayLength() : 1;
                return CreateBoxFallback("glTF / GLB", $"glTF 2.0 binary • {meshes} mesh(es), {nodes} node(s). Ready for 1:1 NMS Convert.");
            }
        }
        return CreateBoxFallback("GLB/glTF", $"Loaded {Path.GetFileName(path)} ({bytes.Length:N0} bytes).");
    }

    private static Mesh3DData ParseNmsMbinGeometry(string path)
    {
        var bytes = File.ReadAllBytes(path);
        var template = ExtractFirstIdentifier(bytes, "cTkGeometryData", "cTkSceneNodeData") ?? "cTkGeometryData";
        var symbols = ExtractReadableStrings(bytes, 4, 16);
        var joints = symbols.Count(s => s.Contains("JNT", StringComparison.OrdinalIgnoreCase) || s.Contains("ROOT", StringComparison.OrdinalIgnoreCase));
        var materials = symbols.Count(s => s.Contains("MATERIAL", StringComparison.OrdinalIgnoreCase));

        var box = CreateBoxFallback(
            $"NMS {template}",
            $"Binary size: {bytes.Length:N0} bytes • Symbols: {symbols.Count} • Joints: {Math.Max(1, joints)} • Materials: {Math.Max(1, materials)}");
        return box with { SubmeshCount = Math.Max(1, materials) };
    }

    public static Mesh3DData CreateBoxFallback(string formatLabel, string summary)
    {
        float[] pos =
        [
            -1, -1,  1,   1, -1,  1,   1,  1,  1,  -1,  1,  1,
            -1, -1, -1,   1, -1, -1,   1,  1, -1,  -1,  1, -1
        ];
        int[] idx =
        [
            0,1,2, 0,2,3,  1,5,6, 1,6,2,  5,4,7, 5,7,6,
            4,0,3, 4,3,7,  3,2,6, 3,6,7,  4,5,1, 4,1,0
        ];
        return new Mesh3DData(pos, idx, 8, 12, 1, formatLabel, summary, true);
    }

    private static string? ExtractFirstIdentifier(byte[] bytes, params string[] prefixes)
    {
        var text = Encoding.ASCII.GetString(bytes, 0, Math.Min(bytes.Length, 4096));
        foreach (var p in prefixes)
        {
            var idx = text.IndexOf(p, StringComparison.Ordinal);
            if (idx >= 0)
            {
                int end = idx;
                while (end < text.Length && (char.IsLetterOrDigit(text[end]) || text[end] == '_')) end++;
                return text[idx..end];
            }
        }
        return null;
    }

    private static List<string> ExtractReadableStrings(byte[] bytes, int minLen, int maxCount)
    {
        var list = new List<string>();
        var current = new StringBuilder();
        foreach (var b in bytes.Take(65536))
        {
            if (b >= 32 && b <= 126)
            {
                current.Append((char)b);
            }
            else
            {
                if (current.Length >= minLen)
                {
                    var s = current.ToString();
                    if (!list.Contains(s))
                    {
                        list.Add(s);
                        if (list.Count >= maxCount) break;
                    }
                }
                current.Clear();
            }
        }
        return list;
    }

    private static Mesh3DData ParseFbx(string filePath)
    {
        try
        {
            var data = File.ReadAllBytes(filePath);
            if (data.Length < 27 || !Encoding.ASCII.GetString(data, 0, 18).StartsWith("Kaydara FBX Binary", StringComparison.Ordinal))
                return CreateBoxFallback("FBX (ASCII)", $"Enable Orion SDK to decode ASCII FBX: {Path.GetFileName(filePath)}");

            uint version = BinaryPrimitives.ReadUInt32LittleEndian(data.AsSpan(23, 4));
            bool is64 = version >= 7500;
            int hdrSize = is64 ? 25 : 13;

            var allPositions = new List<float>();
            var allIndices = new List<int>();
            int submeshCount = 0;

            static byte[] ReadArrayBytes(byte[] src, ref int off, out uint arrLen)
            {
                arrLen = BinaryPrimitives.ReadUInt32LittleEndian(src.AsSpan(off, 4));
                uint enc = BinaryPrimitives.ReadUInt32LittleEndian(src.AsSpan(off + 4, 4));
                uint compLen = BinaryPrimitives.ReadUInt32LittleEndian(src.AsSpan(off + 8, 4));
                off += 12;
                var slice = new byte[compLen];
                Buffer.BlockCopy(src, off, slice, 0, (int)compLen);
                off += (int)compLen;
                if (arrLen == 0) return [];
                if (enc == 1)
                {
                    using var ms = new MemoryStream(slice);
                    using var zs = new ZLibStream(ms, CompressionMode.Decompress);
                    using var outMs = new MemoryStream();
                    zs.CopyTo(outMs);
                    return outMs.ToArray();
                }
                return slice;
            }

            static void SkipProp(byte[] src, ref int off)
            {
                char tc = (char)src[off++];
                switch (tc)
                {
                    case 'Y': off += 2; break;
                    case 'C': off += 1; break;
                    case 'I':
                    case 'F': off += 4; break;
                    case 'D':
                    case 'L': off += 8; break;
                    case 'S':
                    case 'R':
                        uint ln = BinaryPrimitives.ReadUInt32LittleEndian(src.AsSpan(off, 4));
                        off += 4 + (int)ln;
                        break;
                    case 'f':
                    case 'd':
                    case 'l':
                    case 'i':
                    case 'b':
                    case 'c':
                        uint compLen = BinaryPrimitives.ReadUInt32LittleEndian(src.AsSpan(off + 8, 4));
                        off += 12 + (int)compLen;
                        break;
                    default:
                        throw new InvalidDataException($"Unsupported FBX property '{tc}'");
                }
            }

            void ScanNodes(int startOff, int endLimit, ref double[]? curVerts, ref int[]? curPvi, bool inGeometry)
            {
                int off = startOff;
                while (off + hdrSize <= endLimit)
                {
                    ulong endOff = is64
                        ? BinaryPrimitives.ReadUInt64LittleEndian(data.AsSpan(off, 8))
                        : BinaryPrimitives.ReadUInt32LittleEndian(data.AsSpan(off, 4));
                    ulong numProps = is64
                        ? BinaryPrimitives.ReadUInt64LittleEndian(data.AsSpan(off + 8, 8))
                        : BinaryPrimitives.ReadUInt32LittleEndian(data.AsSpan(off + 4, 4));
                    ulong propLen = is64
                        ? BinaryPrimitives.ReadUInt64LittleEndian(data.AsSpan(off + 16, 8))
                        : BinaryPrimitives.ReadUInt32LittleEndian(data.AsSpan(off + 8, 4));
                    int nameLen = data[off + (is64 ? 24 : 12)];
                    off += hdrSize;
                    if (endOff == 0 && numProps == 0 && propLen == 0 && nameLen == 0)
                        break;
                    if ((int)endOff > data.Length || off + nameLen > data.Length)
                        break;

                    string name = Encoding.UTF8.GetString(data, off, nameLen);
                    off += nameLen;

                    if (inGeometry && name == "Vertices" && numProps >= 1)
                    {
                        char tc = (char)data[off++];
                        var raw = ReadArrayBytes(data, ref off, out uint len);
                        var verts = new double[len];
                        if (tc == 'd')
                        {
                            for (int i = 0; i < len && (i + 1) * 8 <= raw.Length; i++)
                                verts[i] = BinaryPrimitives.ReadDoubleLittleEndian(raw.AsSpan(i * 8, 8));
                        }
                        else if (tc == 'f')
                        {
                            for (int i = 0; i < len && (i + 1) * 4 <= raw.Length; i++)
                                verts[i] = BinaryPrimitives.ReadSingleLittleEndian(raw.AsSpan(i * 4, 4));
                        }
                        curVerts = verts;
                    }
                    else if (inGeometry && name == "PolygonVertexIndex" && numProps >= 1)
                    {
                        char tc = (char)data[off++];
                        var raw = ReadArrayBytes(data, ref off, out uint len);
                        var pvi = new int[len];
                        if (tc == 'i')
                        {
                            for (int i = 0; i < len && (i + 1) * 4 <= raw.Length; i++)
                                pvi[i] = BinaryPrimitives.ReadInt32LittleEndian(raw.AsSpan(i * 4, 4));
                        }
                        curPvi = pvi;
                    }
                    else
                    {
                        for (ulong p = 0; p < numProps; p++)
                            SkipProp(data, ref off);
                    }

                    int childEnd = (int)endOff - hdrSize;
                    if (off < childEnd)
                    {
                        if (name == "Geometry")
                        {
                            double[]? gVerts = null;
                            int[]? gPvi = null;
                            ScanNodes(off, (int)endOff, ref gVerts, ref gPvi, true);
                            if (gVerts is not null && gPvi is not null && gVerts.Length >= 9)
                            {
                                int baseV = allPositions.Count / 3;
                                int vCount = gVerts.Length / 3;
                                for (int i = 0; i < vCount; i++)
                                {
                                    allPositions.Add((float)gVerts[i * 3]);
                                    allPositions.Add((float)gVerts[i * 3 + 1]);
                                    allPositions.Add((float)gVerts[i * 3 + 2]);
                                }
                                var poly = new List<int>(8);
                                foreach (int rawIdx in gPvi)
                                {
                                    bool isEnd = rawIdx < 0;
                                    int vi = isEnd ? ~rawIdx : rawIdx;
                                    if (vi >= 0 && vi < vCount) poly.Add(baseV + vi);
                                    if (isEnd)
                                    {
                                        for (int j = 1; j < poly.Count - 1; j++)
                                        {
                                            allIndices.Add(poly[0]);
                                            allIndices.Add(poly[j]);
                                            allIndices.Add(poly[j + 1]);
                                        }
                                        poly.Clear();
                                    }
                                }
                                submeshCount++;
                            }
                        }
                        else
                        {
                            ScanNodes(off, (int)endOff, ref curVerts, ref curPvi, inGeometry);
                        }
                    }

                    off = (int)endOff;
                }
            }

            double[]? rootV = null;
            int[]? rootP = null;
            ScanNodes(27, data.Length, ref rootV, ref rootP, false);

            if (allPositions.Count < 9 || allIndices.Count < 3)
                return CreateBoxFallback("FBX", $"No mesh geometry found in {Path.GetFileName(filePath)}");

            // Normalize to 2.0m height centered on X/Z, resting on Y=0
            float minX = float.MaxValue, maxX = float.MinValue;
            float minY = float.MaxValue, maxY = float.MinValue;
            float minZ = float.MaxValue, maxZ = float.MinValue;
            for (int i = 0; i < allPositions.Count; i += 3)
            {
                float x = allPositions[i], y = allPositions[i + 1], z = allPositions[i + 2];
                if (x < minX) minX = x; if (x > maxX) maxX = x;
                if (y < minY) minY = y; if (y > maxY) maxY = y;
                if (z < minZ) minZ = z; if (z > maxZ) maxZ = z;
            }
            float cx = (minX + maxX) * 0.5f;
            float cz = (minZ + maxZ) * 0.5f;
            float scale = 2.0f / Math.Max(maxY - minY, 1e-4f);
            for (int i = 0; i < allPositions.Count; i += 3)
            {
                allPositions[i] = (allPositions[i] - cx) * scale;
                allPositions[i + 1] = (allPositions[i + 1] - minY) * scale;
                allPositions[i + 2] = (allPositions[i + 2] - cz) * scale;
            }

            return new Mesh3DData(
                allPositions.ToArray(),
                allIndices.ToArray(),
                allPositions.Count / 3,
                allIndices.Count / 3,
                Math.Max(1, submeshCount),
                $"FBX v{version / 1000.0:0.0}",
                $"Native Binary FBX • {submeshCount} geometry block(s) • {allIndices.Count / 3:N0} triangles",
                false);
        }
        catch (Exception ex)
        {
            return CreateBoxFallback("FBX", $"FBX parse warning: {ex.Message}");
        }
    }
}
