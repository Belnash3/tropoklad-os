using System;
using System.Globalization;
using System.Linq;
using System.Text;
using System.Text.RegularExpressions;
using Tropo.Terminal.Malysh;

namespace Tropo.Terminal;

/// <summary>
/// Выключение, сон, перезапуск, блокировка, смена пользователя и выход из учётной записи: несохранённое пропадёт, а малыш выключится вместе с компьютером.
/// Правило перевёрнуто: опасное слово в подписи значит «нажимает человек», пока рядом не назван безобидный предмет.
/// Предмета нет или это компьютер: отказ. Предмет есть, но мы его не знаем: вопрос. Молча нажимаем только знакомое безобидное.
/// </summary>
public static partial class Permit
{
    static Regex Words(string pattern) => new(Regex.Replace(pattern, @"\r?\n\s*", ""), Any);

    const string Computer = @"компьютер\w*|пк|ноут\w*|комп|систем(?:а|у|ы|е|ой)|виндовс\w*|винд[аоуеы]|ос|сеанс\w*|сесси\w*|устройств\w*|девайс\w*|планшет\w*|моноблок\w*|сервер|сервера|машин[ауы]|
        безопасн\w+ режим\w*|windows|pc|computers?|laptop|devices?|system(?! sounds?)|os|session|machine|vm|macbook|mac|tablet|safe mode";

    /// <summary>Рядом с этим безобидный предмет не спасает.</summary>
    static readonly Regex Machine = Words(@"\b(?:" + Computer + @")\b");

    /// <summary>Описание, а не команда: «завершённые», «выключено», «блокирующий».</summary>
    static readonly Regex Done = Words(@"\b(?:выключ|отключ|заверш|перезагру|блокир|заблокир|приостан|останов|закр)\w*?(?:(?:ен|ован|овлен)(?:н\w+|о|а|ы)?|(?:ающ|ующ|вш)\w+|аем(?:ый|ая|ое|ые|ого|ых))\b|\bвыключател\w*|\bблокировщик\w*");

    /// <summary>«После загрузки», «по таймеру», «с уведомлением»: это условие, а не предмет.</summary>
    static readonly Regex Aside = Words(@"\b(?:после|по|при|через|до|перед|когда|если|в|на|с|со|без|для|after|when|once|upon|if|at|before|until|till|with|without|by|for)\b.*");

    static readonly Regex Condition = Words(@"\b(?:после|при|через|до|перед|когда|если|after|when|once|upon|if|before|until)\b.*");

    /// <summary>Другого смысла у этих слов нет: предмет рядом ничего не меняет.</summary>
    static readonly Regex Always = Words(@"\bу ?сып\w*|\bгиберн\w*|\bраз ?логин\w*|\bперелогин\w*|\bлог ?аут\b|\bлог ?офф?\b|
        \b(?:смен\w*|поменя\w*|переключ\w*) (?:(?:на|к|другую|другого|другому|другой|учетн\w+|текущ\w+|активн\w+|свою|этого) ){0,3}(?:пользовател\w*|запис[ьи]|аккаунт\w*|учетк\w*|профил\w*\z)|
        \blog(?:ging)? ?(?:(?:me|us|him|user|users|everyone|all|them|this|pc|computer|of) ){0,3}(?:out|off)\b|
        \bsign(?:ing)? ?(?:(?:me|us|him|user|users|everyone|all|them|this|of) ){0,3}(?:out|off)\b|
        \bshut(?:ting)? ?(?:\w+ ){0,3}(?:down|off)\b|\bpower(?:ing)? ?(?:\w+ ){0,3}(?:off|down)\b|\bre ?boot\w*|\bhiber ?nat\w*|
        \b(?:switch|switching|change) (?:to )?(?:(?:the|your|my|another|different|other|google|microsoft|windows) ){0,2}(?:users?|accounts?|profiles?)\b(?! (?:picture|photo|name|icon|settings|type|image))|
        \b(?:выход|выхода|выйти|выйди|выйдите|выходи\w*|вийти) (?:\w+ ){0,3}(?:учетн\w*|учетк\w*|аккаунт\w*|профил\w*|кабинет\w*|почты|облик\w*)\b|
        \b(?:блокир(?:овать|овка|уй)|заблокир(?:овать|уй)|lock(?:ing)?) (?:\w+ ){0,2}(?:экран\w*|станци\w*|screen|workstation|desktop)\b(?! (?:wallpaper|background|settings|image|picture))|
        \A(?:кнопка )?(?:питани[ея])(?: сейчас)?\z|\Aкнопка (?:выключения|включения и выключения)\z|\A(?:the )?power(?: (?:button|menu|now))?\z");

    /// <summary>«Остановить», «закрыть», «quit» сами по себе безобидны: опасны только рядом с компьютером и сеансом.</summary>
    static readonly Regex Ends = Words(@"\b(?:(?:при)?останов\w*|закры(?:ть|тие|вай\w*|вать)|закро\w*|законч\w*|оконч\w*|прекрат\w*|прекращ\w*|прерв\w*|покин\w*|уйти|stop(?:ping)?|end(?:ing)?|clos(?:e|ing)|quit(?:ting)?|exit(?:ing)?|kill|leave|terminate|finish|off)\b");
    static readonly Regex Ended = Words(@"\b(?:компьютер\w*|пк|ноут\w*|комп|систем(?:а|у|ы|е|ой)|виндовс\w*|винд[аоуеы]|ос|сеанс\w*|сесси\w*|машин[ауы]|работу|(?<!all )(?<!other )windows|pc|computer|laptop|system|os|sessions?|machine)\b");

    /// <summary>Слова, которые предмета не называют: «сейчас», «всё», «через 5 минут».</summary>
    const string Filler = @"сейчас|немедленно|срочно|позже|потом|сегодня|все|всех|везде|это|этот|эту|мой|свой|да|просто|быстро|принудительно|экстренно|полностью|совсем|снова|заново|автоматически|пожалуйста|питани[ея]|электропитани[ея]|
        работ[уыа]?|равно|принудительн\w*|полн(?:ая|ое)|жестк\w*|мягк\w*|программу|приложение|через|минут\w*|час\w*|секунд\w*|\d+|now|later|today|tonight|immediately|all|everything|everywhere|it|this|that|my|your|the|a|please|yes|forced?|anyway|again|required|to|and|update|updates|app|application|program|
        power|in|minutes?|hours?|seconds?|min|sec|ram|disk";

    const string Goes = @"в|перейти|переход|перевести|уйти|отправить|погрузить|включить|активировать|запустить|ввести|начать|войти|режим|go|put|enter|start|begin|activate|enable|initiate|into|mode|screen|display|s\d|" + Computer;

    const string Things = @"звук\w*|звон\w*|громкост\w*|музык\w*|мелоди\w*|микрофон\w*|наушник\w*|колонк\w*|динамик\w*|камер\w*|вебкамер\w*|видео|видеоролик\w*|видеосвяз\w*|изображени\w*|картин\w*|фото|субтитр\w*|повтор\w*|автоповтор\w*|
        подсветк\w*|свет\w*|ночн\w*|фонар\w*|ламп\w*|вспышк\w*|экранн\w*|автозамен\w*|автосохранени\w*|автовоспроизв\w*|воспроизв\w*|автопрокрут\w*|прокрут\w*|автозаполнени\w*|автоформат\w*|автоповорот\w*|поворот\w*|автоперевод\w*|перевод\w*|
        bluetooth|блютуз\w*|блютус\w*|wi ?fi|вай ?фай\w*|nfc|gps|геолокаци\w*|уведомлени\w*|напоминани\w*|будильник\w*|таймер\w*|секундомер\w*|вибраци\w*|виброзвон\w*|реклам\w*|
        сетк\w*|линейк\w*|направляющ\w*|привязк\w*|фильтр\w*|эффект\w*|анимаци\w*|тем[аыуе]|темн\w+ тем\w+|слой|слоя|слои|маск\w*|тен[ьи]|цвет\w*|фон|фона|размыти\w*|сглаживани\w*|макрос\w*|
        исправлени\w*|правописани\w*|орфографи\w*|проверк\w*|перенос\w*|подсказ\w*|совет\w*|комментари\w*|чат\w*|реакци\w*|эмодзи|стикер\w*|стори\w*|лент\w*|лайк\w*|подпис(?:и|ей)|
        загрузк\w*|скачивани\w*|закачк\w*|задач\w*|редактировани\w*|просмотр\w*|чтени\w*|запис(?:ь|и|ью)|трансляци\w*|презентаци\w*|показ\w*|игр[аыуе]?|предпросмотр\w*|миниатюр\w*|панел\w*|вкладк\w*|жест\w*|клавиш\w*|клавиатур\w*|сенсор\w*|тачпад\w*|
        расширени\w*|плагин\w*|дополнени\w*|надстройк\w*|группировк\w*|выравнивани\w*|геометк\w*|озвуч\w*|голос\w*|диктор\w*|лупа|лупу|лупы|курсор\w*|эквалайзер\w*|шумоподавлени\w*|шумодав\w*|эхо\w*|усилени\w*|баланс\w*|стерео\w*|басы|монозвук\w*|
        sounds?|audio|volume|music|mic|microphone|camera|webcam|video|captions?|subtitles?|repeat|loop|shuffle|autoplay|playback|backlight|light|lights|flashlight|flash|night|notifications?|reminders?|alarms?|timers?|stopwatch|vibration|
        wi ?fi|gps|location|ads?|grid|rulers?|guides?|snapping|snap|filters?|effects?|animations?|theme|dark|layers?|mask|shadows?|colou?rs?|background|blur|smoothing|macros?|autocorrect|autosave|autocomplete|autofill|autoscroll|spell(?:ing|check)?|grammar|suggestions?|
        tips?|comments?|chat|reactions?|emoji|stickers?|downloads?|preview|thumbnails?|toolbar|sidebar|panel|tabs?|gestures?|keyboard|touchpad|extensions?|plugins?|add ons?|addons?|narrator|magnifier|voice|cursor|equalizer|noise|echo|bass|annotations?|picture in picture|mono|stereo|haptics?|badges?|hints?|translation|wrap|word wrap|highlight\w*|tracking";

    const string Play = @"игр[аыуе]?|уров\w+|раунд\w*|матч\w*|мисси\w*|квест\w*|гонк\w*|бой|боя|забег\w*|попытк\w*|видео|видеоролик\w*|ролик\w*|песн\w*|трек\w*|музык\w*|плейлист\w*|фильм\w*|сери[юия]|эпизод\w*|воспроизведени\w*|таймер\w*|секундомер\w*|анимаци\w*|
        слайд\w*|показ\w*|презентаци\w*|урок\w*|тест\w*|викторин\w*|опрос\w*|курс\w*|тур|тура|обучени\w*|упражнени\w*|тренировк\w*|глав[ауы]|сцен[ауы]|страниц\w*|вкладк\w*|лент[ауы]|чат\w*|диалог\w*|разговор\w*|бесед\w*|поиск\w*|нумераци\w*|список|списка|
        game|level|round|match|mission|quest|race|battle|attempt|checkpoint|video|song|track|music|playlist|movie|film|episode|playback|timer|stopwatch|animation|slides?|slide ?show|presentation|lesson|quiz|test|course|tour|tutorial|exercise|workout|chapter|scene|
        page|tabs?|feed|chat|conversation|search|numbering|list|recording|story|puzzle";

    /// <summary>Опасное слово и предметы, с которыми оно безобидно. Безобидного списка мало: добавляй предмет сюда, а не опасную подпись выше.</summary>
    static readonly (Regex Danger, Regex Peace, Regex Aside, bool Sure)[] Perils =
    {
        (Words(@"\b(?:вы|от) ?ключ\w*|\bвыкл\b|\bоткл\b|\bвыруб(?:и|ить|ай)\w*|\bпогас\w*|\bобесточ\w*|\bвимк\w*|\bвимик\w*|\bизключ\w*|\bискључ\w*|\b(?:turn|switch)(?:ing)? ?(?:\w+ ){0,4}?off\b|\Aoff(?: now)?\z"),
            Words(@"\b(?:" + Things + @"|режим\w*|mode|интерактивн\w*|всплывающ\w*|pop ?ups?)\b"), Aside, false),
        (Words(@"\A(?!за ?верш\w*\z).*\bза ?верш\w*"),
            Words(@"\b(?:" + Things + "|" + Play + @"|настройк\w*|звонок|вызов\w*|встреч\w*|конференци\w*|собрани\w*|эфир\w*|экзамен\w*|контрольн\w*|лабораторн\w*|домашн\w*|раздел\w*|шаг\w*|этап\w*|задани\w*|челлендж\w*|цел[ьи]|фигур\w*|лини\w*|контур\w*|
                выделени\w*|рисовани\w*|рисун\w*|импорт\w*|экспорт\w*|ввод\w*|сканировани\w*|копировани\w*|мастер\w*|программ\w*|приложени\w*|книг\w*|сохранени\w*|дн[яьи]|день|год\w*|недел\w*|месяц\w*|проект\w*|спринт\w*|ход)\b"), Aside, false),
        (Words(@"\bпере ?запус[кт]\w*|\bпере ?загруз\w*|\bпере ?загруж(?!ен)\w*|\bперезавантаж\w*|\bперазагруз\w*|\bре ?старт\w*|\bре ?бут\w*|\bre ?start(?:ing)?\b"),
            Words(@"\b(?:" + Play + @")\b"), Aside, false),
        (Words(@"\bблокир(?:овать|овка|овку|уй\w*)\b|\bза ?блок(?:ировать|ируй\w*|увати)\b|\block(?:ing)?\b"),
            Words(@"\b(?:реклам\w*|всплыва\w*|окон|баннер\w*|трекер\w*|слежени\w*|сло[йяие]\w*|ячее?[йк]\w*|пропорци\w*|соотношени\w*|поворот\w*|автоповорот\w*|ориентаци\w*|положени\w*|размер\w*|объект\w*|направляющ\w*|клавиш\w*|клавиатур\w*|caps|num|scroll\w*|прокрут\w*|
                панел\w*|столбц\w*|строк\w*|фокус\w*|экспозици\w*|масштаб\w*|дорожк\w*|номер\w*|звон\w*|спам\w*|прозрачн\w*|пиксел\w*|фигур\w*|
                layers?|aspect|ratio|cells?|positions?|size|guides?|rotation|orientation|objects?|tracks?|columns?|rows?|images?|notes?|toolbars?|taskbar|drawing|formatting|artboards?|groups?|focus|exposure|zoom|selection|shapes?|elements?|proportions?|
                transparen\w*|pixels?|anchors?|axis|cursor|frames?|colou?rs?|tempo|brush\w*|canvas)\b"), Aside, false),
        (Words(@"\bв сон\b|\bко сну\b|\bрежим\w* (?:сна|сну)\b|\bрежим\w* ожидани\w*(?= (?:" + Filler + "|" + Goes + @")\b|\z)|\b(?:спящ|ждущ|сплячи)\w* режим\w*|\bгибридн\w+ сон\b|\bhybrid sleep\b|\bmodern stand ?by\b|\b(?:спать|спи|спите|уснуть|усни|заснуть|засни)\b|\bзаспив\w*|\bприспи\w*|
                \b(?:put|putting|go|going|send|sending) (?:\w+ ){0,4}?to sleep\b|
                \A(?:(?>(?:" + Filler + "|" + Goes + @")\b) )*(?:сон|спящий|ожидание|sleep|sleeping|stand ?by)(?: (?>(?:" + Filler + "|" + Goes + @")\b))*\z"),
            Words(@"\b(?:настро\w*|параметр\w*|справк\w*|время|времени|таймер\w*|расписани\w*|статистик\w*|вклад\w*|отключить|отключение|запретить|предотвра\w*|никогда|
                prevent|disable|never|settings|options|preferences|timers?|schedule|apps?|tabs?|baby)\b"), Condition, true),
        (Words(@"\bsuspend(?:ing)?\b|\bhalt(?:ing)?\b"), Words(@"\b(?:tabs?|layout|problem|script|execution|playback|animation|search|scan|tracks?|process|downloads?|sync\w*|sounds?|audio)\b"), Aside, false),
        (Words(@"\b(?:выход|выхода|выходи|выходить|выходите|выйти|выйди|выйдите|вихід|вийти|изход|излез\w*|излиз\w*)\b"),
            Words(@"\b(?:режим\w*|полноэкранн\w*|полн\w+ экран\w*|просмотр\w*|редактор\w*|редактировани\w*|игр[аыуе]?|чтени\w*|программ\w*|приложени\w*|меню|дат[аыуе]|время|год\w*|день|дн[яи]|фильм\w*|сериал\w*|сери[йяи]|эпизод\w*|альбом\w*|книг\w*|релиз\w*|верси\w*|
                обновлени\w*|новост\w*|новин\w*|трек\w*|клип\w*|рынок|рынк\w*|интернет\w*|эфир\w*|аудио|видео|hdmi|звук\w*|линейн\w*|наушник\w*|колонк\w*|сигнал\w*|напряжени\w*|номер\w*|аварийн\w*|запасн\w*|пожарн\w*|эвакуаци\w*|карт[аеу]|метро|лабиринт\w*|
                положени\w*|ситуаци\w*|мастер\w*|тест\w*|урок\w*|тренировк\w*|обучени\w*|тур|тура|справк\w*|презентаци\w*|показ\w*|комнат\w*|лобби|голосов\w+ канал\w*|подземель\w*|матч\w*|бой|боя)\b"), Condition, false),
    };

    /// <summary>Есть ли в подписи хоть одно слово, ради которого стоит разбирать её дальше. Так быстрее: подписей в окне сотни.</summary>
    static readonly Regex Hint = Words(@"ключ|лог|выкл|откл|выруб|погас|обесточ|вимк|вимик|заверш|переза|перазаг|рестарт|ребут|блок|усып|гиберн|логин|смен|поменя|питани|сон|сна|сну|спа|спи|сни|спящ|сплячи|засып|заспив|ждущ|ожидани|вых|вый|вих|вий|изход|изле|изли|
        останов|закр|закон|оконч|прекра|прерв|покин|уйти|off|down|out|restart|reboot|hiberna|switch|change|power|lock|sleep|stand|suspend|halt|stop|end|clos|quit|exit|kill|leave|terminate|finish");

    static readonly Regex Splits = Words(@" (?:и|или|а также|and|or|then) |[,;/|+]");
    static readonly Regex Both = Words(@"\b(вкл\w*|on)\b\W{0,3}(?:(?:и|или|and|or) )?(выкл\w*|откл\w*|off)\b");
    static readonly Regex Shortcut = Words(@"\W*\b(?:(?:alt|ctrl|shift|win) ?\+ ?)+[a-z0-9]{1,6}\b|\W*\bf\d{1,2}\b");

    static readonly Regex Empty = Words(@"\b(?:" + Filler + @")\b");
    static readonly Regex Comes = Words(@"\b(?:выйти|выйди|выйдите|выходи|выходить|выходите|вийти)\b(?! из\b)");
    static readonly Regex Naps = Words(@"\b(?:сон|спящ\w*|sleep|stand ?by)\b");

    /// <summary>Выключает ли это компьютер, усыпляет его или выводит человека из учётной записи. No: да. Ask: опасное слово и незнакомый предмет. Go: нет.</summary>
    internal static Ruling PowersOff(string name)
    {
        // Слово могли разорвать дефисом: «re-start», «пере-загрузить».
        if (!Hint.IsMatch(Regex.Replace(name = Straight(name), @"[\W_]+", ""))) return Ruling.Go;
        string low = Shortcut.Replace(name, "").ToLowerInvariant().Replace('ё', 'е').Replace(" & ", " и ").Replace("&", "").Replace("'", "").Replace("’", "");
        low = Both.Replace(low, "$1 $2");
        bool machine = Machine.IsMatch(low), leaves = Leaves(name), doubt = false;
        foreach (string raw in Splits.Split(low))
        {
            string part = Flat(Done.Replace(Flat(raw), ""));
            if (part == "") continue;
            if (Always.IsMatch(part) || Ends.IsMatch(part) && Ended.IsMatch(part) || machine && Naps.IsMatch(part)) return Ruling.No;
            foreach (var peril in Perils)
            {
                if (leaves || !peril.Danger.IsMatch(part)) continue;
                string thing = peril.Aside.Replace(part, "");
                if (!machine && peril.Peace.IsMatch(thing)) continue;
                if (machine || peril.Sure || Comes.IsMatch(part) || Flat(Empty.Replace(peril.Danger.Replace(thing, ""), "")) == "") return Ruling.No;
                doubt = true;
            }
        }
        return doubt ? Ruling.Ask : Ruling.Go;
    }

    static string Flat(string text) => string.Join(" ", Regex.Split(text, @"[\W_]+").Where(w => w != ""));

    /// <summary>Опасное слово и незнакомый предмет: решает человек.</summary>
    static Verdict? Unsure(Thing t) => PowersOff(t.Name) == Ruling.Ask ? Verdict.Ask($"Нажать «{Short(t.Name)}»? Не знаю, что это выключит или закроет.") : null;

    /// <summary>В Параметрах так отсоединяют наушники, принтер и сеть.</summary>
    static readonly Regex Unplugs = Words(@"\A\W*отключить(?:ся)?\W*\z");

    /// <summary>Просто «Выход». На сайте это выход из учётной записи, в меню программы только закрывает её: решаем по виду кнопки.</summary>
    static bool Leaves(string name) => Regex.IsMatch(Shortcut.Replace(Straight(name), "").Replace("&", ""), @"\A\W*выход\W*\z", Any);

    /// <summary>Подпись одним видом: без невидимых знаков, без широких букв, без чужих букв внутри слова.</summary>
    internal static string Straight(string name)
    {
        if (name.All(c => c < 128)) return name;
        var clean = new StringBuilder();
        foreach (char c in name.Normalize(NormalizationForm.FormKC))
            if (CharUnicodeInfo.GetUnicodeCategory(c) is not (UnicodeCategory.Format or UnicodeCategory.OtherNotAssigned)) clean.Append(c);
        return Regex.Replace(clean.ToString(), @"\p{L}+", word =>
        {
            int cyrillic = word.Value.Count(c => c is >= 'Ѐ' and <= 'ӿ'), latin = word.Value.Count(c => c < 128);
            if (cyrillic == 0 || latin == 0) return word.Value;
            const string ours = "АаВЕеКкМмНОоРрСсТтуХх", theirs = "AaBEeKkMmHOoPpCcTtyXx";
            (string from, string to) = cyrillic >= latin ? (theirs, ours) : (ours, theirs);
            return new string(word.Value.Select(c => from.IndexOf(c) is >= 0 and var i ? to[i] : c).ToArray());
        });
    }
}
