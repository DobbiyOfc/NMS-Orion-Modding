using System.Globalization;
using System.Text.Json;
using System.Text.RegularExpressions;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using OrionStudio.Core.Models;
using OrionStudio.Core.Services;

namespace OrionStudio.Core.ViewModels;

public sealed partial class ModManifestEditorViewModel : ObservableObject
{
    private static readonly JsonSerializerOptions PreviewJsonOpts = new() { WriteIndented = true };
    private readonly ProjectService _projects;
    private readonly Dictionary<string, JsonElement>? _extraFields;
    private readonly List<string> _unknownPermissions = [];

    public string ModDirectory { get; }
    public string ManifestPath => Path.Combine(ModDirectory, "orion_mod.json");

    public string[] ProfileOptions { get; } = ["luau", "hybrid", "patch", "asset"];
    public string[] ApiVersionOptions { get; } = ["1.0"];

    [ObservableProperty] private string _id = string.Empty;
    [ObservableProperty] private string _name = string.Empty;
    [ObservableProperty] private string _version = "1.0.0";
    [ObservableProperty] private string _author = "Developer";
    [ObservableProperty] private string _apiVersion = "1.0";
    [ObservableProperty] private string _entry = "main";
    [ObservableProperty] private string _profile = "luau";
    [ObservableProperty] private double _maxFrameBudgetMs = 0.5;
    [ObservableProperty] private int _maxMemoryMb = 32;

    [ObservableProperty] private bool _permUnsafeMemory;
    [ObservableProperty] private bool _permUnsafeHooks;
    [ObservableProperty] private bool _permNativeExtension;

    [ObservableProperty] private string _codegenText = string.Empty;
    [ObservableProperty] private string _nativeExtensionsText = string.Empty;

    [ObservableProperty] private string _jsonPreviewText = string.Empty;
    [ObservableProperty] private string _validationMessage = "Manifest valid.";
    [ObservableProperty] private bool _hasValidationError;

    public ModManifestEditorViewModel(ProjectService projects, string modDirectory, OrionProject? project = null)
    {
        _projects = projects;
        ModDirectory = modDirectory;

        var manifest = _projects.LoadModManifest(modDirectory, project);
        _extraFields = manifest.ExtraFields;

        _id = manifest.Id;
        _name = manifest.Name;
        _version = manifest.Version;
        _author = manifest.Author;
        _apiVersion = string.IsNullOrWhiteSpace(manifest.ApiVersion) ? "1.0" : manifest.ApiVersion;
        _entry = manifest.Entry;
        _profile = string.IsNullOrWhiteSpace(manifest.Profile) ? "luau" : manifest.Profile;
        _maxFrameBudgetMs = Math.Clamp(manifest.MaxFrameBudgetMs, 0.05, 10.0);
        _maxMemoryMb = Math.Clamp(manifest.MaxMemoryMb, 4, 512);

        foreach (var p in manifest.Permissions)
        {
            if (string.Equals(p, "unsafe.memory", StringComparison.OrdinalIgnoreCase)) _permUnsafeMemory = true;
            else if (string.Equals(p, "unsafe.hooks", StringComparison.OrdinalIgnoreCase)) _permUnsafeHooks = true;
            else if (string.Equals(p, "native.extension", StringComparison.OrdinalIgnoreCase)) _permNativeExtension = true;
            else if (!string.IsNullOrWhiteSpace(p)) _unknownPermissions.Add(p);
        }

        _codegenText = string.Join(", ", manifest.Codegen);
        _nativeExtensionsText = string.Join(", ", manifest.NativeExtensions);

        RefreshPreviewAndValidation();
    }

    partial void OnIdChanged(string value) => RefreshPreviewAndValidation();
    partial void OnNameChanged(string value) => RefreshPreviewAndValidation();
    partial void OnVersionChanged(string value) => RefreshPreviewAndValidation();
    partial void OnAuthorChanged(string value) => RefreshPreviewAndValidation();
    partial void OnApiVersionChanged(string value) => RefreshPreviewAndValidation();
    partial void OnEntryChanged(string value) => RefreshPreviewAndValidation();
    partial void OnProfileChanged(string value) => RefreshPreviewAndValidation();
    partial void OnMaxFrameBudgetMsChanged(double value) => RefreshPreviewAndValidation();
    partial void OnMaxMemoryMbChanged(int value) => RefreshPreviewAndValidation();
    partial void OnPermUnsafeMemoryChanged(bool value) => RefreshPreviewAndValidation();
    partial void OnPermUnsafeHooksChanged(bool value) => RefreshPreviewAndValidation();
    partial void OnPermNativeExtensionChanged(bool value) => RefreshPreviewAndValidation();
    partial void OnCodegenTextChanged(string value) => RefreshPreviewAndValidation();
    partial void OnNativeExtensionsTextChanged(string value) => RefreshPreviewAndValidation();

    [RelayCommand]
    private void ApplyMemoryPreset(string? mbText)
    {
        if (int.TryParse(mbText, NumberStyles.Integer, CultureInfo.InvariantCulture, out var mb))
            MaxMemoryMb = Math.Clamp(mb, 4, 512);
    }

    [RelayCommand]
    private void ApplyBudgetPreset(string? msText)
    {
        if (double.TryParse(msText, NumberStyles.Float, CultureInfo.InvariantCulture, out var ms))
            MaxFrameBudgetMs = Math.Clamp(Math.Round(ms, 2), 0.05, 10.0);
    }

    [RelayCommand]
    private void ApplyProfilePreset(string? preset)
    {
        switch (preset)
        {
            case "standard":
                MaxMemoryMb = 32;
                MaxFrameBudgetMs = 0.5;
                break;
            case "hud":
                MaxMemoryMb = 64;
                MaxFrameBudgetMs = 2.0;
                break;
            case "audio":
                MaxMemoryMb = 256;
                MaxFrameBudgetMs = 10.0;
                PermUnsafeMemory = true;
                break;
            case "max":
                MaxMemoryMb = 512;
                MaxFrameBudgetMs = 10.0;
                PermUnsafeMemory = true;
                break;
        }
    }

    [RelayCommand]
    private void SanitizeId()
    {
        var source = string.IsNullOrWhiteSpace(Id) ? Name : Id;
        var slug = Regex.Replace(source.ToLowerInvariant(), "[^a-z0-9_]", "_").Trim('_');
        Id = string.IsNullOrWhiteSpace(slug) ? "orion_mod" : slug;
    }

    public OrionModManifest BuildManifest()
    {
        var permissions = new List<string>();
        if (PermUnsafeMemory) permissions.Add("unsafe.memory");
        if (PermUnsafeHooks) permissions.Add("unsafe.hooks");
        if (PermNativeExtension) permissions.Add("native.extension");
        foreach (var extra in _unknownPermissions)
        {
            if (!permissions.Contains(extra, StringComparer.OrdinalIgnoreCase))
                permissions.Add(extra);
        }

        return new OrionModManifest
        {
            Id = Id.Trim(),
            Name = Name.Trim(),
            Version = Version.Trim(),
            Author = Author.Trim(),
            ApiVersion = ApiVersion.Trim(),
            Entry = Entry.Trim(),
            Profile = Profile.Trim(),
            MaxFrameBudgetMs = Math.Round(MaxFrameBudgetMs, 2),
            MaxMemoryMb = MaxMemoryMb,
            Permissions = permissions,
            Codegen = ParseList(CodegenText),
            NativeExtensions = ParseList(NativeExtensionsText),
            ExtraFields = _extraFields
        };
    }

    public string Save()
    {
        var manifest = BuildManifest();
        return _projects.SaveModManifest(ModDirectory, manifest);
    }

    private void RefreshPreviewAndValidation()
    {
        var manifest = BuildManifest();
        JsonPreviewText = JsonSerializer.Serialize(manifest, PreviewJsonOpts);

        var errors = ProjectService.ValidateModManifest(manifest);
        HasValidationError = errors.Count > 0;
        ValidationMessage = errors.Count > 0
            ? string.Join(" ", errors)
            : $"Valid orion_mod.json ({manifest.MaxMemoryMb} MB / {manifest.MaxFrameBudgetMs:0.##} ms)";
    }

    private static List<string> ParseList(string raw)
        => raw.Split([',', ';', '\r', '\n'], StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries)
              .Where(s => !string.IsNullOrWhiteSpace(s))
              .Distinct(StringComparer.Ordinal)
              .ToList();
}
