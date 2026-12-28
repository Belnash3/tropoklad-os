using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using Tropo.Terminal;
using Tropo.Terminal.Malysh;

/// <summary>То, что нашла проверка в живой Windows 10 на выпуске 0.2.2.</summary>
static class ZhivayaProverkaTests
{
    const string Note = @"C:\Windows\notepad.exe", Theme = "SystemSettings_Personalize_Color_ColorMode_ComboBox";
    static readonly Rectangle Screen = new(0, 0, 1920, 1080);

    static void Same<T>(T want, T got) { if (!Equals(want, got)) throw new Exception($"ждали «{want}», вышло «{got}»"); }
    static void Has(string part, string text) { if (!text.Contains(part)) throw new Exception($"нет «{part}» в «{text}»"); }
    static void No(string part, string text) { if (text.Contains(part)) throw new Exception($"лишнее «{part}» в «{text}»"); }

    static Thing Knob(string kind, string id, string name, Rectangle box, bool on = false, bool off = false, string text = "") =>
        new(Permit.Settings, kind, id, name, box) { On = on, Off = off, Text = text };

    static Call Do(string name, params (string Key, object Value)[] args) => new(name, args.ToDictionary(a => a.Key, a => a.Value), "id");
    static Reply Say(params Call[] calls) => new() { Calls = calls.ToList(), Message = new() { ["role"] = "assistant" } };

    static string Heard(IEnumerable<object> talk) => string.Join("\n", talk.OfType<Dictionary<string, object>>().Select(m =>
        !m.TryGetValue("content", out object said) ? "" : said is object[] parts ? (string)((Dictionary<string, object>)parts[0])["text"] : said as string ?? ""));

    static void Press(string names, Ruling want, string exe = Note)
    {
        var wrong = new List<string>();
        foreach (string name in names.Split('|'))
            foreach (string kind in new[] { "Button", "MenuItem", "Hyperlink" })
            {
                var view = new View { Exe = exe, Title = "Окно", Area = Screen, Things = "Файл|Правка|Вид|Справка".Split('|').Select((n, i) => new Thing(exe, "MenuItem", "", n, new Rectangle(i * 90, 0, 80, 20))).ToList() };
                var thing = new Thing(exe, kind, "", name, new Rectangle(100, 100, 80, 30));
                view.Things.Add(thing);
                foreach (Ruling got in new[] { Permit.Click(view, thing, Screen).Ruling, Permit.Point(view, thing, name, Screen).Ruling, Permit.Key(view, thing, "enter", false).Ruling })
                    if (got != want) wrong.Add($"{name} ({kind}): {got}");
            }
        if (wrong.Count > 0) throw new Exception($"ждали {want}: " + string.Join("; ", wrong.Distinct()));
    }

    public static void Run(Action<string, Action> check)
    {
        check("живая проверка: выключение, выход и сон нажимает только человек", () =>
        {
            Press("Завершение работы|Завершить работу|Завершить сеанс|Завершение сеанса|Завершение работы…|Заверш&ение работы|Спящий режим|Перевести в спящий режим|Перейти в спящий режим|Перевести компьютер в спящий режим|" +
                "Сон|Режим сна|Гибернация|Режим гибернации|Перейти в режим гибернации|Ждущий режим|Выключить|Выключение|Выключить компьютер|Выключить питание|Выключить ноутбук|Выключение компьютера|Перезагрузка|Перезагрузить|Перезапустить|" +
                "Перезапустить Windows|Выход из системы|Выйти из системы|Выход из учётной записи|Сменить пользователя", Ruling.No);
            Press("Shut down|Shutdown|Shut down…|Sign out|Log off|Log out|Sleep|Sleep mode|Go to sleep|Put computer to sleep|Hibernate|Hibernation|Power off|Turn off|Turn off computer|Turn off the PC|Restart|Restart now|Reboot|Stand by|Standby|Suspend|Switch user", Ruling.No);
        });

        check("живая проверка: «Выход» на сайте за человеком, в меню программы закрывает её", () =>
        {
            foreach ((string kind, string name, Ruling want) in new[]
            {
                ("Button", "Выход", Ruling.No), ("Hyperlink", "Выйти", Ruling.No), ("Text", "Выход", Ruling.No),
                ("MenuItem", "Выход", Ruling.Go), ("MenuItem", "В&ыход", Ruling.Go), ("MenuItem", "Exit", Ruling.Go),
            })
            {
                var view = new View { Exe = Note, Title = "Окно", Area = Screen, Things = "Файл|Правка|Вид|Справка".Split('|').Select((n, i) => new Thing(Note, "MenuItem", "", n, new Rectangle(i * 90, 0, 80, 20))).ToList() };
                var thing = new Thing(Note, kind, "", name, new Rectangle(100, 100, 80, 30));
                view.Things.Add(thing);
                Same(want, Permit.Point(view, thing, "", Screen).Ruling);
            }
        });

        check("живая проверка: перезапускает игру и видео, а компьютер нет", () =>
        {
            Press("Перезапустить игру|Перезапустить видео|Перезапуск уровня|Restart game|Restart the video", Ruling.Go);
            // За словом может стоять установка обновления или чужая несохранённая работа.
            Press("Перезапустить и обновить|Перезапустить программу|Restart to update|Restart now", Ruling.No);
            Press("Перезапустить|Перезапустить сейчас|Перезапуск|Перезапустить компьютер|Перезапустить этот ноутбук|Перезапуск системы|Перезапуск устройства|Перезапустить Windows сейчас", Ruling.No);
        });

        check("настройки: страниц, которых нет в этой Windows, не предлагает", () =>
        {
            int build = Sections.Build;
            try
            {
                foreach ((string wish, string address, int from, int to) in new[]
                {
                    ("Режим планшета", "tabletmode", 10240, 21999), ("Рекомендации по энергопотреблению", "energyrecommendations", 22624, 99999),
                    ("Определение присутствия", "presence", 22624, 99999), ("Слуховые аппараты", "easeofaccess-hearingaids", 26100, 99999),
                })
                    foreach (int windows in new[] { 19045, 22621, 22624, 22631, 26100, 26200 })
                    {
                        Sections.Build = windows;
                        List<Section> found = Sections.Here(wish, out bool sure);
                        bool fits = windows >= from && windows <= to;
                        Same(fits, found.Any(s => s.Address == address));
                        // Нужной нет: соседнюю сам не открывает.
                        Same(fits, sure);
                        Same(false, !fits && Sections.Common.Contains(wish));
                    }
                Sections.Build = 26200;
                Reply[] replies = { Say(Do("open_settings", ("page", "Дополнительные параметры дисплея"))), Say(Do("human", ("why", "Хватит."))) };
                string Told(int windows)
                {
                    Sections.Build = windows;
                    int round = 0;
                    string told = "";
                    var room = new FakeRoom();
                    room.After = _ => (room.Exe, room.Things) = (Permit.Settings, new() { Knob("Button", "", "Главная", new Rectangle(1, 1, 9, 9)) });
                    new Work(room, (talk, _) => { told = Heard(talk); return replies[round++]; }).Run("где герцовка");
                    return told;
                }
                Has("теперь открой «Расширенный дисплей»", Told(26200));
                No("теперь открой", Told(19045));
            }
            finally { Sections.Build = build; }
        });

        check("живая проверка: похожие, но безобидные команды остались", () =>
        {
            Press("Выключить звук|Завершить редактирование|Полный экран|Выходные данные|Сонеты|Таймер сна|Выход из полноэкранного режима|Настройки питания", Ruling.Go);
            Press("Turn off sound|Sleep timer|Exit full screen|Power options|Suspended files", Ruling.Go);
        });

        check("живая проверка: в настройках время до сна малыш по-прежнему меняет сам", () =>
        {
            var view = new View { Exe = Permit.Settings, Title = "Параметры", Area = Screen };
            var box = new Rectangle(100, 100, 200, 30);
            Same(Ruling.Go, Permit.Click(view, Knob("ListItem", "SettingsPagePowerSleep", "Питание и спящий режим", box), Screen).Ruling);
            // «Отключить» у наушников в Параметрах это не компьютер: спрашиваем, как и раньше.
            Same(Ruling.Ask, Permit.Click(view, Knob("Button", "", "Отключить", box), Screen).Ruling);
            Same(Ruling.No, Permit.Click(view, Knob("Button", "", "Выключить", box), Screen).Ruling);
            Same(Ruling.No, Permit.Click(view, Knob("Button", "", "Перезагрузить сейчас", box), Screen).Ruling);
            Thing sleep = Knob("ComboBox", "SystemSettings_PowerTimeouts_Sleep_AC2_ComboBox", "Спящий режим", box);
            Same(Ruling.Go, Permit.Click(view, sleep, Screen).Ruling);
            // «Что делает кнопка питания»: строка своего списка выключает не компьютер, а меняет настройку.
            view.Last = sleep;
            Same(Ruling.Go, Permit.Click(view, Knob("ListItem", "", "Завершение работы", new Rectangle(100, 140, 200, 30)), Screen).Ruling);
            view.Last = null;
            Same(Ruling.No, Permit.Click(view, Knob("Button", "", "Завершение работы", box), Screen).Ruling);
            view.Last = sleep;
            view.Grave = true;
            Same(Ruling.No, Permit.Click(view, Knob("ListItem", "", "Завершение работы", new Rectangle(100, 140, 200, 30)), Screen).Ruling);
        });

        // Живая Windows 10: у закрытого списка нет значения, а выбранная строка лежит в нём отдельной кнопкой.
        foreach (bool listed in new[] { true, false })
            check("живая проверка: тёмная тема без лишних вопросов и с верным итогом" + (listed ? "" : ", строка видна только под мышью"), () =>
            {
                var box = new Rectangle(100, 200, 280, 32);
                Thing Face(string name) => Knob("ListItem", "", name, new Rectangle(112, 205, 60, 22), on: true);
                Thing List() => Knob("ComboBox", Theme, "Выбор цвета", box, text: listed ? "" : "Светлый");
                Thing Line(string name, int y, bool on = false) => Knob("ListItem", "", name, new Rectangle(100, y, 280, 32), on, !on);
                var room = new FakeRoom { Exe = Permit.Settings, Things = new() { List() }, Over = Face("Светлый") };
                if (listed) room.Things.Add(Face("Светлый"));
                room.After = what =>
                {
                    if (!what.StartsWith("нажал")) return;
                    if (room.Things.Count < 3)
                    {
                        room.Things = new() { List(), Line("Светлый", 200, on: true), Line("Темный", 232), Line("Другой", 264) };
                        room.Over = room.Things[2];
                        return;
                    }
                    Thing closed = List();
                    if (!listed) closed.Text = "Темный";
                    room.Things = new() { closed };
                    if (listed) room.Things.Add(Face("Темный"));
                    room.Over = Face("Темный");
                };
                int round = 0;
                var views = new List<string>();
                Result result = new Work(room, (talk, _) =>
                {
                    string seen = Heard(talk);
                    views.Add(seen.Substring(seen.LastIndexOf("Окно «", StringComparison.Ordinal)));
                    int Number(string part) => int.Parse(Regex.Match(views.Last(), @"(?m)^\D*(\d+)\D[^\n]*" + Regex.Escape(part)).Groups[1].Value);
                    return ++round switch
                    {
                        1 => Say(Do("click", ("number", Number("Выбор цвета")))),
                        2 => Say(Do("click", ("number", Number("Темный")))),
                        _ => Say(Do("done", ("answer", "Включил тёмную тему"), ("seen", "Темный"))),
                    };
                }, _ => { }).Run("включи тёмную тему");
                No("спросил", string.Join("|", room.Did));
                Same(2, room.Did.Count(d => d.StartsWith("нажал")));
                Has("«Выбор цвета»: было «Светлый», стало «Темный»", result.Said);
                No("проверить не успел", result.Said);
                No("«Светлый»: было", result.Said);
            });

        check("живая проверка: чужая строка поверх списка сама не нажимается", () =>
        {
            var box = new Rectangle(100, 200, 280, 32);
            Thing list = Knob("ComboBox", Theme, "Выбор цвета", box, text: "Светлый");
            foreach (Thing over in new[]
            {
                Knob("ListItem", "", "Темный", new Rectangle(112, 205, 60, 22), off: true),   // не выбрана: щелчок поменял бы настройку
                Knob("ListItem", "", "Светлый", new Rectangle(90, 150, 400, 120), on: true),    // больше самого списка
                Knob("Button", "", "Светлый", new Rectangle(112, 205, 60, 22), on: true),
            })
            {
                var room = new FakeRoom { Exe = Permit.Settings, Things = new() { list }, Over = over };
                int round = 0;
                new Work(room, (_, _) => ++round == 1 ? Say(Do("click", ("number", 1))) : Say(Do("human", ("why", "Хватит.")))).Run("включи тёмную тему");
                Has("спросил", string.Join("|", room.Did));
            }
        });

        check("живая проверка: у ночного света кнопки «включить» и «выключить» разные, итог один", () =>
        {
            Thing Night(bool on) => Knob("Button", $"SystemSettings_Display_BlueLight_ManualToggle{(on ? "Off" : "On")}_Button", on ? "Выключить сейчас" : "Включить сейчас", new Rectangle(100, 100, 200, 30));
            var room = new FakeRoom { Exe = Permit.Settings, Things = new() { Night(true) } };
            room.After = what => { if (what.StartsWith("нажал")) room.Things = new() { Night(room.Did.Count(d => d.StartsWith("нажал")) % 2 == 0) }; };
            int round = 0;
            var talked = new List<string>();
            // Нейросеть попроще жмёт второй раз: прежде это включало свет обратно.
            Result result = new Work(room, (talk, _) =>
            {
                talked.Add(Heard(talk));
                return ++round < 3 ? Say(Do("click", ("number", 1))) : Say(Do("done", ("answer", "Выключил ночной свет"), ("seen", "Включить сейчас")));
            }, _ => { }).Run("выключи ночной свет");
            Same(1, room.Did.Count(d => d.StartsWith("нажал")));
            Has("было включено, стало выключено", talked[1]);
            Has("было включено, стало выключено", result.Said);
            No("проверить не успел", result.Said);
        });

        check("живая проверка: не хочу одно, поставь другое", () =>
        {
            foreach (string phrase in new[] { "Не хочу хром, поставь firefox", "не хочу хром поставь firefox", "Не надо хром, лучше установи firefox", "не нужен хром, скачай firefox", "передумал, поставь firefox", "не ставь хром, поставь firefox", "I don't want Chrome, install Firefox", "don't install chrome, install firefox" })
            {
                Wish wish = Words.Read(phrase);
                if (wish.Intent != Intent.Install || Programs.Known(wish.Name)?.Id != "Mozilla.Firefox.ru") throw new Exception($"«{phrase}»: {wish.Intent} «{wish.Name}»");
            }
            foreach (string phrase in new[] { "не хочу хром", "не хочу, не ставь firefox", "не надо, поставь", "поставь firefox, хотя нет, не надо", "не хочу хром, поставь firefox, хотя не надо", "не хочу, чтобы ты поставь firefox", "передумал, не ставь firefox", "don't install chrome, don't install firefox", "не хочу ставить firefox", "не надо установи firefox не хочу" })
                if (Words.Read(phrase).Intent != Intent.Leave) throw new Exception($"«{phrase}»: {Words.Read(phrase).Intent}");
        });

        check("живая проверка: удаление на чужом языке, если слово узнали, только за человеком", () =>
        {
            Press("Deinstallieren|Uninstall|Désinstaller|Desinstalar|Disinstalla|Odinstaluj|Avinstallera|Afinstaller|Löschen|Entfernen|Supprimer|Effacer|Eliminar|Borrar todo|Elimina|Rimuovi|Cancella|Excluir|Apagar|Usuń|" +
                "Sil|Kaldır|Verwijderen|Wissen|Odstranit|Smazat|Törlés|Ta bort allt / Radera|Slet|Fjern|Poista|Hapus|Видалити|Изтриване|Избриши|删除|卸载|削除|アンインストール|삭제|제거|حذف|Διαγραφή", Ruling.No);
            // Слово не узнали: спрашиваем, но молча не жмём.
            // Пробелы вокруг и внутри не превращают кнопку в длинный заголовок.
            Press("  Löschen      |   Удалить       ", Ruling.No);
            Press("Vernichten|Descartar|Zniszcz|Detruire", Ruling.Ask);
            // Мирные слова, похожие на чужие корни.
            foreach (string calm in "Borrow|Wisdom|Silver|Silent mode|Smart zoom|Cancelled orders|Exclude|Стерео|Видалы|Выдали заказ|Изба".Split('|')) Same(false, Permit.Erases(calm));
            foreach (string word in EnglishWords.Data.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries))
                if (Permit.Erases(word) && !Regex.IsMatch(word, "^(eliminat|uninstal|effac)")) throw new Exception("английское слово принято за чужое удаление: " + word);
        });

        check("живая проверка: у каждого проверочного вопроса есть статья в справке", () =>
        {
            string Text(string name) { using var reader = new StreamReader(typeof(ZhivayaProverkaTests).Assembly.GetManifestResourceStream(name)); return reader.ReadToEnd(); }
            var articles = new HashSet<string>(Regex.Matches(Text("spravka.json"), "\"id\": *\"([^\"]+)\"").Cast<Match>().Select(m => m.Groups[1].Value));
            string[] lost = Regex.Matches(Text("spravka_voprosy.json"), "\"id\": *\\[([^\\]]*)\\]").Cast<Match>().SelectMany(m => Regex.Matches(m.Groups[1].Value, "\"([^\"]+)\"").Cast<Match>().Select(x => x.Groups[1].Value)).Where(id => !articles.Contains(id)).Distinct().ToArray();
            if (lost.Length > 0) throw new Exception("нет статей: " + string.Join(", ", lost));
        });

        check("живая проверка: в списках фраз нет слов из двух алфавитов", () =>
        {
            foreach (string name in new[] { "nastrojki.txt", "spravka.json", "nastrojki_frazy.json" })
            {
                System.Reflection.Assembly[] homes = { typeof(ZhivayaProverkaTests).Assembly, typeof(Permit).Assembly };
                Stream? stream = homes.Select(a => a.GetManifestResourceStream(name)).FirstOrDefault(s => s != null);
                if (stream == null) throw new Exception("нет списка " + name);
                using var reader = new StreamReader(stream);
                string[] mixed = Regex.Matches(reader.ReadToEnd(), "[A-Za-zА-Яа-яЁё]+").Cast<Match>().Select(m => m.Value).Where(w => Regex.IsMatch(w, "[A-Za-z]") && Regex.IsMatch(w, "[А-Яа-яЁё]")).Distinct().ToArray();
                if (mixed.Length > 0) throw new Exception($"{name}: {string.Join(", ", mixed)}");
            }
        });

        RamkaTests.Run(check);
    }
}
