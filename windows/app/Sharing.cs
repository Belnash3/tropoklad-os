using System;
using System.Threading.Tasks;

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
    string? _error;
    object? _starting;                         // свой у каждого включения: опоздавшее чужое состояние не поменяет
    public bool Starting => _starting != null;
    public bool Ready => _settings.Ready;
    public string Centre => _settings.Centre;
    public string Note => Starting ? "Подключаюсь…" : _error ?? _node.Note;

    public void Connect(string centre, string key)
    {
        if (Starting || On) return;
        _settings.Connect(centre, key);
        _error = "Настройки сохранены.";
        Changed?.Invoke();
    }

    public async Task ToggleAsync()
    {
        if (Starting) return;
        if (On) { TurnOff(); return; }
        _error = null;
        var mine = _starting = new object();
        Changed?.Invoke();
        try
        {
            int share = Share;
            await Task.Run(() => _node.Start(share));
            if (_starting == mine) On = true;
            else if (!On && !Starting) _node.Stop();
        }
        catch (Exception e)
        {
            if (_starting == mine) _error = e is Offline or Dead or Refused ? e.Message : "Не удалось включить раздачу. Проверьте подключение и Ollama.";
        }
        finally
        {
            if (_starting == mine) _starting = null;
            Changed?.Invoke();
        }
    }

    /// <summary>Изменилось состояние или доля: окну и трею пора перерисоваться.</summary>
    public event Action? Changed;

    public void Toggle()
    {
        if (On) TurnOff(); else TurnOn();
    }

    public void TurnOn()
    {
        if (On || Starting) return;
        _error = null;
        _node.Start(Share);
        On = true;
        Changed?.Invoke();
    }

    public void TurnOff()
    {
        if (!On && !Starting) return;
        _starting = null;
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
