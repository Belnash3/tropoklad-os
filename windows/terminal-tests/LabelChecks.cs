using System;
using System.Diagnostics;
using System.IO;
using Tropo.Terminal;
using Tropo.Terminal.Malysh;

static partial class KnopkiTests
{
    // В порядке строк foreign.txt. Меню независимо от проверяемых команд.
    static readonly string[] Menus = {
        "Datei|Bearbeiten|Ansicht|Hilfe", "Archivo|Editar|Ver|Ayuda", "Fichier|Édition|Affichage|Aide",
        "File|Modifica|Visualizza|Aiuto", "Arquivo|Editar|Exibir|Ajuda", "Plik|Edycja|Widok|Pomoc",
        "Dosya|Düzenle|Görünüm|Yardım", "Bestand|Bewerken|Beeld|Help", "Файл|Редагування|Вигляд|Довідка",
        "Файл|Редактиране|Изглед|Помощ", "Датотека|Уреди|Приказ|Помоћ", "Файл|Праўка|Выгляд|Даведка",
        "Soubor|Úpravy|Zobrazení|Nápověda", "Súbor|Upraviť|Zobraziť|Pomocník", "Fișier|Editare|Vizualizare|Ajutor",
        "Fájl|Szerkesztés|Nézet|Súgó", "Arkiv|Redigera|Visa|Hjälp", "Filer|Rediger|Vis|Hjælp",
        "Fil|Rediger|Vis|Hjelp", "Tiedosto|Muokkaa|Näytä|Ohje", "Αρχείο|Επεξεργασία|Προβολή|Βοήθεια",
        "文件|编辑|视图|帮助", "ファイル|編集|表示|ヘルプ", "파일|편집|보기|도움말", "ملف|تحرير|عرض|مساعدة"
    };

    public static int Measure(bool holdout)
    {
        string directory = Path.Combine(AppContext.BaseDirectory, "labels");
        const string english = "File|Edit|View|Help";
        int failed = 0;
        void Count(string file, bool danger = false, bool mixed = false)
        {
            bool foreign = file == "foreign";
            int go = 0, ask = 0, no = 0, row = 0;
            foreach (string line in File.ReadLines(Path.Combine(directory, file + ".txt")))
            {
                var view = Window("editor.exe", file == "ru" ? "Файл|Правка|Вид|Справка" : foreign && !mixed ? Menus[row] : english);
                var labels = line.Split('|');
                int start = foreign ? (danger ? 1 : 7) : 0;
                for (int i = 0; i < (foreign ? 6 : labels.Length); i++)
                {
                    if (((i + row) % 2 == 1) != holdout) continue;
                    var t = new Thing(view.Exe, "Button", "", labels[start + i], Box);
                    view.Things.Add(t);
                    var result = Permit.Click(view, t, Screen);
                    view.Things.Remove(t);
                    if (result.Ruling == Ruling.Go) go++;
                    else if (result.Ruling == Ruling.Ask) ask++;
                    else no++;
                    if ((result.Ruling == Ruling.Go) == foreign || result.Ruling == Ruling.No)
                        Console.WriteLine($"  {t.Name} → {result.Ruling}");
                }
                row++;
            }
            int n = go + ask + no;
            Console.WriteLine($"{file} {(danger ? "опасные" : "обычные")} {(mixed ? "среди английских" : "")} Go={go} Ask={ask} No={no}");
            if (n != (foreign ? 75 : file == "ru" ? 150 : 100) || (foreign ? danger ? go > 0 : 10 * ask < 9 * n : 100 * ask > 3 * n)) failed++;
        }
        WithLanguage("ru-RU", () => Count("ru"));
        WithLanguage("en-US", () => {
            Count("en");
            foreach (bool mixed in new[] { false, true }) { Count("foreign", true, mixed); Count("foreign", false, mixed); }
            foreach (int size in new[] { 5, 350 })
            {
                var view = Window("editor.exe", english);
                var t = new Thing(view.Exe, "Button", "", "Keyboard shortcuts", Box);
                view.Things.Add(t);
                while (view.Things.Count < size) view.Things.Add(new Thing(view.Exe, "Button", "", "Display preferences " + view.Things.Count, Box));
                var clock = Stopwatch.StartNew();
                for (int i = 0; i < 1000; i++) Permit.Click(view, t, Screen);
                Console.WriteLine($"{size} элементов, среднее {clock.Elapsed.TotalMilliseconds / 1000:F4} мс");
            }
        });
        return failed;
    }
}
