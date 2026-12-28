using System;
using System.Drawing;
using System.Linq;
using System.Reflection;
using System.Threading;
using System.Windows.Automation;
using System.Windows.Forms;
using Tropo.Terminal;
using Tropo.Terminal.Malysh;
using View = Tropo.Terminal.Malysh.View;

/// <summary>Настоящие окна Windows за краем экрана. Мышь, клавиатуру и фокус не трогают.</summary>
static class OknaTests
{
    sealed class Aside : Form
    {
        protected override bool ShowWithoutActivation => true;
        protected override CreateParams CreateParams
        {
            get { CreateParams p = base.CreateParams; p.ExStyle |= 0x08000080; return p; }   // без фокуса и без кнопки на панели
        }
    }

    /// <summary>Вместо отправки команды запоминает, что её пытались отправить.</summary>
    sealed class Catcher
    {
        public int Sent;
        public QuietResult Send(Action action, Func<bool>? changed) { Sent++; return QuietResult.Sent; }
    }

    static void With(Func<Control> make, Action<AutomationElement> look)
    {
        IntPtr handle = IntPtr.Zero;
        Form? form = null;
        using var ready = new ManualResetEvent(false);
        var thread = new Thread(() =>
        {
            form = new Aside { StartPosition = FormStartPosition.Manual, Location = new Point(-20000, -20000), Size = new Size(300, 200), FormBorderStyle = FormBorderStyle.None };
            Control control = make();
            control.Dock = DockStyle.Fill;
            form.Controls.Add(control);
            form.Shown += (_, _) => { handle = control.Handle; ready.Set(); };
            Application.Run(form);
        }) { IsBackground = true };
        thread.SetApartmentState(ApartmentState.STA);
        thread.Start();
        if (!ready.WaitOne(10000)) throw new Exception("Проверочное окно не открылось");
        try { look(AutomationElement.FromHandle(handle)); }
        finally { form!.BeginInvoke(new Action(form.Close)); thread.Join(5000); }
    }

    static (QuietResult Result, int Sent) Press(AutomationElement element, string kind)
    {
        const BindingFlags any = BindingFlags.Static | BindingFlags.NonPublic | BindingFlags.Public;
        MethodInfo press = typeof(Room).GetMethod("Press", any)!;
        var catcher = new Catcher();
        Delegate send = Delegate.CreateDelegate(press.GetParameters().Last().ParameterType, catcher, nameof(Catcher.Send));
        var thing = new Thing("polygon.exe", kind, "", element.Current.Name, new Rectangle(0, 0, 10, 10));
        return ((QuietResult)press.Invoke(null, new object[] { new View { Exe = "polygon.exe" }, thing, element, send })!, catcher.Sent);
    }

    static void Mouse(Func<Control> make, ControlType type, string kind, string name) => With(make, root =>
    {
        AutomationElement element = root.FindFirst(TreeScope.Subtree, new AndCondition(
            new PropertyCondition(AutomationElement.ControlTypeProperty, type), new PropertyCondition(AutomationElement.NameProperty, name)))
            ?? throw new Exception($"Не нашёл «{name}» в проверочном окне");
        (QuietResult result, int sent) = Press(element, kind);
        if (result != QuietResult.Unsupported || sent != 0) throw new Exception($"«{name}» выбрал командой, программа об этом не узнает");
    });

    public static void Run(Action<string, Action> check)
    {
        check("Мышь ушла на другой компьютер: щелчок не отправляет", () =>
        {
            var at = new Point(60, 80);
            if (!Tropo.Terminal.Malysh.Room.Arrived(at, at) || !Tropo.Terminal.Malysh.Room.Arrived(new Point(61, 79), at)) throw new Exception("Курсор на месте, а не верит");
            foreach (Point now in new[] { new Point(860, 720), new Point(60, 84), new Point(56, 80) })
                if (Tropo.Terminal.Malysh.Room.Arrived(now, at)) throw new Exception($"Курсор в {now}, а щелчок отправил бы");
        });

        check("Настоящее окно: строку списка выбирает щелчком, а не командой", () => Mouse(() =>
        {
            var list = new ListBox();
            list.Items.AddRange(new object[] { "Строка 1", "Строка 2", "Строка 3" });
            return list;
        }, ControlType.ListItem, "ListItem", "Строка 3"));

        check("Настоящее окно: кружок выбирает щелчком, а не командой", () => Mouse(
            () => new RadioButton { Text = "Второй" }, ControlType.RadioButton, "RadioButton", "Второй"));

        check("Настоящее окно: вкладку выбирает щелчком, а не командой", () => Mouse(() =>
        {
            var tabs = new TabControl();
            tabs.TabPages.Add("Первая");
            tabs.TabPages.Add("Вторая");
            return tabs;
        }, ControlType.TabItem, "TabItem", "Вторая"));

        check("Настоящее окно: поле на несколько строк Windows зовёт документом", () => With(
            () => new TextBox { Multiline = true, Text = "Новая папка" }, field =>
        {
            Type live = typeof(Room).GetNestedType("Live", BindingFlags.NonPublic)!;
            var thing = (Thing)Activator.CreateInstance(live, field, @"C:\Windows\explorer.exe", false)!;
            if (thing.Kind != "Document" || !thing.TextKnown || thing.Text.TrimEnd('\r', '\n') != "Новая папка")
                throw new Exception($"Поле прочитано как {thing.Kind}, «{thing.Text}»");
            thing.Rename = true;
            var view = new View { Exe = @"C:\Windows\explorer.exe", Things = { thing } };
            if (Permit.Type(view, thing, "Отчёты").Ruling != Ruling.Go) throw new Exception("Имя папки не вписать");
        }));
    }
}
