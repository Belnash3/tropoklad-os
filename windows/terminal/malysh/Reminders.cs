using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;

namespace Tropo.Terminal.Malysh;

/// <summary>Таймеры и напоминания. Лежат в файле: закрыл малыша, напомнит, когда откроешь снова.</summary>
public sealed class Reminders
{
    public sealed class Row
    {
        public long At { get; set; }
        public string Text { get; set; } = "";
    }

    const long Far = 253402300800;   // 10000 год: дальше дату не показать

    readonly string _file;
    readonly Func<DateTimeOffset> _now;
    readonly object _lock = new();
    List<Row> _rows = new();

    public Reminders(string file, Func<DateTimeOffset>? now = null)
    {
        _file = file;
        _now = now ?? (() => DateTimeOffset.Now);
        try
        {
            if (File.Exists(file)) _rows = (new JavaScriptSerializer().Deserialize<List<Row?>>(File.ReadAllText(file, Encoding.UTF8)) ?? new()).OfType<Row>().Where(r => r.Text != null && r.At is > 0 and < Far).ToList();
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or ArgumentException or InvalidOperationException or FormatException or OverflowException or InvalidCastException) { }
    }

    public Result Add(string text, int? seconds, string at)
    {
        DateTimeOffset now = _now(), when;
        if (seconds is { } wait) when = now.AddSeconds(wait);
        else if (DateTime.TryParseExact(at.Replace('T', ' '), new[] { "yyyy-MM-dd HH:mm", "yyyy-MM-dd HH:mm:ss" }, CultureInfo.InvariantCulture, DateTimeStyles.None, out DateTime clock)) when = new DateTimeOffset(clock);
        else return new("Не понял, когда напомнить. Скажи, например: через 20 минут.", false);
        if (when <= now) return new("Это время уже прошло.", false);
        if (when > now.AddDays(366)) return new("Так далеко не загадываю, до года.", false);
        text = Memory.Hide(Regex.Replace(text, @"\s+", " ").Trim());
        if (text == "") text = "Время вышло";
        if (text.Length > 200) text = text.Substring(0, 200);
        lock (_lock)
        {
            if (_rows.Count >= 30) return new("У меня уже тридцать напоминаний, больше не удержу. Скажи «отмени напоминания».", false);
            _rows.Add(new Row { At = when.ToUnixTimeSeconds(), Text = text });
            if (!Save())
            {
                _rows.RemoveAt(_rows.Count - 1);
                return new("Не смог записать напоминание на диск.", false);
            }
        }
        string day = when.LocalDateTime.Date == now.LocalDateTime.Date ? "" : when.LocalDateTime.Date == now.LocalDateTime.Date.AddDays(1) ? "завтра " : when.LocalDateTime.ToString("dd.MM ", CultureInfo.InvariantCulture);
        string exact = when - now >= TimeSpan.FromHours(1) ? $", {day}в {when.LocalDateTime:HH:mm}" : "";
        return new($"Напомню через {Span(when - now)}{exact}: {text}.");
    }

    public Result List(bool cancel)
    {
        lock (_lock)
        {
            if (_rows.Count == 0) return new("Напоминаний нет.");
            if (cancel)
            {
                List<Row> kept = _rows;
                _rows = new();
                if (Save()) return new($"Снял напоминания: {kept.Count}.");
                _rows = kept;
                return new("Не смог записать на диск, поэтому напоминания остались.", false);
            }
            return new(string.Join("\n", _rows.OrderBy(r => r.At).Select(r => $"• через {Span(DateTimeOffset.FromUnixTimeSeconds(r.At) - _now())}: {r.Text}")));
        }
    }

    internal bool Pending
    {
        get { lock (_lock) return _rows.Count != 0; }
    }

    /// <summary>Что пора показать. Показанное забываем.</summary>
    public string Due()
    {
        lock (_lock)
        {
            if (_rows.Count == 0) return "";
            long now = _now().ToUnixTimeSeconds();
            foreach (Row row in _rows)
                if (row.At <= now) return TakeDue(now);
            return "";
        }
    }

    string TakeDue(long now)
    {
        List<Row> due = _rows.Where(r => r.At <= now).OrderBy(r => r.At).ToList();
        _rows = _rows.Except(due).ToList();
        Save();
        return string.Join("\n", due.Select(r => r.Text + (now - r.At > 120 ? $" (было {Span(TimeSpan.FromSeconds(now - r.At))} назад)" : "")));
    }

    public static string Span(TimeSpan time)
    {
        if (time.TotalSeconds < 59.5) return $"{Math.Max(1, (int)Math.Round(time.TotalSeconds))} с";
        int minutes = (int)Math.Round(time.TotalMinutes);
        return string.Join(" ", new[] { (minutes / 1440, "дн."), (minutes / 60 % 24, "ч"), (minutes % 60, "мин") }.Where(p => p.Item1 > 0).Select(p => $"{p.Item1} {p.Item2}"));
    }

    bool Save()
    {
        try
        {
            // Подменяем целиком: на полном диске прежние напоминания уцелеют.
            string fresh = _file + ".new";
            File.WriteAllText(fresh, new JavaScriptSerializer().Serialize(_rows), new UTF8Encoding(false));
            if (File.Exists(_file)) File.Replace(fresh, _file, null);
            else File.Move(fresh, _file);
            return true;
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException) { return false; }
    }
}
