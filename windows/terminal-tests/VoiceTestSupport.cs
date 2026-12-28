global using JavaScriptSerializer = System.Web.Script.Serialization.JavaScriptSerializer;

using System;
using System.Collections.Generic;
using System.IO;
using VoiceController = Tropo.Terminal.Malysh.Voice;

namespace Tropo.Terminal.Malysh;

/// <summary>Подменяет процесс распознавания. Ответы приходят только по команде теста.</summary>
internal sealed class Fake : IVoiceProcess
{
    readonly JavaScriptSerializer _json = new();
    Action<string?>? _receive;
    bool _ended;

    internal List<string> Lines { get; } = new();
    internal List<string> Commands { get; } = new();
    internal bool Disposed { get; private set; }
    internal bool Closed => Disposed;
    internal bool FailStart { get; set; }
    internal bool FailWrite { get; set; }

    public void Start(Action<string?> receive)
    {
        if (Disposed) throw new ObjectDisposedException(nameof(Fake));
        if (_receive != null) throw new InvalidOperationException("Процесс уже запущен.");
        if (FailStart) throw new FileNotFoundException("Не нашёл программу для голоса.");
        _receive = receive;
    }

    public void Write(string line)
    {
        if (Disposed || _ended || _receive == null || FailWrite)
            throw new IOException("Связь с голосом прервалась.");

        Lines.Add(line);
        var message = _json.Deserialize<Dictionary<string, object>>(line);
        if (message == null || !message.TryGetValue("do", out object value) ||
            value is not string command)
            throw new FormatException("В команде для распознавателя нет поля do.");

        Commands.Add(command);
    }

    internal void Emit(string line)
    {
        if (_receive == null) throw new InvalidOperationException("Процесс ещё не запущен.");

        // Уже прочитанная строка может дойти до окна после закрытия процесса.
        // Отбрасывать такие ответы должен сам Voice.
        _receive(line);
    }

    internal void Ready() => Emit("{\"is\":\"ready\"}");

    // Старый распознаватель присылает только text, без raw и sure.
    internal void Text(string text) => Emit(_json.Serialize(new { @is = "text", text }));

    internal void Die()
    {
        if (_ended) return;
        _ended = true;
        _receive?.Invoke(null);
    }

    public void Dispose() => Disposed = true;
}

/// <summary>Настоящий Voice с подменой процесса, часов и очереди окна.</summary>
internal sealed class Rig : IDisposable
{
    readonly Queue<Action> _pending = new();

    internal VoiceController Voice { get; }
    internal List<Fake> Children { get; } = new();
    internal List<(string Text, VoiceController.ActionKind Action)> Results { get; } = new();
    internal List<string> Notices { get; } = new();
    internal bool Busy { get; set; }
    internal bool FailStart { get; set; }
    internal bool Delay { get; set; }
    internal int Now { get; set; }

    internal Fake Child => Children.Count > 0
        ? Children[Children.Count - 1]
        : throw new InvalidOperationException("Распознаватель ещё не запускался.");

    internal Rig()
    {
        Voice = new VoiceController(Create, Post, () => Busy, () => Now);
        Voice.Heard += (text, action) => Results.Add((text, action));
        Voice.Notice += Notices.Add;
    }

    IVoiceProcess Create()
    {
        var child = new Fake { FailStart = FailStart };
        Children.Add(child);
        return child;
    }

    void Post(Action action)
    {
        if (Delay) _pending.Enqueue(action);
        else action();
    }

    // Выполняем события в порядке поступления, как в очереди окна.
    // После Dispose тоже доставляем их: защиту проверяем в самом Voice.
    internal void Drain()
    {
        while (_pending.Count > 0)
            _pending.Dequeue()();
    }

    internal void Listen(VoiceController.Hold source = VoiceController.Hold.Mouse)
    {
        Voice.Press(source);
        if (Voice.State == VoiceController.Stage.Loading) Child.Ready();

        if (Voice.State != VoiceController.Stage.Starting)
            throw new InvalidOperationException(
                $"Не удалось начать запись. Состояние: {Voice.State}.");

        Child.Emit("{\"is\":\"listening\"}");

        if (Voice.State != VoiceController.Stage.Listening)
            throw new InvalidOperationException("Голос не принял начало записи.");
    }

    internal void Say(string text)
    {
        Listen();
        Voice.Release(VoiceController.Hold.Mouse);
        Child.Text(text);
    }

    internal void Advance(int milliseconds)
    {
        Now = unchecked(Now + milliseconds);
        Voice.Tick();
    }

    public void Dispose() => Voice.Dispose();
}
