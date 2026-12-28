using System;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;

namespace Tropo.Terminal;

static class UpdateChecks
{
    static readonly Version Current = new(1, 2, 3);

    static void Test(bool ok, string name)
    {
        if (!ok) throw new Exception(name);
    }

    static string Item(string tag, string body = "", bool draft = false, bool pre = false) =>
        new JavaScriptSerializer().Serialize(new { tag_name = tag, body, draft, prerelease = pre, html_url = "https://example.org/" });

    static Release? Read(string json, HttpStatusCode status = HttpStatusCode.OK, string type = "application/json; charset=utf-8", long length = -1)
    {
        using var data = new MemoryStream(Encoding.UTF8.GetBytes(json));
        return Release.Read(data, Current, status, type, length);
    }

    public static void Run(Action<string, Action> check, string folder)
    {
        check("новая версия: что спрашиваем и чему верим", () => Run(folder));
        check("обновление: окно сразу, текст между командами", () => Immediate(folder));
        check("обновление: другое окно и ошибка сохранения", () => AnswerLost(folder));
    }

    static void Immediate(string folder)
    {
        string home = Path.Combine(folder, "Обновление без следующей команды");
        var day = new DateTime(2026, 1, 1, 0, 0, 0, DateTimeKind.Utc);
        var urgent = Read("[" + Item("tropo-windows-1.3.0", "Важно для безопасности") + "]")!;
        var words = new List<string>();
        int shown = 0, calls = 0;

        using var terminal = new Updates(home, Current, words.Add, release =>
        {
            Test(release.Important, "окно важного выпуска");
            shown++;
        }, _ => { calls++; return urgent; })
        {
            TerminalWait = work => work()
        };

        terminal.Check(day);
        Test(shown == 1 && calls == 1, "окно открылось без следующей команды");
        Test(words.Count == 0, "во время ввода в терминал ничего не написали");

        using var other = new Updates(home, Current, words.Add, _ => shown++,
            _ => { calls++; return urgent; });
        other.Check(day.AddMinutes(1));
        Test(shown == 1 && calls == 1, "другое окно уже знает о показе");

        terminal.Drain();
        Test(words.Count == 2 && words[0] == Updates.Notice
            && words[1] == urgent.Message + "\n" + urgent.Page,
            "после команды есть объяснение и ссылка");

        terminal.Drain();
        Test(words.Count == 2 && shown == 1, "окно и текст не повторились");

        terminal.Check(day.AddDays(1));
        Test(shown == 2 && words.Count == 2, "следующее важное напоминание сразу");
        terminal.Dispose();
        terminal.Drain();
        Test(shown == 2 && words.Count == 2, "при выходе окно уже было показано");
    }

    static void AnswerLost(string folder)
    {
        var day = new DateTime(2026, 1, 1, 0, 0, 0, DateTimeKind.Utc);
        var release = Read("[" + Item("tropo-windows-1.4.0") + "]")!;
        const string failure = "Не смог показать результат проверки. Попробуй ещё раз.";

        string home = Path.Combine(folder, "Два запроса обновлений");
        var words = new List<string>();
        int shown = 0;

        using var second = new Updates(home, Current, _ => { }, _ => shown++, _ => null);
        using var first = new Updates(home, Current, words.Add, _ => shown++, _ =>
        {
            // Пока первое окно ждало сеть, второе начало свою проверку.
            second.Check(day.AddSeconds(1), true);
            return release;
        });

        first.Check(day, true);
        Test(words.Count == 2 && words[0] == Updates.Notice && words[1] == failure,
            "первое окно ответило, хотя номер попытки изменился");
        Test(shown == 0, "устаревший результат не показали");

        string brokenHome = Path.Combine(folder, "Ошибка записи обновлений");
        string file = Path.Combine(brokenHome, "updates.json");
        words.Clear();

        using var broken = new Updates(brokenHome, Current, words.Add, _ => shown++, _ =>
        {
            // Запрос уже начался. Сохранить результат теперь некуда.
            File.Delete(file);
            Directory.CreateDirectory(file);
            return release;
        });

        try
        {
            broken.Check(day, true);
            Test(words.Count == 2 && words[0] == Updates.Notice && words[1] == failure,
                "при сбое файла настроек есть ответ");
            Test(shown == 0, "неподтверждённый показ не состоялся");
        }
        finally
        {
            if (Directory.Exists(file)) Directory.Delete(file);
        }

        string okHome = Path.Combine(folder, "Ответ об отсутствии обновлений");
        words.Clear();
        using var ok = new Updates(okHome, Current, words.Add, _ => shown++, _ => null);
        ok.Check(day, true);
        Test(words.Count == 2 && words[1] == "Новой версии Тропо пока нет.",
            "обычный ответ не заменился сообщением об ошибке");
    }

    static void Run(string home)
    {
        var request = Release.Request(Current);
        Test(!request.AllowAutoRedirect && request.RequestUri.AbsoluteUri == "https://api.github.com/repos/tropoklad/tropoklad-os/releases?per_page=100", "адрес и запрет перехода");
        Test(request.UserAgent == "Tropo/1.2.3" && request.Credentials == null && request.CookieContainer == null, "данные запроса");
        foreach (string tag in new[] { "tropo-linux-9.0.0", "v9.0.0", "tropo-windows-2.1", "tropo-windows-2.1.3.4", "tropo-windows-2.1.0-rc", "tropo-windows-2.1.0\n", "tropo-windows-1.2.3", "tropo-windows-1.0.0" })
            Test(Read("[" + Item(tag) + "]") == null, tag);
        string tag2 = "tropo-windows-1.10.0";
        string json = "[" + string.Join(",", Item("tropo-windows-4.0.0", draft:true), Item(tag2, "Раз\r\n\nДва\nТри"),
            Item("tropo-windows-1.9.0"), Item("tropo-windows-3.0.0", pre:true)) + "]";
        var normal = Read(json)!;
        Test(normal.Page == "https://github.com/tropoklad/tropoklad-os/releases/tag/" + tag2, "старшая версия и своя ссылка");
        Test(normal.Notes == "Раз\nДва" && !normal.Important, "две строки");
        Test(!Read("[" + Item(tag2, "Это Важно для безопасности") + "]")!.Important, "только целая строка");
        var urgent = Read("[" + Item(tag2, "Раз\nДва\nТри\r\nВажно для безопасности") + "]")!;
        Test(urgent.Important && urgent.Notes == normal.Notes, "пометка в конце");
        string skipped = "[" + Item("tropo-windows-1.3.0", "Важно для безопасности") + "," + Item(tag2) + "]";
        Test(Read(skipped)!.Important, "пропущено исправление");
        using (var data = new MemoryStream(Encoding.UTF8.GetBytes(skipped)))
            Test(!Release.Read(data, new Version(1, 3, 0), HttpStatusCode.OK, "application/json", data.Length)!.Important, "исправление установлено");
        int calls = 0, shown = 0;
        var words = new List<string>();
        Release? result = normal;
        Updates Window() => new(home, Current, words.Add, _ => shown++, _ => { calls++; return result; });
        var day = new DateTime(2026, 1, 1, 0, 0, 0, DateTimeKind.Utc);
        using var first = Window();
        using var other = Window();
        first.Check(day);
        other.Check(day.AddHours(23));
        Test(words.Count == 2 && words[0] == Updates.Notice
            && words[1] == normal.Message + "\n" + normal.Page
            && shown == 1 && calls == 1, "два окна и первое объяснение");
        other.Check(day.AddDays(1));
        Test(calls == 2 && shown == 1, "обычный выпуск один раз");
        result = urgent;
        first.Check(day.AddDays(2));
        other.Check(day.AddDays(3));
        Test(shown == 3, "важный выпуск каждый день");
        result = null;
        other.Check(day.AddDays(4));
        Test(shown == 3, "уже обновился");
        Test(first.Hear("не проверяй обновления"), "отключение");
        other.Check(day.AddDays(5));
        other.Check(day.AddDays(5), true);
        Test(words[words.Count - 1].Contains("выключена"), "по просьбе тоже не идём в сеть");
        Test(calls == 5 && other.Hear("проверяй обновления"), "общая настройка");
        using var answered = new ManualResetEvent(false);
        using var manual = new Updates(home, Current, _ => answered.Set(), _ => throw new Exception(), _ => null);
        Test(manual.Hear("Есть обновления?") && answered.WaitOne(3000), "проверка по просьбе");
        Test(!first.Hear("проверь компьютер"), "другая просьба");
        foreach (Func<Release?> fail in new Func<Release?>[] {
            () => throw new WebException(), () => Read(json, HttpStatusCode.Forbidden), () => Read(json, (HttpStatusCode)429),
            () => Read(json, HttpStatusCode.Redirect), () => Read(json, type:"text/html"), () => Read("не JSON"),
            () => Read("{}"), () => Read(json, length:1), () => Read(json, length:Release.Limit + 1), () => Read(json + new string(' ', Release.Limit)) })
        {
            int tried = 0;
            using var broken = new Updates(home, Current, _ => tried += 10, _ => tried += 100, _ => { tried++; return fail(); });
            day = day.AddDays(10);
            broken.Check(day, true);
            broken.Check(day.AddMinutes(5));
            Test(tried == 11, "спросили сами: о сбое сказано один раз, повторного запроса нет");
        }
    }
}
