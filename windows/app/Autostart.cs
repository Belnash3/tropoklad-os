using System;
using System.IO;
using System.Reflection;
using System.Security;
using Microsoft.Win32;

namespace Tropo.Share;

/// <summary>Автозапуск: одна строка в разделе Run текущего пользователя. Нет строки, нет автозапуска.</summary>
static class Autostart
{
    /// <summary>С этим ключом программа стартует без окна, только со значком у часов.</summary>
    public const string TrayKey = "--tray";

    const string Run = @"Software\Microsoft\Windows\CurrentVersion\Run", Name = "TropoShare";

    static string Command => $"\"{Assembly.GetExecutingAssembly().Location}\" {TrayKey}";

    public static bool On
    {
        get
        {
            using RegistryKey? key = Registry.CurrentUser.OpenSubKey(Run);
            return Command.Equals(key?.GetValue(Name) as string, StringComparison.OrdinalIgnoreCase);
        }
    }

    /// <summary>Включает или выключает. Windows не разрешила: остаётся как было, окно перечитает <see cref="On"/>.</summary>
    public static void Set(bool on)
    {
        try
        {
            using RegistryKey key = Registry.CurrentUser.CreateSubKey(Run);
            if (on) key.SetValue(Name, Command);
            else key.DeleteValue(Name, throwOnMissingValue: false);
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or SecurityException) { }
    }
}
