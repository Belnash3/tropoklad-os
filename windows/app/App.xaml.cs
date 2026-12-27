using System;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;

namespace Tropo.Share;

public partial class App : Application
{
    EventWaitHandle? _call;
    Sharing? _sharing;
    Tray? _tray;
    MainWindow? _window;

    protected override void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);
        int shot = Array.IndexOf(e.Args, "--snimok");
        if (shot >= 0)
        {
            SaveSnapshot(e.Args.ElementAtOrDefault(shot + 1));
            return;
        }

        // Программа одна на вход в Windows. Второй запуск просит первую показать окно и уходит.
        bool quiet = e.Args.Contains(Autostart.TrayKey);
        _call = new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\Tropoklad.TropoShare", out bool first);
        if (!first)
        {
            if (!quiet)
            {
                AllowSetForegroundWindow(-1);
                _call.Set();
            }
            Shutdown();
            return;
        }

        var settings = new Settings(Settings.DefaultFile);
        _sharing = new Sharing(new Node(settings), settings, action => Dispatcher.BeginInvoke(action));
        _window = new MainWindow(_sharing);
        _tray = new Tray(_sharing, GetResourceStream(new Uri("icon.ico", UriKind.Relative)).Stream, _window.Open, Quit);
        _window.Hidden += () =>
        {
            if (settings.TrayHintShown) return;
            _tray.SayHidden();
            settings.TrayHintShown = true;
            settings.Save();
        };
        ThreadPool.RegisterWaitForSingleObject(_call, (_, _) => Dispatcher.BeginInvoke(new Action(_window.Open)), null, -1, false);
        if (!quiet) _window.Open();
    }

    void Quit()
    {
        _window!.Quitting = true;
        Shutdown();
    }

    // Выход из Windows: дальше WPF завершает программу сама.
    protected override void OnSessionEnding(SessionEndingCancelEventArgs e)
    {
        if (_window != null) _window.Quitting = true;
        base.OnSessionEnding(e);
    }

    protected override void OnExit(ExitEventArgs e)
    {
        _sharing?.TurnOff();
        _tray?.Dispose();
        _call?.Dispose();
        base.OnExit(e);
    }

    /// <summary>Для проверок: показать окно, сохранить его картинку в PNG и выйти. Трей и настройки не трогает.</summary>
    void SaveSnapshot(string? file)
    {
        if (string.IsNullOrEmpty(file))
        {
            Shutdown(2);
            return;
        }
        var settings = new Settings(Settings.DefaultFile);
        var window = new MainWindow(new Sharing(new Node(settings), settings));
        window.ContentRendered += (_, _) =>
        {
            var root = (FrameworkElement)window.Content;
            DpiScale dpi = VisualTreeHelper.GetDpi(window);
            var picture = new RenderTargetBitmap((int)Math.Ceiling(root.ActualWidth * dpi.DpiScaleX),
                (int)Math.Ceiling(root.ActualHeight * dpi.DpiScaleY), dpi.PixelsPerInchX, dpi.PixelsPerInchY, PixelFormats.Pbgra32);
            picture.Render(root);
            var png = new PngBitmapEncoder { Frames = { BitmapFrame.Create(picture) } };
            using (FileStream stream = File.Create(file)) png.Save(stream);
            Shutdown();
        };
        window.Open();
    }

    [DllImport("user32.dll")]
    static extern bool AllowSetForegroundWindow(int processId);
}
