using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using Microsoft.Win32;

namespace Tropo.Terminal.Malysh;

/// <summary>Один запуск распознавателя. null вместо строки означает конец связи.</summary>
internal interface IVoiceProcess : IDisposable
{
    void Start(Action<string?> receive);
    void Write(string line);
}

/// <summary>Звук остаётся в tropo-golos.exe. Здесь только строки с командами и ответами.</summary>
internal sealed class VoiceProcess : IVoiceProcess
{
    internal static string FileName => Path.Combine(
        Path.GetDirectoryName(Application.ExecutablePath)!, "tropo-golos.exe");

    /// <summary>Те же имена ищет сама tropo-golos.exe, в папке рядом с собой.</summary>
    internal static readonly string[] Models = { @"model\en-ru-uk.tzf", @"model\silero_vad.onnx" };

    internal static bool Available => HasFiles(File.Exists);

    internal static bool HasFiles(Func<string, bool> exists)
    {
        string file = FileName;
        return exists(file) && Models.All(m => exists(Path.Combine(Path.GetDirectoryName(file)!, m)));
    }

    static readonly Encoding Utf8 = new UTF8Encoding(false);
    readonly BlockingCollection<string> _outgoing = new();
    readonly Process _child = new();
    bool _started;
    int _disposed, _ended;

    public void Start(Action<string?> receive)
    {
        string file = FileName;
        if (!File.Exists(file)) throw new FileNotFoundException("Не нашёл программу для голоса.", file);

        _child.StartInfo = new ProcessStartInfo
        {
            FileName = file,
            WorkingDirectory = Path.GetDirectoryName(file)!,
            UseShellExecute = false,
            CreateNoWindow = true,
            WindowStyle = ProcessWindowStyle.Hidden,
            RedirectStandardInput = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            StandardOutputEncoding = Utf8,
            StandardErrorEncoding = Utf8,
        };

        void End()
        {
            if (Interlocked.Exchange(ref _ended, 1) == 0) receive(null);
        }

        _child.OutputDataReceived += (_, e) =>
        {
            if (e.Data == null) End();
            else if (Volatile.Read(ref _ended) == 0) receive(e.Data);
        };

        if (!_child.Start()) throw new IOException("Не получилось запустить голос.");
        _started = true;
        Stream input = _child.StandardInput.BaseStream;
        _child.BeginOutputReadLine();
        _child.BeginErrorReadLine();   // не даём заполниться второй трубе, ничего не записываем

        // У net48 нет StandardInputEncoding. Пишем сами, без метки в начале файла.
        // Даже если распознаватель перестанет читать, окно останется отзывчивым.
        Task.Run(() =>
        {
            try
            {
                foreach (string line in _outgoing.GetConsumingEnumerable())
                {
                    byte[] bytes = Utf8.GetBytes(line + "\n");
                    input.Write(bytes, 0, bytes.Length);
                    input.Flush();
                }
            }
            catch (Exception e) when (e is IOException or InvalidOperationException)
            {
                End();
            }
            finally
            {
                try { input.Close(); }
                catch (IOException) { }
            }
        });
    }

    public void Write(string line)
    {
        if (Volatile.Read(ref _disposed) != 0 || Volatile.Read(ref _ended) != 0)
            throw new IOException("Связь с голосом прервалась.");
        _outgoing.Add(line);
    }

    public void Dispose()
    {
        if (Interlocked.Exchange(ref _disposed, 1) != 0) return;
        _outgoing.CompleteAdding();

        if (!_started)
        {
            _child.Dispose();
            _outgoing.Dispose();
            return;
        }

        // Сначала даём прочитать quit. Поток живёт до уборки даже при выходе из Тропо.
        new Thread(() =>
        {
            try
            {
                if (!_child.WaitForExit(800))
                {
                    _child.Kill();
                    _child.WaitForExit(500);
                }
            }
            catch (Exception e) when (e is InvalidOperationException or System.ComponentModel.Win32Exception) { }
            finally
            {
                _child.Dispose();
            }
        }) { IsBackground = false, Name = "закрыть голос" }.Start();
    }
}

/// <summary>Все изменения состояния происходят в потоке окна.</summary>
internal sealed class Voice : IDisposable
{
    internal enum Hold { None, Mouse, Space, Global }
    internal enum Stage { Idle, Loading, Starting, Listening, Recognising, Forgetting }
    internal enum ActionKind { Ignore, Stop, Review, Send }

    static readonly string[] Common =
    {
        "Тропо", "малыш", "стоп", "открой", "запусти", "покажи",
        "калькулятор", "блокнот", "проводник", "настройки", "параметры",
        "загрузки", "документы", "рабочий стол", "корзина",
        "звук", "громкость", "громче", "тише", "включи", "выключи",
        "пауза", "продолжи", "следующий трек", "предыдущий трек",
        "таймер", "засеки", "напомни", "напоминания", "через",
        "секунд", "минут", "час", "процентов",
        "закрой", "перезагрузи", "установи", "удали", "отправь",
        "поработай мышью", "сделай за меня", "забудь поправки",
    };

    readonly Func<IVoiceProcess> _create;
    readonly Action<Action> _post;
    readonly Func<bool> _busy;
    readonly Func<int> _clock;
    readonly JavaScriptSerializer _json = new() { MaxJsonLength = 65536, RecursionLimit = 12 };

    IVoiceProcess? _pipe;
    bool _ready, _retried, _disposed, _onlyStop, _hintsDirty = true;
    int _since, _opened, _sessionCancel;
    (string Raw, string Shown)? _review;

    const string ForgetCommand = "{\"do\":\"forget\"}";
    internal const string Forgotten = "Забыл всё, чему ты учил меня голосом.";
    string[] _words = Common;
    HashSet<string> _aliases = new(StringComparer.Ordinal);

    internal Stage State { get; private set; }
    internal Hold Source { get; private set; }
    internal int Level { get; private set; }
    internal bool Active => State is not (Stage.Idle or Stage.Forgetting);
    internal bool NeedsTick => State != Stage.Idle || (_pipe != null && !_ready);

    bool WarmupExpired => _pipe != null && !_ready &&
        unchecked((uint)(_clock() - _opened)) >= 60000u;

    internal event Action? Changed;
    internal event Action<string>? Notice;
    internal event Action<string, ActionKind>? Heard;

    internal Voice(Func<IVoiceProcess> create, Action<Action> post, Func<bool> busy, Func<int>? clock = null)
    {
        _create = create;
        _post = post;
        _busy = busy;
        _clock = clock ?? (() => Environment.TickCount);
    }

    internal static string[] Hints(IEnumerable<string> names)
    {
        return Common.Concat(names.Select(s => s.Trim()))
            .Where(s => s.Length > 0 && s.Length <= 100 && !s.Any(char.IsControl))
            .Distinct(StringComparer.OrdinalIgnoreCase)
            .Take(512)
            .ToArray();
    }

    internal void SetApps(string[] names, string[] aliases)
    {
        if (_disposed) return;
        _words = Hints(names);
        _aliases = new HashSet<string>(aliases, StringComparer.Ordinal);
        _hintsDirty = true;
        if (_ready && State == Stage.Idle) SendHints();
    }

    internal static bool IsForget(string text) =>
        text.IndexOf('?') < 0 && !text.Any(char.IsControl) &&
        Phrases.Plain(text) == "забудь поправки";

    internal void DiscardReview() => _review = null;

    static IEnumerable<string> WordsOf(string text) =>
        Regex.Matches(Phrases.Plain(text), @"[\p{L}\p{Nd}]+")
            .Cast<Match>().Select(m => m.Value);

    // Вызывается только при нажатии Enter в обычном поле просьбы.
    // Одну запись можно исправить только один раз.
    internal void Learn(string edited)
    {
        ApplySessionChange();
        var review = _review;
        DiscardReview();

        if (_disposed || !_ready || State != Stage.Idle || _busy() ||
            review is not { } pair || edited.Length > 200 || edited.Any(char.IsControl))
            return;

        string meant = edited.Trim();
        if (meant.Length == 0 || meant == pair.Shown || IsForget(meant)) return;

        // Сравниваем целые слова. «Кот» и «котик» не совпадают.
        if (!WordsOf(pair.Raw).Intersect(WordsOf(meant), StringComparer.Ordinal).Any())
            return;

        Write(_json.Serialize(new { @do = "learn", heard = pair.Raw, meant }));
    }

    internal void Forget()
    {
        if (_disposed || State != Stage.Idle || _busy()) return;
        DiscardReview();
        Set(Stage.Forgetting);

        // Написать «забудь поправки» можно и до первого нажатия микрофона.
        if (_pipe == null) Open();
        else if (_ready) Write(ForgetCommand);
    }

    void ForgetFailed()
    {
        Drop(false);
        Finish();
        Notice?.Invoke("Не удалось забыть поправки. Попробуй ещё раз.");
    }

    internal void SessionChanged(object? sender, SessionSwitchEventArgs e)
    {
        if (e.Reason is not (SessionSwitchReason.SessionLock or SessionSwitchReason.SessionLogoff))
            return;

        // Событие Windows может прийти из другого потока. Отмечаем отмену сразу,
        // чтобы уже поставленный в очередь ответ не успел выполнить просьбу.
        Interlocked.Exchange(ref _sessionCancel, 1);
        _post(ApplySessionChange);
    }

    void ApplySessionChange()
    {
        if (Interlocked.Exchange(ref _sessionCancel, 0) == 0 || _disposed) return;
        DiscardReview();
        Cancel();
    }

    // Разрешаем сразу только известные простые действия из того же разбора,
    // которым пользуется малыш. Остальные просьбы человек сначала прочитает.
    internal static ActionKind Decide(string text, bool onlyStop, ISet<string> aliases)
    {
        string plain = Phrases.Plain(text);
        if (plain == "") return ActionKind.Ignore;
        if (plain == "стоп") return ActionKind.Stop;
        if (onlyStop) return ActionKind.Ignore;

        if (text.Length > 300 || text.IndexOf('?') >= 0 || text.Any(char.IsControl))
            return ActionKind.Review;

        if (IsForget(text)) return ActionKind.Send;

        string kind = Phrases.QuickKind(text, name => aliases.Contains(name) ? 1 : 0);
        switch (kind)
        {
            case "volume":
            case "player":
            case "desktop":
            case "open_folder":
            case "open_app":
                return ActionKind.Send;

            case "remind":
                // В произвольном тексте напоминания может оказаться вторая просьба.
                if (plain.IndexOf("напомни", StringComparison.Ordinal) < 0 &&
                    (plain.IndexOf("таймер", StringComparison.Ordinal) >= 0 ||
                     plain.IndexOf("засеки", StringComparison.Ordinal) >= 0))
                    return ActionKind.Send;
                break;

            case "reminders":
                if (plain.StartsWith("какие ", StringComparison.Ordinal) ||
                    plain.StartsWith("покажи ", StringComparison.Ordinal))
                    return ActionKind.Send;
                break;
        }
        return ActionKind.Review;
    }

    internal void Press(Hold source)
    {
        if (_disposed || State != Stage.Idle || source == Hold.None ||
            Volatile.Read(ref _sessionCancel) != 0) return;
        DiscardReview();
        if (WarmupExpired) Drop(false);
        Source = source;
        _onlyStop = _busy();
        Set(Stage.Loading);
        if (_pipe == null) Open();
        if (_ready && State == Stage.Loading) BeginListening();
    }

    internal void Release(Hold source)
    {
        Tick();
        if (_disposed || source == Hold.None || Source != source) return;
        Source = Hold.None;

        if (State == Stage.Loading)
        {
            // Человек уже отпустил кнопку. Позже микрофон сам не включится.
            Finish();
            Notice?.Invoke("Микрофон ещё готовится. Чуть позже зажми кнопку снова.");
            return;
        }

        if (State is Stage.Starting or Stage.Listening)
        {
            Set(Stage.Recognising);
            Write("{\"do\":\"stop\"}");
        }
    }

    // Если за время записи начался разговор, его окончание не снимает ограничение.
    internal void Restrict()
    {
        // Начался другой разговор. Его ответы нельзя принять за поправку.
        DiscardReview();
        if (Active) _onlyStop = true;
    }

    internal void Cancel()
    {
        if (_disposed || !Active) return;
        // У cancel нет номера и подтверждения. Ответ от старой записи нельзя
        // принять за следующую просьбу, поэтому разрываем именно эту связь.
        Drop(true);
        Finish();
    }

    internal void Disconnect()
    {
        if (_disposed) return;
        Drop(Active);
        Finish();
    }

    internal void Tick()
    {
        ApplySessionChange();
        if (_disposed) return;
        if (State == Stage.Idle)
        {
            // Кнопку уже отпустили или процесс запущен повторно после обрыва.
            if (WarmupExpired)
            {
                Drop(false);
                Finish();
            }
            return;
        }

        int since = State == Stage.Loading ? _opened : _since;
        uint elapsed = unchecked((uint)(_clock() - since));
        if (State == Stage.Forgetting)
        {
            if (elapsed >= 60000u) ForgetFailed();
            return;
        }

        if (_busy()) Restrict();
        uint limit = State switch
        {
            Stage.Loading => 60000u,
            Stage.Starting => 15000u,
            Stage.Listening => 120000u,
            _ => 60000u,
        };
        if (elapsed < limit) return;
        Cancel();
        Notice?.Invoke("Не дождался ответа от микрофона. Попробуй ещё раз.");
    }

    void Set(Stage state)
    {
        State = state;
        _since = _clock();
        Level = 0;
        Changed?.Invoke();
    }

    void Finish()
    {
        Source = Hold.None;
        _onlyStop = false;
        Set(Stage.Idle);
    }

    void Open()
    {
        if (_disposed || _pipe != null) return;
        try
        {
            IVoiceProcess child = _create();
            _pipe = child;
            _opened = _clock();
            _ready = false;
            _hintsDirty = true;
            child.Start(line => _post(() =>
            {
                if (_disposed || !ReferenceEquals(child, _pipe)) return;
                // Ответ мог дождаться окна раньше очередного срабатывания таймера.
                Tick();
                if (_disposed || !ReferenceEquals(child, _pipe)) return;
                if (line == null) Died();
                else Receive(line);
            }));
            if (State == Stage.Idle && ReferenceEquals(child, _pipe) && !_ready)
                Changed?.Invoke();
        }
        catch (Exception e) when (ProcessError(e))
        {
            Drop(false);
            Finish();
            Notice?.Invoke("Не получилось запустить голос. Проверь, есть ли рядом с Тропо файл tropo-golos.exe.");
        }
    }

    static bool ProcessError(Exception e) =>
        e is IOException or UnauthorizedAccessException or InvalidOperationException
            or System.ComponentModel.Win32Exception or System.Security.SecurityException;

    bool Write(string line)
    {
        if (_pipe == null || _disposed) return false;
        try
        {
            _pipe.Write(line);
            return true;
        }
        catch (Exception e) when (ProcessError(e))
        {
            Died();
            return false;
        }
    }

    bool SendHints()
    {
        if (!_hintsDirty) return true;
        string json = _json.Serialize(new { @do = "hints", words = _words });
        if (!Write(json)) return false;
        _hintsDirty = false;
        return true;
    }

    void BeginListening()
    {
        if (!_ready || Source == Hold.None || State != Stage.Loading) return;
        if (!SendHints()) return;
        Set(Stage.Starting);
        Write("{\"do\":\"start\"}");
    }

    void Died()
    {
        if (_disposed || _pipe == null) return;
        if (State == Stage.Forgetting)
        {
            // Без ответа forgotten нельзя обещать, что поправки удалены.
            ForgetFailed();
            return;
        }
        bool recording = Active;
        Drop(false);
        Finish();
        if (!_retried)
        {
            _retried = true;
            Open();   // прогреваем заново, потерянную запись не повторяем
            if (recording && _pipe != null)
                Notice?.Invoke("Голос отключился. Запускаю его снова. Повтори просьбу.");
        }
        else Notice?.Invoke("Голос отключился. Попробуй зажать микрофон ещё раз.");
    }

    void Drop(bool cancel)
    {
        DiscardReview();
        IVoiceProcess? child = _pipe;
        _pipe = null;
        _ready = false;
        _hintsDirty = true;
        if (child == null) return;
        try
        {
            if (cancel) child.Write("{\"do\":\"cancel\"}");
            child.Write("{\"do\":\"quit\"}");
        }
        catch (Exception e) when (ProcessError(e)) { }
        finally { child.Dispose(); }
    }

    void BadReply()
    {
        Drop(Active);
        Finish();
        Notice?.Invoke("Не понял ответ от микрофона. Попробуй ещё раз.");
    }

    void Receive(string line)
    {
        Dictionary<string, object>? message;
        try
        {
            if (line.Length > 65536) { BadReply(); return; }
            message = _json.Deserialize<Dictionary<string, object>>(line);
        }
        catch (Exception e) when (e is ArgumentException or InvalidOperationException or FormatException or OverflowException)
        {
            BadReply();
            return;
        }

        if (message == null || !message.TryGetValue("is", out object tag) || tag is not string kind)
        {
            BadReply();
            return;
        }

        string Field(string name) =>
            message.TryGetValue(name, out object value) && value is string s ? s : "";

        switch (kind)
        {
            case "ready":
                if (_ready) return;
                _ready = true;
                if (State == Stage.Forgetting)
                {
                    Write(ForgetCommand);
                    return;
                }
                if (SendHints() && State == Stage.Loading) BeginListening();
                if (State == Stage.Idle) Changed?.Invoke();
                return;

            case "learned":
                // И ok:true, и ok:false относятся к уже отправленной просьбе.
                // Ответ может прийти во время следующей записи.
                return;

            case "forgotten":
                if (!_ready || State != Stage.Forgetting) return;
                Finish();
                Notice?.Invoke(Forgotten);
                return;

            case "listening":
                if (State == Stage.Starting) Set(Stage.Listening);
                return;

            case "level":
                if (State == Stage.Listening &&
                    message.TryGetValue("value", out object level) && level is int n)
                {
                    Level = Math.Max(0, Math.Min(100, n));
                    Changed?.Invoke();
                }
                return;

            case "text":
                if (!Active) return;
                if (State != Stage.Recognising) { BadReply(); return; }
                string text = Field("text").Trim();
                if (text.Length == 0 || text.Length > 4096 || text.Any(char.IsControl))
                {
                    BadReply();
                    return;
                }

                // Старый распознаватель не присылает sure. Неизвестное значение
                // считаем сомнением, даже если услышали простую команду или «стоп».
                bool sure = !message.TryGetValue("sure", out object confidence) || confidence is true;
                bool restricted = _onlyStop || _busy();
                ActionKind action = sure
                    ? Decide(text, restricted, _aliases)
                    : restricted ? ActionKind.Ignore : ActionKind.Review;

                DiscardReview();
                if (action == ActionKind.Review)
                {
                    string raw = Field("raw");
                    if (raw.Length > 0 && raw.Length <= 200 && text.Length <= 200 &&
                        !string.IsNullOrWhiteSpace(raw) && !raw.Any(char.IsControl))
                        _review = (raw, text);
                }

                Finish();
                if (action != ActionKind.Ignore) Heard?.Invoke(text, action);
                else if (!_busy()) Notice?.Invoke(restricted
                    ? "Во время записи я был занят. Повтори просьбу."
                    : "Я не разобрал слова. Повтори просьбу.");
                return;

            case "empty":
                if (!Active) return;
                Finish();
                Notice?.Invoke(Field("why") switch
                {
                    "short" => "Слишком коротко. Зажми кнопку и повтори просьбу.",
                    "quiet" => "Плохо слышно. Скажи чуть громче.",
                    _ => "Я ничего не услышал. Попробуй ещё раз.",
                });
                return;

            case "error":
                string say = Field("say").Trim();
                Drop(Active);
                Finish();
                Notice?.Invoke(say.Length > 0 && say.Length <= 500 && !say.Any(char.IsControl)
                    ? say : "Микрофон не заработал. Проверь доступ к нему в настройках Windows.");
                return;

            default:
                BadReply();
                return;
        }
    }

    public void Dispose()
    {
        if (_disposed) return;
        _disposed = true;
        Drop(Active);
        Source = Hold.None;
        State = Stage.Idle;
        Level = 0;
    }
}
