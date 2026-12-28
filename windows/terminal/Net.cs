using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Management;
using System.Net;
using System.Net.NetworkInformation;
using System.Net.Sockets;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.Win32;

namespace Tropo.Terminal;

/// <summary>Одна настоящая сетевая карта. Виртуальные сюда не попадают.</summary>
public sealed class Card
{
    public string Id = "", Name = "";
    public bool Wifi, Enabled = true, Linked, Address, Gateway, Dhcp = true;
    /// <summary>DNS, вписанный руками, и тот, что дал роутер. Пусто: такого нет.</summary>
    public string ManualDns = "", AutoDns = "";
}

public enum Answer { None, Ok, Login, ProxyLogin }

/// <summary>Что видно про интернет. Заполняет <see cref="NetLook"/>, решает <see cref="NetDoctor"/>.</summary>
public sealed class NetFacts
{
    public List<Card> Cards = new();
    /// <summary>Ответ проверочной страницы Windows: как ходят программы и в обход прокси.</summary>
    public Answer Web = Answer.None, Direct = Answer.None;
    /// <summary>Proxy: включён прокси, вписанный руками. Through: страница открывалась через какой-то прокси.</summary>
    public bool Dns, Proxy, Through;
    public string Vpn = "", AddressService = "";
}

/// <summary>По фактам называет одну причину и один шаг.</summary>
public sealed class NetDoctor
{
    readonly Change _services, _card, _lease, _dns, _proxy;

    public NetDoctor(Change services, Change card, Change lease, Change dns, Change proxy)
    {
        _services = services;
        _card = card;
        _lease = lease;
        _dns = dns;
        _proxy = proxy;
    }

    public Finding Look(NetFacts f)
    {
        Card? live = f.Cards.FirstOrDefault(c => c.Linked && c.Gateway) ?? f.Cards.FirstOrDefault(c => c.Linked);
        // За прокси имена находит он сам, местный DNS может и молчать.
        if (f.Web == Answer.Ok && (f.Dns || f.Through || live == null || live.ManualDns == ""))
            return new("Интернет работает: проверочная страница Windows открылась."
                + (f.Dns || f.Through ? "" : " Но имена сайтов находятся с перебоями: DNS роутера или провайдера отвечает не всегда.")
                + " Если не открывается один сайт, дело в нём самом.", well: true);
        if (f.Web == Answer.ProxyLogin) return new(NetworkWait.ProxyLogin);
        if (live == null && f.Web != Answer.Ok) return NoLink(f);
        if (f.Web == Answer.Login || f.Direct == Answer.Login)
            return new("Сеть просит войти: так бывает в кафе, гостинице или когда кончились деньги у провайдера.", window: Window.Login);
        if (f.Proxy && f.Direct == Answer.Ok)
            return new("Нашёл: в Windows включён прокси, и он не отвечает. Без него интернет есть.",
                new(_proxy, "user", Proxy.Off, "Выключить прокси? Адрес прокси останется в настройках."));
        if (!live!.Address) return NoAddress(f, live);
        if (!f.Dns && live.ManualDns != "")
        {
            string said = $"Нашёл: на карте «{live.Name}» вручную вписан DNS {live.ManualDns.Replace(",", ", ")}, и он не отвечает. DNS переводит имена сайтов в адреса, без него сайты не открываются.";
            return live.AutoDns != ""
                ? new(said, new(_dns, live.Id, Dns.Auto, $"Брать DNS у роутера ({live.AutoDns.Replace(",", ", ")})?"))
                : new(said + " Роутер своего DNS не даёт, поэтому впиши другой сам.", window: Window.Network);
        }
        string vpn = f.Vpn == "" ? "" : $" Включён VPN «{f.Vpn}»: выключи его и проверь ещё раз.";
        if (!live.Gateway) return new($"Карта «{live.Name}» подключена, но роутер ей не ответил.{vpn} Перезагрузи роутер: выключи из розетки на минуту.");
        return new($"С компьютером всё в порядке: карта «{live.Name}» подключена и адрес есть. Интернета нет дальше, за роутером.{vpn} Перезагрузи роутер. Не помогло: звони провайдеру.");
    }

    Finding NoLink(NetFacts f)
    {
        Card? off = f.Cards.FirstOrDefault(c => !c.Enabled);
        if (off != null)
            return new($"Нашёл: сетевая карта «{off.Name}» выключена.", new(_card, off.Id, CardSwitch.On, $"Включить карту «{off.Name}»?"));
        if (f.Cards.Count == 0)
            return new("Windows не видит ни одной сетевой карты. Посмотри в Диспетчере устройств, нет ли там восклицательных знаков.", window: Window.Devices);
        if (f.Cards.Any(c => c.Wifi)) return new("Компьютер не подключён ни к Wi-Fi, ни к кабелю. Выбери свою сеть Wi-Fi и введи пароль.", window: Window.Wifi);
        return new("Сетевой кабель не подключён или роутер выключен. Проверь провод с обеих сторон, потом напиши «нет интернета» ещё раз.");
    }

    Finding NoAddress(NetFacts f, Card card)
    {
        if (!card.Dhcp) return new($"На карте «{card.Name}» адрес вписан вручную, и он не работает. Поставь в её настройках получение адреса автоматически.", window: Window.Network);
        string good = Services.Good(Services.Address);
        if (f.AddressService.Contains(":off"))
            return new("Нашёл: " + _services.Say(Services.Address, f.AddressService) + ".", new(_services, Services.Address, good, "Включить её?"));
        return new($"Карта «{card.Name}» подключена, но роутер не дал ей адрес.", new(_lease, card.Id, Lease.Fresh, "Попросить у роутера адрес заново?"));
    }
}

/// <summary>Включена ли сетевая карта.</summary>
public sealed class CardSwitch : Change
{
    public const string On = "on", Off = "off";

    public override string Name => "net.card";
    public override bool Admin => true;
    public override int Settle => 15;
    public override bool Fits(string target, string state) => NetLook.IsCard(target) && state is On or Off;

    public override string Read(string target) =>
        NetLook.Adapter(target, a => Convert.ToInt32(a["ConfigManagerErrorCode"]) == 22 ? Off : On);

    public override void Set(string target, string state, Action<int, string> started)
    {
        uint code = NetLook.Adapter(target, a => Convert.ToUInt32(a.InvokeMethod(state == On ? "Enable" : "Disable", null)));
        if (code != 0) throw new TropoException($"Windows не дала переключить карту, код {code}.");
    }

    public override string UndoNote(string state) => state == Off ? "Интернет через эту карту пропадёт." : "";
    public override string Say(string target, string state) => state == On ? "сетевая карта включена" : "сетевая карта выключена";
}

/// <summary>Просит у роутера новый адрес. Настроек не меняет, поэтому и возвращать нечего.</summary>
public sealed class Lease : Change
{
    public const string Fresh = "fresh";

    public override string Name => "net.lease";
    public override bool Admin => true;
    public override string NoUndo => "Настройки при этом не меняются, отменять будет нечего.";
    public override bool Fits(string target, string state) => NetLook.IsCard(target) && state == Fresh;
    public override string Read(string target) => "";

    public override void Set(string target, string state, Action<int, string> started)
    {
        uint code = NetLook.Settings(target, s => Convert.ToUInt32(s.InvokeMethod("RenewDHCPLease", null)));
        if (code > 1) throw new TropoException("Роутер адрес не дал. Перезагрузи роутер: выключи из розетки на минуту.");
    }

    public override string Say(string target, string state) => "адрес у роутера запрошен заново";
}

/// <summary>DNS одной карты: от роутера («auto») или список адресов через запятую.</summary>
public sealed class Dns : Change
{
    public const string Auto = "auto";
    const string Part = @"(25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)", Ip = Part + @"(\." + Part + "){3}";

    public override string Name => "net.dns";
    public override bool Admin => true;
    public override bool Fits(string target, string state) => NetLook.IsCard(target)
        && (state == Auto || Regex.IsMatch(state, $@"^{Ip}(,{Ip}){{0,7}}\z", RegexOptions.ECMAScript));

    public override string Read(string target)
    {
        string manual = NetLook.Registry(target, "NameServer");
        return manual == "" ? Auto : manual;
    }

    public override void Set(string target, string state, Action<int, string> started)
    {
        uint code = NetLook.Settings(target, s =>
        {
            using ManagementBaseObject args = s.GetMethodParameters("SetDNSServerSearchOrder");
            args["DNSServerSearchOrder"] = state == Auto ? null : state.Split(',');
            using ManagementBaseObject result = s.InvokeMethod("SetDNSServerSearchOrder", args, null);
            return Convert.ToUInt32(result["ReturnValue"]);
        });
        if (code > 1) throw new TropoException($"Windows не дала поменять DNS, код {code}.");
    }

    public override string UndoNote(string state) => state == Auto ? "" : "Если этот DNS всё ещё не отвечает, интернет пропадёт.";
    public override string Say(string target, string state) => state == Auto ? "DNS берётся у роутера" : $"DNS вписан вручную: {state.Replace(",", ", ")}";
}

/// <summary>Включён ли прокси в настройках человека. Сам адрес прокси не трогаем и в журнал не пишем.</summary>
public sealed class Proxy : Change
{
    public const string On = "on", Off = "off";
    const int Flags = 1, Manual = 2, PerConnection = 75;

    public override string Name => "net.proxy";
    public override bool Fits(string target, string state) => target == "user" && state is On or Off;

    /// <summary>Из реестра, а не у Windows: без службы адресов она отвечает ошибкой, а проверка нужна как раз тогда.</summary>
    public override string Read(string target)
    {
        using RegistryKey? key = Microsoft.Win32.Registry.CurrentUser.OpenSubKey(@"Software\Microsoft\Windows\CurrentVersion\Internet Settings");
        return key?.GetValue("ProxyEnable") is int and not 0 ? On : Off;
    }

    public override void Set(string target, string state, Action<int, string> started)
    {
        Use(state == On ? Get() | Manual : Get() & ~Manual | 1, write: true);
        // Скажем открытым программам, что настройки поменялись.
        InternetSetOption(IntPtr.Zero, 39, IntPtr.Zero, 0);
        InternetSetOption(IntPtr.Zero, 37, IntPtr.Zero, 0);
    }

    public override string UndoNote(string state) => state == On ? "Если прокси всё ещё не отвечает, интернет пропадёт." : "";
    public override string Say(string target, string state) => state == On ? "прокси включён" : "прокси выключен";

    static int Get() => Use(0, write: false);

    static int Use(int value, bool write)
    {
        int size = Marshal.SizeOf(typeof(Option));
        IntPtr option = Marshal.AllocCoTaskMem(size);
        try
        {
            Marshal.StructureToPtr(new Option { Id = Flags, Value = new Union { Number = value } }, option, false);
            var list = new OptionList { Count = 1, Options = option };
            list.Size = Marshal.SizeOf(typeof(OptionList));
            int length = list.Size;
            bool ok = write ? InternetSetOption(IntPtr.Zero, PerConnection, ref list, length)
                : InternetQueryOption(IntPtr.Zero, PerConnection, ref list, ref length);
            if (!ok) throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
            return Marshal.PtrToStructure<Option>(option).Value.Number;
        }
        finally { Marshal.FreeCoTaskMem(option); }
    }

    [StructLayout(LayoutKind.Sequential)]
    struct Option { public int Id; public Union Value; }

    /// <summary>Размер и выравнивание как у Windows и на 64, и на 32 битах.</summary>
    [StructLayout(LayoutKind.Explicit)]
    struct Union
    {
        [FieldOffset(0)] public int Number;
        [FieldOffset(0)] public IntPtr Text;
        [FieldOffset(0)] public System.Runtime.InteropServices.ComTypes.FILETIME Time;
    }

    [StructLayout(LayoutKind.Sequential)]
    struct OptionList { public int Size; public IntPtr Connection; public int Count, Error; public IntPtr Options; }

    [DllImport("wininet.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern bool InternetSetOption(IntPtr handle, int option, ref OptionList list, int size);
    [DllImport("wininet.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern bool InternetQueryOption(IntPtr handle, int option, ref OptionList list, ref int size);
    [DllImport("wininet.dll", SetLastError = true, CharSet = CharSet.Unicode)]
    static extern bool InternetSetOption(IntPtr handle, int option, IntPtr value, int size);
}

static class NetLook
{
    // Этой страницей Windows сама проверяет интернет. Своих адресов в программе нет.
    const string Host = "www.msftconnecttest.com", Page = "http://www.msftconnecttest.com/connecttest.txt", Text = "Microsoft Connect Test";

    public static bool IsCard(string id) => Regex.IsMatch(id, @"^\{[0-9A-F]{8}(-[0-9A-F]{4}){3}-[0-9A-F]{12}\}\z", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);

    public static NetFacts Read(Change services, Change proxy)
    {
        var (cards, live) = Adapters();
        var facts = new NetFacts { Cards = cards, Proxy = proxy.Read("user") == Proxy.On, AddressService = services.Read(Services.Address) };
        facts.Vpn = live
            .Where(n => n.OperationalStatus == OperationalStatus.Up && facts.Cards.All(c => !Same(c.Id, n.Id)))
            .Where(n => n.NetworkInterfaceType == NetworkInterfaceType.Ppp
                || Regex.IsMatch(n.Name + " " + n.Description, @"vpn|wireguard|wintun|\btap\b|tap-|openvpn|tailscale", RegexOptions.IgnoreCase))
            .Select(n => n.Name).FirstOrDefault() ?? "";
        IWebProxy system = WebRequest.GetSystemWebProxy();
        Task<bool> through = Task.Run(() => !system.IsBypassed(new Uri(Page)));
        Task<bool> dns = Task.Run(Resolves);
        Task<Answer> web = Task.Run(() => Open(system));
        Task<Answer> direct = facts.Proxy ? Task.Run(() => Open(null)) : web;
        // Одна проба сломалась или зависла: остальные всё равно пригодятся.
        try
        {
            Task[] tests = { dns, web, direct, through };
            var clock = System.Diagnostics.Stopwatch.StartNew();
            while (clock.Elapsed.TotalSeconds < 12 && !Task.WaitAll(tests, 100)) NetworkWait.Check();
        }
        catch (AggregateException) { }
        facts.Dns = Got(dns);
        facts.Through = Got(through);
        facts.Web = Got(web);
        facts.Direct = Got(direct);
        return facts;
    }

    static T Got<T>(Task<T> task) where T : struct => task.Status == TaskStatus.RanToCompletion ? task.Result : default;

    /// <summary>После включения карты роутер отвечает не сразу.</summary>
    public static void WaitForAddress()
    {
        var clock = System.Diagnostics.Stopwatch.StartNew();
        for (int i = 0; i <= 20; i++)
        {
            int left = 21000 - (int)clock.ElapsedMilliseconds;
            if (left <= 0) return;
            bool ready = i == 20 || NetworkWait.Run(Adapters, left).Cards.Any(c => c.Linked && c.Address && c.Gateway);
            for (int tick = 0; tick < 10; tick++)
            {
                NetworkWait.Check();
                Thread.Sleep(100);
            }
            if (ready) return;
        }
    }

    static int readingCards;

    // После тайм-аута Windows может продолжать чтение в рабочем потоке.
    // Освобождаем место только тогда, когда само чтение закончилось.
    internal static T ReadCardsOnce<T>(Func<T> read)
    {
        if (Interlocked.Exchange(ref readingCards, 1) != 0)
            throw new TropoException("Windows ещё проверяет сетевые карты. Подожди немного.");
        try { return read(); }
        finally { Interlocked.Exchange(ref readingCards, 0); }
    }

    static (List<Card> Cards, NetworkInterface[] Live) Adapters() => ReadCardsOnce(ReadCards);

    static (List<Card> Cards, NetworkInterface[] Live) ReadCards()
    {
        var cards = new List<Card>();
        NetworkInterface[] live = NetworkInterface.GetAllNetworkInterfaces();
        using var search = new ManagementObjectSearcher("SELECT GUID, NetConnectionID, NetConnectionStatus, ConfigManagerErrorCode, PNPDeviceID FROM Win32_NetworkAdapter WHERE PhysicalAdapter = TRUE");
        using ManagementObjectCollection rows = search.Get();
        foreach (ManagementBaseObject row in rows)
        using (row)
        {
            string id = row["GUID"] as string ?? "", device = row["PNPDeviceID"] as string ?? "";
            // Bluetooth и карты виртуальных машин Windows тоже зовёт настоящими.
            if (!IsCard(id) || !Regex.IsMatch(device, @"^(PCI|USB|SD|VMBUS)\\", RegexOptions.IgnoreCase)) continue;
            NetworkInterface? net = live.FirstOrDefault(n => Same(n.Id, id));
            var card = new Card
            {
                Id = id, Name = row["NetConnectionID"] as string ?? "Сеть",
                Enabled = Convert.ToInt32(row["ConfigManagerErrorCode"]) != 22,
                Linked = net?.OperationalStatus == OperationalStatus.Up,
                Wifi = net?.NetworkInterfaceType == NetworkInterfaceType.Wireless80211,
                Dhcp = Registry(id, "EnableDHCP") != "0", ManualDns = Registry(id, "NameServer"), AutoDns = Registry(id, "DhcpNameServer"),
            };
            if (net != null)
            {
                IPInterfaceProperties ip = net.GetIPProperties();
                card.Address = ip.UnicastAddresses.Any(a => a.Address.AddressFamily == AddressFamily.InterNetwork
                    ? !a.Address.ToString().StartsWith("169.254.") : !a.Address.IsIPv6LinkLocal);
                card.Gateway = ip.GatewayAddresses.Any(g => !g.Address.Equals(IPAddress.Any) && !g.Address.Equals(IPAddress.IPv6Any));
            }
            cards.Add(card);
        }
        return (cards, live);
    }

    static bool Same(string a, string b) => a.Equals(b, StringComparison.OrdinalIgnoreCase);

    /// <summary>Настройка карты из реестра. Адреса Windows хранит через запятую или пробел, отдаём через запятую.</summary>
    public static string Registry(string card, string value)
    {
        using RegistryKey? key = Microsoft.Win32.Registry.LocalMachine.OpenSubKey(@"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces\" + card);
        return string.Join(",", (key?.GetValue(value)?.ToString() ?? "").Split(new[] { ' ', ',' }, StringSplitOptions.RemoveEmptyEntries));
    }

    public static T Adapter<T>(string card, Func<ManagementObject, T> body) => One($"SELECT * FROM Win32_NetworkAdapter WHERE GUID = '{card}'", body);

    public static T Settings<T>(string card, Func<ManagementObject, T> body) => One($"SELECT * FROM Win32_NetworkAdapterConfiguration WHERE SettingID = '{card}'", body);

    static T One<T>(string query, Func<ManagementObject, T> body)
    {
        using var search = new ManagementObjectSearcher(query);
        using ManagementObjectCollection rows = search.Get();
        using ManagementObject? row = rows.Cast<ManagementObject>().FirstOrDefault();
        return row == null ? throw new TropoException("Этой сетевой карты в компьютере сейчас нет.") : body(row);
    }

    static Answer Open(IWebProxy? proxy)
    {
        var request = (HttpWebRequest)WebRequest.Create(Page);
        request.Proxy = proxy;
        request.Timeout = request.ReadWriteTimeout = 7000;
        request.AllowAutoRedirect = false;
        request.CachePolicy = new System.Net.Cache.RequestCachePolicy(System.Net.Cache.RequestCacheLevel.NoCacheNoStore);
        try
        {
            using var response = (HttpWebResponse)request.GetResponse();
            if ((int)response.StatusCode is >= 300 and < 400) return Answer.Login;
            using var reader = new StreamReader(response.GetResponseStream());
            var start = new char[Text.Length];
            int read = reader.ReadBlock(start, 0, start.Length);
            return new string(start, 0, read) == Text ? Answer.Ok : Answer.Login;
        }
        catch (WebException e)
        {
            using var response = e.Response as HttpWebResponse;
            return response?.StatusCode == HttpStatusCode.ProxyAuthenticationRequired ? Answer.ProxyLogin : Answer.None;
        }
        catch (IOException) { return Answer.None; }
    }

    /// <summary>Спрашивает DNS мимо памяти Windows, иначе мёртвый DNS не заметить.</summary>
    static bool Resolves()
    {
        int code = DnsQuery(Host, 1, 8, IntPtr.Zero, out IntPtr records, IntPtr.Zero);
        if (records != IntPtr.Zero) DnsRecordListFree(records, 1);
        return code == 0;
    }

    [DllImport("dnsapi.dll", EntryPoint = "DnsQuery_W", CharSet = CharSet.Unicode)]
    static extern int DnsQuery(string name, short type, int options, IntPtr extra, out IntPtr records, IntPtr reserved);
    [DllImport("dnsapi.dll")]
    static extern void DnsRecordListFree(IntPtr records, int type);
}
