using System.Windows;
using System.Windows.Controls;
using OrionStudio.Core.Models;
using OrionStudio.Core.Plugins;
using OrionStudio.Core.Services;

namespace OrionStudio.UI.Views.Dialogs;

public partial class NewProjectDialog : Window
{
    public string ProjectName => NameBox.Text.Trim();
    public string LocationPath => PathBox.Text.Trim();
    public string AuthorName => AuthorBox.Text.Trim();
    public string SelectedBackendPluginId =>
        (BackendBox.SelectedItem as ComboBoxItem)?.Tag?.ToString() ?? ProjectBackendResolver.OrionLuau;
    public ProjectTemplateKind SelectedTemplate =>
        Enum.TryParse<ProjectTemplateKind>((TemplateBox.SelectedItem as ComboBoxItem)?.Tag?.ToString(), out var k)
            ? k
            : ProjectTemplateKind.Empty;

    public NewProjectDialog(string? preferredBackendId = null)
    {
        InitializeComponent();
        var myDocs = Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments);
        PathBox.Text = System.IO.Path.Combine(myDocs, "NMS Projects");
        NameBox.Text = ProjectService.GenerateNextModName(PathBox.Text, "Mod");

        var isScriptPreferred = !string.IsNullOrWhiteSpace(preferredBackendId) &&
            !string.Equals(preferredBackendId, ProjectBackendResolver.NmsPatch, StringComparison.OrdinalIgnoreCase) &&
            !string.Equals(preferredBackendId, ProjectBackendResolver.NmsAsset, StringComparison.OrdinalIgnoreCase);

        if (isScriptPreferred)
            ScriptRuntimeModeRadio.IsChecked = true;
        else
            StandardNmsModeRadio.IsChecked = true;

        PopulateAvailableBackends(preferredBackendId);
    }

    private void OnModModeChanged(object sender, RoutedEventArgs e)
    {
        if (BackendBox is null) return;
        PopulateAvailableBackends(null);
    }

    private void OnBrowseLocationClick(object sender, RoutedEventArgs e)
    {
        var dlg = new Microsoft.Win32.OpenFolderDialog
        {
            Title = "Select Folder for New Mod Project"
        };
        if (dlg.ShowDialog() == true)
            PathBox.Text = dlg.FolderName;
    }

    private void PopulateAvailableBackends(string? preferredBackendId)
    {
        BackendBox.Items.Clear();
        if (StandardNmsModeRadio?.IsChecked == true)
        {
            BackendBox.Items.Add(new ComboBoxItem { Content = "Standard NMS Mod (Assets + EXML/MBIN — No DLL)", Tag = ProjectBackendResolver.NmsAsset });
            BackendBox.Items.Add(new ComboBoxItem { Content = "Data Patch Only (.EXML in GLOBALS/ — No DLL)", Tag = ProjectBackendResolver.NmsPatch });
        }
        else
        {
            BackendBox.Items.Add(new ComboBoxItem { Content = "Script & Runtime (Orion Luau) — Requires DLL", Tag = ProjectBackendResolver.OrionLuau });
            BackendBox.Items.Add(new ComboBoxItem { Content = "Hybrid Mod (Assets/EXML + Luau) — Requires DLL", Tag = ProjectBackendResolver.HybridMod });

            var installer = new CommunityPluginInstallerService();
            if (installer.IsPluginInstalled(ProjectBackendResolver.AmumssLua))
                BackendBox.Items.Add(new ComboBoxItem { Content = "AMUMSS (Lua ModScript)", Tag = ProjectBackendResolver.AmumssLua });
            if (installer.IsPluginInstalled(ProjectBackendResolver.NmsPy))
                BackendBox.Items.Add(new ComboBoxItem { Content = "NMS.py (Python Modding)", Tag = ProjectBackendResolver.NmsPy });

            foreach (var dyn in new DynamicCommunityPluginService(installer.PluginsRoot).DiscoverPlugins().Where(d => d.SwitchesModBackend))
                BackendBox.Items.Add(new ComboBoxItem { Content = $"{dyn.Name} ({dyn.PrimaryExtension})", Tag = dyn.Id });
        }

        var selectedIdx = 0;
        if (!string.IsNullOrWhiteSpace(preferredBackendId))
        {
            for (int i = 0; i < BackendBox.Items.Count; i++)
            {
                if (BackendBox.Items[i] is ComboBoxItem item &&
                    string.Equals(item.Tag?.ToString(), preferredBackendId, StringComparison.OrdinalIgnoreCase))
                {
                    selectedIdx = i;
                    break;
                }
            }
        }
        BackendBox.SelectedIndex = selectedIdx;
        PopulateStarterTemplates();
    }

    private void OnBackendSelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (TemplateBox is null) return;
        PopulateStarterTemplates();
    }

    private void PopulateStarterTemplates()
    {
        TemplateBox.Items.Clear();
        if (string.Equals(SelectedBackendPluginId, ProjectBackendResolver.NmsPatch, StringComparison.OrdinalIgnoreCase))
        {
            TemplateBox.Items.Add(new ComboBoxItem { Content = "Data Patch (.EXML in GLOBALS/) — Zero-Runtime", Tag = "ZeroRuntimePatch" });
            TemplateBox.Items.Add(new ComboBoxItem { Content = "Empty Patch Folder", Tag = "Empty" });
            TemplateBox.IsEnabled = true;
            TemplateBox.SelectedIndex = 0;
        }
        else if (string.Equals(SelectedBackendPluginId, ProjectBackendResolver.NmsAsset, StringComparison.OrdinalIgnoreCase))
        {
            TemplateBox.Items.Add(new ComboBoxItem { Content = "Asset / Replacement (MBIN/DDS/WEM/LocTable) — Zero-Runtime", Tag = "ZeroRuntimeAsset" });
            TemplateBox.Items.Add(new ComboBoxItem { Content = "Empty Asset Folder", Tag = "Empty" });
            TemplateBox.IsEnabled = true;
            TemplateBox.SelectedIndex = 0;
        }
        else if (string.Equals(SelectedBackendPluginId, ProjectBackendResolver.OrionLuau, StringComparison.OrdinalIgnoreCase) ||
                 string.Equals(SelectedBackendPluginId, ProjectBackendResolver.HybridMod, StringComparison.OrdinalIgnoreCase))
        {
            TemplateBox.Items.Add(new ComboBoxItem { Content = "3D Companion / Actor (orion.actors + JOINT N+1)", Tag = "Actor3D" });
            TemplateBox.Items.Add(new ComboBoxItem { Content = "Code-First HUD (orion.ui + Preview HUD)", Tag = "NguiHud" });
            TemplateBox.Items.Add(new ComboBoxItem { Content = "Dynamic Soundtrack (orion.audio + Wwise Mute)", Tag = "DynamicAudio" });
            TemplateBox.Items.Add(new ComboBoxItem { Content = "Vulkan Post-Process Shader (SPIR-V)", Tag = "VulkanShader" });
            TemplateBox.Items.Add(new ComboBoxItem { Content = "Data / MBIN Deltas (.mbin_delta.json)", Tag = "DataDelta" });
            TemplateBox.Items.Add(new ComboBoxItem { Content = "Empty Project", Tag = "Empty" });
            TemplateBox.IsEnabled = true;
            TemplateBox.SelectedIndex = 0;
        }
        else if (string.Equals(SelectedBackendPluginId, ProjectBackendResolver.NmsPy, StringComparison.OrdinalIgnoreCase))
        {
            TemplateBox.Items.Add(new ComboBoxItem { Content = "Example Mod (pyMHF + NMS.py + Unit Tests)", Tag = "Example" });
            TemplateBox.Items.Add(new ComboBoxItem { Content = "GUI Menu + Slider (@gui_button + @gui_variable)", Tag = "GuiMenuMod" });
            TemplateBox.Items.Add(new ComboBoxItem { Content = "Runtime Hook (@main_loop + Keybind)", Tag = "RuntimeHookMod" });
            TemplateBox.Items.Add(new ComboBoxItem { Content = "Empty Project", Tag = "Empty" });
            TemplateBox.IsEnabled = true;
            TemplateBox.SelectedIndex = 0;
        }
        else if (string.Equals(SelectedBackendPluginId, ProjectBackendResolver.AmumssLua, StringComparison.OrdinalIgnoreCase))
        {
            TemplateBox.Items.Add(new ComboBoxItem { Content = "Example Mod (AMUMSS MBIN/EXML Table)", Tag = "Example" });
            TemplateBox.Items.Add(new ComboBoxItem { Content = "Globals Tweaker (Player & Ship Globals)", Tag = "GlobalsTweaker" });
            TemplateBox.Items.Add(new ComboBoxItem { Content = "Table Editor (PRECEDING_KEY_WORDS)", Tag = "TableEditor" });
            TemplateBox.Items.Add(new ComboBoxItem { Content = "Asset Replacement (ADD_FILES)", Tag = "AssetReplacement" });
            TemplateBox.Items.Add(new ComboBoxItem { Content = "Empty Project", Tag = "Empty" });
            TemplateBox.IsEnabled = true;
            TemplateBox.SelectedIndex = 0;
        }
        else
        {
            TemplateBox.Items.Add(new ComboBoxItem { Content = "Empty Project", Tag = "Empty" });
            TemplateBox.IsEnabled = true;
            TemplateBox.SelectedIndex = 0;
        }
    }

    private void OnCancel(object sender, RoutedEventArgs e) => DialogResult = false;
    private void OnCreate(object sender, RoutedEventArgs e) => DialogResult = true;
}
