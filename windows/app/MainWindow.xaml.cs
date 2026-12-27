using System;
using System.ComponentModel;
using System.Windows;
using System.Windows.Automation.Peers;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Media;
using Screen = System.Windows.Forms.Screen;

namespace Tropo.Share;

/// <summary>Окно. Само ничего не решает: передаёт нажатия и показывает состояние <see cref="Sharing"/>.</summary>
public partial class MainWindow : Window
{
    readonly Sharing _sharing;

    public MainWindow(Sharing sharing)
    {
        InitializeComponent();
        _sharing = sharing;
        sharing.Changed += Render;
        Render();
    }

    /// <summary>Окно закрыли, программа осталась у часов.</summary>
    public event Action? Hidden;

    /// <summary>Программа завершается: окно закрывать по-настоящему, а не прятать.</summary>
    public bool Quitting { get; set; }

    /// <summary>Показать окно, где бы оно ни было: спрятано, свёрнуто или под другими.</summary>
    public void Open()
    {
        AutostartBox.IsChecked = Autostart.On;
        Show();
        if (WindowState == WindowState.Minimized) WindowState = WindowState.Normal;
        Activate();
    }

    protected override void OnSourceInitialized(EventArgs e)
    {
        base.OnSourceInitialized(e);
        FitScreen(VisualTreeHelper.GetDpi(this));
    }

    protected override void OnDpiChanged(DpiScale oldDpi, DpiScale newDpi)
    {
        base.OnDpiChanged(oldDpi, newDpi);
        FitScreen(newDpi);
    }

    void FitScreen(DpiScale dpi)
    {
        var screen = Screen.FromHandle(new WindowInteropHelper(this).Handle);
        MaxHeight = screen.WorkingArea.Height / dpi.DpiScaleY;
    }

    void Render()
    {
        Power.IsChecked = _sharing.On;
        ShareSlider.Value = _sharing.Share;
        ShareText.Text = $"{_sharing.Share} %";
        Note.Text = _sharing.Note;
        string state = _sharing.On ? "Включено" : "Выключено";
        if (State.Text == state) return;
        State.Text = state;
        UIElementAutomationPeer.FromElement(State)?.RaiseAutomationEvent(AutomationEvents.LiveRegionChanged);
    }

    protected override void OnClosing(CancelEventArgs e)
    {
        if (Quitting) return;
        e.Cancel = true;
        Hide();
        Hidden?.Invoke();
    }

    // Средства доступности меняют состояние переключателя без события Click.
    void Power_Changed(object sender, RoutedEventArgs e)
    {
        if (Power.IsChecked == true) _sharing.TurnOn(); else _sharing.TurnOff();
    }

    // Ползунок шлёт событие ещё при загрузке окна, когда выключателя нет.
    void Share_Changed(object sender, RoutedPropertyChangedEventArgs<double> e) => _sharing?.SetShare((int)e.NewValue);

    void Autostart_Changed(object sender, RoutedEventArgs e)
    {
        bool on = AutostartBox.IsChecked == true;
        if (on == Autostart.On) return;
        Autostart.Set(on);
        AutostartBox.IsChecked = Autostart.On;
    }

    void Header_Down(object sender, MouseButtonEventArgs e) => DragMove();
    void Minimize_Click(object sender, RoutedEventArgs e) => WindowState = WindowState.Minimized;
    void Close_Click(object sender, RoutedEventArgs e) => Close();
}
