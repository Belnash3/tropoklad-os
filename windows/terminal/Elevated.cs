using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Linq;
using System.Reflection;

namespace Tropo.Terminal;

/// <summary>
/// Шаг с правами администратора: Tropo.exe запускает сам себя с тремя словами: что, где, на что поменять.
/// Команд здесь передать нельзя. Слова ещё раз сверяются со списком, наружу выходит только код.
/// </summary>
static class Elevated
{
    public const string Key = "--shag";
    const int Cancelled = 1223;

    public static void Ask(Change change, string target, string state, Action<int, string> started)
    {
        string file = Assembly.GetExecutingAssembly().Location;
        try
        {
            using Process? process = Process.Start(new ProcessStartInfo(file, $"{Key} {change.Name} {target} {state}")
            {
                UseShellExecute = true, Verb = "runas", WindowStyle = ProcessWindowStyle.Hidden,
            });
            if (process == null) throw new TropoException("Шаг с правами администратора не запустился.");
            started(process.Id, System.IO.Path.GetFileNameWithoutExtension(file));
            process.WaitForExit();
            if (process.ExitCode != 0) throw new TropoException("Windows не дала сделать этот шаг.");
        }
        catch (Win32Exception e) when (e.NativeErrorCode == Cancelled) { throw new NoRightsException(); }
        catch (Win32Exception)
        {
            throw new TropoException("Шаг с правами администратора не запустился. Если Tropo.exe лежит на сетевом диске, скопируй его на рабочий стол.");
        }
    }

    public static int Run(string[] args, IEnumerable<Change> changes)
    {
        Change? change = args.Length == 4 ? changes.FirstOrDefault(c => c.Name == args[1] && c.Admin) : null;
        if (change == null || !change.Fits(args[2], args[3])) return 2;
        try { change.Set(args[2], args[3], (_, _) => { }); }
        catch (Exception e) when (Engine.Known(e)) { return 1; }
        return 0;
    }
}
