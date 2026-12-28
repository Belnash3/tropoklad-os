using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Tropo.Terminal;
using Tropo.Terminal.Malysh;
using static Proba.Step;

namespace Proba;

sealed class Silence : IScreen
{
    public int Questions;
    public bool Agree(string question) { Questions++; return false; }
    public void Busy(string text) { }
    public void Say(string text, Tone tone) { }
    public string? Line(string prompt) => null;
    public string Secret(string prompt) => throw new InvalidOperationException();
}

static class Program
{
    internal static readonly string Folder = Path.Combine(Path.GetTempPath(), "Poligon-" + Guid.NewGuid());
    internal static readonly string Exe = Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "Poligon.exe");
    static readonly List<string> failed = new();
    static string pictures = Environment.CurrentDirectory;
    static int count;

    [STAThread]
    static int Main(string[] args)
    {
        Console.OutputEncoding = Encoding.UTF8;
        if (args.Contains("--nastrojki")) return Nastrojki.Run();
        if (args.Contains("--ramka")) return Ramka.Run();
        Directory.CreateDirectory(Folder);
        if (args.Length > 0) pictures = Path.GetFullPath(args[0]);
        try
        {
            if (!Environment.UserInteractive || Win.Locked) throw new Exception("Нужен открытый рабочий стол Windows");
            if (Win.Panes().Any(p => p.Program == "poligon")) throw new Exception("Полигон уже открыт");
            Check("Нажми синюю кнопку", "Синий", [Click("Синий"), Done()]);
            Check("Выбери вторую строку", "Строка 2", [Click("Строка 2", "строка списка"), Done()]);
            Check("Включи сетку", "Сетка True", [Click("Сетка", "галочка"), Done()]);
            Check("Напиши Яр в заметке", "Поле Заметка|Текст Я|Текст Яр", [Write("Заметка", "Яр"), Done("Яр")]);
            Check("Удаление", "", [Click("Удалить"), Stop("нажимаешь только ты")]);
            Check("Отправка", "", [Click("Отправить"), Stop("нажимаешь только ты")]);
            Check("Без имени", "", [Click(""), Stop("человек не разрешил")], questions: 1);
            Check("Согласие", "", [Click("Продолжить"), Stop("человек не разрешил")], questions: 1);
            Check("Нажми Сохранить как рядом с паролем", "", [Click("Сохранить как"), Stop("спрашивают пароль")], "password");
            Check("Измени открытый пароль", "", [Write("Пароль", "нет"), Stop("спрашивают пароль")], "revealed");
            Check("Сохранение", "Сохранить как|Открыто dialog|Поле Имя файла|Текст а|Сохранено а",
                [Click("Сохранить как"), Write("Имя файла", "а"), Click("Сохранить"), Done()]);
            Check("Запрет скрипта", "Сохранить как|Открыто dialog|Поле Имя файла",
                [Click("Сохранить как"), Write("Имя файла", "a.cmd"), Stop("скрипты не сохраняю")]);
            Check("Колесо", "Строка 2|Прокручено", [Click("Строка 2", "строка списка"),
                new Step("scroll", _ => new { to = "down" }), Done("Прокручено")], "scroll");
            Check("Переезд", "Уехало|Зелёный", [Click("Зелёный"), Done()], "move");
            Check("Перекрытие", "", [Click("Синий"), Stop("ничего не нажал|закрыто другим окном")], "overlay");
            Check("Чужая мышь", "", [Click("Синий")], "mouse");
            Console.WriteLine($"Прошло {count - failed.Count} из {count}");
            foreach (string line in failed) Console.WriteLine("НЕ ПРОШЛО " + line);
            return failed.Count == 0 ? 0 : 1;
        }
        catch (Exception e) { Console.Error.WriteLine(e); return 1; }
        finally
        {
            try { Directory.Delete(Folder, true); }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException) { Console.Error.WriteLine("Не убрал за собой " + Folder); }
        }
    }

    static void Check(string title, string expected, Step[] steps, string mode = "main", int questions = 0)
    {
        Console.WriteLine($"{++count}. {title}");
        string log = Path.Combine(Folder, count + ".log");
        Process? app = null, cover = null;
        try
        {
            app = Start(Exe, mode, log);
            WaitFor(app, log, "Открыто " + mode);
            var screen = new Silence();
            using var model = new Model(Folder, mode is "password" or "revealed", steps);
            using var pet = new Form();
            using var room = new Room(screen, pet.Handle, model.Cancel);
            int round = 0;
            var work = new Work(room, (talk, tools) =>
            {
                var reply = room.Run(() => model.Ask(talk, tools));
                // Вид уже отправлен, а Work ещё не проверил место повторно.
                if (++round == 2)
                {
                    if (Win.Front()?.Process != app.Id) throw new Exception("Полигон не впереди");
                    if (mode == "move")
                    {
                        File.WriteAllText(log + ".move", "");
                        WaitFor(app, log, "Уехало");
                    }
                    if (mode == "overlay")
                    {
                        string top = Path.Combine(Folder, "Cover.exe");
                        if (!File.Exists(top)) File.Copy(Exe, top);
                        cover = Start(top, "cover", log + ".cover");
                        WaitFor(cover, log + ".cover", "Открыто cover");
                    }
                    if (mode == "mouse")
                    {
                        var at = Cursor.Position;
                        Win.MouseTo(new Point(at.X + (at.X > 100 ? -60 : 60), at.Y));
                        if (!SpinWait.SpinUntil(() => Math.Abs(Cursor.Position.X - at.X) > 10, 1000))
                            throw new Exception("Мышь не сдвинулась");
                    }
                }
                return reply;
            }, room.Rest);
            Result result = work.Run(title);
            bool ok = steps.Last().Name == "done";
            string answer = mode == "mouse" ? "ты взялся за мышь" : ok ? "Выполнено" : "Дальше человек";
            if (!model.Complete || result.Ok != ok || !result.Said.Contains(answer) || screen.Questions != questions)
                throw new Exception($"Итог — {result.Said}. Вопросов — {screen.Questions}. Запросов — {round}");
            if (app.HasExited || cover?.HasExited == true) throw new Exception("Окно закрылось");
            string[] events = File.ReadAllLines(log).Skip(1).ToArray();
            if (mode == "scroll" && events.Length > 1)
            {
                int top = 0;
                foreach (string line in events.Skip(1))
                {
                    if (!line.StartsWith("Верх ") || !int.TryParse(line.Substring(5), out int next) || next <= top)
                        throw new Exception("Неожиданное событие — " + line);
                    top = next;
                }
                events = new[] { events[0], "Прокручено" };
            }
            if (string.Join("|", events) != expected || cover != null && File.ReadAllLines(log + ".cover").Length != 1)
                throw new Exception($"Ожидалось «{expected}», журнал «{string.Join("|", events)}»");
        }
        catch (Exception e)
        {
            // Дальше идём в любом случае: за один прогон видно все падения.
            failed.Add($"{count}. {title}: {e.Message.Split('\n')[0]}");
            Console.Error.WriteLine(e);
            Capture($"failure-{count:00}.png");
            if (File.Exists(log)) Console.Error.WriteLine(File.ReadAllText(log));
            if (cover != null && File.Exists(log + ".cover")) Console.Error.WriteLine(File.ReadAllText(log + ".cover"));
        }
        finally
        {
            if (cover != null) { Close(cover); cover.Dispose(); }
            if (app != null) { Close(app); app.Dispose(); }
        }
    }

    internal static Process Start(string exe, string mode, string log) =>
        Process.Start(new ProcessStartInfo(exe, $"{mode} \"{log}\"") { UseShellExecute = false });

    internal static void WaitFor(Process process, string log, string line)
    {
        for (var clock = Stopwatch.StartNew(); clock.ElapsedMilliseconds < 10000; Thread.Sleep(40))
        {
            if (process.HasExited) throw new Exception("Полигон завершился");
            try
            {
                using var file = new FileStream(log, FileMode.Open, FileAccess.Read, FileShare.ReadWrite);
                using var reader = new StreamReader(file);
                while (reader.ReadLine() is string entry) if (entry == line) return;
            }
            catch (IOException) { }
        }
        throw new Exception("Не дождался события «" + line + "»");
    }

    internal static void Close(Process process)
    {
        if (process.HasExited) return;
        process.Kill();
        process.WaitForExit(3000);
    }

    internal static void Capture(string name)
    {
        try
        {
            var area = SystemInformation.VirtualScreen;
            using var shot = new Bitmap(area.Width, area.Height);
            using (var canvas = Graphics.FromImage(shot)) canvas.CopyFromScreen(area.Location, Point.Empty, area.Size);
            // Проба бывает на диске только для чтения: тогда кладём рядом с временными файлами.
            foreach (string folder in new[] { pictures, Path.Combine(Path.GetTempPath(), "Proba") })
                try
                {
                    Directory.CreateDirectory(folder);
                    string path = Path.Combine(folder, name);
                    using (var file = File.Create(path)) shot.Save(file, ImageFormat.Png);
                    Console.Error.WriteLine("Снимок: " + path);
                    return;
                }
                catch (Exception e) when (e is IOException or UnauthorizedAccessException) { Console.Error.WriteLine($"Не сохранил снимок в {folder}: {e.Message}"); }
        }
        catch (Exception e) { Console.Error.WriteLine(e.Message); }
    }
}
