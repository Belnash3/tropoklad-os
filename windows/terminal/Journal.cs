using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Web.Script.Serialization;

namespace Tropo.Terminal;

public enum Status { Begun, Done, Nothing, Undoing, Undone }

public sealed class Entry
{
    public int Id;
    public string At = "", Change = "", Target = "", From = "", To = "";
    public Status Status;
    /// <summary>Процесс, который делает шаг. После закрытия окна он может ещё работать.</summary>
    public int Pid;
    public string Process = "";
    /// <summary>Прочитан из файла: шаг сделан в прошлый раз или в другом окне.</summary>
    public bool Old;
}

/// <summary>
/// Журнал шагов: строки JSON в %LOCALAPPDATA%\Tropo\journal.jsonl. Строки только добавляются.
/// Здесь действие и его параметры. Того, что человек писал, в журнале нет.
/// </summary>
public sealed class Journal
{
    public const string Time = "yyyy-MM-dd HH:mm";

    readonly string _file;
    readonly List<Entry> _entries = new();
    readonly HashSet<int> _mine = new();

    public Journal(string file, bool load = true)
    {
        _file = file;
        if (load) Load();
    }

    /// <summary>Перечитывает файл: пока мы ждали человека, шаг могла сделать другая копия Тропо.</summary>
    public void Load()
    {
        _entries.Clear();
        var json = new JavaScriptSerializer();
        try
        {
            foreach (string line in File.ReadLines(_file, Encoding.UTF8)) Take(line, json);
        }
        catch (FileNotFoundException) { }
        catch (DirectoryNotFoundException) { }
    }

    public IReadOnlyList<Entry> Entries => _entries;

    public Entry Begin(string change, string target, string from, string to)
    {
        var entry = new Entry
        {
            Id = _entries.Count == 0 ? 1 : _entries.Max(e => e.Id) + 1,
            At = DateTime.Now.ToString(Time, CultureInfo.InvariantCulture),
            Change = change, Target = target, From = from, To = to,
        };
        Write(new()
        {
            ["id"] = entry.Id, ["at"] = entry.At, ["change"] = change, ["target"] = target,
            ["from"] = from, ["to"] = to, ["status"] = nameof(Status.Begun),
        });
        _entries.Add(entry);
        _mine.Add(entry.Id);
        return entry;
    }

    public void Mark(Entry entry, Status status)
    {
        Write(new() { ["id"] = entry.Id, ["status"] = status.ToString() });
        entry.Status = status;
        entry.Pid = 0;
    }

    public void Running(Entry entry, int pid, string process)
    {
        Write(new() { ["id"] = entry.Id, ["pid"] = pid, ["process"] = process });
        entry.Pid = pid;
        entry.Process = process;
    }

    void Write(Dictionary<string, object> row)
    {
        string line = new JavaScriptSerializer().Serialize(row) + "\n";
        using var stream = new FileStream(_file, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.Read);
        if (stream.Length > 0)
        {
            // Свет погас на середине строки: новую начинаем с чистого места.
            stream.Seek(-1, SeekOrigin.End);
            if (stream.ReadByte() != '\n') line = "\n" + line;
        }
        byte[] data = Encoding.UTF8.GetBytes(line);
        stream.Seek(0, SeekOrigin.End);
        stream.Write(data, 0, data.Length);
        stream.Flush(flushToDisk: true);
    }

    void Take(string line, JavaScriptSerializer json)
    {
        if (!line.TrimEnd().EndsWith("}", StringComparison.Ordinal)) return;
        Dictionary<string, object> row;
        try { row = json.Deserialize<Dictionary<string, object>>(line); }
        catch (Exception e) when (e is ArgumentException or InvalidOperationException or FormatException or InvalidCastException or OverflowException) { return; }
        if (row == null || !(row.TryGetValue("id", out object? number) && number is int id)) return;
        string Text(string key) => row.TryGetValue(key, out object? value) && value is string text ? text : "";
        if (row.ContainsKey("change"))
        {
            _entries.Add(new Entry
            {
                Id = id, Old = !_mine.Contains(id), At = Text("at"), Change = Text("change"), Target = Text("target"), From = Text("from"), To = Text("to"),
            });
            return;
        }
        Entry? entry = _entries.FindLast(e => e.Id == id);
        if (entry == null) return;
        if (row.TryGetValue("pid", out object? process) && process is int pid) (entry.Pid, entry.Process) = (pid, Text("process"));
        if (Enum.TryParse(Text("status"), out Status status)) (entry.Status, entry.Pid) = (status, 0);
    }
}
