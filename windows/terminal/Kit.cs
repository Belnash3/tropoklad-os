using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Threading;

namespace Tropo.Terminal;

/// <summary>Всё, что Тропо умеет менять в Windows.</summary>
sealed class Parts
{
    public readonly Services Services = new();
    public readonly Mute Mute = new();
    public readonly Volume Volume = new();
    public readonly CardSwitch Card = new();
    public readonly Lease Lease = new();
    public readonly Dns Dns = new();
    public readonly Proxy Proxy = new();
    public readonly Temp Temp = new(Temp.Folder);
    public readonly Winget Program;

    public Parts(Action<string> busy) => Program = new Winget(busy);

    public Change[] All => new Change[] { Services, Mute, Volume, Card, Lease, Dns, Proxy, Temp, Program };
}

/// <summary>
/// Собранный разговор. Систему меняет одна копия Тропо, терминал или малыш: на время дела она берёт замок.
/// </summary>
sealed class Kit
{
    public static string Home => SettingsFile.LocalFolder("Tropo");

    public static Brain Brain() => new(Path.Combine(Home, "brain.json"));
    public static Gate Gate() => new(Path.Combine(Home, "gate.json"));

    public Kit(IScreen screen, Brain brain, Gate gate)
    {
        var parts = new Parts(screen.Busy);
        var sound = new SoundDoctor(parts.Services, parts.Mute, parts.Volume);
        var pc = new Pc(parts.Services, parts.Proxy, sound,
            new NetDoctor(parts.Services, parts.Card, parts.Lease, parts.Dns, parts.Proxy), parts.Temp, screen);
        // Первый Load выполняется под замком, как и все следующие.
        var journal = new Journal(Path.Combine(Home, "journal.jsonl"), load: false);
        var engine = new Engine(journal, parts.All, Elevated.Ask);
        Talk = new Talk(screen, engine, pc, parts.Program, parts.Program, parts.Temp, brain, new Hands(() => new Desk()), () =>
        {
            Directory.CreateDirectory(Home);
            FileStream alone = Alone(Path.Combine(Home, "lock"), 3);
            try
            {
                journal.Load();
                brain.Load();
                gate.Load();
                return alone;
            }
            catch
            {
                alone.Dispose();
                throw;
            }
        }, gate, new Diagnosis(new WindowsChecks()));
    }

    public Talk Talk { get; }

    /// <summary>Пока файл открыт, вторая копия за дело не возьмётся. Программу закрыли или убили, Windows отпустит его сама.</summary>
    public static FileStream Alone(string file, int seconds)
    {
        for (var clock = Stopwatch.StartNew(); ; Thread.Sleep(100))
        {
            NetworkWait.Check();
            try
            {
                var stream = new FileStream(file, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
                try { stream.Lock(0, 1); return stream; }
                catch { stream.Dispose(); throw; }
            }
            catch (IOException) when (clock.Elapsed.TotalSeconds < seconds) { }
            catch (IOException) { throw new TropoException("Тропо занят в другом окне. Ответь ему там или подожди, потом повтори."); }
        }
    }
}

/// <summary>Глаза и двери разговора в настоящей Windows.</summary>
sealed class Pc : IPc
{
    readonly Change _services, _proxy;
    readonly SoundDoctor _sound;
    readonly NetDoctor _net;
    readonly Temp _temp;
    readonly IScreen _screen;

    public Pc(Change services, Change proxy, SoundDoctor sound, NetDoctor net, Temp temp, IScreen screen)
    {
        _services = services;
        _proxy = proxy;
        _sound = sound;
        _net = net;
        _temp = temp;
        _screen = screen;
    }

    public IEnumerable<Line> Computer() => Look.Computer();
    public Finding Sound() => _sound.Look(SoundLook.Read(_services));
    public Finding Net() => _net.Look(_screen is Screen terminal
        ? terminal.Wait(() => NetworkWait.Run(() => NetLook.Read(_services, _proxy), 30000), "Смотрю сеть") : NetLook.Read(_services, _proxy));
    public void WaitForNet()
    {
        if (_screen is Screen terminal)
            terminal.Wait(() => { NetLook.WaitForAddress(); return true; }, "Жду, пока сеть поднимется");
        else NetLook.WaitForAddress();
    }
    public (int Files, long Bytes) Temp() => _temp.Look();

    public (IEnumerable<string> Lines, bool Whole) Space()
    {
        DriveInfo disk = Terminal.Space.Disk;
        var (top, whole) = Terminal.Space.Look(_screen.Busy);
        var lines = new List<string> { $"На диске {disk.Name.TrimEnd('\\')} свободно {Text.Size(disk.AvailableFreeSpace)} из {Text.Size(disk.TotalSize)}. Больше всего занимают:" };
        lines.AddRange(top.Select(t => $"  {Text.Size(t.Bytes),8}  {t.Name}"));
        return (lines, whole);
    }

    public ISet<string> Shortcuts() => Terminal.Shortcuts.All();

    public void Malysh() => Terminal.Malysh.Pet.Call();

    public void Open(Window window)
    {
        // Программы Windows берём из её папки: рядом с Tropo.exe мог лежать чужой файл с тем же именем.
        string file = window.File.EndsWith(".exe") ? Path.Combine(Environment.SystemDirectory, window.File) : window.File;
        Process.Start(new ProcessStartInfo(file, window.Args) { UseShellExecute = true })?.Dispose();
    }
}
