using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Drawing.Text;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace Tropo.Terminal;

/// <summary>Прозрачная картинка поверх окон. Щелчки проходят сквозь неё.</summary>
sealed class Layer : NativeWindow, IDisposable
{
    const int Popup = unchecked((int)0x80000000), Topmost = 0x8, Through = 0x20, Tool = 0x80, Layered = 0x80000, Quiet = 0x8000000;

    public Layer() => CreateHandle(new CreateParams { Caption = "", Style = Popup, ExStyle = Topmost | Through | Tool | Layered | Quiet });

    public Size Size { get; private set; }

    public void Draw(Bitmap picture, Point at, byte alpha = 255)
    {
        IntPtr bitmap = picture.GetHbitmap(Color.FromArgb(0));
        IntPtr screen = GetDC(IntPtr.Zero), memory = CreateCompatibleDC(screen), old = SelectObject(memory, bitmap);
        try
        {
            Size size = Size = picture.Size;
            Point zero = Point.Empty;
            var blend = new Blend { Alpha = alpha, Format = 1 };
            UpdateLayeredWindow(Handle, screen, ref at, ref size, memory, ref zero, 0, ref blend, 2);
        }
        finally
        {
            SelectObject(memory, old);
            DeleteObject(bitmap);
            DeleteDC(memory);
            ReleaseDC(IntPtr.Zero, screen);
        }
        Move(at);
    }

    /// <summary>Двигает и держит поверх остальных. Чужое окно при этом не теряет ввод.</summary>
    public void Move(Point at) => SetWindowPos(Handle, new IntPtr(-1), at.X, at.Y, 0, 0, 0x1 | 0x10 | 0x40);

    public void Hide() => ShowWindow(Handle, 0);

    /// <summary>Прячет окно Тропо от снимков экрана и показывает обратно.</summary>
    public static void Secret(IntPtr window, bool on) => SetWindowDisplayAffinity(window, on ? 0x11 : 0);

    public void Dispose() => DestroyHandle();

    [StructLayout(LayoutKind.Sequential, Pack = 1)]
    struct Blend
    {
        public byte Op, Flags, Alpha, Format;
    }

    [DllImport("user32.dll")]
    static extern IntPtr GetDC(IntPtr window);
    [DllImport("user32.dll")]
    static extern int ReleaseDC(IntPtr window, IntPtr dc);
    [DllImport("gdi32.dll")]
    static extern IntPtr CreateCompatibleDC(IntPtr dc);
    [DllImport("gdi32.dll")]
    static extern bool DeleteDC(IntPtr dc);
    [DllImport("gdi32.dll")]
    static extern IntPtr SelectObject(IntPtr dc, IntPtr thing);
    [DllImport("gdi32.dll")]
    static extern bool DeleteObject(IntPtr thing);
    [DllImport("user32.dll")]
    static extern bool UpdateLayeredWindow(IntPtr window, IntPtr screen, ref Point at, ref Size size, IntPtr source, ref Point from, int key, ref Blend blend, int flags);
    [DllImport("user32.dll")]
    static extern bool SetWindowPos(IntPtr window, IntPtr after, int x, int y, int width, int height, int flags);
    [DllImport("user32.dll")]
    static extern bool ShowWindow(IntPtr window, int how);
    [DllImport("user32.dll")]
    static extern bool SetWindowDisplayAffinity(IntPtr window, int how);
}

/// <summary>Зелёный курсор Тропо, подпись рядом с ним и рамка вокруг нужного места.</summary>
sealed class Pointer : IDisposable
{
    static readonly Color ArrowInk = Color.FromArgb(0x47, 0xde, 0x99), Dark = Color.FromArgb(0x04, 0x10, 0x0a), Light = Color.FromArgb(0xde, 0xf9, 0xeb);
    static Color Mint => SystemInformation.HighContrast ? SystemColors.WindowText : ArrowInk;
    static Color Background => SystemInformation.HighContrast ? SystemColors.Window : Dark;

    readonly Layer _frame = new(), _label = new(), _arrow = new();
    string _text = "";
    float _scale;

    public Pointer(Point at)
    {
        At = at;
        Place(at);
    }

    public Point At { get; private set; }

    public void Say(string text)
    {
        _text = text;
        if (text == "")
        {
            _label.Hide();
            return;
        }
        Label();
        PutLabel(null);
    }

    public void Place(Point at)
    {
        At = at;
        float scale = Scale(at);
        if (scale != _scale)
        {
            _scale = scale;
            Arrow(0);
            if (_text != "") Label();
        }
        _arrow.Move(Tip());
        if (_text != "") PutLabel(null);
    }

    /// <summary>Убирает рамку.</summary>
    public void Clear() => _frame.Hide();

    /// <summary>На время снимка: для человека всё остаётся на месте, а в снимок не попадает.</summary>
    public void Secret(bool on)
    {
        foreach (Layer layer in new[] { _frame, _label, _arrow }) Layer.Secret(layer.Handle, on);
    }

    /// <summary>Нажатие: кольцо вокруг острия. Доля от 0 до 1, ноль убирает кольцо.</summary>
    public void Ring(double part) => Arrow(part);

    public void Outline(Rectangle box, byte alpha)
    {
        int edge = (int)(10 * _scale);
        Rectangle around = Rectangle.Inflate(box, edge, edge);
        using var picture = new Bitmap(around.Width, around.Height, PixelFormat.Format32bppPArgb);
        using (Graphics canvas = Graphics.FromImage(picture))
        {
            canvas.SmoothingMode = SmoothingMode.AntiAlias;
            float line = 3 * _scale;
            using GraphicsPath glow = Round(new RectangleF(line, line, around.Width - 2 * line, around.Height - 2 * line), 9 * _scale);
            using var soft = new Pen(Color.FromArgb(90, Mint), 2 * line);
            using var sharp = new Pen(Mint, line);
            canvas.DrawPath(soft, glow);
            canvas.DrawPath(sharp, glow);
        }
        _frame.Draw(picture, around.Location, alpha);
        _arrow.Move(Tip());
        PutLabel(around);
    }

    public void Dispose()
    {
        _frame.Dispose();
        _label.Dispose();
        _arrow.Dispose();
    }

    Point Tip() => new(At.X - (int)(20 * _scale), At.Y - (int)(20 * _scale));

    void Arrow(double ring)
    {
        int side = (int)(56 * _scale);
        using var picture = new Bitmap(side, side, PixelFormat.Format32bppPArgb);
        using (Graphics canvas = Graphics.FromImage(picture))
        {
            canvas.SmoothingMode = SmoothingMode.AntiAlias;
            canvas.ScaleTransform(_scale, _scale);
            if (ring > 0)
            {
                float radius = 5 + 13 * (float)ring;
                using var circle = new Pen(Color.FromArgb((int)(255 * (1 - ring * 0.6)), Mint), 3);
                canvas.DrawEllipse(circle, 20 - radius, 20 - radius, 2 * radius, 2 * radius);
            }
            // Остриё в точке 20;20: вокруг него нужно место под кольцо.
            PointF[] shape = { new(20, 20), new(20, 47), new(26.5f, 41), new(31, 51), new(36, 48.8f), new(31.5f, 39), new(40, 38.5f) };
            using var fill = new SolidBrush(Mint);
            using var line = new Pen(Background, 2.2f) { LineJoin = LineJoin.Round };
            canvas.FillPolygon(fill, shape);
            canvas.DrawPolygon(line, shape);
        }
        _arrow.Draw(picture, Tip());
    }

    void Label()
    {
        Rectangle area = System.Windows.Forms.Screen.FromPoint(At).WorkingArea;
        int width = Math.Max(1, Math.Min((int)(330 * _scale), area.Width - (int)(34 * _scale)));
        using var font = new Font("Segoe UI", 15 * _scale * Malysh.Win.TextScale / 100, GraphicsUnit.Pixel);
        SizeF text;
        using (var probe = new Bitmap(1, 1))
        using (Graphics ruler = Graphics.FromImage(probe)) text = ruler.MeasureString(_text, font, width);
        float pad = 10 * _scale;
        using var picture = new Bitmap((int)Math.Ceiling(text.Width + 2 * pad), (int)Math.Ceiling(text.Height + 1.4f * pad), PixelFormat.Format32bppPArgb);
        using (Graphics canvas = Graphics.FromImage(picture))
        {
            canvas.SmoothingMode = SmoothingMode.AntiAlias;
            canvas.TextRenderingHint = TextRenderingHint.AntiAliasGridFit;
            using GraphicsPath shape = Round(new RectangleF(1, 1, picture.Width - 3, picture.Height - 3), 8 * _scale);
            using var back = new SolidBrush(Background);
            using var line = new Pen(Mint, 1.5f * _scale);
            using var ink = new SolidBrush(SystemInformation.HighContrast ? SystemColors.WindowText : Light);
            canvas.FillPath(back, shape);
            canvas.DrawPath(line, shape);
            canvas.DrawString(_text, font, ink, new RectangleF(pad, 0.7f * pad, text.Width + 1, text.Height + 1));
        }
        _label.Draw(picture, new Point(-32000, -32000));
    }

    /// <summary>Подпись стоит под курсором или под рамкой, а у края экрана переходит на другую сторону.</summary>
    void PutLabel(Rectangle? around)
    {
        Rectangle area = System.Windows.Forms.Screen.FromPoint(At).WorkingArea;
        Size size = _label.Size;
        int gap = (int)(6 * _scale), x = around?.Left ?? At.X + (int)(18 * _scale), y = around?.Bottom + gap ?? At.Y + (int)(34 * _scale);
        if (y + size.Height > area.Bottom) y = (around?.Top ?? At.Y - gap) - gap - size.Height;
        x = Math.Max(area.Left + gap, Math.Min(x, area.Right - size.Width - gap));
        y = Math.Max(area.Top + gap, y);
        // Рамка вокруг целого окна: подпись внутри него, ближе к низу.
        if (around is { } box && y < box.Bottom && y + size.Height > box.Top) y = Math.Min(box.Bottom, area.Bottom) - size.Height - 4 * gap;
        _label.Move(new Point(x, Math.Max(area.Top + gap, y)));
    }

    static GraphicsPath Round(RectangleF box, float radius)
    {
        var path = new GraphicsPath();
        float d = Math.Min(2 * radius, Math.Min(box.Width, box.Height));
        path.AddArc(box.Left, box.Top, d, d, 180, 90);
        path.AddArc(box.Right - d, box.Top, d, d, 270, 90);
        path.AddArc(box.Right - d, box.Bottom - d, d, d, 0, 90);
        path.AddArc(box.Left, box.Bottom - d, d, d, 90, 90);
        path.CloseFigure();
        return path;
    }

    static float Scale(Point at) => GetDpiForMonitor(MonitorFromPoint(at, 2), 0, out int dpi, out _) == 0 ? dpi / 96f : 1;

    [DllImport("user32.dll")]
    static extern IntPtr MonitorFromPoint(Point at, int otherwise);
    [DllImport("shcore.dll")]
    static extern int GetDpiForMonitor(IntPtr monitor, int kind, out int x, out int y);
}
