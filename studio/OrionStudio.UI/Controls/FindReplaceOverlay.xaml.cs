using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using ICSharpCode.AvalonEdit;
using ICSharpCode.AvalonEdit.Document;
using ICSharpCode.AvalonEdit.Rendering;

namespace OrionStudio.UI.Controls;

public partial class FindReplaceOverlay : UserControl
{
    private TextEditor? _editor;
    private readonly List<(int Start, int Length)> _matches = [];
    private int _currentIndex = -1;
    private MatchHighlightRenderer? _renderer;

    public FindReplaceOverlay()
    {
        InitializeComponent();
    }

    public void Attach(TextEditor editor)
    {
        _editor = editor;
        if (_renderer is null)
        {
            _renderer = new MatchHighlightRenderer(_matches);
            editor.TextArea.TextView.BackgroundRenderers.Add(_renderer);
            editor.TextChanged += (_, _) =>
            {
                if (Visibility == Visibility.Visible) RefreshMatches(moveToNext: false);
            };
        }
    }

    public void OpenFind(bool showReplace)
    {
        Visibility = Visibility.Visible;
        SetReplaceVisible(showReplace);

        if (_editor is not null && !string.IsNullOrEmpty(_editor.SelectedText) && !_editor.SelectedText.Contains('\n'))
        {
            FindBox.Text = _editor.SelectedText;
        }
        RefreshMatches(moveToNext: false);
        FindBox.Focus();
        FindBox.SelectAll();
    }

    public void CloseOverlay()
    {
        Visibility = Visibility.Collapsed;
        _matches.Clear();
        _currentIndex = -1;
        _editor?.TextArea.TextView.InvalidateLayer(KnownLayer.Selection);
        _editor?.Focus();
    }

    private void SetReplaceVisible(bool visible)
    {
        ReplaceRow.Visibility = visible ? Visibility.Visible : Visibility.Collapsed;
        ToggleReplaceBtn.Content = visible ? "▾" : "▸";
    }

    private Regex? BuildRegex()
    {
        var query = FindBox.Text;
        if (string.IsNullOrEmpty(query)) return null;
        var opts = MatchCaseBtn.IsChecked == true ? RegexOptions.None : RegexOptions.IgnoreCase;
        var pattern = RegexBtn.IsChecked == true ? query : Regex.Escape(query);
        if (WholeWordBtn.IsChecked == true)
            pattern = $@"\b{pattern}\b";
        try
        {
            return new Regex(pattern, opts);
        }
        catch
        {
            return null;
        }
    }

    private void RefreshMatches(bool moveToNext)
    {
        _matches.Clear();
        _currentIndex = -1;
        if (_editor is null) return;

        var rx = BuildRegex();
        if (rx is not null)
        {
            var text = _editor.Text;
            foreach (Match m in rx.Matches(text))
            {
                if (m.Length > 0)
                    _matches.Add((m.Index, m.Length));
            }
        }

        if (_matches.Count > 0)
        {
            var caret = _editor.CaretOffset;
            _currentIndex = _matches.FindIndex(m => m.Start >= caret);
            if (_currentIndex < 0) _currentIndex = 0;
            if (moveToNext) SelectCurrentMatch();
        }
        UpdateCounter();
        _editor.TextArea.TextView.InvalidateLayer(KnownLayer.Selection);
    }

    private void SelectCurrentMatch()
    {
        if (_editor is null || _currentIndex < 0 || _currentIndex >= _matches.Count) return;
        var (start, len) = _matches[_currentIndex];
        _editor.Select(start, len);
        var loc = _editor.Document.GetLocation(start);
        _editor.ScrollTo(loc.Line, loc.Column);
        UpdateCounter();
    }

    private void UpdateCounter()
    {
        CountText.Text = _matches.Count == 0 ? "0/0" : $"{_currentIndex + 1}/{_matches.Count}";
    }

    public void FindNext()
    {
        if (_matches.Count == 0) { RefreshMatches(true); return; }
        _currentIndex = (_currentIndex + 1) % _matches.Count;
        SelectCurrentMatch();
    }

    public void FindPrev()
    {
        if (_matches.Count == 0) { RefreshMatches(true); return; }
        _currentIndex = (_currentIndex - 1 + _matches.Count) % _matches.Count;
        SelectCurrentMatch();
    }

    private void ReplaceNext()
    {
        if (_editor is null) return;
        if (_matches.Count == 0) { RefreshMatches(true); return; }
        if (_currentIndex < 0 || _currentIndex >= _matches.Count) _currentIndex = 0;

        var (start, len) = _matches[_currentIndex];
        var repl = ReplaceBox.Text ?? string.Empty;
        _editor.Document.Replace(start, len, repl);
        _editor.CaretOffset = start + repl.Length;
        RefreshMatches(true);
    }

    private void ReplaceAll()
    {
        if (_editor is null) return;
        var rx = BuildRegex();
        if (rx is null) return;

        var repl = ReplaceBox.Text ?? string.Empty;
        var replaced = rx.Replace(_editor.Text, repl);
        _editor.Document.BeginUpdate();
        try
        {
            _editor.Document.Replace(0, _editor.Document.TextLength, replaced);
        }
        finally
        {
            _editor.Document.EndUpdate();
        }
        RefreshMatches(false);
    }

    private void OnToggleReplaceClick(object sender, RoutedEventArgs e)
        => SetReplaceVisible(ReplaceRow.Visibility != Visibility.Visible);

    private void OnFindTextChanged(object sender, TextChangedEventArgs e) => RefreshMatches(moveToNext: true);
    private void OnOptionChanged(object sender, RoutedEventArgs e) => RefreshMatches(moveToNext: true);
    private void OnFindNextClick(object sender, RoutedEventArgs e) => FindNext();
    private void OnFindPrevClick(object sender, RoutedEventArgs e) => FindPrev();
    private void OnReplaceNextClick(object sender, RoutedEventArgs e) => ReplaceNext();
    private void OnReplaceAllClick(object sender, RoutedEventArgs e) => ReplaceAll();
    private void OnCloseClick(object sender, RoutedEventArgs e) => CloseOverlay();

    private void OnFindKeyDown(object sender, KeyEventArgs e)
    {
        if (e.Key == Key.Enter)
        {
            if (Keyboard.Modifiers.HasFlag(ModifierKeys.Shift)) FindPrev();
            else FindNext();
            e.Handled = true;
        }
        else if (e.Key == Key.Escape)
        {
            CloseOverlay();
            e.Handled = true;
        }
    }

    private void OnReplaceKeyDown(object sender, KeyEventArgs e)
    {
        if (e.Key == Key.Enter)
        {
            if (Keyboard.Modifiers.HasFlag(ModifierKeys.Control) && Keyboard.Modifiers.HasFlag(ModifierKeys.Alt))
                ReplaceAll();
            else
                ReplaceNext();
            e.Handled = true;
        }
        else if (e.Key == Key.Escape)
        {
            CloseOverlay();
            e.Handled = true;
        }
    }

    private sealed class MatchHighlightRenderer(List<(int Start, int Length)> matches) : IBackgroundRenderer
    {
        private static readonly Brush HighlightBrush = new SolidColorBrush(Color.FromArgb(95, 234, 179, 8));
        private static readonly Pen HighlightPen = new(new SolidColorBrush(Color.FromArgb(180, 250, 204, 21)), 1);

        public KnownLayer Layer => KnownLayer.Selection;

        public void Draw(TextView textView, DrawingContext drawingContext)
        {
            if (matches.Count == 0 || !textView.VisualLinesValid) return;
            foreach (var (start, len) in matches)
            {
                var seg = new TextSegment { StartOffset = start, Length = len };
                foreach (var rect in BackgroundGeometryBuilder.GetRectsForSegment(textView, seg))
                    drawingContext.DrawRoundedRectangle(HighlightBrush, HighlightPen, rect, 2, 2);
            }
        }
    }
}