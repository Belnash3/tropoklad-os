using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;

namespace Tropo.Terminal;

public sealed class Found
{
    public Found(string name, string id)
    {
        Name = name;
        Id = id;
    }

    public string Name { get; }
    public string Id { get; }
}

/// <summary>Частые программы: как их называют люди и точное имя пакета winget. Остальное ищет сам winget.</summary>
public static class Programs
{
    static readonly (string Id, string Name, string[] Words)[] List =
    {
        ("VideoLAN.VLC", "VLC", new[] { "vlc", "влц", "vlc media player" }),
        ("Google.Chrome", "Google Chrome", new[] { "chrome", "хром", "google chrome", "гугл хром" }),
        ("Mozilla.Firefox.ru", "Firefox", new[] { "firefox", "фаерфокс", "файрфокс", "mozilla", "мозилла" }),
        ("Telegram.TelegramDesktop", "Telegram", new[] { "telegram", "телеграм", "телеграмм", "телега", "телегу", "тг" }),
        ("Discord.Discord", "Discord", new[] { "discord", "дискорд" }),
        ("Valve.Steam", "Steam", new[] { "steam", "стим" }),
        ("7zip.7zip", "7-Zip", new[] { "7zip", "7-zip", "7 zip", "зип" }),
        ("OBSProject.OBSStudio", "OBS Studio", new[] { "obs", "обс", "obs studio" }),
        ("Notepad++.Notepad++", "Notepad++", new[] { "notepad++", "нотпад++" }),
        ("Microsoft.VisualStudioCode", "Visual Studio Code", new[] { "vscode", "vs code", "visual studio code" }),
        ("Zoom.Zoom", "Zoom", new[] { "zoom", "зум" }),
        ("TheDocumentFoundation.LibreOffice", "LibreOffice", new[] { "libreoffice", "libre office", "либре офис", "либреофис" }),
        ("qBittorrent.qBittorrent", "qBittorrent", new[] { "qbittorrent", "торрент", "кубиторрент" }),
        ("Audacity.Audacity", "Audacity", new[] { "audacity", "аудасити" }),
    };

    static readonly Regex Exact = new(@"^[A-Za-z0-9][A-Za-z0-9+_-]*(\.[A-Za-z0-9+_-]+)+\z", RegexOptions.CultureInvariant);

    public static Found? Known(string words)
    {
        foreach (var (id, name, list) in List)
            if (list.Contains(words) || id.Equals(words, StringComparison.OrdinalIgnoreCase)) return new(name, id);
        return null;
    }

    /// <summary>Похоже на точное имя пакета и ни на что другое: в командную строку winget попадает только такое.</summary>
    public static bool IsId(string id) => id.Length <= 128 && Exact.IsMatch(id);

    /// <summary>Слова для поиска: буквы, цифры и несколько знаков. Ключ winget из них не сложить.</summary>
    public static string Query(string words)
    {
        string text = Regex.Replace(words, @"[^\w\s.+#-]", " ", RegexOptions.CultureInvariant);
        text = Regex.Replace(text, @"\s+", " ").Trim().TrimStart('-', ' ');
        return text.Length > 60 ? text.Substring(0, 60).Trim() : text;
    }

    /// <summary>
    /// Таблица, которую печатает winget. Слова в шапке зависят от языка Windows, поэтому столбцы ищем
    /// по их местам: первый название, второй точное имя.
    /// </summary>
    public static List<Found> Table(string output)
    {
        string[] lines = output.Split('\n').Select(l => l.TrimEnd('\r')).Select(l => l.Substring(l.LastIndexOf('\r') + 1)).ToArray();
        var found = new List<Found>();
        int rule = Array.FindIndex(lines, l => Regex.IsMatch(l, @"^-{10,}\s*$"));
        if (rule < 1) return found;
        int[] starts = Regex.Matches(lines[rule - 1], @"\S+").Cast<Match>().Select(m => m.Index).ToArray();
        if (starts.Length < 3) return found;
        foreach (string line in lines.Skip(rule + 1))
        {
            // Ширина считается в клетках экрана, поэтому у строк с иероглифами столбцы съезжают: такие пропускаем.
            if (line.Length <= starts[1] || line[starts[1] - 1] != ' ') continue;
            string id = line.Substring(starts[1], Math.Min(starts[2], line.Length) - starts[1]).Trim();
            if (IsId(id)) found.Add(new(line.Substring(0, starts[1]).Trim(), id));
        }
        return found;
    }
}
