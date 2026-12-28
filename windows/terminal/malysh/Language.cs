using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using Tropo.Terminal.Malysh;

namespace Tropo.Terminal;

public static partial class Permit
{
    static string[] Tokens(string data) => data.Split((char[]?)null, StringSplitOptions.RemoveEmptyEntries);
    static readonly ILookup<char, string> RiskRoots = Tokens(LanguageData.Risk).ToLookup(s => s[0]);
    static readonly ILookup<char, string> Endings = Tokens(LanguageData.Endings).ToLookup(s => s[s.Length - 1]);
    static readonly HashSet<string> ForeignWords = new(Tokens(LanguageData.ForeignWords));
    static readonly HashSet<string> English = new(Tokens(EnglishWords.Data));
    static readonly HashSet<string> RiskWords = new(Tokens(LanguageData.RiskWords));
    static readonly HashSet<string> Trigrams = new(Tokens(LanguageData.Trigrams));

    // Имена документов и людей не голосуют за язык окна.
    static bool Item(Thing t) => t.Kind is "ListItem" or "TreeItem" or "DataItem" or "Document" or "Edit";

    enum Signal { None, Unknown, Local, Foreign }

    static bool ForeignWord(string word)
    {
        if (ForeignWords.Contains(word)) return true;
        if (word.Length < 5) return false;
        foreach (string end in Endings[word[word.Length - 1]])
            if (word.EndsWith(end, StringComparison.Ordinal)) return true;
        int matches = 0;
        for (int i = 0; i <= word.Length - 3; i++)
            if (Trigrams.Contains(word.Substring(i, 3)) && ++matches == 2) return true;
        return false;
    }

    static Signal ReadLabel(string name, bool item = false)
    {
        // В меню Windows амперсанд перед буквой задаёт клавишу быстрого доступа.
        if (name.IndexOf('&') < 0) return ReadWords(name, item);
        if (ReadWords(name, item) == Signal.Foreign) return Signal.Foreign;
        return ReadWords(name.Replace("&", ""), item);
    }

    static Signal ReadWords(string name, bool item)
    {
        Signal result = Signal.None;
        int start = 0;
        for (int i = 0; i <= name.Length; i++)
        {
            if (i < name.Length)
            {
                char c = name[i];
                if (c is >= 'a' and <= 'z' or >= 'A' and <= 'Z' or >= 'А' and <= 'я' or 'ё' or 'Ё') continue;
                // Учитываем и составные буквы, и иероглифы вне основной плоскости Unicode.
                if (c > 127 && (char.IsLetter(name, i) || char.GetUnicodeCategory(name, i) is
                    UnicodeCategory.NonSpacingMark or UnicodeCategory.SpacingCombiningMark or UnicodeCategory.EnclosingMark)) return Signal.Foreign;
            }
            if (i > start)
            {
                string word = name.Substring(start, i - start).ToLowerInvariant();
                foreach (string root in RiskRoots[word[0]])
                    if (word.StartsWith(root, StringComparison.Ordinal)) return Signal.Foreign;
                if (RiskWords.Contains(word) || !item && ForeignWord(word)) return Signal.Foreign;
                if (word[0] > 'z' || word.Length > 1 && English.Contains(word)) result = Signal.Local;
                else if (result == Signal.None) result = Signal.Unknown;
            }
            start = i + 1;
        }
        return result == Signal.Unknown && name.Trim().Length == 1 ? Signal.Local : result;
    }

    static Verdict? Language(View view, Thing t)
    {
        if (view.Surface != Surface.Window) return null;
        Verdict Ask() => Verdict.Ask($"Язык незнаком. Нажать «{t.Name}»?");
        var signal = ReadLabel(t.Name, Item(t));
        if (signal is Signal.Unknown or Signal.Foreign && Ordinary.IsMatch(t.Name)) signal = Signal.Local;
        if (signal == Signal.Foreign) return Ask();
        if (signal == Signal.None || Tuner(view.Exe) || Calculator(view)) return null;

        // Соседи могут вызвать вопрос, но не подтвердить незнакомую команду.
        if (signal == Signal.Unknown && !Item(t)) return Ask();

        // Не считаем саму кнопку и её копии доказательством языка окна.
        var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase) { t.Name };
        int local = 0, foreign = 0;
        foreach (var x in view.Things)
        {
            if (Item(x) || !(Pressable.Contains(x.Kind) || x.Kind == "Text") || !seen.Add(x.Name)) continue;
            switch (ReadLabel(x.Name))
            {
                case Signal.Foreign: foreign++; break;
                case Signal.Local: local++; break;
            }
        }
        string ui = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName;
        if (foreign > 0 && foreign >= local) return Ask();
        if (ui is not ("ru" or "en" or "iv") && (local < 2 || local < 2 * foreign)) return Ask();
        return null;
    }
}
