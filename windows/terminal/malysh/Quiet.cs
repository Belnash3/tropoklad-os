using System;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Automation;
using System.Windows.Forms;

namespace Tropo.Terminal.Malysh;

sealed partial class Room
{
    // Диалог бывает виден только при следующем осмотре. Не возвращаем фокус силой.
    IntPtr _quietWindow;

    void CheckQuietWindow(Pane? front)
    {
        // Своё новое окно (диалог, список) это обычный ответ на нажатие. Чужое поверх не закрываем собой.
        if (_quietWindow != IntPtr.Zero && front?.Handle != _quietWindow && !(front != null && Same(front.Exe, _exe)))
            throw new StopException(front == null
                ? "Не вижу, какое окно сейчас открыто. Я остановился. Проверь его."
                : "На переднем плане другое окно. Я остановился. Проверь его.");
    }

    delegate QuietResult Send(Action action, Func<bool>? changed = null);

    // Место изменилось: мышью туда тоже нельзя. null: продолжаем проверку перед командой.
    internal static QuietResult? QuietGuard(bool hit, bool sameProcess, bool writing, bool focused)
    {
        if (!hit) return QuietResult.Changed;
        if (!sameProcess || writing && !focused) return QuietResult.Unsupported;
        return null;
    }

    QuietResult IQuiet.Quiet(View view, Thing target, string? text, bool replace)
    {
        if (target is not Live live || !Same(view.Exe, _exe) || !Same(target.Program, _exe) ||
            target.Password || !target.Can || !Screen.Contains(target.Box)) return QuietResult.Unsupported;
        var at = new Point(target.Box.Left + target.Box.Width / 2, target.Box.Top + target.Box.Height / 2);
        return Attempt(at, (pane, send) =>
        {
            AutomationElement element = live.Element;
            if (element.Current.IsPassword || !element.Current.IsEnabled || element.Current.IsOffscreen) throw Changed();
            QuietResult? Guard()
            {
                bool hit = Hit(element, at);
                return QuietGuard(hit, hit && element.Current.ProcessId == pane.Process,
                    text != null, hit && text != null && element.Current.HasKeyboardFocus);
            }
            if (Guard() is { } skip) return skip;
            // Снова проверяем именно этот элемент после поиска паттерна.
            QuietResult Checked(Action action, Func<bool>? changed = null)
            {
                if (Guard() != null) throw Changed();
                var now = new Live(element, _exe);
                if (!now.Can || now.Password || element.Current.IsOffscreen || now.Kind != target.Kind ||
                    now.Name != target.Name || now.Id != target.Id || now.Box != target.Box ||
                    now.On != target.On || now.Off != target.Off ||
                    Permit.Click(view, now, Screen).Ruling != Ruling.Go) throw Changed();
                if (text != null && (now.Text != target.Text || Permit.Type(view, now, text).Ruling != Ruling.Go ||
                    Permit.Typed(now, text) != "" || !element.Current.HasKeyboardFocus)) throw Changed();
                return send(action, changed);
            }
            return text == null ? Press(view, target, element, Checked) : Fill(element, target, text, replace, Checked);
        });
    }

    /// <summary>Место изменилось до команды: ничего не нажато, нужен новый взгляд.</summary>
    sealed class MovedException : Exception { }
    static MovedException Changed() => new();

    // Не поднимаем окно. Прикрытую или вложенную кнопку нельзя нажать через её родителя.
    static bool Hit(AutomationElement target, Point at)
    {
        AutomationElement? hit = AutomationElement.FromPoint(new System.Windows.Point(at.X, at.Y));
        for (int i = 0; i < 5 && hit != null; i++, hit = TreeWalker.ControlViewWalker.GetParent(hit))
        {
            if (Automation.Compare(target, hit)) return true;
            // В «Параметрах» Windows 10 сверху закрытого списка лежит выбранная строка.
            bool face = hit.Current.ControlType == ControlType.ListItem && target.Current.ControlType == ControlType.ComboBox;
            if (!face && hit.Current.ControlType != ControlType.Text && hit.Current.ControlType != ControlType.Image) break;
        }
        return false;
    }

    // Только до передачи команды можно безопасно перейти к мыши. Даже исключение после
    // вызова не доказывает, что программа не успела выполнить действие.
    QuietResult Attempt(Point at, Func<Pane, Send, QuietResult> prepare)
    {
        int input = Win.LastInput();
        int cancelled = 0;
        Win.Pass(_pet, true);
        try
        {
            IntPtr window = IntPtr.Zero;
            QuietResult result = Run(() =>
            {
                bool sent = false;
                try
                {
                    Pane? pane = Win.Front();
                    CheckQuietWindow(pane);
                    if (pane == null || !Same(pane.Exe, _exe)) throw Changed();
                    if (Win.At(at)?.Handle != pane.Handle) throw Changed();
                    window = pane.Handle;
                    if (Permit.Enter(pane.Exe, Win.Elevated(pane.Process)) is { Length: > 0 } no) throw new StopException(no);
                    return prepare(pane, (action, changed) =>
                    {
                        AutomationElement? focus = AutomationElement.FocusedElement;
                        if (Win.At(at)?.Handle != pane.Handle || Win.Foreground != pane.Handle || Win.Locked) throw Changed();
                        if (Win.LastInput() != input || Volatile.Read(ref cancelled) != 0) throw Stopped();
                        CheckStop();
                        sent = true;
                        action();
                        for (int i = 0; i < 6; i++)
                        {
                            Thread.Sleep(40);
                            AutomationElement? current = AutomationElement.FocusedElement;
                            bool sameFocus = focus == null ? current == null : current != null && Automation.Compare(focus, current);
                            // Нажатие открыло окно или перевело курсор: что вышло, покажет новый взгляд.
                            if (Win.Foreground != pane.Handle || !sameFocus) return QuietResult.Sent;
                            if (changed == null) return QuietResult.Sent;
                            if (changed()) return QuietResult.Verified;
                        }
                        throw Uncertain();
                    });
                }
                catch (MovedException)
                {
                    if (sent) throw Uncertain();
                    return QuietResult.Changed;
                }
                catch (Exception e) when (Gone(e) || e is NotSupportedException or EntryPointNotFoundException)
                {
                    if (sent) throw Uncertain();
                    return e is ElementNotAvailableException or ElementNotEnabledException ? QuietResult.Changed : QuietResult.Unsupported;
                }
            });
            if (result is QuietResult.Sent or QuietResult.Verified) _quietWindow = window;
            return result;
        }
        finally
        {
            Volatile.Write(ref cancelled, 1);
            Win.Pass(_pet, false);
        }
    }

    static StopException Uncertain() => new("Не смог проверить результат. Посмотри, получилось ли. Повторять не буду.");

    static T? Pattern<T>(AutomationElement element, AutomationPattern id) where T : class =>
        element.TryGetCurrentPattern(id, out object pattern) ? pattern as T : null;

    static QuietResult Press(View view, Thing target, AutomationElement element, Send send)
    {
        switch (target.Kind)
        {
            case "CheckBox" or "Button" when Pattern<TogglePattern>(element, TogglePattern.Pattern) is { } toggle:
                ToggleState before = toggle.Current.ToggleState;
                return send(toggle.Toggle, () => toggle.Current.ToggleState != before);
            // Строки, кружки и вкладки нажимаем только мышью. После Select() строка подсвечена, а программа
            // о выборе может не узнать. Invoke на файле может открыть его даже при одиночном щелчке.
            case "ComboBox" when Pattern<ValuePattern>(element, ValuePattern.Pattern)?.Current.IsReadOnly != false:
                if (Pattern<ExpandCollapsePattern>(element, ExpandCollapsePattern.Pattern) is { } list)
                {
                    if (list.Current.ExpandCollapseState == ExpandCollapseState.Collapsed)
                        return send(list.Expand, () => list.Current.ExpandCollapseState == ExpandCollapseState.Expanded);
                    if (list.Current.ExpandCollapseState == ExpandCollapseState.Expanded)
                        return send(list.Collapse, () => list.Current.ExpandCollapseState == ExpandCollapseState.Collapsed);
                }
                break;
            case "Button":
                if (Pattern<ExpandCollapsePattern>(element, ExpandCollapsePattern.Pattern) != null) break;
                // Произвольная кнопка может открыть диалог. Оставляем известные действия внутри окна.
                bool arithmetic = Permit.Calculator(view) && (target.Id is "plusButton" or "minusButton" or "multiplyButton" or
                    "divideButton" or "equalButton" or "decimalSeparatorButton" ||
                    System.Text.RegularExpressions.Regex.IsMatch(target.Id, "^num[0-9]Button$"));
                bool home = Same(view.Exe, Permit.Settings) && target.Id == Hands.Home;
                bool native = element.Current.FrameworkId == "Win32" && element.Current.ClassName == "Button" &&
                    target.Name is "Zoom in" or "Zoom out" or "Увеличить масштаб" or "Уменьшить масштаб";
                if (!arithmetic && !home && !native) break;
                if (Pattern<InvokePattern>(element, InvokePattern.Pattern) is { } button) return send(button.Invoke);
                return Legacy(element, send);
        }
        return QuietResult.Unsupported;
    }

    // SetValue заменяет всё поле, но не переводит в него курсор.
    // Наличие фокуса проверяем до поиска паттерна и ещё раз перед самой командой.
    // События клавиш и обработчики веб-форм он не гарантирует.
    static QuietResult Fill(AutomationElement element, Thing target, string text, bool replace, Send send)
    {
        if (target.Kind != "Edit" || text.Contains("\n") || element.Current.FrameworkId != "Win32" ||
            !Same(element.Current.ClassName, "Edit") || element.Current.NativeWindowHandle == 0 ||
            Win.Multiline(new IntPtr(element.Current.NativeWindowHandle)) ||
            Pattern<ValuePattern>(element, ValuePattern.Pattern) is not { } value || value.Current.IsReadOnly ||
            (!replace && value.Current.Value != "") || value.Current.Value == text) return QuietResult.Unsupported;
        return send(() => value.SetValue(text), () => value.Current.Value == text);
    }

    bool QuietScroll(bool down)
    {
        if (Win.Front() is not { } front || !Same(front.Exe, _exe)) return false;
        Rectangle box = Rectangle.Intersect(front.Box, Screen);
        Point at = Cursor.Position;
        if (Win.At(at)?.Handle != front.Handle) at = new Point(box.Left + box.Width / 2, box.Top + box.Height / 2);
        return Attempt(at, (pane, send) =>
        {
            AutomationElement? element = AutomationElement.FromPoint(new System.Windows.Point(at.X, at.Y));
            for (int i = 0; i < 24 && element != null && element.Current.ProcessId == pane.Process; i++, element = TreeWalker.ControlViewWalker.GetParent(element))
            {
                if (element.Current.IsOffscreen || !element.Current.IsEnabled || element.Current.IsPassword) break;
                if (Pattern<ScrollPattern>(element, ScrollPattern.Pattern) is { } scroll && scroll.Current.VerticallyScrollable)
                {
                    double start = scroll.Current.VerticalScrollPercent;
                    if (start < 0 || (down ? start >= 100 : start <= 0)) break;
                    return send(() => scroll.Scroll(ScrollAmount.NoAmount, down ? ScrollAmount.LargeIncrement : ScrollAmount.LargeDecrement),
                        () => down ? scroll.Current.VerticalScrollPercent > start : scroll.Current.VerticalScrollPercent < start);
                }
                if (new IntPtr(element.Current.NativeWindowHandle) == pane.Handle) break;
            }
            return QuietResult.Unsupported;
        }) is QuietResult.Sent or QuietResult.Verified;
    }

    // В UIAutomationClient для net48 нет управляемого LegacyIAccessiblePattern.
    // Восстанавливаем узел по HWND только для той же проверенной кнопки.
    static QuietResult Legacy(AutomationElement element, Send send)
    {
        const int legacyId = 10018;
        var handle = new IntPtr(element.Current.NativeWindowHandle);
        if (handle == IntPtr.Zero || !Automation.Compare(element, AutomationElement.FromHandle(handle)) ||
            UiaNodeFromHandle(handle, out IntPtr node) < 0 || node == IntPtr.Zero) return QuietResult.Unsupported;
        try
        {
            if (UiaGetPatternProvider(node, legacyId, out IntPtr pattern) < 0 || pattern == IntPtr.Zero) return QuietResult.Unsupported;
            try { return send(() => Marshal.ThrowExceptionForHR(LegacyIAccessiblePattern_DoDefaultAction(pattern))); }
            finally { UiaPatternRelease(pattern); }
        }
        finally { UiaNodeRelease(node); }
    }

    [DllImport("UIAutomationCore.dll")] static extern int UiaNodeFromHandle(IntPtr hwnd, out IntPtr node);
    [DllImport("UIAutomationCore.dll")] static extern int UiaGetPatternProvider(IntPtr node, int id, out IntPtr pattern);
    [DllImport("UIAutomationCore.dll")] static extern int LegacyIAccessiblePattern_DoDefaultAction(IntPtr pattern);
    [DllImport("UIAutomationCore.dll")] static extern bool UiaPatternRelease(IntPtr pattern);
    [DllImport("UIAutomationCore.dll")] static extern bool UiaNodeRelease(IntPtr node);
}
