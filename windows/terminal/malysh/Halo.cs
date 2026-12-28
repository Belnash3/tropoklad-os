using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Linq;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace Tropo.Terminal.Malysh;

/// <summary>Рамка живёт в потоке окна малыша. Таймер работает, только пока её видно.</summary>
internal sealed class Halo : IDisposable
{
    const string Changed = "Окно изменилось. Спроси ещё раз.";

    readonly int _me;
    readonly Timer _timer = new() { Interval = 100 };
    readonly Stopwatch _clock = new();

    Pointer? _pointer;
    Pane[] _windows = new Pane[0];
    Thing? _thing;
    Rectangle _box, _shown;
    Task<Rectangle?>? _check;
    long _started;
    int _ticks;
    bool _disposed;

    public Halo(int me)
    {
        _me = me;
        _timer.Tick += Tick;
    }

    public bool Shown => _thing != null;

    internal static bool Fit(Rectangle box, IReadOnlyList<Rectangle> screens, out Rectangle shown)
    {
        shown = Rectangle.Empty;
        if (box.Width <= 0 || box.Height <= 0) return false;
        long most = 0;
        foreach (Rectangle screen in screens)
        {
            Rectangle part = Rectangle.Intersect(box, screen);
            long area = (long)part.Width * part.Height;
            if (area <= most) continue;
            most = area;
            shown = part;
        }
        return shown.Width >= 12 && shown.Height >= 12 && most * 2 >= (long)box.Width * box.Height;
    }

    internal static bool Stay(bool clicked, long milliseconds, IReadOnlyList<Pane> before,
        IReadOnlyList<Pane> now, Rectangle box, Rectangle? place)
    {
        if (clicked || milliseconds >= 20000 || place != box || before.Count == 0 || before.Count != now.Count) return false;
        for (int i = 0; i < before.Count; i++)
        {
            Pane old = before[i], fresh = now[i];
            if (old.Handle != fresh.Handle || old.Process != fresh.Process ||
                old.FrameProcess != fresh.FrameProcess || old.Box != fresh.Box ||
                !string.Equals(old.Exe, fresh.Exe, StringComparison.OrdinalIgnoreCase)) return false;
        }
        return true;
    }

    /// <summary>Щелчок пройдёт сквозь рамку в то, что лежит под ней. Там должна быть сама кнопка, а не малыш и не чужое окно.</summary>
    internal static string Covered(Pane? top, IReadOnlyList<Pane> windows, int me) =>
        top != null && windows.Any(w => w.Handle == top.Handle) ? ""
        : top?.Process == me ? "Эту кнопку закрываю я. Отодвинь меня и спроси ещё раз."
        : "Эту кнопку закрывает другое окно. Отодвинь его и спроси ещё раз.";

    static Point Middle(Rectangle box) => new(box.Left + box.Width / 2, box.Top + box.Height / 2);

    static Rectangle[] Screens() => System.Windows.Forms.Screen.AllScreens.Select(s => s.Bounds).ToArray();

    // Левая, правая, средняя и две боковые кнопки мыши.
    // Проверяем все пять, чтобы у следующей рамки не остался след щелчка.
    internal static bool Clicked(Func<byte, bool> pressed) =>
        pressed(1) | pressed(2) | pressed(4) | pressed(5) | pressed(6);

    static bool MouseClicked() => Clicked(key => Win.Pressed(key));

    public string Show(View view, Thing thing, Rectangle box, string text)
    {
        if (_disposed) return "Малыш уже закрывается.";
        Hide();

        string why = Room.Barrier(Win.Locked, Win.FullScreen);
        if (why != "") return why;

        Pane[] windows = view.Panes;
        if (windows.Length == 0 || windows[0].Handle != view.Window || box != thing.Box) return Changed;
        if (!Fit(box, Screens(), out Rectangle shown)) return "Кнопку почти не видно. Прокрути окно и спроси ещё раз.";

        Point centre = Middle(shown);
        why = Covered(Win.At(centre), windows, _me);
        if (why != "") return why;
        _pointer ??= new Pointer(centre, hand: false);
        _pointer.Place(centre);

        // Сбрасываем след от щелчка, которым человек отправил вопрос.
        MouseClicked();

        if (!Stay(false, 0, windows, Room.Windows(Win.Panes(), _me), box, thing.Box)) return Changed;

        _windows = windows;
        _thing = thing;
        _box = box;
        _shown = shown;
        _ticks = 0;
        _clock.Restart();
        try
        {
            _pointer.Say(text);
            // Окно или список вокруг кнопки закрыть подписью не страшно, соседнюю кнопку нельзя.
            _pointer.Outline(shown, 255, view.Things.Select(t => t.Box).Where(b => !b.Contains(box)).ToList());
            _timer.Start();
            return "";
        }
        catch
        {
            Hide();
            throw;
        }
    }

    void Tick(object? sender, EventArgs e)
    {
        if (_thing is not { } thing)
        {
            Hide();
            return;
        }

        bool clicked = MouseClicked();
        long elapsed = _clock.ElapsedMilliseconds;
        if (clicked || elapsed >= 20000 || Win.Locked || Win.FullScreen)
        {
            Hide();
            return;
        }

        Rectangle? place = _box;
        if (_check is { } check)
        {
            if (check.IsCompleted)
            {
                _check = null;
                if (check.IsFaulted)
                {
                    _ = check.Exception;
                    Hide();
                    return;
                }
                place = check.IsCanceled ? null : check.Result;
            }
            else if (elapsed - _started >= 1200)
            {
                // Программа перестала отвечать. Старой рамке уже нельзя доверять.
                Hide();
                return;
            }
        }

        if (!Stay(clicked, elapsed, _windows, Room.Windows(Win.Panes(), _me), _box, place) ||
            !Fit(_box, Screens(), out Rectangle shown) || shown != _shown ||
            Covered(Win.At(Middle(shown)), _windows, _me) != "")
        {
            Hide();
            return;
        }

        if (++_ticks % 3 == 0 && _check == null)
        {
            _started = elapsed;
            _check = Task.Run(() => Room.Where(thing));
        }
    }

    public void Hide()
    {
        if (_disposed) return;
        _timer.Stop();
        _clock.Reset();
        _thing = null;
        _windows = new Pane[0];
        _check = null;
        _ticks = 0;
        _pointer?.Clear();
        _pointer?.Say("");
    }

    public void Dispose()
    {
        if (_disposed) return;
        Hide();
        _disposed = true;
        _timer.Tick -= Tick;
        _timer.Dispose();
        _pointer?.Dispose();
        _pointer = null;
    }
}
