using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;

namespace Tropo.Terminal.Malysh;

internal enum Surface { Window, Desktop, Taskbar }
internal enum Step { Start, Menu, Submenu, Folder, Typed, Accepted }

static class Stol
{
    public static Surface Find(string name) => name.Trim().ToLowerInvariant() switch
    {
        "desktop" or "рабочий стол" => Surface.Desktop,
        "taskbar" or "панель задач" => Surface.Taskbar,
        _ => Surface.Window,
    };

    public static Surface Kind(string kind) => kind switch
    {
        "Progman" or "WorkerW" => Surface.Desktop,
        "Shell_TrayWnd" or "Shell_SecondaryTrayWnd" => Surface.Taskbar,
        _ => Surface.Window,
    };

    public static bool Menu(string kind) => kind is "#32768" or "Microsoft.UI.Content.PopupWindowSiteBridge" or "Windows.UI.Core.CoreWindow" or "Xaml_WindowedPopupClass" or "XamlExplorerHostIslandWindow";

    public static bool Popup(Pane root, Pane pane, HashSet<IntPtr> old) => !pane.Through && pane.Process == root.Process
        && pane.Handle != root.Handle && Menu(pane.Kind) && !old.Contains(pane.Handle);

    public static bool Background(Surface surface, string child, string kind) => surface switch
    {
        Surface.Desktop => child == "SysListView32" && kind == "List",
        Surface.Taskbar => child is "MSTaskListWClass" or "MSTaskSwWClass" or "Shell_TrayWnd" or "Shell_SecondaryTrayWnd"
            && kind is "ToolBar" or "Pane" or "List",
        _ => false,
    };

    // Esc может прийти раньше, чем окна обработают ShowWindowAsync. Ждём все сразу.
    public static void Restore(List<Pane> down, Func<Pane, bool> waiting, Action<Pane> restore, Action<int> sleep)
    {
        for (int i = 0; i < 20 && down.Any(waiting); i++) sleep(25);
        for (int i = down.Count - 1; i >= 0; i--) restore(down[i]);
        down.Clear();
    }

    static string Label(string name) => name.Replace("&", "").Trim().ToLowerInvariant();
    public static bool HideSearch(string name) => Label(name) is "скрыто" or "hidden";

    public static bool Allowed(View view, Thing item)
    {
        if (item.Kind != "MenuItem" || !item.Can || item.Password || item.Program != view.Exe) return false;
        string name = Label(item.Name);
        return (view.Surface, view.Step) switch
        {
            (Surface.Desktop, Step.Menu) => name is "создать" or "new",
            (Surface.Desktop, Step.Submenu) => name is "папку" or "папка" or "folder",
            (Surface.Taskbar, Step.Menu) => name is "поиск" or "search",
            (Surface.Taskbar, Step.Submenu) => HideSearch(item.Name),
            _ => false,
        };
    }

    public static bool Hidden(View view, Thing t) => view.Surface == Surface.Taskbar && view.Step == Step.Submenu && Allowed(view, t) && t.On && !t.Off;

    static IEnumerable<int> Centers(int size, int spacing)
    {
        int center = size / 2;
        if (center < 6) yield break;
        yield return center;
        for (int d = spacing; d <= center - 6; d += spacing)
        {
            yield return center + d;
            yield return center - d;
        }
    }

    // От середины к краям, в том числе на вертикальной панели и втором экране.
    public static IEnumerable<Point> Points(Rectangle area, List<Thing> things)
    {
        bool wide = area.Width >= area.Height;
        int length = wide ? area.Width : area.Height, width = wide ? area.Height : area.Width;
        var busy = things.Select(t => Rectangle.Inflate(t.Box, 4, 4)).ToList();
        foreach (int y in Centers(width, 48))
            foreach (int x in Centers(length, 24))
            {
                var at = new Point(area.Left + (wide ? x : y), area.Top + (wide ? y : x));
                if (!busy.Any(b => b.Contains(at))) yield return at;
            }
    }
}
