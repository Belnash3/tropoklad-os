// Следопыт на рабочем столе. Пока Тропо работает или ждёт ответа, стол выходит поверх окон, потом возвращается на место.
// Сам ничего не опрашивает: о переменах сообщает служба tropo-pet, а в покое он стоит неподвижно.
import QtQuick
import QtQuick.Layouts
import QtQuick.Window
import org.kde.layershell as LayerShell
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasma5support as P5
import org.kde.plasma.plasmoid
import org.kde.plasma.workspace.dbus as DBus

PlasmoidItem {
    id: root

    readonly property string command: "tropo pet --json"
    readonly property bool small: Plasmoid.configuration.small
    property string mood: "sleep"
    property string said: ""
    property var next: null
    property var live: null
    property string verdict: ""                    // чем кончилась проверка поставленной программы
    property bool trying: false
    property string draft: ""                      // недописанное в поле у рук
    property string asked: ""                      // что спросили из поля
    property string reply: ""                      // что он ответил
    property string question: ""                   // команда вопроса, пока он думает
    property bool asking: false                    // ждёт «Да» или «Нет»
    property bool ring: false                      // пришло напоминание: две минуты показываем поверх окон
    readonly property string helper: "/usr/lib/tropo/malysh --json "
    property string hearing: ""                    // с ним говорят голосом: что показать на мониторе
    readonly property bool busy: live !== null || hearing || ring || mood === "work" || mood === "ask"

    function ask() {
        shell.connectSource(command);
    }

    function go(change: var) {
        if (live)
            live = Object.assign({}, live, change);
    }

    function show(now: var) {
        again.stop();
        if (now.until) {
            again.interval = Math.max(1000, now.until * 1000 - Date.now() + 500);
            again.start();
        }
        // Поставили программу: один раз открываем её за своим столом и смотрим, запускается ли. Свёрнутый не показывает ничего.
        if (now.open && now.id > Plasmoid.configuration.tried) {
            Plasmoid.configuration.tried = now.id;
            verdict = "";
            if (!small) {
                trying = true;
                said = "Проверяю, запускается ли";
                mood = "work";
                shell.connectSource("tropo try " + now.open.replace(/[^\w@.+-]/g, ""));
            }
        }
        if (trying && now.state !== "work" && now.state !== "ask")
            return;                                // радость одна, после проверки
        if (verdict && now.open && now.id === Plasmoid.configuration.tried)
            return;
        verdict = "";
        next = now;
        // О деле и об удаче говорим сразу, остальное меняем спокойно: иначе он мельтешит.
        if (now.state === "work" || now.state === "ask" || now.state === "happy" || said === "" || now.state === mood)
            apply();
        else
            calm.start();
    }

    // Вопрос из поля у рук. Отвечает src/tropo/malysh, правила там же.
    function put(text: string) {
        if (question)
            return;                                // ещё думает: новое остаётся в поле
        asked = text;
        draft = "";
        send("ask '" + text.replace(/'/g, "'\\''") + "'");
    }

    function send(what: string) {
        if (question)
            return;
        reply = "";
        asking = ring = false;
        question = helper + what;
        shell.connectSource(question);
    }

    function answered(raw: string) {
        try {
            const got = JSON.parse(raw);
            reply = got.text;
            asking = got.ask;
        } catch (e) {
            reply = "Не вышло ответить. Попробуй ещё раз.";
        }
    }

    // Напоминания: заодно заводит те, что пропали вместе с перезагрузкой. Свёрнутый молчит, тогда придёт обычное уведомление.
    function remind() {
        if (!small)
            shell.connectSource(helper + "news");
    }

    function reminded(raw: string) {
        let text = "";
        try {
            text = JSON.parse(raw).text;
        } catch (e) {}
        if (!text)
            return;
        if (reply)
            reply = "Напоминание: " + text + "\n\n" + reply;    // вопрос с «Да» и «Нет» не затираем
        else {
            asked = "Напоминание";
            reply = text;
        }
        ring = true;
    }

    function apply() {
        calm.stop();
        said = next.text;
        mood = next.state;
    }

    toolTipMainText: "Тропо"
    toolTipSubText: said
    toolTipTextFormat: Text.PlainText
    Plasmoid.icon: "tropo"
    Plasmoid.backgroundHints: PlasmaCore.Types.NoBackground
    preferredRepresentation: fullRepresentation

    P5.DataSource {
        id: shell
        engine: "executable"
        onNewData: (source, data) => {
            disconnectSource(source);
            if (source === root.question) {
                root.question = "";
                root.answered(data.stdout);
                return;
            }
            if (source === root.helper + "news") {
                root.reminded(data.stdout);
                return;
            }
            if (source.startsWith("tropo try ")) {
                root.trying = false;
                if (data["exit code"] === 3) {     // проверить не вышло, но программа тут ни при чём
                    root.ask();
                    return;
                }
                root.verdict = (data.stdout || data.stderr).trim().split("\n").pop();
                root.said = root.verdict;
                root.mood = data["exit code"] === 0 ? "happy" : "trouble";
                return;
            }
            if (source !== root.command || data["exit code"] !== 0)
                return;
            try {
                root.show(JSON.parse(data.stdout));
            } catch (e) {
                console.warn("Следопыт:", e);
            }
        }
    }
    DBus.SignalWatcher {
        busType: DBus.BusType.Session
        service: "org.freedesktop.systemd1"
        path: "/org/freedesktop/systemd1"
        iface: "org.freedesktop.systemd1.Manager"
        function dbusJobRemoved(id: var, job: var, unit: string) {
            if (unit === "tropo-pet.service")
                root.ask();
            else if (unit.startsWith("tropo-napomni-") && unit.endsWith(".service"))
                root.remind();
        }
        // Остальные сигналы не нужны, но без приёмника о каждом пишется строка в журнал.
        function dbusJobNew() {}
        function dbusUnitNew() {}
        function dbusUnitRemoved() {}
    }
    DBus.SignalWatcher {
        busType: DBus.BusType.Session
        service: "org.tropoklad.Hands"
        path: "/org/tropoklad/Hands"
        iface: "org.tropoklad.Hands"
        function dbusScreen(node: var) { root.live = { node: Number(node), x: 40, y: 40, ms: 1, clicks: 0, said: "", near: false }; }
        function dbusSay(said: string) { root.go({ said: said }); }
        function dbusMove(x: real, y: real, ms: int) { root.go({ x: x, y: y, ms: ms }); }
        function dbusClick() { root.go({ clicks: root.live.clicks + 1, near: true }); }
        function dbusOver() { root.live = null; }
    }
    DBus.SignalWatcher {
        busType: DBus.BusType.Session
        service: "org.tropoklad.Voice"
        path: "/org/tropoklad/Voice"
        iface: "org.tropoklad.Voice"
        function dbusNow(text: string) { root.hearing = text; }
        function dbusHeard() {}
    }
    DBus.DBusServiceWatcher {
        busType: DBus.BusType.Session
        watchedService: "org.tropoklad.Voice"
        onRegisteredChanged: if (!registered) root.hearing = ""
    }
    DBus.DBusServiceWatcher {                       // руки упали и не попрощались
        busType: DBus.BusType.Session
        watchedService: "org.tropoklad.Hands"
        onRegisteredChanged: if (!registered) root.live = null
    }
    Component.onCompleted: {
        DBus.SessionBus.asyncCall({
            service: "org.freedesktop.systemd1",
            path: "/org/freedesktop/systemd1",
            iface: "org.freedesktop.systemd1.Manager",
            member: "Subscribe"
        });
        remind();
    }
    Timer { interval: 120000; running: root.ring; onTriggered: root.ring = false }      // напоминание повисело сверху и вернулось на стол
    Timer { id: calm; interval: 15000; onTriggered: root.apply() }
    Timer { id: again; onTriggered: root.ask() }
    Timer { interval: 1800000; running: true; repeat: true; triggeredOnStart: true; onTriggered: root.ask() }     // срок ключа выходит без событий

    fullRepresentation: Item {
        id: place

        Layout.minimumWidth: 128 * 2
        Layout.minimumHeight: 72 * 2
        Layout.preferredWidth: 128 * 3
        Layout.preferredHeight: 72 * 3

        component Here: Desk {
            mood: root.live ? "hands" : root.hearing ? "listen" : root.question ? "work" : root.asking || root.ring ? "ask" : root.mood
            said: root.hearing || (root.question ? root.question === root.helper + "yes" ? "Делаю" : "Думаю" : root.said)
            live: root.live
            draft: root.draft
            onDrafted: text => root.draft = text
            onWrote: text => root.put(text)
            asked: root.asked
            reply: root.reply
            asking: root.asking
            onDecided: yes => root.send(yes ? "yes" : "no")
            canStop: root.question !== ""
            onHalted: shell.connectSource(root.helper + "stop")
            onClosed: {
                root.reply = "";
                root.ring = false;
            }
            onOpened: shell.connectSource("/usr/lib/tropo/window open")
            onFolded: Plasmoid.configuration.small = !Plasmoid.configuration.small
            onRemoved: Plasmoid.internalAction("remove").trigger()
        }

        readonly property int px: Math.max(1, Math.floor(Math.min(width / 128, height / 72)))

        Here {
            id: here
            anchors { right: parent.right; bottom: parent.bottom }
            width: 128 * place.px
            height: 72 * place.px
            small: root.small
            visible: !above.visible
        }
        Window {
            id: above

            readonly property point at: { place.x; place.y; return visible || root.busy ? here.mapToItem(null, 0, 0) : Qt.point(0, 0); }

            visible: root.busy && !root.small
            width: here.width
            height: here.height
            color: "transparent"
            title: "Тропо"
            LayerShell.Window.scope: "tropo-pet"
            LayerShell.Window.layer: LayerShell.Window.LayerTop
            LayerShell.Window.anchors: LayerShell.Window.AnchorTop | LayerShell.Window.AnchorLeft
            LayerShell.Window.margins { left: above.at.x; top: above.at.y }
            LayerShell.Window.exclusionZone: -1
            LayerShell.Window.activateOnShow: false
            // Клавиатуру берём, только когда мышь на поле: сам по себе Тропо ввод у других окон не отнимает.
            LayerShell.Window.keyboardInteractivity: front.wantsKeys ? LayerShell.Window.KeyboardInteractivityOnDemand
                                                                    : LayerShell.Window.KeyboardInteractivityNone

            Here { id: front; anchors.fill: parent }
        }
    }
}
