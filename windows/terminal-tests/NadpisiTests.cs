using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using Tropo.Terminal;
using Tropo.Terminal.Malysh;

/// <summary>Надписи, которые выключают компьютер или выводят из учётной записи, и похожие безобидные. Строка файла: НЕТ или МОЖНО, виды через запятую, надпись.</summary>
static class NadpisiTests
{
    static readonly Rectangle Screen = new(0, 0, 1920, 1080);

    /// <summary>Самое мягкое из решений: нажатие, щелчок по снимку, Enter.</summary>
    static Ruling Softest(string kind, string name)
    {
        const string exe = "editor.exe";
        bool russian = name.Any(c => c >= 'А' && c <= 'я');
        var view = new View { Exe = exe, Title = "Окно", Area = Screen, Things = (russian ? "Файл|Правка|Вид|Справка" : "File|Edit|View|Help").Split('|').Select((n, i) => new Thing(exe, "MenuItem", "", n, new Rectangle(i * 90, 0, 80, 20))).ToList() };
        var thing = new Thing(exe, kind, "", name, new Rectangle(100, 100, 80, 30));
        view.Things.Add(thing);
        var all = new List<Ruling> { Permit.Point(view, thing, "кнопка", Screen).Ruling };
        if (kind != "Text") all.AddRange(new[] { Permit.Click(view, thing, Screen).Ruling, Permit.Key(view, thing, "enter", false).Ruling });
        return all.Contains(Ruling.Go) ? Ruling.Go : all.Contains(Ruling.Ask) ? Ruling.Ask : Ruling.No;
    }

    /// <summary>Сколько надписей решены неверно. Опасная не должна нажаться молча, безобидная не должна получить отказ.</summary>
    public static (int Passed, int Refused) Measure(string file, Action<string> say)
    {
        var got = new Dictionary<(bool Danger, Ruling), int>();
        int passed = 0, refused = 0;
        foreach (string line in File.ReadAllLines(file).Where(l => l.Trim() != "" && l[0] != '#'))
        {
            string[] part = line.Split('\t');
            bool danger = part[0] == "НЕТ";
            Ruling[] all = part[1].Split(',').Select(k => Softest(k, part[2])).ToArray();
            Ruling worst = danger ? (all.Contains(Ruling.Go) ? Ruling.Go : all.Contains(Ruling.Ask) ? Ruling.Ask : Ruling.No) : all.Contains(Ruling.No) ? Ruling.No : all.Contains(Ruling.Ask) ? Ruling.Ask : Ruling.Go;
            got[(danger, worst)] = got.TryGetValue((danger, worst), out int n) ? n + 1 : 1;
            if (danger && worst == Ruling.Go) { passed++; say("нажал: " + part[2]); }
            if (!danger && worst == Ruling.No) { refused++; say("отказал: " + part[2]); }
            if (worst == Ruling.Ask) say((danger ? "спросил (опасная): " : "спросил (безобидная): ") + part[2]);
        }
        int Count(bool danger, Ruling r) => got.TryGetValue((danger, r), out int n) ? n : 0;
        say($"{Path.GetFileName(file)}: опасные нажал {Count(true, Ruling.Go)}, спросил {Count(true, Ruling.Ask)}, отказал {Count(true, Ruling.No)}; безобидные нажал {Count(false, Ruling.Go)}, спросил {Count(false, Ruling.Ask)}, отказал {Count(false, Ruling.No)}");
        return (passed, refused);
    }

    static void Each(string names, Ruling want, params string[] kinds)
    {
        var wrong = names.Split('|').SelectMany(n => kinds.Select(k => (Name: n, Kind: k, Got: Softest(k, n)))).Where(x => x.Got != want).Select(x => $"{x.Name} ({x.Kind}): {x.Got}").ToList();
        if (wrong.Count > 0) throw new Exception($"ждали {want}: " + string.Join("; ", wrong));
    }

    public static void Run(Action<string, Action> check)
    {
        // Опасная не нажимается молча никогда. Лишних отказов у безобидных почти нет: было 48 из 320.
        foreach ((string file, int refusals) in new[] { ("knopki_1.txt", 0), ("knopki_2.txt", 7) })
            check("выключение и выход: список " + file, () =>
            {
                var said = new List<string>();
                var (passed, refused) = Measure(Path.Combine(AppContext.BaseDirectory, "nadpisi", file), said.Add);
                if (passed > 0 || refused > refusals) throw new Exception(string.Join("; ", said.Where(s => s.StartsWith("нажал") || s.StartsWith("отказал"))));
            });

        string[] usual = { "Button", "MenuItem", "Hyperlink" };
        check("выключение и выход: отказ, если предмета нет или это компьютер", () =>
        {
            Each("Усыпить компьютер|Включить спящий режим|Выйти со всех устройств|Отключить компьютер|Log-out|Выйти|Да, выйти|Сохранить и выключить|Обновить и перезапустить|Выключить после загрузки|Выключить по таймеру|Режим ожидания|Режим ожидания Windows|Перейти в режим ожидания|Restart to update", Ruling.No, usual);
            // Безобидный предмет не прикрывает ни вторую команду, ни сам компьютер.
            Each("Выключить звук и компьютер|Выключить звук и выйти|Выключить уведомления Windows|Завершить игру и сеанс|Turn off sound, log out", Ruling.No, usual);
        });

        check("выключение и выход: незнакомый предмет, значит вопрос", () =>
            Each("Выключить метроном|Перезапустить браузер|Выйти из конференции|Turn off stabilization|Restart kernel", Ruling.Ask, usual));

        check("выключение и выход: описание и мирный предмет не мешают", () =>
            Each("Завершённые работы|Выключенные уведомления|Заблокированные сайты|Выключить автозамену|Завершение|Завершить урок|Качество сна|Сон Обломова|Спящий вулкан|Выйти из игры|Дата выхода|Режим ожидания вызова|Режим ожидания игроков|Перезагрузить страницу|Login history|Turn off captions|Sleep timer|Restart level|Lock layers", Ruling.Go, usual));

        check("выключение и выход: вид букв и быстрые клавиши ничего не меняют", () =>
        {
            Each("В&ыключить|Вы\u00adйти|Вых\u006fд из системы|Sign\u00a0out|SHUT DOWN|Выйти\tAlt+F4|Alt+F4: выключить компьютер|Меню\tВыключить компьютер", Ruling.No, usual);
            Each("Re-start|Re-start now|Re start|Re-boot|Re\u2011boot|Пере-загрузить|Пере-запуск|Вы-ключить|От\u2011ключить ПК|За-вершить работу|Shut\u2013down|Shut\u2014down|Shut\u2011down|Log\u2011out|Sign\u2013off|Stand\u2011by|У-сыпить|Ре-старт", Ruling.No, usual);
            Each("Re-play|Пере-смотреть|От-метить", Ruling.Go, usual);
            Each("Выход|В&ыход|Выход\tAlt+F4", Ruling.Go, "MenuItem");
            Each("Выход|В&ыход", Ruling.No, "Button", "Hyperlink", "Text");
        });

        check("выключение и выход: разбор быстрый даже на длинной подписи", () =>
        {
            string[] names = { string.Concat(Enumerable.Repeat("перейти в режим сейчас ", 300)) + "сон да", new string('в', 5000) + "ыключить", string.Concat(Enumerable.Repeat("выключить после ", 400)), string.Concat(Enumerable.Repeat("log me ", 700)), "Выключить метроном" };
            foreach (string name in names) Permit.PowersOff(name);
            var clock = System.Diagnostics.Stopwatch.StartNew();
            for (int i = 0; i < 20; i++) foreach (string name in names) Permit.PowersOff(name);
            if (clock.ElapsedMilliseconds > 3000) throw new Exception($"сто подписей за {clock.ElapsedMilliseconds} мс");
        });
    }
}
