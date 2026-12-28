using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Threading.Tasks;

namespace Tropo.Terminal;

public interface IChecks
{
    bool? Printing();
    int? Printers();
    int? UsbDisks();
    int? Removable();
    int? Width();
    int? Scale();
    int? Bluetooth();
    int? Outputs();
    bool? Unexpected();
    bool? OnBattery();
}

/// <summary>
/// Беды, которые Тропо сам не чинит: что видно в Windows и какая страница «Параметров» нужна. Звук, сеть и место разбирают SoundDoctor, NetDoctor и Space.
/// Только читает. Поздний ответ не может задать вопрос или выполнить шаг.
/// </summary>
public sealed class Diagnosis
{
    static readonly Dictionary<Intent, (Window Page, string Tip)> Help = new()
    {
        [Intent.Printer] = (Window.Printers, "Выбери принтер и проверь очередь и бумагу."),
        [Intent.Flash] = (Window.Usb, "Попробуй другой USB-разъём, не форматируй флешку."),
        [Intent.Small] = (Window.Display, "Выбери нужный экран и увеличь масштаб."),
        [Intent.Headphones] = (Window.Bluetooth, "Если наушники с проводом, проверь, до конца ли вставлен штекер. Если без провода, включи на них режим подключения и выбери их в настройках Bluetooth."),
        [Intent.Shutdown] = (Window.Power, "Проверь питание и время перехода в сон, при повторных отключениях обратись в сервис.")
    };

    public static bool Handles(Intent intent) => Help.ContainsKey(intent);

    readonly IChecks _pc;
    readonly int _milliseconds;
    readonly ConcurrentDictionary<string, byte> _running = new();

    public Diagnosis(IChecks pc, int milliseconds = 1500)
    {
        _pc = pc;
        _milliseconds = milliseconds;
    }

    public Finding Look(Intent problem, Action<string> say)
    {
        var (page, tip) = Help[problem];
        Finding Manual(string result) => new($"{result}. Сам исправить не могу. {tip}", window: page);
        int step = 0;
        T Read<T>(string label, Func<T?> read) where T : struct
        {
            say($"{++step}. {label}");
            // Не плодим потоки, если тот же запрос Windows всё ещё висит.
            if (!_running.TryAdd(label, 0)) throw new TimeoutException();
            var task = Task.Run<T?>(() =>
            {
                try { return read(); }
                catch (Exception) { return null; }
                finally { _running.TryRemove(label, out _); }
            });
            if (!task.Wait(_milliseconds)) throw new TimeoutException();
            return task.Result ?? throw new TropoException("Нет данных");
        }

        try
        {
            switch (problem)
            {
                case Intent.Printer:
                    if (!Read("Работает ли служба печати", _pc.Printing)) return Manual("Служба печати не работает");
                    int printers = Read("Сколько принтеров установлено", _pc.Printers);
                    return Manual(printers == 0 ? "Windows не показывает принтеров" : $"Установлено принтеров — {printers}, причину сбоя не вижу");
                case Intent.Flash:
                    int usb = Read("Сколько USB-дисков видит Windows", _pc.UsbDisks);
                    int ready = Read("Сколько съёмных дисков доступно", _pc.Removable);
                    return Manual($"USB-дисков — {usb}, доступных съёмных дисков — {ready}, конкретную флешку я не различаю");
                case Intent.Small:
                    int width = Read("Ширина основного экрана", _pc.Width);
                    int scale = Read("Системный масштаб", _pc.Scale);
                    return Manual($"Ширина основного экрана — {width} пикселей, системный масштаб — {scale} %");
                case Intent.Headphones:
                    int bluetooth = Read("Сколько устройств Bluetooth видит Windows", _pc.Bluetooth);
                    int outputs = Read("Сколько устройств сейчас могут воспроизводить звук", _pc.Outputs);
                    return Manual($"Устройств Bluetooth: {bluetooth}. Устройств, на которых можно слушать звук: {outputs}. Не смог определить, есть ли среди них твои наушники");
                case Intent.Shutdown:
                    if (Read("Были ли внезапные отключения за неделю", _pc.Unexpected))
                        return Manual("В журнале есть неожиданное завершение работы, причина неизвестна");
                    return Manual(Read("Работает ли компьютер от батареи", _pc.OnBattery)
                        ? "Сейчас питание от батареи, причину отключения не вижу" : "Сейчас есть внешнее питание, причину отключения не вижу");
                default: throw new ArgumentOutOfRangeException(nameof(problem));
            }
        }
        catch (TimeoutException) { return Manual("Не дождался ответа Windows"); }
        catch (TropoException e) when (!(e is StopException)) { return Manual(e.Message); }
    }
}
