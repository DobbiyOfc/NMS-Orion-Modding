using System.Collections.ObjectModel;
using System.IO;
using System.Windows;
using System.Windows.Controls;
using System.Xml.Linq;

namespace OrionStudio.UI.Views.Dialogs;

public sealed class ExmlPropertyRow
{
    public required string HierarchyPath { get; init; }
    public required string Name { get; init; }
    public required XElement Element { get; init; }
    private string _value = string.Empty;
    public string Value
    {
        get => _value;
        set
        {
            _value = value;
            Element.SetAttributeValue("value", value);
        }
    }
}

public partial class ExmlPropertyEditorWindow : Window
{
    private readonly string _filePath;
    private readonly XDocument _doc;
    private readonly List<ExmlPropertyRow> _allRows = [];
    private readonly ObservableCollection<ExmlPropertyRow> _visibleRows = [];

    public ExmlPropertyEditorWindow(string filePath)
    {
        InitializeComponent();
        _filePath = filePath;
        FileHeaderText.Text = $"{Path.GetFileName(filePath)} (Visual Property Editor)";
        _doc = XDocument.Load(filePath, LoadOptions.PreserveWhitespace);

        if (_doc.Root is not null)
            CollectRows(_doc.Root, "");

        PropsGrid.ItemsSource = _visibleRows;
        ApplyFilter("");
    }

    private void CollectRows(XElement parent, string prefix)
    {
        foreach (var child in parent.Elements("Property"))
        {
            var name = child.Attribute("name")?.Value ?? "";
            var valAttr = child.Attribute("value");
            var path = string.IsNullOrEmpty(prefix) ? name : $"{prefix}.{name}";
            if (valAttr is not null && !child.Elements("Property").Any())
            {
                _allRows.Add(new ExmlPropertyRow
                {
                    HierarchyPath = prefix,
                    Name = name,
                    Element = child,
                    Value = valAttr.Value
                });
            }
            if (child.Elements("Property").Any())
                CollectRows(child, path);
        }
    }

    private void ApplyFilter(string q)
    {
        _visibleRows.Clear();
        foreach (var r in _allRows)
        {
            if (string.IsNullOrWhiteSpace(q) ||
                r.Name.Contains(q, StringComparison.OrdinalIgnoreCase) ||
                r.Value.Contains(q, StringComparison.OrdinalIgnoreCase) ||
                r.HierarchyPath.Contains(q, StringComparison.OrdinalIgnoreCase))
            {
                _visibleRows.Add(r);
            }
        }
    }

    private void OnFilterTextChanged(object sender, TextChangedEventArgs e) => ApplyFilter(FilterBox.Text);

    private void OnCancelClick(object sender, RoutedEventArgs e) => DialogResult = false;

    private void OnSaveClick(object sender, RoutedEventArgs e)
    {
        _doc.Save(_filePath);
        DialogResult = true;
    }
}