using System;
using System.Diagnostics.Eventing.Reader;
using System.IO;
using System.Linq;
using System.Management;
using System.Runtime.InteropServices;
using System.ServiceProcess;
using System.Windows.Forms;

namespace Tropo.Terminal;

sealed class WindowsChecks : IChecks
{
    static bool Running(string name)
    {
        using var service = new ServiceController(name);
        return service.Status == ServiceControllerStatus.Running;
    }

    static int Count(string query)
    {
        using var search = new ManagementObjectSearcher(query);
        using var rows = search.Get();
        return rows.Count;
    }

    public bool? Printing() => Running("Spooler");
    public int? Printers() => Count("SELECT Name FROM Win32_Printer");
    public int? UsbDisks() => Count("SELECT DeviceID FROM Win32_DiskDrive WHERE InterfaceType='USB'");
    public int? Removable() => DriveInfo.GetDrives().Count(d => d.DriveType == DriveType.Removable && d.IsReady);

    [DllImport("user32.dll")]
    static extern uint GetDpiForSystem();
    public int? Width() => System.Windows.Forms.Screen.PrimaryScreen?.Bounds.Width;
    public int? Scale() => GetDpiForSystem() is > 0 and var dpi ? (int)Math.Round(dpi * 100.0 / 96) : null;
    public int? Bluetooth() => Count("SELECT DeviceID FROM Win32_PnPEntity WHERE PNPClass='Bluetooth' AND Present=True");
    public int? Outputs() => Audio.Count(1);

    public bool? Unexpected()
    {
        const string query = "*[System[Provider[@Name='EventLog'] and EventID=6008 and TimeCreated[timediff(@SystemTime) <= 604800000]]]";
        using var log = new EventLogReader(new EventLogQuery("System", PathType.LogName, query) { ReverseDirection = true });
        using var entry = log.ReadEvent();
        return entry != null;
    }

    public bool? OnBattery() => SystemInformation.PowerStatus.PowerLineStatus switch
    {
        PowerLineStatus.Offline => true,
        PowerLineStatus.Online => false,
        _ => null
    };
}
