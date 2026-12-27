using System;

namespace Tropo.Share;

/// <summary>Узел: то, что на самом деле отдаёт мощность. Окно и трей знают о нём только это.</summary>
public interface INode
{
    /// <summary>Что узел честно говорит о себе. Эта строка всегда видна в окне.</summary>
    string Note { get; }

    /// <summary>Начать отдавать долю, от 10 до 100 процентов. Не вышло начать: бросить исключение.</summary>
    void Start(int share);

    /// <summary>Сменить долю на ходу.</summary>
    void SetShare(int share);

    /// <summary>Перестать отдавать сразу. Если узел уже остановился сам, ничего не делать и причину в Note не стирать.</summary>
    void Stop();

    /// <summary>
    /// Узел остановился сам, без просьбы: например, программу включили на другом компьютере с тем же ключом.
    /// Причина уже в Note. Приходит из любого потока.
    /// </summary>
    event Action? Stopped;
}
