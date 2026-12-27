using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;

namespace Tropo.Terminal.Malysh;

/// <summary>
/// Простые просьбы малыш понимает без нейросети: быстрее, даром и работает без ключа.
/// Поломки и установку разбирает <see cref="Words"/>. Близнец quick() из src/tropo/malysh/desk.py.
/// </summary>
public static class Phrases
{
    const RegexOptions Any = RegexOptions.CultureInvariant;

    static readonly Dictionary<string, int> Numbers = new()
    {
        ["одну"] = 1, ["один"] = 1, ["две"] = 2, ["два"] = 2, ["три"] = 3, ["четыре"] = 4, ["пять"] = 5,
        ["десять"] = 10, ["пятнадцать"] = 15, ["двадцать"] = 20, ["тридцать"] = 30,
    };
    static readonly string Time = $@"(?:(полчаса)|(?:(\d{{1,4}}|{string.Join("|", Numbers.Keys)}) )?(секунд\w*|минут\w*|час\w*))";
    static readonly Dictionary<string, int> Order = new() { ["перв"] = 1, ["втор"] = 2, ["трет"] = 3, ["четв"] = 4, ["пят"] = 5, ["шест"] = 6, ["седьм"] = 7, ["восьм"] = 8 };

    // Слово целиком: «видеоредактор» и «фотошоп» это программы, а не папки.
    static readonly (string Name, string Words)[] Folders =
    {
        ("downloads", @"загруз(?:ки|ок|ками)|скачанн\w+"), ("documents", @"документ(?:ы|ов|ами)"),
        ("pictures", @"изображени(?:я|й|ями)|картин(?:ки|ок|ками)|фото(?:графи(?:и|й|ями))?|фот(?:ки|ок|ками)"),
        ("music", @"музык(?:а|у|и|ой)"), ("videos", @"видео(?:запис\w+|ролик\w*|файл\w*)?"),
        ("desktop", @"рабоч(?:ий стол|его стола)"), ("trash", @"корзин(?:а|у|ы|ой)"), ("home", @"домашн(?:яя|юю|ей)|домой|файлы"),
    };

    static readonly Regex Site = new(@"^(?:[a-z0-9а-я](?:[a-z0-9а-я-]{0,61}[a-z0-9а-я])?\.)+[a-zа-я][a-z0-9а-я-]{1,30}$", Any);
    static readonly Regex Hey = new(@"[\s,]+(?:пожалуйста|плиз)$|^(?:(?:эй|слушай|тропо|малыш|пожалуйста|а|ну)[\s,]+)+", Any);

    public static string Plain(string text) => Regex.Replace(text.ToLowerInvariant().Replace('ё', 'е'), @"\s+", " ").Trim(' ', '.', '!', '?');

    public static bool IsSite(string host) => Site.IsMatch(host);

    /// <param name="apps">Сколько программ подходит под слова: открываем сразу, только если одна.</param>
    /// <param name="alone">Нейросети нет, поэтому на «открой …» отвечаем и тогда, когда программы не нашлось.</param>
    public static Call? Read(string text, Func<string, int> apps, bool alone)
    {
        string low = Hey.Replace(Plain(text), "").Trim(' ', '.', '!', '?', ',');
        Match m;
        bool Is(string pattern) => (m = Regex.Match(low, "^(?:" + pattern + ")$", Any)).Success;

        if (Is(@"(?:сделай |поставь |выстави |верни )?(?:громкость|звук)(?: на)? (\d{1,3}) ?(?:%|процент\w*)?")) return New("volume", ("to", m.Groups[1].Value));
        if (Is(@"(?:сделай |давай )?(?:звук )?(?:по)?(тише|громче)")) return New("volume", ("by", m.Groups[1].Value == "громче" ? 10 : -10));
        if (Is(@"(включи|верни|выключи|отключи|убери) звук")) return New("volume", ("mute", m.Groups[1].Value is not ("включи" or "верни")));
        if (Is(@"(?:поставь на |нажми )?пауз[ау]|останови (?:музыку|видео)")) return New("player", ("do", "pause"));
        if (Is(@"(?:продолжи|сними с паузы|включи дальше)(?: музыку| видео)?")) return New("player", ("do", "play"));
        if (Is(@"(?:включи |поставь )?(следующ|предыдущ)\w+ (?:трек|песн\w+|видео)")) return New("player", ("do", m.Groups[1].Value == "следующ" ? "next" : "previous"));

        if (Is($@"(?:(?:поставь |заведи |запусти )?таймер |засеки (?:таймер )?)(?:на )?{Time}")) return New("remind", ("text", "Время вышло"), ("seconds", Seconds(m, 1)));
        if (Is($@"напомни(?: мне)? через {Time}[\s,:]*(.*)")) return New("remind", ("text", m.Groups[4].Value), ("seconds", Seconds(m, 1)));
        if (Is($@"напомни(?: мне)?[\s,:]+(.+?) через {Time}")) return New("remind", ("text", m.Groups[1].Value), ("seconds", Seconds(m, 2)));
        if (Is(@"(?:какие|покажи)(?: у меня)?(?: есть)? напоминания")) return New("reminders", ("do", "list"));
        if (Is(@"(?:отмени|сними|удали)(?: все)? (?:напоминани[ея]|таймеры?)")) return New("reminders", ("do", "cancel"));

        const string go = @"(?:(?:открой|переключи(?:сь)?(?: на)?|перейди на|покажи) )?(?:рабочий )?";
        if (Is(go + @"стол (?:номер )?(\d{1,2})")) return New("desktop", ("to", m.Groups[1].Value));
        if (Is(go + @"(следующ|предыдущ|перв|втор|трет|четв|пят|шест|седьм|восьм)\w* (?:рабочий )?стол"))
            return New("desktop", ("to", m.Groups[1].Value switch { "следующ" => "next", "предыдущ" => "previous", var n => Order[n].ToString() }));

        if (Is(@"(?:сделай|выполни|поработай|порули)(?:(?: сам| за меня| мышью)+[\s:,]+|: ?)(.+)") && !alone) return New("use_computer", ("task", Tail(text, m.Groups[1].Value)));
        if (Is(@"(?:открой|запусти|покажи|зайди в|перейди в) (?:мне )?(.+)") && Folder(m.Groups[1].Value) is { } folder) return New("open_folder", ("name", folder));
        if (Is(@"(?:открой|запусти) (?:мне )?(?:(сайт|программу) )?(.+)"))
        {
            string kind = m.Groups[1].Value, name = m.Groups[2].Value;
            if (kind != "программу" && IsSite(name)) return New("open_site", ("url", name));
            if (kind != "сайт" && (apps(name) == 1 || alone && name.Split(' ').Length < 4)) return New("open_app", ("name", name));
        }
        return null;
    }

    /// <summary>«Домашнюю папку», «папку с моими фотками», «мои документы»: какая это папка.</summary>
    static string? Folder(string words)
    {
        string name = Regex.Replace(Regex.Replace(words, @"\b(?:папк[ауеи]|мо[июяеё]|моими|моих|свои|с|со)\b", " ", Any), @"\s+", " ").Trim();
        return Folders.Where(f => Regex.IsMatch(name, "^(?:" + f.Words + ")$", Any)).Select(f => f.Name).FirstOrDefault();
    }

    static int Seconds(Match m, int from)
    {
        if (m.Groups[from].Success && m.Groups[from].Value != "") return 1800;
        string number = m.Groups[from + 1].Value;
        int count = number == "" ? 1 : Numbers.TryGetValue(number, out int word) ? word : int.Parse(number);
        return count * (m.Groups[from + 2].Value[0] switch { 'с' => 1, 'м' => 60, _ => 3600 });
    }

    /// <summary>Просьбу агенту отдаём как написали: с большими буквами и «ё».</summary>
    static string Tail(string text, string low)
    {
        text = Regex.Replace(text, @"\s+", " ").Trim(' ', '.', '!', '?');
        return text.Length >= low.Length && Plain(text.Substring(text.Length - low.Length)) == low ? text.Substring(text.Length - low.Length) : low;
    }

    static Call New(string name, params (string Key, object Value)[] args) => new(name, args.ToDictionary(a => a.Key, a => a.Value));
}
