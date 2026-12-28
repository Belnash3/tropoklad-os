using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading;
using Tropo.Terminal;

static class DiagnosisChecks
{
    static readonly (string Phrase, Intent Intent, Window Page, string Result)[] Cases =
    {
        ("принтер не печатает", Intent.Printer, Window.Printers, "Установлено принтеров"),
        ("не видит флешку", Intent.Flash, Window.Usb, "USB-дисков — 1"),
        ("экран мелкий", Intent.Small, Window.Display, "125 %"),
        ("наушники не подключаются", Intent.Headphones, Window.Bluetooth, "можно слушать звук: 2"),
        ("само выключается", Intent.Shutdown, Window.Power, "внешнее питание")
    };

    static void Check(bool ok, string name)
    {
        if (!ok) throw new Exception("Ошибка — " + name);
    }

    public static void Run(Action<string, Action> check) => check("разбор бед: ответы, зависания, отказ, отмена", All);

    static void All()
    {
        foreach (var c in Cases)
        {
            Check(Words.Read(c.Phrase).Intent == c.Intent, c.Phrase);
            using var test = new Test();
            test.Hear(c.Phrase, false);
            Check(test.Lines.Count == 3 && test.Lines[0].StartsWith("1.") && test.Lines[1].StartsWith("2.")
                && test.Lines[2].Contains(c.Result) && test.Opened == null, c.Phrase);
            test.Hear(c.Phrase, true);
            Check(test.Opened == c.Page && c.Page.File.StartsWith("ms-settings:") && test.Journal.Entries.Count == 0, c.Phrase);
            foreach (int step in new[] { 1, 2 })
            foreach (string fault in new[] { "пусто", "ошибка", "зависло" })
            {
                using var failed = new Test { Fault = fault, At = step };
                try
                {
                    failed.Hear(c.Phrase, true);
                    Check(failed.Lines.Count == step + 1 && failed.Lines.Last().Contains(fault == "зависло" ? "Не дождался" : "Нет данных")
                        && failed.Opened == c.Page && failed.Journal.Entries.Count == 0, c.Phrase + fault + step);
                }
                finally { failed.Release.Set(); }
            }
        }
        foreach (var c in new[] { ("принтер не печатает", "Служба печати"), ("само выключается", "неожиданное завершение") })
        {
            using var test = new Test { FirstProblem = true };
            test.Hear(c.Item1, false);
            Check(test.Lines.Count == 2 && test.Lines.Last().Contains(c.Item2), c.Item1);
        }
        foreach (var c in new[] { ("принтер не печатает", "не показывает"), ("само выключается", "от батареи") })
        {
            using var test = new Test { Other = true };
            test.Hear(c.Item1, false);
            Check(test.Lines.Last().Contains(c.Item2), c.Item1);
        }
        // Звук, сеть и место чинит прежний разбор: он знает причины и умеет исправлять.
        foreach (var c in new[] { ("нет звука", Intent.Sound), ("в наушниках тишина", Intent.Sound), ("не слышно в наушниках", Intent.Sound), ("не открывается сайт", Intent.Net), ("комп тормозит", Intent.Check), ("мало места", Intent.Space) })
            Check(Words.Read(c.Item1).Intent == c.Item2, c.Item1);
        Check(Words.Read("не проверяй принтер").Intent == Intent.Leave, "отказ от проверки");
        Check(Words.Read("покажи, где включается звук").Intent == Intent.Show, "показ");
        Check(Words.Read("проверь компьютер").Intent == Intent.Check, "общая проверка");
        Check(Words.Read("ytn pderf").Intent == Intent.Sound, "раскладка");
    }
}

sealed class Switch : Change
{
    public override string Name { get; }
    public string Value;
    public Switch(string name, string value) { Name = name; Value = value; }
    public override bool Fits(string target, string state) => target == "device" && state is "on" or "off" or "1" or "40";
    public override string Read(string target) => Value;
    public override void Set(string target, string state, Action<int, string> started) => Value = state;
    public override string Say(string target, string state) => state;
}

sealed class Test : IChecks, IPc, IScreen, IPrograms, IDisposable
{
    public readonly Switch Mute = new("mute", "off"), Volume = new("volume", "1");
    public readonly Journal Journal;
    public readonly List<string> Lines = new();
    public readonly ManualResetEventSlim Release = new();
    public Window? Opened;
    public bool FirstProblem, Other;
    public int At;
    public string Fault = "";
    readonly string _file = Path.GetTempFileName();
    readonly Talk _talk;
    int _step, _asked;
    bool _yes;

    public Test()
    {
        Journal = new Journal(_file);
        var engine = new Engine(Journal, new Change[] { Mute, Volume }, (_, _, _, _) => throw new Exception("Права"));
        var diagnosis = new Diagnosis(this, 250);
        _talk = new Talk(this, engine, this, this, Mute, Volume, new Brain(_file + ".unused"),
            new Hands(() => throw new Exception()), diagnosis: diagnosis);
    }

    public void Dispose() { Release.Set(); File.Delete(_file); }
    public void Hear(string phrase, bool yes)
    {
        _step = _asked = 0;
        Lines.Clear();
        Opened = null;
        _yes = yes;
        if (!_talk.Hear(phrase) || _asked != 1) throw new Exception("Ожидался один вопрос — " + phrase);
    }

    T? Read<T>(T value) where T : struct
    {
        if (++_step != At) return value;
        if (Fault == "ошибка") throw new IOException();
        if (Fault == "зависло") { Release.Wait(5000); return value; }
        return null;
    }
    public bool? Printing() => Read(!FirstProblem);
    public int? Printers() => Read(Other ? 0 : 2);
    public int? UsbDisks() => Read(1);
    public int? Removable() => Read(0);
    public int? Width() => Read(1920);
    public int? Scale() => Read(125);
    public int? Bluetooth() => Read(3);
    public int? Outputs() => Read(2);
    public bool? Unexpected() => Read(FirstProblem);
    public bool? OnBattery() => Read(Other);
    public void Say(string text, Tone tone = Tone.Plain) => Lines.Add(text);
    public bool Agree(string question) { _asked++; return _yes; }
    public void Open(Window window) => Opened = window;
    public void Busy(string text) => throw new Exception(text);
    public string? Line(string prompt) => throw new Exception();
    public string Secret(string prompt) => throw new Exception();
    public IEnumerable<Line> Computer() => throw new Exception();
    public Finding Sound() => throw new Exception();
    public Finding Net() => throw new Exception();
    public void WaitForNet() => throw new Exception();
    public (IEnumerable<string> Lines, bool Whole) Space() => throw new Exception();
    public (int Files, long Bytes) Temp() => throw new Exception();
    public ISet<string> Shortcuts() => throw new Exception();
    public void Malysh() => throw new Exception();
    public string Missing() => throw new Exception();
    public List<Found> Search(string words) => throw new Exception();
}
