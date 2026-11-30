using System.Globalization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;

namespace OrionStudio.UI.Views.Dialogs;

public partial class ColorPickerDialog : Window
{
    private bool _updating;
    public string FormattedResult { get; private set; } = "\"#38BDF8\"";

    public ColorPickerDialog(string? initialHex = null)
    {
        InitializeComponent();
        var col = ParseHex(initialHex) ?? Color.FromArgb(255, 56, 189, 248);
        SetSliders(col);
    }

    private static Color? ParseHex(string? hex)
    {
        if (string.IsNullOrWhiteSpace(hex)) return null;
        var clean = hex.Trim().Trim('"', '\'', '#');
        if (clean.Length == 6 && uint.TryParse(clean, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out uint rgb))
            return Color.FromArgb(255, (byte)((rgb >> 16) & 0xFF), (byte)((rgb >> 8) & 0xFF), (byte)(rgb & 0xFF));
        if (clean.Length == 8 && uint.TryParse(clean, NumberStyles.HexNumber, CultureInfo.InvariantCulture, out uint rgba))
            return Color.FromArgb((byte)(rgba & 0xFF), (byte)((rgba >> 24) & 0xFF), (byte)((rgba >> 16) & 0xFF), (byte)((rgba >> 8) & 0xFF));
        return null;
    }

    private void SetSliders(Color c)
    {
        _updating = true;
        SliderR.Value = c.R;
        SliderG.Value = c.G;
        SliderB.Value = c.B;
        SliderA.Value = c.A;
        UpdatePreviewFromSliders();
        _updating = false;
    }

    private void OnChannelChanged(object sender, RoutedPropertyChangedEventArgs<double> e)
    {
        if (_updating || PreviewSwatch is null) return;
        _updating = true;
        UpdatePreviewFromSliders();
        _updating = false;
    }

    private void OnHexBoxChanged(object sender, TextChangedEventArgs e)
    {
        if (_updating) return;
        if (ParseHex(HexBox.Text) is { } c)
            SetSliders(c);
    }

    private void UpdatePreviewFromSliders()
    {
        byte r = (byte)SliderR.Value, g = (byte)SliderG.Value, b = (byte)SliderB.Value, a = (byte)SliderA.Value;
        RValText.Text = r.ToString();
        GValText.Text = g.ToString();
        BValText.Text = b.ToString();
        AValText.Text = a.ToString();
        PreviewSwatch.Background = new SolidColorBrush(Color.FromArgb(a, r, g, b));
        HexBox.Text = $"#{r:X2}{g:X2}{b:X2}";
    }

    private void OnCancelClick(object sender, RoutedEventArgs e)
    {
        DialogResult = false;
        Close();
    }

    private void OnInsertClick(object sender, RoutedEventArgs e)
    {
        byte r = (byte)SliderR.Value, g = (byte)SliderG.Value, b = (byte)SliderB.Value, a = (byte)SliderA.Value;
        string fmt = (FormatBox.SelectedItem as ComboBoxItem)?.Tag?.ToString() ?? "hex";
        FormattedResult = fmt switch
        {
            "rgba_float" => string.Format(CultureInfo.InvariantCulture, "{{ r = {0:0.000}, g = {1:0.000}, b = {2:0.000}, a = {3:0.000} }}", r / 255.0, g / 255.0, b / 255.0, a / 255.0),
            "vec4" => string.Format(CultureInfo.InvariantCulture, "vec4({0:0.000}, {1:0.000}, {2:0.000}, {3:0.000})", r / 255.0, g / 255.0, b / 255.0, a / 255.0),
            _ => $"\"#{r:X2}{g:X2}{b:X2}\"",
        };
        DialogResult = true;
        Close();
    }
}
