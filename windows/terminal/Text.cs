using System;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;

namespace Tropo.Terminal;

static class Text
{
    static readonly CultureInfo Russian = CultureInfo.GetCultureInfo("ru-RU");

    static readonly Lazy<string> Word = new(() => Named(Ask(), Environment.OSVersion.Version.Build));

    /// <summary>Как эта Windows зовёт свои настройки. Слово берём у неё самой, чтобы человек увидел его и у нас, и на экране.</summary>
    public static string Settings => Word.Value;

    /// <summary>Windows не ответила: в 10 это «Параметры», в 11 «Настройки».</summary>
    public static string Named(string? said, int build)
        => said is { Length: > 1 and < 40 } && char.IsLetter(said[0]) && !said.Contains(":") ? said : build >= 22000 ? "Настройки" : "Параметры";

    static string? Ask()
    {
        string file = Path.Combine(Path.GetDirectoryName(Permit.Settings)!, "resources.pri");
        var said = new StringBuilder(200);
        try { return SHLoadIndirectString($"@{{{file}?ms-resource://windows.immersivecontrolpanel/resources/DisplayName}}", said, said.Capacity, IntPtr.Zero) == 0 ? said.ToString() : null; }
        catch (Exception e) when (e is DllNotFoundException or EntryPointNotFoundException) { return null; }
    }

    [DllImport("shlwapi.dll", CharSet = CharSet.Unicode, ExactSpelling = true)]
    static extern int SHLoadIndirectString(string source, StringBuilder text, int size, IntPtr reserved);

    public static string Limit(string text, int length) => text.Length <= length ? text
        : text.Substring(0, length > 0 && char.IsHighSurrogate(text[length - 1]) ? length - 1 : length);

    public static string Size(long bytes)
    {
        double value = bytes / 1048576.0;
        if (value < 1) return bytes == 0 ? "0 МБ" : "меньше 1 МБ";
        return value < 1000 ? $"{Math.Round(value)} МБ" : (value / 1024).ToString(value < 10240 ? "0.#" : "0", Russian) + " ГБ";
    }

    /// <summary>1 файл, 2 файла, 5 файлов.</summary>
    public static string Count(int n, string one, string few, string many)
    {
        int tens = n % 100, ones = n % 10;
        return $"{n} {(tens is > 10 and < 20 ? many : ones == 1 ? one : ones is > 1 and < 5 ? few : many)}";
    }
}
