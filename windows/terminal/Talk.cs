using System;
using System.Collections.Generic;
using System.Linq;

namespace Tropo.Terminal;

/// <summary>Глаза и двери: всё, что разговору нужно от Windows, кроме самих изменений.</summary>
public interface IPc
{
    IEnumerable<Line> Computer();
    Finding Sound();
    Finding Net();
    void WaitForNet();
    (IEnumerable<string> Lines, bool Whole) Space();
    (int Files, long Bytes) Temp();
    void Open(Window window);
    /// <summary>Ярлыки программ на столе и в «Пуске».</summary>
    ISet<string> Shortcuts();
    /// <summary>Сажает малыша в угол стола.</summary>
    void Malysh();
}

/// <summary>
/// Разговор: фраза, проверка, вопрос, шаг. Замок держит, только пока занят делом: ждёт новую фразу, и работать может другое окно Тропо.
/// </summary>
public sealed class Talk
{
    public const string Prompt = "> ";
    public const string Hello = "Можно написать:\n  проверь компьютер\n  нет звука\n  нет интернета\n  мало места\n  поставь vlc\n  покажи, где включается звук\n  позови малыша\n  отмени\n"
        + "Сначала смотрю, потом спрашиваю. Без твоего «да» ничего не меняю. Закончить: «выход».";

    /// <summary>Что малыш отправляет своей нейросети человека, кроме самих слов.</summary>
    const string Told = "Разговор с малышом идёт туда же. Вместе со словами малыш отправляет заметки о тебе, прошлый разговор, последние дела, время и нагрузку компьютера.";

    readonly IScreen _screen;
    readonly Engine _engine;
    readonly IPc _pc;
    readonly IPrograms _programs;
    readonly Change _program, _temp;
    readonly Brain _brain;
    readonly Hands _hands;
    readonly Func<IDisposable>? _hold;
    readonly Gate? _gate;

    /// <summary>Что сказать, когда не понял ни сам, ни нейросеть.</summary>
    public string Lost = "Не понял. " + Hello;

    public Talk(IScreen screen, Engine engine, IPc pc, IPrograms programs, Change program, Change temp, Brain brain, Hands hands, Func<IDisposable>? hold = null, Gate? gate = null)
    {
        _screen = screen;
        _engine = engine;
        _pc = pc;
        _programs = programs;
        _program = program;
        _temp = temp;
        _brain = brain;
        _hands = hands;
        _hold = hold;
        _gate = gate;
    }

    public void Run()
    {
        _screen.Say("Тропо. Чиню Windows обычными словами.", Tone.Good);
        _screen.Say(Hello);
        Recover();
        while (true)
        {
            _screen.Say("");
            string? line = _screen.Line(Prompt);
            if (line == null || !Hear(line)) return;
        }
    }

    /// <summary>Разбирает одну фразу. Ложь: пора закрываться.</summary>
    public bool Hear(string line)
    {
        Wish wish = Words.Read(line);
        // Закрыться можно и тогда, когда замок у другого окна.
        return wish.Intent != Intent.Exit && (wish.Intent == Intent.Empty || Safely(() => Do(Guess(line, wish))));
    }

    Wish Guess(string line, Wish wish)
    {
        if (wish.Intent == Intent.Unknown && _brain.Ready)
        {
            _screen.Say($"Сам не понял, спрашиваю нейросеть ({_brain.Host}).", Tone.Dim);
            _screen.Busy("Жду ответа, бывает и минуту");
            wish = _brain.Choose(line);
        }
        else if (wish.Intent == Intent.Unknown && _gate is { Open: true } && Allowed(Gate.Question)) wish = Ask(line);
        return wish;
    }

    /// <summary>Разрешение спрашиваем один раз. Отказали: больше не пристаём, включить можно словом «ключ».</summary>
    bool Allowed(string question)
    {
        if (_gate!.Agreed is { } known) return known;
        bool yes = _screen.Agree(question);
        _gate.Allow(yes);
        if (!yes) _screen.Say("Хорошо, обойдусь без неё и больше не спрошу. Передумаешь: напиши «ключ».", Tone.Dim);
        return yes;
    }

    Wish Ask(string line)
    {
        _screen.Busy("Думаю");
        try { return _gate!.Choose(line); }
        catch (TropoException e)
        {
            _screen.Say(e.Message, Tone.Warn);
            return new(Intent.Unknown);
        }
    }

    /// <summary>Делает уже понятую просьбу: малыш разбирает фразы сам.</summary>
    public bool Act(Wish wish) => Safely(() => Do(wish));

    bool Safely(Func<bool> work)
    {
        IDisposable? alone = null;
        try
        {
            alone = _hold?.Invoke();
            return work();
        }
        catch (Exception e) when (Engine.Known(e))
        {
            _screen.Say(e is TropoException ? e.Message : $"Не вышло. Windows ответила: {e.Message.Trim()}", Tone.Warn);
            if (alone != null || _hold == null) Settle();
            return true;
        }
        finally { alone?.Dispose(); }
    }

    bool Do(Wish wish)
    {
        switch (wish.Intent)
        {
            case Intent.Exit: return false;
            case Intent.Empty: break;
            case Intent.Help: _screen.Say(Hello + "\nЕщё: «история» покажет, что я менял, «ключ» подключит нейросеть для сложных фраз."); break;
            case Intent.Leave: _screen.Say("Хорошо, ничего не трогаю."); break;
            case Intent.Check: Check(); break;
            case Intent.Sound: Fix(_pc.Sound, "Смотрю звук"); break;
            case Intent.Net: Fix(_pc.Net, "Смотрю сеть", _pc.WaitForNet); break;
            case Intent.Space: Space(); break;
            case Intent.Clean: Clean(); break;
            case Intent.Install: Install(wish.Name); break;
            case Intent.Show: Show(_hands.Sound); break;
            case Intent.Malysh:
                _pc.Malysh();
                _screen.Say("Малыш сидит справа внизу. Пиши ему в поле под рисунком. Терминал можно закрыть, а можно оставить.");
                break;
            case Intent.About:
                _screen.Say("Я Тропо. " + (_brain.Ready ? $"Когда сам не понял фразу, спрашиваю нейросеть, которую подключил ты: {_brain.Host}. " + Told
                    : _gate?.Agreed == true ? "Когда сам не понял фразу, она идёт через наш сервер к сторонней нейросети. Какой, не говорю." : "Обычные фразы понимаю сам, нейросеть сейчас не спрашиваю."));
                break;
            case Intent.Undo: Tell(_engine.Undo(_screen.Agree, text => _screen.Say(text))); break;
            case Intent.History: History(); break;
            case Intent.Key: Connect(); break;
            case Intent.ForgetKey:
                // Выключаем обе: иначе после своей нейросети фразы молча пошли бы на наш сервер.
                bool own = _brain.Ready;
                try { _gate?.Allow(false); }
                finally { _brain.Forget(); }
                _screen.Say((own ? "Выключил обе нейросети: твой ключ удалён с этого компьютера, а через наш сервер больше не спрашиваю." : "Хорошо, нейросеть больше не спрашиваю.") + " Обычные фразы работают и так. Вернуть: «ключ».");
                break;
            case Intent.Remove: _screen.Say($"Удаляю только то, что поставил сам: напиши «отмени». Остальное удаляется в самой Windows: «{Text.Settings}», раздел «Приложения»."); break;
            default:
                _screen.Say(Lost);
                if (!_brain.Ready && _gate?.Agreed != true) _screen.Say("Подключить нейросеть, чтобы понимал и сложные фразы: «ключ».", Tone.Dim);
                break;
        }
        return true;
    }

    void Show(Func<string> scene)
    {
        _screen.Say(Hands.Hello);
        _screen.Say(scene());
    }

    /// <summary>Прошлый раз закрыли посреди шага: говорит, что вышло на самом деле.</summary>
    public void Recover()
    {
        try
        {
            using IDisposable? alone = _hold?.Invoke();
            Settle();
        }
        catch (TropoException) { }   // занято другое окно: оно и расскажет
    }

    void Settle()
    {
        foreach (string text in _engine.Recover(_screen.Busy)) _screen.Say(text, Tone.Warn);
    }

    void Tell(Outcome outcome) => _screen.Say(outcome.Said, outcome.End switch
    {
        End.Done => Tone.Good,
        End.Already or End.Refused or End.Empty => Tone.Plain,
        _ => Tone.Warn,
    });

    /// <summary>Причина, вопрос, шаг. Потом смотрим снова: причин бывает две, но за раз предлагаем одну.</summary>
    void Fix(Func<Finding> look, string busy, Action? settle = null)
    {
        for (int round = 0; round < 4; round++)
        {
            _screen.Busy(busy);
            Finding finding = look();
            _screen.Say(finding.Said, finding.Well ? Tone.Good : Tone.Plain);
            if (finding.Plan == null)
            {
                // Только что починили и всё хорошо: лишний вопрос ни к чему.
                if (finding.Window != null && !(round > 0 && finding.Well) && _screen.Agree($"Открыть {finding.Window.Name}? Это только окно, менять в нём будешь ты.")) _pc.Open(finding.Window);
                return;
            }
            Outcome outcome = _engine.Apply(finding.Plan, _screen.Agree);
            Tell(outcome);
            if (outcome.End is not (End.Done or End.Already)) return;
            if (settle == null) continue;
            _screen.Busy("Жду, пока сеть поднимется");
            settle();
        }
    }

    void Check()
    {
        _screen.Busy("Смотрю компьютер");
        void Show(string text, bool well) => _screen.Say((well ? "  + " : "  ! ") + text, well ? Tone.Plain : Tone.Warn);
        foreach (Line line in _pc.Computer()) Show(line.Text, line.Well);
        _screen.Busy("Смотрю сеть");
        Finding net = _pc.Net();
        Show(net.Well ? "Интернет работает" : net.Said + (net.Plan == null ? "" : " Починить: «нет интернета»"), net.Well);
        _screen.Busy("Смотрю звук");
        Finding sound = _pc.Sound();
        Show(sound.Well ? "Звук включён" : sound.Said + (sound.Plan == null ? "" : " Починить: «нет звука»"), sound.Well);
        _screen.Say("Я только посмотрел, ничего не менял.");
    }

    void Space()
    {
        var (lines, whole) = _pc.Space();
        foreach (string line in lines) _screen.Say(line);
        if (!whole) _screen.Say("Считал две минуты и остановился: файлов очень много, это не весь список.", Tone.Dim);
        _screen.Say("Свои папки разбери сам, я их не трогаю. Могу убрать только временные файлы.");
        Clean();
    }

    void Clean()
    {
        _screen.Busy("Смотрю временные файлы");
        var (files, bytes) = _pc.Temp();
        if (files == 0)
        {
            _screen.Say("Временных файлов старше суток нет, чистить нечего.");
            return;
        }
        Tell(_engine.Apply(new Plan(_temp, "user", Temp.Clean, $"Удалить {Text.Count(files, "временный файл", "временных файла", "временных файлов")}, {Text.Size(bytes)}? "
            + "Это файлы старше суток из папки Temp. Документы, загрузки и рабочий стол не трогаю."), _screen.Agree));
    }

    void Install(string words)
    {
        if (words.Contains(",") || words.Contains(" и "))
        {
            _screen.Say("Ставлю по одной программе. Напиши про каждую отдельно, например «поставь vlc».");
            return;
        }
        Found? program = Programs.Known(words);
        string query = Programs.Query(words);
        if (program == null && query.Length < 2)
        {
            _screen.Say("Какую программу поставить? Например: «поставь vlc».");
            return;
        }
        string missing = _programs.Missing();
        if (missing != "")
        {
            _screen.Say(missing, Tone.Warn);
            if (_screen.Agree($"Открыть {Window.Store.Name}? Это только окно, обновлять будешь ты.")) _pc.Open(Window.Store);
            return;
        }
        program ??= Pick(query);
        if (program == null) return;
        ISet<string> before = _pc.Shortcuts();
        Outcome outcome = _engine.Apply(new Plan(_program, program.Id, Winget.Here, $"Поставить {program.Name}?\n  Точное имя пакета: {program.Id}\n  Откуда: общий каталог winget\n"
            + "Ответ «да» значит, что ты согласен и с лицензией программы."), _screen.Agree);
        Tell(outcome);
        if (outcome.End != End.Done) return;
        string? icon = Shortcuts.Best(_pc.Shortcuts().Except(before));
        if (icon != null && _screen.Agree($"Открыть {program.Name} и показать, где она теперь?")) Show(() => _hands.Program(program.Name, icon));
    }

    Found? Pick(string query)
    {
        List<Found> found = _programs.Search(query).Take(5).ToList();
        if (found.Count == 0)
        {
            _screen.Say($"В каталоге winget по слову «{query}» ничего нет. Попробуй название латиницей.");
            return null;
        }
        _screen.Say("Нашёл:");
        for (int i = 0; i < found.Count; i++) _screen.Say($"  {i + 1}. {found[i].Name}  ({found[i].Id})");
        string answer = _screen.Line("Номер или Enter, чтобы не ставить: ") ?? "";
        if (int.TryParse(answer.TrimEnd('.'), out int number) && number >= 1 && number <= found.Count) return found[number - 1];
        _screen.Say("Хорошо, ничего не ставлю.");
        return null;
    }

    void History()
    {
        List<string> rows = _engine.History().ToList();
        _screen.Say(rows.Count == 0 ? "Я ещё ничего не менял." : string.Join("\n", rows.Skip(Math.Max(0, rows.Count - 15))));
    }

    void Connect()
    {
        if (_gate is { Agreed: not true })
        {
            if (_screen.Agree("Подключить нейросеть без ключа? Фразы, которых я не понял, пойдут через наш сервер к сторонней нейросети."))
            {
                _gate.Allow(true);
                _screen.Say("Готово. Теперь понимаю и сложные фразы. Выключить: «забудь ключ».", Tone.Good);
                return;
            }
            _gate.Allow(false);
            _screen.Say("Хорошо. Тогда можно подключить свою.");
        }
        _screen.Say("Нейросеть нужна, когда я сам не понял фразу, а малышу ещё и чтобы разговаривать и работать мышью. Она выбирает действие из моего списка, своих команд не запускает. Нужен твой ключ от сервиса с адресом вида https://…/v1. Стоит своя Ollama: адрес http://127.0.0.1:11434/v1, а ключ оставь пустым.");
        string address = _screen.Line("Адрес сервиса или Enter, чтобы выйти: ") ?? "";
        if (address == "") return;
        string model = _screen.Line("Имя модели: ") ?? "", key = _screen.Secret("Ключ (вместо букв будут звёздочки): ");
        var trial = new Brain("");
        trial.Use(address, model, key);
        if (!_screen.Agree($"Фразы, которых я не понял, увидит сервис {trial.Host}. {Told} Экран увидит, только когда разрешишь работу мышью, и разрешение спрошу каждый раз. Ключ сохраню на этом компьютере в зашифрованном виде. Подключить?"))
        {
            _screen.Say("Хорошо, не подключаю.");
            return;
        }
        _screen.Busy("Проверяю, бывает и пару минут");
        if (trial.Choose("колонки молчат").Intent != Intent.Sound)
        {
            _screen.Say("Нейросеть ответила не то, что я просил. Не сохраняю: возьми другую модель.", Tone.Warn);
            return;
        }
        _brain.Use(address, model, key);
        _brain.Save();
        _gate?.Allow(false);   // файл с ключом на миг занят или испорчен: молча на наш сервер не идём
        _screen.Say("Готово, нейросеть подключена. Убрать её: «забудь ключ».", Tone.Good);
    }
}
