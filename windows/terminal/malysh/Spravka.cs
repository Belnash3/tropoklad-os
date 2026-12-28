using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;

namespace Tropo.Terminal.Malysh;

/// <summary>
/// Местная справка о Windows: ответы лежат в самой программе, ни ключ, ни сеть не нужны.
/// Ищем статью по словам вопроса: терпим опечатки, другую раскладку и разговорные слова.
/// Близнец src/tropo/malysh/spravka.py, слова у них общие.
/// </summary>
public sealed class Spravka
{
    public sealed class Row
    {
        public string id = "", otvet = "";
        public string[] voprosy = new string[0];
        public int windows;   // 10 или 11: статья только для неё
    }

    sealed class Term
    {
        public readonly List<(int Article, int Often)> Articles = new();
        public int Weight;
    }

    const string En = "qwertyuiop[]asdfghjkl;'zxcvbnm,.", Ru = "йцукенгшщзхъфывапролджэячсмитьбю";
    static readonly char[] Edge = "[];',.".ToCharArray();
    static readonly Regex Word = new(@"[а-я]+|[a-z\[\];',.]+|[0-9]+", RegexOptions.CultureInvariant);
    static readonly Regex Wifi = new(@"\b(?:wi[\s-]*fi|вай[\s-]+фа[йи][а-я]*)\b", RegexOptions.CultureInvariant);
    static readonly HashSet<string> Weak = new() { "не", "нет", "без" };

    static readonly Lazy<Dictionary<string, string[]>> PhraseRows = new(ReadPhraseRows);
    static readonly Lazy<Spravka> Loaded = new(() => new Spravka(Environment.OSVersion.Version.Build >= 22000 ? 11 : 10));
    public static Spravka Book => Loaded.Value;

    readonly HashSet<string> _stop, _keep;
    readonly string[] _ends;
    readonly List<(Regex Many, string One)> _phrases = new();
    readonly Dictionary<string, string> _forms = new();
    readonly Dictionary<string, Term> _index = new();
    readonly Dictionary<string, List<(string Form, int Size)>> _grams = new();
    readonly Dictionary<string, string> _exactForms = new();
    readonly Dictionary<string, Row?> _exact = new();
    readonly List<Row> _rows = new();

    public IEnumerable<Row> Rows
    {
        get
        {
            foreach (Row row in _rows) yield return row;
        }
    }

    public Spravka(int windows) : this(windows, PhraseRows.Value) { }

    /// <summary>Справка с заданными фразами. null даёт поиск по одним статьям.</summary>
    public Spravka(int windows, string? phraseJson) : this(windows, ParsePhraseRows(phraseJson)) { }

    Spravka(int windows, Dictionary<string, string[]> phraseRows)
    {
        var words = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(Read("spravka_slova.json"));
        string[] List(string name) => ((string)words[name]).Split(' ');
        (_stop, _keep, _ends) = (new(List("stop")), new(List("keep")), List("ends"));
        foreach (var pair in (Dictionary<string, object>)words["phrases"]) _phrases.Add((new Regex(@"\b(?:" + pair.Value + @")\b", RegexOptions.CultureInvariant), pair.Key));
        foreach (string[] same in ((System.Collections.IEnumerable)words["same"]).Cast<string>().Select(l => l.Split(' ')))
            foreach (string word in same) _forms[Stem(word)] = Stem(same[0]);

        var exactWords = new HashSet<string>();
        foreach (Row row in new JavaScriptSerializer().Deserialize<Row[]>(Read("spravka.json")))
        {
            if (row.windows != 0 && row.windows != windows) continue;
            int article = _rows.Count;
            _rows.Add(row);

            var often = new Dictionary<string, int>();
            void Count(HashSet<string> field)
            {
                foreach (string word in field) often[word] = Get(often, word) + 1;
            }

            foreach (string question in row.voprosy)
            {
                var asked = Field(question);
                Count(asked);
                exactWords.UnionWith(asked);
                // На один вопрос две статьи: сами не отвечаем.
                string key = Key(asked);
                _exact[key] = _exact.TryGetValue(key, out Row? old) && old != row ? null : row;
            }

            // Сохраняем прежний словарь точного ответа. Текст ответа не участвует в поиске.
            exactWords.UnionWith(Field(row.otvet, remember: false));
            if (phraseRows.TryGetValue(row.id, out var phrases))
                foreach (string phrase in phrases) Count(Field(phrase));

            foreach (var pair in often)
            {
                if (!_index.TryGetValue(pair.Key, out var term))
                    _index[pair.Key] = term = new Term();
                term.Articles.Add((article, pair.Value));
            }
        }

        foreach (Term term in _index.Values)
            term.Weight = (int)(100 * Math.Log(1 + (double)_rows.Count / term.Articles.Count));

        foreach (string form in _forms.Keys.ToList())
        {
            string word = _forms[form];
            if (form != word && exactWords.Contains(word)) _exactForms.Add(form, word);
            if (!_index.ContainsKey(word)) { _forms.Remove(form); continue; }

            HashSet<string> pieces = Grams(form);
            foreach (string piece in pieces)
            {
                if (!_grams.TryGetValue(piece, out var list)) _grams[piece] = list = new();
                list.Add((form, pieces.Count));
            }
        }
    }

    static Dictionary<string, string[]> ReadPhraseRows()
    {
        try
        {
            using Stream? stream = typeof(Spravka).Assembly.GetManifestResourceStream("spravka_frazy.json");
            if (stream == null) return new();
            using var reader = new StreamReader(stream, new UTF8Encoding(true, true), false);
            return ParsePhraseRows(reader.ReadToEnd());
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or DecoderFallbackException)
        {
            return new();
        }
    }

    static Dictionary<string, string[]> ParsePhraseRows(string? json)
    {
        if (json == null) return new();
        try
        {
            if (new JavaScriptSerializer().DeserializeObject(json) is not Dictionary<string, object> rows) return new();
            var phrases = new Dictionary<string, string[]>();
            foreach (var row in rows)
            {
                if (row.Value is not object[] items || items.Any(item => item is not string)) return new();
                phrases.Add(row.Key, items.Cast<string>().ToArray());
            }
            return phrases;
        }
        catch (Exception ex) when (ex is ArgumentException or InvalidOperationException or FormatException or OverflowException)
        {
            return new();
        }
    }

    static string Read(string name)
    {
        using Stream stream = typeof(Spravka).Assembly.GetManifestResourceStream(name) ?? throw new TropoException("В программе не хватает справки.");
        using var reader = new StreamReader(stream, Encoding.UTF8);
        return reader.ReadToEnd();
    }

    static int Get(Dictionary<string, int> map, string key) => map.TryGetValue(key, out int value) ? value : 0;
    static string Key(IEnumerable<string> words) => string.Join(" ", words.OrderBy(w => w, StringComparer.Ordinal));

    string Stem(string word)
    {
        if (word.Length > 3 && word[word.Length - 1] is >= 'а' and <= 'я' && !_keep.Contains(word))
            foreach (string end in _ends)
                if (word.Length >= end.Length + 3 && word.EndsWith(end, StringComparison.Ordinal)) return word.Substring(0, word.Length - end.Length);
        return word;
    }

    IEnumerable<(string Word, string Raw)> Tokens(string text)
    {
        text = Wifi.Replace(text.ToLowerInvariant().Replace('ё', 'е'), "wifi");
        foreach (var (many, one) in _phrases) text = many.Replace(text, one);
        foreach (Match m in Word.Matches(text))
        {
            string word = m.Value.Trim(Edge);
            if (word.Length >= 2 && !_stop.Contains(word)) yield return (word, m.Value);
        }
    }

    HashSet<string> Field(string text, bool remember = true)
    {
        var found = new HashSet<string>();
        foreach (var (word, _) in Tokens(text))
        {
            string key = Stem(word);
            if (_forms.TryGetValue(key, out string known))
            {
                found.Add(known);
            }
            else
            {
                if (remember) _forms[key] = key;
                found.Add(key);
            }
        }
        return found;
    }

    static HashSet<string> Grams(string word)
    {
        word = "^" + word + "$";
        return new(Enumerable.Range(0, word.Length - 2).Select(i => word.Substring(i, 3)));
    }

    static char Other(char c) => En.IndexOf(c) is >= 0 and var i ? Ru[i] : Ru.IndexOf(c) is >= 0 and var j ? En[j] : c;

    /// <summary>Одна буква лишняя, пропущена, не та или две соседние переставлены.</summary>
    static bool Near(string a, string b)
    {
        if (a.Length < b.Length) (a, b) = (b, a);
        if (a.Length - b.Length > 1) return false;
        int i = 0;
        while (i < b.Length && a[i] == b[i]) i++;
        if (a.Length > b.Length) return a.Substring(i + 1) == b.Substring(i);
        return i == b.Length || a.Substring(i + 1) == b.Substring(i + 1)
            || i + 1 < b.Length && a[i] == b[i + 1] && a[i + 1] == b[i] && a.Substring(i + 2) == b.Substring(i + 2);
    }

    /// <summary>На какие слова справки похоже это слово и насколько, из ста.</summary>
    Dictionary<string, int> Match(string word, string raw)
    {
        var found = new Dictionary<string, int>();
        string key = Stem(word), other = new(raw.Select(Other).ToArray());
        if (_forms.TryGetValue(key, out string known)) { found[known] = 100; return found; }
        if (_stop.Contains(other)) return found;
        other = Stem(other);
        if (_forms.TryGetValue(other, out known)) { found[known] = 100; return found; }
        foreach (string one in new[] { key, other })
        {
            if (one.Length is < 3 or > 40) continue;
            HashSet<string> pieces = Grams(one);
            var hits = new Dictionary<(string Form, int Size), int>();
            foreach (string piece in pieces)
                if (_grams.TryGetValue(piece, out var list))
                    foreach (var item in list) hits[item] = hits.TryGetValue(item, out int n) ? n + 1 : 1;
            foreach (var hit in hits)
            {
                string form = hit.Key.Form;
                int like = 200 * hit.Value / (pieces.Count + hit.Key.Size);
                if (like < 65 && Math.Max(one.Length, form.Length) >= 4 && form.Length >= 3 && one[0] == form[0] && Near(one, form)) like = 65;
                if (like >= 65) found[_forms[form]] = Math.Max(Get(found, _forms[form]), like);
            }
        }
        int best = found.Count == 0 ? 0 : found.Values.Max();
        return found.Where(p => p.Value >= best - 7).ToDictionary(p => p.Key, p => p.Value);
    }

    static string SearchPrefix(string text)
    {
        if (text.Length <= 400) return text;
        int end = 0;
        for (int count = 0; count < 400 && end < text.Length; count++)
            end += char.IsSurrogatePair(text, end) ? 2 : 1;
        return end == text.Length ? text : text.Substring(0, end);
    }

    public List<Row> Search(string text, int limit = 5)
    {
        var weights = new Dictionary<string, int>();
        foreach (var (word, raw) in Tokens(SearchPrefix(text)).Distinct())
            foreach (var pair in Match(word, raw))
                weights[pair.Key] = Math.Max(Get(weights, pair.Key), pair.Value * _index[pair.Key].Weight);

        if (weights.Keys.All(Weak.Contains)) return new();

        var scores = new long[_rows.Count];
        foreach (var pair in weights)
            foreach (var (article, often) in _index[pair.Key].Articles)
                scores[article] += (long)pair.Value * often / (often + 2L);

        var found = new List<(Row Row, long Score)>();
        for (int i = 0; i < scores.Length; i++)
            if (scores[i] > 0) found.Add((_rows[i], scores[i]));

        // При равных баллах OrderByDescending сохраняет порядок статей.
        int take = limit < 0 ? found.Count + limit : limit;
        return found.OrderByDescending(match => match.Score).Take(take).Select(match => match.Row).ToList();
    }

    /// <summary>Вопрос из справки, хоть и другими окончаниями: отвечаем сами. Иначе пусто.</summary>
    public string? Answer(string text)
    {
        if (text.Length > 200) return null;
        string key = Key(new HashSet<string>(Tokens(text).Select(t => Stem(t.Word)).Select(w => _exactForms.TryGetValue(w, out string known) ? known : w)));
        if (key == "" || !_exact.TryGetValue(key, out Row? row) || row == null) return null;
        if (row.id is "deskfolder" or "bezpoiska" or "night" && !Phrases.Question.IsMatch(text)
            && Regex.IsMatch(Phrases.Plain(text), @"^(создай|сделай|убери|скрой|выключи|включи)\b")) return null;
        return row.otvet;
    }

    /// <summary>Похожие вопросы человеку на выбор. Не вопрос или ничего похожего: пусто.</summary>
    public string? Offer(string text) => Phrases.Question.IsMatch(text) && Search(text, 3) is { Count: > 0 } near
        ? "Может, ты об этом? Напиши так же, и отвечу:\n" + string.Join("\n", near.Select(r => "• " + r.voprosy[0])) : null;

    /// <summary>Статьи для нейросети: сама она охотно выдумывает кнопки и страницы.</summary>
    public string Pages(string text, int limit) => string.Join("\n", Search(text, limit).Select(r => $"- {r.voprosy[0]}: {r.otvet}"));
}
