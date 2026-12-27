using System;

namespace Tropo.Share;

/// <summary>Заглушка на время, пока сети нет. Ничего не считает и никуда не подключается.</summary>
public sealed class StubNode : INode
{
    public string Note => "Сети ещё нет, это проба: кнопка работает, мощность пока никуда не уходит.";
    public void Start(int share) { }
    public void SetShare(int share) { }
    public void Stop() { }
    public event Action? Stopped { add { } remove { } }
}
