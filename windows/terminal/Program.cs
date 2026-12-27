using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;

namespace Tropo.Terminal;

static class Program
{
    static int Main(string[] args)
    {
        Screen? screen = null;
        var services = new Services();
        var mute = new Mute();
        var volume = new Volume();
        var card = new CardSwitch();
        var lease = new Lease();
        var dns = new Dns();
        var proxy = new Proxy();
        var temp = new Temp(Temp.Folder);
        var program = new Winget(text => screen?.Busy(text));
        Change[] changes = { services, mute, volume, card, lease, dns, proxy, temp, program };

        if (args.Length > 0 && args[0] == Elevated.Key) return Elevated.Run(args, changes);
        screen = new Screen();
        if (args.Length > 0)
        {
            screen.Say($"Тропо {typeof(Program).Assembly.GetName().Version.ToString(3)}. Запусти без ключей и пиши обычными словами.");
            return args[0] == "--version" ? 0 : 2;
        }

        string home = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Tropo");
        FileStream? only = null;
        try
        {
            Directory.CreateDirectory(home);
            // Одна копия на человека: пока файл открыт, вторая не начнёт. Программу закрыли или убили, Windows отпустит его сама.
            only = new FileStream(Path.Combine(home, "lock"), FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
            var pc = new Pc(services, proxy, new SoundDoctor(services, mute, volume), new NetDoctor(services, card, lease, dns, proxy), temp, screen);
            var engine = new Engine(new Journal(Path.Combine(home, "journal.jsonl")), changes, Elevated.Ask);
            new Talk(screen, engine, pc, program, program, temp, new Brain(Path.Combine(home, "brain.json")), new Hands(() => new Desk())).Run();
            return 0;
        }
        catch (Exception e) when (Engine.Known(e))
        {
            screen.Say(only == null && e is IOException ? "Тропо уже открыт в другом окне. Пиши там." : $"Тропо не смог работать дальше. Windows ответила: {e.Message.Trim()}", Tone.Warn);
            screen.Line("Enter, чтобы закрыть ");
            return 1;
        }
        finally { only?.Dispose(); }
    }
}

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
    public Finding Net() => _net.Look(NetLook.Read(_services, _proxy));
    public void WaitForNet() => NetLook.WaitForAddress();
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

    public void Open(Window window)
    {
        // Программы Windows берём из её папки: рядом с Tropo.exe мог лежать чужой файл с тем же именем.
        string file = window.File.EndsWith(".exe") ? Path.Combine(Environment.SystemDirectory, window.File) : window.File;
        Process.Start(new ProcessStartInfo(file, window.Args) { UseShellExecute = true })?.Dispose();
    }
}
