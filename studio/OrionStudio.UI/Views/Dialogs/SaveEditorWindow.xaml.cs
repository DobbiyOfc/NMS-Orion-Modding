using System.IO;
using System.Text.Json;
using System.Windows;
using System.Windows.Controls;
using OrionStudio.Core.Services;
using OrionStudio.UI.Services;

namespace OrionStudio.UI.Views.Dialogs;

public partial class SaveEditorWindow : Window
{
    private readonly SaveEditorService _service = new();
    private readonly string _nmsGameDir;
    private readonly string? _orionRepoRoot;
    private List<SaveSlotEntry> _allEntries = [];
    private SaveSlotEntry? _selected;

    public SaveEditorWindow(string nmsGameDir, string? orionRepoRoot)
    {
        InitializeComponent();
        _nmsGameDir = nmsGameDir;
        _orionRepoRoot = orionRepoRoot;
        RefreshList();
    }

    private void RefreshList()
    {
        var list = new List<SaveSlotEntry>();
        list.AddRange(_service.DiscoverNmsSaves());
        list.AddRange(_service.DiscoverOrionModSaves(_nmsGameDir, _orionRepoRoot));
        _allEntries = list;
        ApplyFilter();
        StatusText.Text = $"Loaded {list.Count(x => x.Kind == "NMS_SAVE")} NMS save(s) and {list.Count(x => x.Kind == "ORION_MOD_SAVE")} Orion mod save(s).";
    }

    private void ApplyFilter()
    {
        if (SavesListBox is null) return;
        IEnumerable<SaveSlotEntry> filtered = _allEntries;
        if (FilterNmsRadio?.IsChecked == true)
            filtered = filtered.Where(x => x.Kind == "NMS_SAVE");
        else if (FilterOrionRadio?.IsChecked == true)
            filtered = filtered.Where(x => x.Kind == "ORION_MOD_SAVE");
        SavesListBox.ItemsSource = filtered.ToList();
    }

    private void OnFilterChanged(object sender, RoutedEventArgs e) => ApplyFilter();
    private void OnRefreshClick(object sender, RoutedEventArgs e) => RefreshList();

    private void OnSaveSelected(object sender, SelectionChangedEventArgs e)
    {
        if (SavesListBox.SelectedItem is not SaveSlotEntry entry) return;
        _selected = entry;
        SelectedFileHeader.Text = entry.FilePath;
        try
        {
            var json = _service.LoadSaveAsPrettyJson(entry);
            JsonEditorBox.Text = json;

            var stats = entry.Kind == "NMS_SAVE" ? _service.TryReadQuickStats(json) : null;
            if (stats is not null)
            {
                NmsQuickPanel.Visibility = Visibility.Visible;
                UnitsBox.Text = stats.Units.ToString();
                NanitesBox.Text = stats.Nanites.ToString();
                QuicksilverBox.Text = stats.Quicksilver.ToString();
                HealthBox.Text = stats.Health.ToString();
                ShieldBox.Text = stats.Shield.ToString();
            }
            else
            {
                NmsQuickPanel.Visibility = Visibility.Collapsed;
            }
            StatusText.Text = $"Opened {entry.DisplayName} ({entry.FormattedSize}).";
        }
        catch (Exception ex)
        {
            NmsQuickPanel.Visibility = Visibility.Collapsed;
            JsonEditorBox.Text = $"// Failed to load save: {ex.Message}";
            StatusText.Text = $"Error loading save: {ex.Message}";
        }
    }

    private void OnApplyQuickStatsClick(object sender, RoutedEventArgs e)
    {
        if (_selected is null || _selected.Kind != "NMS_SAVE") return;
        if (!long.TryParse(UnitsBox.Text, out var units) ||
            !long.TryParse(NanitesBox.Text, out var nanites) ||
            !long.TryParse(QuicksilverBox.Text, out var qs) ||
            !int.TryParse(HealthBox.Text, out var health) ||
            !int.TryParse(ShieldBox.Text, out var shield))
        {
            StatusText.Text = "Invalid numeric value in quick stats.";
            return;
        }

        try
        {
            var updated = _service.ApplyQuickStats(
                JsonEditorBox.Text,
                new NmsSaveQuickStats(units, nanites, qs, health, shield, "NMS Save"));
            JsonEditorBox.Text = updated;
            StatusText.Text = "Applied quick stats to JSON buffer. Click 'Save (Auto-Backup)' to write to disk.";
        }
        catch (Exception ex)
        {
            StatusText.Text = $"Failed to apply quick stats: {ex.Message}";
        }
    }

    private void OnFormatJsonClick(object sender, RoutedEventArgs e)
    {
        try
        {
            using var doc = JsonDocument.Parse(JsonEditorBox.Text);
            JsonEditorBox.Text = JsonSerializer.Serialize(doc.RootElement, new JsonSerializerOptions { WriteIndented = true });
            StatusText.Text = "Formatted JSON.";
        }
        catch (Exception ex)
        {
            StatusText.Text = $"Invalid JSON: {ex.Message}";
        }
    }

    private void OnCopyJsonClick(object sender, RoutedEventArgs e)
    {
        StatusText.Text = SafeClipboard.TrySetText(JsonEditorBox.Text)
            ? "Copied JSON to clipboard."
            : "Clipboard busy — please try again.";
    }

    private void OnSaveClick(object sender, RoutedEventArgs e)
    {
        if (_selected is null) return;
        var (ok, msg) = _service.SaveWithBackup(_selected, JsonEditorBox.Text);
        StatusText.Text = ok ? $"✓ {msg}" : $"✗ {msg}";
        if (ok) RefreshList();
    }

    private void OnNewModSaveClick(object sender, RoutedEventArgs e)
    {
        var baseDir = !string.IsNullOrWhiteSpace(_orionRepoRoot)
            ? Path.Combine(_orionRepoRoot, "runtime", "mods_data")
            : Path.Combine(_nmsGameDir, "Binaries", "OrionData");

        var created = _service.CreateNewOrionModSave(
            baseDir,
            "my_orion_mod",
            "profile",
            """
            {
              "version": 1,
              "enabled": true,
              "credits": 1000,
              "notes": "Editable via Orion Save Editor or orion.storage.load('profile')"
            }
            """);
        RefreshList();
        StatusText.Text = $"✓ Created new Orion mod save: {created}";
    }

    private void OnCloseClick(object sender, RoutedEventArgs e) => Close();
}
