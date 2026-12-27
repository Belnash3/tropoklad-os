using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Automation;
using System.Windows.Forms;

namespace Tropo.Terminal;

/// <summary>Настоящий стол Windows. Кнопки ищет и нажимает через UI Automation, по точкам экрана не щёлкает, снимков не делает.</summary>
sealed class Desk : IDesk
{
    readonly Pointer _pointer;
    readonly Watch _watch;

    public Desk()
    {
        // Enter, которым отправили просьбу, ещё отпускают: ждём тишины, иначе примем его за остановку.
        for (var clock = Stopwatch.StartNew(); clock.ElapsedMilliseconds < 3000 && unchecked(Environment.TickCount - LastInput()) < 300;) Thread.Sleep(20);
        GetAsyncKeyState(Escape);
        _watch = new Watch(LastInput(), Cursor.Position);
        _pointer = new Pointer(Cursor.Position);
    }

    public Rectangle Screen => SystemInformation.VirtualScreen;

    public void Dispose() => _pointer.Dispose();

    public void Settings(string page)
    {
        _pointer.Say($"Открываю «{Text.Settings}»");
        Run(() =>
        {
            Process.Start(new ProcessStartInfo("ms-settings:" + page) { UseShellExecute = true })?.Dispose();
            return true;
        });
    }

    public Spot? Find(int seconds, params string[] ids) => Until(seconds, () =>
    {
        AutomationElement? window = Window();
        return window == null ? null : ids.Select(id => Look(window, new PropertyCondition(AutomationElement.AutomationIdProperty, id))).FirstOrDefault(s => s != null);
    });

    public Spot? Button(params string[] names) => Until(0, () => Window() is { } window ? names.Select(name => Look(window, new AndCondition(
        new PropertyCondition(AutomationElement.NameProperty, name), new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Button)))).FirstOrDefault(s => s != null) : null);

    public IReadOnlyList<Spot> Fields() => Run(() =>
    {
        AutomationElement window = Window() ?? throw new StopException($"Окно «{Text.Settings}» закрылось.");
        try { return window.FindAll(TreeScope.Descendants, new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Edit)).Cast<AutomationElement>().Select(e => (Spot)new Live(e)).ToList(); }
        catch (ElementNotAvailableException) { throw new StopException("Окно изменилось, пока я смотрел. Попроси ещё раз."); }
    });

    public bool OnTop(Spot spot) => Run(() => Ask(() => Seen(((Live)spot).Element, spot.Box) ? spot : null) != null);

    public void Press(Spot spot) => Run(() =>
    {
        AutomationElement element = ((Live)spot).Element;
        try
        {
            if (element.TryGetCurrentPattern(InvokePattern.Pattern, out object invoke)) ((InvokePattern)invoke).Invoke();
            else if (element.TryGetCurrentPattern(SelectionItemPattern.Pattern, out object select)) ((SelectionItemPattern)select).Select();
            else throw new StopException($"«{spot.Name}» не нажимается.");
        }
        catch (Exception e) when (Gone(e)) { throw new StopException($"«{spot.Name}» пропала с экрана, пока я ехал. Попроси ещё раз."); }
        return true;
    });

    public void Move(Rectangle to, string caption)
    {
        Point from = _pointer.At, end = new(to.Left + to.Width / 2, to.Top + to.Height / 2);
        _pointer.Say(caption);
        double dx = end.X - from.X, dy = end.Y - from.Y, far = Math.Sqrt(dx * dx + dy * dy);
        // Около секунды: быстрее человек не успевает понять, что происходит.
        double time = Math.Max(800, Math.Min(1300, 700 + far * 0.6)), bend = Math.Min(60, far * 0.08);
        for (var clock = Stopwatch.StartNew(); far > 2; Tick())
        {
            double t = Math.Min(1, clock.ElapsedMilliseconds / time), eased = t * t * (3 - 2 * t), side = Math.Sin(Math.PI * eased) * bend / far;
            _pointer.Place(new Point((int)(from.X + dx * eased - dy * side), (int)(from.Y + dy * eased + dx * side)));
            if (t >= 1) break;
        }
        Wait(350);
    }

    public void Tap()
    {
        for (var clock = Stopwatch.StartNew(); clock.ElapsedMilliseconds < 350; Tick()) _pointer.Ring(Math.Max(0.01, clock.ElapsedMilliseconds / 350.0));
        _pointer.Ring(0);
    }

    public void Show(Rectangle box, string caption, int seconds)
    {
        _pointer.Say(caption);
        try
        {
            for (var clock = Stopwatch.StartNew(); clock.Elapsed.TotalSeconds < seconds; Wait(60))
                _pointer.Outline(box, (byte)(190 + 65 * Math.Cos(clock.Elapsed.TotalSeconds * Math.PI)));
        }
        catch (StopException) { }   // всё уже показано: человек просто взялся за мышь
    }

    public Rectangle? Icon(string name) => Until(2, () =>
    {
        AutomationElement? icon = Icons()?.FindFirst(TreeScope.Children, new PropertyCondition(AutomationElement.NameProperty, name));
        if (icon == null) return null;
        var spot = new Live(icon);
        return spot.Box.Width > 0 && Seen(icon, spot.Box) ? spot : null;
    })?.Box;

    public Rectangle? Start()
    {
        IntPtr button = FindWindowEx(FindWindow("Shell_TrayWnd", null), IntPtr.Zero, "Start", null);
        return button != IntPtr.Zero && IsWindowVisible(button) && GetWindowRect(button, out Box box) && box.Right > box.Left ? box.Rectangle : null;
    }

    public Rectangle? Launch(string shortcut, int seconds)
    {
        HashSet<IntPtr> before = new(Windows());
        DateTime start = DateTime.Now.AddSeconds(-1);
        return Run(() =>
        {
            Process.Start(new ProcessStartInfo(shortcut) { UseShellExecute = true })?.Dispose();
            for (var clock = Stopwatch.StartNew(); clock.Elapsed.TotalSeconds < seconds; Thread.Sleep(200))
            {
                // Чужое окно могло всплыть само. Берём только окно программы, которая запустилась после нас.
                IntPtr window = Windows().FirstOrDefault(w => !before.Contains(w) && Fresh(w, start));
                if (window == IntPtr.Zero) continue;
                Thread.Sleep(900);   // первые мгновения окно ещё меняет размер
                if (Bounds(window) is { } box) return box;
            }
            return (Rectangle?)null;
        });
    }

    /// <summary>Смотрит снова и снова, пока не увидит или не выйдет время.</summary>
    Spot? Until(int seconds, Func<Spot?> look) => Run(() =>
    {
        for (var clock = Stopwatch.StartNew(); ; Thread.Sleep(150))
        {
            Spot? spot = Ask(look);
            if (spot != null || clock.Elapsed.TotalSeconds >= seconds) return spot;
        }
    });

    /// <summary>Делает долгое дело в стороне, а сам в это время следит за человеком.</summary>
    T Run<T>(Func<T> work)
    {
        Tick();   // тронули мышь перед самым нажатием: дело даже не начинаем
        Task<T> task = Task.Run(work);
        while (!task.IsCompleted) Tick();
        return task.GetAwaiter().GetResult();
    }

    void Wait(int milliseconds)
    {
        for (var clock = Stopwatch.StartNew(); clock.ElapsedMilliseconds < milliseconds;) Tick();
    }

    void Tick()
    {
        Application.DoEvents();
        Thread.Sleep(10);
        if (_watch.Touched(LastInput(), Cursor.Position))
            throw new StopException((GetAsyncKeyState(Escape) & 0x8001) != 0 ? "Остановился: ты нажал Esc." : "Остановился: ты взялся за мышь или клавиши. Дальше ты сам. Показать заново: повтори просьбу.");
        // Вопрос о правах Windows показывает на отдельном столе, туда программам нельзя.
        IntPtr desktop = OpenInputDesktop(0, false, 1);
        if (desktop == IntPtr.Zero) throw new StopException("Windows сама что-то спрашивает. Ответь ей, я туда не лезу.");
        CloseDesktop(desktop);
    }

    static int LastInput()
    {
        var last = new Input { Size = Marshal.SizeOf(typeof(Input)) };
        return GetLastInputInfo(ref last) ? last.Time : 0;
    }

    static bool Gone(Exception e) => e is ElementNotAvailableException or ElementNotEnabledException or COMException or InvalidOperationException or TimeoutException or Win32Exception;

    /// <summary>Окно могло закрыться посреди вопроса: это «не нашёл», а не поломка.</summary>
    static Spot? Ask(Func<Spot?> look)
    {
        try { return look(); }
        catch (Exception e) when (Gone(e) || e is ArgumentException) { return null; }
    }

    static Spot? Look(AutomationElement window, Condition what)
    {
        AutomationElement? found = window.FindFirst(TreeScope.Descendants, what);
        if (found == null) return null;
        var spot = new Live(found);
        if (spot.Box.Width > 0 && !found.Current.IsOffscreen) return spot;
        if (found.TryGetCurrentPattern(ScrollItemPattern.Pattern, out object scroll)) ((ScrollItemPattern)scroll).ScrollIntoView();
        return null;   // доехало ли до экрана, увидим на следующем заходе
    }

    /// <summary>Окно настроек Windows: по программе, а не по заголовку, его может подделать кто угодно.</summary>
    static AutomationElement? Window()
    {
        foreach (AutomationElement frame in AutomationElement.RootElement.FindAll(TreeScope.Children, new PropertyCondition(AutomationElement.ClassNameProperty, "ApplicationFrameWindow")))
        {
            AutomationElement? inner = frame.FindFirst(TreeScope.Children, new PropertyCondition(AutomationElement.ClassNameProperty, "Windows.UI.Core.CoreWindow"));
            if (inner != null && Owner(inner.Current.ProcessId).Equals(Permit.Settings, StringComparison.OrdinalIgnoreCase)) return inner;
        }
        return null;
    }

    static AutomationElement? Icons()
    {
        IntPtr view = FindWindowEx(FindWindow("Progman", null), IntPtr.Zero, "SHELLDLL_DefView", null);
        // С живыми обоями Windows переносит значки в соседнее окно.
        for (IntPtr worker = IntPtr.Zero; view == IntPtr.Zero && (worker = FindWindowEx(IntPtr.Zero, worker, "WorkerW", null)) != IntPtr.Zero;) view = FindWindowEx(worker, IntPtr.Zero, "SHELLDLL_DefView", null);
        IntPtr list = FindWindowEx(view, IntPtr.Zero, "SysListView32", null);
        return list == IntPtr.Zero ? null : AutomationElement.FromHandle(list);
    }

    static bool Seen(AutomationElement element, Rectangle box)
    {
        AutomationElement? top = AutomationElement.FromPoint(new System.Windows.Point(box.Left + box.Width / 2.0, box.Top + box.Height / 2.0));
        for (int step = 0; top != null && step < 8; step++)
        {
            if (Automation.Compare(top, element)) return true;
            top = TreeWalker.RawViewWalker.GetParent(top);
        }
        return false;
    }

    static string Owner(int process)
    {
        IntPtr handle = OpenProcess(0x1000, false, process);
        if (handle == IntPtr.Zero) return "";
        try
        {
            var path = new StringBuilder(1024);
            int size = path.Capacity;
            return QueryFullProcessImageName(handle, 0, path, ref size) ? path.ToString() : "";
        }
        finally { CloseHandle(handle); }
    }

    static List<IntPtr> Windows()
    {
        var found = new List<IntPtr>();
        EnumWindows((window, _) =>
        {
            if (IsWindowVisible(window) && GetWindowTextLength(window) > 0) found.Add(window);
            return true;
        }, IntPtr.Zero);
        return found;
    }

    static bool Fresh(IntPtr window, DateTime start)
    {
        if (Bounds(window) is not { Width: > 150, Height: > 80 }) return false;
        GetWindowThreadProcessId(window, out int id);
        try
        {
            using Process process = Process.GetProcessById(id);
            return process.StartTime >= start;
        }
        catch (Exception e) when (e is Win32Exception or InvalidOperationException or ArgumentException) { return false; }
    }

    static Rectangle? Bounds(IntPtr window) => DwmGetWindowAttribute(window, 9, out Box box, Marshal.SizeOf(typeof(Box))) == 0 && box.Right > box.Left ? box.Rectangle : null;

    sealed class Live : Spot
    {
        public Live(AutomationElement element) : this(element, element.Current) { }

        Live(AutomationElement element, AutomationElement.AutomationElementInformation now)
            : base(Owner(now.ProcessId), now.ControlType.ProgrammaticName.Replace("ControlType.", ""), now.AutomationId ?? "", now.Name ?? "", Whole(now.BoundingRectangle), now.IsPassword)
            => Element = element;

        public AutomationElement Element { get; }

        static Rectangle Whole(System.Windows.Rect box) => box.IsEmpty || double.IsInfinity(box.Width) ? Rectangle.Empty : new((int)box.X, (int)box.Y, (int)box.Width, (int)box.Height);
    }

    const int Escape = 0x1B;

    [StructLayout(LayoutKind.Sequential)]
    struct Input
    {
        public int Size, Time;
    }

    [StructLayout(LayoutKind.Sequential)]
    struct Box
    {
        public int Left, Top, Right, Bottom;
        public Rectangle Rectangle => Rectangle.FromLTRB(Left, Top, Right, Bottom);
    }

    delegate bool Each(IntPtr window, IntPtr data);

    [DllImport("user32.dll")]
    static extern bool GetLastInputInfo(ref Input last);
    [DllImport("user32.dll")]
    static extern short GetAsyncKeyState(int key);
    [DllImport("user32.dll")]
    static extern IntPtr OpenInputDesktop(int flags, bool inherit, int access);
    [DllImport("user32.dll")]
    static extern bool CloseDesktop(IntPtr desktop);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern IntPtr FindWindow(string kind, string? title);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern IntPtr FindWindowEx(IntPtr parent, IntPtr after, string kind, string? title);
    [DllImport("user32.dll")]
    static extern bool IsWindowVisible(IntPtr window);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    static extern int GetWindowTextLength(IntPtr window);
    [DllImport("user32.dll")]
    static extern bool GetWindowRect(IntPtr window, out Box box);
    [DllImport("user32.dll")]
    static extern bool EnumWindows(Each each, IntPtr data);
    [DllImport("user32.dll")]
    static extern int GetWindowThreadProcessId(IntPtr window, out int process);
    [DllImport("dwmapi.dll")]
    static extern int DwmGetWindowAttribute(IntPtr window, int what, out Box box, int size);
    [DllImport("kernel32.dll")]
    static extern IntPtr OpenProcess(int access, bool inherit, int process);
    [DllImport("kernel32.dll")]
    static extern bool CloseHandle(IntPtr handle);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
    static extern bool QueryFullProcessImageName(IntPtr process, int flags, StringBuilder path, ref int size);
}
