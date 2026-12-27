import QtQuick
import QtTest
import "../../src/desktop/pet"

Item {
    width: 640
    height: 360
    Desk {
        id: desk
        anchors.fill: parent
        mood: "sleep"
        said: "Поручений нет"
    }
    SignalSpy { id: decided; target: desk; signalName: "decided" }
    SignalSpy { id: closed; target: desk; signalName: "closed" }
    SignalSpy { id: halted; target: desk; signalName: "halted" }
    SignalSpy { id: wrote; target: desk; signalName: "wrote" }
    SignalSpy { id: opened; target: desk; signalName: "opened" }
    TestCase {
        name: "Pet"
        when: windowShown
        function press(name: string) {
            const button = findChild(desk, name);
            verify(button && button.visible, name);
            mouseClick(button);
        }
        function init() {
            desk.reply = "";
            desk.asking = desk.canStop = false;
            desk.live = null;
            for (const spy of [decided, closed, halted, wrote, opened])
                spy.clear();
        }
        function test_yes_and_no() {
            desk.asked = "поставь калькулятор";
            desk.reply = "Поставить KCalc?";
            desk.asking = true;
            tryVerify(() => findChild(desk, "no").parent.x > findChild(desk, "yes").parent.x);     // кнопки встают в ряд не сразу
            press("yes");
            press("no");
            compare(decided.count, 2);
            compare([decided.signalArguments[0][0], decided.signalArguments[1][0]], [true, false]);
            compare(closed.count, 0);
        }
        function test_plain_answer_has_no_yes() {
            desk.reply = "Просто ответ";
            compare(findChild(desk, "words").text, "Просто ответ");
            verify(!findChild(desk, "yes"));
            mouseClick(findChild(desk, "words"));
            compare(opened.count, 0);              // щелчок по ответу окно не открывает
            press("close");
            compare(closed.count, 1);
            compare(decided.count, 0);
        }
        function test_stop_only_while_working() {
            const stop = findChild(desk, "stop");
            verify(!stop.visible);
            desk.canStop = true;
            verify(!stop.visible);                 // рук на экране ещё нет, закрывать нечего
        }
        function test_letter() {
            const field = findChild(desk, "field");
            mouseClick(field);
            keyClick("h");
            keyClick("i");
            keyClick(Qt.Key_Return);
            compare(wrote.count, 1);
            compare(wrote.signalArguments[0][0], "hi");
            field.text = "   ";
            keyClick(Qt.Key_Return);
            compare(wrote.count, 1);
        }
    }
}
