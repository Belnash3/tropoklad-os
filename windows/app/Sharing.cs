using System;

namespace Tropo.Share;

/// <summary>
/// Выключатель. Единственное место, которое запускает и останавливает узел.
/// Сразу после запуска программы всегда выключен.
/// </summary>
public sealed class Sharing
{
    readonly INode _node;
    readonly Settings _settings;

    /// <param name="ui">Как выполнить действие в потоке окна. Не задано: выполняем на месте.</param>
    public Sharing(INode node, Settings settings, Action<Action>? ui = null)
    {
        _node = node;
        _settings = settings;
        // Выключаем по-настоящему, а не только надпись: человек мог успеть включить раздачу снова.
        node.Stopped += () => { if (ui == null) TurnOff(); else ui(TurnOff); };
    }

    public bool On { get; private set; }
    public int Share => _settings.Share;
    public string Note => _node.Note;

    /// <summary>Изменилось состояние или доля: окну и трею пора перерисоваться.</summary>
    public event Action? Changed;

    public void Toggle()
    {
        if (On) TurnOff(); else TurnOn();
    }

    public void TurnOn()
    {
        if (On) return;
        _node.Start(Share);
        On = true;
        Changed?.Invoke();
    }

    public void TurnOff()
    {
        if (!On) return;
        On = false;
        _node.Stop();
        Changed?.Invoke();
    }

    public void SetShare(int share)
    {
        int before = Share;
        _settings.Share = share;
        if (Share == before) return;
        _settings.Save();
        if (On) _node.SetShare(Share);
        Changed?.Invoke();
    }
}
