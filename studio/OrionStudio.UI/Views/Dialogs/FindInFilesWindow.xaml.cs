using System.IO;
using System.Windows;
using System.Windows.Input;

namespace OrionStudio.UI.Views.Dialogs;

public sealed record FindInFilesMatch(string FullPath, string RelativePath, int LineNumber, string Preview)
{
    public string LineLabel => $":{LineNumber}";
}

public partial class FindInFilesWindow : Window
{
    private readonly string _rootDir;
    private readonly Action<string, int> _openFileAtLine;

    public FindInFilesWindow(string rootDir, Action<string, int> openFileAtLine, string? initialQuery = null)
    {
        InitializeComponent();
        _rootDir = rootDir;
        _openFileAtLine = openFileAtLine;
        if (!string.IsNullOrWhiteSpace(initialQuery))
            QueryBox.Text = initialQuery;
        QueryBox.Focus();
        QueryBox.SelectAll();
        if (!string.IsNullOrWhiteSpace(initialQuery))
            RunSearch();
    }

    private void RunSearch()
    {
        ResultsList.Items.Clear();
        var query = QueryBox.Text;
        if (string.IsNullOrEmpty(query) || !Directory.Exists(_rootDir))
        {
            StatusText.Text = "Enter a non-empty search query.";
            return;
        }

        var comparison = CaseCheck.IsChecked == true ? StringComparison.Ordinal : StringComparison.OrdinalIgnoreCase;
        var patterns = (FilterBox.Text ?? "*.*").Split([';', ','], StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
        if (patterns.Length == 0) patterns = ["*.*"];

        var matches = new List<FindInFilesMatch>();
        foreach (var pat in patterns)
        {
            foreach (var file in Directory.EnumerateFiles(_rootDir, pat, SearchOption.AllDirectories))
            {
                var rel = Path.GetRelativePath(_rootDir, file);
                if (rel.StartsWith('.') || rel.Contains($"{Path.DirectorySeparatorChar}.")) continue;
                try
                {
                    if (new FileInfo(file).Length > 4_000_000) continue;
                    int ln = 0;
                    foreach (var line in File.ReadLines(file))
                    {
                        ln++;
                        if (line.Contains(query, comparison))
                        {
                            matches.Add(new FindInFilesMatch(file, rel, ln, line.Trim()));
                            if (matches.Count >= 400) break;
                        }
                    }
                }
                catch { }
                if (matches.Count >= 400) break;
            }
            if (matches.Count >= 400) break;
        }

        foreach (var m in matches)
            ResultsList.Items.Add(m);

        StatusText.Text = $"Found {matches.Count} match(es) across project.";
    }

    private void OnSearchClick(object sender, RoutedEventArgs e) => RunSearch();

    private void OnQueryKeyDown(object sender, KeyEventArgs e)
    {
        if (e.Key == Key.Enter) { RunSearch(); e.Handled = true; }
        else if (e.Key == Key.Escape) { Close(); e.Handled = true; }
    }

    private void OnResultDoubleClick(object sender, MouseButtonEventArgs e)
    {
        if (ResultsList.SelectedItem is FindInFilesMatch m)
            _openFileAtLine(m.FullPath, m.LineNumber);
    }

    private void OnReplaceAllClick(object sender, RoutedEventArgs e)
    {
        var query = QueryBox.Text;
        var repl = ReplaceBox.Text ?? string.Empty;
        if (string.IsNullOrEmpty(query)) return;

        var files = ResultsList.Items.OfType<FindInFilesMatch>().Select(m => m.FullPath).Distinct().ToList();
        if (files.Count == 0) return;

        var cmp = CaseCheck.IsChecked == true ? StringComparison.Ordinal : StringComparison.OrdinalIgnoreCase;
        int changedFiles = 0;
        foreach (var f in files)
        {
            try
            {
                var txt = File.ReadAllText(f);
                var updated = txt.Replace(query, repl, cmp);
                if (!string.Equals(txt, updated, StringComparison.Ordinal))
                {
                    File.WriteAllText(f, updated);
                    changedFiles++;
                }
            }
            catch { }
        }
        StatusText.Text = $"Replaced in {changedFiles} file(s).";
        RunSearch();
    }
}