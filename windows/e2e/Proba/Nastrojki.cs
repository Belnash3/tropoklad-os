using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;
using System.Windows.Forms;
using Microsoft.Win32;
using Tropo.Terminal;
using Tropo.Terminal.Malysh;

namespace Proba;

/// <summary>
/// Два дела в настоящих «Параметрах»: тёмная тема и ночной свет. Каждую настройку меняет и тем же путём возвращает.
/// Нейросеть подставная, мышь и окно настоящие. Запуск: Proba.exe --nastrojki. Только для проверочной машины.
/// </summary>
static class Nastrojki
{
    const string Colors = @"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize";
    const string Dark = "Т[её]мн(?:ый|ая)|Dark", Light = "Светл(?:ый|ая)|Light";
    static string _view = "";

    public static int Run()
    {
        int failed = 0;
        void Case(string title, Action act)
        {
            Console.WriteLine(title);
            try { act(); Console.WriteLine("  прошло"); }
            catch (Exception e) { failed++; Console.WriteLine($"  НЕ ПРОШЛО: {e.Message}\n--- что видел агент\n{_view}\n---"); }
        }
        bool light = Bright();
        try
        {
            Case("Тёмная тема: туда", () => Theme(light));
            Case("Тёмная тема: обратно", () => Theme(!light));
        }
        finally
        {
            if (Bright() != light) Console.WriteLine($"  ВЕРНИ САМ: тема была {(light ? "светлая" : "тёмная")}");
        }
        Case("Ночной свет: туда", Night);
        Case("Ночной свет: обратно", Night);
        Console.WriteLine(failed == 0 ? "Прошло 4 из 4" : $"Прошло {4 - failed} из 4");
        return failed == 0 ? 0 : 1;
    }

    static bool Bright() => Registry.GetValue(Colors, "AppsUseLightTheme", 1) is not 0;

    static void Theme(bool fromLight)
    {
        string want = fromLight ? Dark : Light;
        Result result = Play("Поменяй тему", "Цвета",
            view => Click(view, "список", "Выбор цвета|Выбер[^»]*режим|Choose your [^»]*(?:color|mode)"),
            view => Click(view, "строка списка", want),
            _ => new("done", new Dictionary<string, object> { ["answer"] = "Поменял тему", ["seen"] = Regex.Match(_view, want).Value }, "done"));
        if (!Regex.IsMatch(result.Said, $"было «(?:{(fromLight ? Light : Dark)})», стало «(?:{want})»")) throw new Exception("Итог: " + result.Said);
        if (Bright() == fromLight) throw new Exception("Сказал, что поменял, а Windows говорит, что тема прежняя");
    }

    static void Night()
    {
        const string button = "(?:Включить|Выключить|Отключить) сейчас|Turn (?:on|off) now";
        string before = "";
        Result result = Play("Поменяй ночной свет", "Ночной свет",
            view => { before = Regex.Match(view, button).Value; return Click(view, "кнопка", button); },
            _ => new("done", new Dictionary<string, object> { ["answer"] = "Поменял ночной свет", ["seen"] = Regex.Match(_view, button).Value }, "done"));
        if (Regex.Match(_view, button).Value == before) throw new Exception($"Кнопка осталась «{before}»: ночной свет не переключился");
        if (!Regex.IsMatch(result.Said, "было (?:включено, стало выключено|выключено, стало включено)")) throw new Exception("Итог: " + result.Said);
    }

    static Result Play(string task, string page, params Func<string, Call>[] steps)
    {
        var screen = new Silence();
        using var pet = new Form();
        using var room = new Room(screen, pet.Handle, () => { });
        int round = 0;
        Result result = new Work(room, (talk, _) =>
        {
            _view = View(talk.ToList());
            Call call = round == 0 ? new("open_settings", new Dictionary<string, object> { ["page"] = page }, "open")
                : round <= steps.Length ? steps[round - 1](_view) : new("human", new Dictionary<string, object> { ["why"] = "Шаги кончились" }, "stop");
            round++;
            return new() { Calls = new() { call }, Message = new() { ["role"] = "assistant" } };
        }, room.Rest).Run(task);
        if (screen.Questions > 0) throw new Exception($"Лишних вопросов: {screen.Questions}. Итог: {result.Said}");
        if (!result.Ok || result.Said.Contains("проверить не успел")) throw new Exception("Итог: " + result.Said);
        return result;
    }

    static Call Click(string view, string kind, string name)
    {
        MatchCollection rows = Regex.Matches(view, $@"(?m)^{kind} (\d+)\. ?«(?:{name})»");
        if (rows.Count != 1) throw new Exception($"{kind} «{name}»: нашёл {rows.Count}");
        return new("click", new Dictionary<string, object> { ["number"] = int.Parse(rows[0].Groups[1].Value) }, "click");
    }

    // Длинный вид делится: начало стоит третьим сообщением, в конце только продолжение.
    static string View(List<object> talk)
    {
        static string Text(object message) => ((Dictionary<string, object>)message)["content"] is object[] parts
            ? (string)((Dictionary<string, object>)parts[0])["text"] : (string)((Dictionary<string, object>)message)["content"];
        const string above = "Текущий вид выше.", rest = "Продолжение текущего вида выше:\n";
        string view = Text(talk.Last());
        if (view.EndsWith(above, StringComparison.Ordinal)) return Text(talk[2]);
        return view.IndexOf(rest, StringComparison.Ordinal) is >= 0 and var at ? Text(talk[2]) + view.Substring(at + rest.Length) : view;
    }
}
