using System;
using System.Collections.Generic;
using System.IO;
using Tropo.Share;

// Проверки логики без окна. Запуск: Tests.exe. Код выхода: сколько проверок не прошло.
string folder = Path.Combine(Path.GetTempPath(), "tropo-share-" + Guid.NewGuid().ToString("N"));
string file = Path.Combine(folder, "Tropoklad", "share.ini");
int failed = 0;

void Check(string what, Action body)
{
    if (Directory.Exists(folder)) Directory.Delete(folder, true);
    try { body(); Console.WriteLine("ok    " + what); }
    catch (Exception e) { failed++; Console.WriteLine($"ОШИБКА {what}: {e.Message}"); }
}

void Same<T>(T want, T got)
{
    if (!Equals(want, got)) throw new Exception($"ждали {want}, вышло {got}");
}

void Write(string text)
{
    Directory.CreateDirectory(Path.GetDirectoryName(file)!);
    File.WriteAllText(file, text);
}

(Sharing, FakeNode) New()
{
    var node = new FakeNode();
    return (new Sharing(node, new Settings(file)), node);
}

Console.OutputEncoding = System.Text.Encoding.UTF8;

Check("без файла доля 10, подсказку ещё не показывали", () =>
{
    var s = new Settings(file);
    Same(10, s.Share);
    Same(false, s.TrayHintShown);
});
Check("чтение настроек само файл не создаёт", () =>
{
    _ = new Settings(file);
    Same(false, File.Exists(file));
});
Check("доля не выходит за 10 и 100", () =>
{
    var s = new Settings(file) { Share = 0 };
    Same(10, s.Share);
    s.Share = 101;
    Same(100, s.Share);
    Write("share=5000");
    Same(100, new Settings(file).Share);
    Write("share=-3");
    Same(10, new Settings(file).Share);
});
Check("настройки переживают перезапуск", () =>
{
    new Settings(file) { Share = 45, TrayHintShown = true }.Save();
    var s = new Settings(file);
    Same(45, s.Share);
    Same(true, s.TrayHintShown);
});
Check("мусор в файле не мешает запуску", () =>
{
    Write("\0\0\nshare=много\n=\ntray_hint_shown\nshare = 30");
    Same(30, new Settings(file).Share);
});
Check("файл занят другой программой: значения по умолчанию, без падения", () =>
{
    Write("share=70");
    using var busy = new FileStream(file, FileMode.Open, FileAccess.Read, FileShare.None);
    var s = new Settings(file);
    Same(10, s.Share);
    s.Save();
});
Check("после запуска выключено, узел не тронут", () =>
{
    var (sharing, node) = New();
    Same(false, sharing.On);
    Same("", node.Log);
});
Check("включили, сменили долю, выключили: узел узнал всё по порядку", () =>
{
    var (sharing, node) = New();
    sharing.Toggle();
    Same(true, sharing.On);
    sharing.SetShare(50);
    sharing.Toggle();
    Same(false, sharing.On);
    Same("start 10, share 50, stop", node.Log);
});
Check("смена доли сама ничего не включает", () =>
{
    var (sharing, node) = New();
    sharing.SetShare(80);
    Same(false, sharing.On);
    Same("", node.Log);
    Same(80, new Settings(file).Share);
});
Check("включённость не запоминается", () =>
{
    var (sharing, _) = New();
    sharing.SetShare(20);
    sharing.TurnOn();
    var (next, node) = New();
    Same(false, next.On);
    Same(20, next.Share);
    Same("", node.Log);
});
Check("повторное включение и выключение узел не дёргает", () =>
{
    var (sharing, node) = New();
    sharing.TurnOff();
    sharing.TurnOn();
    sharing.TurnOn();
    sharing.TurnOff();
    sharing.TurnOff();
    Same("start 10, stop", node.Log);
});
Check("обновление кнопки из трея не переключает раздачу повторно", () =>
{
    var (sharing, node) = New();
    sharing.Changed += () =>
    {
        if (sharing.On) sharing.TurnOn(); else sharing.TurnOff();
    };
    sharing.Toggle();
    sharing.Toggle();
    Same("start 10, stop", node.Log);
});
Check("узел остановился сам: выключено, причина видна", () =>
{
    var (sharing, node) = New();
    string seen = "";
    sharing.TurnOn();
    sharing.Changed += () => seen = $"{sharing.On} {sharing.Note}";
    node.StopItself("включили в другом месте");
    Same("False включили в другом месте", seen);
    node.StopItself("ещё раз");
    Same("start 10, stop", node.Log);
});
Check("весть об остановке опоздала, раздачу уже включили снова: узел выключен вместе с надписью", () =>
{
    var node = new FakeNode();
    var late = new List<Action>();
    var sharing = new Sharing(node, new Settings(file), late.Add);
    sharing.TurnOn();
    node.StopItself("");
    sharing.TurnOff();
    sharing.TurnOn();
    late.ForEach(action => action());
    Same(false, sharing.On);
    Same("start 10, stop, start 10, stop", node.Log);
});
Check("узел не смог начать: остаёмся выключены", () =>
{
    var (sharing, node) = New();
    node.Broken = true;
    try { sharing.TurnOn(); } catch (InvalidOperationException) { }
    Same(false, sharing.On);
});
Check("окно узнаёт о каждой перемене один раз", () =>
{
    var (sharing, _) = New();
    int times = 0;
    sharing.Changed += () => times++;
    sharing.TurnOn();
    sharing.SetShare(10);
    sharing.SetShare(15);
    sharing.TurnOff();
    Same(3, times);
});
Check("заглушка честно говорит, что сети нет", () => Same(true, new StubNode().Note.Contains("Сети ещё нет")));

if (Directory.Exists(folder)) Directory.Delete(folder, true);
Console.WriteLine(failed == 0 ? "Все проверки прошли" : $"Не прошло: {failed}");
return failed;

sealed class FakeNode : INode
{
    readonly List<string> _log = new();
    public bool Broken { get; set; }
    public string Log => string.Join(", ", _log);
    public string Note { get; private set; } = "";
    public event Action? Stopped;
    public void StopItself(string why)
    {
        Note = why;
        Stopped?.Invoke();
    }
    public void Start(int share)
    {
        if (Broken) throw new InvalidOperationException("не вышло");
        _log.Add($"start {share}");
    }
    public void SetShare(int share) => _log.Add($"share {share}");
    public void Stop() => _log.Add("stop");
}
