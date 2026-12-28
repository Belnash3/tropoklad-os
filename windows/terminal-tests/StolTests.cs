using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using Tropo.Terminal;
using Tropo.Terminal.Malysh;

static class StolTests
{
    const string Explorer = "explorer.exe";
    static Thing Item(string name, string kind = "MenuItem") => FakeRoom.T(kind, name, exe: Explorer);
    static Call Call(string tool, params (string Key, object Value)[] args) => new(tool, args.ToDictionary(a => a.Key, a => a.Value));
    static readonly Call Menu = Call("blank", ("right", true)), Click = Call("click", ("number", 1));
    static void Check(bool ok, FakeRoom? room = null)
    {
        if (!ok) throw new Exception(room == null ? "Не совпало" : string.Join(", ", room.Did));
    }

    static Result Run(FakeRoom room, string place, params Call[] calls)
    {
        var steps = new Queue<Call>(calls.Prepend(Call("switch_to", ("name", place))).Append(Call("human")));
        var after = room.After;
        room.After = what =>
        {
            if (what == "перешёл:" + place) (room.Surface, room.Exe) = (Stol.Find(place), Explorer);
            after?.Invoke(what);
        };
        return new Work(room, (_, _) => new Reply { Calls = { steps.Dequeue() } }, _ => { }).Run(place == "desktop" ? "создай на рабочем столе папку Otchety" : "убери поле поиска с панели задач");
    }

    static FakeRoom Desk(bool rename = true, string kind = "Edit")
    {
        var room = new FakeRoom { Over = Item("", "Background") };
        room.After = what =>
        {
            if (!what.StartsWith("нажал:")) return;
            switch (room.Right.Count)
            {
                case 1: room.Things = new() { (room.Over = Item("Создать")) }; break;
                case 2: room.Things = new() { (room.Over = Item("Папку")) }; break;
                case 3:
                    room.Over = Item("", "Background");
                    room.Things = new() { (room.Cursor = Item("Имя", kind)) };
                    room.Cursor.Rename = rename;
                    break;
                case 4: room.Things = new() { Item("Otchety", "ListItem") }; room.Cursor = null; break;
            }
        };
        return room;
    }

    static FakeRoom Bar(bool marked)
    {
        var room = new FakeRoom { Over = Item("", "Background") };
        room.After = what =>
        {
            if (!what.StartsWith("нажал:")) return;
            if (room.Right.Count == 3) { room.Things.Clear(); room.Over = Item("", "Background"); return; }
            room.Over = Item(room.Right.Count is 1 or 4 ? "Поиск" : "Скрыто");
            room.Over.On = marked && room.Right.Count == 5;
            room.Things = new() { room.Over };
        };
        return room;
    }

    public static void Run(Action<string, Action> check)
    {
        Call type = Call("type", ("text", "Otchety")), accept = Call("blank", ("right", false));
        Call done = Call("done", ("answer", "Создал Otchety"), ("seen", "Otchety"));
        check("Папка на столе Windows 10: поле имени названо документом", () =>
        {
            FakeRoom room = Desk(kind: "Document");
            Result result = Run(room, "desktop", Menu, Click, Click, type, accept, done);
            if (!result.Ok || !room.Did.Contains("печатал:Otchety")) throw new Exception(result.Said + " | " + string.Join(", ", room.Did));
            if (result.Said.Contains("без нужного имени")) throw new Exception("Имя вписано, а говорит, что нет");
        });

        check("Папка на столе: имя не вписалось, говорит, что папка осталась", () =>
        {
            Result result = Run(Desk(rename: false), "desktop", Menu, Click, Click, type, accept);
            if (result.Ok || !result.Said.Contains("осталась новая папка без нужного имени")) throw new Exception(result.Said);
        });

        check("При стандартном имени ждём закрытия поля", () =>
        {
            FakeRoom room = Desk();
            var after = room.After!;
            room.After = what =>
            {
                var edit = room.Cursor;
                after(what);
                if (room.Right.Count == 3) room.Cursor!.Text = "Otchety";
                if (room.Right.Count == 4) room.Cursor = edit;
            };
            Check(!Run(room, "desktop", Menu, Click, Click, accept, done).Ok, room);
        });
        check("Без заданного имени берём предложенное Windows", () =>
        {
            FakeRoom room = Desk();
            var after = room.After!;
            room.After = what =>
            {
                after(what);
                if (what == "перешёл:desktop") (room.Surface, room.Exe) = (Surface.Desktop, Explorer);
                if (room.Right.Count == 3) room.Cursor!.Text = "Новая папка (2)";
                if (room.Right.Count == 4) room.Things = new() { Item("Новая папка (2)", "ListItem") };
            };
            var steps = new Queue<Call>(new[] { Call("switch_to", ("name", "desktop")), Menu, Click, Click, accept,
                Call("done", ("answer", "Создал папку"), ("seen", "Новая папка (2)")), Call("human") });
            Result result = new Work(room, (_, _) => new Reply { Calls = { steps.Dequeue() } }, _ => { }).Run("создай папку на рабочем столе");
            Check(result.Ok && room.Right.Count == 4 && room.Did.Count == 5, room);
        });
        check("После выхода со стола старое переименование не мешает завершить работу в Параметрах", () =>
        {
            FakeRoom room = Desk();
            var after = room.After!;
            room.After = what =>
            {
                after(what);
                if (!what.StartsWith("настройки:")) return;
                room.Surface = Surface.Window;
                room.Exe = Permit.Settings;
                room.Things = new() { FakeRoom.T("Text", "Ночной свет", exe: Permit.Settings) };
            };
            Result result = Run(room, "desktop", Menu, Click, Click, type, Call("open_settings", ("page", "Ночной свет")),
                Call("done", ("answer", "Открыл Параметры"), ("seen", "Ночной свет")));
            Check(result.Ok, room);
        });
        check("На столе после ввода подсказываем только blank, без щелчка по значку", () =>
        {
            FakeRoom room = Desk();
            room.Surface = Surface.Desktop;
            room.Exe = Explorer;
            var steps = new Queue<Call>(new[] { Menu, Click, Click, type, Call("human") });
            string response = "";
            new Work(room, (talk, _) =>
            {
                if (steps.Count == 1) response = (string)talk.OfType<Dictionary<string, object>>().Last(m => m.ContainsKey("tool_call_id"))["content"];
                return new Reply { Calls = { steps.Dequeue() } };
            }, _ => { }).Run("создай папку Otchety на рабочем столе");
            Check(response.Contains("blank right=false") && !response.Contains("другому элементу"), room);
        });
        check("Справка отвечает на вопросы о папке и ночном свете", () =>
        {
            Check(Spravka.Book.Answer("как создать папку на рабочем столе") != null);
            Check(Spravka.Book.Answer("как включить ночной свет") != null);
        });
        check("Неудачный переход не сбрасывает ввод имени", () =>
        {
            FakeRoom room = Desk();
            Result result = Run(room, "desktop", Menu, Click, Click, type, Call("open_settings", ("page", "zzzzzz")), accept, done);
            Check(result.Ok && room.Right.Count == 4, room);
        });
        check("До выделения проверяем доступность поля и программу", () =>
        {
            foreach (bool disabled in new[] { true, false })
            {
                FakeRoom room = Desk();
                var after = room.After!;
                room.After = what =>
                {
                    after(what);
                    if (room.Right.Count != 3) return;
                    if (disabled) room.Cursor!.Can = false;
                    else room.Cursor = new Thing("other/explorer.exe", "Edit", "", "Имя", room.Cursor!.Box) { Rename = true };
                };
                Run(room, "desktop", Menu, Click, Click, type);
                Check(room.Did.Count == 4, room);
            }
        });
        check("Нет фона панели — не открываем другие программы", () =>
        {
            var room = new FakeRoom();
            Run(room, "taskbar", Menu, Call("open_settings", ("page", "Панель задач")));
            Check(room.Did.Count == 1, room);
        });
        check("Остановка во время ввода не принимает имя", () =>
        {
            FakeRoom room = Desk();
            room.Touch = "печатал:";
            Result result = Run(room, "desktop", Menu, Click, Click, type, accept, done);
            Check(!result.Ok && result.Said.Contains("Остановился") && room.Did.Last() == "клавиша:ctrl+a", room);
        });
        check("Вопрос Windows после принятия имени не подтверждает папку", () =>
        {
            FakeRoom room = Desk();
            var after = room.After!;
            room.After = what =>
            {
                after(what);
                if (room.Right.Count == 4)
                {
                    room.Surface = Surface.Window;
                    room.Things = new() { Item("Otchety", "Text"), Item("Да", "Button") };
                }
            };
            Result result = Run(room, "desktop", Menu, Click, Click, type, accept, done);
            Check(!result.Ok && room.Right.Count == 4, room);
        });
        check("Отмеченное Скрыто только проверяем", () =>
        {
            FakeRoom room = Bar(false);
            var after = room.After!;
            room.After = what => { after(what); if (room.Right.Count == 2) room.Over!.On = true; };
            Result result = Run(room, "taskbar", Menu, Click, Click, Call("done", ("answer", "Уже скрыто"), ("seen", "Скрыто")));
            Check(result.Ok && room.Right.Count == 2, room);
        });
        check("Повторный переход на тот же стол не сбрасывает переименование", () =>
        {
            FakeRoom room = Desk();
            Result result = Run(room, "desktop", Menu, Click, Click, type, Call("switch_to", ("name", "desktop")), accept, done);
            Check(result.Ok && room.Right.Count == 4, room);
        });
        check("Переключатель помнит прежнее значение через стол", () =>
        {
            Thing light = new(Permit.Settings, "CheckBox", "SystemSettings_Display_Test", "Свет", new Rectangle(100, 100, 80, 30)) { On = true };
            var room = new FakeRoom { Exe = Permit.Settings, Things = new() { light } };
            room.After = what =>
            {
                if (what.StartsWith("нажал:")) (light.On, light.Off) = (false, true);
                if (what == "перешёл:desktop") (room.Surface, room.Exe, room.Things) = (Surface.Desktop, Explorer, new());
                if (what == "перешёл:systemsettings") (room.Surface, room.Exe, room.Things) = (Surface.Window, Permit.Settings, new() { light });
            };
            var steps = new Queue<Call>(new[] { Click, Call("switch_to", ("name", "desktop")), Call("switch_to", ("name", "systemsettings")), Call("human") });
            Result result = new Work(room, (_, _) => new Reply { Calls = { steps.Dequeue() } }, _ => { }).Run("выключи свет и вернись");
            Check(result.Said.Contains("было включено, стало выключено"), room);
        });
        check("Пропавшее меню не даёт нажать пункт другого меню", () =>
        {
            FakeRoom room = Desk();
            room.After = _ => room.Things.Clear();
            var steps = new Queue<Call>(new[] { Call("switch_to", ("name", "desktop")), Menu, Call("wait"), Click, Call("human") });
            new Work(room, (_, _) =>
            {
                if (steps.Count == 5) (room.Surface, room.Exe) = (Surface.Desktop, Explorer);
                if (steps.Count == 3) room.Things.Add(room.Over = Item("Создать"));
                return new Reply { Calls = { steps.Dequeue() } };
            }, _ => { }).Run("создай папку на рабочем столе");
            Check(room.Right.Count == 1, room);
        });
        check("Не принимаем имя, если поле сменилось после печати", () =>
        {
            FakeRoom room = Desk();
            var after = room.After!;
            room.After = what => { after(what); if (what.StartsWith("печатал:")) room.Cursor = null; };
            Check(!Run(room, "desktop", Menu, Click, Click, type, accept, done).Ok && room.Right.Count == 3, room);
        });
        check("Старое имя с другой отметкой выбора не подтверждает создание", () =>
        {
            FakeRoom room = Desk();
            Thing old = Item("Otchety", "ListItem");
            old.On = true;
            room.Things.Add(old);
            Check(!Run(room, "desktop", Menu, Click, Click, type, accept, done).Ok, room);
        });
        check("Во время переименования нельзя открыть новое меню", () =>
        {
            FakeRoom room = Desk();
            Run(room, "desktop", Menu, Click, Click, type, Menu);
            Check(room.Right.Count == 3, room);
        });
        check("Нет пункта Поиск — не переходим в Параметры", () =>
        {
            FakeRoom room = Bar(false);
            room.After = what => { if (what.StartsWith("нажал:")) room.Things.Add(room.Over = Item("Параметры панели задач")); };
            Result result = Run(room, "taskbar", Menu, Call("open_settings", ("page", "Панель задач")));
            Check(!result.Ok && room.Did.Count == 2, room);
        });
        check("Со стола в Параметры и обратно — запрет страницы остаётся", () =>
        {
            var room = new FakeRoom();
            room.After = what =>
            {
                if (what == "перешёл:desktop") (room.Surface, room.Exe, room.Things) = (Surface.Desktop, Explorer, new());
                else if (what.StartsWith("настройки:") || what == "перешёл:systemsettings")
                    (room.Surface, room.Exe, room.Things) = (Surface.Window, Permit.Settings, new() { new Thing(Permit.Settings, "CheckBox", "SystemSettings_Display_Test", "Экран", new Rectangle(100, 100, 80, 30)) { On = true } });
            };
            Run(room, "desktop", Call("open_settings", ("page", "Удалённый рабочий стол")), Call("switch_to", ("name", "desktop")), Call("switch_to", ("name", "systemsettings")), Click);
            Check(room.Did.Count == 4 && room.Right.Count == 0, room);
        });
        foreach (QuietResult mode in new[] { QuietResult.Unsupported, QuietResult.Sent, QuietResult.Verified })
            check("Ночной свет, ответ после нажатия и защита от повтора — " + mode, () =>
            {
                Thing Button(string name) => new(Permit.Settings, "Button", "SystemSettings_Display_BlueLight_ManualToggle_Button", name, new Rectangle(100, 100, 80, 30));
                var room = new FakeRoom { Exe = Permit.Settings, Things = new() { Button("Выключить сейчас") } };
                int pressed = 0;
                void Press() => room.Things[0] = Button(++pressed == 1 ? "Включить сейчас" : "Выключить сейчас");
                room.OnQuiet = _ => { if (mode != QuietResult.Unsupported) Press(); return mode; };
                room.After = what => { if (what.StartsWith("нажал:")) Press(); };
                var steps = new Queue<Call>(new[] { Click, Click, Call("done", ("answer", "Выключил ночной свет"), ("seen", "Включить сейчас")), Call("human") });
                string response = "", screen = "";
                Result result = new Work(room, (talk, _) =>
                {
                    if (steps.Count == 3)
                    {
                        var messages = talk.OfType<Dictionary<string, object>>().ToList();
                        response = (string)messages.Last(m => m.ContainsKey("tool_call_id"))["content"];
                        screen = new System.Web.Script.Serialization.JavaScriptSerializer().Serialize(messages.Last()["content"]);
                    }
                    return new Reply { Calls = { steps.Dequeue() } };
                }, _ => { }).Run("выключи ночной свет");
                Check(response.Contains("Выключить сейчас") && (mode == QuietResult.Sent ? response.Contains("Передал") : response.Contains("сделал: нажал")));
                Check(screen.Contains("Включить сейчас") && screen.Contains("стало выключено") && screen.Contains("не нажимай"));
                Check(pressed == 1 && result.Ok && result.Said.Contains("было включено, стало выключено"), room);
            });
        check("Quiet не отправил команду — не приписываем изменение себе", () =>
        {
            var room = new FakeRoom { Exe = Permit.Settings, OnQuiet = _ => QuietResult.Changed };
            room.Things.Add(new Thing(Permit.Settings, "Button", "SystemSettings_Display_BlueLight_ManualToggle_Button", "Выключить сейчас", new Rectangle(100, 100, 80, 30)));
            var steps = new Queue<Call>(new[] { Click, Call("human") });
            Result result = new Work(room, (_, _) => new Reply { Calls = { steps.Dequeue() } }, _ => { }).Run("выключи ночной свет");
            Check(room.Right.Count == 0 && !result.Said.Contains("было"), room);
        });
        check("Обе просьбы доходят до нейросети без открытия папки и переключения виртуального стола", () =>
        {
            foreach (string task in new[] { "убери поиск с панели задач", "выключи ночной свет", "создай папку на рабочем столе", "создай на рабочем столе папку Otchety", "убери поле поиска с панели задач" })
            {
                var route = Phrases.Decide(task, task, _ => 1, true);
                Check(route.Talk && route.Quick == null && route.Ask == "" && Spravka.Book.Answer(task) == null);
            }
        });
        check("При возврате сверяем процесс рамки и помним развёрнутое окно", () =>
        {
            var pane = new Pane { Process = 40, FrameProcess = 41, Maximized = true };
            Check(pane.SameFrame(41) && !pane.SameFrame(40) && !pane.SameFrame(0) && pane.RestoreCommand == 3);
            pane.Maximized = false;
            Check(pane.RestoreCommand == 9);
        });
        check("При ранней остановке ждём сворачивания и возвращаем окна снизу вверх один раз", () =>
        {
            Pane upper = new(), lower = new();
            var down = new List<Pane> { upper, lower };
            var restored = new List<Pane>();
            int elapsed = 0;
            bool Waiting(Pane p) => p == lower && elapsed < 100;
            void Restore(Pane p) { if (!Waiting(p)) restored.Add(p); }
            Stol.Restore(down, Waiting, Restore, ms => elapsed += ms);
            Stol.Restore(down, Waiting, Restore, ms => elapsed += ms);
            Check(restored.SequenceEqual(new[] { lower, upper }) && down.Count == 0);
        });
        check("Для фона должны совпасть класс окна и тип элемента", () =>
        {
            Check(Stol.Background(Surface.Desktop, "SysListView32", "List"));
            Check(!Stol.Background(Surface.Desktop, "SysListView32", "ListItem"));
            Check(Stol.Background(Surface.Taskbar, "MSTaskListWClass", "ToolBar"));
            Check(!Stol.Background(Surface.Taskbar, "MSTaskListWClass", "Button"));
            foreach (string child in new[] { "Start", "TrayNotifyWnd", "TrayClockWClass", "ToolbarWindow32", "TrayShowDesktopButtonWClass", "" })
                Check(!Stol.Background(Surface.Taskbar, child, "Pane"));
        });
        check("Стол и панели отличим от окна папки", () =>
        {
            Check(Stol.Kind("Progman") == Surface.Desktop && Stol.Kind("WorkerW") == Surface.Desktop);
            Check(Stol.Kind("Shell_TrayWnd") == Surface.Taskbar && Stol.Kind("Shell_SecondaryTrayWnd") == Surface.Taskbar);
            Check(Stol.Kind("CabinetWClass") == Surface.Window && Stol.Find("explorer") == Surface.Window);
            Check(Stol.Menu("#32768") && Stol.Menu("Microsoft.UI.Content.PopupWindowSiteBridge") && !Stol.Menu("CabinetWClass"));
        });
        check("Из окон оболочки берём только своё новое меню и подменю", () =>
        {
            var root = new Pane { Handle = new IntPtr(1), Process = 42, Kind = "Progman" };
            var menu = new Pane { Handle = new IntPtr(2), Process = 42, Kind = "#32768" };
            var sub = new Pane { Handle = new IntPtr(3), Process = 42, Kind = "Microsoft.UI.Content.PopupWindowSiteBridge" };
            Check(Stol.Popup(root, menu, new()) && Stol.Popup(root, sub, new()));
            Check(!Stol.Popup(root, menu, new() { menu.Handle }));
            menu.Process++;
            sub.Through = true;
            Check(!Stol.Popup(root, menu, new()) && !Stol.Popup(root, sub, new()));
        });
        check("Папка на столе, имя целиком, принять мышью", () =>
        {
            FakeRoom room = Desk();
            Result result = Run(room, "desktop", Menu, Click, Click, Call("type", ("text", "Otchety")), Call("blank", ("right", false)), Call("done", ("answer", "Создал Otchety"), ("seen", "Otchety")));
            Check(result.Ok && room.Right.SequenceEqual(new[] { true, false, false, false }) && room.Did.Skip(4).SequenceEqual(new[] { "клавиша:ctrl+a", "печатал:Otchety", "нажал:500,500" }), room);
        });
        check("Поиск и вложенное меню на панели", () =>
        {
            Call done = Call("done", ("answer", "Поиск скрыт"), ("seen", "Скрыто"));
            foreach (bool marked in new[] { false, true })
            {
                FakeRoom room = Bar(marked);
                Result result = Run(room, "taskbar", Menu, Click, Click, Menu, Click, done);
                Check(result.Ok == marked && room.Right.SequenceEqual(new[] { true, false, false, true, false }), room);
            }
        });
        check("Имя в поле ещё не доказывает создание папки", () =>
        {
            FakeRoom room = Desk();
            Action<string>? after = room.After;
            room.After = what => { after!(what); if (what.StartsWith("печатал:")) room.Cursor!.Text = "Otchety"; };
            Result result = Run(room, "desktop", Menu, Click, Click, Call("type", ("text", "Otchety")), Call("done", ("answer", "Создал Otchety"), ("seen", "Otchety")));
            Check(!result.Ok && room.Did.Last() == "печатал:Otchety", room);
        });
        check("Фокус ушёл после выделения имени", () =>
        {
            FakeRoom room = Desk();
            Action<string>? after = room.After;
            room.After = what => { after!(what); if (what == "клавиша:ctrl+a") room.Cursor = Item("Поиск", "Edit"); };
            Run(room, "desktop", Menu, Click, Click, Call("type", ("text", "Otchety")));
            Check(room.Did.Last() == "клавиша:ctrl+a", room);
        });
        check("Похожее поле переименования в той же точке не годится", () =>
        {
            FakeRoom room = Desk();
            Action<string>? after = room.After;
            room.After = what =>
            {
                after!(what);
                if (what != "клавиша:ctrl+a") return;
                room.Cursor = Item("Имя", "Edit");
                room.Cursor.Rename = true;
                room.Cursor.EditWindow = new IntPtr(100);
            };
            Run(room, "desktop", Menu, Click, Click, Call("type", ("text", "Otchety")));
            Check(room.Did.Last() == "клавиша:ctrl+a", room);
        });
        check("Остановка во время щелчка прекращает цепочку", () =>
        {
            FakeRoom room = Desk();
            room.Touch = "нажал:140,115";
            Result result = Run(room, "desktop", Menu, Click, Click, Call("type", ("text", "Otchety")));
            Check(!result.Ok && result.Said.Contains("Остановился") && room.Did.Count == 2, room);
        });
        check("В окне Проводника остаются обычные правила", () =>
        {
            var room = new FakeRoom { Things = new() { Item("Вид", "Button") } };
            Run(room, "explorer", Menu, Click);
            Check(room.Right.SequenceEqual(new[] { false }), room);
        });
        check("На панели не печатаем даже при похожем поле, не листаем и не запускаем значки", () =>
        {
            var room = new FakeRoom { Cursor = Item("Имя", "Edit"), Things = new() { Item("Поиск", "Button") } };
            room.Cursor.Rename = true;
            Run(room, "taskbar", Call("type", ("text", "Otchety")), Call("scroll"), Click);
            Check(room.Did.Count == 1, room);
        });
        check("Пароль на экране запрещает даже щелчок по фону", () =>
        {
            FakeRoom room = Desk();
            room.Things.Add(Item("Пароль", "Edit"));
            Run(room, "desktop", Menu);
            Check(room.Did.Count == 1, room);
        });
        check("Запреты действуют и в меню", () =>
        {
            foreach (string name in new[] { "Удалить", "Свойства", "Диспетчер задач", "Закрепить", "Корзина", "Завершение работы", "Пуск", "Скрыто", "Открыть", "Search settings" })
            {
                var room = new FakeRoom { Over = Item("", "Background") };
                room.After = what => { if (what.StartsWith("нажал:")) room.Things = new() { (room.Over = Item(name)) }; };
                Run(room, "taskbar", Menu, Click);
                Check(room.Did.Count == 2, room);
            }
        });
        check("Кнопка, значок, неизвестное место и перекрытие не фон", () =>
        {
            foreach (Thing? over in new[] { Item("Пуск", "Button"), Item("Почта", "ListItem"), Item("Уведомления", "Pane"), null })
            {
                var room = new FakeRoom { Over = over };
                Run(room, "taskbar", Menu);
                Check(room.Did.Count == 1, room);
            }
            FakeRoom covered = Desk();
            covered.Covered = true;
            Run(covered, "desktop", Menu);
            Check(covered.Did.Count == 1, covered);
        });
        check("Пустое место на вертикальной панели слева от главного экрана", () =>
        {
            var area = new Rectangle(-1000, 0, 40, 900);
            var busy = new Thing(Explorer, "Button", "", "Пуск", new Rectangle(-1000, 0, 40, 500));
            Point at = Stol.Points(area, new() { busy }).First();
            Check(area.Contains(at) && !busy.Box.Contains(at) && !Stol.Points(busy.Box, new() { busy }).Any());
        });
        check("Не обойти через точку, клавишу, двойной щелчок или подмену", () =>
        {
            foreach (Call call in new[] { Call("click_at", ("x", 100), ("y", 100)), Call("key", ("name", "enter")), Call("click", ("number", 1), ("twice", true)), Call("click", ("number", 1), ("right", true)), Click })
            {
                FakeRoom room = Desk();
                Action<string>? after = room.After;
                room.After = what => { after!(what); if (call == Click && room.Right.Count == 1) room.Over = Item("Удалить"); };
                Run(room, "desktop", Menu, call);
                Check(room.Did.Count == 2, room);
            }
        });
        check("Имя только в переименовании, запреты Проводника сохранены", () =>
        {
            foreach (string text in new[] { "Otchety", "CON", "a.lnk", "x/y", "x.exe" })
            {
                FakeRoom room = Desk(text != "Otchety");
                Run(room, "desktop", Menu, Click, Click, Call("type", ("text", text)));
                Check(room.Did.Count == 4, room);
            }
        });
    }
}
