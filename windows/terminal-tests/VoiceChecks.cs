using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Tropo.Terminal.Malysh;

namespace Tropo.Terminal.Tests;

/// <summary>Кнопка микрофона без микрофона: вместо tropo-golos.exe подставная программа.</summary>
internal static class VoiceChecks
{
    static int _checks;

    static void Check(bool condition, string description)
    {
        _checks++;
        if (!condition) throw new Exception("Не прошла проверка: " + description);
    }

    static void Equal<T>(T expected, T actual, string description)
    {
        Check(EqualityComparer<T>.Default.Equals(expected, actual),
            $"{description}. Ожидалось: {expected}. Получено: {actual}.");
    }

    sealed class Fake : IVoiceProcess
    {
        Action<string?>? _receive;
        readonly JavaScriptSerializer _json = new();
        internal readonly List<string> Lines = new();
        internal bool Started, Closed, FailStart, FailWrite;

        public void Start(Action<string?> receive)
        {
            if (FailStart) throw new IOException("Нет файла");
            Started = true;
            _receive = receive;
        }

        public void Write(string line)
        {
            if (FailWrite) throw new IOException("Нет связи");
            if (Closed) throw new InvalidOperationException("Уже закрыт");
            if (line.Contains("\n") || line.Contains("\r"))
                throw new Exception("В команде есть лишний перенос строки.");
            _json.Deserialize<Dictionary<string, object>>(line);
            Lines.Add(line);
        }

        internal string[] Commands => Lines.Select(line =>
            (string)_json.Deserialize<Dictionary<string, object>>(line)["do"]).ToArray();

        internal string[] Words
        {
            get
            {
                string line = Lines.Last(s =>
                    (string)_json.Deserialize<Dictionary<string, object>>(s)["do"] == "hints");
                var words = (IEnumerable)_json.Deserialize<Dictionary<string, object>>(line)["words"];
                return words.Cast<string>().ToArray();
            }
        }

        internal void Emit(string line) => _receive!(line);
        internal void Die() => _receive!(null);
        internal void Ready() => Emit("{\"is\":\"ready\"}");
        internal void Listening() => Emit("{\"is\":\"listening\"}");
        internal void Text(string text) => Emit(_json.Serialize(new { @is = "text", text, ms = 800, loud = 40 }));
        public void Dispose() => Closed = true;
    }

    sealed class Rig : IDisposable
    {
        internal readonly List<Fake> Children = new();
        internal readonly List<(string Text, Voice.ActionKind Action)> Results = new();
        internal readonly List<string> Notices = new();
        internal readonly Queue<Action> Pending = new();
        internal readonly Voice Voice;
        internal bool Busy, Delay, FailStart;
        internal int Now, Changes;
        internal Fake Child => Children[Children.Count - 1];

        internal Rig()
        {
            Voice = new Voice(() =>
            {
                var child = new Fake { FailStart = FailStart };
                Children.Add(child);
                return child;
            }, act =>
            {
                if (Delay) Pending.Enqueue(act);
                else act();
            }, () => Busy, () => Now);
            Voice.Heard += (text, action) => Results.Add((text, action));
            Voice.Notice += text => Notices.Add(text);
            Voice.Changed += () => Changes++;
        }

        internal void Drain()
        {
            while (Pending.Count > 0) Pending.Dequeue()();
        }

        internal void Listen(Voice.Hold source = Tropo.Terminal.Malysh.Voice.Hold.Mouse)
        {
            int before = Children.Count;
            Voice.Press(source);
            if (Children.Count > before) Child.Ready();
            Child.Listening();
        }

        internal void Say(string text, Voice.Hold source = Tropo.Terminal.Malysh.Voice.Hold.Mouse)
        {
            Listen(source);
            Voice.Release(source);
            Child.Text(text);
        }

        public void Dispose() => Voice.Dispose();
    }

    static void LazyAndProtocol()
    {
        using var r = new Rig();
        Equal(0, r.Children.Count, "До первого нажатия нет процесса");
        r.Voice.SetApps(new[] { "Блокнот", "Моя программа" }, new[] { "блокнот" });
        Equal(0, r.Children.Count, "Подсказки не запускают процесс");

        r.Voice.Press(Voice.Hold.None);
        Equal(0, r.Children.Count, "Пустой источник не запускает процесс");
        r.Voice.Press(Voice.Hold.Mouse);
        Equal(1, r.Children.Count, "Первое нажатие запускает процесс");
        Check(r.Child.Started, "Процесс запущен");
        Equal(Voice.Stage.Loading, r.Voice.State, "Ожидание ready");
        Equal(0, r.Child.Lines.Count, "До ready команд нет");

        r.Voice.Press(Voice.Hold.Mouse);
        r.Voice.Press(Voice.Hold.Space);
        Equal(1, r.Children.Count, "Повторное нажатие не дублирует процесс");
        r.Child.Ready();
        Equal("hints,start", string.Join(",", r.Child.Commands), "Подсказки перед start");
        Check(r.Child.Words.Contains("Моя программа"), "Подсказка из Пуска");
        Check(r.Child.Words.Contains("стоп"), "Подсказка для остановки");
        Equal(Voice.Stage.Starting, r.Voice.State, "Ждём listening");
        r.Child.Ready();
        Equal(2, r.Child.Lines.Count, "Повторный ready не запускает запись");

        r.Child.Listening();
        Equal(Voice.Stage.Listening, r.Voice.State, "Слушаем");
        int before = r.Changes;
        r.Child.Emit("{\"is\":\"level\",\"value\":42}");
        Equal(42, r.Voice.Level, "Уровень звука");
        Check(r.Changes > before, "Уровень просит перерисовать кнопку");
        r.Child.Emit("{\"is\":\"level\",\"value\":120}");
        Equal(100, r.Voice.Level, "Верхняя граница уровня");
        r.Child.Emit("{\"is\":\"level\",\"value\":-3}");
        Equal(0, r.Voice.Level, "Нижняя граница уровня");
        r.Child.Emit("{\"is\":\"level\",\"value\":\"99\"}");
        Equal(0, r.Voice.Level, "Строка не становится уровнем");

        r.Voice.Release(Voice.Hold.Space);
        Equal(Voice.Stage.Listening, r.Voice.State, "Чужая кнопка не останавливает запись");
        r.Voice.Release(Voice.Hold.Mouse);
        r.Voice.Release(Voice.Hold.Mouse);
        Equal("hints,start,stop", string.Join(",", r.Child.Commands), "Один stop");
        Equal(Voice.Stage.Recognising, r.Voice.State, "Распознаём после отпускания");
        Equal(0, r.Voice.Level, "Уровень погашен");
        r.Voice.Press(Voice.Hold.Global);
        Equal(3, r.Child.Lines.Count, "Вторая просьба не смешивается с первой");
        r.Child.Text("  Открой блокнот!  ");
        Equal(1, r.Results.Count, "Получен один результат");
        Equal("Открой блокнот!", r.Results[0].Text, "Сохраняем услышанные слова");
        Equal(Voice.ActionKind.Send, r.Results[0].Action, "Известная программа");
        Equal(Voice.Stage.Idle, r.Voice.State, "Готов к следующей записи");
        r.Child.Text("удали всё");
        Equal(1, r.Results.Count, "Повторный результат не принимается");

        r.Say("громкость 30", Voice.Hold.Space);
        r.Say("таймер 10 минут", Voice.Hold.Global);
        Equal(1, r.Children.Count, "Снова используем готовый процесс");
        Equal(3, r.Results.Count, "Работают все три способа нажатия");
        Equal(1, r.Child.Commands.Count(c => c == "hints"), "Не повторяем старые подсказки");
    }

    static void EarlyRelease()
    {
        using var r = new Rig();
        r.Voice.Press(Voice.Hold.Global);
        r.Voice.Release(Voice.Hold.Global);
        r.Child.Ready();
        Check(!r.Child.Commands.Contains("start"), "После раннего отпускания запись не начинается");
        Check(!r.Voice.Active, "После раннего отпускания можно повторить");
        Check(r.Notices.Count > 0, "Человек узнаёт, что надо повторить");

        r.Voice.Press(Voice.Hold.Space);
        r.Voice.Release(Voice.Hold.Space);
        Equal("hints,start,stop", string.Join(",", r.Child.Commands), "Отпускание до listening");
        r.Child.Listening();
        Equal(Voice.Stage.Recognising, r.Voice.State, "Поздний listening не возобновляет запись");
        r.Child.Emit("{\"is\":\"empty\",\"why\":\"short\"}");
        Check(!r.Voice.Active, "Короткая запись закончена");
    }

    static void Cancellation()
    {
        using var r = new Rig();
        r.Listen();
        Fake old = r.Child;
        r.Voice.Cancel();
        Equal("hints,start,cancel,quit", string.Join(",", old.Commands), "Отмена и завершение старой записи");
        Check(old.Closed, "Старый процесс закрыт");
        Check(!r.Voice.Active, "После отмены не слушаем");
        Equal(0, r.Voice.Level, "После отмены нет уровня");

        r.Listen(Voice.Hold.Space);
        r.Voice.Release(Voice.Hold.Space);
        old.Text("громкость 100");
        old.Die();
        Equal(0, r.Results.Count, "Поздний ответ после отмены отброшен");
        Equal(2, r.Children.Count, "Старый процесс не вызывает перезапуск");
        r.Child.Text("тише");
        Equal(1, r.Results.Count, "Новая запись работает");
        Equal("тише", r.Results[0].Text, "Старая запись не подменила новую");

        r.Listen();
        r.Voice.Release(Voice.Hold.Mouse);
        Fake recognising = r.Child;
        r.Voice.Cancel();
        recognising.Text("удали файл");
        Equal(1, r.Results.Count, "Отмена во время распознавания");

        r.Voice.Press(Voice.Hold.Global);
        Fake loading = r.Child;
        r.Voice.Cancel();
        loading.Ready();
        Check(!loading.Commands.Contains("start"), "Отмена во время загрузки");
    }

    static void Restarts()
    {
        using var r = new Rig();
        r.Listen();
        Fake first = r.Child;
        first.Die();
        Equal(2, r.Children.Count, "Один автоматический перезапуск");
        Check(first.Closed, "Умерший процесс убран");
        Check(!r.Voice.Active, "Потерянная запись не продолжается");
        r.Child.Ready();
        Check(!r.Child.Commands.Contains("start"), "Микрофон сам не включился");
        first.Die();
        Equal(2, r.Children.Count, "Повторное уведомление о смерти отброшено");
        r.Child.Die();
        Equal(2, r.Children.Count, "Второго автоматического перезапуска нет");

        r.Say("таймер 5 минут");
        Equal(3, r.Children.Count, "Человек может запустить голос снова");
        Equal(1, r.Results.Count, "После ручного запуска распознаём");

        using var w = new Rig();
        w.Listen();
        w.Child.FailWrite = true;
        w.Voice.Release(Voice.Hold.Mouse);
        Equal(2, w.Children.Count, "Обрыв записи в stdin вызывает перезапуск");
        Equal(0, w.Results.Count, "Обрыв не создаёт просьбу");

        using var missing = new Rig { FailStart = true };
        missing.Voice.Press(Voice.Hold.Mouse);
        Check(!missing.Voice.Active, "Неудачный запуск завершает попытку");
        Check(missing.Child.Closed, "Неудачный запуск убран");
        Equal(1, missing.Notices.Count, "При ошибке запуска есть объяснение");
    }

    static void BusyAndStop()
    {
        using var r = new Rig { Busy = true };
        r.Say("да");
        r.Say("нет");
        r.Say("громкость 50");
        r.Say("отправь письмо");
        r.Say("не стоп");
        r.Say("стоп и удали файл");
        Equal(0, r.Results.Count, "Во время работы нет команд и голосовых согласий");

        r.Say("СТОП!");
        Equal(1, r.Results.Count, "Точное слово остановки принимается");
        Equal(Voice.ActionKind.Stop, r.Results[0].Action, "Остановка идёт отдельно от Send");

        r.Listen();
        r.Busy = false;
        r.Voice.Release(Voice.Hold.Mouse);
        r.Child.Text("громкость 80");
        Equal(1, r.Results.Count, "Ограничение действует до конца записи");

        r.Listen();
        r.Busy = true;
        r.Voice.Tick();
        r.Busy = false;
        r.Voice.Release(Voice.Hold.Mouse);
        r.Child.Text("открой калькулятор");
        Equal(1, r.Results.Count, "Работа началась и закончилась посреди записи");

        r.Listen();
        r.Voice.Release(Voice.Hold.Mouse);
        r.Busy = true;
        r.Child.Text("да");
        Equal(1, r.Results.Count, "Вопрос появился во время распознавания");

        r.Busy = false;
        r.Listen();
        r.Voice.Restrict();
        r.Voice.Release(Voice.Hold.Mouse);
        r.Child.Text("тише");
        Equal(1, r.Results.Count, "Ограничение из окна сохраняется");
    }

    static void Safety()
    {
        var known = new HashSet<string>(StringComparer.Ordinal) { "калькулятор", "блокнот" };
        string[] simple =
        {
            "открой калькулятор", "запусти блокнот", "открой папку загрузки",
            "громкость 30", "поставь громкость на 50 процентов", "сделай тише",
            "включи звук", "выключи звук", "пауза", "следующий трек",
            "таймер 10 минут", "засеки пять минут", "покажи напоминания",
            "второй рабочий стол",
        };
        foreach (string text in simple)
            Equal(Voice.ActionKind.Send, Voice.Decide(text, false, known), text);

        string[] review =
        {
            "удали файл", "удали все напоминания", "сними все напоминания",
            "очисти корзину", "снеси программу", "забудь ключ",
            "поставь vlc", "установи Телеграм", "скачай браузер",
            "закрой блокнот", "закрой все программы", "заверши процесс",
            "перезагрузи компьютер", "перезапусти проводник", "выключи компьютер",
            "оплати заказ", "купи билет", "переведи деньги",
            "отправь письмо", "отошли сообщение", "напиши маме в Телеграм",
            "сделай: открой калькулятор", "выполни за меня: нажми кнопку",
            "поработай мышью: открой папку", "порули: нажми да",
            "открой калькулятор и удали файл", "громкость 30 и отправь сообщение",
            "открой неизвестную программу", "открой сайт example.org",
            "напомни через пять минут отправить письмо",
            "как удалить программу?", "да", "согласен", "ключ", "непонятная просьба",
            "открой калькулятор?", "таймер 5 минут\nудали файл",
        };
        foreach (string text in review)
            Equal(Voice.ActionKind.Review, Voice.Decide(text, false, known), text);

        foreach (string text in simple.Concat(review))
            Equal(Voice.ActionKind.Ignore, Voice.Decide(text, true, known), "Во время работы: " + text);

        Equal(Voice.ActionKind.Ignore, Voice.Decide("", false, known), "Пустая строка");
        Equal(Voice.ActionKind.Stop, Voice.Decide("стоп.", true, known), "Стоп с точкой");
        Equal(Voice.ActionKind.Review,
            Voice.Decide("открой калькулятор", false, new HashSet<string>()),
            "До получения списка программ не угадываем");

        using var r = new Rig();
        r.Say("Удали файл");
        Equal(Voice.ActionKind.Review, r.Results.Single().Action, "Опасная просьба остаётся для Enter");
        Equal("Удали файл", r.Results.Single().Text, "Для проверки передаём исходный текст");
    }

    static void HintsAndApps()
    {
        var apps = new Apps(() => new List<App>
        {
            new("Калькулятор", "Microsoft.WindowsCalculator_123"),
            new("Блокнот", "WindowsNotepad"),
            new("Блокнот", "another-id"),
            new("Редактор «Ёж»", "example", @"C:\Личное\Редактор.exe"),
            new("Удалить программу", "uninstall"),
            new("Readme", "readme"),
            new("", "empty"),
        });
        var list = apps.VoiceNames();
        Check(list.Names.Contains("Редактор «Ёж»"), "Названия установленных программ");
        Check(list.Aliases.Contains("калькулятор"), "Найден русский псевдоним");
        Check(list.Aliases.Contains("блокнот"), "Найден второй русский псевдоним");
        Check(!list.Aliases.Contains("хром"), "Нет псевдонима отсутствующей программы");
        Equal(1, list.Names.Count(n => n == "Блокнот"), "Дубликаты убраны");
        Check(!list.Names.Any(n => n.Contains("Удалить") || n == "Readme"), "Фильтры Apps сохранены");

        string[] hints = Voice.Hints(list.Names.Concat(new[]
        {
            "  БЛОКНОТ  ", " ", "плохое\nимя", new string('я', 101), "Программа \"А\"",
        }));
        Equal(1, hints.Count(n => n.Equals("блокнот", StringComparison.OrdinalIgnoreCase)), "Одинаковые подсказки");
        Check(hints.Contains("Программа \"А\""), "Кавычки в названии");
        Check(!hints.Any(n => n.Contains("\n") || n.Length > 100 || n.Length == 0), "Фильтр подсказок");
        Check(!hints.Any(n => n.Contains("Личное") || n.Contains("another-id")), "Нет путей и идентификаторов");
        Equal(512, Voice.Hints(Enumerable.Range(0, 1000).Select(i => "Игра " + i)).Length, "Предел подсказок");

        using var r = new Rig();
        r.Listen();
        r.Voice.SetApps(list.Names, list.Aliases);
        Equal(1, r.Child.Commands.Count(c => c == "hints"), "Не меняем подсказки посреди записи");
        r.Voice.Release(Voice.Hold.Mouse);
        r.Child.Text("открой калькулятор");
        r.Listen();
        Equal(2, r.Child.Commands.Count(c => c == "hints"), "Новые подсказки у следующей записи");
        Check(r.Child.Words.Contains("Редактор «Ёж»"), "Русские буквы дошли до процесса");
    }

    static void EmptyErrorAndBadInput()
    {
        using var r = new Rig();
        foreach (string why in new[] { "silence", "short", "quiet" })
        {
            r.Listen();
            r.Voice.Release(Voice.Hold.Mouse);
            r.Child.Emit("{\"is\":\"empty\",\"why\":\"" + why + "\"}");
            Check(!r.Voice.Active, "Пустая запись: " + why);
        }
        Equal(0, r.Results.Count, "Пустая запись не отправляется");
        Equal(3, r.Notices.Count, "Объясняем все причины пустой записи");

        r.Listen();
        r.Child.Emit("{\"is\":\"error\",\"why\":\"denied\",\"say\":\"Разреши доступ к микрофону.\"}");
        Equal("Разреши доступ к микрофону.", r.Notices.Last(), "Объяснение от распознавателя");
        Check(r.Child.Closed && !r.Voice.Active, "После ошибки запись остановлена");

        foreach (string line in new[]
        {
            "{", "null", "[]", "{}", "{\"is\":1}", "{\"is\":\"unknown\"}",
            "{\"is\":\"text\"}", "{\"is\":\"text\",\"text\":\"\"}",
            "{\"is\":\"text\",\"text\":\"открой калькулятор\\nда\"}",
            new string('x', 65537),
        })
        {
            r.Listen();
            r.Voice.Release(Voice.Hold.Mouse);
            r.Child.Emit(line);
            Check(!r.Voice.Active, "Плохой ответ завершает запись");
            Equal(0, r.Results.Count, "Плохой ответ не запускает действие");
        }

        r.Listen();
        r.Child.Text("громкость 50");
        Equal(0, r.Results.Count, "Ответ до отпускания не выполняется");
        Check(!r.Voice.Active, "Нарушение порядка сообщений завершает запись");
    }

    static void TimeoutAndShutdown()
    {
        using var r = new Rig();
        r.Now = int.MaxValue - 100;
        r.Voice.Press(Voice.Hold.Global);
        r.Now = unchecked(r.Now + 60001);
        r.Voice.Tick();
        Check(!r.Voice.Active && r.Child.Closed, "Загрузка зависла, счётчик времени перешёл через границу");

        r.Voice.Press(Voice.Hold.Mouse);
        r.Child.Ready();
        r.Now += 15001;
        r.Voice.Tick();
        Check(!r.Voice.Active, "Нет listening");

        r.Listen();
        r.Now += 120001;
        r.Voice.Tick();
        Check(!r.Voice.Active, "Запись не остаётся включённой навсегда");

        r.Listen();
        r.Voice.Release(Voice.Hold.Mouse);
        r.Now += 60001;
        r.Voice.Tick();
        Check(!r.Voice.Active, "Распознавание зависло");
        Equal(0, r.Results.Count, "Ожидание не создаёт команд");

        r.Listen();
        r.Delay = true;
        r.Voice.Release(Voice.Hold.Mouse);
        r.Child.Text("громкость 100");
        Fake child = r.Child;
        r.Voice.Dispose();
        r.Voice.Dispose();
        r.Drain();
        Equal(0, r.Results.Count, "После закрытия отложенный ответ отброшен");
        Check(child.Closed, "Дочерний процесс закрыт");
        Equal(1, child.Commands.Count(c => c == "quit"), "Один quit");
        Check(child.Commands.Contains("cancel"), "При выходе активная запись отменена");
        int count = r.Children.Count;
        r.Voice.Press(Voice.Hold.Mouse);
        Equal(count, r.Children.Count, "После закрытия нет запусков");

        var idle = new Rig();
        idle.Say("пауза");
        idle.Dispose();
        Equal("quit", idle.Child.Commands.Last(), "Закрываем и простаивающий процесс");
        Check(!idle.Child.Commands.Contains("cancel"), "Простаивающую запись не отменяем");

        using var removed = new Rig();
        removed.Listen();
        Fake previous = removed.Child;
        removed.Voice.Disconnect();
        Check(previous.Closed && !removed.Voice.Active, "Отключение при исчезновении файла");
        previous.Die();
        Equal(1, removed.Children.Count, "При исчезновении файла перезапуска нет");
    }

    // Настоящее окно WinForms без значка у часов, микрофона и чтения показателей.
    // У каждой проверки свой поток окна. Очередь разбираем только по явной просьбе.
    static void InNook(Action<Nook> test)
    {
        Exception? failure = null;
        var thread = new Thread(() =>
        {
            try
            {
                var nook = new Nook("hands") { ShowInTaskbar = false, Opacity = 0 };
                try { test(nook); }
                finally { if (!nook.IsDisposed) nook.Dispose(); }
            }
            catch (Exception e) { failure = e; }
        }) { IsBackground = true };
        thread.SetApartmentState(ApartmentState.STA);
        thread.Start();
        if (!thread.Join(15000)) throw new Exception("Окно не закончило проверку за 15 секунд.");
        if (failure != null) throw new Exception("Ошибка проверки окна.", failure);
    }

    const BindingFlags Private = BindingFlags.Instance | BindingFlags.NonPublic;

    static T Read<T>(Nook nook, string name) =>
        (T)typeof(Nook).GetField(name, Private)!.GetValue(nook)!;

    static void Call(Nook nook, string name, params object?[] args) =>
        typeof(Nook).GetMethod(name, Private)!.Invoke(nook, args);

    static bool PumpUntil(Func<bool> done) => SpinWait.SpinUntil(() =>
    {
        Application.DoEvents();
        return done();
    }, 3000);

    internal static void RunRegressions(Action<string, Action> check)
    {
        check("окно: Enter до показа вопроса не даёт согласия", () =>
        {
            InNook(nook =>
            {
                _ = nook.Handle;
                var field = nook.Controls.OfType<TextBox>().Single();
                field.Text = "да";

                bool approved = false;
                var worker = new Thread(() => approved = nook.Agree("Продолжить?"))
                    { IsBackground = true };
                worker.Start();
                Check(SpinWait.SpinUntil(() =>
                    (worker.ThreadState & ThreadState.WaitSleepJoin) != 0, 3000),
                    "Разговор ждёт ответа, очередь окна ещё не разобрана");

                Call(nook, "Send", true);
                string saved = field.Text;
                nook.Dispose();

                Check(worker.Join(3000), "Закрытие освобождает ожидающий поток");
                Check(!approved, "Вопрос ещё не показан, согласия нет");
                Equal("да", saved, "Написанное осталось обычной просьбой");
            });
        });

        check("окно: вопрос без созданного окна не оставляет зависший разговор", () =>
        {
            InNook(nook =>
            {
                Check(!nook.IsHandleCreated, "Окно ещё не создано");
                Task<string?> answer = Task.Run(() => nook.Line("Какой файл?"));
                try
                {
                    Check(answer.Wait(3000), "Невозможно показать вопрос, ожидание закончено");
                    Check(answer.Result == null, "Без окна нет ответа");
                }
                finally
                {
                    if (!answer.IsCompleted) Call(nook, "Give", new object?[] { null });
                }
            });
        });

        check("окно: Стоп отменяет вопрос, который ещё в очереди", () =>
        {
            InNook(nook =>
            {
                _ = nook.Handle;
                string? answer = "не закончено";
                var worker = new Thread(() => answer = nook.Line("Какой файл?"))
                    { IsBackground = true };
                worker.Start();
                Check(SpinWait.SpinUntil(() =>
                    (worker.ThreadState & ThreadState.WaitSleepJoin) != 0, 3000),
                    "Разговор ждёт ответа");

                Call(nook, "Halt");
                Check(worker.Join(3000), "Стоп завершает ожидание");
                Check(answer == null, "Стоп не подставляет ответ");
                Application.DoEvents();
                Check(!nook.Visible, "Отменённый вопрос не открывает окно позже");
            });
        });

        check("голос: просроченный ответ не выполняется раньше таймера окна", () =>
        {
            using var r = new Rig();
            r.Listen();
            r.Voice.Release(Voice.Hold.Mouse);
            r.Delay = true;
            r.Child.Text("громкость 100");
            r.Now += 60001;
            r.Drain();

            Equal(0, r.Results.Count, "Старая просьба не выполняется");
            Check(r.Child.Closed, "Просроченная связь закрыта");
            Equal(Voice.Stage.Idle, r.Voice.State, "Можно записать новую просьбу");
        });

        check("голос: отпускание после долгой паузы не продлевает запись", () =>
        {
            using var r = new Rig();
            r.Listen();
            r.Now += 120001;
            r.Voice.Release(Voice.Hold.Mouse);

            Check(r.Child.Closed, "Слишком долгая запись отменена");
            Check(r.Child.Commands.Contains("cancel"), "Ушла отмена");
            Check(!r.Child.Commands.Contains("stop"), "Распознавание не запрошено");
            Equal(Voice.Stage.Idle, r.Voice.State, "Микрофон выключен");
        });

        check("голос: позднее подтверждение удаления поправок не выдаётся за успех", () =>
        {
            using var r = new Rig();
            r.Voice.Forget();
            r.Child.Ready();
            r.Now += 60001;
            r.Child.Emit("{\"is\":\"forgotten\"}");

            Check(!r.Notices.Contains(Voice.Forgotten), "Нет обещания после истечения срока");
            Check(r.Child.Closed, "Связь закрыта");
            Equal(Voice.Stage.Idle, r.Voice.State, "Ожидание завершено");
        });

        check("окно: секретный ввод сохраняет черновик и выделение", () =>
        {
            InNook(nook =>
            {
                _ = nook.Handle;
                var field = nook.Controls.OfType<TextBox>().Single();
                field.Text = "открой документы";
                field.Select(7, 4);

                Task<string> answer = Task.Run(() => nook.Secret("Вставь ключ"));
                Check(PumpUntil(() => field.UseSystemPasswordChar), "Открыт секретный ввод");
                Equal("", field.Text, "Черновик не стал частью секрета");

                field.Text = "проверочный ключ";
                Call(nook, "Send", true);

                Check(answer.Wait(3000), "Разговор получил ответ");
                Equal("проверочный ключ", answer.Result, "Передан только введённый секрет");
                Check(!field.UseSystemPasswordChar, "Обычный ввод восстановлен");
                Equal("открой документы", field.Text, "Черновик сохранён");
                Equal(7, field.SelectionStart, "Начало выделения сохранено");
                Equal(4, field.SelectionLength, "Длина выделения сохранена");
            });
        });

        check("окно: после отмены секретного ввода возвращается только черновик", () =>
        {
            InNook(nook =>
            {
                _ = nook.Handle;
                var field = nook.Controls.OfType<TextBox>().Single();
                field.Text = "таймер пять минут";

                Task<string> answer = Task.Run(() => nook.Secret("Вставь ключ"));
                Check(PumpUntil(() => field.UseSystemPasswordChar), "Открыт секретный ввод");
                field.Text = "недописанный ключ";
                Call(nook, "Halt");

                Check(answer.Wait(3000), "Отмена завершила ожидание");
                Equal("", answer.Result, "Секрет не передан");
                Equal("таймер пять минут", field.Text, "Секрет исчез, черновик вернулся");
            });
        });

        check("голос: зависшая загрузка после раннего отпускания заканчивается", () =>
        {
            using var r = new Rig();
            r.Voice.Press(Voice.Hold.Global);
            Fake old = r.Child;
            r.Voice.Release(Voice.Hold.Global);
            r.Now += 60001;
            r.Voice.Tick();

            Check(old.Closed, "Зависший процесс закрыт даже без новой просьбы");
            Check(!old.Commands.Contains("start"), "Микрофон не запускался");
            Equal(1, r.Children.Count, "Нет бесконечного перезапуска");

            old.Ready();
            r.Listen();
            Equal(2, r.Children.Count, "Следующее нажатие запускает свежий процесс");
            Equal(Voice.Stage.Listening, r.Voice.State, "Новая запись работает");
        });

        check("голос: повторные короткие нажатия не продлевают зависшую загрузку", () =>
        {
            using var r = new Rig();
            r.Voice.Press(Voice.Hold.Mouse);
            Fake old = r.Child;
            r.Voice.Release(Voice.Hold.Mouse);

            r.Now += 59000;
            r.Voice.Press(Voice.Hold.Mouse);
            r.Now += 1001;
            r.Voice.Tick();

            Check(old.Closed, "Срок считается от запуска процесса");
            Equal(Voice.Stage.Idle, r.Voice.State, "Загрузка остановлена");
            Equal(0, r.Results.Count, "Загрузка не создала просьбу");
        });

        check("голос: зависший автоматический перезапуск тоже имеет срок", () =>
        {
            using var r = new Rig();
            r.Listen();
            r.Child.Die();
            Fake warming = r.Child;
            Equal(2, r.Children.Count, "Замена запущена");
            Equal(Voice.Stage.Idle, r.Voice.State, "Новой записи нет");

            r.Now += 60001;
            r.Voice.Tick();

            Check(warming.Closed, "Зависшая замена закрыта");
            Equal(2, r.Children.Count, "Третьего запуска нет");
            Check(!warming.Commands.Contains("start"), "Микрофон не включался");
        });

        check("голос: таймер следит за загрузкой в покое и выключается после ready", () =>
        {
            using var r = new Rig();
            bool timer = false;
            r.Voice.Changed += () => timer = r.Voice.NeedsTick;

            r.Voice.Press(Voice.Hold.Space);
            r.Voice.Release(Voice.Hold.Space);
            Check(timer, "Пока процесс загружается, таймер нужен");

            r.Child.Ready();
            Check(!timer, "Готовому процессу в покое таймер не нужен");

            r.Child.Die();
            Check(timer, "Повторный запуск снова включает таймер");
            r.Now += 60001;
            r.Voice.Tick();
            Check(!timer, "После уборки таймер выключен");
        });

        check("окно: новый разговор не начинается до завершения предыдущего в окне", () =>
        {
            InNook(nook =>
            {
                _ = nook.Handle;
                var started = new TaskCompletionSource<Thread>();
                Func<bool> work = () =>
                {
                    started.SetResult(Thread.CurrentThread);
                    return true;
                };
                Call(nook, "Start", work, true);
                Check(started.Task.Wait(3000), "Разговор запущен");
                Check(started.Task.Result.Join(3000), "Рабочий поток закончил дело");

                Check(Read<bool>(nook, "_working"),
                    "Пока завершение стоит в очереди, окно ещё занято");
                Application.DoEvents();
                Check(!Read<bool>(nook, "_working"),
                    "После разбора очереди можно принять новую просьбу");
            });
        });

        check("окно: вопрос виден после сворачивания на панель задач", () =>
        {
            InNook(nook =>
            {
                nook.Show();
                nook.WindowState = FormWindowState.Minimized;
                Equal(FormWindowState.Minimized, nook.WindowState, "Окно свёрнуто средствами Windows");

                var field = nook.Controls.OfType<TextBox>().Single();
                Task<string?> answer = Task.Run(() => nook.Line("Какой файл?"));
                Check(PumpUntil(() => field.AccessibleDescription == "Ответь тут…"),
                    "Вопрос дошёл до окна");

                FormWindowState state = nook.WindowState;
                Call(nook, "Halt");
                Check(answer.Wait(3000), "Ожидание завершено");
                Equal(FormWindowState.Normal, state, "Для вопроса окно развёрнуто");
            });
        });

        check("окно: снимок не запускает проверку настоящих напоминаний", () =>
        {
            InNook(nook =>
            {
                _ = nook.Handle;
                var timer = Read<System.Windows.Forms.Timer>(nook, "_second");
                Check(!timer.Enabled, "Создание окна снимка не запускает таймер");

                nook.Show();
                Application.DoEvents();
                Check(!timer.Enabled, "Показ снимка тоже не запускает таймер");
            });
        });

        check("голос: после окончания работы не говорит, что всё ещё занят", () =>
        {
            using var r = new Rig { Busy = true };
            r.Listen();
            r.Voice.Release(Voice.Hold.Mouse);
            r.Busy = false;
            r.Child.Text("громкость 50");

            Equal(0, r.Results.Count, "Ограничение записи сохранено");
            Equal("Во время записи я был занят. Повтори просьбу.", r.Notices.Single(),
                "Объяснение относится ко времени записи");
        });

        check("голос: одни знаки препинания не означают, что малыш занят", () =>
        {
            using var r = new Rig();
            r.Say("...");

            Equal(0, r.Results.Count, "Нет команды из одних точек");
            Equal("Я не разобрал слова. Повтори просьбу.", r.Notices.Single(),
                "Нет ложного сообщения о занятости");
        });
    }

    public static void Run(Action<string, Action> check)
    {
        check("голос: запуск при первой просьбе и обмен строками", LazyAndProtocol);
        check("голос: отпустил раньше, чем открылся микрофон", EarlyRelease);
        check("голос: отмена", Cancellation);
        check("голос: упал: один перезапуск", Restarts);
        check("голос: малыш занят: слышит только «стоп»", BusyAndStop);
        check("голос: опасное ждёт Enter", Safety);
        check("голос: подсказки из программ компьютера", HintsAndApps);
        check("голос: тишина, ошибка и мусор", EmptyErrorAndBadInput);
        check("голос: не отвечает и выход", TimeoutAndShutdown);
    }
}
