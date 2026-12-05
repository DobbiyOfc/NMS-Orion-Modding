using System.Collections.Specialized;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Media;

namespace OrionStudio.UI.Controls;

/// <summary>
/// Lightweight virtualizing wrap panel for Asset Browser Grid View so mid-range devices
/// only instantiate UI containers for visible cards on screen.
/// </summary>
public sealed class VirtualizingWrapPanel : VirtualizingPanel, IScrollInfo
{
    public static readonly DependencyProperty ItemWidthProperty =
        DependencyProperty.Register(nameof(ItemWidth), typeof(double), typeof(VirtualizingWrapPanel),
            new FrameworkPropertyMetadata(126.0, FrameworkPropertyMetadataOptions.AffectsMeasure));

    public static readonly DependencyProperty ItemHeightProperty =
        DependencyProperty.Register(nameof(ItemHeight), typeof(double), typeof(VirtualizingWrapPanel),
            new FrameworkPropertyMetadata(156.0, FrameworkPropertyMetadataOptions.AffectsMeasure));

    public double ItemWidth
    {
        get => (double)GetValue(ItemWidthProperty);
        set => SetValue(ItemWidthProperty, value);
    }

    public double ItemHeight
    {
        get => (double)GetValue(ItemHeightProperty);
        set => SetValue(ItemHeightProperty, value);
    }

    private Size _extent = new(0, 0);
    private Size _viewport = new(0, 0);
    private Point _offset = new(0, 0);

    public bool CanHorizontallyScroll { get; set; }
    public bool CanVerticallyScroll { get; set; }
    public double ExtentWidth => _extent.Width;
    public double ExtentHeight => _extent.Height;
    public double ViewportWidth => _viewport.Width;
    public double ViewportHeight => _viewport.Height;
    public double HorizontalOffset => _offset.X;
    public double VerticalOffset => _offset.Y;
    public ScrollViewer? ScrollOwner { get; set; }

    protected override void OnItemsChanged(object sender, ItemsChangedEventArgs args)
    {
        base.OnItemsChanged(sender, args);
        if (args.Action is NotifyCollectionChangedAction.Remove or NotifyCollectionChangedAction.Replace or NotifyCollectionChangedAction.Reset)
        {
            InvalidateMeasure();
        }
    }

    protected override Size MeasureOverride(Size availableSize)
    {
        var itemsOwner = ItemsControl.GetItemsOwner(this);
        int itemCount = itemsOwner?.Items.Count ?? 0;

        double cellW = Math.Max(40, ItemWidth);
        double cellH = Math.Max(40, ItemHeight);
        double availW = double.IsInfinity(availableSize.Width) || availableSize.Width <= 0 ? Math.Max(cellW, _viewport.Width) : availableSize.Width;
        int cols = Math.Max(1, (int)Math.Floor(availW / cellW));
        int rows = itemCount == 0 ? 0 : (int)Math.Ceiling(itemCount / (double)cols);

        double extentH = rows * cellH;
        double viewportH = double.IsInfinity(availableSize.Height) ? extentH : availableSize.Height;

        UpdateScrollInfo(new Size(cols * cellW, extentH), new Size(availW, viewportH));

        int firstVisibleRow = Math.Max(0, (int)Math.Floor(_offset.Y / cellH) - 1);
        int lastVisibleRow = Math.Max(firstVisibleRow, (int)Math.Ceiling((_offset.Y + viewportH) / cellH) + 1);

        int firstIndex = Math.Clamp(firstVisibleRow * cols, 0, Math.Max(0, itemCount - 1));
        int lastIndex = Math.Clamp((lastVisibleRow + 1) * cols - 1, 0, Math.Max(0, itemCount - 1));

        // Access InternalChildren before ItemContainerGenerator per WPF VirtualizingPanel contract
        var children = InternalChildren;
        var generator = ItemContainerGenerator;

        if (itemCount == 0 || generator is null)
        {
            if (children.Count > 0)
                RemoveInternalChildRange(0, children.Count);
            return new Size(availW, double.IsInfinity(availableSize.Height) ? 0 : availableSize.Height);
        }

        // Clean up realized children outside the visible range
        for (int i = children.Count - 1; i >= 0; i--)
        {
            var childPos = generator.GeneratorPositionFromIndex(i);
            int itemIdx = generator.IndexFromGeneratorPosition(new GeneratorPosition(i, 0));
            if (itemIdx < firstIndex || itemIdx > lastIndex)
            {
                generator.Remove(new GeneratorPosition(i, 0), 1);
                RemoveInternalChildRange(i, 1);
            }
        }

        var startPos = generator.GeneratorPositionFromIndex(firstIndex);
        int childIndex = startPos.Offset == 0 ? startPos.Index : startPos.Index + 1;

        using (generator.StartAt(startPos, GeneratorDirection.Forward, true))
        {
            for (int itemIdx = firstIndex; itemIdx <= lastIndex; itemIdx++, childIndex++)
            {
                bool newlyRealized;
                var child = generator.GenerateNext(out newlyRealized) as UIElement;
                if (child is null) continue;

                if (newlyRealized)
                {
                    if (childIndex >= children.Count)
                        AddInternalChild(child);
                    else
                        InsertInternalChild(childIndex, child);
                    generator.PrepareItemContainer(child);
                }

                child.Measure(new Size(cellW, cellH));
            }
        }

        return new Size(
            double.IsInfinity(availableSize.Width) ? cols * cellW : availableSize.Width,
            double.IsInfinity(availableSize.Height) ? extentH : Math.Min(extentH, availableSize.Height));
    }

    protected override Size ArrangeOverride(Size finalSize)
    {
        double cellW = Math.Max(40, ItemWidth);
        double cellH = Math.Max(40, ItemHeight);
        int cols = Math.Max(1, (int)Math.Floor(finalSize.Width / cellW));
        var generator = ItemContainerGenerator;

        for (int i = 0; i < InternalChildren.Count; i++)
        {
            var child = InternalChildren[i];
            int itemIdx = generator.IndexFromGeneratorPosition(new GeneratorPosition(i, 0));
            if (itemIdx < 0) continue;

            int row = itemIdx / cols;
            int col = itemIdx % cols;
            double x = col * cellW - _offset.X;
            double y = row * cellH - _offset.Y;
            child.Arrange(new Rect(x, y, cellW, cellH));
        }

        return finalSize;
    }

    protected override void BringIndexIntoView(int index)
    {
        if (index < 0) return;
        double cellW = Math.Max(40, ItemWidth);
        double cellH = Math.Max(40, ItemHeight);
        int cols = Math.Max(1, (int)Math.Floor(_viewport.Width / cellW));
        int row = index / cols;
        double top = row * cellH;
        double bottom = top + cellH;

        if (top < _offset.Y)
            SetVerticalOffset(top);
        else if (bottom > _offset.Y + _viewport.Height)
            SetVerticalOffset(bottom - _viewport.Height);
    }

    private void UpdateScrollInfo(Size extent, Size viewport)
    {
        bool changed = _extent != extent || _viewport != viewport;
        _extent = extent;
        _viewport = viewport;

        double maxY = Math.Max(0, _extent.Height - _viewport.Height);
        if (_offset.Y > maxY)
        {
            _offset.Y = maxY;
            changed = true;
        }

        if (changed)
            ScrollOwner?.InvalidateScrollInfo();
    }

    public void LineUp() => SetVerticalOffset(_offset.Y - 48);
    public void LineDown() => SetVerticalOffset(_offset.Y + 48);
    public void LineLeft() => SetHorizontalOffset(_offset.X - 48);
    public void LineRight() => SetHorizontalOffset(_offset.X + 48);
    public void PageUp() => SetVerticalOffset(_offset.Y - _viewport.Height);
    public void PageDown() => SetVerticalOffset(_offset.Y + _viewport.Height);
    public void PageLeft() => SetHorizontalOffset(_offset.X - _viewport.Width);
    public void PageRight() => SetHorizontalOffset(_offset.X + _viewport.Width);
    public void MouseWheelUp() => SetVerticalOffset(_offset.Y - 96);
    public void MouseWheelDown() => SetVerticalOffset(_offset.Y + 96);
    public void MouseWheelLeft() => SetHorizontalOffset(_offset.X - 96);
    public void MouseWheelRight() => SetHorizontalOffset(_offset.X + 96);

    public void SetHorizontalOffset(double offset)
    {
        double clamped = Math.Clamp(offset, 0, Math.Max(0, _extent.Width - _viewport.Width));
        if (Math.Abs(clamped - _offset.X) < 0.1) return;
        _offset.X = clamped;
        InvalidateArrange();
        ScrollOwner?.InvalidateScrollInfo();
    }

    public void SetVerticalOffset(double offset)
    {
        double clamped = Math.Clamp(offset, 0, Math.Max(0, _extent.Height - _viewport.Height));
        if (Math.Abs(clamped - _offset.Y) < 0.1) return;
        _offset.Y = clamped;
        InvalidateMeasure();
        ScrollOwner?.InvalidateScrollInfo();
    }

    public Rect MakeVisible(Visual visual, Rect rectangle)
    {
        if (ItemContainerGenerator is ItemContainerGenerator icg)
        {
            var idx = icg.IndexFromContainer(visual);
            if (idx >= 0) BringIndexIntoView(idx);
        }
        return rectangle;
    }
}
