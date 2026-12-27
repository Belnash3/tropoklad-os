using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;

namespace Tropo.Terminal;

public interface IPrograms
{
    /// <summary>Чего не хватает, чтобы ставить программы. Пусто: всё на месте.</summary>
    string Missing();
    List<Found> Search(string words);
}

/// <summary>Программа, поставленная или нет. Ставит и удаляет сам winget, источник только его общий каталог.</summary>
public sealed class Winget : Change, IPrograms
{
    public const string Here = "installed", Absent = "absent";
    const int NotFound = unchecked((int)0x8A150014);
    const string Common = " --exact --source winget --accept-source-agreements --disable-interactivity";

    readonly Action<string> _busy;

    public Winget(Action<string> busy) => _busy = busy;

    static string File => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), @"Microsoft\WindowsApps\winget.exe");

    public override string Name => "program";
    public override int Settle => 60;   // удалялки часто доделывают своё уже после winget
    public override string UndoNote(string state) => "Программа удалится. Её настройки и файлы, которые ты в ней сделал, winget не трогает.";
    public override bool Fits(string target, string state) => Programs.IsId(target) && state is Here or Absent;

    public string Missing()
    {
        const string how = " Программы я ставлю через него. Обнови «Установщик приложения» в Microsoft Store и повтори.";
        if (!System.IO.File.Exists(File)) return "В этой Windows нет winget, установщика программ от Microsoft." + how;
        var (code, text) = Ask("--version");
        Match version = Regex.Match(text, @"v?(\d+)\.(\d+)");
        if (code != 0 || !version.Success) return "winget есть, но не запускается." + how;
        return int.Parse(version.Groups[1].Value) > 1 || int.Parse(version.Groups[2].Value) >= 4 ? "" : $"winget слишком старый, версия {version.Value}." + how;
    }

    public List<Found> Search(string words)
    {
        _busy("Ищу в каталоге winget");
        var (code, text) = Ask($"search --query \"{words}\" --source winget --accept-source-agreements --disable-interactivity");
        if (code != 0 && code != NotFound) throw new TropoException(Why(code));
        return Programs.Table(text);
    }

    public override string Read(string target)
    {
        _busy("Смотрю, стоит ли программа");
        int code = Ask($"list --id {target}{Common}").Code;
        return code == 0 ? Here : code == NotFound ? Absent : throw new TropoException(Why(code));
    }

    /// <summary>
    /// Установка идёт в своей скрытой консоли, и вывод мы не читаем: закрытое окно Тропо её не оборвёт.
    /// </summary>
    public override void Set(string target, string state, Action<int, string> started)
    {
        Report = "";
        // Удаляем не совсем тихо: в тихом режиме установщик Windows не спрашивает о правах и просто отказывает.
        string args = state == Here ? $"install --id {target}{Common} --silent --accept-package-agreements" : $"uninstall --id {target}{Common}";
        using Process process = Process.Start(new ProcessStartInfo(File, args) { UseShellExecute = false, CreateNoWindow = true })!;
        started(process.Id, "winget");
        for (var clock = Stopwatch.StartNew(); !process.WaitForExit(1000);)
            _busy($"{(state == Here ? "Скачиваю и ставлю" : "Удаляю")}, прошло {clock.Elapsed:m\\:ss}. Внизу мигает щит? Нажми на него: Windows ждёт разрешения");
        const int restartLater = unchecked((int)0x8A150109);
        if (process.ExitCode == restartLater) Report = "Чтобы программа заработала, перезагрузи компьютер.";
        else if (process.ExitCode != 0) throw new TropoException(Why(process.ExitCode));
    }

    public override string Say(string target, string state) => state == Here ? $"программа {target} установлена" : $"программы {target} на компьютере нет";

    static (int Code, string Text) Ask(string args)
    {
        using Process process = Process.Start(new ProcessStartInfo(File, args)
        {
            UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, StandardOutputEncoding = Encoding.UTF8,
        })!;
        using var timer = new Timer(_ => { try { process.Kill(); } catch (Exception e) when (Engine.Known(e)) { } }, null, 60000, Timeout.Infinite);
        string text = process.StandardOutput.ReadToEnd();
        process.WaitForExit();
        return (process.ExitCode, text);
    }

    public static string Why(int code) => unchecked((uint)code) switch
    {
        // 0x8019 и дальше код ответа сайта: 0x193 это 403.
        >= 0x80190190 and <= 0x80190257 => $"Сайт программы не отдал файл, ответил кодом {code & 0xFFFF}. Попробуй позже.",
        0x8A150008 or 0x8A150107 or 0x80072EE7 or 0x80072EFD or 0x80072EE2 or 0x80072EFE => "winget не смог скачать нужное. Проверь интернет: напиши «нет интернета».",
        0x8A15000F or 0x8A150045 => "winget не смог открыть свой каталог программ. Проверь интернет: напиши «нет интернета». Если интернет есть, повтори через минуту.",
        0x8A150010 => "Для этого компьютера подходящей версии программы нет.",
        0x8A150011 => "Скачанный файл не совпал с тем, что обещал каталог. Ставить такое не стал.",
        NotFoundCode => "Такой программы в каталоге winget нет.",
        0x8A150030 => "Удалить не вышло. Если программа открыта, закрой её и повтори. В окне Windows о разрешении нужно ответить «Да».",
        0x8A150101 or 0x8A150103 => "Программа сейчас открыта. Закрой её и повтори.",
        0x8A150102 => "Windows сейчас ставит что-то другое. Подожди и повтори.",
        0x8A150105 => "На диске не хватает места. Напиши «мало места».",
        0x8A15010A => "Сначала перезагрузи компьютер, потом повтори.",
        0x8A15010C or 0x800704C7 => "Установщик остановился: в окне Windows ответили «Нет» или закрыли его.",
        0x8A15010F or 0x8A15003A => "Установку запретил администратор этого компьютера.",
        _ => $"winget не справился, код 0x{code:X8}.",
    };

    const uint NotFoundCode = unchecked((uint)NotFound);
}
