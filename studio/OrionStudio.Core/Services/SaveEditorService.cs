using System.Buffers.Binary;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace OrionStudio.Core.Services;

public sealed record SaveSlotEntry(
    string Kind, // "NMS_SAVE" | "ORION_MOD_SAVE"
    string DisplayName,
    string SubLabel,
    string FilePath,
    long SizeBytes,
    DateTime LastModifiedUtc)
{
    public string FormattedSize => SizeBytes >= 1024 * 1024
        ? $"{SizeBytes / (1024.0 * 1024.0):0.00} MB"
        : $"{SizeBytes / 1024.0:0.0} KB";
    public string FormattedDate => LastModifiedUtc.ToLocalTime().ToString("dd/MM/yyyy HH:mm");
}

public sealed record NmsSaveQuickStats(
    long Units,
    long Nanites,
    long Quicksilver,
    int Health,
    int Shield,
    string SaveName);

/// <summary>
/// Reads, edits, and safely backs up both native No Man's Sky saves (HG LZ4 0xFEEDA1E5 JSON)
/// and Orion Luau mod saves (orion.storage per-mod JSON files).
/// </summary>
public sealed class SaveEditorService
{
    public const uint HgBlockMagic = 0xFEEDA1E5;
    private const int MaxBlockSize = 0x80000; // 512 KB (standard NMS save block size)

    public List<SaveSlotEntry> DiscoverNmsSaves()
    {
        var list = new List<SaveSlotEntry>();
        var nmsRoot = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
            "HelloGames", "NMS");
        if (!Directory.Exists(nmsRoot)) return list;

        foreach (var profileDir in Directory.GetDirectories(nmsRoot).OrderBy(d => d))
        {
            var profileName = Path.GetFileName(profileDir);
            foreach (var hg in Directory.GetFiles(profileDir, "*.hg")
                         .Where(f => !Path.GetFileName(f).StartsWith("mf_", StringComparison.OrdinalIgnoreCase))
                         .OrderByDescending(File.GetLastWriteTimeUtc))
            {
                var fi = new FileInfo(hg);
                list.Add(new SaveSlotEntry(
                    "NMS_SAVE",
                    $"{fi.Name} ({profileName})",
                    hg,
                    hg,
                    fi.Length,
                    fi.LastWriteTimeUtc));
            }
        }
        return list;
    }

    public List<SaveSlotEntry> DiscoverOrionModSaves(string? nmsGameDir, string? orionRepoRoot)
    {
        var list = new List<SaveSlotEntry>();
        var roots = new List<(string Label, string Dir)>();
        if (!string.IsNullOrWhiteSpace(orionRepoRoot))
            roots.Add(("Workspace", Path.Combine(orionRepoRoot, "runtime", "mods_data")));
        if (!string.IsNullOrWhiteSpace(nmsGameDir))
            roots.Add(("Game", Path.Combine(nmsGameDir, "Binaries", "OrionData")));

        var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var (label, root) in roots)
        {
            if (!Directory.Exists(root)) continue;
            foreach (var modDir in Directory.GetDirectories(root).OrderBy(d => d))
            {
                var modId = Path.GetFileName(modDir);
                foreach (var jsonFile in Directory.GetFiles(modDir, "*.json").OrderBy(f => f))
                {
                    if (!seen.Add(jsonFile)) continue;
                    var fi = new FileInfo(jsonFile);
                    list.Add(new SaveSlotEntry(
                        "ORION_MOD_SAVE",
                        $"{modId} / {Path.GetFileNameWithoutExtension(jsonFile)}",
                        $"{label} • {jsonFile}",
                        jsonFile,
                        fi.Length,
                        fi.LastWriteTimeUtc));
                }
            }
        }
        return list;
    }

    public string LoadSaveAsPrettyJson(SaveSlotEntry entry)
    {
        var bytes = File.ReadAllBytes(entry.FilePath);
        string rawJson = entry.Kind == "NMS_SAVE"
            ? DecompressHgSave(bytes)
            : Encoding.UTF8.GetString(bytes);

        rawJson = rawJson.TrimEnd('\0', ' ', '\r', '\n', '\t');
        try
        {
            using var doc = JsonDocument.Parse(rawJson);
            return JsonSerializer.Serialize(doc.RootElement, new JsonSerializerOptions { WriteIndented = true });
        }
        catch
        {
            return rawJson;
        }
    }

    public NmsSaveQuickStats? TryReadQuickStats(string json)
    {
        try
        {
            var root = JsonNode.Parse(json);
            var playerState = FindPlayerStateNode(root);
            if (playerState is null) return null;

            return new NmsSaveQuickStats(
                Units: ReadLong(playerState, "Units", "yhJ"),
                Nanites: ReadLong(playerState, "Nanites", "7QL"),
                Quicksilver: ReadLong(playerState, "Specials", "kYd"),
                Health: (int)ReadLong(playerState, "Health", "f5Q"),
                Shield: (int)ReadLong(playerState, "Shield", "kOC"),
                SaveName: root?["CommonStateData"]?["SaveName"]?.ToString()
                          ?? root?["BaseContext"]?["PlayerStateData"]?["SaveName"]?.ToString()
                          ?? "NMS Save");
        }
        catch { return null; }
    }

    public string ApplyQuickStats(string json, NmsSaveQuickStats stats)
    {
        var root = JsonNode.Parse(json) ?? throw new InvalidOperationException("Invalid JSON.");
        var playerState = FindPlayerStateNode(root) ?? throw new InvalidOperationException("PlayerStateData not found in save JSON.");

        WriteLong(playerState, stats.Units, "Units", "yhJ");
        WriteLong(playerState, stats.Nanites, "Nanites", "7QL");
        WriteLong(playerState, stats.Quicksilver, "Specials", "kYd");
        WriteLong(playerState, stats.Health, "Health", "f5Q");
        WriteLong(playerState, stats.Shield, "Shield", "kOC");

        return root.ToJsonString(new JsonSerializerOptions { WriteIndented = true });
    }

    public (bool Ok, string Message) SaveWithBackup(SaveSlotEntry entry, string jsonContent, string? backupRoot = null)
    {
        try
        {
            // Validate JSON before touching disk
            using var _ = JsonDocument.Parse(jsonContent);

            var bakDir = backupRoot ?? Path.Combine(
                Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
                "OrionStudio", "save_backups", $"editor_{DateTime.Now:yyyyMMdd_HHmmss}");
            Directory.CreateDirectory(bakDir);
            File.Copy(entry.FilePath, Path.Combine(bakDir, Path.GetFileName(entry.FilePath)), overwrite: true);

            var tmpPath = entry.FilePath + ".orion_tmp";
            if (entry.Kind == "NMS_SAVE")
            {
                var compressed = CompressHgSave(jsonContent);
                File.WriteAllBytes(tmpPath, compressed);
            }
            else
            {
                File.WriteAllText(tmpPath, jsonContent, new UTF8Encoding(false));
            }
            File.Move(tmpPath, entry.FilePath, overwrite: true);

            return (true, $"Saved {Path.GetFileName(entry.FilePath)} (backup -> {bakDir}).");
        }
        catch (Exception ex)
        {
            return (false, $"Save failed: {ex.Message}");
        }
    }

    public string CreateNewOrionModSave(string baseDir, string modId, string key, string initialJson)
    {
        var safeMod = SanitizeKey(modId);
        var safeKey = SanitizeKey(key);
        var dir = Path.Combine(baseDir, safeMod);
        Directory.CreateDirectory(dir);
        var outPath = Path.Combine(dir, $"{safeKey}.json");
        using var doc = JsonDocument.Parse(initialJson);
        var pretty = JsonSerializer.Serialize(doc.RootElement, new JsonSerializerOptions { WriteIndented = true });
        File.WriteAllText(outPath, pretty, new UTF8Encoding(false));
        return outPath;
    }

    public static string DecompressHgSave(byte[] data)
    {
        if (data.Length >= 4 && BinaryPrimitives.ReadUInt32LittleEndian(data) != HgBlockMagic)
            return Encoding.UTF8.GetString(data);

        using var ms = new MemoryStream();
        int pos = 0;
        while (pos + 16 <= data.Length)
        {
            uint magic = BinaryPrimitives.ReadUInt32LittleEndian(data.AsSpan(pos, 4));
            if (magic != HgBlockMagic) break;

            int compSize = (int)BinaryPrimitives.ReadUInt32LittleEndian(data.AsSpan(pos + 4, 4));
            int uncompSize = (int)BinaryPrimitives.ReadUInt32LittleEndian(data.AsSpan(pos + 8, 4));
            pos += 16;
            if (compSize <= 0 || uncompSize <= 0 || uncompSize > 16 * 1024 * 1024 || pos + compSize > data.Length)
                throw new InvalidDataException("Corrupted HG LZ4 save block header.");

            var outBuf = new byte[uncompSize];
            DecodeLz4Block(data.AsSpan(pos, compSize), outBuf);
            ms.Write(outBuf, 0, outBuf.Length);
            pos += compSize;
        }

        return Encoding.UTF8.GetString(ms.ToArray());
    }

    public static byte[] CompressHgSave(string json)
    {
        var raw = Encoding.UTF8.GetBytes(json + "\0");
        using var ms = new MemoryStream();
        Span<byte> header = stackalloc byte[16];
        int offset = 0;
        while (offset < raw.Length)
        {
            int chunkLen = Math.Min(MaxBlockSize, raw.Length - offset);
            var compressed = EncodeLz4Block(raw.AsSpan(offset, chunkLen));
            BinaryPrimitives.WriteUInt32LittleEndian(header[0..4], HgBlockMagic);
            BinaryPrimitives.WriteUInt32LittleEndian(header[4..8], (uint)compressed.Length);
            BinaryPrimitives.WriteUInt32LittleEndian(header[8..12], (uint)chunkLen);
            BinaryPrimitives.WriteUInt32LittleEndian(header[12..16], 0);
            ms.Write(header);
            ms.Write(compressed);
            offset += chunkLen;
        }
        return ms.ToArray();
    }

    private static void DecodeLz4Block(ReadOnlySpan<byte> src, Span<byte> dst)
    {
        int ip = 0, op = 0;
        while (ip < src.Length)
        {
            int token = src[ip++];
            int literalLen = token >> 4;
            if (literalLen == 15)
            {
                byte lenByte;
                do
                {
                    if (ip >= src.Length) throw new InvalidDataException("Truncated LZ4 literal length.");
                    lenByte = src[ip++];
                    literalLen += lenByte;
                } while (lenByte == 255);
            }
            if (literalLen < 0 || ip + literalLen > src.Length || op + literalLen > dst.Length)
                throw new InvalidDataException("Corrupted LZ4 literal bounds.");
            src.Slice(ip, literalLen).CopyTo(dst.Slice(op, literalLen));
            ip += literalLen;
            op += literalLen;
            if (ip >= src.Length) break;

            if (ip + 2 > src.Length) throw new InvalidDataException("Truncated LZ4 match offset.");
            int matchOffset = src[ip++] | (src[ip++] << 8);
            if (matchOffset <= 0 || matchOffset > op) throw new InvalidDataException("Invalid LZ4 match offset.");
            int matchLen = (token & 0x0F) + 4;
            if (matchLen == 19)
            {
                byte lenByte;
                do
                {
                    if (ip >= src.Length) throw new InvalidDataException("Truncated LZ4 match length.");
                    lenByte = src[ip++];
                    matchLen += lenByte;
                } while (lenByte == 255);
            }
            if (op + matchLen > dst.Length) throw new InvalidDataException("Corrupted LZ4 match output bounds.");
            int matchPos = op - matchOffset;
            for (int i = 0; i < matchLen; i++)
                dst[op++] = dst[matchPos + i];
        }
    }

    private static byte[] EncodeLz4Block(ReadOnlySpan<byte> src)
    {
        // Valid LZ4 raw block encoding (literals-only stream; zero external dependencies and 100% spec-compliant)
        using var ms = new MemoryStream(src.Length + (src.Length / 255) + 16);
        int litLen = src.Length;
        int token = Math.Min(15, litLen) << 4;
        ms.WriteByte((byte)token);
        if (litLen >= 15)
        {
            int rem = litLen - 15;
            while (rem >= 255) { ms.WriteByte(255); rem -= 255; }
            ms.WriteByte((byte)rem);
        }
        ms.Write(src);
        return ms.ToArray();
    }

    private static JsonNode? FindPlayerStateNode(JsonNode? root)
    {
        if (root is null) return null;
        if (root["PlayerStateData"] is JsonNode direct) return direct;
        if (root["BaseContext"]?["PlayerStateData"] is JsonNode bc) return bc;
        if (root["vLc"] is JsonNode obf) return obf; // fallback for obfuscated key layout
        return null;
    }

    private static long ReadLong(JsonNode node, params string[] keys)
    {
        foreach (var k in keys)
        {
            if (node[k] is JsonValue v && v.TryGetValue<long>(out var val)) return val;
        }
        return 0;
    }

    private static void WriteLong(JsonNode node, long val, params string[] keys)
    {
        foreach (var k in keys)
        {
            if (node[k] is not null) { node[k] = val; return; }
        }
        node[keys[0]] = val;
    }

    private static string SanitizeKey(string raw)
    {
        var sb = new StringBuilder();
        foreach (var c in raw ?? "")
        {
            if (char.IsLetterOrDigit(c) || c == '_' || c == '-') sb.Append(c);
        }
        return sb.Length == 0 ? "default" : sb.ToString();
    }
}
