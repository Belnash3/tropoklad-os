using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Runtime.InteropServices;
using System.Windows.Automation;
using System.Windows.Forms;

namespace Tropo.Terminal.Malysh;

sealed partial class Room
{
    Pane? _surface;
    readonly List<Pane> _down = new();
    readonly HashSet<IntPtr> _old = new(), _menus = new();
    bool _openedMenu;
    Live? _item;
    IntPtr _edit;

    Result EnterSurface(Surface surface)
    {
        Tick();
        List<Pane> panes = Win.Panes();
        int shell = Win.ShellProcess;
        Pane? pane = panes.Where(p => p.Process == shell && p.Program == "explorer" && !p.Through && Stol.Kind(p.Kind) == surface
            && p.Box.IntersectsWith(Screen) && (surface != Surface.Desktop || Win.Icons(p)))
            .OrderByDescending(p => p.Kind == "Shell_TrayWnd").FirstOrDefault();
        if (pane == null) return new("Не вижу рабочего стола или панели задач.", false);
        string no = Permit.Enter(pane.Exe, Win.Elevated(pane.Process));
        if (no != "") return new(no, false, human: true);
        _quietWindow = IntPtr.Zero;
        _surface = pane;
        _exe = pane.Exe;
        if (surface == Surface.Desktop)
        {
            Say("Сворачиваю окна");
            foreach (Pane p in panes)
            {
                if (p.Process == _me || !Real(p)) continue;
                Tick();
                if (Win.Minimize(p)) _down.Add(p);
            }
            Wait(450);
        }
        return new("");
    }

    void LeaveSurface()
    {
        if (_surface == null) return;
        if (_openedMenu) Win.CancelMenu(_surface);
        _surface = null;
        _edit = IntPtr.Zero;
        _exe = "";
        _openedMenu = false;
        _menus.Clear();
        _old.Clear();
        _item = null;
        Stol.Restore(_down, Win.Waiting, Win.Restore, System.Threading.Thread.Sleep);
    }

    // Не поднимаем окно: это закрыло бы меню. Окна папок тоже принадлежат explorer.exe.
    View LookSurface(Pane root)
    {
        List<Pane> panes = Win.Panes();
        Pane pane = panes.FirstOrDefault(p => p.Handle == root.Handle && p.Process == root.Process && p.Kind == root.Kind)
            ?? throw new StopException("Окно оболочки исчезло.");
        if (_edit != IntPtr.Zero && Win.Foreground != root.Handle)
            throw new StopException("При переименовании появилось другое окно. Проверь имя папки сам.");
        Surface surface = Stol.Kind(pane.Kind);
        var view = new View { Surface = surface, Window = pane.Handle, Exe = _exe, Area = Rectangle.Intersect(pane.Box, Screen),
            Title = surface == Surface.Desktop ? "Рабочий стол" : "Панель задач", Incomplete = true };
        var seen = new List<Pane>();
        _menus.Clear();
        if (_openedMenu)
            foreach (Pane p in panes)
                if (Stol.Popup(root, p, _old) && Win.Related(root, p))
                {
                    _menus.Add(p.Handle);
                    seen.Add(p);
                }
        seen.Add(pane);
        bool[] whole = { true };
        view.Things = Run(() => seen.SelectMany(p => Read(p, Rectangle.Intersect(p.Box, Screen), whole))
            .OrderByDescending(t => t.Password).ThenByDescending(t => t.Kind == "MenuItem").Take(Most).ToList());
        if (_openedMenu && !view.Things.Any(t => t.Kind == "MenuItem")) _openedMenu = false;
        return view;
    }

    static bool Background(Pane pane, Point at, AutomationElement? element)
    {
        if (element == null || element.Current.ProcessId != pane.Process || element.Current.IsPassword) return false;
        string kind = element.Current.ControlType?.ProgrammaticName.Replace("ControlType.", "") ?? "";
        return Stol.Background(Stol.Kind(pane.Kind), Win.ChildAt(at), kind);
    }

    Thing? SurfaceTarget(Point at)
    {
        _item = null;
        if (Win.At(at) is not { } pane || pane.Through || pane.Process != _surface!.Process) return null;
        if (pane.Handle == _surface.Handle && Run(() =>
        {
            try { return Background(pane, at, AutomationElement.FromPoint(new System.Windows.Point(at.X, at.Y))); }
            catch (Exception e) when (Gone(e)) { return false; }
        })) return new Thing(_exe, "Background", "", "", new Rectangle(at, new Size(1, 1)));
        if (!_openedMenu || pane.Handle != _surface.Handle && (!_menus.Contains(pane.Handle) || !Stol.Popup(_surface, pane, _old) || !Win.Related(_surface, pane))) return null;
        return _item = Run(() => Try(() =>
        {
            AutomationElement? hit = AutomationElement.FromPoint(new System.Windows.Point(at.X, at.Y));
            for (int i = 0; hit != null && i < 5; i++, hit = TreeWalker.ControlViewWalker.GetParent(hit))
            {
                if (hit.Current.ProcessId != pane.Process) break;
                if (hit.Current.ControlType == ControlType.MenuItem) return new Live(hit, _exe);
                if (hit.Current.ControlType != ControlType.Text && hit.Current.ControlType != ControlType.Image) break;
            }
            return null;
        }));
    }

    bool StillThere(Pane pane, Point at, bool right)
    {
        if (Cursor.Position != at || pane.Process != _surface!.Process) return false;
        if (right)
        {
            _old.Clear();
            foreach (Pane p in Win.Panes().Where(p => Stol.Menu(p.Kind))) _old.Add(p.Handle);
        }
        Live? item = _item;
        Thing? now = SurfaceTarget(at);
        if (Win.At(at)?.Handle != pane.Handle) return false;
        if (item != null) return !right && now is { Can: true, Password: false } && now.Box == item.Box && Permit.Same(now) == Permit.Same(item);
        if (now?.Kind != "Background" || pane.Handle != _surface.Handle) return false;
        if (!right && !Editing()) return false;
        _openedMenu = right;
        return true;
    }

    bool Editing()
    {
        var info = new FocusInfo { Size = (uint)Marshal.SizeOf(typeof(FocusInfo)) };
        return _edit != IntPtr.Zero && GetGUIThreadInfo(0, ref info) && info.Focus == _edit && GetAncestor(_edit, 2) == _surface!.Handle;
    }
}
