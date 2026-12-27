using System;
using System.Linq;
using System.Management;
using System.ServiceProcess;
using System.Text.RegularExpressions;

namespace Tropo.Terminal;

/// <summary>
/// Службы Windows, без которых нет звука или адреса в сети. Список закрытый: другую службу включить нельзя.
/// Состояние: «тип запуска:работает», через точку с запятой по порядку служб.
/// </summary>
public sealed class Services : Change
{
    public const string Sound = "sound", Address = "address";

    static string[] List(string target) => target switch
    {
        Sound => new[] { "AudioEndpointBuilder", "Audiosrv" },   // вторая без первой не запустится
        Address => new[] { "Dhcp" },
        _ => Array.Empty<string>(),
    };

    public static string Good(string target) => string.Join(";", List(target).Select(_ => "auto:on"));

    public override string Name => "services";
    public override bool Admin => true;
    public override int Settle => 10;

    public override bool Fits(string target, string state) =>
        List(target).Length > 0 && List(target).Length == state.Split(';').Length
        && Regex.IsMatch(state, @"^(auto|manual|disabled):(on|off)(;(auto|manual|disabled):(on|off))*\z");

    public override string Read(string target) => string.Join(";", List(target).Select(name =>
    {
        using var service = new ServiceController(name);
        string start = service.StartType switch
        {
            ServiceStartMode.Automatic => "auto",
            ServiceStartMode.Manual => "manual",
            _ => "disabled",
        };
        return $"{start}:{(service.Status is ServiceControllerStatus.Running or ServiceControllerStatus.StartPending ? "on" : "off")}";
    }));

    public override void Set(string target, string state, Action<int, string> started)
    {
        string[] names = List(target), want = state.Split(';');
        for (int i = 0; i < names.Length; i++) StartMode(names[i], want[i].Split(':')[0]);
        // Гасим с конца, поднимаем с начала: так зависимые службы не мешают друг другу.
        for (int i = names.Length - 1; i >= 0; i--)
            if (want[i].EndsWith(":off")) Turn(names[i], on: false);
        for (int i = 0; i < names.Length; i++)
            if (want[i].EndsWith(":on")) Turn(names[i], on: true);
    }

    static void StartMode(string name, string mode)
    {
        using var service = new ManagementObject($"Win32_Service.Name='{name}'");
        string value = mode switch { "auto" => "Automatic", "manual" => "Manual", _ => "Disabled" };
        uint code = Convert.ToUInt32(service.InvokeMethod("ChangeStartMode", new object[] { value }));
        if (code != 0) throw new TropoException($"Windows не дала поменять запуск службы {name}, код {code}.");
    }

    static void Turn(string name, bool on)
    {
        using var service = new ServiceController(name);
        if (on == service.Status is ServiceControllerStatus.Running) return;
        if (on) service.Start();
        else service.Stop();
        service.WaitForStatus(on ? ServiceControllerStatus.Running : ServiceControllerStatus.Stopped, TimeSpan.FromSeconds(20));
    }

    // Одинаковая строка бывает только у службы адресов: у звука служб две.
    public override string UndoNote(string state) => state.Contains(";") || state == Good(Address) ? "" : "Интернет пропадёт, если не сразу, то после перезагрузки.";

    public override string Say(string target, string state)
    {
        string what = target == Sound ? "служба звука Windows" : "служба, которая получает адрес в сети,";
        if (state == Good(target)) return $"{what} работает";
        if (state.Contains("disabled")) return state.Contains("disabled:on") ? $"{what} выключена, но до перезагрузки ещё работает" : $"{what} выключена";
        return state.Contains(":off") ? $"{what} остановлена" : $"{what} работает, но сама с Windows не запускается";
    }
}
