using System;
using System.Globalization;
using System.Linq;
using System.Management;
using System.Runtime.InteropServices;
using System.Text.RegularExpressions;

namespace Tropo.Terminal;

/// <summary>Что видно про звук. Заполняет <see cref="SoundLook"/>, решает <see cref="SoundDoctor"/>.</summary>
public sealed class SoundFacts
{
    public string Services = "";
    /// <summary>Устройство по умолчанию. Пусто: Windows некуда выводить звук.</summary>
    public string Id = "", Name = "";
    public bool Muted;
    public int Volume;
    /// <summary>Сколько устройств есть, но они не подключены или выключены.</summary>
    public int Unplugged, Disabled;
    public bool CardOff;
}

/// <summary>По фактам называет одну причину и один шаг.</summary>
public sealed class SoundDoctor
{
    public const int Quiet = 5, Normal = 40;

    readonly Change _services, _mute, _volume;

    public SoundDoctor(Change services, Change mute, Change volume)
    {
        _services = services;
        _mute = mute;
        _volume = volume;
    }

    public Finding Look(SoundFacts f)
    {
        string good = Services.Good(Services.Sound);
        if (f.Services != good && f.Services.Contains(":off"))
            return new("Нашёл: " + _services.Say(Services.Sound, f.Services) + ". Без неё не играет ничего.",
                new(_services, Services.Sound, good, "Включить службу звука?"));
        if (f.Id == "")
        {
            if (f.CardOff) return new("Нашёл: звуковая карта выключена в Диспетчере устройств. Найди её там в разделе «Звуковые, игровые и видеоустройства» и включи правой кнопкой.", window: Window.Devices);
            if (f.Disabled > 0) return new("Нашёл: звуковое устройство есть, но выключено в настройках. В списке нажми на него правой кнопкой и выбери «Включить».", window: Window.SoundPanel);
            if (f.Unplugged > 0) return new("Нашёл: колонки или наушники не подключены. Проверь провод и разъём, потом напиши «нет звука» ещё раз.");
            return new("Windows не видит ни одного звукового устройства. Проверь, включены ли колонки, и посмотри в Диспетчере устройств, нет ли там восклицательных знаков.", window: Window.Devices);
        }
        if (f.Muted)
            return new($"Нашёл: звук выключен на устройстве «{f.Name}».", new(_mute, f.Id, Mute.On, "Включить звук?"));
        if (f.Volume < Quiet)
            return new($"Нашёл: громкость на устройстве «{f.Name}» стоит на {f.Volume} %.",
                new(_volume, f.Id, Normal.ToString(CultureInfo.InvariantCulture), $"Поставить громкость {Normal} %?"));
        return new($"В Windows звук включён: устройство «{f.Name}», громкость {f.Volume} %. Если всё равно тихо, звук может идти не в те колонки. Выбери нужные в настройках.",
            window: Window.Sound, well: true);
    }
}

/// <summary>Выключатель звука на одном устройстве.</summary>
public sealed class Mute : Change
{
    public const string On = "on", Off = "off";

    public override string Name => "sound.mute";
    public override bool Fits(string target, string state) => Audio.IsId(target) && state is On or Off;
    public override string Read(string target) => Audio.With(target, v => { Audio.Check(v.GetMute(out bool muted)); return muted ? Off : On; });

    public override void Set(string target, string state, Action<int, string> started) =>
        Audio.With(target, v => { Guid none = Guid.Empty; Audio.Check(v.SetMute(state == Off, ref none)); return true; });

    public override string Say(string target, string state) => state == On ? "звук включён" : "звук выключен";
}

/// <summary>Громкость одного устройства в процентах.</summary>
public sealed class Volume : Change
{
    public override string Name => "sound.volume";
    public override bool Fits(string target, string state) => Audio.IsId(target) && Regex.IsMatch(state, @"^(100|[1-9]?\d)\z", RegexOptions.ECMAScript);

    public override string Read(string target) => Audio.With(target, v =>
    {
        Audio.Check(v.GetMasterVolumeLevelScalar(out float level));
        return ((int)Math.Round(level * 100)).ToString(CultureInfo.InvariantCulture);
    });

    public override void Set(string target, string state, Action<int, string> started) => Audio.With(target, v =>
    {
        Guid none = Guid.Empty;
        Audio.Check(v.SetMasterVolumeLevelScalar(int.Parse(state, CultureInfo.InvariantCulture) / 100f, ref none));
        return true;
    });

    public override string Say(string target, string state) => $"громкость {state} %";
}

static class SoundLook
{
    public static SoundFacts Read(Change services)
    {
        var facts = new SoundFacts { Services = services.Read(Services.Sound) };
        if (facts.Services.Contains(":off")) return facts;
        (facts.Id, facts.Name) = Audio.Default();
        if (facts.Id != "")
        {
            (facts.Muted, facts.Volume) = Audio.With(facts.Id, v =>
            {
                Audio.Check(v.GetMute(out bool muted));
                Audio.Check(v.GetMasterVolumeLevelScalar(out float level));
                return (muted, (int)Math.Round(level * 100));
            });
            return facts;
        }
        facts.Disabled = Audio.Count(2);
        facts.Unplugged = Audio.Count(8);
        using var cards = new ManagementObjectSearcher("SELECT ConfigManagerErrorCode FROM Win32_SoundDevice");
        using ManagementObjectCollection rows = cards.Get();
        foreach (ManagementBaseObject row in rows)
        using (row)
        {
            if (Convert.ToInt32(row["ConfigManagerErrorCode"]) != 22) continue;
            facts.CardOff = true;
            break;
        }
        return facts;
    }
}

/// <summary>Core Audio: открытый способ Windows спросить и поменять громкость.</summary>
static class Audio
{
    public static bool IsId(string id) => Regex.IsMatch(id, @"^\{[0-9.]{1,40}\}\.\{[0-9A-Fa-f-]{36}\}\z");

    public static void Check(int code) => Marshal.ThrowExceptionForHR(code);

    public static (string Id, string Name) Default()
    {
        var all = (IMMDeviceEnumerator)new MMDeviceEnumerator();
        try
        {
            int result = all.GetDefaultAudioEndpoint(0, 1, out IMMDevice device);
            if (result == unchecked((int)0x80070490)) return ("", ""); // Нет устройства.
            Check(result);
            Check(device.GetId(out string id));
            return (id, Name(device));
        }
        finally { Marshal.ReleaseComObject(all); }
    }

    public static int Count(int state)
    {
        var all = (IMMDeviceEnumerator)new MMDeviceEnumerator();
        try
        {
            Check(all.EnumAudioEndpoints(0, state, out IMMDeviceCollection list));
            Check(list.GetCount(out int count));
            return count;
        }
        finally { Marshal.ReleaseComObject(all); }
    }

    public static T With<T>(string id, Func<IAudioEndpointVolume, T> body)
    {
        var all = (IMMDeviceEnumerator)new MMDeviceEnumerator();
        try
        {
            if (all.GetDevice(id, out IMMDevice device) != 0) throw new TropoException("Это звуковое устройство сейчас не подключено.");
            Guid volume = typeof(IAudioEndpointVolume).GUID;
            Check(device.Activate(ref volume, 23, IntPtr.Zero, out object face));
            return body((IAudioEndpointVolume)face);
        }
        finally { Marshal.ReleaseComObject(all); }
    }

    static string Name(IMMDevice device)
    {
        var key = new PropertyKey { Set = new Guid("a45c254e-df1c-4efd-8020-67d146a850e0"), Id = 14 };
        if (device.OpenPropertyStore(0, out IPropertyStore store) != 0 || store.GetValue(ref key, out PropVariant value) != 0) return "без имени";
        try { return value.Kind == 31 ? Marshal.PtrToStringUni(value.Text) ?? "без имени" : "без имени"; }
        finally { PropVariantClear(ref value); }
    }

    [DllImport("ole32.dll")]
    static extern int PropVariantClear(ref PropVariant value);
}

[StructLayout(LayoutKind.Sequential)]
struct PropertyKey { public Guid Set; public int Id; }

[StructLayout(LayoutKind.Sequential)]
struct PropVariant { public ushort Kind; public ushort A, B, C; public IntPtr Text; public IntPtr Rest; }

[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")]
class MMDeviceEnumerator { }

[ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceEnumerator
{
    [PreserveSig] int EnumAudioEndpoints(int flow, int state, out IMMDeviceCollection devices);
    [PreserveSig] int GetDefaultAudioEndpoint(int flow, int role, out IMMDevice device);
    [PreserveSig] int GetDevice([MarshalAs(UnmanagedType.LPWStr)] string id, out IMMDevice device);
}

[ComImport, Guid("0BD7A1BE-7A1A-44DB-8397-CC5392387B5E"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceCollection
{
    [PreserveSig] int GetCount(out int count);
}

[ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDevice
{
    [PreserveSig] int Activate(ref Guid face, int context, IntPtr options, [MarshalAs(UnmanagedType.IUnknown)] out object result);
    [PreserveSig] int OpenPropertyStore(int access, out IPropertyStore store);
    [PreserveSig] int GetId([MarshalAs(UnmanagedType.LPWStr)] out string id);
}

[ComImport, Guid("886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IPropertyStore
{
    [PreserveSig] int GetCount(out int count);
    [PreserveSig] int GetAt(int index, out PropertyKey key);
    [PreserveSig] int GetValue(ref PropertyKey key, out PropVariant value);
}

[ComImport, Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioEndpointVolume
{
    [PreserveSig] int RegisterControlChangeNotify(IntPtr client);
    [PreserveSig] int UnregisterControlChangeNotify(IntPtr client);
    [PreserveSig] int GetChannelCount(out int count);
    [PreserveSig] int SetMasterVolumeLevel(float decibels, ref Guid context);
    [PreserveSig] int SetMasterVolumeLevelScalar(float level, ref Guid context);
    [PreserveSig] int GetMasterVolumeLevel(out float decibels);
    [PreserveSig] int GetMasterVolumeLevelScalar(out float level);
    [PreserveSig] int SetChannelVolumeLevel(int channel, float decibels, ref Guid context);
    [PreserveSig] int SetChannelVolumeLevelScalar(int channel, float level, ref Guid context);
    [PreserveSig] int GetChannelVolumeLevel(int channel, out float decibels);
    [PreserveSig] int GetChannelVolumeLevelScalar(int channel, out float level);
    [PreserveSig] int SetMute([MarshalAs(UnmanagedType.Bool)] bool muted, ref Guid context);
    [PreserveSig] int GetMute([MarshalAs(UnmanagedType.Bool)] out bool muted);
}
