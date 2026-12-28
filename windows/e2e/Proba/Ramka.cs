using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using Tropo.Terminal;
using Tropo.Terminal.Malysh;
using View = Tropo.Terminal.Malysh.View;
using Screen = System.Windows.Forms.Screen;

namespace Proba;

/// <summary>
/// Рамка «Нажми вот здесь» на настоящем окне: видна ли она вокруг кнопки, проходит ли щелчок, вовремя ли исчезает.
/// Запуск: Proba.exe --ramka. Двигает мышь и открывает «Параметры», поэтому только для проверочной машины.
/// Повтори на каждом масштабе: на первых строках проба пишет экраны и масштаб, на которых шла.
/// </summary>
static class Ramka
{
    [DllImport("user32.dll")]
    static extern bool SetWindowPos(IntPtr window, IntPtr after, int x, int y, int width, int height, uint flags);
    [DllImport("user32.dll")]
    static extern int GetDpiForWindow(IntPtr window);

    /// <summary>Глаза малыша без самого малыша: тот же взгляд, та же рамка.</summary>
    sealed class Eyes : IHere, IDisposable
    {
        readonly Form _pet = new();
        readonly int _me = Process.GetCurrentProcess().Id;
        public readonly Halo Halo;
        public Rectangle Box;
        public string Name = "";

        public Eyes() { _ = _pet.Handle; Halo = new Halo(_me); }

        public Glance Look() => Room.Glance(_me);
        public Glance Open(Section page) => Room.OpenPage(page, _me);
        public Rectangle? Again(View view, Thing thing) => Room.Where(thing);
        public string Show(View view, Thing thing, string text) => (string)_pet.Invoke(new Func<string>(() => { (Box, Name) = (thing.Box, thing.Name); return Halo.Show(view, thing, thing.Box, text); }));
        public bool Shown => (bool)_pet.Invoke(new Func<bool>(() => Halo.Shown));
        public void Hide() => _pet.Invoke(new Action(Halo.Hide));
        public Rectangle Screen => SystemInformation.VirtualScreen;
        public void Dispose() { Halo.Dispose(); _pet.Dispose(); }
    }

    static int _count, _failed;

    public static int Run()
    {
        if (!Environment.UserInteractive || Win.Locked) { Console.Error.WriteLine("Нужен открытый рабочий стол Windows"); return 1; }
        foreach (Screen screen in Screen.AllScreens) Console.WriteLine($"Экран {screen.Bounds}{(screen.Primary ? ", главный" : "")}");

        foreach (Screen screen in Screen.AllScreens)
            Case("Рамка вокруг кнопки, экран " + screen.Bounds.Location, "main", (eyes, app, _) =>
            {
                Move(app, screen.WorkingArea.Location + new Size(60, 60));
                Console.WriteLine($"  масштаб {GetDpiForWindow(app.MainWindowHandle) * 100 / 96} %");
                Drawn(eyes, "где тут кнопка синий");
            });
        Case("Щелчок проходит сквозь рамку в кнопку", "main", (eyes, app, log) =>
        {
            Shown(eyes, "где тут кнопка синий");
            Click(eyes.Box);
            Gone(eyes, 1000);
            Program.WaitFor(app, log, "Синий");
        });
        Case("Щелчок мимо тоже убирает рамку", "main", (eyes, _, _) =>
        {
            Shown(eyes, "где тут кнопка синий");
            Click(new Rectangle(eyes.Box.Left, eyes.Box.Bottom + eyes.Box.Height * 7, 4, 4));
            Gone(eyes, 1000);
        });
        Case("Окно уехало: рамки нет", "move", (eyes, app, log) =>
        {
            Shown(eyes, "где тут кнопка зелёный");
            File.WriteAllText(log + ".move", "");
            Program.WaitFor(app, log, "Уехало");
            Gone(eyes, 1000);
        });
        Case("Список прокрутили: рамки нет", "main", (eyes, _, _) =>
        {
            Shown(eyes, "где тут нажать строка 2");
            Win.MouseTo(Middle(eyes.Box));
            Win.Wheel(-3);
            Gone(eyes, 1500);
        });
        Case("Окно закрыли: рамки нет", "main", (eyes, app, _) =>
        {
            Shown(eyes, "где тут кнопка синий");
            Program.Close(app);
            Gone(eyes, 1000);
        });
        Case("Кнопку закрыло чужое окно поверх всех: рамки нет, причина сказана", "main", (eyes, _, log) =>
        {
            Shown(eyes, "где тут кнопка синий");
            using Process cover = Cover(log);
            try
            {
                Gone(eyes, 1500);
                Refused(eyes, "где тут кнопка синий", "закрывает другое окно");
            }
            finally { Program.Close(cover); }
        });
        Case("Удалить: только слова", "main", (eyes, _, _) => Refused(eyes, "где тут кнопка удалить", "решаешь ты"));
        Case("Отправить: только слова", "main", (eyes, _, _) => Refused(eyes, "где тут кнопка отправить", "решаешь ты"));
        Case("Рядом с паролем рамки нет", "password", (eyes, _, _) => Refused(eyes, "где тут кнопка синий", "парол"));
        Case("За краем экрана треть кнопки: рамка на видимой части", "main", (eyes, app, _) =>
        {
            Edge(eyes, app, 0.67);
            Shown(eyes, "где тут кнопка синий");
        });
        Case("За краем экрана две трети кнопки: рамки нет", "main", (eyes, app, _) =>
        {
            Edge(eyes, app, 0.33);
            Refused(eyes, "где тут кнопка синий", "почти не видно");
        });
        Case("Восемнадцать секунд видна, на двадцать первой пропала", "main", (eyes, _, _) =>
        {
            Shown(eyes, "где тут кнопка синий");
            Pump(18000);
            if (!eyes.Halo.Shown) throw new Exception("Пропала раньше времени");
            Pump(3000);
            if (eyes.Halo.Shown) throw new Exception("Не пропала");
        });
        Settings();
        Console.WriteLine($"Прошло {_count - _failed} из {_count}");
        return _failed == 0 ? 0 : 1;
    }

    static void Settings()
    {
        Do("Покажи, где включить ночной свет: страница открыта, кнопка обведена, ничего не нажато", () =>
        {
            using var eyes = new Eyes();
            Result result = Ask(eyes, "покажи, где включить ночной свет");
            Console.WriteLine("  сказал: " + result.Said);
            if (!eyes.Halo.Shown) throw new Exception("Рамки нет: " + result.Said);
            Pump(500);
            Console.WriteLine("  обведено: " + eyes.Name);
            if (!Regex.IsMatch(eyes.Name, "^(?:(?:Включить|Выключить|Отключить) сейчас|Turn (?:on|off) now)$")) throw new Exception("Обведено не то: " + eyes.Name);
            if (Regex.IsMatch(eyes.Name, "^(?:Вык|Отк|Turn off)") != result.Said.StartsWith("Уже включено")) throw new Exception("Сказал не то: " + result.Said);
            Program.Capture("ramka-nochnoj-svet.png");
        });
    }

    static void Case(string title, string mode, Action<Eyes, Process, string> act) => Do(title, () =>
    {
        string log = Path.Combine(Program.Folder, "ramka" + _count + ".log");
        Directory.CreateDirectory(Program.Folder);
        using Process app = Program.Start(Program.Exe, mode, log);
        using var eyes = new Eyes();
        try
        {
            Program.WaitFor(app, log, "Открыто " + mode);
            Pump(300);
            act(eyes, app, log);
        }
        finally { Program.Close(app); }
    });

    static void Do(string title, Action act)
    {
        Console.WriteLine($"{++_count}. {title}");
        try { act(); Console.WriteLine("  прошло"); }
        catch (Exception e)
        {
            _failed++;
            Console.WriteLine("  НЕ ПРОШЛО: " + e.Message);
            Program.Capture($"ramka-failure-{_count:00}.png");
        }
    }

    /// <summary>Как в жизни: малыш думает в своём потоке, рамка живёт в потоке окна.</summary>
    static Result Ask(Eyes eyes, string question)
    {
        // Вместо нейросети: человек согласился, в списке выбрали кнопку «сейчас».
        var here = new Here(eyes, _ => true, (talk, _) =>
        {
            string list = (string)((Dictionary<string, object>)talk.Last())["content"];
            Match row = Regex.Match(list, @"кнопка (\d+)\. ?«(?:Включить|Выключить|Отключить|Turn on|Turn off) (?:сейчас|now)»");
            if (!row.Success) throw new Exception("Нет кнопки «сейчас» в списке:\n" + list);
            return new Reply { Calls = new() { new Call("here", new Dictionary<string, object> { ["number"] = int.Parse(row.Groups[1].Value) }, "id") } };
        }, "");
        Task<Result?> task = Task.Run(() => here.Answer(question));
        for (var clock = Stopwatch.StartNew(); !task.IsCompleted && clock.ElapsedMilliseconds < 30000; Thread.Sleep(10)) Application.DoEvents();
        if (!task.IsCompleted) throw new Exception("Не ответил за 30 секунд");
        return task.GetAwaiter().GetResult() ?? throw new Exception("Не понял вопрос");
    }

    static void Shown(Eyes eyes, string question)
    {
        Result result = Ask(eyes, question);
        if (!result.Ok || !eyes.Halo.Shown) throw new Exception("Рамки нет: " + result.Said);
        Pump(400);
        if (!eyes.Halo.Shown) throw new Exception("Рамка сразу пропала");
    }

    static void Refused(Eyes eyes, string question, string why)
    {
        Result result = Ask(eyes, question);
        if (eyes.Halo.Shown) throw new Exception("Рамка есть, а не должна");
        if (!result.Said.Contains(why)) throw new Exception("Сказал: " + result.Said);
    }

    static void Gone(Eyes eyes, int limit)
    {
        var clock = Stopwatch.StartNew();
        while (eyes.Halo.Shown && clock.ElapsedMilliseconds < limit) Pump(20);
        if (eyes.Halo.Shown) throw new Exception($"Рамка осталась через {limit} мс");
        Console.WriteLine($"  исчезла за {clock.ElapsedMilliseconds} мс");
    }

    /// <summary>Сравнивает экран до и после: полоски вокруг кнопки изменились с каждой стороны, сама кнопка нет.</summary>
    static void Drawn(Eyes eyes, string question)
    {
        Glance look = eyes.Look();
        Rectangle box = look.View?.Things.Single(t => t.Name == "Синий").Box ?? throw new Exception("Не вижу окна: " + look.Why);
        int edge = Math.Max(10, box.Height * 10 / 36);   // рамка отступает от кнопки на 10 точек при масштабе 100 %
        Rectangle area = Rectangle.Inflate(box, edge, edge), window = look.View.Area;
        Pump(200);
        using Bitmap before = Shot(area), all = Shot(window);
        Shown(eyes, question);
        using Bitmap after = Shot(area), covered = Shot(window);
        int Changed(Rectangle part)
        {
            int n = 0;
            for (int x = part.Left; x < part.Right; x++)
                for (int y = part.Top; y < part.Bottom; y++)
                    if (before.GetPixel(x, y) != after.GetPixel(x, y)) n++;
            return n;
        }
        var sides = new Dictionary<string, Rectangle>
        {
            ["сверху"] = new(edge, 0, box.Width, edge), ["снизу"] = new(edge, edge + box.Height, box.Width, edge),
            ["слева"] = new(0, edge, edge, box.Height), ["справа"] = new(edge + box.Width, edge, edge, box.Height),
        };
        Program.Capture($"ramka-{_count}.png");
        foreach (var side in sides) if (Changed(side.Value) < side.Value.Width * side.Value.Height / 5) throw new Exception("Рамку не видно " + side.Key);
        int inside = Changed(new Rectangle(edge + 4, edge + 4, box.Width - 8, box.Height - 8));
        if (inside > 0) throw new Exception($"Рамка закрывает саму кнопку: изменилось точек {inside}");
        foreach (Thing near in look.View.Things.Where(t => !t.Box.Contains(box) && window.Contains(t.Box)))
            for (int x = near.Box.Left; x < near.Box.Right; x += 2)
                for (int y = near.Box.Top; y < near.Box.Bottom; y += 2)
                    if (all.GetPixel(x - window.Left, y - window.Top) != covered.GetPixel(x - window.Left, y - window.Top)) throw new Exception($"Подпись закрывает соседа: {near.Kind} «{near.Name}»");
    }

    static Bitmap Shot(Rectangle area)
    {
        var shot = new Bitmap(area.Width, area.Height);
        using Graphics canvas = Graphics.FromImage(shot);
        canvas.CopyFromScreen(area.Location, Point.Empty, area.Size);
        return shot;
    }

    /// <summary>Ставит окно так, чтобы у правого края самого правого экрана осталась заданная доля кнопки.</summary>
    static void Edge(Eyes eyes, Process app, double part)
    {
        Rectangle screen = Screen.AllScreens.OrderByDescending(s => s.Bounds.Right).First().Bounds;
        Move(app, screen.Location + new Size(60, 60));
        View view = eyes.Look().View ?? throw new Exception("Не вижу окна");
        Rectangle box = view.Things.Single(t => t.Name == "Синий").Box, window = Win.Panes().Single(p => p.Process == app.Id).Box;
        Move(app, new Point(screen.Right - (int)(box.Width * part) - (box.Left - window.Left), window.Top));
    }

    static void Move(Process app, Point to)
    {
        app.Refresh();
        if (!SetWindowPos(app.MainWindowHandle, IntPtr.Zero, to.X, to.Y, 0, 0, 0x15)) throw new Exception("Окно не сдвинулось");
        Pump(500);
    }

    static Process Cover(string log)
    {
        // Чужая программа: у неё должно быть другое имя.
        string exe = Path.Combine(Program.Folder, "Cover.exe");
        if (!File.Exists(exe)) File.Copy(Program.Exe, exe);
        Process cover = Program.Start(exe, "cover", log + ".cover");
        Program.WaitFor(cover, log + ".cover", "Открыто cover");
        return cover;
    }

    static Point Middle(Rectangle box) => new(box.Left + box.Width / 2, box.Top + box.Height / 2);

    static void Click(Rectangle box)
    {
        Win.MouseTo(Middle(box));
        Pump(100);
        Win.Button(right: false, down: true);
        Pump(60);
        Win.Button(right: false, down: false);
    }

    static void Pump(int milliseconds)
    {
        for (var clock = Stopwatch.StartNew(); clock.ElapsedMilliseconds < milliseconds; Thread.Sleep(5)) Application.DoEvents();
    }
}
