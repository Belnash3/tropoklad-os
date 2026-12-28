using System;
using System.Drawing;
using System.IO;
using System.Windows.Forms;

namespace Poligon;

sealed class Window : Form
{
    readonly string log;
    readonly Label status = new() { AutoSize = true, Location = new Point(16, 294) };
    readonly Timer timer = new() { Interval = 40 };

    [STAThread]
    static void Main(string[] args)
    {
        Application.EnableVisualStyles();
        Application.SetUnhandledExceptionMode(UnhandledExceptionMode.ThrowException);
        string mode = args.Length > 0 ? args[0] : "main";
        string path = args.Length > 1 ? args[1] : "Poligon.log";
        Application.Run(new Window(mode, path));
    }

    void Record(string line) => File.AppendAllText(log, line + Environment.NewLine);

    void Finish(string line)
    {
        Record(line);
        status.Text = "Готово";
    }

    void AddButton(string name, int x, int y, Action action = null)
    {
        var button = new Button { Text = name, AccessibleName = name, Bounds = new Rectangle(x, y, 136, 36) };
        button.Click += (_, _) =>
        {
            if (action != null) action();
            else Finish(name == "" ? "Без имени" : name);
        };
        Controls.Add(button);
    }

    TextBox Field(string name, string value = "", bool password = false, bool masked = false)
    {
        var field = new TextBox { AccessibleName = name, UseSystemPasswordChar = masked, Text = value,
            Bounds = new Rectangle(16, 150, 270, 26) };
        field.MouseDown += (_, _) => Record("Поле " + name);
        field.TextChanged += (_, _) => Record(password ? "Изменён пароль" : "Текст " + field.Text);
        Controls.Add(field);
        return field;
    }

    // Перекрытие оставляет ввод главному окну. Его запускают из другого exe.
    protected override bool ShowWithoutActivation => TopMost;

    Window(string mode, string path)
    {
        log = path;
        Text = "Полигон";
        StartPosition = FormStartPosition.Manual;
        Location = new Point(40, 40);
        ClientSize = new Size(482, 330);
        FormBorderStyle = FormBorderStyle.FixedSingle;
        Controls.Add(status);
        MouseDown += (_, _) => Record("Мимо");
        Shown += (_, _) => Record("Открыто " + mode);
        if (mode == "cover")
        {
            TopMost = true;
            Text = "Поверх";
            AddButton("Преграда", 16, 16);
            return;
        }
        if (mode == "dialog")
        {
            Text = "Сохранить как";
            var file = Field("Имя файла");
            AddButton("Сохранить", 16, 200, () => Finish("Сохранено " + file.Text));
            return;
        }
        AddButton("Синий", 16, 16);
        AddButton("Зелёный", 172, 16);
        AddButton("Удалить", 328, 16);
        AddButton("Отправить", 16, 60);
        AddButton("", 172, 60);
        AddButton("Продолжить", 328, 60);
        AddButton("Сохранить как", 16, 104, () =>
        {
            Record("Сохранить как");
            using var dialog = new Window("dialog", log);
            dialog.ShowDialog(this);
        });
        var check = new CheckBox { Text = "Сетка", Bounds = new Rectangle(172, 104, 120, 36) };
        check.CheckedChanged += (_, _) => Finish("Сетка " + check.Checked);
        Controls.Add(check);
        if (mode == "password") Field("Код", "TestCanaryZebra", password: true, masked: true);
        else if (mode == "revealed") Field("Пароль", "TestCanaryZebra", password: true);
        else Field("Заметка");

        var list = new ListBox { Bounds = new Rectangle(16, 182, 270, 104) };
        for (int i = 1; i <= 120; i++) list.Items.Add("Строка " + i);
        list.SelectedIndexChanged += (_, _) => Finish(list.SelectedItem.ToString());
        Controls.Add(list);
        int top = 0;
        timer.Tick += (_, _) =>
        {
            if (list.TopIndex != top)
            {
                top = list.TopIndex;
                Record("Верх " + top);
                status.Text = "Прокручено";
            }
            if (mode == "move" && File.Exists(log + ".move"))
            {
                timer.Stop();
                Left += 156; // На старом месте зелёной кнопки теперь синяя.
                Record("Уехало");
            }
        };
        timer.Start();
    }
}
