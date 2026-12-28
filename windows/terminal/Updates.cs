using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Web.Script.Serialization;

namespace Tropo.Terminal;

sealed class Release
{
    const string Prefix = "tropo-windows-";
    const string Security = "Важно для безопасности";
    public const int Limit = 2 * 1024 * 1024;
    public Version Number { get; }
    public bool Important { get; private set; }
    public string Page => "https://github.com/tropoklad/tropoklad-os/releases/tag/" + Prefix + Number;
    public string Notes { get; }
    public string Message => $"Вышла версия Тропо {Number}." + (Important ? " " + Security + "." : "") + "\n" + Notes;

    Release(Version number, string[] lines)
    {
        Number = number;
        var notes = lines.Where(s => s != "" && s != Security).Take(2)
            .Select(s => Regex.Replace(s, @"[\p{C}\p{Z}]+", " ").Trim())
            .Select(s => s.Length > 75 ? s.Substring(0, 74) + "…" : s);
        Notes = string.Join("\n", notes.DefaultIfEmpty("Подробности на странице выпуска."));
    }

    internal static Release? Read(Stream input, Version current, HttpStatusCode status, string type, long length)
    {
        if (status != HttpStatusCode.OK || length > Limit ||
            !string.Equals(type.Split(';')[0].Trim(), "application/json", StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException();
        using var data = new MemoryStream();
        var buffer = new byte[8192];
        int count;
        while ((count = input.Read(buffer, 0, buffer.Length)) > 0)
        {
            if (data.Length + count > Limit) throw new InvalidDataException();
            data.Write(buffer, 0, count);
        }
        if (length >= 0 && data.Length != length) throw new InvalidDataException();
        string json = new UTF8Encoding(false, true).GetString(data.ToArray());
        if (!json.TrimEnd().EndsWith("]", StringComparison.Ordinal)) throw new InvalidDataException();
        var reader = new JavaScriptSerializer { MaxJsonLength = Limit, RecursionLimit = 24 };
        if (reader.DeserializeObject(json) is not object[] releases) throw new InvalidDataException();
        Release? latest = null;
        bool important = false;
        foreach (object item in releases)
        {
            if (item is not Dictionary<string, object> row || !row.TryGetValue("draft", out var draft) || draft is not false
                || !row.TryGetValue("prerelease", out var pre) || pre is not false
                || !row.TryGetValue("tag_name", out var name) || name is not string tag
                || !Regex.IsMatch(tag, @"\Atropo-windows-(?:0|[1-9][0-9]{0,9})(?:\.(?:0|[1-9][0-9]{0,9})){2}\z")
                || !Version.TryParse(tag.Substring(Prefix.Length), out var version) || version <= current) continue;
            row.TryGetValue("body", out var body);
            string[] lines = (body as string ?? "").Split('\r', '\n').Select(s => s.Trim()).ToArray();
            // Пока человек не обновился, помним и о пропущенном важном выпуске.
            important |= lines.Contains(Security);
            if (latest == null || version > latest.Number) latest = new Release(version, lines);
        }
        if (latest != null) latest.Important = important;
        return latest;
    }

    internal static HttpWebRequest Request(Version current)
    {
        var request = WebRequest.CreateHttp("https://api.github.com/repos/tropoklad/tropoklad-os/releases?per_page=100");
        request.UserAgent = "Tropo/" + current;
        request.AllowAutoRedirect = false;
        request.Timeout = request.ReadWriteTimeout = 8000;
        request.CachePolicy = new System.Net.Cache.RequestCachePolicy(System.Net.Cache.RequestCacheLevel.NoCacheNoStore);
        return request;
    }

    public static Release? Fetch(Version current)
    {
        var request = Request(current);
        using var deadline = new Timer(_ => request.Abort(), null, 15000, Timeout.Infinite);
        try
        {
            using var response = (HttpWebResponse)request.GetResponse();
            using var stream = response.GetResponseStream();
            return Read(stream, current, response.StatusCode, response.ContentType, response.ContentLength);
        }
        catch (WebException e) { e.Response?.Dispose(); throw; }
    }
}

sealed class Updates : IDisposable
{
    internal const string Notice = "Раз в сутки спрашиваю GitHub об обновлениях. GitHub видит только IP-адрес компьютера и версию Тропо. Отключить можно словами «не проверяй обновления».";
    readonly string file;
    readonly Version current;
    readonly Action<string> say;
    readonly Action<Release> show;
    readonly Func<Version, Release?> fetch;
    Timer? timer;
    volatile bool closed;
    int busy;
    internal Func<Func<Release?>, Release?>? TerminalWait;
    readonly System.Collections.Concurrent.ConcurrentQueue<string> pending = new();

    // Текст показываем между командами. Окно обновления открываем сразу.
    internal void Drain()
    {
        while (!closed && pending.TryDequeue(out var text)) say(text);
    }

    void Announce(string text, bool asked)
    {
        if (!asked && TerminalWait != null) pending.Enqueue(text);
        else say(text);
    }

    public Updates(string home, Version current, Action<string> say, Action<Release> show, Func<Version, Release?> fetch)
    {
        file = Path.Combine(home, "updates.json");
        this.current = current;
        this.say = say;
        this.show = show;
        this.fetch = fetch;
    }

    sealed class State
    {
        public bool Disabled { get; set; }
        public long Attempt { get; set; }
        public string Shown { get; set; } = "";
        public long Reminded { get; set; }
    }

    // Оба окна меняют одну запись. Пока ждём сеть, файл свободен.
    bool Change(Func<State, bool> change)
    {
        bool first, save;
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(file))!);
            using var held = Kit.Alone(file + ".lock", 1);
            string? text = SettingsFile.Read(file);
            first = text == null;
            var state = text == null ? new State() : new JavaScriptSerializer().Deserialize<State>(text);
            save = change(state);
            if (save || first) SettingsFile.Save(file, state);
        }
        catch (Exception) { return false; }
        if (first && !closed) Announce(Notice, false);
        return save;
    }

    public void Start()
    {
        Change(_ => false);
        Drain();
        timer = new Timer(_ => Check(DateTime.UtcNow), null, 10000, 60000);
    }

    public void Dispose() { closed = true; timer?.Dispose(); }

    public bool Hear(string line)
    {
        string command = line.Trim().TrimEnd('?', '.', '!').TrimEnd().ToLowerInvariant();
        if (command == "есть обновления")
        {
            if (TerminalWait == null) ThreadPool.QueueUserWorkItem(_ => Check(DateTime.UtcNow, true));
            else Check(DateTime.UtcNow, true);
            return true;
        }
        if (command is not ("не проверяй обновления" or "проверяй обновления")) return false;
        bool off = command.StartsWith("не ", StringComparison.Ordinal);
        if (Change(s => { s.Disabled = off; return true; }))
            say(off ? "Больше не проверяю обновления." : "Буду проверять обновления раз в сутки.");
        else say("Не смог сохранить настройку. Попробуй ещё раз.");
        return true;
    }

    static bool Recent(long last, long now) => last > 0 && last <= now && now - last < TimeSpan.TicksPerDay;

    internal void Check(DateTime utc, bool asked = false)
    {
        if (closed) return;
        if (Interlocked.Exchange(ref busy, 1) != 0)
        {
            if (asked) say("Уже проверяю обновления.");
            return;
        }
        try
        {
            long now = utc.Ticks;
            bool disabled = false;
            if (!Change(s =>
            {
                disabled = s.Disabled;
                if (disabled || !asked && Recent(s.Attempt, now)) return false;
                s.Attempt = now;
                return true;
            }))
            {
                if (asked && !closed) say(disabled ? "Проверка выключена. Чтобы включить, напиши «проверяй обновления»." : "Не смог начать проверку обновлений.");
                return;
            }
            var wait = TerminalWait;
            var release = asked && wait != null
                ? wait(() => NetworkWait.Run(() => fetch(current), 15000))
                : fetch(current);
            if (closed) return;
            Report(release, now, asked);
        }
        catch (Exception e) { if (asked && !closed) say(e is StopException ? e.Message : "Не смог проверить обновления."); }
        finally { Interlocked.Exchange(ref busy, 0); }
    }

    void Report(Release? release, long now, bool asked)
    {
        string? message = null;
        bool display = Change(s =>
        {
            if (closed || s.Disabled || s.Attempt != now) return false;
            if (release == null) { message = "Новой версии Тропо пока нет."; return false; }
            if (Version.TryParse(s.Shown, out var shown) && shown >= release.Number
                && (shown > release.Number || !release.Important || Recent(s.Reminded, now)))
            {
                message = release.Message + "\n" + release.Page;
                return false;
            }
            s.Shown = release.Number.ToString();
            s.Reminded = now;
            return true;
        });
        if (closed) return;
        if (display)
        {
            string text = release!.Message + "\n" + release.Page;
            Announce(text, asked);
            show(release);
        }
        else if (asked)
            say(message ?? "Не смог показать результат проверки. Попробуй ещё раз.");
    }
}
