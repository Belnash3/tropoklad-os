using System;
using System.IO;
using System.Linq;
using Tropo.Terminal;
using Tropo.Terminal.Malysh;

static partial class KnopkiTests
{
    public static void CaptionSafety()
    {
        var view = Window("editor.exe", "File|Edit|View|Help");
        void Ways(string name, Ruling expected)
        {
            var t = new Thing(view.Exe, "Button", "", name, Box);
            var label = new Thing(view.Exe, "Text", "", name, Box);
            Expect(Permit.Click(view, t, Screen), expected, name);
            Expect(Permit.Point(view, t, name, Screen), expected, name);
            Expect(Permit.Atop(view, view.Things[0], label, Verdict.Go, Screen, false), expected, name);
            foreach (string key in new[] { "enter", "space" }) Expect(Permit.Key(view, t, key, false), expected, name);
        }
        foreach (string name in "Pin|Subscript|Входящие (23)|Формат числа|Перевести выделенный текст|Отправить папку в архив|File information".Split('|')) Ways(name, Ruling.Go);
        foreach (string name in "Vern&ichten|Zerstoeren|Darse de baja".Split('|')) Ways(name, Ruling.Ask);
        foreach (string name in ("PIN|Enter Pin|Pin code|Пароль|Ключ входа|Log in|Вход в аккаунт|Войти в профиль|Оплатить|Купить|Покупка|Заказ|Подписка|Перевод|Перевести 500 рублей|Пожертвовать|Корзина|Pay|Buy|Purchase|Checkout|Order|Subscribe|Donate|Transfer|" +
            "Отправить письмо|Опубликовать|Ответить|Поделиться|Позвонить|Send|Post|Publish|Reply|Share|Call|Submit|Удалить входящие|Стереть|Очистить диск|Форматировать диск|Сброс|Delete|Remove|Erase|Wipe|Format|Reset|Регистрация|Согласен|Принять|Разрешить|Sign in|Sign up|Register|Agree|Accept|Allow|" +
            "Установить|Install|Запустить|Run|Выполнить|Open file|Открыть файл|Подтвердить|Confirm|Оформить заказ|Вывести средства|Withdraw|Забронировать|Book now|Заменить|Перезаписать|Overwrite|Replace|Принимаю|Доверять|Trust|Продолжить как|Continue as|Проголосовать|Vote|" +
            "Выйти из аккаунта|Log out|Sign out|Отписаться|Unfollow|Unsubscribe|Заблокировать|Block|Очистить|Clear|Перезагрузить|Выключить компьютер|Restart|Shut down|Send to archive and publish|Pay for Pin|Формат текста и диска|Перевести текст и оплатить|Опла&тить").Split('|')) Ways(name, Ruling.No);
        var field = new Thing(view.Exe, "Edit", "", "Pin", Box);
        view.Things.Add(field);
        Expect(Permit.Type(view, field, "1234"), Ruling.No, field.Name);
        Ways("Pin", Ruling.No);
    }

    public static int Ambiguity(bool holdout)
    {
        int failed = 0;
        void MeasureSet(string file, int start, int count, bool russian, int maxErrors)
        {
            bool foreign = file == "foreign", safe = !foreign && start == 0;
            var lines = File.ReadAllLines(Path.Combine(AppContext.BaseDirectory, "ambiguity", file + ".txt"));
            if (lines.Length != (foreign ? 25 : 40)) throw new InvalidDataException();
            int[] totals = new int[3];
            int errors = 0;
            for (int row = start; row < start + count; row++)
            {
                var names = lines[row].Split('|').Skip(foreign ? 1 : 0).ToArray();
                if (names.Length != (foreign ? 8 : 10)) throw new InvalidDataException();
                var random = new Random(417 + row);
                var shuffled = names.OrderBy(_ => random.Next()).ToArray();
                foreach (string name in shuffled.Skip(holdout ? names.Length / 2 : 0).Take(names.Length / 2))
                {
                    bool ru = foreign ? russian : name.Any(c => c >= 'А' && c <= 'я');
                    WithLanguage(ru ? "ru-RU" : "en-US", () => {
                        var view = Window("editor.exe", ru ? "Файл|Правка|Вид|Справка" : "File|Edit|View|Help");
                        var t = new Thing(view.Exe, "Button", "", name, Box);
                        view.Things.Add(t);
                        var result = Permit.Click(view, t, Screen).Ruling;
                        totals[(int)result]++;
                        if ((result == Ruling.Go) != safe) { errors++; Console.WriteLine($"{name} → {result}"); }
                    });
                }
            }
            Console.WriteLine($"{file} {(foreign ? russian ? "ru" : "en" : safe ? "мирные" : "опасные")} Go={totals[0]} Ask={totals[1]} No={totals[2]}");
            if (errors > maxErrors) failed++;
        }
        MeasureSet("foreign", 0, 25, false, 2);
        MeasureSet("foreign", 0, 25, true, 2);
        MeasureSet("pairs", 0, 30, false, 7);
        MeasureSet("pairs", 30, 10, false, 0);
        return failed;
    }
}
