using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;

namespace Tropo.Terminal;

/// <summary>Дальше только человек.</summary>
public sealed class StopException : TropoException
{
    public StopException(string message) : base(message) { }
}

/// <summary>Кнопка, поле или значок, как их видит Windows.</summary>
public class Spot
{
    public Spot(string program, string kind, string id, string name, Rectangle box, bool password = false)
    {
        Program = program;
        Kind = kind;
        Id = id;
        Name = name;
        Box = box;
        Password = password;
    }

    /// <summary>Полный путь к программе, которой принадлежит кнопка.</summary>
    public string Program { get; }
    public string Kind { get; }
    public string Id { get; }
    public string Name { get; }
    public Rectangle Box { get; }
    public bool Password { get; }
}

/// <summary>Единственный вход к нажатию. Запрещено всё, что не разрешено прямо. Близнец permit() из src/tropo/hands.py.</summary>
public static partial class Permit
{
    /// <summary>Нажимаем только в настройках самой Windows. Путь полный: чужая программа с тем же именем не подойдёт.</summary>
    public static readonly string Settings = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows), "ImmersiveControlPanel", "SystemSettings.exe");

    const RegexOptions Any = RegexOptions.IgnoreCase | RegexOptions.CultureInvariant;
    static readonly Regex Secret = new(@"парол|password|passphrase|пин.?код|\bpin\b|cvv|cvc|\bключ|\bkey\b|token|токен|2fa|код из", Any);
    static readonly Regex Human = new(
        @"оплат|купить|покупк|заказ|подписк|перевод|перевест|пожертв|корзин|\bpay|\bbuy|purchase|checkout|order|subscri|donat|transfer|"
        + @"отправ|опубликов|ответить|поделиться|позвонить|\bsend|\bpost\b|publish|reply|share|\bcall\b|submit|"
        + @"удал|стереть|очистить диск|формат|сброс|delete|remove|erase|wipe|format|reset|"
        + @"войти|вход|регистрац|согла|принять|разреш|sign ?in|log ?in|sign ?up|register|agree|accept|allow", Any);

    public static void Press(Spot spot, IEnumerable<Spot> fields, Rectangle screen)
    {
        if (!spot.Program.Equals(Settings, StringComparison.OrdinalIgnoreCase)) throw new StopException("В чужих программах нажимаешь только ты.");
        if (fields.Append(spot).Any(s => s.Password || (s.Kind == "Edit" && Secret.IsMatch(s.Name)))) throw new StopException("Здесь спрашивают пароль или ключ. Введи его сам.");
        if (string.IsNullOrWhiteSpace(spot.Name)) throw new StopException("У кнопки нет названия, вслепую не нажимаю.");
        if (Human.IsMatch(spot.Name) || Secret.IsMatch(spot.Name)) throw new StopException($"«{spot.Name}» нажимаешь только ты.");
        // Переключатели меняют Windows сразу и без «отмени», поэтому руки только переходят по разделам.
        bool section = spot.Kind == "ListItem" && spot.Id.StartsWith("SettingsPage", StringComparison.Ordinal), home = spot.Kind == "Button" && spot.Id == Hands.Home;
        if (!section && !home) throw new StopException($"«{spot.Name}» не раздел в окне «{Text.Settings}». Руки только показывают, менять будешь ты.");
        if (spot.Box.Width <= 0 || spot.Box.Height <= 0 || !screen.Contains(spot.Box)) throw new StopException($"«{spot.Name}» не видно на экране.");
    }
}

/// <summary>Заметил ли компьютер руку человека. Клавиши не перехватываем: Windows сама помнит время последнего ввода.</summary>
public sealed class Watch
{
    const int Jitter = 4;
    readonly Point _start;
    Point _last;
    int _tick;

    public Watch(int tick, Point at)
    {
        _tick = tick;
        _start = _last = at;
    }

    public bool Touched(int tick, Point at)
    {
        if (tick == _tick) return false;
        bool moved = at != _last;
        _tick = tick;
        _last = at;
        // Мышь на столе сама дрожит на точку-другую. Ввод без движения это клавиша, кнопка или колесо.
        return !moved || Math.Abs(at.X - _start.X) > Jitter || Math.Abs(at.Y - _start.Y) > Jitter;
    }
}

/// <summary>Стол, на котором работают руки. Любой его шаг бросает StopException, если человек тронул мышь или клавишу.</summary>
public interface IDesk : IDisposable
{
    Rectangle Screen { get; }
    /// <summary>Открывает страницу настроек Windows.</summary>
    void Settings(string page);
    /// <summary>Ищет в настройках Windows первое из мест, которое видно. Имена внутренние, от языка Windows не зависят. Не дождались: null.</summary>
    Spot? Find(int seconds, params string[] ids);
    /// <summary>Кнопка без внутреннего имени: по любому из названий.</summary>
    Spot? Button(params string[] names);
    /// <summary>Поля ввода в том же окне.</summary>
    IReadOnlyList<Spot> Fields();
    /// <summary>Место видно человеку: его не закрывает другое окно.</summary>
    bool OnTop(Spot spot);
    /// <summary>Плавно везёт зелёный курсор. Настоящую мышь не трогает.</summary>
    void Move(Rectangle to, string caption);
    /// <summary>Показывает нажатие, но ещё не нажимает.</summary>
    void Tap();
    void Press(Spot spot);
    /// <summary>Обводит место рамкой. Человек тронул мышь: показ просто закончен.</summary>
    void Show(Rectangle box, string caption, int seconds);
    /// <summary>Значок на рабочем столе, если его ничто не закрывает.</summary>
    Rectangle? Icon(string name);
    Rectangle? Start();
    /// <summary>Открывает ярлык и ждёт окно программы.</summary>
    Rectangle? Launch(string shortcut, int seconds);
}

/// <summary>Готовые сцены. Своих сцен никто не сочиняет: ни человек фразой, ни нейросеть.</summary>
public sealed class Hands
{
    public const string Hello = "Показываю сам, нажимать не надо. Тронешь мышь или клавишу: остановлюсь. Esc: конец.";

    public const string Home = "HomeButton";
    const string Group = "SettingsPageGroupPCSystem", Audio = "SettingsPageAudio", Volume = "SystemSettings_Audio_Output_VolumeValue_Slider";

    /// <summary>Значок динамика у ползунка: в Windows 10 и в Windows 11, при включённом звуке и при выключенном.</summary>
    static readonly string[] Speaker = { "Отключить общий звук", "Включить общий звук", "Отключить громкость", "Включить громкость" };

    readonly Func<IDesk> _desk;

    public Hands(Func<IDesk> desk) => _desk = desk;

    /// <summary>«Покажи, где включается звук».</summary>
    public string Sound()
    {
        using IDesk desk = _desk();
        desk.Settings("");
        // Окно могло быть уже открыто, и Windows оставляет его на старой странице: смотрим, откуда идти.
        var way = new List<string> { Text.Settings };
        string at = Enter(desk, way, Audio, Group, Home);
        if (at == Home) at = Enter(desk, way, Group);
        if (at == Group) at = Enter(desk, way, Audio);
        // Окно узкое или другая Windows: разделов не видно. Открываем нужную страницу сразу.
        if (at != Audio) desk.Settings("sound");
        Spot? volume = desk.Find(10, Volume);
        if (volume == null) return $"Открыл «{Text.Settings}», но громкости на странице не нашёл. Так бывает, когда Windows не видит динамиков. Напиши «нет звука», проверю сам.";
        Spot? mute = desk.Button(Speaker);
        Rectangle box = mute == null ? volume.Box : Rectangle.Union(mute.Box, volume.Box);
        desk.Move(box, "Вот здесь");
        desk.Show(box, mute == null ? "Громкость здесь, её меняет ползунок." : "Звук включается здесь. Значок динамика выключает звук и включает обратно, ползунок меняет громкость.", 8);
        // Говорим только о том, что человек видел на экране.
        string seen = at == Audio ? $"Показал: {string.Join(", ", way)}." : "Открыл страницу звука и показал громкость.";
        return $"{seen} Сам ничего не менял. Если звука нет, напиши «нет звука»: найду причину.";
    }

    /// <summary>Открывает только что поставленную программу и показывает её.</summary>
    public string Program(string name, string shortcut)
    {
        using IDesk desk = _desk();
        string title = Path.GetFileNameWithoutExtension(shortcut), where = "";
        if (desk.Icon(title) is { } icon)
        {
            desk.Move(icon, $"{name} теперь здесь, на рабочем столе");
            desk.Tap();
            where = $"Значок «{title}» лежит на рабочем столе.";
        }
        else if (desk.Start() is { } start)
        {
            desk.Move(start, $"{name} теперь в меню «Пуск»");
            desk.Tap();
            where = $"Искать её в меню «Пуск»: «{title}».";
        }
        if (desk.Launch(shortcut, 25) is not { } window) return $"{where} Открыл, но окна не дождался: бывает, что первый запуск долгий.".Trim();
        desk.Move(window, $"{name} открылась");
        desk.Show(window, $"Это {name}. Если она о чём-то спрашивает, отвечай сам: за тебя я не соглашаюсь.", 8);
        return $"{name} открыта. {where}".Trim();
    }

    /// <summary>Доезжает до первого раздела, который видно, и открывает его. Возвращает его имя, а если ничего нет, пустую строку.</summary>
    static string Enter(IDesk desk, List<string> way, params string[] ids)
    {
        Spot? spot = desk.Find(6, ids);
        if (spot == null) return "";
        desk.Move(spot.Box, $"Открываю «{spot.Name}»");
        desk.Tap();
        // Пока ехали, страница могла сдвинуться или смениться: смотрим заново и только потом нажимаем.
        spot = desk.Find(1, spot.Id);
        if (spot == null) return "";
        Permit.Press(spot, desk.Fields(), desk.Screen);
        if (!desk.OnTop(spot)) throw new StopException($"«{spot.Name}» закрыто другим окном, вслепую не нажимаю. Убери окно и попроси ещё раз.");
        desk.Press(spot);
        if (spot.Id != Home) way.Add(spot.Name);   // «Главная» это шаг назад, в дорогу для человека она не входит
        return spot.Id;
    }
}

/// <summary>Ярлыки программ: по ним узнаём, что появилось после установки.</summary>
public static class Shortcuts
{
    static readonly Regex Extra = new(@"uninstall|удал|reset|сброс|skinned|help|справк|readme|website|сайт|документ|documentation|release|licen[sc]e|лиценз|safe mode", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);

    static readonly Environment.SpecialFolder[] Desktops = { Environment.SpecialFolder.CommonDesktopDirectory, Environment.SpecialFolder.DesktopDirectory };

    public static HashSet<string> All()
    {
        var found = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (Environment.SpecialFolder place in Desktops) Add(place, SearchOption.TopDirectoryOnly);
        Add(Environment.SpecialFolder.CommonPrograms, SearchOption.AllDirectories);
        Add(Environment.SpecialFolder.Programs, SearchOption.AllDirectories);
        return found;

        void Add(Environment.SpecialFolder place, SearchOption depth)
        {
            string folder = Environment.GetFolderPath(place);
            if (folder == "" || !Directory.Exists(folder)) return;
            try { found.UnionWith(Directory.GetFiles(folder, "*.lnk", depth)); }
            catch (Exception e) when (e is IOException or UnauthorizedAccessException) { }
        }
    }

    /// <summary>Главный ярлык из новых: сначала со стола, потом с самым коротким именем.</summary>
    public static string? Best(IEnumerable<string> fresh)
    {
        string[] desktops = Desktops.Select(Environment.GetFolderPath).Where(d => d != "").ToArray();
        return fresh.Where(f => !Extra.IsMatch(Path.GetFileNameWithoutExtension(f)))
            .OrderBy(f => desktops.Contains(Path.GetDirectoryName(f), StringComparer.OrdinalIgnoreCase) ? 0 : 1)
            .ThenBy(f => Path.GetFileName(f).Length).ThenBy(f => f, StringComparer.Ordinal).FirstOrDefault();
    }
}
