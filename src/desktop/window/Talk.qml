// Разговор окна с командой tropo: запуск с правами, ответы, ключи. Общий для «Тропо» и «Знакомства».
import QtQuick
import org.kde.plasma.plasma5support as P5

Item {
    id: talk

    readonly property string helper: "/usr/lib/tropo/window"
    readonly property string folder: Application.arguments[Application.arguments.length - 1]    // личная папка для разговора
    property bool busy: false
    property bool joining: false
    property string previous: ""
    property var live: []               // что агент говорит прямо сейчас
    property string question: ""        // чего он ждёт от человека
    property var selection: null
    property int asked: 0               // на сколько вопросов уже ответили
    property string result: ""
    property bool failed: false
    property string reportPath: ""   // куда сохранён последний отчёт, если его собирали из этого окна
    signal over
    signal crewRows(var rows)

    function quote(text: string): string {
        return "'" + text.replace(/'/g, "'\\''") + "'";
    }

    // Ключ или просьбу кладём в личную папку, а не в команду: команды видны всем программам.
    function start(args: var, key: string) {
        run("start", args, key);
    }

    // Без прав: пароль команда спросит сама и только за то, что иначе не прочитать. Так ходит отчёт:
    // без пароля он всё равно собирается, просто без журнала служб.
    function plain(args: var, key: string) {
        run("plain", args, key);
    }

    function run(how: string, args: var, key: string) {
        if (busy)
            return;
        joining = false;
        busy = true;
        previous = "";
        failed = false;
        live = [];
        question = "";
        asked = 0;
        result = "";
        // Два окна могут заполнять формы одновременно, ещё до захвата замка помощником.
        const file = !key ? "" : name();
        send(helper + " " + how + " " + (file ? file + " " : "") + args.map(quote).join(" "), file, key);
    }

    // Обычный Codex в терминале. Просьба тоже файлом: команда с правами остаётся в журнале целиком.
    function terminal(args: var, text: string) {
        const file = text ? name() : "";
        send(helper + " terminal " + (file ? file + " " : "") + args.map(quote).join(" "), file, text);
    }

    function name(): string {
        return "key-" + Date.now() + "-" + Math.floor(Math.random() * 1e9);
    }

    function send(command: string, file: string, text: string) {
        if (!text) {
            shell.connectSource(command);
            return;
        }
        const put = new XMLHttpRequest();
        put.onreadystatechange = () => {
            if (put.readyState === XMLHttpRequest.DONE)
                shell.connectSource(command);
        };
        put.open("PUT", "file://" + folder + "/" + file);
        put.send(text + "\n");
    }

    function connectCodex(url: string, model: string, key: string) {
        const site = url.trim() || "https://api.openai.com/v1";
        if (site.startsWith("http"))
            start(["codex", "connect", "--lines", "--url", site, "--model", model.trim()], key.trim());
        else                                // вдруг в поле адреса попал ключ: в команду его не пускаем
            finish("Адрес сервиса должен начинаться с https://", true);
    }

    function choose(answer: string) {
        if (!selection)
            return;
        asked += 1;
        selection = null;
        shell.connectSource(helper + " answer " + quote(answer));
    }

    function answer(yes: bool) {
        if (!question)
            return;
        asked += 1;
        question = "";
        shell.connectSource(helper + " answer " + (yes ? "да" : "нет"));
    }

    // Окно открыли, а прошлый разговор ещё идёт: подхватываем.
    function join() {
        if (busy || joining)
            return;
        previous = "";
        joining = true;
        shell.connectSource(helper + " read join");
    }

    function finish(text: string, bad: bool) {
        joining = false;
        poll.stop();
        busy = false;
        question = "";
        selection = null;
        result = text;
        failed = bad;
        over();
    }

    function hear(out: string) {
        if (out === previous)
            return;
        previous = out;
        const said = [], asks = [], plain = [];
        let done = false, fail = 0, end = "";
        for (const line of out.split("\n").filter(Boolean)) {
            let e;
            try {
                e = JSON.parse(line);
            } catch (x) {
                plain.push(line);           // отмена и согласие отвечают обычным текстом
                continue;
            }
            if (!e || typeof e !== "object") {
                plain.push(line);
                continue;
            }
            if (e.crew !== undefined)
                crewRows(e.crew);
            if (e.say !== undefined) {
                // Ход закачки: одна строка, новая встаёт на место прежней.
                if (String(e.say).startsWith("Скачано ") && String(said[said.length - 1]).startsWith("Скачано "))
                    said.pop();
                said.push(e.say);
            }
            if (Array.isArray(e.models))
                asks.push(e);
            if (e.ask !== undefined)
                asks.push(e.ask);
            if (e.confirmed)
                asked = Math.max(asked, asks.length);
            if (e.end !== undefined)
                end = String(e.end ?? "");
            if (e.fail !== undefined)
                fail = e.fail;
            if (e.over)
                done = true;
            if (e.report !== undefined)
                talk.reportPath = e.report;
        }
        if (JSON.stringify(said) !== JSON.stringify(live))
            live = said;
        const pending = !done && asks.length > asked ? asks[asks.length - 1] : "";
        if (pending)
            asked = asks.length - 1;
        question = typeof pending === "string" ? pending : "";
        const next = pending && typeof pending === "object" ? pending : null;
        if (JSON.stringify(next) !== JSON.stringify(selection))
            selection = next;
        // При ошибке записи оставляем отчёт для копирования.
        if (done && said[0] === "Собираю отчёт…" && end.startsWith("Не смог сохранить отчёт") && asks.length) {
            reportPath = "";
            finish(end.replace("Отчёт выше, скопируй его оттуда.", "Скопируй текст ниже.") + "\n\n" + asks[0], true);
            return;
        }
        if (done)
            // 126 и 127: человек закрыл окно с паролем.
            finish(fail === 126 || fail === 127 ? "Без пароля ничего не меняю." : end || plain.join("\n") || (fail ? "Не вышло." : "Готово."), fail !== 0);
    }

    P5.DataSource {
        id: shell
        engine: "executable"
        onNewData: (source, data) => {
            disconnectSource(source);
            if (source.startsWith(talk.helper + " start ") || source.startsWith(talk.helper + " plain ")) {
                if (!talk.busy)
                    return;
                if (data["exit code"] === 0)
                    poll.start();
                else if (data["exit code"] === 1)
                    talk.finish("Тропо занят другим делом. Закончит, попробуй ещё раз.", true);
                else
                    talk.finish("Не удалось начать работу. Проверь свободное место и попробуй снова.", true);
            } else if (source.startsWith(talk.helper + " terminal ")) {
                if (data["exit code"] !== 0 && !talk.busy)
                    talk.finish("Не удалось открыть терминал для Codex.", true);
            } else if (source.startsWith(talk.helper + " answer ") && data["exit code"] !== 0 && talk.busy) {
                talk.asked = Math.max(0, talk.asked - 1);
                talk.previous = "";
                talk.live = talk.live.concat(["Ответ не дошёл. Попробуй ещё раз."]);
            } else if (source === talk.helper + " read" || source === talk.helper + " read join") {
                const initial = source.endsWith(" join");
                if (initial ? !talk.joining : !talk.busy)
                    return;
                talk.joining = false;
                if (data["exit code"] !== 0 || (!initial && !data.stdout)) {
                    talk.finish("Не удалось узнать, как идёт работа. Открой Тропо ещё раз.", true);
                    return;
                }
                if (initial && data.stdout && (!data.stdout.includes('{"over": true}') || data.stdout.includes('"interrupted":true'))) {
                    talk.busy = true;
                    poll.start();
                }
                if (talk.busy || (!talk.result && data.stdout.includes("Проверяю обновления Arch…")))
                    talk.hear(data.stdout);
            }
        }
    }

    Timer {
        id: poll
        interval: 700
        repeat: true
        onTriggered: shell.connectSource(talk.helper + " read")
    }
}
