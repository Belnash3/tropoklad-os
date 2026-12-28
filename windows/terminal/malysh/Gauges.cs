using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using Microsoft.Win32.SafeHandles;

namespace Tropo.Terminal.Malysh;

/// <summary>Строка на табличке: нагрузка от 0 до 100 и температура, если у железа есть градусник.</summary>
public sealed class Gauge
{
    public Gauge(string title, int? load, int? heat = null, int warm = 80, int hot = 90)
    {
        Title = title;
        Load = load;
        Heat = heat;
        Warm = warm;
        Hot = hot;
    }

    public string Title { get; }
    public int? Load { get; }
    public int? Heat { get; }
    public int Warm { get; }
    public int Hot { get; }
    public int Lit => Load is { } load ? Math.Max(load > 0 ? 1 : 0, (int)Math.Round(load / 10.0)) : 0;

    internal static bool Same(List<Gauge> a, List<Gauge> b)
    {
        if (a.Count != b.Count) return false;
        for (int i = 0; i < a.Count; i++)
        {
            Gauge x = a[i], y = b[i];
            if (x.Title != y.Title || x.Load != y.Load || x.Heat != y.Heat || x.Warm != y.Warm || x.Hot != y.Hot) return false;
        }
        return true;
    }
}

/// <summary>
/// Нагрузка и температура железа. Чего у компьютера не спросить, того на табличке нет: температуру процессора Windows
/// без отдельного драйвера не отдаёт, поэтому её не показываем.
/// </summary>
sealed class Gauges
{
    long _idle, _all;
    bool _card = true;
    IntPtr _best;
    int _disk = -2;
    readonly object _lock = new();

    public List<Gauge> Read()
    {
        lock (_lock)
        {
            var rows = new List<Gauge>();
            if (Processor() is { } cpu) rows.Add(new("Проц", cpu));
            if (Card() is { } card) rows.Add(new("Видео", card.Load, card.Heat, 75, 84));
            var memory = new Memory { Size = Marshal.SizeOf(typeof(Memory)) };
            if (GlobalMemoryStatusEx(ref memory)) rows.Add(new("Память", memory.Load));
            string root = Path.GetPathRoot(Environment.SystemDirectory);
            int? full = null;
            try
            {
                var drive = new DriveInfo(root);
                long total = drive.TotalSize;
                full = (int)Math.Round(100.0 * (total - drive.TotalFreeSpace) / total);
            }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
            int? heat = DiskHeat(root.TrimEnd('\\'));
            if (full != null || heat != null) rows.Add(new("Диск", full, heat, 65, 74));
            return rows;
        }
    }

    /// <summary>Те же цифры словами, для нейросети.</summary>
    public static IEnumerable<string> Words(IEnumerable<Gauge> rows) => rows.Select(r => r.Title switch { "Проц" => "процессор", "Видео" => "видеокарта", "Память" => "память", _ => "диск" }
        + (r.Load is { } load ? $" занят{(r.Title is "Проц" or "Диск" ? "" : "а")} на {load}%" : "") + (r.Heat is { } heat ? $", {heat}°" : ""));

    /// <summary>Доля времени, когда процессор не простаивал, с прошлого раза. Первый раз сравнить не с чем.</summary>
    int? Processor()
    {
        if (!GetSystemTimes(out long idle, out long kernel, out long user)) return null;
        long all = kernel + user, passed = all - _all, rest = idle - _idle;
        bool first = _all == 0;
        (_all, _idle) = (all, idle);
        return first || passed <= 0 ? null : (int)Math.Max(0, Math.Min(100, Math.Round(100.0 * (passed - rest) / passed)));
    }

    /// <summary>Видеокарту NVIDIA спрашиваем через библиотеку её драйвера. Карт несколько: берём ту, где больше памяти.</summary>
    (int? Load, int? Heat)? Card()
    {
        if (!_card) return null;
        try
        {
            if (_best == IntPtr.Zero)
            {
                if (nvmlInit_v2() != 0 || nvmlDeviceGetCount_v2(out int count) != 0) return Never();
                ulong most = 0;
                for (int i = 0; i < count; i++)
                    if (nvmlDeviceGetHandleByIndex_v2(i, out IntPtr card) == 0 && nvmlDeviceGetMemoryInfo(card, out CardMemory size) == 0 && size.Total > most) (_best, most) = (card, size.Total);
                if (_best == IntPtr.Zero) return Never();
            }
            int? load = nvmlDeviceGetUtilizationRates(_best, out Use use) == 0 ? use.Gpu : null, heat = nvmlDeviceGetTemperature(_best, 0, out int degrees) == 0 ? degrees : null;
            return load == null && heat == null ? Never() : (load, heat);
        }
        catch (Exception e) when (e is DllNotFoundException or EntryPointNotFoundException or BadImageFormatException) { return Never(); }

        (int?, int?)? Never()
        {
            _card = false;
            return null;
        }
    }

    /// <summary>Градусник диска с Windows. Прав администратора такой вопрос не требует.</summary>
    int? DiskHeat(string letter)
    {
        if (_disk == -2)
        {
            using SafeFileHandle volume = CreateFile(@"\\.\" + letter, 0, 3, IntPtr.Zero, 3, 0, IntPtr.Zero);
            var number = new byte[12];
            _disk = !volume.IsInvalid && DeviceIoControl(volume, 0x2D1080, null, 0, number, number.Length, out _, IntPtr.Zero) ? BitConverter.ToInt32(number, 4) : -1;
        }
        if (_disk < 0) return null;
        using SafeFileHandle disk = CreateFile(@"\\.\PhysicalDrive" + _disk, 0, 3, IntPtr.Zero, 3, 0, IntPtr.Zero);
        byte[] ask = new byte[12], answer = new byte[256];
        ask[0] = 52;   // StorageDeviceTemperatureProperty
        if (disk.IsInvalid || !DeviceIoControl(disk, 0x2D1400, ask, ask.Length, answer, answer.Length, out int read, IntPtr.Zero) || read < 28 || BitConverter.ToInt16(answer, 12) < 1)
        {
            _disk = -1;
            return null;
        }
        // Первый датчик у NVMe общий. В описании он идёт после заголовка: номер, потом градусы.
        int heat = BitConverter.ToInt16(answer, 26);
        return heat is > 0 and < 120 ? heat : null;
    }

    [StructLayout(LayoutKind.Sequential)]
    struct Memory
    {
        public int Size, Load;
        public ulong Total, Free, PageTotal, PageFree, VirtualTotal, VirtualFree, Extended;
    }

    [StructLayout(LayoutKind.Sequential)]
    struct CardMemory { public ulong Total, Free, Used; }

    [StructLayout(LayoutKind.Sequential)]
    struct Use { public int Gpu, Memory; }

    [DllImport("kernel32.dll")] static extern bool GetSystemTimes(out long idle, out long kernel, out long user);
    [DllImport("kernel32.dll")] static extern bool GlobalMemoryStatusEx(ref Memory memory);
    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] static extern SafeFileHandle CreateFile(string name, int access, int share, IntPtr security, int how, int flags, IntPtr template);
    [DllImport("kernel32.dll")] static extern bool DeviceIoControl(SafeFileHandle device, int code, byte[]? input, int inputSize, byte[] output, int outputSize, out int read, IntPtr overlapped);
    // Библиотеку берём только из папки Windows: рядом с Tropo.exe мог лежать чужой файл с тем же именем.
    [DllImport("nvml.dll"), DefaultDllImportSearchPaths(DllImportSearchPath.System32)] static extern int nvmlInit_v2();
    [DllImport("nvml.dll"), DefaultDllImportSearchPaths(DllImportSearchPath.System32)] static extern int nvmlDeviceGetCount_v2(out int count);
    [DllImport("nvml.dll"), DefaultDllImportSearchPaths(DllImportSearchPath.System32)] static extern int nvmlDeviceGetHandleByIndex_v2(int index, out IntPtr card);
    [DllImport("nvml.dll"), DefaultDllImportSearchPaths(DllImportSearchPath.System32)] static extern int nvmlDeviceGetMemoryInfo(IntPtr card, out CardMemory memory);
    [DllImport("nvml.dll"), DefaultDllImportSearchPaths(DllImportSearchPath.System32)] static extern int nvmlDeviceGetUtilizationRates(IntPtr card, out Use use);
    [DllImport("nvml.dll"), DefaultDllImportSearchPaths(DllImportSearchPath.System32)] static extern int nvmlDeviceGetTemperature(IntPtr card, int sensor, out int degrees);
}
