using System;
using System.Collections.Generic;
using System.IO;

namespace Tropo.Share;

/// <summary>
/// Настройки: строки «имя=значение» в %APPDATA%\Tropoklad\share.ini.
/// Включена ли раздача, здесь не хранится нарочно: после запуска она всегда выключена.
/// </summary>
public sealed class Settings
{
    public const int MinShare = 10, MaxShare = 100;

    public static string DefaultFile => Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "Tropoklad", "share.ini");

    readonly string _file;
    int _share = MinShare;

    /// <summary>Доля в процентах. Меньше 10 и больше 100 не бывает.</summary>
    public int Share
    {
        get => _share;
        set => _share = Math.Max(MinShare, Math.Min(MaxShare, value));
    }

    /// <summary>Уже сказали, что закрытое окно остаётся у часов.</summary>
    public bool TrayHintShown { get; set; }

    /// <summary>Читает файл. Нет файла или в нём мусор: остаются значения по умолчанию.</summary>
    public Settings(string file)
    {
        _file = file;
        foreach (string line in ReadLines(file))
        {
            string[] pair = line.Split(new[] { '=' }, 2);
            if (pair.Length < 2) continue;
            string value = pair[1].Trim();
            switch (pair[0].Trim())
            {
                case "share": if (int.TryParse(value, out int share)) Share = share; break;
                case "tray_hint_shown": TrayHintShown = value == "1"; break;
            }
        }
    }

    /// <summary>Пишет файл. Диск полон или закрыт на запись: программа работает дальше, просто не запомнит.</summary>
    public void Save()
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(_file)!);
            File.WriteAllLines(_file, new[] { $"share={Share}", $"tray_hint_shown={(TrayHintShown ? 1 : 0)}" });
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
    }

    static IEnumerable<string> ReadLines(string file)
    {
        try { return File.ReadAllLines(file); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { return Array.Empty<string>(); }
    }
}
