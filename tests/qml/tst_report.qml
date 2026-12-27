import QtQuick
import QtTest
import "../../src/desktop/window"

Item {
    width: 800
    height: 800
    Talk {
        id: talk
        property string command: ""
        property string reply: ""
        function send(command, file, text) {
            talk.command = command;
        }
        function answer(yes) {
            talk.reply = yes ? "да" : "нет";
        }
    }
    Report {
        id: card
        conversation: talk
        width: 600
    }
    SignalSpy { id: collected; target: card; signalName: "collect" }
    TestCase {
        name: "Report"
        when: windowShown
        function cleanup() {
            card.prompt.close();
            tryCompare(card.prompt, "visible", false);
            talk.busy = false;
            talk.live = [];
            talk.question = "";
            talk.reportPath = "";
            collected.clear();
        }
        function test_idle() {
            verify(findChild(card, "collectReport").visible);
            compare(findChild(card, "savedReport").visible, false);
            compare(findChild(card, "reportProgress").visible, false);
        }
        function test_words_go_as_private_file() {
            findChild(card, "collectReport").click();
            tryCompare(card.prompt, "opened", true);
            findChild(card, "reportWords").text = "  после обновления пропал звук  ";
            findChild(card, "collectWords").click();
            tryCompare(card.prompt, "visible", false);
            compare(collected.count, 1);
            compare(collected.signalArguments[0][0], "после обновления пропал звук");
            compare(findChild(card, "reportWords").text, "");
        }
        function test_words_may_be_empty() {
            findChild(card, "collectReport").click();
            tryCompare(card.prompt, "opened", true);
            findChild(card, "collectWords").click();
            compare(collected.count, 1);
            compare(collected.signalArguments[0][0], "");
        }
        function test_cancel_collects_nothing() {
            findChild(card, "collectReport").click();
            tryCompare(card.prompt, "opened", true);
            findChild(card, "reportWords").text = "звук пропал";
            card.prompt.close();
            compare(collected.count, 0);
        }
        function test_report_runs_without_rights() {
            talk.plain(["report", "--lines"], JSON.stringify("звук пропал"));
            verify(talk.busy);
            const parts = talk.command.split(" ");
            compare(parts[0], talk.helper);
            compare(parts[1], "plain");
            compare(parts.slice(-2), ["'report'", "'--lines'"]);
            verify(parts[2].startsWith("key-"));            // слова едут файлом, в команде их нет
            talk.finish("Готово.", false);
        }
        function test_other_commands_keep_rights() {
            talk.start(["fix", "--lines"], "");
            compare(talk.command.split(" ")[1], "start");
            talk.finish("Готово.", false);
        }
        function test_report_is_shown_whole_before_saving() {
            talk.busy = true;
            talk.live = ["Собираю отчёт…", "Отчёт собран, скрыто мест: 3."];
            compare(card.showing, true);
            compare(card.asking, false);
            compare(findChild(card, "reportProgress").visible, true);
            compare(findChild(card, "reportQuestion").visible, false);
            talk.question = "Первая строка отчёта\nПоследняя строка отчёта";
            compare(card.asking, true);
            compare(findChild(card, "reportText").text, talk.question);     // целиком, без сокращения
            compare(findChild(card, "reportQuestion").visible, true);
            compare(findChild(card, "collectReport").visible, false);
        }
        function test_save_and_refuse() {
            talk.busy = true;
            talk.live = ["Собираю отчёт…"];
            talk.question = "Отчёт";
            findChild(card, "saveReport").click();
            compare(talk.reply, "да");
            findChild(card, "keepReport").click();
            compare(talk.reply, "нет");
        }
        function test_saved_file_can_be_opened() {
            talk.hear('{"say": "Собираю отчёт…"}\n{"report": "/home/человек/Отчёт Тропо 2026-12-26 11-20.txt"}\n'
                      + '{"end": "Отчёт сохранён"}\n{"over": true}\n');
            compare(talk.reportPath, "/home/человек/Отчёт Тропо 2026-12-26 11-20.txt");
            compare(talk.busy, false);
            compare(card.showing, false);
            compare(findChild(card, "savedReport").visible, true);
            compare(findChild(card, "collectReport").visible, true);
        }
        function test_refused_report_leaves_nothing_to_open() {
            talk.busy = true;
            talk.hear('{"say": "Собираю отчёт…"}\n{"say": "Пароля не дали: отчёт будет без журнала служб."}\n'
                      + '{"ask": "Отчёт без журнала"}\n');
            compare(talk.question, "Отчёт без журнала");
            compare(card.asking, true);
            compare(findChild(card, "reportQuestion").visible, true);
            compare(findChild(card, "savedReport").visible, false);
            findChild(card, "keepReport").click();
            compare(talk.reply, "нет");
            talk.hear('{"end": "Отчёт не сохранил."}\n{"over": true}\n');
            compare(talk.busy, false);
            compare(talk.result, "Отчёт не сохранил.");
            compare(talk.reportPath, "");
            compare(findChild(card, "savedReport").visible, false);
        }
    }
}
