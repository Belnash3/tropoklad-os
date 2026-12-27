using System;
using System.Diagnostics;
using System.Threading;
using System.Threading.Tasks;
using Json = System.Collections.Generic.Dictionary<string, object>;

namespace Tropo.Share;

sealed class Node : INode
{
    readonly Settings _settings;
    readonly int _port;
    readonly object _gate = new();
    Run? _run;
    object? _starting;
    string _note = "Выключен.";
    public event Action? Stopped;
    public string Note
    {
        get
        {
            if (!_settings.Ready) return "В разделе «Подключение» укажите адрес центра и ключ компьютера.";
            lock (_gate) return _run?.Note ?? _note;
        }
    }

    public Node(Settings settings, int port = 11434) => (_settings, _port) = (settings, port);

    public void Start(int share)
    {
        var ticket = new object();
        lock (_gate)
        {
            if (_run != null || _starting != null) return;
            if (!_settings.Ready) throw new Refused("centre", Note);
            _starting = ticket;
        }
        try
        {
            var link = new Link(_settings.Centre, _settings.Key);
            var brain = new Brain(_port);
            lock (_gate) if (_starting != ticket) return;
            var entry = link.Call("node/enter", new { share, models = brain.Models });
            var run = new Run(this, link, brain, (string)entry["session"], share);
            lock (_gate)
            {
                if (_starting != ticket) { run.Stop(); return; }
                _run = run;
                Task.Run(run.Life);
            }
        }
        finally { lock (_gate) if (_starting == ticket) _starting = null; }
    }

    public void SetShare(int share)
    {
        lock (_gate) if (_run != null) _run.Share = share;
    }

    public void Stop() => Quit(null, "Выключен.");

    void Quit(Run? caller, string note)
    {
        lock (_gate)
        {
            if (caller == null) _starting = null;
            if (_run == null || caller != null && _run != caller) return;
            _note = note;
            var run = _run;
            _run = null;
            run.Stop();
        }
        if (caller != null) Stopped?.Invoke();
    }

    // У каждого включения своя сессия, флажок остановки и список загруженных моделей.
    sealed class Run(Node owner, Link link, Brain brain, string session, int share)
    {
        readonly CancellationTokenSource _off = new();
        int _fails;
        public volatile int Share = share;
        public volatile string Note = "Жду заданий.";

        public void Stop()
        {
            _off.Cancel();
            // При выходе из трея даём запросам закончиться после закрытия окна.
            new Thread(brain.Free).Start();
            new Thread(() =>
            {
                try { link.Call("node/leave", new { session }, 3); }
                catch (Exception e) when (e is Offline or Refused) { }
            }).Start();
        }

        public void Life()
        {
            int pause = 1000;
            try
            {
                while (!_off.IsCancellationRequested)
                {
                    try
                    {
                        var result = link.Call("node/take", new { session, wait = 25 }, 35, _off.Token);
                        if (pause > 1000) Note = "Жду заданий.";
                        pause = 1000;
                        if (result["job"] is Json job) Work(job);
                    }
                    catch (Offline e)
                    {
                        Note = e.Message;
                        _off.Token.WaitHandle.WaitOne(pause);
                        pause = Math.Min(pause * 2, 10000);
                    }
                }
            }
            catch (Exception e) when (e is Refused or Dead) { owner.Quit(this, e.Message); }
            catch (Exception) { owner.Quit(this, "Не удалось разобрать ответ. Раздача выключена."); }
        }

        void Work(Json job)
        {
            var clock = Stopwatch.StartNew();
            string lease = (string)job["lease"];
            using var drop = CancellationTokenSource.CreateLinkedTokenSource(_off.Token);
            if (drop.IsCancellationRequested) return;
            var beats = Task.Run(() => Beats(lease, drop));
            try
            {
                string? answer = null;
                try
                {
                    Note = "Считаю ответ.";
                    answer = brain.Work((string)job["model"], (string)job["prompt"], drop.Token);
                    _fails = 0;
                }
                catch (Exception e) when (e is not Dead)
                {
                    if (drop.IsCancellationRequested) return;
                    Note = "Задание не вышло. Проверьте модель в Ollama.";
                    _fails++;
                }
                Say(lease, answer, drop.Token);
            }
            finally
            {
                drop.Cancel();
                beats.GetAwaiter().GetResult();
            }
            if (_fails >= 3) throw new Dead("3 задания подряд не вышли, раздача выключена. " + Note);
            if (_fails == 0) Note = "Жду заданий.";
            Rest(clock);
        }

        void Beats(string lease, CancellationTokenSource drop)
        {
            while (!drop.Token.WaitHandle.WaitOne(20000))
            {
                try
                {
                    var result = link.Call("node/beat", new { session, share = Share, lease }, stop: drop.Token);
                    if (!(bool)result["go_on"]) drop.Cancel();
                }
                catch (Offline) { }
                catch (Refused e) when (e.Code == "late") { drop.Cancel(); }
                catch { drop.Cancel(); throw; }
            }
        }

        void Say(string lease, string? answer, CancellationToken drop)
        {
            int pause = 500;
            while (!drop.IsCancellationRequested)
            {
                try
                {
                    if (answer == null) link.Call("node/decline", new { lease }, stop: drop);
                    else link.Call("node/answer", new { lease, answer }, stop: drop);
                    return;
                }
                catch (Offline e)
                {
                    Note = e.Message;
                    drop.WaitHandle.WaitOne(pause);
                    pause = Math.Min(pause * 2, 10000);
                }
                catch (Refused e) when (e.Code is "bad" or "late")
                {
                    Note = e.Message;
                    if (e.Code == "late" || answer == null) return;
                    answer = null;
                    _fails++;
                }
            }
        }

        void Rest(Stopwatch clock)
        {
            double busy = clock.Elapsed.TotalMilliseconds, told = busy;
            while (!_off.IsCancellationRequested)
            {
                double left = busy * 100 / Share - clock.Elapsed.TotalMilliseconds;
                if (left <= 0 || _off.Token.WaitHandle.WaitOne((int)Math.Ceiling(Math.Min(left, 1000)))) return;
                if (clock.Elapsed.TotalMilliseconds - told < 20000) continue;
                told = clock.Elapsed.TotalMilliseconds;
                try { link.Call("node/beat", new { session, share = Share }, stop: _off.Token); }
                catch (Offline) { }
            }
        }
    }
}
