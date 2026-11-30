using System.Collections.ObjectModel;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using OrionStudio.Core.Models;
using OrionStudio.Core.Services;

namespace OrionStudio.Core.ViewModels;

public sealed partial class WorkspaceViewModel
{
    private async Task LoadBackendApiCatalogAsync(OrionStudio.Core.Plugins.IModBackendPlugin backend)
    {
        var items = await backend.ExtractApiCatalogAsync();
        if (items.Count > 0)
        {
            _allApiItems = items;
            ApplyApiFilter();
            AppendLog(LogSeverity.Success, $"Loaded {items.Count} {backend.DisplayName} API symbols.");
        }
    }

    private void ApplyApiFilter()
    {
        var q = ApiSearchQuery.Trim();
        ApiCatalog.Clear();
        foreach (var item in _allApiItems)
        {
            if (string.IsNullOrEmpty(q) ||
                item.Namespace.Contains(q, StringComparison.OrdinalIgnoreCase) ||
                item.Signature.Contains(q, StringComparison.OrdinalIgnoreCase))
            {
                ApiCatalog.Add(item);
            }
        }
        ApiSummary = $"{ApiCatalog.Count} / {_allApiItems.Count} API symbols";
    }

    [RelayCommand]
    private void InsertApiSnippet(ApiNamespaceItem? item)
    {
        if (item is not null) InsertSnippetIntoLuau("\n" + item.Snippet);
    }

    private void InsertSnippetIntoLuau(string snippet)
    {
        var luau = OpenDocuments.OfType<LuauDocumentViewModel>().FirstOrDefault();
        if (luau is not null)
        {
            luau.CodeText += snippet + "\n";
            ActiveDocument = luau;
        }
    }

}
