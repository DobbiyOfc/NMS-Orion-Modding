using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;

namespace OrionStudio.Core.Services;

public sealed record AudioConversionResult(bool Success, string Message, string? OutputPath);

public sealed record WemTargetOptions(
    int? TargetChannels = null,
    int? TargetSampleRate = null,
    ushort? TargetFormatTag = null,
    bool PreserveLoopPoints = false,
    uint LoopStartSample = 0,
    uint LoopEndSample = 0);

public sealed record WemAudioSpec(
    bool IsValidRiff,
    int Channels,
    int SampleRate,
    ushort FormatTag,
    ushort BitsPerSample,
    uint ChannelMask,
    uint AvgBytesPerSec,
    uint DataSize,
    double DurationSeconds,
    bool HasLoopPoints,
    uint LoopStartSample,
    uint LoopEndSample,
    string FormatName)
{
    public string ChannelLabel => Channels switch
    {
        1 => "Mono (1ch)",
        2 => "Stereo (2ch)",
        4 => "Quad (4ch)",
        6 => "5.1 Surround (6ch)",
        8 => "7.1 Surround (8ch)",
        _ => $"{Channels}ch"
    };

    public string DurationFormatted
    {
        get
        {
            var sec = Math.Max(0, (int)Math.Round(DurationSeconds));
            return $"{sec / 60:00}:{sec % 60:00}";
        }
    }
}

public sealed class AudioConversionService
{
    private readonly string? _vgmstreamPath;
    private readonly string? _ffmpegPath;
    private readonly string? _wav2wemPath;

    public bool CanDecodeWem => !string.IsNullOrEmpty(_vgmstreamPath) && File.Exists(_vgmstreamPath);
    public bool HasExternalWav2Wem => !string.IsNullOrEmpty(_wav2wemPath) && File.Exists(_wav2wemPath);
    public bool CanEncodeWem => true;
    public bool CanUseFfmpeg => !string.IsNullOrEmpty(_ffmpegPath) && File.Exists(_ffmpegPath);

    public string? VgmstreamPath => _vgmstreamPath;
    public string? FfmpegPath => _ffmpegPath;
    public string? Wav2WemPath => _wav2wemPath;

    public AudioConversionService(string? customWav2Wem = null)
    {
        _vgmstreamPath = LocateToolchainBinary("vgmstream-cli.exe") ?? LocateExecutable("vgmstream-cli.exe");
        _ffmpegPath = LocateToolchainBinary("ffmpeg.exe") ?? LocateExecutable("ffmpeg.exe");
        
        if (!string.IsNullOrEmpty(customWav2Wem))
        {
            _wav2wemPath = File.Exists(customWav2Wem) ? customWav2Wem : null;
        }
        else
        {
            _wav2wemPath = LocateToolchainBinary("wav2wem.exe") ?? LocateExecutable("wav2wem.exe");
        }
    }

    private static string? LocateToolchainBinary(string exeName)
    {
        // 1. Procura na árvore do repositório/workspace
        string[] searchStarts = [AppContext.BaseDirectory, Directory.GetCurrentDirectory()];
        foreach (var start in searchStarts)
        {
            var dir = new DirectoryInfo(start);
            while (dir != null)
            {
                var candidate = Path.Combine(dir.FullName, "toolchain", "audio", exeName);
                if (File.Exists(candidate))
                    return candidate;
                dir = dir.Parent;
            }
        }

        // 2. Procura nos plugins instalados pelo usuário em AppData/OrionStudio/plugins
        var appDataPlugin = Path.Combine(
            Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData),
            "OrionStudio", "plugins", Path.GetFileNameWithoutExtension(exeName), exeName);
        if (File.Exists(appDataPlugin))
            return appDataPlugin;

        return null;
    }

    private static string? LocateExecutable(string exeName)
    {
        // 1. Verifica no PATH do ambiente
        var pathEnv = Environment.GetEnvironmentVariable("PATH") ?? string.Empty;
        var paths = pathEnv.Split(';', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
        foreach (var p in paths)
        {
            try
            {
                var candidate = Path.Combine(p, exeName);
                if (File.Exists(candidate))
                    return candidate;
            }
            catch { /* ignora caminhos inválidos */ }
        }

        // 2. Verifica caminhos comuns do WinGet no AppData Local
        var localAppData = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        var wingetLinks = Path.Combine(localAppData, "Microsoft", "WinGet", "Links", exeName);
        if (File.Exists(wingetLinks)) return wingetLinks;

        var wingetPackages = Path.Combine(localAppData, "Microsoft", "WinGet", "Packages");
        if (Directory.Exists(wingetPackages))
        {
            try
            {
                var found = Directory.GetFiles(wingetPackages, exeName, SearchOption.AllDirectories).FirstOrDefault();
                if (found != null && File.Exists(found)) return found;
            }
            catch { /* ignora */ }
        }

        return null;
    }

    /// <summary>
    /// Decodifica um arquivo .WEM (Wwise) para WAV PCM usando o vgmstream.
    /// Retorna o caminho do WAV gerado (temporário ou no destino indicado).
    /// </summary>
    public async Task<string?> DecodeWemToWavAsync(string wemPath, string? outputWavPath = null, CancellationToken ct = default)
    {
        if (!File.Exists(wemPath)) return null;
        if (!CanDecodeWem)
        {
            // Fallback se vgmstream não estiver configurado
            return null;
        }

        var outPath = outputWavPath;
        if (string.IsNullOrEmpty(outPath))
        {
            var tempDir = Path.Combine(Path.GetTempPath(), "OrionStudioAudioCache");
            Directory.CreateDirectory(tempDir);
            outPath = Path.Combine(tempDir, $"{Path.GetFileNameWithoutExtension(wemPath)}_{Guid.NewGuid():N}.wav");
        }

        var psi = new ProcessStartInfo
        {
            FileName = _vgmstreamPath!,
            Arguments = $"-o \"{outPath}\" \"{wemPath}\"",
            CreateNoWindow = true,
            UseShellExecute = false,
            RedirectStandardOutput = true,
            RedirectStandardError = true
        };

        try
        {
            using var proc = Process.Start(psi);
            if (proc is null) return null;
            await proc.WaitForExitAsync(ct).ConfigureAwait(false);
            return (proc.ExitCode == 0 && File.Exists(outPath)) ? outPath : null;
        }
        catch
        {
            return null;
        }
    }

    /// <summary>
    /// Inspeciona o cabeçalho RIFF/WAVE de um arquivo .WEM ou .WAV sem depender de ferramentas externas.
    /// Detecta canais (Mono/Stereo/5.1), taxa de amostragem, formato Wwise, duração e pontos de loop (chunk smpl).
    /// </summary>
    public static WemAudioSpec InspectWemOrWavHeader(string filePath)
    {
        if (string.IsNullOrWhiteSpace(filePath) || !File.Exists(filePath))
            return new WemAudioSpec(false, 0, 0, 0, 0, 0, 0, 0, 0, false, 0, 0, "Missing");

        byte[] raw;
        try
        {
            using var fs = new FileStream(filePath, FileMode.Open, FileAccess.Read, FileShare.ReadWrite);
            // Lê até 64 KB do início para parsear headers RIFF (ou o arquivo todo se menor)
            int toRead = (int)Math.Min(fs.Length, 65536);
            raw = new byte[toRead];
            int totalRead = 0;
            while (totalRead < toRead)
            {
                int r = fs.Read(raw, totalRead, toRead - totalRead);
                if (r <= 0) break;
                totalRead += r;
            }
            if (totalRead < toRead)
                Array.Resize(ref raw, totalRead);
        }
        catch
        {
            return new WemAudioSpec(false, 0, 0, 0, 0, 0, 0, 0, 0, false, 0, 0, "Unreadable");
        }

        return InspectWemOrWavHeaderBytes(raw);
    }

    public static WemAudioSpec InspectWemOrWavHeaderBytes(ReadOnlySpan<byte> raw)
    {
        if (raw.Length < 12 ||
            raw[0] != 'R' || raw[1] != 'I' || raw[2] != 'F' || raw[3] != 'F' ||
            raw[8] != 'W' || raw[9] != 'A' || raw[10] != 'V' || raw[11] != 'E')
        {
            return new WemAudioSpec(false, 0, 0, 0, 0, 0, 0, 0, 0, false, 0, 0, "Invalid RIFF");
        }

        ushort fmtTag = 0, channels = 0, bitsPerSample = 0;
        uint sampleRate = 0, avgBytesPerSec = 0, channelMask = 0, dataSize = 0;
        bool hasLoop = false;
        uint loopStart = 0, loopEnd = 0;

        int pos = 12;
        while (pos + 8 <= raw.Length)
        {
            uint chunkSize = BitConverter.ToUInt32(raw.Slice(pos + 4, 4));
            int payload = pos + 8;
            bool inBounds = payload + chunkSize <= raw.Length;

            if (raw[pos] == 'f' && raw[pos + 1] == 'm' && raw[pos + 2] == 't' && raw[pos + 3] == ' ' && inBounds && chunkSize >= 16)
            {
                fmtTag = BitConverter.ToUInt16(raw.Slice(payload, 2));
                channels = BitConverter.ToUInt16(raw.Slice(payload + 2, 2));
                sampleRate = BitConverter.ToUInt32(raw.Slice(payload + 4, 4));
                avgBytesPerSec = BitConverter.ToUInt32(raw.Slice(payload + 8, 4));
                bitsPerSample = BitConverter.ToUInt16(raw.Slice(payload + 14, 2));

                if (fmtTag == 0xFFFE && chunkSize >= 40)
                {
                    channelMask = BitConverter.ToUInt32(raw.Slice(payload + 20, 4));
                    fmtTag = BitConverter.ToUInt16(raw.Slice(payload + 24, 2));
                }
                else if (chunkSize >= 24)
                {
                    // Wwise fmt estendido frequentemente guarda dwChannelMask no offset +20
                    channelMask = BitConverter.ToUInt32(raw.Slice(payload + 20, 4));
                }
            }
            else if (raw[pos] == 'd' && raw[pos + 1] == 'a' && raw[pos + 2] == 't' && raw[pos + 3] == 'a')
            {
                dataSize = chunkSize;
                // Para arquivos grandes lidos parcialmente, podemos parar após achar data se já temos fmt
                if (channels > 0 && !inBounds)
                    break;
            }
            else if (raw[pos] == 's' && raw[pos + 1] == 'm' && raw[pos + 2] == 'p' && raw[pos + 3] == 'l' && inBounds && chunkSize >= 60)
            {
                uint numLoops = BitConverter.ToUInt32(raw.Slice(payload + 28, 4));
                if (numLoops > 0)
                {
                    hasLoop = true;
                    loopStart = BitConverter.ToUInt32(raw.Slice(payload + 44, 4));
                    loopEnd = BitConverter.ToUInt32(raw.Slice(payload + 48, 4));
                }
            }

            if (!inBounds) break;
            long next = payload + (long)chunkSize + (chunkSize & 1L);
            if (next > raw.Length || next <= pos) break;
            pos = (int)next;
        }

        double durationSec = (avgBytesPerSec > 0 && dataSize > 0)
            ? dataSize / (double)avgBytesPerSec
            : 0.0;

        string fmtName = fmtTag switch
        {
            0x0001 => "PCM",
            0x0002 => "Wwise IMA ADPCM",
            0x0003 => "IEEE Float PCM",
            0x0069 => "Xbox ADPCM",
            0x0161 or 0x0162 => "WMAv2 / Pro",
            0x8311 => "Wwise Opus",
            0xAAC0 => "Wwise AAC",
            0xFFFF => "Wwise Vorbis",
            _ => $"Wwise (0x{fmtTag:X4})"
        };

        bool valid = channels > 0 && sampleRate > 0 && dataSize > 0;
        return new WemAudioSpec(
            valid,
            channels,
            (int)sampleRate,
            fmtTag,
            bitsPerSample,
            channelMask,
            avgBytesPerSec,
            dataSize,
            durationSec,
            hasLoop,
            loopStart,
            loopEnd,
            fmtName);
    }

    /// <summary>
    /// Converte qualquer áudio (.wav, .mp3, .ogg, .flac) para .WEM (Wwise NMS),
    /// ajustando automaticamente canais (Mono/Stereo/5.1) e sample rate quando targetOptions é informado.
    /// </summary>
    public Task<AudioConversionResult> ConvertAudioToWemAsync(string inputPath, string? outputPath = null, int quality = 4, CancellationToken ct = default)
        => ConvertAudioToWemAsync(inputPath, outputPath, quality, targetOptions: null, ct);

    public async Task<AudioConversionResult> ConvertAudioToWemAsync(
        string inputPath,
        string? outputPath,
        int quality,
        WemTargetOptions? targetOptions,
        CancellationToken ct = default)
    {
        if (!File.Exists(inputPath))
            return new AudioConversionResult(false, $"Arquivo de entrada não encontrado: {inputPath}", null);

        if (!CanEncodeWem)
            return new AudioConversionResult(false, "Codificador wav2wem.exe não encontrado no sistema.", null);

        var ext = Path.GetExtension(inputPath).ToLowerInvariant();
        var outWem = outputPath;
        if (string.IsNullOrEmpty(outWem))
        {
            outWem = Path.ChangeExtension(inputPath, ".wem");
        }

        int targetRate = targetOptions?.TargetSampleRate is > 0 ? targetOptions.TargetSampleRate.Value : 48000;
        int? targetChannels = targetOptions?.TargetChannels is > 0 ? targetOptions.TargetChannels.Value : null;

        var sourceWav = inputPath;
        string? tempPcmWav = null;

        // Se o arquivo for MP3, OGG, FLAC ou WAV que necessita reamostragem / conversão de canais
        if (ext is not ".wav" || CanUseFfmpeg)
        {
            if (CanUseFfmpeg)
            {
                var tempDir = Path.Combine(Path.GetTempPath(), "OrionStudioAudioStaging");
                Directory.CreateDirectory(tempDir);
                tempPcmWav = Path.Combine(tempDir, $"{Guid.NewGuid():N}_{targetRate}hz.wav");

                // Converte para WAV PCM 16-bit com sample rate e canais compatíveis com o WEM alvo
                var chArg = targetChannels.HasValue ? $"-ac {targetChannels.Value} " : string.Empty;
                var ffPsi = new ProcessStartInfo
                {
                    FileName = _ffmpegPath!,
                    Arguments = $"-y -i \"{inputPath}\" -ar {targetRate} {chArg}-acodec pcm_s16le \"{tempPcmWav}\"",
                    CreateNoWindow = true,
                    UseShellExecute = false,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true
                };

                try
                {
                    using var ffProc = Process.Start(ffPsi);
                    if (ffProc != null)
                    {
                        await ffProc.WaitForExitAsync(ct).ConfigureAwait(false);
                        if (ffProc.ExitCode == 0 && File.Exists(tempPcmWav))
                        {
                            sourceWav = tempPcmWav;
                        }
                    }
                }
                catch { /* fallback para input original */ }
            }
        }

        if (!HasExternalWav2Wem)
        {
            try
            {
                if (!Path.GetExtension(sourceWav).Equals(".wav", StringComparison.OrdinalIgnoreCase))
                    return new AudioConversionResult(false, "Para MP3/OGG/FLAC sem wav2wem.exe, instale o ffmpeg ou forneça um arquivo .WAV.", null);

                EncodeWavToWemBuiltIn(sourceWav, outWem, targetOptions);
                return new AudioConversionResult(true, $"Convertido (Orion WEM Open-Source): {Path.GetFileName(outWem)}", outWem);
            }
            catch (Exception ex)
            {
                return new AudioConversionResult(false, $"Erro na codificação WEM integrada: {ex.Message}", null);
            }
            finally
            {
                if (tempPcmWav != null && File.Exists(tempPcmWav))
                {
                    try { File.Delete(tempPcmWav); } catch { }
                }
            }
        }

        // Executa wav2wem externo (C++ orion_wav2wem ou plugin)
        var codecArg = targetOptions?.TargetFormatTag == 0x0002 ? " --codec adpcm" : string.Empty;
        var psi = new ProcessStartInfo
        {
            FileName = _wav2wemPath!,
            Arguments = $"\"{sourceWav}\" -o \"{outWem}\" -q {quality}{codecArg}",
            CreateNoWindow = true,
            UseShellExecute = false,
            RedirectStandardOutput = true,
            RedirectStandardError = true
        };

        try
        {
            using var proc = Process.Start(psi);
            if (proc == null)
                return new AudioConversionResult(false, "Falha ao iniciar processo wav2wem.", null);

            var stdOut = await proc.StandardOutput.ReadToEndAsync(ct).ConfigureAwait(false);
            var stdErr = await proc.StandardError.ReadToEndAsync(ct).ConfigureAwait(false);
            await proc.WaitForExitAsync(ct).ConfigureAwait(false);

            // Limpa temporário intermediário se foi criado
            if (tempPcmWav != null && File.Exists(tempPcmWav))
            {
                try { File.Delete(tempPcmWav); } catch { /* ignora */ }
            }

            if (proc.ExitCode == 0 && File.Exists(outWem))
            {
                return new AudioConversionResult(true, $"Convertido com sucesso: {Path.GetFileName(outWem)}", outWem);
            }

            var err = !string.IsNullOrWhiteSpace(stdErr) ? stdErr : stdOut;
            return new AudioConversionResult(false, $"Erro na codificação WEM: {err.Trim()}", null);
        }
        catch (Exception ex)
        {
            return new AudioConversionResult(false, $"Exceção ao converter para WEM: {ex.Message}", null);
        }
    }

    /// <summary>
    /// Codificador Wwise .WEM open-source integrado (MIT) em C# puro para WAV PCM.
    /// Suporta adaptação automática de canais (Mono/Stereo/Multicanal), reamostragem e preservação de loops (smpl).
    /// </summary>
    public static void EncodeWavToWemBuiltIn(string wavPath, string outWemPath, WemTargetOptions? targetOptions = null)
    {
        var raw = File.ReadAllBytes(wavPath);
        if (raw.Length < 44 ||
            raw[0] != 'R' || raw[1] != 'I' || raw[2] != 'F' || raw[3] != 'F' ||
            raw[8] != 'W' || raw[9] != 'A' || raw[10] != 'V' || raw[11] != 'E')
        {
            throw new InvalidDataException("Arquivo WAV inválido (cabeçalho RIFF/WAVE ausente).");
        }

        ushort fmtTag = 0, channels = 0, bitsPerSample = 0;
        uint sampleRate = 0;
        int dataOffset = -1, dataSize = 0;

        int pos = 12;
        while (pos + 8 <= raw.Length)
        {
            uint chunkSize = BitConverter.ToUInt32(raw, pos + 4);
            int payload = pos + 8;
            if (payload + chunkSize > raw.Length) break;

            if (raw[pos] == 'f' && raw[pos + 1] == 'm' && raw[pos + 2] == 't' && raw[pos + 3] == ' ' && chunkSize >= 16)
            {
                fmtTag = BitConverter.ToUInt16(raw, payload);
                channels = BitConverter.ToUInt16(raw, payload + 2);
                sampleRate = BitConverter.ToUInt32(raw, payload + 4);
                bitsPerSample = BitConverter.ToUInt16(raw, payload + 14);
                if (fmtTag == 0xFFFE && chunkSize >= 40)
                    fmtTag = BitConverter.ToUInt16(raw, payload + 24);
            }
            else if (raw[pos] == 'd' && raw[pos + 1] == 'a' && raw[pos + 2] == 't' && raw[pos + 3] == 'a')
            {
                dataOffset = payload;
                dataSize = (int)chunkSize;
            }
            pos = payload + (int)chunkSize + ((int)chunkSize & 1);
        }

        if (channels == 0 || sampleRate == 0 || dataOffset < 0 || dataSize <= 0)
            throw new InvalidDataException("WAV sem chunks 'fmt ' ou 'data' válidos.");

        if (fmtTag != 1 || bitsPerSample != 16)
            throw new NotSupportedException($"Formato WAV não suportado no modo built-in (tag={fmtTag}, bits={bitsPerSample}). Use WAV PCM 16-bit ou compile wav2wem.exe.");

        int dstChannels = targetOptions?.TargetChannels is > 0 ? targetOptions.TargetChannels.Value : channels;
        uint dstRate = targetOptions?.TargetSampleRate is > 0 ? (uint)targetOptions.TargetSampleRate.Value : sampleRate;

        byte[] pcmBytes;
        if (dstChannels == channels && dstRate == sampleRate)
        {
            pcmBytes = new byte[dataSize];
            Buffer.BlockCopy(raw, dataOffset, pcmBytes, 0, dataSize);
        }
        else
        {
            pcmBytes = ConvertPcm16(raw.AsSpan(dataOffset, dataSize), channels, sampleRate, (ushort)dstChannels, dstRate);
        }

        var outDir = Path.GetDirectoryName(outWemPath);
        if (!string.IsNullOrWhiteSpace(outDir))
            Directory.CreateDirectory(outDir);

        bool writeLoop = targetOptions?.PreserveLoopPoints == true;
        uint smplChunkTotal = writeLoop ? 68u : 0u; // 8-byte header + 60-byte smpl payload (1 loop)

        ushort blockAlign = (ushort)(dstChannels * 2);
        uint avgBytes = dstRate * blockAlign;
        uint riffSize = (uint)(36 + pcmBytes.Length + smplChunkTotal);

        using var fs = new FileStream(outWemPath, FileMode.Create, FileAccess.Write, FileShare.None);
        using var bw = new BinaryWriter(fs);
        bw.Write("RIFF"u8);
        bw.Write(riffSize);
        bw.Write("WAVE"u8);
        bw.Write("fmt "u8);
        bw.Write(16u);
        bw.Write((ushort)1);
        bw.Write((ushort)dstChannels);
        bw.Write(dstRate);
        bw.Write(avgBytes);
        bw.Write(blockAlign);
        bw.Write((ushort)16);
        bw.Write("data"u8);
        bw.Write((uint)pcmBytes.Length);
        bw.Write(pcmBytes);

        if (writeLoop)
        {
            uint totalDstFrames = (uint)Math.Max(1, pcmBytes.Length / blockAlign);
            uint loopStart = Math.Min(targetOptions!.LoopStartSample, totalDstFrames - 1);
            uint loopEnd = targetOptions.LoopEndSample > loopStart && targetOptions.LoopEndSample < totalDstFrames
                ? targetOptions.LoopEndSample
                : totalDstFrames - 1;

            bw.Write("smpl"u8);
            bw.Write(60u);
            bw.Write(0u); // Manufacturer
            bw.Write(0u); // Product
            bw.Write((uint)(1_000_000_000.0 / dstRate)); // Sample period (ns)
            bw.Write(60u); // MIDI unity note
            bw.Write(0u); // MIDI pitch fraction
            bw.Write(0u); // SMPTE format
            bw.Write(0u); // SMPTE offset
            bw.Write(1u); // cSampleLoops
            bw.Write(0u); // cbSamplerData
            // SampleLoop struct (24 bytes)
            bw.Write(0u); // dwIdentifier
            bw.Write(0u); // dwType (0 = forward loop)
            bw.Write(loopStart);
            bw.Write(loopEnd);
            bw.Write(0u); // dwFraction
            bw.Write(0u); // dwPlayCount (0 = infinite)
        }
    }

    private static byte[] ConvertPcm16(ReadOnlySpan<byte> srcBytes, ushort srcCh, uint srcRate, ushort dstCh, uint dstRate)
    {
        int srcFrames = srcBytes.Length / (srcCh * 2);
        if (srcFrames <= 0) return [];

        // 1. Reamostragem linear (ou cópia direta se mesma taxa)
        int dstFrames = srcRate == dstRate
            ? srcFrames
            : Math.Max(1, (int)Math.Round(srcFrames * (dstRate / (double)srcRate)));

        var outBytes = new byte[dstFrames * dstCh * 2];
        double ratio = srcRate == dstRate ? 1.0 : (srcFrames - 1) / (double)Math.Max(1, dstFrames - 1);

        static short ReadSample(ReadOnlySpan<byte> src, int totalFrames, ushort chCount, int frame, int ch)
        {
            int f = Math.Clamp(frame, 0, totalFrames - 1);
            int c = Math.Clamp(ch, 0, chCount - 1);
            return BitConverter.ToInt16(src.Slice((f * chCount + c) * 2, 2));
        }

        for (int df = 0; df < dstFrames; df++)
        {
            double sfPos = srcRate == dstRate ? df : df * ratio;
            int sf0 = (int)sfPos;
            int sf1 = Math.Min(sf0 + 1, srcFrames - 1);
            double frac = sfPos - sf0;

            if (dstCh == 1 && srcCh > 1)
            {
                // Downmix para Mono: média de todos os canais
                double sum = 0;
                for (int c = 0; c < srcCh; c++)
                {
                    double s = ReadSample(srcBytes, srcFrames, srcCh, sf0, c) * (1.0 - frac) +
                               ReadSample(srcBytes, srcFrames, srcCh, sf1, c) * frac;
                    sum += s;
                }
                short mono = (short)Math.Clamp(Math.Round(sum / srcCh), short.MinValue, short.MaxValue);
                BitConverter.TryWriteBytes(outBytes.AsSpan(df * 2, 2), mono);
            }
            else if (srcCh == 1 && dstCh > 1)
            {
                // Upmix de Mono para Stereo/Multicanal (duplica nos canais L/R; outros ficam silenciosos se >2ch)
                double s = ReadSample(srcBytes, srcFrames, srcCh, sf0, 0) * (1.0 - frac) +
                           ReadSample(srcBytes, srcFrames, srcCh, sf1, 0) * frac;
                short val = (short)Math.Clamp(Math.Round(s), short.MinValue, short.MaxValue);
                for (int c = 0; c < dstCh; c++)
                {
                    short chVal = (dstCh == 2 || c < 2) ? val : (short)0;
                    BitConverter.TryWriteBytes(outBytes.AsSpan((df * dstCh + c) * 2, 2), chVal);
                }
            }
            else
            {
                // Mapeamento direto canal-a-canal (com wrap/pad se contagem diferir)
                for (int c = 0; c < dstCh; c++)
                {
                    double s = c < srcCh
                        ? ReadSample(srcBytes, srcFrames, srcCh, sf0, c) * (1.0 - frac) +
                          ReadSample(srcBytes, srcFrames, srcCh, sf1, c) * frac
                        : 0.0;
                    short val = (short)Math.Clamp(Math.Round(s), short.MinValue, short.MaxValue);
                    BitConverter.TryWriteBytes(outBytes.AsSpan((df * dstCh + c) * 2, 2), val);
                }
            }
        }
        return outBytes;
    }

    /// <summary>
    /// Converte um arquivo .WEM para .WAV com nome e caminho definidos.
    /// </summary>
    public async Task<AudioConversionResult> ConvertWemToWavAsync(string wemPath, string outputPath, CancellationToken ct = default)
    {
        if (!File.Exists(wemPath))
            return new AudioConversionResult(false, $"Arquivo .WEM não encontrado: {wemPath}", null);

        var res = await DecodeWemToWavAsync(wemPath, outputPath, ct);
        if (res != null && File.Exists(res))
        {
            return new AudioConversionResult(true, $"WEM convertido para WAV: {Path.GetFileName(res)}", res);
        }

        return new AudioConversionResult(false, "Falha ao decodificar arquivo WEM.", null);
    }
}
