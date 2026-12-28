using System;

namespace Tropo.Terminal;

/// <summary>
/// Одна вещь в Windows, которую Тропо умеет менять: звук, сетевая карта, программа.
/// Состояние записано короткой строкой. Сделать, проверить и отменить: это выставить строку и прочитать её обратно.
/// Меняет систему только <see cref="Engine"/>, больше никто не зовёт <see cref="Set"/>.
/// </summary>
public abstract class Change
{
    public abstract string Name { get; }

    /// <summary>Нужны права администратора: шаг выполнит отдельный запуск программы через вопрос Windows.</summary>
    public virtual bool Admin => false;

    /// <summary>Почему вернуть нельзя. Пусто: вернуть можно.</summary>
    public virtual string NoUndo => "";

    /// <summary>О чём предупредить перед отменой, которая вернёт это состояние.</summary>
    public virtual string UndoNote(string state) => "";

    /// <summary>Сколько секунд ждать, пока Windows покажет новое состояние.</summary>
    public virtual int Settle => 5;

    /// <summary>Что добавить к «Готово», когда шаг сделан.</summary>
    public string Report { get; protected set; } = "";

    /// <summary>Параметры ровно такого вида, какой ждём. Проверяются и здесь, и в запуске с правами администратора.</summary>
    public abstract bool Fits(string target, string state);

    public abstract string Read(string target);

    /// <param name="started">Кто делает шаг: номер и имя процесса попадут в журнал, чтобы дождаться его после закрытия окна.</param>
    public abstract void Set(string target, string state, Action<int, string> started);

    /// <summary>Состояние словами для человека: «звук выключен».</summary>
    public abstract string Say(string target, string state);
}

/// <summary>Что предлагаем сделать.</summary>
public sealed class Plan
{
    public Plan(Change change, string target, string to, string question)
    {
        Change = change;
        Target = target;
        To = to;
        Question = question;
    }

    public Change Change { get; }
    public string Target { get; }
    public string To { get; }
    public string Question { get; }
}

/// <summary>Что нашли при проверке: слова и, если есть чем помочь, один шаг или одно окно Windows.</summary>
public sealed class Finding
{
    public Finding(string said, Plan? plan = null, Window? window = null, bool well = false)
    {
        Said = said;
        Plan = plan;
        Window = window;
        Well = well;
    }

    public string Said { get; }
    public Plan? Plan { get; }
    public Window? Window { get; }
    public bool Well { get; }
}

/// <summary>Окно самой Windows, которое можно открыть человеку. Открыть окно не значит что-то поменять.</summary>
public sealed class Window
{
    public static readonly Window
        Sound = new("настройки звука", "ms-settings:sound"),
        SoundPanel = new("список звуковых устройств", "control.exe", "mmsys.cpl"),
        Devices = new("Диспетчер устройств", "mmc.exe", "devmgmt.msc"),
        Printers = new("«Принтеры и сканеры»", "ms-settings:printers"),
        Startup = new("«Автозагрузка»", "ms-settings:startupapps"),
        Storage = new("«Память»", "ms-settings:storagesense"),
        Usb = new("«USB»", "ms-settings:usb"),
        Display = new("«Дисплей»", "ms-settings:display"),
        Bluetooth = new("«Bluetooth и устройства»", "ms-settings:bluetooth"),
        Proxy = new("настройки прокси", "ms-settings:network-proxy"),
        Power = new("настройки питания и сна", "ms-settings:powersleep"),
        Wifi = new("настройки Wi-Fi", "ms-settings:network-wifi"),
        Network = new("настройки сети", "ms-settings:network-status"),
        Login = new("страницу входа в сеть", "http://www.msftconnecttest.com/redirect"),
        Store = new("«Установщик приложения» в Microsoft Store", "ms-windows-store://pdp/?ProductId=9NBLGGH4NNS1");

    Window(string name, string file, string args = "")
    {
        Name = name;
        File = file;
        Args = args;
    }

    public string Name { get; }
    public string File { get; }
    public string Args { get; }
}

/// <summary>Шаг не вышел, и мы знаем, как объяснить это человеку.</summary>
public class TropoException : Exception
{
    public TropoException(string message) : base(message) { }
}

/// <summary>Человек ответил «Нет» на вопрос Windows о правах администратора.</summary>
public sealed class NoRightsException : TropoException
{
    public NoRightsException() : base("Windows не получила разрешения администратора.") { }
}
