using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;
using System.Threading;

namespace Tropo.Terminal.Malysh;

/// <summary>Программа из списка «Все приложения».</summary>
public sealed class App
{
    public App(string name, string id, string target = "")
    {
        Name = name;
        Id = id;
        Target = target;
    }

    public string Name { get; }
    /// <summary>Имя для Windows: по нему она открывает и обычные программы, и те, что из Магазина.</summary>
    public string Id { get; }
    /// <summary>Файл, который запускает ярлык. У программ из Магазина пусто.</summary>
    public string Target { get; }
}

/// <summary>Программы, которые Windows сама показывает в «Пуске».</summary>
public sealed class Apps
{
    // Как называют по-русски то, чьё имя в «Пуске» другое. Первое найденное и открываем.
    static readonly Dictionary<string, string[]> Known = new()
    {
        ["калькулятор"] = new[] { "WindowsCalculator" }, ["блокнот"] = new[] { "WindowsNotepad", "notepad.exe" }, ["проводник"] = new[] { "Microsoft.Windows.Explorer" },
        ["файлы"] = new[] { "Microsoft.Windows.Explorer" }, ["настройки"] = new[] { "immersivecontrolpanel" }, ["параметры"] = new[] { "immersivecontrolpanel" },
        ["паинт"] = new[] { "Microsoft.Paint", "mspaint.exe" }, ["пэйнт"] = new[] { "Microsoft.Paint", "mspaint.exe" }, ["рисовалку"] = new[] { "Microsoft.Paint", "mspaint.exe" },
        ["диспетчер задач"] = new[] { "taskmgr.exe" }, ["ворд"] = new[] { "WINWORD" }, ["эксель"] = new[] { "EXCEL" }, ["ножницы"] = new[] { "ScreenSketch" },
        ["хром"] = new[] { "Chrome" }, ["гугл хром"] = new[] { "Chrome" }, ["эдж"] = new[] { "MSEdge" }, ["фаерфокс"] = new[] { "firefox" }, ["файрфокс"] = new[] { "firefox" },
        ["телеграм"] = new[] { "Telegram" }, ["телеграмм"] = new[] { "Telegram" }, ["телегу"] = new[] { "Telegram" }, ["дискорд"] = new[] { "Discord" },
        ["стим"] = new[] { "Valve.Steam", "Steam.exe" }, ["обс"] = new[] { "obs64", "OBS" }, ["вс код"] = new[] { "VisualStudioCode" }, ["код"] = new[] { "VisualStudioCode" }, ["vscode"] = new[] { "VisualStudioCode" },
        ["спотифай"] = new[] { "Spotify" }, ["вацап"] = new[] { "WhatsApp" }, ["ватсап"] = new[] { "WhatsApp" }, ["камеру"] = new[] { "WindowsCamera" }, ["часы"] = new[] { "WindowsAlarms" },
    };

    static readonly Regex Extra = new(@"uninstall|удалить|удаление|справк|readme|website|documentation|release notes|licen[sc]e|лиценз", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);

    readonly Func<List<App>> _read;
    List<App> _list = new();
    DateTime _at;

    public Apps(Func<List<App>>? read = null) => _read = read ?? Shell;

    /// <summary>Читаем раз в минуту: программу могли только что поставить.</summary>
    List<App> List
    {
        get
        {
            if (DateTime.UtcNow - _at > TimeSpan.FromMinutes(1)) (_list, _at) = (_read().Where(a => a.Name != "" && !Extra.IsMatch(a.Name)).ToList(), DateTime.UtcNow);
            return _list;
        }
    }

    /// <summary>Для голоса берём названия без путей и только подтверждённые русские имена.</summary>
    internal (string[] Names, string[] Aliases) VoiceNames()
    {
        List<App> list = List;
        string[] names = list.Select(a => a.Name).Distinct(StringComparer.OrdinalIgnoreCase).ToArray();
        string[] aliases = Known.Where(pair => pair.Value.Any(id =>
            list.Any(a => a.Id.IndexOf(id, StringComparison.OrdinalIgnoreCase) >= 0)))
            .Select(pair => pair.Key).ToArray();
        return (names, aliases);
    }

    /// <summary>Одна: точно она. Несколько: выбирает человек.</summary>
    public List<App> Find(string wish)
    {
        string want = Regex.Replace(Words(wish), "^(?:программу|программа|приложение) ", "");
        if (want == "") return new();
        if (want is "браузер" or "интернет") return Browser() is { } browser ? new() { browser } : new();
        if (Known.TryGetValue(want, out string[] ids))
            foreach (string id in ids)
                if (List.FirstOrDefault(a => a.Id.IndexOf(id, StringComparison.OrdinalIgnoreCase) >= 0) is { } known) return new() { known };
        Func<App, bool>[] levels =
        {
            a => Words(a.Name) == want,
            a => Words(a.Name).StartsWith(want, StringComparison.Ordinal),
            a => want.Split(' ').All(w => Regex.IsMatch(Words(a.Name), @"(?<!\w)" + Regex.Escape(w.Length > 5 ? w.Substring(0, w.Length - 2) : w), RegexOptions.CultureInvariant)),
        };
        foreach (Func<App, bool> level in levels)
            if (List.Where(level).OrderBy(a => a.Name.Length).ThenBy(a => a.Name, StringComparer.Ordinal).ToList() is { Count: > 0 } hits) return hits;
        return new();
    }

    App? Browser()
    {
        using Microsoft.Win32.RegistryKey? key = Microsoft.Win32.Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice");
        string chosen = key?.GetValue("ProgId") as string ?? "";
        string id = chosen.StartsWith("Chrome", StringComparison.OrdinalIgnoreCase) ? "Chrome" : chosen.StartsWith("Firefox", StringComparison.OrdinalIgnoreCase) ? "firefox"
            : chosen.StartsWith("MSEdge", StringComparison.OrdinalIgnoreCase) ? "MSEdge" : chosen.StartsWith("Yandex", StringComparison.OrdinalIgnoreCase) ? "Yandex" : chosen.StartsWith("Opera", StringComparison.OrdinalIgnoreCase) ? "Opera" : "Browser";
        return List.FirstOrDefault(a => a.Id.IndexOf(id, StringComparison.OrdinalIgnoreCase) >= 0);
    }

    static string Words(string text) => string.Join(" ", Regex.Matches(Phrases.Plain(text), @"[\w+.#-]+").Cast<Match>().Select(m => m.Value));

    /// <summary>Список берём у самой Windows: в нём и ярлыки, и программы из Магазина, с именами на её языке.</summary>
    static List<App> Shell()
    {
        var found = new List<App>();
        var thread = new Thread(() =>
        {
            try
            {
                const BindingFlags get = BindingFlags.GetProperty, call = BindingFlags.InvokeMethod;
                object? Ask(object thing, string name, BindingFlags how, params object[] args) => thing.GetType().InvokeMember(name, how, null, thing, args);
                object shell = Activator.CreateInstance(Type.GetTypeFromProgID("Shell.Application"));
                object? folder = Ask(shell, "NameSpace", call, "shell:AppsFolder");
                object? items = folder == null ? null : Ask(folder, "Items", call);
                int count = items == null ? 0 : Convert.ToInt32(Ask(items, "Count", get));
                for (int i = 0; i < count; i++)
                    if (Ask(items!, "Item", call, i) is { } item && Ask(item, "Name", get) is string name && Ask(item, "Path", get) is string id)
                        found.Add(new App(name, id, Ask(item, "ExtendedProperty", call, "System.Link.TargetParsingPath") as string ?? ""));
            }
            catch (Exception e) when (e is COMException or TargetInvocationException or InvalidCastException or MissingMemberException or ArgumentNullException) { }
        });
        thread.IsBackground = true;
        thread.SetApartmentState(ApartmentState.STA);
        thread.Start();
        // Если Пуск завис, его поток ещё может дописывать список.
        return thread.Join(15000) ? found : new List<App>();
    }

    public static void Start(App app)
    {
        // Проводник берём из папки Windows: рядом с Tropo.exe мог лежать чужой файл с тем же именем.
        string explorer = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows), "explorer.exe");
        if (app.Id.Contains("\"")) throw new TropoException($"{app.Name} не запускается: у неё странное имя.");
        Process.Start(new ProcessStartInfo(explorer, $"\"shell:AppsFolder\\{app.Id}\"") { UseShellExecute = false })?.Dispose();
    }
}
