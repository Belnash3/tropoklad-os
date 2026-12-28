using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Linq;
using System.Threading;
using System.Windows.Automation;
using System.Windows.Forms;

namespace Tropo.Terminal.Malysh;

sealed partial class Room
{
    static int _checkingPlace;

    internal static string Barrier(bool locked, bool fullScreen)
    {
        if (locked) return "Сначала разблокируй компьютер.";
        if (fullScreen) return "Выйди из полноэкранного режима, тогда покажу.";
        return "";
    }

    internal static Pane[] Windows(List<Pane> panes, int me)
    {
        List<Pane> large = panes.Where(p => p.Process != me && Real(p) && p.Box.Width > 150 && p.Box.Height > 80).ToList();
        // Плеер в уголке всегда выше окна, в котором человек работает.
        Pane? main = large.FirstOrDefault(p => !p.Top) ?? large.FirstOrDefault();
        if (main == null) return new Pane[0];

        // Первым всегда идёт главное окно, за ним его списки сверху вниз.
        return new[] { main }.Concat(panes.TakeWhile(p => p.Handle != main.Handle)
            .Where(p => p.Process == main.Process && !p.Through &&
                (Real(p) || p.Program == "explorer" && Stol.Menu(p.Kind) && Win.SameThread(main, p)))
            .Take(3)).ToArray();
    }

    internal static Glance Glance(int me)
    {
        try
        {
            string why = Barrier(Win.Locked, Win.FullScreen);
            if (why != "") return new Glance { Why = why };
            return ReadGlance(Windows(Win.Panes(), me));
        }
        catch (Exception e) when (Gone(e))
        {
            return new Glance { Why = "Не смог прочитать окно. Спроси ещё раз." };
        }
    }

    static Glance ReadGlance(Pane[] panes)
    {
        if (panes.Length == 0) return new Glance { Why = "Открой нужную программу и спроси ещё раз." };

        Pane main = panes[0];
        // Выпавшие списки того же процесса, поэтому хватает одной проверки, и она до чтения первой надписи.
        string why = Permit.Enter(main.Exe, Win.Elevated(main.Process));
        if (why != "") return new Glance { Why = why };

        Rectangle area = Rectangle.Intersect(panes.Select(p => p.Box).Aggregate(Rectangle.Union), SystemInformation.VirtualScreen);
        if (area.Width <= 0 || area.Height <= 0) return new Glance { Why = "Окно за краем экрана." };

        bool[] whole = { true };
        var view = new View
        {
            Window = main.Handle,
            Exe = main.Exe,
            Title = main.Title,
            Area = area,
            Panes = panes,
            Things = panes.Skip(1).Append(main).SelectMany(p => Read(p, area, whole))
                .OrderBy(t => t.Password ? 0 : 1).Take(Most).ToList(),
        };
        view.Incomplete = !whole[0] || view.Things.Count >= Most || panes.Length > 1;

        if (!whole[0]) return new Glance { Why = "Не смог прочитать окно целиком. Спроси ещё раз." };
        if (view.Things.Any(t => t.Password)) return new Glance { Why = "Вижу поле для пароля. Здесь не подсказываю." };

        return new Glance { View = view };
    }

    internal static Rectangle? Where(Thing thing)
    {
        if (thing is not Live live) return null;
        // Предыдущая проверка могла ещё не вернуться из закрывающейся программы.
        if (Interlocked.CompareExchange(ref _checkingPlace, 1, 0) != 0) return null;
        try
        {
            AutomationElement.AutomationElementInformation now = live.Element.Current;
            if (now.IsOffscreen || !now.IsEnabled || now.IsPassword ||
                (now.Name ?? "") != thing.Name ||
                (now.ControlType?.ProgrammaticName ?? "").Replace("ControlType.", "") != thing.Kind) return null;

            System.Windows.Rect box = now.BoundingRectangle;
            if (box.IsEmpty || double.IsInfinity(box.Width) || double.IsInfinity(box.Height) ||
                box.Width <= 1 || box.Height <= 1) return null;

            var at = new Rectangle((int)box.X, (int)box.Y, (int)box.Width, (int)box.Height);
            return at.IntersectsWith(SystemInformation.VirtualScreen) ? at : null;
        }
        catch (Exception e) when (Gone(e)) { return null; }
        finally { Interlocked.Exchange(ref _checkingPlace, 0); }
    }

    internal static Glance OpenPage(Section page, int me)
    {
        try
        {
            string why = Barrier(Win.Locked, Win.FullScreen);
            if (why != "") return new Glance { Why = why };

            Process.Start(new ProcessStartInfo("ms-settings:" + page.Address) { UseShellExecute = true })?.Dispose();
            var clock = Stopwatch.StartNew();
            string last = "";
            Thread.Sleep(700);

            while (clock.ElapsedMilliseconds < 10000)
            {
                why = Barrier(Win.Locked, Win.FullScreen);
                if (why != "") return new Glance { Why = why };

                Pane[] panes = Windows(Win.Panes(), me);
                if (panes.Length > 0 && Permit.Tuner(panes[0].Exe))
                {
                    // В Windows 10 сначала появляется список, потом сама страница.
                    if (Environment.OSVersion.Version.Build < 22000 && clock.ElapsedMilliseconds < 5700)
                    {
                        var home = new PropertyCondition(AutomationElement.AutomationIdProperty, Hands.Home);
                        try
                        {
                            if (AutomationElement.FromHandle(panes[0].Handle).FindFirst(TreeScope.Descendants, home) == null)
                            {
                                Thread.Sleep(150);
                                continue;
                            }
                        }
                        catch (Exception e) when (Gone(e))
                        {
                            Thread.Sleep(150);
                            continue;
                        }
                    }

                    Glance glance = ReadGlance(panes);
                    if (glance.View is not { } view) return glance;
                    // Страница появляется по частям: верим ей, когда два взгляда подряд одинаковы.
                    string now = string.Join("\n", view.Things.Select(t => t.Name + t.Box));
                    if (now != last && clock.ElapsedMilliseconds < 6000)
                    {
                        last = now;
                        Thread.Sleep(400);
                        continue;
                    }
                    view.Grave = page.Grave;
                    return glance;
                }
                Thread.Sleep(150);
            }
        }
        catch (Exception e) when (Gone(e))
        {
            return new Glance { Why = "Не смог открыть настройки." };
        }
        return new Glance { Why = "Окно настроек не открылось." };
    }
}
