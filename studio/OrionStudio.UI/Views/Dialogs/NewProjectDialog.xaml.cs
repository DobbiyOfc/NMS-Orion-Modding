using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using OrionStudio.Core.Models;
using OrionStudio.Core.Plugins;
using OrionStudio.Core.Services;

namespace OrionStudio.UI.Views.Dialogs;

public partial class NewProjectDialog : Window
{
    private sealed class CategoryItem
    {
        public required string Title { get; init; }
        public required string Subtitle { get; init; }
        public required string ImageUri { get; init; }
        public required Brush AccentBrush { get; init; }
    }

    private sealed class TemplateCardItem
    {
        public required string Title { get; init; }
        public required string Description { get; init; }
        public required string Summary { get; init; }
        public required string BadgeText { get; init; }
        public required string ImageUri { get; init; }
        public required string BackendId { get; init; }
        public required ProjectTemplateKind TemplateKind { get; init; }
        public required Brush AccentBrush { get; init; }
        public required Brush SelectedFooterBrush { get; init; }
    }

    private const string PackBase = "pack://application:,,,/Assets/Templates/";

    private static readonly Brush OrionCyan = new SolidColorBrush(Color.FromRgb(56, 189, 248));
    private static readonly Brush OrionFooterBlue = new SolidColorBrush(Color.FromRgb(16, 62, 108));
    private static readonly Brush NmsGreen = new SolidColorBrush(Color.FromRgb(74, 222, 128));
    private static readonly Brush NmsFooterGreen = new SolidColorBrush(Color.FromRgb(16, 72, 44));
    private static readonly Brush CommunityViolet = new SolidColorBrush(Color.FromRgb(192, 132, 252));
    private static readonly Brush CommunityFooterViolet = new SolidColorBrush(Color.FromRgb(64, 30, 102));

    private readonly List<ComboBoxItem> _communityBackends = new();
    private bool _isInitializing = true;

    public string ProjectName => NameBox.Text.Trim();
    public string LocationPath => PathBox.Text.Trim();
    public string AuthorName => AuthorBox.Text.Trim();

    public string SelectedBackendPluginId
    {
        get
        {
            if (CommunityModeRadio.IsChecked == true && BackendBox.SelectedItem is ComboBoxItem cbi && cbi.Tag is string tag)
                return tag;
            if (TemplateListBox.SelectedItem is TemplateCardItem card)
                return card.BackendId;
            return NoDllModeRadio.IsChecked == true
                ? ProjectBackendResolver.NmsAsset
                : ProjectBackendResolver.HybridMod;
        }
    }

    public ProjectTemplateKind SelectedTemplate =>
        (TemplateListBox.SelectedItem as TemplateCardItem)?.TemplateKind ?? ProjectTemplateKind.Empty;

    public NewProjectDialog(string? preferredBackendId = null)
    {
        InitializeComponent();

        var myDocs = Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments);
        PathBox.Text = System.IO.Path.Combine(myDocs, "NMS Projects");
        NameBox.Text = ProjectService.GenerateNextModName(PathBox.Text, "Mod");

        OrionModeRadio.DataContext = new CategoryItem
        {
            Title = "ORION MOD",
            Subtitle = "LUAU + ASSETS (HYBRID)",
            ImageUri = PackBase + "cat_orion_mod.jpg",
            AccentBrush = OrionCyan
        };

        NoDllModeRadio.DataContext = new CategoryItem
        {
            Title = "STANDARD NMS",
            Subtitle = "NO DLL • PURE GAME FILES",
            ImageUri = PackBase + "cat_standard_nms.jpg",
            AccentBrush = NmsGreen
        };

        CommunityModeRadio.DataContext = new CategoryItem
        {
            Title = "COMMUNITY",
            Subtitle = "AMUMSS / NMS.PY / PLUGINS",
            ImageUri = PackBase + "cat_community.jpg",
            AccentBrush = CommunityViolet
        };

        DiscoverCommunityBackends();

        var isNoDllPreferred = !string.IsNullOrWhiteSpace(preferredBackendId) &&
            (string.Equals(preferredBackendId, ProjectBackendResolver.NmsPatch, StringComparison.OrdinalIgnoreCase) ||
             string.Equals(preferredBackendId, ProjectBackendResolver.NmsAsset, StringComparison.OrdinalIgnoreCase));

        var isCommunityPreferred = !string.IsNullOrWhiteSpace(preferredBackendId) &&
            _communityBackends.Any(b => string.Equals(b.Tag?.ToString(), preferredBackendId, StringComparison.OrdinalIgnoreCase));

        if (isCommunityPreferred)
        {
            CommunityModeRadio.IsChecked = true;
            SelectCommunityBackend(preferredBackendId!);
        }
        else if (isNoDllPreferred)
        {
            NoDllModeRadio.IsChecked = true;
        }
        else
        {
            OrionModeRadio.IsChecked = true;
        }

        _isInitializing = false;
        PopulateTemplatesForCategory(preferredBackendId);
    }

    private void DiscoverCommunityBackends()
    {
        _communityBackends.Clear();
        var installer = new CommunityPluginInstallerService();
        if (installer.IsPluginInstalled(ProjectBackendResolver.AmumssLua))
            _communityBackends.Add(new ComboBoxItem { Content = "AMUMSS (Lua ModScript)", Tag = ProjectBackendResolver.AmumssLua });
        if (installer.IsPluginInstalled(ProjectBackendResolver.NmsPy))
            _communityBackends.Add(new ComboBoxItem { Content = "NMS.py (Python Modding)", Tag = ProjectBackendResolver.NmsPy });

        foreach (var dyn in new DynamicCommunityPluginService(installer.PluginsRoot).DiscoverPlugins().Where(d => d.SwitchesModBackend))
            _communityBackends.Add(new ComboBoxItem { Content = $"{dyn.Name} ({dyn.PrimaryExtension})", Tag = dyn.Id });

        CommunityModeRadio.Visibility = _communityBackends.Count > 0 ? Visibility.Visible : Visibility.Collapsed;
    }

    private void SelectCommunityBackend(string backendId)
    {
        BackendBox.Items.Clear();
        foreach (var item in _communityBackends)
            BackendBox.Items.Add(item);

        for (int i = 0; i < BackendBox.Items.Count; i++)
        {
            if (BackendBox.Items[i] is ComboBoxItem cbi &&
                string.Equals(cbi.Tag?.ToString(), backendId, StringComparison.OrdinalIgnoreCase))
            {
                BackendBox.SelectedIndex = i;
                return;
            }
        }
        if (BackendBox.Items.Count > 0)
            BackendBox.SelectedIndex = 0;
    }

    private void OnCategoryChanged(object sender, RoutedEventArgs e)
    {
        if (_isInitializing || TemplateListBox is null) return;
        PopulateTemplatesForCategory(null);
    }

    private void OnBackendSelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (_isInitializing || TemplateListBox is null || CommunityModeRadio.IsChecked != true) return;
        PopulateCommunityTemplates();
    }

    private void PopulateTemplatesForCategory(string? preferredBackendId)
    {
        var cards = new List<TemplateCardItem>();

        if (NoDllModeRadio.IsChecked == true)
        {
            BackendPanel.Visibility = Visibility.Collapsed;
            TemplateGridHeader.Text = "STANDARD NMS TEMPLATES (NO DLL)";

            cards.Add(new TemplateCardItem
            {
                Title = "Asset Replacement",
                Description = "Pure No Man's Sky 5.50+ loose-file mod for replacing textures (.DDS), models (.MBIN), audio (.WEM), and localization tables.",
                Summary = "Creates a pure NMS loose-file mod (MBIN, DDS, WEM, EXML). No DLLs required.",
                BadgeText = "NO DLL",
                ImageUri = PackBase + "tpl_asset_replace.jpg",
                BackendId = ProjectBackendResolver.NmsAsset,
                TemplateKind = ProjectTemplateKind.ZeroRuntimeAsset,
                AccentBrush = NmsGreen,
                SelectedFooterBrush = NmsFooterGreen
            });
            cards.Add(new TemplateCardItem
            {
                Title = "Data Patch (.EXML)",
                Description = "Pure .EXML data-patch mod targeting GLOBALS/ and gameplay tables to tweak values without any runtime DLL.",
                Summary = "Creates a pure .EXML data-patch mod in GLOBALS/. No DLLs required.",
                BadgeText = "EXML PATCH",
                ImageUri = PackBase + "tpl_exml_patch.jpg",
                BackendId = ProjectBackendResolver.NmsPatch,
                TemplateKind = ProjectTemplateKind.ZeroRuntimePatch,
                AccentBrush = NmsGreen,
                SelectedFooterBrush = NmsFooterGreen
            });
            cards.Add(new TemplateCardItem
            {
                Title = "Empty Asset Folder",
                Description = "A clean No-DLL mod workspace with standard NMS asset directories ready for your own loose files.",
                Summary = "Creates an empty No-DLL asset folder structure.",
                BadgeText = "EMPTY",
                ImageUri = PackBase + "tpl_empty.jpg",
                BackendId = ProjectBackendResolver.NmsAsset,
                TemplateKind = ProjectTemplateKind.Empty,
                AccentBrush = NmsGreen,
                SelectedFooterBrush = NmsFooterGreen
            });
            cards.Add(new TemplateCardItem
            {
                Title = "Empty Patch Folder",
                Description = "A clean No-DLL GLOBALS/ patch workspace ready for manual .EXML edits.",
                Summary = "Creates an empty No-DLL GLOBALS/ patch folder.",
                BadgeText = "EMPTY",
                ImageUri = PackBase + "tpl_empty.jpg",
                BackendId = ProjectBackendResolver.NmsPatch,
                TemplateKind = ProjectTemplateKind.Empty,
                AccentBrush = NmsGreen,
                SelectedFooterBrush = NmsFooterGreen
            });

            SetTemplateCards(cards, preferredBackendId);
            return;
        }

        if (CommunityModeRadio.IsChecked == true && _communityBackends.Count > 0)
        {
            BackendLabel.Text = "Community Engine";
            if (BackendBox.Items.Count != _communityBackends.Count)
            {
                BackendBox.Items.Clear();
                foreach (var item in _communityBackends)
                    BackendBox.Items.Add(item);
                if (BackendBox.Items.Count > 0)
                    BackendBox.SelectedIndex = 0;
            }
            BackendPanel.Visibility = BackendBox.Items.Count > 1 ? Visibility.Visible : Visibility.Collapsed;
            TemplateGridHeader.Text = "COMMUNITY ENGINE TEMPLATES";
            PopulateCommunityTemplates();
            return;
        }

        // Default: Orion Mod (Hybrid)
        BackendPanel.Visibility = Visibility.Collapsed;
        TemplateGridHeader.Text = "ORION HYBRID TEMPLATES";

        cards.Add(new TemplateCardItem
        {
            Title = "Empty Mod",
            Description = "A clean Orion hybrid mod with a starter Luau script and standard NMS asset folders (GLOBALS, MODELS, TEXTURES, AUDIO).",
            Summary = "Creates a Hybrid Orion mod (Luau scripts + GLOBALS/MODELS/TEXTURES/AUDIO folders).",
            BadgeText = "HYBRID",
            ImageUri = PackBase + "tpl_empty.jpg",
            BackendId = ProjectBackendResolver.HybridMod,
            TemplateKind = ProjectTemplateKind.Empty,
            AccentBrush = OrionCyan,
            SelectedFooterBrush = OrionFooterBlue
        });
        cards.Add(new TemplateCardItem
        {
            Title = "Custom Music Overhaul",
            Description = "Full dynamic soundtrack overhaul with 18 context-aware audio folders (planet biomes, space, combat, freighter, anomaly).",
            Summary = "Creates a full Custom Music Overhaul mod with 18 dynamic context folders (ready for .ogg/.mp3/.wav/.flac tracks).",
            BadgeText = "AUDIO",
            ImageUri = PackBase + "tpl_music.jpg",
            BackendId = ProjectBackendResolver.HybridMod,
            TemplateKind = ProjectTemplateKind.CustomMusicOverhaul,
            AccentBrush = OrionCyan,
            SelectedFooterBrush = OrionFooterBlue
        });
        cards.Add(new TemplateCardItem
        {
            Title = "Custom HUD Overlay",
            Description = "Interactive NGUI / HudService overlay with live telemetry bindings and customizable hotkey toggle.",
            Summary = "Creates a Hybrid Orion mod with HudService UI overlay and hotkey bindings.",
            BadgeText = "HUD UI",
            ImageUri = PackBase + "tpl_hud.jpg",
            BackendId = ProjectBackendResolver.HybridMod,
            TemplateKind = ProjectTemplateKind.NguiHud,
            AccentBrush = OrionCyan,
            SelectedFooterBrush = OrionFooterBlue
        });
        cards.Add(new TemplateCardItem
        {
            Title = "Vulkan Post-Process Shader",
            Description = "Custom SPIR-V Vulkan post-processing shader pipeline with live uniform controls and hot-reload support.",
            Summary = "Creates a Hybrid Orion mod with SPIR-V post-process shader templates.",
            BadgeText = "SHADER",
            ImageUri = PackBase + "tpl_shader.jpg",
            BackendId = ProjectBackendResolver.HybridMod,
            TemplateKind = ProjectTemplateKind.VulkanShader,
            AccentBrush = OrionCyan,
            SelectedFooterBrush = OrionFooterBlue
        });
        cards.Add(new TemplateCardItem
        {
            Title = "Data / MBIN Deltas",
            Description = "Non-destructive .mbin_delta.json patches applied at runtime without duplicating full game MBIN files.",
            Summary = "Creates a Hybrid Orion mod configured for lightweight .mbin_delta.json runtime patches.",
            BadgeText = "DELTA",
            ImageUri = PackBase + "tpl_delta.jpg",
            BackendId = ProjectBackendResolver.HybridMod,
            TemplateKind = ProjectTemplateKind.DataDelta,
            AccentBrush = OrionCyan,
            SelectedFooterBrush = OrionFooterBlue
        });

        SetTemplateCards(cards, preferredBackendId);
    }

    private void PopulateCommunityTemplates()
    {
        var backendId = (BackendBox.SelectedItem as ComboBoxItem)?.Tag?.ToString() ?? ProjectBackendResolver.AmumssLua;
        var cards = new List<TemplateCardItem>();

        if (string.Equals(backendId, ProjectBackendResolver.NmsPy, StringComparison.OrdinalIgnoreCase))
        {
            cards.Add(new TemplateCardItem
            {
                Title = "Example Mod (NMS.py)",
                Description = "Starter pyMHF + NMS.py mod with unit tests and structured hook setup.",
                Summary = "Creates an NMS.py Python mod project with pyMHF hooks and tests.",
                BadgeText = "PYTHON",
                ImageUri = PackBase + "tpl_community_script.jpg",
                BackendId = backendId,
                TemplateKind = ProjectTemplateKind.Example,
                AccentBrush = CommunityViolet,
                SelectedFooterBrush = CommunityFooterViolet
            });
            cards.Add(new TemplateCardItem
            {
                Title = "GUI Menu + Slider",
                Description = "Interactive in-game debug/config menu using @gui_button and @gui_variable decorators.",
                Summary = "Creates an NMS.py mod with an interactive GUI menu and sliders.",
                BadgeText = "GUI",
                ImageUri = PackBase + "tpl_hud.jpg",
                BackendId = backendId,
                TemplateKind = ProjectTemplateKind.GuiMenuMod,
                AccentBrush = CommunityViolet,
                SelectedFooterBrush = CommunityFooterViolet
            });
            cards.Add(new TemplateCardItem
            {
                Title = "Runtime Hook",
                Description = "Frame-loop and keybind hook template using @main_loop for live gameplay scripting.",
                Summary = "Creates an NMS.py runtime hook mod with keybind support.",
                BadgeText = "HOOK",
                ImageUri = PackBase + "tpl_delta.jpg",
                BackendId = backendId,
                TemplateKind = ProjectTemplateKind.RuntimeHookMod,
                AccentBrush = CommunityViolet,
                SelectedFooterBrush = CommunityFooterViolet
            });
            cards.Add(new TemplateCardItem
            {
                Title = "Empty Project",
                Description = "Minimal NMS.py project skeleton.",
                Summary = "Creates an empty NMS.py project.",
                BadgeText = "EMPTY",
                ImageUri = PackBase + "tpl_empty.jpg",
                BackendId = backendId,
                TemplateKind = ProjectTemplateKind.Empty,
                AccentBrush = CommunityViolet,
                SelectedFooterBrush = CommunityFooterViolet
            });
        }
        else if (string.Equals(backendId, ProjectBackendResolver.AmumssLua, StringComparison.OrdinalIgnoreCase))
        {
            cards.Add(new TemplateCardItem
            {
                Title = "Example Mod (AMUMSS)",
                Description = "Standard AMUMSS Lua ModScript table for modifying MBIN/EXML game data.",
                Summary = "Creates an AMUMSS Lua ModScript project.",
                BadgeText = "AMUMSS",
                ImageUri = PackBase + "tpl_community_script.jpg",
                BackendId = backendId,
                TemplateKind = ProjectTemplateKind.Example,
                AccentBrush = CommunityViolet,
                SelectedFooterBrush = CommunityFooterViolet
            });
            cards.Add(new TemplateCardItem
            {
                Title = "Globals Tweaker",
                Description = "Pre-configured AMUMSS script targeting Player & Ship Globals.",
                Summary = "Creates an AMUMSS Globals Tweaker Lua script.",
                BadgeText = "GLOBALS",
                ImageUri = PackBase + "tpl_exml_patch.jpg",
                BackendId = backendId,
                TemplateKind = ProjectTemplateKind.GlobalsTweaker,
                AccentBrush = CommunityViolet,
                SelectedFooterBrush = CommunityFooterViolet
            });
            cards.Add(new TemplateCardItem
            {
                Title = "Table Editor",
                Description = "AMUMSS PRECEDING_KEY_WORDS table editing template for structured MBIN entries.",
                Summary = "Creates an AMUMSS Table Editor Lua script.",
                BadgeText = "TABLE",
                ImageUri = PackBase + "tpl_delta.jpg",
                BackendId = backendId,
                TemplateKind = ProjectTemplateKind.TableEditor,
                AccentBrush = CommunityViolet,
                SelectedFooterBrush = CommunityFooterViolet
            });
            cards.Add(new TemplateCardItem
            {
                Title = "Asset Replacement",
                Description = "AMUMSS ADD_FILES script for bundling custom textures, models, and audio.",
                Summary = "Creates an AMUMSS ADD_FILES asset replacement script.",
                BadgeText = "ASSETS",
                ImageUri = PackBase + "tpl_asset_replace.jpg",
                BackendId = backendId,
                TemplateKind = ProjectTemplateKind.AssetReplacement,
                AccentBrush = CommunityViolet,
                SelectedFooterBrush = CommunityFooterViolet
            });
            cards.Add(new TemplateCardItem
            {
                Title = "Empty Project",
                Description = "Minimal AMUMSS Lua script skeleton.",
                Summary = "Creates an empty AMUMSS Lua project.",
                BadgeText = "EMPTY",
                ImageUri = PackBase + "tpl_empty.jpg",
                BackendId = backendId,
                TemplateKind = ProjectTemplateKind.Empty,
                AccentBrush = CommunityViolet,
                SelectedFooterBrush = CommunityFooterViolet
            });
        }
        else
        {
            cards.Add(new TemplateCardItem
            {
                Title = "Empty Project",
                Description = "Minimal project skeleton for the selected community plugin.",
                Summary = "Creates an empty project for the selected community engine.",
                BadgeText = "PLUGIN",
                ImageUri = PackBase + "tpl_empty.jpg",
                BackendId = backendId,
                TemplateKind = ProjectTemplateKind.Empty,
                AccentBrush = CommunityViolet,
                SelectedFooterBrush = CommunityFooterViolet
            });
        }

        SetTemplateCards(cards, null);
    }

    private void SetTemplateCards(List<TemplateCardItem> cards, string? preferredBackendId)
    {
        TemplateListBox.ItemsSource = cards;
        TemplateCountText.Text = $"{cards.Count} templates";

        var selectedIdx = 0;
        if (!string.IsNullOrWhiteSpace(preferredBackendId))
        {
            var match = cards.FindIndex(c => string.Equals(c.BackendId, preferredBackendId, StringComparison.OrdinalIgnoreCase));
            if (match >= 0) selectedIdx = match;
        }
        if (cards.Count > 0)
            TemplateListBox.SelectedIndex = selectedIdx;
    }

    private void OnTemplateSelectionChanged(object sender, SelectionChangedEventArgs e)
    {
        if (TemplateListBox.SelectedItem is not TemplateCardItem card) return;

        PreviewTitleText.Text = card.Title;
        PreviewDescText.Text = card.Description;
        SummaryText.Text = card.Summary;
        SummaryText.Foreground = card.AccentBrush;

        try
        {
            PreviewBannerImage.Source = new BitmapImage(new Uri(card.ImageUri, UriKind.Absolute));
        }
        catch
        {
            PreviewBannerImage.Source = null;
        }
    }

    private void OnTemplateDoubleClick(object sender, MouseButtonEventArgs e)
    {
        if (TemplateListBox.SelectedItem is TemplateCardItem)
            DialogResult = true;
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

    private void OnCancel(object sender, RoutedEventArgs e) => DialogResult = false;
    private void OnCreate(object sender, RoutedEventArgs e) => DialogResult = true;
}
