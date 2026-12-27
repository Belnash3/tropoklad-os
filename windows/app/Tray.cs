using System;
using System.Drawing;
using System.IO;
using System.Windows.Forms;

namespace Tropo.Share;

/// <summary>Значок у часов и его меню.</summary>
sealed class Tray : IDisposable
{
    readonly Sharing _sharing;
    readonly NotifyIcon _icon = new();
    readonly MenuItem _toggle;

    public Tray(Sharing sharing, Stream icon, Action open, Action quit)
    {
        _sharing = sharing;
        _toggle = new MenuItem("", async (_, _) =>
        {
            bool starting = !sharing.On;
            await sharing.ToggleAsync();
            if (starting && !sharing.On) open();
        });
        _icon.ContextMenu = new ContextMenu(new[]
        {
            new MenuItem("Открыть", (_, _) => open()) { DefaultItem = true },
            _toggle,
            new MenuItem("-"),
            new MenuItem("Выйти", (_, _) => quit()),
        });
        _icon.Icon = new Icon(icon, SystemInformation.SmallIconSize);
        _icon.MouseClick += (_, e) => { if (e.Button == MouseButtons.Left) open(); };
        _icon.BalloonTipClicked += (_, _) => open();
        sharing.Changed += Update;
        Update();
        _icon.Visible = true;
    }

    /// <summary>Объяснить, куда делось окно.</summary>
    public void SayHidden() => _icon.ShowBalloonTip(10000, "Программа осталась у часов",
        "Открыть её или выйти совсем можно через значок с тропой.", ToolTipIcon.None);

    void Update()
    {
        _toggle.Enabled = _sharing.Ready && !_sharing.Starting;
        _toggle.Text = _sharing.On ? "Выключить" : "Включить";
        _icon.Text = "Поделиться мощностью: " + (_sharing.On ? "включено" : "выключено");
    }

    public void Dispose()
    {
        _icon.Visible = false;
        _icon.Dispose();
    }
}
