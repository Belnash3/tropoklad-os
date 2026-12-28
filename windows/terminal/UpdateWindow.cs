using System;
using System.Diagnostics;
using System.Drawing;
using System.Threading;
using System.Windows.Forms;

namespace Tropo.Terminal;

static class UpdateWindow
{
    public static Updates Start(Action<string> say, Screen? terminal = null)
    {
        var info = FileVersionInfo.GetVersionInfo(typeof(Program).Assembly.Location);
        var version = new Version(info.FileMajorPart, info.FileMinorPart, info.FileBuildPart);
        var updates = new Updates(Kit.Home, version, say, release =>
        {
            // У терминала нет цикла оконных сообщений. Диалог живёт в своём потоке.
            var thread = new Thread(() => Open(release)) { IsBackground = true };
            thread.SetApartmentState(ApartmentState.STA);
            thread.Start();
        }, Release.Fetch);
        if (terminal != null)
            updates.TerminalWait = work => terminal.Wait(work, "Проверяю обновления");
        updates.Start();
        return updates;
    }

    sealed class NoticeForm : Form
    {
        protected override bool ShowWithoutActivation => true;
    }

    static void Open(Release release)
    {
        try
        {
            using var window = new NoticeForm
            {
                Text = "Обновление Тропо", StartPosition = FormStartPosition.CenterScreen,
                FormBorderStyle = FormBorderStyle.FixedDialog, MaximizeBox = false,
                AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink, Padding = new Padding(14)
            };
            var panel = new FlowLayoutPanel { AutoSize = true, FlowDirection = FlowDirection.TopDown, WrapContents = false };
            window.Controls.Add(panel);
            panel.Controls.Add(new Label { Text = release.Message, UseMnemonic = false, AutoSize = true, MaximumSize = new Size(490, 0) });
            var page = new Button { Text = "Открыть страницу выпуска на GitHub", AutoSize = true };
            page.Click += (_, _) =>
            {
                try
                {
                    Process.Start(new ProcessStartInfo(release.Page) { UseShellExecute = true })?.Dispose();
                    window.Close();
                }
                catch (Exception) { page.Text = "Не удалось открыть браузер"; }
            };
            var close = new Button { Text = "Закрыть", AutoSize = true };
            close.Click += (_, _) => window.Close();
            window.CancelButton = close;
            panel.Controls.Add(close);
            panel.Controls.Add(page);
            Application.Run(window);
        }
        catch (Exception) { } // Текст со ссылкой отдельно покажем в разговоре.
    }
}
