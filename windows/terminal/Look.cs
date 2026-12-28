using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using Microsoft.Win32;

namespace Tropo.Terminal;

/// <summary>Строка проверки: что увидели и всё ли с этим хорошо.</summary>
public sealed class Line
{
    public Line(string text, bool well)
    {
        Text = text;
        Well = well;
    }

    public string Text { get; }
    public bool Well { get; }
}

/// <summary>«Проверь компьютер»: диск, память и автозапуск. Только смотрит.</summary>
static class Look
{
    public static IEnumerable<Line> Computer()
    {
        foreach (DriveInfo disk in DriveInfo.GetDrives().Where(d => d.DriveType == DriveType.Fixed && d.IsReady))
        {
            bool tight = disk.AvailableFreeSpace < Math.Min(15L << 30, disk.TotalSize / 10);
            yield return new($"Диск {disk.Name.TrimEnd('\\')} свободно {Text.Size(disk.AvailableFreeSpace)} из {Text.Size(disk.TotalSize)}"
                + (tight ? ". Это мало. Напиши «мало места»" : ""), !tight);
        }
        var memory = new MemoryStatus { Length = (uint)Marshal.SizeOf(typeof(MemoryStatus)) };
        if (GlobalMemoryStatusEx(ref memory))
        {
            bool full = memory.Load >= 85;
            yield return new($"Память: занято {memory.Load} % из {Text.Size((long)memory.Total)}. Больше всех берёт {Hungriest()}"
                + (full ? ". Закрой лишние программы" : ""), !full);
        }
        List<string> start = Startup();
        yield return new(start.Count == 0 ? "Вместе с Windows лишнего не запускается"
            : $"Вместе с Windows запускается {Text.Count(start.Count, "программа", "программы", "программ")}: {string.Join(", ", start.Take(12))}"
                + (start.Count > 12 ? " и другие" : "") + ". Выключить лишнее: Диспетчер задач, раздел «Автозагрузка»", start.Count <= 12);
    }

    static string Hungriest()
    {
        Process[] processes = Process.GetProcesses();
        try
        {
            var top = processes.Where(p => p.ProcessName != "Memory Compression")
                .GroupBy(p => p.ProcessName).Select(g => (Name: g.Key, Bytes: g.Sum(p => p.WorkingSet64))).OrderByDescending(p => p.Bytes).First();
            string name = top.Name is "svchost" ? "сама Windows (службы)" : top.Name;
            return $"{name}, {Text.Size(top.Bytes)}";
        }
        finally { foreach (Process process in processes) process.Dispose(); }
    }

    static List<string> Startup()
    {
        const string run = @"Software\Microsoft\Windows\CurrentVersion\Run", approved = @"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\";
        var names = new List<string>();
        void Registry(RegistryHive hive, RegistryView view, string list)
        {
            using RegistryKey root = RegistryKey.OpenBaseKey(hive, view);
            using RegistryKey? key = root.OpenSubKey(run);
            foreach (string name in key?.GetValueNames() ?? Array.Empty<string>())
                if (name != "" && On(hive, list, name)) names.Add(name);
        }
        void Folder(Environment.SpecialFolder place, RegistryHive hive)
        {
            string path = Environment.GetFolderPath(place);
            if (path == "") return;
            var folder = new DirectoryInfo(path);
            if (!folder.Exists) return;
            foreach (FileInfo file in folder.GetFiles().Where(f => !f.Name.Equals("desktop.ini", StringComparison.OrdinalIgnoreCase)))
                if (On(hive, "StartupFolder", file.Name)) names.Add(Path.GetFileNameWithoutExtension(file.Name));
        }
        // Выключенное в Диспетчере задач остаётся в списке, но с пометкой: нечётный первый байт.
        bool On(RegistryHive hive, string list, string name)
        {
            using RegistryKey root = RegistryKey.OpenBaseKey(hive, RegistryView.Registry64);
            using RegistryKey? key = root.OpenSubKey(approved + list);
            return key?.GetValue(name) is not byte[] { Length: > 0 } mark || mark[0] % 2 == 0;
        }
        Registry(RegistryHive.CurrentUser, RegistryView.Default, "Run");
        Registry(RegistryHive.LocalMachine, RegistryView.Registry64, "Run");
        if (Environment.Is64BitOperatingSystem) Registry(RegistryHive.LocalMachine, RegistryView.Registry32, "Run32");
        Folder(Environment.SpecialFolder.Startup, RegistryHive.CurrentUser);
        Folder(Environment.SpecialFolder.CommonStartup, RegistryHive.LocalMachine);
        return names.Distinct(StringComparer.OrdinalIgnoreCase).ToList();
    }

    [StructLayout(LayoutKind.Sequential)]
    struct MemoryStatus
    {
        public uint Length, Load;
        public ulong Total, Free, TotalPage, FreePage, TotalVirtual, FreeVirtual, FreeExtended;
    }

    [DllImport("kernel32.dll", SetLastError = true)]
    static extern bool GlobalMemoryStatusEx(ref MemoryStatus status);
}
