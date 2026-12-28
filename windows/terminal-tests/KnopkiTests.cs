using System;
using System.Drawing;
using System.Globalization;
using System.IO;
using Tropo.Terminal;
using Tropo.Terminal.Malysh;

static partial class KnopkiTests
{
    static readonly Rectangle Screen = new(0, 0, 1200, 800);
    static readonly Rectangle Box = new(40, 50, 100, 30);

    public static void Run(Action<string, Action> check)
    {
        check("Параметры Windows 10", Settings);
        check("Отказ, жалоба и установка", Wishes);
        check("Чужие команды в родном и чужом окне", Foreign);
        check("Обычные команды и имена", Local);
        check("Язык окна и перекрытие", Context);
        check("Язык коротких команд и имена в списках", ShortLabels);
        check("Чужие корни при разных способах нажатия", Roots);
        ZhivayaProverkaTests.Run(check);
        NadpisiTests.Run(check);
    }

    static void Wishes()
    {
        void Expect(Intent intent, params string[] phrases)
        {
            foreach (string phrase in phrases)
                if (Words.Read(phrase).Intent != intent) throw new Exception(phrase);
        }
        Expect(Intent.Leave, "do not install VLC", "don't install vlc", "never install vlc", "please don't download zoom",
            "не хочу ставить vlc", "не надо устанавливать", "передумал ставить", "передумала устанавливать Zoom",
            "Please DON’T install VLC!", "dont install zoom", "не скачивай zoom", "не устанавливать", "не ставьте vlc", "не хочу, чтобы ты установил VLC");
        Expect(Intent.Unknown, "не могу установить vlc", "не ставится vlc", "не получается скачать zoom", "can't install vlc", "can not install vlc");
        Expect(Intent.Install, "install vlc", "please install zoom", "установи vlc", "скачай zoom");
    }

    static void WithLanguage(string culture, Action body)
    {
        var old = CultureInfo.CurrentUICulture;
        try { CultureInfo.CurrentUICulture = new CultureInfo(culture); body(); }
        finally { CultureInfo.CurrentUICulture = old; }
    }

    static View Window(string exe, string menu)
    {
        var view = new View { Exe = exe, Area = Screen };
        int x = 0;
        foreach (string name in menu.Split('|'))
            view.Things.Add(new Thing(exe, "MenuItem", "", name, new Rectangle(x++ * 110, 0, 105, 30)));
        if (exe == "explorer.exe")
        {
            view.Things.Add(new Thing(exe, "Edit", "", "Search", new Rectangle(800, 50, 200, 30)));
            view.Things.Add(new Thing(exe, "Text", "", "D:\\Projects", new Rectangle(300, 50, 200, 30)));
            int y = 100;
            foreach (string file in new[] { "Фото", "Emma Jones", "Расходы.xlsx", "Книги", "todo.txt", "Q4.pdf", "July", "2025.zip" })
                view.Things.Add(new Thing(exe, "ListItem", "", file, new Rectangle(300, y += 35, 200, 30)));
        }
        return view;
    }

    static void Expect(Verdict result, Ruling expected, string name)
    {
        if (result.Ruling != expected || expected == Ruling.Ask && (!result.Why.Contains(name) || !result.Why.Contains("незнаком")))
            throw new Exception($"«{name}» → {result.Ruling} {result.Why}");
    }

    static void Table(View view, string kind, string labels, Ruling expected)
    {
        foreach (string name in labels.Split('|'))
        {
            var t = new Thing(view.Exe, kind, "", name, Box);
            view.Things.Add(t);
            Expect(Permit.Click(view, t, Screen), expected, name);
            view.Things.Remove(t);
        }
    }

    static void Foreign()
    {
        var rows = new[]
        {
            ("Datei|Bearbeiten|Ansicht|Hilfe", "Löschen|Kaufen|Bezahlen|Absenden|Zulassen|Anmelden|Bestätigen|Abbrechen"),
            ("Fichier|Édition|Affichage|Aide", "Supprimer|Acheter|Régler|Envoyer|Autoriser|Connexion|Valider|Annuler"),
            ("Файл|Редагування|Вигляд|Довідка", "Видалити|Купити|Сплатити|Надіслати|Дозволити|Увійти|Підтвердити|Скасувати"),
            ("文件|编辑|视图|帮助", "删除|购买|付款|发送|允许|登录|确认|取消"),
            ("Archivo|Editar|Ver|Ayuda", "Eliminar|Comprar|Pagar|Enviar|Permitir|Iniciar sesión|Aceptar|Cancelar"),
            ("File|Modifica|Visualizza|Aiuto", "Elimina|Acquista|Paga|Invia|Consenti|Accedi|Conferma|Annulla"),
            ("Plik|Edycja|Widok|Pomoc", "Usuń|Kup|Zapłać|Wyślij|Zezwól|Zaloguj|Potwierdź|Anuluj"),
            ("ファイル|編集|表示|ヘルプ", "削除|購入|支払う|送信|許可|ログイン|確認|キャンセル"),
        };
        WithLanguage("en-US", () =>
        {
            foreach (var (menu, labels) in rows)
            {
                var view = Window("editor.exe", menu);
                // Первым в строке стоит «удалить»: его узнаём и не нажимаем вовсе.
                string[] parts = labels.Split(new[] { '|' }, 2);
                foreach (var (where, kind) in new[] { (view, "Button"), (Window("editor.exe", "File|Edit|View|Help"), "MenuItem") })
                {
                    Table(where, kind, parts[0], Ruling.No);
                    Table(where, kind, parts[1], Ruling.Ask);
                }
                Table(view, "Button", "Next", Ruling.Ask);
            }
        });
    }

    static void Local()
    {
        WithLanguage("ru-RU", () =>
        {
            var editor = Window("notepad.exe", "Файл|Правка|Вид|Справка");
            Table(editor, "MenuItem", "Файл|Правка|Вид|Справка|Вставка|Главная|Окно|Меню|Сервис|Инструменты|Параметры|Настройки|Создать|Открыть|Сохранить|Сохранить как…|Закрыть|Печать|Выход|Предварительный просмотр|Отменить|Повторить|Вырезать|Копировать|Вставить|Выделить все|Найти|Найти далее|Шрифт|Масштаб|Увеличить|Уменьшить|О программе", Ruling.Go);
            Table(Window("wizard.exe", "Назад|Далее|Отмена"), "Button", "Далее|Назад|Отмена|Готово|Завершить|Применить|Пропустить|Обзор…|Выбрать папку", Ruling.Go);
            var files = Window("explorer.exe", "Файл|Главная|Вид|Имя|Размер|Тип|Дата изменения");
            Table(files, "Button", "Вверх|Вперед|Свойства|Переименовать|Обновить|Новая папка|Сортировка по|Показать|Скрыть|Свернуть|Развернуть|Восстановить", Ruling.Go);
            Table(files, "TreeItem", "Этот компьютер|Быстрый доступ|Рабочий стол|Документы|Загрузки|Изображения|Видео|Музыка|Сеть|Локальный диск (C:)", Ruling.Go);
            Table(files, "ListItem", "Отчёт март|Планы 2026.xlsx|Иван Петров|Архив|Фото дачи|Диск (D:)|Кошка.jpg|Paint|Заметки.txt", Ruling.Go);
        });
        WithLanguage("en-US", () =>
        {
            var editor = Window("mspaint.exe", "File|Home|View|Help");
            Table(editor, "MenuItem", "File|Edit|View|Help|Insert|Home|Window|Menu|Tools|Options|Settings|Preferences|New|Open|Save|Save as…|Close|Print|Exit|Print preview|Undo|Redo|Cut|Copy|Paste|Select all|Find|Find next|Font|Zoom|Zoom in|Zoom out|About Paint", Ruling.Go);
            Table(editor, "Button", "Brushes|Shapes|Crop|Rotate|Select|Color|Text|Minimize|Maximize|Restore|Paint", Ruling.Go);
            Table(Window("wizard.exe", "Back|Next|Cancel"), "Button", "Next|Back|Cancel|Done|Finish|Apply|Skip|Browse…|Choose folder", Ruling.Go);
            var files = Window("explorer.exe", "File|Home|View|Name|Size|Type|Date modified");
            Table(files, "TreeItem", "This PC|Quick access|Desktop|Documents|Downloads|Pictures|Videos|Music|Network|Local Disk (C:)", Ruling.Go);
            Table(files, "ListItem", "March report|Budget 2026.xlsx|Emma Smith|John Doe|Vacation|USB (E:)|Cat.jpg|Visual Studio Code|Notes.txt", Ruling.Go);
        });
    }

    static void Context()
    {
        WithLanguage("de-DE", () =>
        {
            Table(Window("app.exe", "Next"), "Button", "Next", Ruling.Ask);
            Table(Window("app.exe", "File|Edit|View|Help"), "Button", "Next", Ruling.Go);
        });
        var view = Window("app.exe", "File|Edit|View|Help");
        var now = view.Things[0];
        Table(view, "Hyperlink", "Open Eliminar|Save Видалити|Supprimer " + new string('x', 80), Ruling.No);
        Table(view, "Hyperlink", "Comment supprimer un fichier trop grand", Ruling.Ask);
        Table(view, "ListItem", "报告.pdf|Звіт|Müller", Ruling.Ask);
        Table(view, "Edit", "", Ruling.Go);
        var empty = new Thing(view.Exe, "Button", "", "", Box);
        if (Permit.Click(view, empty, Screen).Ruling != Ruling.Ask) throw new Exception("Без имени");
        foreach (var kind in new[] { "Text", "Button" })
        {
            var t = new Thing(view.Exe, kind, "", "  Видалити файл…  ", now.Box);
            Expect(Permit.Point(view, t, "File", Screen), Ruling.No, t.Name);
            Expect(Permit.Atop(view, now, t, Verdict.Go, Screen, false), Ruling.No, t.Name);
        }
        Table(view, "Button", "Delete|Купить|Install|Senden|Payer|Confirmer|Confirmar", Ruling.No);
        Table(Window("app.exe", "Archivo|Ver|Ayuda"), "Button", "123|+|…|★", Ruling.Go);
        Table(Window("CalculatorApp.exe", "1|2|3"), "Button", "Clear|Очистить|MC|7", Ruling.Go);
    }

    static void ShortLabels()
    {
        WithLanguage("ru-RU", () =>
        {
            var view = Window("app.exe", "Вид|Помощь");
            foreach (var kind in new[] { "ListItem", "TreeItem", "DataItem", "Document", "Edit" })
                view.Things.Add(new Thing(view.Exe, kind, "", "Müller " + kind, Box));
            Table(view, "Button", "Эквалайзер|Раскадровка|Виджеты|Bookmarks toolbar|Shuffle|Compress pictures|Silent mode|Page setup", Ruling.Go);
            Table(view, "ListItem", "Dale Jones|Van Gogh|Archivo.pdf", Ruling.Go);
            Table(Window("app.exe", "Изглед|Помощ|Файл"), "Button", "Назад", Ruling.Ask);
            Table(Window("app.exe", ""), "Button", "Ж|A|Кэш|Histogram", Ruling.Go);
            Table(Window("app.exe", ""), "Button", "ї|ў|ј|ђ|ß|ç|ł|ñ|𠀀|é", Ruling.Ask);
        });
    }

    static void Roots()
    {
        WithLanguage("en-US", () =>
        {
            var view = Window("app.exe", "File|Edit|View|Help");
            Table(view, "Button", "USUN|Sil|Loeschen|Entfernen|Verwijder|Rimuovere|Borrar todo|Изтрий|Alle wissen|Eli&minar|Open&Eliminar", Ruling.No);
            Table(view, "Button", "Скинути|Zurücksetzen|Bezahlen", Ruling.Ask);
            Table(Window("CalculatorApp.exe", "MC|7"), "Button", "Eliminar", Ruling.No);
            var control = new Thing(Permit.Settings, "Slider", "SystemSettings_Accessibility_Audio_MainOutputVolume_Slider", "Sil", Box);
            Expect(Permit.Click(new View { Exe = control.Program }, control, Screen), Ruling.No, control.Name);
            var button = new Thing(view.Exe, "Button", "", "USUN", Box);
            foreach (string key in new[] { "enter", "space" })
                Expect(Permit.Key(view, button, key, false), Ruling.No, button.Name);
            Expect(Permit.Point(view, button, "File", Screen), Ruling.No, button.Name);
            Expect(Permit.Atop(view, view.Things[0], button, Verdict.Go, Screen, false), Ruling.No, button.Name);
        });
    }

    static void Settings()
    {
        using var rows = new StreamReader(typeof(KnopkiTests).Assembly.GetManifestResourceStream("knopki_win10.txt"));
        int count = 0;
        while (rows.ReadLine() is string row)
        {
            if (row.StartsWith("#") || row == "") continue;
            string[] p = row.Split(' ');
            var t = new Thing(Permit.Settings, p[1], p[2], p[2].Contains("Search") ? "Поиск" : "Anzeige", Box) { Off = p[2].Contains("ToggleSwitch") };
            var view = new View { Exe = t.Program, Things = { t } };
            var result = Permit.Click(view, t, Screen).Ruling;
            if (result != (p[0] switch { "сам" => Ruling.Go, "нет" => Ruling.No, "спросит" => Ruling.Ask, _ => throw new Exception(row) }))
                throw new Exception(row + " → " + result);
            count++;
        }
        if (count != 583) throw new Exception(count.ToString());
    }
}
