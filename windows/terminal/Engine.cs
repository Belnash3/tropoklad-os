using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading;

namespace Tropo.Terminal;

public enum End { Done, Already, Refused, NoRights, Nothing, Half, Unknown, Blocked, Empty }

public sealed class Outcome
{
    public Outcome(End end, string said)
    {
        End = end;
        Said = said;
    }

    public End End { get; }
    public string Said { get; }
}

/// <summary>Запуск шага с правами администратора. В программе это <see cref="Elevated.Ask"/>, в проверках подделка.</summary>
public delegate void AdminRun(Change change, string target, string state, Action<int, string> started);

/// <summary>
/// Единственное место, где система меняется кодом. Мышью в окне настроек Windows работает малыш, правило для него в malysh/Tuning.cs. Порядок всегда один: вопрос человеку, запись «начато»
/// с прежним состоянием на диск, действие, проверка по факту, запись «готово».
/// </summary>
public sealed class Engine
{
    readonly Journal _journal;
    readonly Dictionary<string, Change> _changes;
    readonly AdminRun _admin;
    readonly Action _pause;

    public Engine(Journal journal, IEnumerable<Change> changes, AdminRun admin, Action? pause = null)
    {
        _journal = journal;
        _changes = changes.ToDictionary(c => c.Name);
        _admin = admin;
        _pause = pause ?? (() => Thread.Sleep(500));
    }

    public Outcome Apply(Plan plan, Func<string, bool> ask)
    {
        Change change = plan.Change;
        if (!_changes.ContainsValue(change) || !change.Fits(plan.Target, plan.To))
            throw new InvalidOperationException($"Такого шага в списке нет: {change.Name}");
        if (_journal.Entries.Any(e => e.Change == change.Name && Alive(e)))
            return new Outcome(End.Blocked, "Прошлый такой шаг ещё не закончился. Подожди минуту и повтори.");

        bool back = change.NoUndo == "";
        if (back && change.Read(plan.Target) == plan.To) return Already(plan);
        if (!ask(Question(plan))) return new Outcome(End.Refused, "Хорошо, ничего не менял.");

        // Пока человек думал, всё могло измениться: возвращать будем к тому, что есть сейчас.
        string from = back ? change.Read(plan.Target) : "";
        if (back && from == plan.To) return Already(plan);
        if (back && !change.Fits(plan.Target, from))
            return new Outcome(End.Nothing, "Не смогу потом вернуть как было, поэтому ничего не менял.");
        Entry entry;
        try { entry = _journal.Begin(change.Name, plan.Target, from, plan.To); }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            return new Outcome(End.Nothing, "Не смог записать шаг в журнал, поэтому ничего не менял.");
        }
        return Go(entry, change, plan.To, undo: false);
    }

    /// <summary>Возвращает последний шаг, который можно вернуть.</summary>
    public Outcome Undo(Func<string, bool> ask, Action<string> say)
    {
        bool first = true;
        foreach (Entry entry in _journal.Entries.Reverse().Where(e => e.Status == Status.Done && _changes.ContainsKey(e.Change)).ToList())
        {
            Change change = _changes[entry.Change];
            if (change.NoUndo != "")
            {
                if (first) say($"Последним было: {change.Say(entry.Target, entry.To)}. {change.NoUndo} Смотрю шаг перед ним.");
                first = false;
                continue;
            }
            // Журнал лежит у человека, его могли поправить: чужое состояние не выставляем.
            if (!change.Fits(entry.Target, entry.From)) continue;
            if (Unfinished(entry)) return new Outcome(End.Blocked, Unsettled);
            string now = change.Read(entry.Target);
            if (now == entry.From)
            {
                _journal.Mark(entry, Status.Undone);
                return new Outcome(End.Already, $"Уже как было: {change.Say(entry.Target, entry.From)}.");
            }
            string question = $"Вернуть как было: {change.Say(entry.Target, entry.From)}?";
            if (now != entry.To) question += $"\nСейчас не так, как я оставил: {change.Say(entry.Target, now)}.";
            // Старый шаг человек мог забыть: говорим, когда он был.
            if (entry.Old) question += $"\n{When(entry.At)}.";
            string note = change.UndoNote(entry.From);
            if (note != "") question += "\n" + note;
            if (change.Admin) question += "\n" + AdminNote;
            if (!ask(question)) return new Outcome(End.Refused, "Хорошо, ничего не менял.");
            if (change.Read(entry.Target) != now)
                return new Outcome(End.Blocked, "Пока ждал ответа, настройка изменилась. Ничего не менял. Повтори «отмени».");
            _journal.Mark(entry, Status.Undoing);
            return Go(entry, change, entry.From, undo: true);
        }
        if (Unfinished()) return new Outcome(End.Blocked, Unsettled);
        return new Outcome(End.Empty, first ? "Отменять нечего: я ещё ничего не менял." : "До него отменять нечего.");
    }

    const string Unsettled = "Прошлое действие ещё не закончено. Подожди и перезапусти Тропо перед отменой.";

    /// <summary>Шаг начат, а чем кончился, ещё не знаем. С образцом: только та же настройка, чужой шаг отмене не мешает.</summary>
    bool Unfinished(Entry? same = null) => _journal.Entries.Any(e => (e.Status is Status.Begun or Status.Undoing)
        && (same == null || e.Change == same.Change && e.Target == same.Target)
        && _changes.TryGetValue(e.Change, out Change change) && change.Fits(e.Target, e.Status == Status.Undoing ? e.From : e.To));

    /// <summary>
    /// Окно закрыли посреди шага. Дожидаемся того, кто его доделывает, и смотрим, что вышло на самом деле.
    /// </summary>
    public IEnumerable<string> Recover(Action<string> waiting)
    {
        foreach (Entry entry in _journal.Entries.Where(e => e.Status is Status.Begun or Status.Undoing).ToList())
        {
            if (!_changes.TryGetValue(entry.Change, out Change? change)) continue;
            bool undo = entry.Status == Status.Undoing;
            string want = undo ? entry.From : entry.To;
            if (!change.Fits(entry.Target, want)) continue;
            for (var clock = Stopwatch.StartNew(); Alive(entry) && clock.Elapsed < TimeSpan.FromMinutes(15); _pause())
            {
                NetworkWait.Check();
                waiting("Прошлый шаг ещё идёт, жду. Внизу мигает щит? Нажми на него: Windows ждёт разрешения");
            }
            if (Alive(entry))
            {
                yield return "Прошлый шаг всё ещё идёт. Проверю его при следующем запуске.";
                continue;
            }
            if (change.NoUndo != "")
            {
                _journal.Mark(entry, Status.Done);
                yield return $"Прошлый раз окно закрылось посреди шага: {change.Say(entry.Target, want)}. Он мог сделаться не весь.";
                continue;
            }
            string? now = Wait(change, entry.Target, want, change.Settle);
            string how = undo ? "отмены" : "шага";
            if (now == want)
            {
                _journal.Mark(entry, undo ? Status.Undone : Status.Done);
                yield return $"Прошлый раз окно закрылось посреди {how}. Проверил: {change.Say(entry.Target, now)}."
                    + (undo ? "" : " Вернуть: «отмени».");
            }
            else if (!undo && now == entry.From)
            {
                _journal.Mark(entry, Status.Nothing);
                yield return $"Прошлый раз окно закрылось посреди шага. Проверил: ничего не изменилось, {change.Say(entry.Target, now)}.";
            }
            else
            {
                _journal.Mark(entry, Status.Done);
                yield return $"Прошлый раз окно закрылось посреди {how}, и он не доделан"
                    + (now == null ? "" : $": сейчас {change.Say(entry.Target, now)}") + ". Вернуть как было: «отмени».";
            }
        }
    }

    public IEnumerable<string> History() => _journal.Entries
        .Where(e => e.Status is Status.Done or Status.Undone && _changes.ContainsKey(e.Change))
        .Select(e => $"{e.At}  {_changes[e.Change].Say(e.Target, e.To)}{(e.Status == Status.Undone ? " (отменено)" : "")}");

    const string AdminNote = "Windows спросит разрешение администратора. Издатель там неизвестен: у файла пока нет подписи.";

    static string When(string at) => DateTime.TryParseExact(at, Journal.Time, CultureInfo.InvariantCulture, DateTimeStyles.None, out DateTime time)
        ? "Шаг от " + time.ToString(time.Year == DateTime.Now.Year ? "dd.MM, HH:mm" : "dd.MM.yyyy, HH:mm", CultureInfo.InvariantCulture) : "Шаг не из этого окна";

    static string Question(Plan plan)
    {
        string text = plan.Question;
        if (plan.Change.Admin) text += "\n" + AdminNote;
        return text + "\n" + (plan.Change.NoUndo == "" ? "Вернуть можно: «отмени»." : plan.Change.NoUndo);
    }

    static Outcome Already(Plan plan) => new(End.Already, $"Уже так: {plan.Change.Say(plan.Target, plan.To)}.");

    Outcome Go(Entry entry, Change change, string state, bool undo)
    {
        string trouble = "";
        bool refused = false;
        void Started(int pid, string process) => _journal.Running(entry, pid, process);
        try
        {
            if (change.Admin) _admin(change, entry.Target, state, Started);
            else change.Set(entry.Target, state, Started);
        }
        catch (NoRightsException) { refused = true; }
        catch (Exception e) when (Known(e)) { trouble = e is TropoException ? e.Message : $"Windows ответила: {e.Message.Trim()}"; }

        if (Alive(entry)) return new Outcome(End.Blocked, "Шаг ещё выполняется. Дождись окончания и перезапусти Тропо для проверки.");
        if (change.NoUndo != "")
        {
            if (refused || trouble != "")
            {
                _journal.Mark(entry, Status.Nothing);
                return refused ? Refused() : new Outcome(End.Nothing, trouble);
            }
            _journal.Mark(entry, Status.Done);
            return new Outcome(End.Done, change.Report != "" ? change.Report : $"Готово: {change.Say(entry.Target, state)}.");
        }

        string before = undo ? entry.To : entry.From;
        string? now = Wait(change, entry.Target, state, refused || trouble != "" ? 0 : change.Settle);
        if (now == state)
        {
            _journal.Mark(entry, undo ? Status.Undone : Status.Done);
            string said = undo ? $"Вернул: {change.Say(entry.Target, state)}." : $"Готово: {change.Say(entry.Target, state)}. Вернуть: «отмени».";
            return new Outcome(End.Done, change.Report != "" ? said + "\n" + change.Report : said);
        }
        // Не вышло. Отмену можно повторить, поэтому шаг остаётся в журнале сделанным.
        _journal.Mark(entry, !undo && now == before ? Status.Nothing : Status.Done);
        if (refused) return Refused();
        if (trouble == "") trouble = "Windows приняла команду, но состояние не поменялось.";
        string again = undo ? "Повторить: «отмени»." : "Вернуть как было: «отмени».";
        if (now == null) return new Outcome(End.Unknown, $"{trouble}\nПроверить, что вышло, не смог. {again}");
        return now == before
            ? new Outcome(End.Nothing, $"{trouble}\nПроверил: ничего не изменилось.")
            : new Outcome(End.Half, $"{trouble}\nШаг сделан не до конца: {change.Say(entry.Target, now)}. {again}");
    }

    static Outcome Refused() => new(End.NoRights, "Разрешения администратора нет. Ничего не менял.");

    /// <summary>Ждёт нужного состояния. Возвращает то, что есть на самом деле. Не смогли прочитать: null.</summary>
    string? Wait(Change change, string target, string want, int seconds)
    {
        for (var clock = Stopwatch.StartNew(); ; _pause())
        {
            NetworkWait.Check();
            string? now;
            try { now = change.Read(target); }
            catch (Exception e) when (Known(e)) { now = null; }
            if (now == want || clock.Elapsed.TotalSeconds >= seconds) return now;
        }
    }

    static bool Alive(Entry entry)
    {
        if (entry.Pid == 0) return false;
        try
        {
            using Process process = Process.GetProcessById(entry.Pid);
            return process.ProcessName.Equals(entry.Process, StringComparison.OrdinalIgnoreCase);
        }
        catch (Exception e) when (e is ArgumentException or InvalidOperationException) { return false; }
    }

    /// <summary>Сбой самой Windows, а не ошибка в программе.</summary>
    public static bool Known(Exception e) => e is TropoException or Win32Exception or ExternalException or IOException
        or UnauthorizedAccessException or InvalidOperationException or System.Management.ManagementException
        or System.ServiceProcess.TimeoutException or System.Security.SecurityException or System.Security.Cryptography.CryptographicException;
}
