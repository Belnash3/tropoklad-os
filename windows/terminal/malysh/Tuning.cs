using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Text.RegularExpressions;
using Tropo.Terminal.Malysh;

namespace Tropo.Terminal;

/// <summary>
/// Настройки Windows. Обычные малыш переключает сам. Судим по внутреннему имени переключателя, оно одно на любом языке.
/// Безопасность, доступы, обновления, сброс и учётные записи только показывает. Незнакомое место: решает человек.
/// </summary>
public static partial class Permit
{
    static readonly Regex Easy = new(@"^SystemSettings_(?:Audio|Display|AdvancedGraphics|Personalize_(?!AccountPicture)|WallpaperMotion|DesktopTaskbar|Taskbar|Start_|MultiTasking|Notifications|QuietMoments|QuietHours|"
        + @"BatterySaver|PowerActions|PowerTimeouts|PowerAndSleep_(?:DisplayOff|Standby|Sleep)|VirtualDesktops|PowerAndBattery|Gaming_(?!GamingPosture)|Video|Accessibility|EaseOfAccess|Input_Mouse|Input_Touch_(?!EnableTouchPad)|Devices_Pen|Autoplay|Speech_TextToSpeech|Keyboard|DateTime_(?:Timezone|DateTimeFormats))", Any);

    static readonly Regex Grave = new(@"^SystemSettings_(?:CapabilityAccess|Privacy|InputPersonalization|MusUpdate|Flights|DeliveryOptimization|Misc_|Activation|Users|SyncSettings|Personalize_AccountPicture|WorkAccess|Workplace|"
        + @"Lockdown|SecureAssessment|AssignedAccess|RemoteDesktop|Proxy|Vpn|AdvancedSharing|Connections_(?!InternetSharing)|StorageSense(?!_SaveLocations)|Startup_|Optional_Features|AppsFeatures|Apps_|A9|Search|Cortana|Clipboard|"
        + @"PowerAndSleep_HumanPresence|SharedExperiences|Device_Phone|Maps_Delete|Troubleshoot|Advanced_|Developer|FindMy|DeviceEncryption|Defender)", Any);

    public static bool Tuner(string exe) => exe.Equals(Settings, StringComparison.OrdinalIgnoreCase);

    /// <summary>Сброс, перезапуск, установка и масштаб до 500 %: на какой бы странице ни стояло, только показываем.</summary>
    static readonly Regex Fresh = new("Reset|Restart|Reboot|Shutdown|Install|CustomScaling", Any);

    /// <summary>Стоит среди обычного, но пишет экран, слушает микрофон, отправляет данные или меняет экран входа: спрашиваем.</summary>
    static readonly Regex Doubt = new("AlwaysLogging|OnlineServices|BeforeSignIn|OnLogonDesktop|SpeechRecognition|BackgroundRecording|RecordedAudio|AboveLock|LogonScreen|ReplaceCommandPrompt", Any);

    /// <summary>Кнопки и ссылки, которые можно нажать молча: переходы внутри настроек и то, что видно сразу. Остальные спрашивают.</summary>
    static readonly Regex Passage = new(@"Link(?:_|$)|(?<!^System)Settings(?:_|$)|AdvancedDisplay|TextScalingDesktop_Button|LinkToPlaces|SystemIcons|SelectIcons|_Detect_|ManualToggle|Magnification_Zoom|Themes_(?:Background|Color|MouseCursor|Sounds)_|QuietMoments_On_|ImagePicker|CustomColors?_|PreviewButton", Any);
    static readonly Regex Out = new("Store|LearnMore|LearnHow|Troubleshoot|Download|Delete|Remove|Privacy", Any);

    /// <summary>Обычная настройка: переключатель, список, ползунок или поле.</summary>
    static bool Plain(string id) => Easy.IsMatch(id) && !Grave.IsMatch(id) && !Fresh.IsMatch(id) && !Doubt.IsMatch(id);

    /// <summary>Переход в другой раздел: сам ничего не меняет.</summary>
    internal static bool Section(Thing t) => t.Kind == "ListItem" && t.Id.StartsWith("SettingsPage", StringComparison.Ordinal) || t.Kind == "Button" && t.Id == Hands.Home;

    static bool Knob(Thing t) => t.On || t.Off || t.Kind is "CheckBox" or "RadioButton" or "Slider" or "ComboBox" or "Spinner";

    // Подпись на кнопке предлагает обратное действие.
    internal static string ManualState(Thing t) => Tuner(t.Program) && t.Kind == "Button" && t.Id.IndexOf("ManualToggle", StringComparison.OrdinalIgnoreCase) >= 0
        ? t.Name.Trim().ToLowerInvariant() switch
        {
            "выключить сейчас" or "отключить сейчас" or "turn off now" => "включено",
            "включить сейчас" or "turn on now" => "выключено",
            _ => "",
        } : "";

    /// <summary>Место кнопки. В Windows 10 «включить» и «выключить» это две разные кнопки на одном месте.</summary>
    internal static string Spot(Thing t) => ManualState(t) == "" ? t.Id : Regex.Replace(t.Id, "(?<=ManualToggle)(?:On|Off)(?=_|$)", "", Any);

    /// <summary>В Windows 10 закрытый список показывает выбранную строку отдельной кнопкой. Щелчок по ней раскрывает сам список.</summary>
    internal static bool Face(Thing list, Thing t) => list.Kind == "ComboBox" && t.Kind == "ListItem" && t.On && !t.Id.StartsWith("S", StringComparison.Ordinal) && Tuner(list.Program) && Tuner(t.Program)
        && Rectangle.Inflate(list.Box, 2, 2).Contains(t.Box);

    /// <summary>Выбранную строку закрытого списка показываем как его значение, а не как отдельное место.</summary>
    internal static void Fold(View view)
    {
        if (!Tuner(view.Exe)) return;
        foreach (Thing list in view.Things.Where(t => t.Kind == "ComboBox").ToList())
        {
            List<Thing> faces = view.Things.Where(t => Face(list, t)).ToList();
            if (faces.Count != 1) continue;
            if (list.Text.Trim() == "") list.Text = faces[0].Name;
            view.Things.Remove(faces[0]);
        }
    }

    /// <summary>Меняет ли это саму Windows: такое запоминаем, чтобы сказать человеку, что было и что стало.</summary>
    public static bool Turns(Thing t) => Tuner(t.Program) && !Section(t) && (Knob(t) || ManualState(t) != "");

    static Verdict Tune(View view, Thing t, Rectangle screen)
    {
        if (t.Box.Width <= 0 || t.Box.Height <= 0 || !screen.IntersectsWith(t.Box)) return Verdict.Fix($"«{Short(t.Name)}» не видно на экране.");
        if (Grave.IsMatch(t.Id) || Fresh.IsMatch(t.Id) && Tuner(t.Program)) return Verdict.No($"«{Short(t.Name)}» в окне «{Text.Settings}» меняешь только ты.");
        // Имя с «разрешить» у звука уведомлений ничего страшного не значит: переключателю обычной страницы верим по внутреннему имени.
        if (!view.Grave && Plain(t.Id) && Knob(t)) return Verdict.Go;
        // «Завершение работы» в списке «Что делает кнопка питания» ничего не выключает: это значение настройки.
        if (Human.IsMatch(t.Name) || Secret.IsMatch(t.Name) || Agent.IsMatch(t.Name) || PowersOff(t.Name) == Ruling.No && !Section(t) && ManualState(t) == "" && !Unplugs.IsMatch(t.Name) && (view.Grave || !Row(view, t))) return Verdict.No($"«{Short(t.Name)}» нажимаешь только ты.");
        if (Section(t) || t.Kind == "Edit" && Seek.IsMatch(t.Name)) return Verdict.Go;
        if (!view.Grave && (Plain(t.Id) && Passage.IsMatch(t.Id) && !Out.IsMatch(t.Id) || Row(view, t))) return Verdict.Go;
        if (Shown(view)) return Verdict.No($"На этой странице окна «{Text.Settings}» я только показываю. Нажмёшь ты.");
        if (Nod.IsMatch(t.Name)) return Consent(view, t.Name);
        return Verdict.Ask($"Нажать «{Short(t.Name == "" ? "кнопку без названия" : t.Name)}» в окне «{Text.Settings}»? Если настройка изменится, вернуть её придётся вручную.");
    }

    internal static string Same(Thing t) => t.Kind + "\0" + t.Id + "\0" + t.Name;

    /// <summary>Список раскрыт: на экране есть его строки. Прокрутка сейчас двигает их, а не страницу.</summary>
    internal static bool Unfolded(View view) => view.Things.Any(t => Row(view, t));

    /// <summary>Строка выпавшего списка своего имени не имеет: верим ей сразу после нажатия на сам список и только под ним.</summary>
    static bool Row(View view, Thing t) => view.Last is { Kind: "ComboBox" } list && !view.Before.Contains(Same(t)) && Plain(list.Id) && t.Kind == "ListItem" && !t.Id.StartsWith("S", StringComparison.Ordinal)
        && (t.Box.Left + t.Box.Right) / 2 is var middle && middle >= list.Box.Left - 24 && middle <= list.Box.Right + 24;

    /// <summary>Страница, где малыш только показывает: так записано в списке или видно по соседним переключателям.</summary>
    static bool Shown(View view) => view.Grave || view.Things.Any(x => Grave.IsMatch(x.Id) && Knob(x) && x.Id.IndexOf("HumanPresence", StringComparison.Ordinal) < 0);   // датчик присутствия стоит среди обычных настроек питания

    /// <summary>Поле в настройках. Правило одно для печати, вставки и стирания. Пусто: можно.</summary>
    static Verdict? Field(View view, Thing field, string question) => !view.Grave && Plain(field.Id) || Seek.IsMatch(field.Name) ? null
        : Grave.IsMatch(field.Id) || Fresh.IsMatch(field.Id) || Shown(view) ? Verdict.No($"Это поле в окне «{Text.Settings}» заполняешь только ты.") : Verdict.Ask(question);

    /// <summary>Стрелки двигают ползунок и листают список значений: правило то же, что у мыши.</summary>
    static Verdict Tune(View view, Thing? focus, string key)
    {
        if (key is "enter" or "space") return Verdict.Fix($"В окне «{Text.Settings}» нажимаю мышью: click.");
        bool moves = key is "left" or "right" or "up" or "down" or "home" or "end" or "pageup" or "pagedown";
        if (!moves) return Verdict.Go;
        if (focus == null) return Verdict.Fix("Не вижу, что выбрано. Посмотри на окно ещё раз.");
        if (!Knob(focus) || !view.Grave && Plain(focus.Id)) return Verdict.Go;
        return Grave.IsMatch(focus.Id) || Fresh.IsMatch(focus.Id) || Shown(view) ? Verdict.No($"«{Short(focus.Name)}» в окне «{Text.Settings}» меняешь только ты.") : Verdict.Ask($"Изменить «{Short(focus.Name)}» в окне «{Text.Settings}»? Если передумаешь, вернуть прежнюю настройку придётся вручную.");
    }
}
