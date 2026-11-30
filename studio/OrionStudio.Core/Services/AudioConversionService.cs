using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;

namespace OrionStudio.Core.Services;

public sealed record AudioConversionResult(bool Success, string Message, string? OutputPath);

public sealed class AudioConversionService
{
    private readonly string? _vgmstreamPath;
    private readonly string? _ffmpegPath;
    private readonly string? _wav2wemPath;

    public bool CanDecodeWem => !string.IsNullOrEmpty(_vgmstreamPath) && File.Exists(_vgmstreamPath);
    public bool CanEncodeWem => !string.IsNullOrEmpty(_wav2wemPath) && File.Exists(_wav2wemPath);
    public bool CanUseFfmpeg => !string.IsNullOrEmpty(_ffmpegPath) && File.Exists(_ffmpegPath);

    public string? VgmstreamPath => _vgmstreamPath;
    public string? FfmpegPath => _ffmpegPath;
    public string? Wav2WemPath => _wav2wemPath;

    public AudioConversionService(string? customWav2Wem = null)
    {
        _vgmstreamPath = LocateToolchainBinary("vgmstream-cli.exe") ?? LocateExecutable("vgmstream-cli.exe");
        _ffmpegPath = LocateToolchainBinary("ffmpeg.exe") ?? LocateExecutable("ffmpeg.exe");
        
        if (!string.IsNullOrEmpty(customWav2Wem) && File.Exists(customWav2Wem))
        {
            _wav2wemPath = customWav2Wem;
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
    /// Converte qualquer áudio (.wav, .mp3, .ogg, .flac) para .WEM (Wwise Vorbis NMS).
    /// </summary>
    public async Task<AudioConversionResult> ConvertAudioToWemAsync(string inputPath, string? outputPath = null, int quality = 4, CancellationToken ct = default)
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

        var sourceWav = inputPath;
        string? tempPcmWav = null;

        // Se o arquivo for MP3, OGG, FLAC ou WAV que necessita reamostragem para 48kHz
        if (ext is not ".wav" || CanUseFfmpeg)
        {
            if (CanUseFfmpeg)
            {
                var tempDir = Path.Combine(Path.GetTempPath(), "OrionStudioAudioStaging");
                Directory.CreateDirectory(tempDir);
                tempPcmWav = Path.Combine(tempDir, $"{Guid.NewGuid():N}_48k.wav");

                // Converte para WAV PCM 48kHz (o padrão ótimo do Wwise/NMS)
                var ffPsi = new ProcessStartInfo
                {
                    FileName = _ffmpegPath!,
                    Arguments = $"-y -i \"{inputPath}\" -ar 48000 -acodec pcm_s16le \"{tempPcmWav}\"",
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

        // Executa wav2wem
        var psi = new ProcessStartInfo
        {
            FileName = _wav2wemPath!,
            Arguments = $"\"{sourceWav}\" -o \"{outWem}\" -q {quality}",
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
