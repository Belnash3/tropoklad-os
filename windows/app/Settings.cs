using System;
using System.Collections.Generic;
using System.IO;
using System.Security.Cryptography;
using System.Text;

namespace Tropo.Share;

public interface IKeyStore
{
    byte[] Protect(byte[] key, byte[] address);
    byte[] Unprotect(byte[] data, byte[] address);
}

sealed class UserKey : IKeyStore
{
    public byte[] Protect(byte[] key, byte[] address) => ProtectedData.Protect(key, address, DataProtectionScope.CurrentUser);
    public byte[] Unprotect(byte[] data, byte[] address) => ProtectedData.Unprotect(data, address, DataProtectionScope.CurrentUser);
}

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
    readonly IKeyStore _store;
    string _protected = "";
    public string Centre { get; private set; } = "";
    public string Key { get; private set; } = "";
    public bool Ready => Centre != "" && Key != "";

    public void Connect(string centre, string key)
    {
        centre = centre.Trim();
        key = key.Trim();
        _ = new Link(centre, key);
        string data = Convert.ToBase64String(_store.Protect(Encoding.UTF8.GetBytes(key), Encoding.UTF8.GetBytes(centre)));
        Write(centre, data);
        Centre = centre;
        Key = key;
        _protected = data;
    }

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
    public Settings(string file, IKeyStore? store = null)
    {
        _file = file;
        _store = store ?? new UserKey();
        foreach (string line in ReadLines(file))
        {
            string[] pair = line.Split(new[] { '=' }, 2);
            if (pair.Length < 2) continue;
            string value = pair[1].Trim();
            switch (pair[0].Trim())
            {
                case "centre": Centre = value; break;
                case "protected_key": _protected = value; break;
                case "share": if (int.TryParse(value, out int share)) Share = share; break;
                case "tray_hint_shown": TrayHintShown = value == "1"; break;
            }
        }
        if (_protected == "") return;
        try
        {
            Key = Encoding.UTF8.GetString(_store.Unprotect(Convert.FromBase64String(_protected), Encoding.UTF8.GetBytes(Centre)));
        }
        catch (Exception e) when (e is FormatException or CryptographicException or NotSupportedException or ArgumentException) { }
    }

    void Write(string centre, string data)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(_file))!);
        File.WriteAllLines(_file, new[] { $"share={Share}", $"tray_hint_shown={(TrayHintShown ? 1 : 0)}",
            $"centre={centre}", $"protected_key={data}" });
    }

    /// <summary>Пишет файл. Диск полон или закрыт на запись: программа работает дальше, просто не запомнит.</summary>
    public void Save()
    {
        try { Write(Centre, _protected); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
    }

    static IEnumerable<string> ReadLines(string file)
    {
        try { return File.ReadAllLines(file); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { return Array.Empty<string>(); }
    }
}
