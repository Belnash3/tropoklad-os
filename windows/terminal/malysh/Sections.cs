using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Text;
using System.Text.RegularExpressions;
using System.Xml;
using System.Xml.Linq;

namespace Tropo.Terminal.Malysh;

/// <summary>Страница в настройках Windows. Адрес берём только из своего списка, нейросеть его не пишет.</summary>
public sealed class Section
{
    public Section(string address, string name, string[] words, bool grave)
    {
        Address = address;
        Name = name;
        Words = words;
        Grave = grave;
    }

    public string Address { get; }
    public string Name { get; }
    public string[] Words { get; }
    /// <summary>Безопасность, обновления, доступы, учётные записи: малыш только показывает.</summary>
    public bool Grave { get; }
}

/// <summary>Список страниц из nastrojki.txt и поиск по словам человека.</summary>
public static class Sections
{
    static readonly Lazy<List<Section>> List = new(() =>
    {
        using Stream stream = typeof(Sections).Assembly.GetManifestResourceStream("nastrojki.txt") ?? throw new TropoException("В программе не хватает списка настроек.");
        using var reader = new StreamReader(stream, Encoding.UTF8);
        return reader.ReadToEnd().Split('\n').Select(l => l.Trim()).Where(l => l != "" && l[0] != '#').Select(l => l.Split('|').Select(p => p.Trim()).ToArray())
            .Select(p => new Section(p[0], p[1], p[2].Split(',').Select(w => w.Trim()).ToArray(), p.Length > 3)).ToList();
    });

    public static IReadOnlyList<Section> All => List.Value;

    /// <summary>Обычные страницы одной строкой: если по словам не нашлось, нейросеть выберет отсюда.</summary>
    public static string Common => string.Join(", ", All.Where(s => Fits(s.Address, Build)).Where(s => s.Address.IndexOf('-') < 0 ? !Regex.IsMatch(s.Address, "^(?:quietmoments|deviceusage|controlcenter|appsforwebsites)") : Often.Contains(s.Address)).Select(s => s.Name).Distinct());

    static readonly HashSet<string> Often = new() { "personalization-background", "personalization-colors", "personalization-start", "network-wifi", "network-status", "network-airplanemode", "network-mobilehotspot", "devices-touchpad", "easeofaccess-display", "easeofaccess-mousepointer", "gaming-gamemode" };

    /// <summary>Страницы, которых нет в Windows 10. При равном совпадении выбираем общую страницу.</summary>
    static readonly HashSet<string> Only11 = new()
    {
        "camera", "devices-touch", "easeofaccess-hearingaids", "easeofaccess-visualeffects",
        "family-group", "network-advancedsettings", "personalization-textinput-copilot-hardwarekey",
        "personalization-lighting", "personalization-textinput", "personalization-touchkeyboard",
        "mobile-devices", "sound-defaultinputproperties", "sound-defaultoutputproperties",
        "energyrecommendations", "presence", "storagerecommendations"
    };

    internal static int Build = Environment.OSVersion.Version.Build;

    /// <summary>Есть ли страница в этой Windows. Чего нет, того не предлагаем: вместо неё открылась бы главная.</summary>
    internal static bool Fits(string address, int build) => address switch
    {
        "tabletmode" => build < 22000,
        "energyrecommendations" or "presence" => build >= 22624,
        "easeofaccess-hearingaids" => build >= 26100,
        _ => build >= 22000 || !Only11.Contains(address),
    };

    /// <summary>В Windows 11 этот адрес открывает общую страницу, до нужной ещё одно нажатие.</summary>
    internal static string Inside(string address, int build) => address == "display-advanced" && build >= 22000 ? "Расширенный дисплей" : "";

    /// <summary>То же, что Find, но только из страниц этой Windows. Лучшей здесь нет: остальные годятся лишь на выбор.</summary>
    internal static List<Section> Here(string wish, out bool sure)
    {
        List<Section> found = Find(wish, out sure), here = found.Where(s => Fits(s.Address, Build)).ToList();
        sure &= here.Count == found.Count;
        return here;
    }

    /// <summary>Страница и её слова, разобранные один раз.</summary>
    sealed class Entry
    {
        public Entry(Section page)
        {
            (Page, Plain, Words, Name, Pairs, All) = (page, Phrases.Plain(page.Name), new(page.Words.Select(Phrases.Plain)), Stems(page.Name), page.Words.Select(Stems).ToArray(), new(page.Words.SelectMany(Stems)));
            NewOnly = Only11.Contains(page.Address);
            // «Звук», «Мышь» и «Речь» есть и в специальных возможностях: обычная страница нужна чаще.
            Factor = Regex.IsMatch(page.Address, "^(?:easeofaccess|privacy|regionlanguage-)") ? 0.85 : 1;
        }

        public readonly Section Page;
        public readonly bool NewOnly;
        public readonly double Factor;
        public readonly string Plain;
        public readonly HashSet<string> Words, All;
        public readonly string[] Name;
        public readonly string[][] Pairs;
    }

    static readonly Lazy<List<Entry>> Index = new(() => All.Select(s => new Entry(s)).ToList());

    sealed class PhrasePage
    {
        public readonly Dictionary<string, int> Counts = new(StringComparer.Ordinal);
        public readonly List<HashSet<string>> Samples = new();
        public readonly HashSet<string> Texts = new(StringComparer.Ordinal);
    }

    static readonly Lazy<Dictionary<string, PhrasePage>> PhraseIndex = new(LoadPhraseIndex);

    static Dictionary<string, PhrasePage> LoadPhraseIndex()
    {
        try
        {
            using Stream? stream = typeof(Sections).Assembly.GetManifestResourceStream("nastrojki_frazy.json");
            if (stream == null) return new();

            using var reader = JsonReaderWriterFactory.CreateJsonReader(stream, new XmlDictionaryReaderQuotas());
            XElement? root = XDocument.Load(reader).Root;
            if (root?.Attribute("type")?.Value != "object") return new();

            var index = new Dictionary<string, PhrasePage>(StringComparer.Ordinal);
            foreach (XElement page in root.Elements())
            {
                string address = page.Attribute("item")?.Value ?? page.Name.LocalName;
                if (page.Attribute("type")?.Value != "array" || index.ContainsKey(address)) return new();

                var samplePage = new PhrasePage();
                foreach (XElement phrase in page.Elements())
                {
                    if (phrase.Attribute("type")?.Value != "string") return new();
                    string text = Phrases.Plain(phrase.Value);
                    var sample = new HashSet<string>(Stems(text), StringComparer.Ordinal);
                    samplePage.Texts.Add(text);
                    samplePage.Samples.Add(sample);
                    foreach (string word in sample)
                    {
                        samplePage.Counts.TryGetValue(word, out int hits);
                        samplePage.Counts[word] = hits + 1;
                    }
                }
                index.Add(address, samplePage);
            }
            return index;
        }
        catch (Exception ex) when (ex is IOException or XmlException or SerializationException or ArgumentException or InvalidOperationException or FormatException)
        {
            return new();
        }
    }

    /// <summary>Уверен и одна: точно она. Иначе пусть выберет нейросеть. Ничего: пусто.</summary>
    public static List<Section> Find(string wish, out bool sure) => Find(wish, out sure, usePhrases: true);

    public static List<Section> Find(string wish, out bool sure, bool usePhrases)
    {
        sure = false;
        string want = Phrases.Plain(wish);
        var words = Stems(want).GroupBy(Mend).ToArray();
        string[] stems = words.Select(g => g.Key).ToArray();
        if (stems.Length == 0) return new();
        double all = stems.Sum(Weight);
        // Сохраняем целые слова: одинаковое начало ещё не значит одинаковое название.
        string phrase = Regex.Replace(want, @"^(?:(?:как|где|мне|можно|хочу|нужно|надо|пожалуйста|открой|открыть|покажи|показать)\s+)+|\s+пожалуйста$", "");
        // Сначала ищем просьбу вместе с действием. «Проверь микрофон» и «микрофон» ведут на разные страницы.
        phrase = Regex.Replace(phrase, @"^(настрой|проверь|подключи|включи|выключи|отключи)\s+(?:(?:мне|пожалуйста)\s+)*", m =>
            (m.Groups[1].Value switch
            {
                "настрой" => "настроить",
                "проверь" => "проверить",
                _ => m.Groups[1].Value + "ть"
            }) + " ");
        // Если просят изменить размер, нельзя терять это действие вместе со служебными словами.
        if (stems.Length == 1 && Regex.IsMatch(want, @"\b(?:увеличь|увеличить|уменьши|уменьшить|больше|меньше|побольше|поменьше)\b"))
        {
            if (stems[0] == "шрифт") phrase = "размер шрифта";
            if (stems[0] == "текст") phrase = "размер текста";
        }
        string subject = string.Join(" ", Regex.Matches(want, @"[\w+-]+").Cast<Match>()
            .Select(m => m.Value).Where(w => !EmptyWords.Contains(w)));
        var phrases = usePhrases ? PhraseIndex.Value : null;
        var scored = Index.Value.Select(e =>
        {
            PhrasePage? samples = null;
            if (phrases != null) phrases.TryGetValue(e.Page.Address, out samples);
            return (Entry: e, Mark: Mark(e, want, phrase, subject, stems, all, words, samples));
        }).ToList();
        var matches = scored.Select(m => (m.Entry, Score: m.Mark.WithPhrases))
            .Where(m => m.Score > 0).ToList();
        if (matches.Count == 0) return new();

        var original = scored.Select(m => (m.Entry, Score: m.Mark.Original))
            .Where(m => m.Score > 0).ToList();
        var exact = new HashSet<Entry>(original.Where(m => m.Score >= ExactHint).Select(m => m.Entry));

        IEnumerable<Section> OrderedChoices(List<(Entry Entry, double Score)> candidates) =>
            candidates.OrderByDescending(m => exact.Contains(m.Entry)).ThenByDescending(m => m.Score)
                .ThenBy(m => m.Entry.NewOnly).ThenByDescending(m => m.Entry.Factor)
                .Select(m => m.Entry.Page);
        List<Section> Choices() => OrderedChoices(matches).Take(8).ToList();

        // У хот-спота есть подсказки «пароль хотспота» и «раздать вайфай».
        // Вместе они не означают, что человек просит пароль именно от хот-спота.
        bool UnclearNetworkPassword(Section first) => stems.Contains(Stem("пароль"))
            && (stems.Contains(Stem("вайфай")) || stems.Contains(Stem("сеть")))
            && !(first.Address == "network-mobilehotspot"
                && Regex.IsMatch(want, @"\b(?:хот[ -]?спот(?:а|у|е|ом)?|hot[ -]?spot|точк(?:а|и|у|е|ой)\s+доступа)\b"));

        // «Хочу фон, а не тёмную тему»: самое точное совпадение может быть как раз отказом.
        bool refusal = Regex.IsMatch(want, @"\bа\s+не\b|\bне\b.*\bа\b");
        bool CanOpen(List<(Section Section, double Mark)> marks) =>
            !refusal && marks.Count > 0 && marks[0].Mark >= Sure && !UnclearNetworkPassword(marks[0].Section);

        var oldMarks = Rank(original);
        List<Section>? oldNear = CanOpen(oldMarks) ? Leaders(oldMarks) : null;
        if (scored.All(m => m.Mark.Original == m.Mark.WithPhrases))
        {
            sure = oldNear != null;
            return oldNear ?? Choices();
        }

        // Целые названия и подсказки из списка сохраняют прежний порядок.
        // По одному слову фразы могут добавить варианты, сохраняя уже найденные.
        if (exact.Count > 0 || stems.Length == 1)
        {
            if (oldNear != null)
            {
                sure = true;
                return oldNear;
            }
            return stems.Length == 1
                ? OrderedChoices(original).Concat(OrderedChoices(matches)).Distinct().Take(8).ToList()
                : Choices();
        }

        if (refusal || oldMarks.Count > 0 && UnclearNetworkPassword(oldMarks[0].Section)) return Choices();
        var boosted = Rank(matches);
        if (UnclearNetworkPassword(boosted[0].Section)) return Choices();

        var confirmed = Rank(scored.Select(m => (m.Entry, Score: m.Mark.ForConfidence))
            .Where(m => m.Score > 0).ToList());
        if (!CanOpen(confirmed)) return Choices();
        List<Section> near = Leaders(confirmed);
        if (near.Count != 1) return Choices();

        Section winner = near[0];
        if (oldNear != null && oldNear.Count == 1)
        {
            // Если слова, найденные вместе, меняют прежний выбор, оставляем варианты.
            sure = oldNear[0] == winner;
        }
        else if (CanOpen(boosted))
        {
            List<Section> boostedNear = Leaders(boosted);
            var mark = scored.First(m => m.Entry.Page == winner).Mark;
            bool amongOldLeaders = oldMarks.Any(m => m.Section == winner && m.Mark >= oldMarks[0].Mark * 0.97);
            bool uniqueExample = mark.Original > 0 && mark.ExactPhrase
                && scored.Count(m => m.Mark.ExactPhrase) == 1;
            sure = boostedNear.Count == 1 && boostedNear[0] == winner
                && mark.ForConfidence > mark.Original && (amongOldLeaders || uniqueExample);
        }
        return sure ? near : Choices();
    }

    static List<(Section Section, double Mark)> Rank(List<(Entry Entry, double Score)> matches)
    {
        // При равном совпадении предпочитаем страницу для обеих версий Windows.
        // Сравниваем до поправки на раздел, иначе «Камеры» обойдут «Камеру».
        var commonScores = new HashSet<double>(matches.Where(m => !m.Entry.NewOnly).Select(m => m.Score));
        return matches.Where(m => !m.Entry.NewOnly || !commonScores.Contains(m.Score))
            .Select(m => (Section: m.Entry.Page, Mark: m.Score * m.Entry.Factor))
            .OrderByDescending(m => m.Mark).ToList();
    }

    static List<Section> Leaders(List<(Section Section, double Mark)> marks)
    {
        double best = marks[0].Mark;
        List<Section> near = marks.Where(m => m.Mark >= best * 0.97).Select(m => m.Section).ToList();
        // «Обнови винду» подходит всем страницам обновлений: начинаем с главной из них.
        Section? main = near.FirstOrDefault(s => near.All(o => o == s || o.Address.StartsWith(s.Address + "-", StringComparison.Ordinal)));
        return main != null ? new() { main } : near.Take(8).ToList();
    }

    /// <summary>С какой оценки открываем сразу. Подобрано на просьбах из terminal-tests/prosby.txt.</summary>
    const double Sure = 1;

    const double ExactHint = 3;

    static (double Original, double WithPhrases, double ForConfidence, bool ExactPhrase) Mark(
        Entry e, string want, string phrase, string subject, string[] stems, double all,
        IGrouping<string, string>[] words, PhrasePage? samples)
    {
        bool exactPhrase = samples != null && (samples.Texts.Contains(want) || samples.Texts.Contains(phrase));
        // Точное название важнее подсказки: «Автозапуск» есть и среди слов «Автозагрузки».
        // Разрыв между оценками сохраняет порядок даже с поправкой 0,85 и допуском 3%.
        // Сначала проверяем всю просьбу: «проверить микрофон», «настроить камеру».
        if (e.Plain == want || e.Plain == phrase) return (8, 8, 8, exactPhrase);
        if (e.Words.Contains(want) || (phrase != want && e.Words.Contains(phrase))) return (6, 6, 6, exactPhrase);
        // «Включи микрофон» и «микрофон не работает» оставляют слово «микрофон».
        if (subject.Length > 0 && e.Plain == subject) return (4, 4, 4, exactPhrase);
        if (subject.Length > 0 && e.Words.Contains(subject)) return (ExactHint, ExactHint, ExactHint, exactPhrase);
        // «Увеличь скорость мыши»: внутри просьбы целиком есть «скорость мыши», это сильнее отдельных слов.
        double whole = e.Pairs.Where(w => w.Length > 1 && w.All(stems.Contains)).Select(w => w.Sum(Weight)).DefaultIfEmpty(0).Max();
        double hits = stems.Sum(w => e.Name.Contains(w) ? 1.3 * Weight(w) : e.All.Contains(w) ? Weight(w) : 0);
        // Совпало меньше сорока процентов по весу: это не она.
        double Score(double extra) => hits + extra < all * 0.4 ? 0 : (hits + extra) / all + whole / all;
        double original = Score(0);
        if (samples == null) return (original, original, original, false);

        bool HasWord(HashSet<string> sample, IGrouping<string, string> word) =>
            sample.Contains(word.Key) || word.Any(sample.Contains);

        int supported = 0;
        double bonus = 0;
        foreach (var group in words)
        {
            // Считаем фразы с любым вариантом слова. Если во фразе есть оба
            // варианта, она всё равно считается один раз.
            int count;
            if (group.All(raw => raw == group.Key))
                samples.Counts.TryGetValue(group.Key, out count);
            else
                count = samples.Samples.Count(sample => HasWord(sample, group));

            double extra = Math.Floor(Weight(group.Key) * count / (count + 2.0));
            if (extra <= 0) continue;
            supported++;
            bonus += extra;
        }

        // Для списка подходят отдельные слова. На уверенность фразы влияют,
        // когда в одном примере есть все значимые слова просьбы и как минимум
        // два из них добавили вес.
        double confidenceBonus = supported >= 2 && samples.Samples.Any(sample => words.All(word => HasWord(sample, word)))
            ? bonus : 0;

        return (original, Score(bonus), Score(confidenceBonus), exactPhrase);
    }

    /// <summary>Сколько страниц знают это слово.</summary>
    static readonly Lazy<Dictionary<string, int>> Known = new(() => Index.Value.SelectMany(e => e.Name.Concat(e.All).Distinct()).GroupBy(w => w).ToDictionary(g => g.Key, g => g.Count()));

    /// <summary>Редкое слово говорит о странице больше, чем частое. Незнакомое весит немного: люди добавляют лишнее.</summary>
    static double Weight(string stem) => Known.Value.TryGetValue(stem, out int pages) ? Math.Log(1 + 183.0 / pages) : 1.5;

    /// <summary>Опечатка в одну букву: «яркасть», «уведмления». Берём самое похожее известное начало слова.</summary>
    static string Mend(string stem) => stem.Length < 5 || Known.Value.ContainsKey(stem) ? stem : Known.Value.Keys.Where(k => k[0] == stem[0] && Near(k, stem)).OrderByDescending(k => k.Length).ThenBy(k => k, StringComparer.Ordinal).FirstOrDefault() ?? stem;

    static bool Near(string a, string b)
    {
        if (a.Length < 4 || Math.Abs(a.Length - b.Length) > 1) return false;
        int i = 0;
        while (i < a.Length && i < b.Length && a[i] == b[i]) i++;
        string x = a.Substring(i), y = b.Substring(i);
        return x == "" || y == "" || x.Substring(1) == y.Substring(1) || x.Substring(1) == y || x == y.Substring(1)
            || x.Length > 1 && y.Length > 1 && x[0] == y[1] && x[1] == y[0] && x.Substring(2) == y.Substring(2);
    }

    /// <summary>Слова, по которым страницу не узнать.</summary>
    static readonly HashSet<string> EmptyWords = new((
        "настройки параметры винда виндовс windows компьютер комп ноут ноутбук страница сделай сделать поставь поставить убери убрать включи включить включай выключи выключить выключай отключи отключить отключай выруби вруби "
        + "открой открыть покажи показать показывай найди найти поменяй поменять меняй измени изменить смени сменить верни вернуть добавь добавить выбери выбрать подключи подключить запусти запустить перейди зайди настрой настроить "
        + "увеличь уменьши прибавь убавь проверь проверить посмотри дай хочу надо нужно можно мне меня мой моя мои моё как где что чем кто почему зачем сколько какой какая какие когда чтобы если или это эта этот тут там "
        + "на по из за для от до при под без не нет ни есть уже еще очень слишком сам сама само все всё весь вся всего только опять снова сейчас через после перед один одна два три новый новая новое другой другая другое "
        + "работает включается пожалуйста быстро лучше больше меньше побольше поменьше").Split(' ').Select(Phrases.Plain));

    static readonly HashSet<string> Empty = new(EmptyWords.Select(Stem));

    /// <summary>Начало слова без окончания: «звук» и «звука», «мышь» и «мыши» это одно и то же.</summary>
    static string Stem(string word)
    {
        if (word == "забудь") word = "забыть";
        int length = word.StartsWith("авто", StringComparison.Ordinal) ? 8 : 5;   // «автозагрузка», «автозапуск» и «автозамена» расходятся поздно
        word = word.Length > length ? word.Substring(0, length) : word;
        while (word.Length > 3 && "аеиоуыэюяйь".IndexOf(word[word.Length - 1]) >= 0) word = word.Substring(0, word.Length - 1);
        return word;
    }

    static string[] Stems(string text)
    {
        string plain = Phrases.Plain(text);
        // «Вай фай» обозначает одно устройство связи. Два отдельных совпадения заглушали «забыть» и «раздать».
        plain = Regex.Replace(plain, @"\b(?:wi[ -]?fi|вай[ -]?фа(?:й|и|я|ю|е|ем))\b", "вайфай");
        // У экрана «выключается» имеет смысл. Иначе от «время выключения экрана» остаётся «экранное время».
        if (Regex.IsMatch(plain, @"\bэкран(?:а|у|ом|е)?\b"))
            plain = Regex.Replace(plain, @"\b(?:вы|от)ключ(?:ени(?:е|я|ю|ем|и)|а(?:ется|ться|лся|лось))\b", "гаснет");
        return Regex.Matches(plain, @"[\w+-]{2,}").Cast<Match>().Select(m => Stem(m.Value)).Where(w => !Empty.Contains(w)).Distinct().ToArray();
    }
}
