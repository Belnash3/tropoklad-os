using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.RegularExpressions;

namespace Tropo.Terminal;

public enum Intent
{
    Unknown, Empty, Check, Sound, Net, Space, Clean, Install, Undo, History, Help, Key, ForgetKey, Remove, Leave, Show, Malysh, About, Exit
}

public readonly struct Wish
{
    public Wish(Intent intent, string name = "")
    {
        Intent = intent;
        Name = name;
    }

    public Intent Intent { get; }

    /// <summary>Название программы, когда просят поставить.</summary>
    public string Name { get; }
}

/// <summary>Понимает обычные фразы без нейросети. Не понял: честно говорит «не знаю», а не гадает.</summary>
public static class Words
{
    const RegexOptions Plain = RegexOptions.CultureInvariant;

    // Порядок важен: «проверь звук» это про звук, а «проверь компьютер» про всё сразу.
    static readonly (Intent Intent, Regex Words)[] Rules =
    {
        (Intent.Leave, new(@"\bне (надо|нужно|отменяй|ставь|устанавливай|чисти|удаляй|трогай|меняй|проверяй|делай)\b", Plain)),
        (Intent.ForgetKey, new(@"\b(забудь|удали|убери|сотри) (ключ|нейросет)", Plain)),
        (Intent.Undo, new(@"\b(отмен[иь]\w*|откати\w*|верни (все |всё )?(как было|назад|обратно)|undo)\b", Plain)),
        (Intent.Exit, new(@"^(выход|выйти|выйди|закройся|закрой|пока|exit|quit)$", Plain)),
        (Intent.Help, new(@"^(помощь|помоги|справка|привет|help|\?|что (ты )?умеешь.*|что (можно|делать|писать).*)$", Plain)),
        (Intent.History, new(@"^(история|журнал|что (ты )?(менял|делал|сделал|поменял).*)$", Plain)),
        (Intent.Key, new(@"^(ключ|нейросеть|(подключи|добавь|настрой|смени) (ключ|нейросеть).*)$", Plain)),
        (Intent.About, new(@"^(а )?((ты кто|кто ты)( так\w*)?|(какая|что за) (ты |у тебя )?(модель|нейросеть)( у тебя)?|куда уходят (мои )?(слова|вопросы|фразы))$", Plain)),
        (Intent.Malysh, new(@"^((позови|покажи|открой|верни|где|посади|запусти) )?малыш\w*$", Plain)),
        // «Покажи, где включается звук» это про место в Windows, а «где звук?» и «покажи, почему нет звука» про поломку.
        (Intent.Show, new(@"^(?!.*\b(нет|не|почему|пропал\w*|сломал\w*)\b)(?=.*\b(покаж\w*|где\b.*(включ|настр|регулир|меня|прибав|убав|наход|наж)))(?=.*\b(звук|громкост|динамик))", Plain)),
        (Intent.Sound, new(@"\b(звук\w*|динамик\w*|колонк\w*|наушник\w*|громкост\w*|не слышно|ничего не слышу|sound|audio)\b", Plain)),
        (Intent.Net, new(@"\b(интернет\w*|инет\w*|сет[ьи]|вай ?фа\w*|wi ?fi|сайты? не\b.*|страниц\w* не\b.*|internet|network)\b", Plain)),
        (Intent.Clean, new(@"\b(почист\w*|очист\w*|чистка|временны\w*|мусор\w*|clean)\b", Plain)),
        (Intent.Space, new(@"\b(мест[оа]|диск\w*|что занимает|disk|space)\b", Plain)),
        (Intent.Remove, new(@"\b(удали\w*|снеси|деинсталлируй)\b", Plain)),
        (Intent.Check, new(@"\b(провер\w*|диагностик\w*|тормоз\w*|лага\w*|завис\w*|медленно|памят\w*|check)\b", Plain)),
    };

    static readonly Regex Put = new(@"^(поставь|поставить|установи|установить|скачай|скачать|загрузи|install)$", Plain);

    /// <summary>Слова рядом с названием, которые к названию не относятся.</summary>
    static readonly HashSet<string> Filler = new()
    {
        "мне", "пожалуйста", "плиз", "программу", "программа", "приложение", "браузер", "плеер", "архиватор", "мессенджер",
        "редактор", "please", "the",
    };

    public static Wish Read(string phrase)
    {
        string text = Tidy(phrase);
        if (text != "?" && !text.Any(char.IsLetterOrDigit)) return new(Intent.Empty);
        Wish wish = Parse(text, text);
        // Забыли сменить раскладку: «ytn pderf» это «нет звука».
        if (wish.Intent == Intent.Unknown && !text.Any(Russian)) wish = Parse(Swap(text), text);
        return wish;
    }

    /// <summary>Согласие только словом. Одна буква «y» в русской раскладке это «н», поэтому её не принимаем.</summary>
    public static bool Yes(string? answer) => Tidy(answer ?? "") is "да" or "lf" or "yes";

    static Wish Parse(string text, string typed)
    {
        string[] words = text.Split(' '), original = typed.Split(' ');
        int put = Array.FindIndex(words, w => Put.IsMatch(w));
        bool refusal = put > 0 && words[put - 1] == "не";
        if (put >= 0 && !refusal)
        {
            string name = Name(words, put), raw = Name(original, put);
            if (Programs.Known(raw) != null) return new(Intent.Install, raw);
            if (Programs.Known(name) != null) return new(Intent.Install, name);
            // «Поставь звук погромче» это не про программу.
            Intent other = Match(string.Join(" ", words.Skip(put + 1)));
            if (other is not (Intent.Sound or Intent.Net)) return new(Intent.Install, raw);
        }
        return new(refusal ? Intent.Leave : Match(text));
    }

    static Intent Match(string text)
    {
        foreach ((Intent intent, Regex rule) in Rules)
            if (rule.IsMatch(text)) return intent;
        return Intent.Unknown;
    }

    static string Name(string[] words, int put) => string.Join(" ", words.Skip(put + 1).Where(w => !Filler.Contains(w)));

    /// <summary>Строчные буквы, без «ё», лишних пробелов и знаков по краям слов. Точка и плюс внутри названия остаются.</summary>
    static string Tidy(string phrase)
    {
        string text = phrase.ToLowerInvariant().Replace('ё', 'е');
        text = Regex.Replace(text, @"[^\w\s.+#?,;'\[\]`-]", " ");
        text = Regex.Replace(text, @"(?<=\p{IsCyrillic})[-,.;?]+(?=\s|$)|(?<=\w)[.?!]+(?=\s|$)", " ");
        text = Regex.Replace(text, @"(?<=\p{IsCyrillic})-(?=\p{IsCyrillic})|(?<=\bwi)-(?=fi\b)", " ");
        return Regex.Replace(text, @"\s+", " ").Trim();
    }

    const string Latin = "`qwertyuiop[]asdfghjkl;'zxcvbnm,.", Cyrillic = "ёйцукенгшщзхъфывапролджэячсмитьбю";

    static bool Russian(char letter) => letter is >= 'а' and <= 'я' or 'ё';

    public static string Swap(string text) => new string(text.Select(c => Latin.IndexOf(c) is >= 0 and var i ? Cyrillic[i] : c).ToArray()).Replace('ё', 'е');
}
