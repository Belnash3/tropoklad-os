using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;

namespace Tropo.Terminal;

/// <summary>
/// Чистка временных файлов человека. Папка одна и берётся у Windows, а не из переменной TEMP:
/// переменную могли направить куда угодно. Документы, загрузки и рабочий стол сюда не попадают.
/// </summary>
public sealed class Temp : Change
{
    public const string Clean = "clean";

    readonly string _root;
    readonly TimeSpan _age;
    Dictionary<string, (long Size, DateTime Created, DateTime Written)>? _shown;

    public Temp(string root, TimeSpan? age = null)
    {
        _root = root;
        _age = age ?? TimeSpan.FromDays(1);
    }

    public static string Folder => SettingsFile.LocalFolder("Temp");

    public override string Name => "temp";
    public override string NoUndo => "Удалённые временные файлы вернуть нельзя.";
    public override bool Fits(string target, string state) => target == "user" && state == Clean;
    public override string Read(string target) => "";
    public override string Say(string target, string state) => "чистка временных файлов";

    public override void Set(string target, string state, Action<int, string> started)
    {
        int files = 0;
        long bytes = 0;
        // За время вопроса могли появиться другие файлы, в том числе со старыми датами.
        var shown = _shown;
        _shown = null;
        if (shown == null) throw new TropoException("Сначала нужно проверить временные файлы.");
        foreach (FileInfo file in Old().Where(unit => unit.All(f => shown.TryGetValue(f.FullName, out var was) && was == Stamp(f))).SelectMany(unit => unit))
        {
            long size = file.Length;
            try
            {
                // Открываем только для себя и просим удалить при закрытии: файл, занятый программой, не откроется и останется.
                new FileStream(file.FullName, FileMode.Open, FileAccess.Read, FileShare.None, 1, FileOptions.DeleteOnClose).Dispose();
                files++;
                bytes += size;
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
        }
        Report = files == 0 ? "Ничего не удалил: файлы изменились или заняты."
            : $"Готово: удалил {Text.Count(files, "временный файл", "временных файла", "временных файлов")}, освободил {Text.Size(bytes)}.";
    }

    static (long, DateTime, DateTime) Stamp(FileInfo file) => (file.Length, file.CreationTimeUtc, file.LastWriteTimeUtc);

    public (int Files, long Bytes) Look()
    {
        FileInfo[] files = Old().SelectMany(unit => unit).ToArray();
        _shown = files.ToDictionary(f => f.FullName, Stamp, StringComparer.Ordinal);
        return (files.Length, files.Sum(f => f.Length));
    }

    /// <summary>
    /// Файлы старше суток. Каждая папка внутри Temp это одно целое: если в ней что-то свежее, занятое
    /// или ссылка в другое место, не трогаем её всю. Иначе можно сломать программу, которая сейчас работает.
    /// </summary>
    IEnumerable<List<FileInfo>> Old()
    {
        var root = new DirectoryInfo(_root);
        if (!root.Exists || Link(root)) yield break;
        FileSystemInfo[] items;
        try { items = root.GetFileSystemInfos(); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { yield break; }
        foreach (FileSystemInfo item in items)
        {
            var unit = new List<FileInfo>();
            bool free;
            try { free = Take(item, unit); }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException) { free = false; }
            if (free && unit.Count > 0) yield return unit;
        }
    }

    bool Take(FileSystemInfo item, List<FileInfo> unit)
    {
        if (Link(item) || Fresh(item)) return false;
        if (item is DirectoryInfo folder) return folder.GetFileSystemInfos().All(inner => Take(inner, unit));
        var file = (FileInfo)item;
        // Занят другой программой: здесь вылетит IOException, и вся папка останется целой.
        using (new FileStream(file.FullName, FileMode.Open, FileAccess.Read, FileShare.None)) unit.Add(file);
        return true;
    }

    static bool Link(FileSystemInfo item) => (item.Attributes & FileAttributes.ReparsePoint) != 0;

    bool Fresh(FileSystemInfo item)
    {
        DateTime edge = DateTime.UtcNow - _age;
        return item.LastWriteTimeUtc > edge || item.CreationTimeUtc > edge;
    }
}

/// <summary>Считает, что занимает системный диск. Только смотрит.</summary>
static class Space
{
    static readonly TimeSpan Limit = TimeSpan.FromMinutes(2);

    public static DriveInfo Disk => new(Path.GetPathRoot(Environment.SystemDirectory));

    public static (List<(string Name, long Bytes)> Top, bool Whole) Look(Action<string> busy)
    {
        var clock = Stopwatch.StartNew();
        var found = new List<(string, long)>();
        string root = Disk.Name, home = Environment.GetFolderPath(Environment.SpecialFolder.UserProfile);
        bool whole = true;
        void Add(string name, string path)
        {
            if (clock.Elapsed > Limit) { whole = false; return; }
            busy($"Считаю: {name}");
            found.Add((name, Size(path, () => clock.Elapsed > Limit)));
        }

        // Свои папки сначала: в них человек разберётся сам, и на них времени точно хватит.
        var named = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase)
        {
            [Path.Combine(home, "Downloads")] = "Загрузки",
            [Environment.GetFolderPath(Environment.SpecialFolder.MyDocuments)] = "Документы",
            [Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory)] = "Рабочий стол",
            [Environment.GetFolderPath(Environment.SpecialFolder.MyVideos)] = "Видео",
            [Environment.GetFolderPath(Environment.SpecialFolder.MyPictures)] = "Изображения",
            [Environment.GetFolderPath(Environment.SpecialFolder.MyMusic)] = "Музыка",
            [Path.Combine(home, "AppData")] = "Данные программ (AppData)",
            [Path.Combine(root, "Windows")] = "Windows (примерно)",
            [Path.Combine(root, "Program Files")] = "Программы (Program Files)",
            [Path.Combine(root, "Program Files (x86)")] = "Программы (Program Files (x86))",
            [Path.Combine(root, "ProgramData")] = "Общие данные программ (ProgramData)",
        };
        foreach (var pair in named.Where(p => p.Key.StartsWith(root, StringComparison.OrdinalIgnoreCase))) Add(pair.Value, pair.Key);
        foreach (DirectoryInfo folder in Folders(home).Concat(Folders(root)))
        {
            if (named.ContainsKey(folder.FullName) || home.StartsWith(folder.FullName, StringComparison.OrdinalIgnoreCase)) continue;
            Add(folder.FullName, folder.FullName);
        }
        foreach (FileInfo file in Items(root).OfType<FileInfo>())
            found.Add((file.Name.ToLowerInvariant() switch
            {
                "pagefile.sys" => "Файл подкачки Windows",
                "hiberfil.sys" => "Файл гибернации Windows",
                _ => file.FullName,
            }, file.Length));
        return (found.Where(f => f.Item2 >= 100L << 20).OrderByDescending(f => f.Item2).Take(8).ToList(), whole);
    }

    static IEnumerable<DirectoryInfo> Folders(string path) =>
        Items(path).OfType<DirectoryInfo>().Where(d => (d.Attributes & FileAttributes.ReparsePoint) == 0);

    static FileSystemInfo[] Items(string path)
    {
        try { return new DirectoryInfo(path).GetFileSystemInfos(); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException) { return Array.Empty<FileSystemInfo>(); }
    }

    static long Size(string path, Func<bool> stop)
    {
        // Файл из облака, которого на диске нет, места не занимает.
        const FileAttributes away = FileAttributes.Offline | (FileAttributes)0x400000;
        long total = 0;
        var queue = new Stack<string>();
        queue.Push(path.StartsWith(@"\\") ? path : @"\\?\" + path);
        while (queue.Count > 0 && !stop())
            foreach (FileSystemInfo item in Items(queue.Pop()))
            {
                if (item is FileInfo file) total += (file.Attributes & away) == 0 ? file.Length : 0;
                else if ((item.Attributes & FileAttributes.ReparsePoint) == 0) queue.Push(item.FullName);
            }
        return total;
    }
}
