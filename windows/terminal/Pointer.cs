using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Drawing.Text;
using System.Linq;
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

    readonly Layer _frame = new(), _label = new();
    readonly Layer? _arrow;
    string _text = "";
    float _scale;

    public Pointer(Point at, bool hand = true)
    {
        if (hand) _arrow = new Layer();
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
            if (_arrow != null) Arrow(0);
            if (_text != "") Label();
        }
        _arrow?.Move(Tip());
        if (_text != "") PutLabel(null);
    }

    /// <summary>Убирает рамку.</summary>
    public void Clear() => _frame.Hide();

    /// <summary>На время снимка: для человека всё остаётся на месте, а в снимок не попадает.</summary>
    public void Secret(bool on)
    {
        Layer.Secret(_frame.Handle, on);
        Layer.Secret(_label.Handle, on);
        if (_arrow != null) Layer.Secret(_arrow.Handle, on);
    }

    /// <summary>Нажатие: кольцо вокруг острия. Доля от 0 до 1, ноль убирает кольцо.</summary>
    public void Ring(double part) => Arrow(part);

    /// <param name="busy">Что подпись не должна закрыть: соседние кнопки и надписи.</param>
    public void Outline(Rectangle box, byte alpha, IReadOnlyList<Rectangle>? busy = null)
    {
        using Bitmap picture = Frame(box, _scale, busy, out Rectangle around);
        _frame.Draw(picture, around.Location, alpha);
        _arrow?.Move(Tip());
        PutLabel(around, busy);
    }

    /// <summary>
    /// Рамка со свечением. Сосед ближе, чем ей нужно: с этой стороны она прижимается к кнопке, без свечения, но не тоньше двух точек.
    /// Соседа вплотную не закрываем и тогда: линия ложится на край самой кнопки.
    /// </summary>
    internal static Bitmap Frame(Rectangle box, float scale, IReadOnlyList<Rectangle>? busy, out Rectangle around)
    {
        int edge = (int)(10 * scale);
        int[] room = { edge, edge, edge, edge };   // слева, сверху, справа, снизу
        foreach (Rectangle near in busy ?? Array.Empty<Rectangle>())
        {
            int[] gaps = { box.Left - near.Right, box.Top - near.Bottom, near.Left - box.Right, near.Top - box.Bottom };
            int side = Array.IndexOf(gaps, gaps.Max());
            // Меньше нуля со всех сторон: это надпись внутри самой кнопки.
            if (gaps[side] >= 0) room[side] = Math.Min(room[side], gaps[side]);
        }
        around = Rectangle.FromLTRB(box.Left - room[0], box.Top - room[1], box.Right + room[2], box.Bottom + room[3]);

        // Для каждой стороны: где линия начинается и кончается, считая от края кнопки.
        (float In, float Out) Line(int side)
        {
            if (room[side] == edge) return (5.5f * scale, 8.5f * scale);
            int thick = Math.Max(2, Math.Min((int)(3 * scale), room[side] - 2)), start = room[side] >= 2 ? (room[side] - thick) / 2 : room[side] - 2;
            return (start, start + thick);
        }
        (float In, float Out) Glow(int side) => room[side] == edge ? (4 * scale, 10 * scale) : Line(side);

        var picture = new Bitmap(around.Width, around.Height, PixelFormat.Format32bppPArgb);
        using Graphics canvas = Graphics.FromImage(picture);
        canvas.SmoothingMode = SmoothingMode.AntiAlias;
        canvas.PixelOffsetMode = PixelOffsetMode.Half;
        canvas.TranslateTransform(room[0], room[1]);
        void Ring(Func<int, (float In, float Out)> at, Color color)
        {
            using var ring = new GraphicsPath();
            void Loop(Func<int, float> far, float more)
            {
                RectangleF place = RectangleF.FromLTRB(-far(0), -far(1), box.Width + far(2), box.Height + far(3));
                ring.StartFigure();
                for (int corner = 0; corner < 4; corner++)
                {
                    // Чем ближе линия к кнопке, тем острее угол: иначе скругление ляжет на саму кнопку.
                    (float In, float Out) one = at(corner), two = at((corner + 1) % 4);
                    float thick = Math.Min(one.Out - one.In, two.Out - two.In);
                    float round = Math.Max(1, Math.Min(9 * scale - thick / 2, 3.4f * Math.Min(one.In, two.In))) + more * thick;
                    float d = Math.Min(2 * round, Math.Min(place.Width, place.Height));
                    ring.AddArc(corner is 0 or 3 ? place.Left : place.Right - d, corner < 2 ? place.Top : place.Bottom - d, d, d, 180 + 90 * corner, 90);
                }
                ring.CloseFigure();
            }
            Loop(s => at(s).Out, 1);
            Loop(s => at(s).In, 0);   // общая часть двух фигур остаётся пустой
            using var fill = new SolidBrush(color);
            canvas.FillPath(fill, ring);
        }
        Ring(Glow, Color.FromArgb(90, Mint));
        Ring(Line, Mint);
        return picture;
    }

    public void Dispose()
    {
        _frame.Dispose();
        _label.Dispose();
        _arrow?.Dispose();
    }

    Point Tip() => new(At.X - (int)(20 * _scale), At.Y - (int)(20 * _scale));

    void Arrow(double ring)
    {
        if (_arrow == null) return;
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
    void PutLabel(Rectangle? around, IReadOnlyList<Rectangle>? busy = null)
    {
        Rectangle area = System.Windows.Forms.Screen.FromPoint(At).WorkingArea;
        Size size = _label.Size;
        if (around is { } target && busy != null && Free(target, size, area, (int)(6 * _scale), busy) is { } free)
        {
            _label.Move(free);
            return;
        }
        int gap = (int)(6 * _scale), x = around?.Left ?? At.X + (int)(18 * _scale), y = around?.Bottom + gap ?? At.Y + (int)(34 * _scale);
        if (y + size.Height > area.Bottom) y = (around?.Top ?? At.Y - gap) - gap - size.Height;
        x = Math.Max(area.Left + gap, Math.Min(x, area.Right - size.Width - gap));
        y = Math.Max(area.Top + gap, y);
        // Рамка вокруг целого окна: подпись внутри него, ближе к низу.
        if (around is { } box && y < box.Bottom && y + size.Height > box.Top) y = Math.Min(box.Bottom, area.Bottom) - size.Height - 4 * gap;
        _label.Move(new Point(x, Math.Max(area.Top + gap, y)));
    }

    /// <summary>Место для подписи рядом с рамкой, где она никого не закрывает: снизу, сверху, сбоку, потом чуть дальше. Нет такого: null.</summary>
    internal static Point? Free(Rectangle around, Size label, Rectangle area, int gap, IReadOnlyList<Rectangle> busy)
    {
        int below = around.Bottom + gap, above = around.Top - gap - label.Height, right = around.Right - label.Width, middle = around.Top + (around.Height - label.Height) / 2;
        foreach (Point at in new Point[] { new(around.Left, below), new(right, below), new(around.Left, above), new(right, above), new(around.Right + gap, middle), new(around.Left - gap - label.Width, middle) })
        {
            var place = new Rectangle(at, label);
            if (area.Contains(place) && !busy.Any(b => b.IntersectsWith(place))) return at;
        }

        // Вплотную тесно: отходим за ближайших соседей, но так, чтобы подпись ещё читалась вместе с рамкой.
        int reach = 20 * gap;
        List<Rectangle> near = busy.Where(b => Away(around, b) <= reach + label.Height).OrderBy(b => Away(around, b)).Take(60).ToList();
        int[] across = near.SelectMany(b => new[] { b.Right + gap, b.Left - gap - label.Width }).Concat(new[] { around.Left, right, around.Right + gap, around.Left - gap - label.Width }).Distinct().ToArray();
        int[] down = near.SelectMany(b => new[] { b.Bottom + gap, b.Top - gap - label.Height }).Concat(new[] { below, above, middle }).Distinct().ToArray();
        return (from x in across
                from y in down
                let place = new Rectangle(new Point(x, y), label)
                let away = Away(around, place)
                where away > 0 && away <= reach && area.Contains(place) && !busy.Any(b => b.IntersectsWith(place))
                orderby away, Math.Abs(x - around.Left)
                select (Point?)place.Location).FirstOrDefault();
    }

    /// <summary>Просвет между двумя местами. Ноль: касаются или перекрываются.</summary>
    static int Away(Rectangle one, Rectangle two) =>
        Math.Max(0, Math.Max(two.Left - one.Right, one.Left - two.Right)) + Math.Max(0, Math.Max(two.Top - one.Bottom, one.Top - two.Bottom));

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
