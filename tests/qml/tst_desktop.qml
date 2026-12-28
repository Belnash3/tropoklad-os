import QtQuick
import QtQuick.Controls as QQC
import QtTest
import org.kde.plasma.plasma5support as P5
import "../../src/desktop/window" as Assistant
import "../../src/desktop/pet" as Pet

TestCase {
    id: test
    name: "Desktop"
    when: windowShown
    width: 640
    height: 460
    visible: true

    Assistant.Talk { id: talk }
    Assistant.ModelChoice { id: choice; conversation: talk }
    Assistant.KeyForm { id: form }
    Assistant.Report { id: report; conversation: talk }
    SignalSpy { id: requests; target: report; signalName: "collect" }
    Pet.Answer {
        id: answer
        anchors.fill: parent
        px: 3
        asked: "Вопрос"
        reply: "Строка\n".repeat(100)
        asking: true
    }
    SignalSpy { id: decisions; target: answer; signalName: "decided" }

    function test_models() {
        talk.busy = true;
        talk.asked = 0;
        const log = '{"models":["a","b"]}\n';
        talk.hear(log);
        tryVerify(() => choice.Window.activeFocusItem instanceof QQC.ComboBox);
        talk.hear(log + '{"confirmed":true}\n');
        compare(talk.selection, null);
        talk.hear(log + '{"confirmed":true}\n{"models":[]}\n');
        tryVerify(() => choice.Window.activeFocusItem instanceof QQC.TextField);
        talk.finish("", false);
    }

    function test_poll() {
        const source = Array.from(talk.data).find(x => x instanceof P5.DataSource);
        const timer = Array.from(talk.data).find(x => x instanceof Timer);
        talk.busy = true;
        source.newData(talk.helper + " start test", {"exit code": 0});
        verify(timer.running);
        source.newData(talk.helper + " read join", {"exit code": 0, stdout: '{"over": true}'});
        verify(talk.busy);
        source.newData(talk.helper + " read", {"exit code": 0, stdout: ""});
        verify(!timer.running && !talk.busy && talk.failed);
    }

    function test_questions() {
        talk.busy = true;
        talk.asked = 0;
        const log = '{"ask":"Первый?"}\n{"confirmed":true}\n{"ask":"Второй?"}\n';
        talk.hear(log);
        compare(talk.question, "Второй?");
        talk.asked++;
        talk.question = "";
        talk.hear(log + '{"say":"Работаю"}\n');
        compare(talk.question, "");
        talk.hear(log + '{"end":"Нет места"}\n{"fail":1}\n{"over":true}\n');
        verify(!talk.busy && talk.failed);
        compare(talk.result, "Нет места");
    }

    function test_collectOnce() {
        report.prompt.open();
        tryCompare(report.prompt, "opened", true);
        const field = findChild(report.prompt.contentItem, "reportWords");
        const button = findChild(report.prompt.contentItem, "collectWords");
        tryCompare(field, "activeFocus", true);
        keyClick(Qt.Key_Tab);
        verify(button.activeFocus);
        button.click();
        button.click();
        compare(requests.count, 1);
        tryCompare(report.prompt, "visible", false);
    }

    function test_report() {
        talk.busy = true;
        talk.reportPath = "/old";
        talk.hear('{"say":"Собираю отчёт…"}\n{"ask":"Текст отчёта"}\n{"end":"Не смог сохранить отчёт: нет места"}\n{"over":true}\n');
        verify(talk.failed && !talk.busy);
        compare(talk.reportPath, "");
        verify(talk.result.includes("нет места") && talk.result.includes("Текст отчёта"));
    }

    function test_answer() {
        const words = findChild(answer, "words");
        words.parent.parent.contentY = 120;
        answer.visible = false;
        answer.visible = true;
        compare(words.parent.parent.contentY, 120);
        answer.reply = "Другой ответ\n".repeat(100);
        compare(words.parent.parent.contentY, 0);
        const yes = findChild(answer, "yes").parent;
        yes.forceActiveFocus();
        keyClick(Qt.Key_Tab);
        verify(findChild(answer, "no").parent.activeFocus);
        verify(answer.activeFocus);
        keyClick(Qt.Key_Space);
        compare(decisions.count, 1);
        compare(decisions.signalArguments[0][0], false);
    }

    function test_keyForm() {
        form.fill({page: "https://example.org", name: "Сервис", url: "https://example.org/v1",
                   model: "", expires: "", warn: "предупреждение ".repeat(100)});
        tryCompare(form, "opened", true);
        const scroll = form.contentItem as Assistant.FocusScroll;
        tryVerify(() => scroll.contentHeight > scroll.availableHeight);
        verify(form.height <= form.parent.height);
        const field = scroll.current;
        verify(field && field.activeFocus);
        tryVerify(() => field.mapToItem(scroll, 0, field.height).y <= scroll.height);
        verify(field.mapToItem(scroll, 0, 0).y >= 0);
        form.close();
        tryCompare(form, "visible", false);
    }
}
