using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Xml.Linq;
using ICSharpCode.AvalonEdit;
using ICSharpCode.AvalonEdit.Document;
using ICSharpCode.AvalonEdit.Folding;
using ICSharpCode.AvalonEdit.Rendering;
using OrionStudio.UI.Controls;

namespace OrionStudio.UI.Services;

/// <summary>
/// Universal advanced code-editor features for all AvalonEdit instances in Orion Studio:
/// - Ctrl+F / Ctrl+H (Find & Replace overlay)
/// - Ctrl+G (Go to Line)
/// - Ctrl+/ (Toggle line comment)
/// - Alt+Up / Alt+Down (Move line(s))
/// - Ctrl+D (Select next occurrence)
/// - Shift+Alt+F (Format XML/JSON)
/// - Code Folding (XML & Brace/Luau) + Word Occurrence Highlighting
/// </summary>
public static class CodeEditorPowerTools
{
    public static void Attach(
        TextEditor editor,
        FindReplaceOverlay? findOverlay,
        Func<string> getCommentStyle,
        Action<int, int>? onCaretChanged = null,
        Action? onFindInFilesRequested = null)
    {
        if (findOverlay is not null)
            findOverlay.Attach(editor);

        // Word occurrence highlight renderer
        var wordRenderer = new WordOccurrenceRenderer(editor);
        editor.TextArea.TextView.BackgroundRenderers.Add(wordRenderer);

        // Folding manager
        var foldingManager = FoldingManager.Install(editor.TextArea);
        var xmlStrategy = new XmlFoldingStrategy();

        void RefreshFolding()
        {
            try
            {
                var style = getCommentStyle();
                if (style == "xml")
                {
                    xmlStrategy.UpdateFoldings(foldingManager, editor.Document);
                }
                else
                {
                    var foldings = ComputeCodeFoldings(editor.Document, style);
                    foldingManager.UpdateFoldings(foldings, -1);
                }
            }
            catch { /* ignore transient syntax errors while typing */ }
        }

        editor.TextChanged += (_, _) => RefreshFolding();
        editor.DataContextChanged += (_, _) => editor.Dispatcher.BeginInvoke(RefreshFolding);
        RefreshFolding();

        editor.TextArea.Caret.PositionChanged += (_, _) =>
        {
            var pos = editor.TextArea.Caret.Location;
            onCaretChanged?.Invoke(pos.Line, pos.Column);
            wordRenderer.UpdateTargetWord();
        };

        editor.PreviewKeyDown += (_, e) =>
        {
            var mods = Keyboard.Modifiers;
            if (mods == ModifierKeys.Control && e.Key == Key.F)
            {
                findOverlay?.OpenFind(false);
                e.Handled = true;
            }
            else if (mods == ModifierKeys.Control && e.Key == Key.H)
            {
                findOverlay?.OpenFind(true);
                e.Handled = true;
            }
            else if (mods == (ModifierKeys.Control | ModifierKeys.Shift) && e.Key == Key.F)
            {
                onFindInFilesRequested?.Invoke();
                e.Handled = true;
            }
            else if (e.Key == Key.F3)
            {
                if (mods.HasFlag(ModifierKeys.Shift)) findOverlay?.FindPrev();
                else findOverlay?.FindNext();
                e.Handled = true;
            }
            else if (mods == ModifierKeys.Control && e.Key == Key.G)
            {
                ShowGoToLineDialog(editor);
                e.Handled = true;
            }
            else if (mods == ModifierKeys.Control && (e.Key == Key.OemQuestion || e.Key == Key.Divide))
            {
                ToggleLineComment(editor, getCommentStyle());
                e.Handled = true;
            }
            else if (mods == ModifierKeys.Alt && e.SystemKey == Key.Up)
            {
                MoveSelectedLines(editor, -1);
                e.Handled = true;
            }
            else if (mods == ModifierKeys.Alt && e.SystemKey == Key.Down)
            {
                MoveSelectedLines(editor, 1);
                e.Handled = true;
            }
            else if (mods == ModifierKeys.Control && e.Key == Key.D)
            {
                SelectWordOrNext(editor);
                e.Handled = true;
            }
            else if (mods == (ModifierKeys.Shift | ModifierKeys.Alt) && (e.Key == Key.F || e.SystemKey == Key.F))
            {
                FormatDocument(editor, getCommentStyle());
                e.Handled = true;
            }
        };
    }

    private static void ShowGoToLineDialog(TextEditor editor)
    {
        var win = new Window
        {
            Title = "Go to Line (Ctrl+G)",
            Width = 300,
            Height = 130,
            WindowStartupLocation = WindowStartupLocation.CenterOwner,
            Owner = Window.GetWindow(editor),
            ResizeMode = ResizeMode.NoResize,
            Background = new SolidColorBrush(Color.FromRgb(20, 22, 26)),
            Foreground = Brushes.White
        };
        var panel = new StackPanel { Margin = new Thickness(14) };
        panel.Children.Add(new TextBlock
        {
            Text = $"Line number (1 - {editor.LineCount}):",
            FontSize = 11.5,
            Foreground = new SolidColorBrush(Color.FromRgb(148, 163, 184)),
            Margin = new Thickness(0, 0, 0, 6)
        });
        var box = new TextBox
        {
            Text = editor.TextArea.Caret.Line.ToString(),
            Background = new SolidColorBrush(Color.FromRgb(15, 17, 22)),
            Foreground = Brushes.White,
            BorderBrush = new SolidColorBrush(Color.FromRgb(51, 65, 85)),
            Padding = new Thickness(6, 4, 6, 4)
        };
        box.KeyDown += (_, e) =>
        {
            if (e.Key == Key.Enter && int.TryParse(box.Text.Trim(), out var line))
            {
                line = Math.Clamp(line, 1, editor.LineCount);
                editor.TextArea.Caret.Line = line;
                editor.TextArea.Caret.Column = 1;
                editor.ScrollToLine(line);
                win.Close();
                editor.Focus();
            }
            else if (e.Key == Key.Escape)
            {
                win.Close();
                editor.Focus();
            }
        };
        panel.Children.Add(box);
        win.Content = panel;
        box.Focus();
        box.SelectAll();
        win.ShowDialog();
    }

    private static void ToggleLineComment(TextEditor editor, string style)
    {
        var doc = editor.Document;
        var startLine = doc.GetLineByOffset(editor.SelectionStart).LineNumber;
        var endLine = doc.GetLineByOffset(editor.SelectionStart + editor.SelectionLength).LineNumber;

        string prefix = style switch
        {
            "xml" => "<!-- ",
            "py" => "# ",
            "glsl" or "json" => "// ",
            _ => "-- "
        };
        string suffix = style == "xml" ? " -->" : string.Empty;

        doc.BeginUpdate();
        try
        {
            bool allCommented = true;
            for (int ln = startLine; ln <= endLine; ln++)
            {
                var lineText = doc.GetText(doc.GetLineByNumber(ln)).Trim();
                if (string.IsNullOrEmpty(lineText)) continue;
                if (!lineText.StartsWith(prefix.Trim(), StringComparison.Ordinal))
                {
                    allCommented = false;
                    break;
                }
            }

            for (int ln = startLine; ln <= endLine; ln++)
            {
                var line = doc.GetLineByNumber(ln);
                var text = doc.GetText(line);
                if (allCommented)
                {
                    var idx = text.IndexOf(prefix.Trim(), StringComparison.Ordinal);
                    if (idx >= 0)
                    {
                        int removeLen = text.Length > idx + prefix.Length - 1 && text.Substring(idx).StartsWith(prefix, StringComparison.Ordinal)
                            ? prefix.Length
                            : prefix.Trim().Length;
                        doc.Remove(line.Offset + idx, removeLen);
                        if (!string.IsNullOrEmpty(suffix))
                        {
                            var updated = doc.GetText(doc.GetLineByNumber(ln));
                            var sIdx = updated.LastIndexOf(suffix.Trim(), StringComparison.Ordinal);
                            if (sIdx >= 0)
                                doc.Remove(line.Offset + sIdx, updated.EndsWith(suffix, StringComparison.Ordinal) ? suffix.Length : suffix.Trim().Length);
                        }
                    }
                }
                else
                {
                    doc.Insert(line.Offset, prefix);
                    if (!string.IsNullOrEmpty(suffix))
                        doc.Insert(doc.GetLineByNumber(ln).EndOffset, suffix);
                }
            }
        }
        finally
        {
            doc.EndUpdate();
        }
    }

    private static void MoveSelectedLines(TextEditor editor, int direction)
    {
        var doc = editor.Document;
        var startLine = doc.GetLineByOffset(editor.SelectionStart).LineNumber;
        var endLine = doc.GetLineByOffset(editor.SelectionStart + editor.SelectionLength).LineNumber;
        if (direction < 0 && startLine <= 1) return;
        if (direction > 0 && endLine >= doc.LineCount) return;

        doc.BeginUpdate();
        try
        {
            if (direction < 0)
            {
                var above = doc.GetLineByNumber(startLine - 1);
                var aboveText = doc.GetText(above);
                var endLineObj = doc.GetLineByNumber(endLine);
                doc.Remove(above.Offset, above.TotalLength);
                doc.Insert(doc.GetLineByNumber(endLine - 1).EndOffset, Environment.NewLine + aboveText);
            }
            else
            {
                var below = doc.GetLineByNumber(endLine + 1);
                var belowText = doc.GetText(below);
                doc.Remove(below.Offset - Environment.NewLine.Length, below.TotalLength + Environment.NewLine.Length);
                var startLineObj = doc.GetLineByNumber(startLine);
                doc.Insert(startLineObj.Offset, belowText + Environment.NewLine);
            }
        }
        finally
        {
            doc.EndUpdate();
        }
    }

    private static void SelectWordOrNext(TextEditor editor)
    {
        if (string.IsNullOrEmpty(editor.SelectedText))
        {
            var doc = editor.Document;
            var offset = editor.CaretOffset;
            int s = offset, e = offset;
            while (s > 0 && IsIdentChar(doc.GetCharAt(s - 1))) s--;
            while (e < doc.TextLength && IsIdentChar(doc.GetCharAt(e))) e++;
            if (e > s) editor.Select(s, e - s);
            return;
        }
        var target = editor.SelectedText;
        var next = editor.Text.IndexOf(target, editor.SelectionStart + editor.SelectionLength, StringComparison.Ordinal);
        if (next < 0) next = editor.Text.IndexOf(target, 0, StringComparison.Ordinal);
        if (next >= 0)
        {
            editor.Select(next, target.Length);
            var loc = editor.Document.GetLocation(next);
            editor.ScrollTo(loc.Line, loc.Column);
        }
    }

    private static void FormatDocument(TextEditor editor, string style)
    {
        try
        {
            if (style == "xml")
            {
                var doc = XDocument.Parse(editor.Text, LoadOptions.PreserveWhitespace);
                editor.Document.Text = doc.ToString();
            }
            else if (style == "json")
            {
                using var jdoc = System.Text.Json.JsonDocument.Parse(editor.Text);
                editor.Document.Text = System.Text.Json.JsonSerializer.Serialize(jdoc, new System.Text.Json.JsonSerializerOptions { WriteIndented = true });
            }
        }
        catch { /* ignore malformed document */ }
    }

    private static bool IsIdentChar(char c) => char.IsLetterOrDigit(c) || c == '_';

    private static List<NewFolding> ComputeCodeFoldings(TextDocument doc, string style)
    {
        var list = new List<NewFolding>();
        var stack = new Stack<(int Offset, string Label)>();
        for (int i = 1; i <= doc.LineCount; i++)
        {
            var line = doc.GetLineByNumber(i);
            var text = doc.GetText(line).Trim();
            if (style == "luau")
            {
                if (Regex.IsMatch(text, @"^(local\s+)?function\b"))
                    stack.Push((line.Offset, text));
                else if (text == "end" && stack.Count > 0)
                {
                    var (start, label) = stack.Pop();
                    if (line.EndOffset > start)
                        list.Add(new NewFolding(start, line.EndOffset) { Name = label });
                }
            }
            else
            {
                if (text.EndsWith('{'))
                    stack.Push((line.Offset, text));
                else if (text.StartsWith('}') && stack.Count > 0)
                {
                    var (start, label) = stack.Pop();
                    if (line.EndOffset > start)
                        list.Add(new NewFolding(start, line.EndOffset) { Name = label });
                }
            }
        }
        list.Sort((a, b) => a.StartOffset.CompareTo(b.StartOffset));
        return list;
    }

    private sealed class WordOccurrenceRenderer(TextEditor editor) : IBackgroundRenderer
    {
        private static readonly Brush WordBrush = new SolidColorBrush(Color.FromArgb(45, 56, 189, 248));
        private readonly List<(int Start, int Length)> _spans = [];

        public KnownLayer Layer => KnownLayer.Selection;

        public void UpdateTargetWord()
        {
            _spans.Clear();
            var sel = editor.SelectedText;
            if (string.IsNullOrWhiteSpace(sel) || sel.Contains('\n') || sel.Length < 2 || sel.Length > 64)
            {
                editor.TextArea.TextView.InvalidateLayer(KnownLayer.Selection);
                return;
            }
            if (!Regex.IsMatch(sel, @"^[A-Za-z_][A-Za-z0-9_]*$"))
            {
                editor.TextArea.TextView.InvalidateLayer(KnownLayer.Selection);
                return;
            }
            foreach (Match m in Regex.Matches(editor.Text, $@"\b{Regex.Escape(sel)}\b"))
            {
                if (m.Index != editor.SelectionStart)
                    _spans.Add((m.Index, m.Length));
                if (_spans.Count > 200) break;
            }
            editor.TextArea.TextView.InvalidateLayer(KnownLayer.Selection);
        }

        public void Draw(TextView textView, DrawingContext drawingContext)
        {
            if (_spans.Count == 0 || !textView.VisualLinesValid) return;
            foreach (var (s, l) in _spans)
            {
                var seg = new TextSegment { StartOffset = s, Length = l };
                foreach (var rect in BackgroundGeometryBuilder.GetRectsForSegment(textView, seg))
                    drawingContext.DrawRoundedRectangle(WordBrush, null, rect, 2, 2);
            }
        }
    }
}