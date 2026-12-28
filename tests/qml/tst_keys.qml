import QtQuick
import QtTest
import "../../src/desktop/window"

Item {
    width: 800
    height: 800
    KeyForm {
        id: form
        function guessCommand(link: string): string {
            return link.endsWith("/found") ? `echo '{"url":"https://api.example.org/v1"}'` : `echo '{"url":""}'`;
        }
    }
    Talk {
        id: talk
        property string response: ""
        function choose(answer: string) {
            response = answer;
            selection = null;
        }
    }
    ModelChoice { id: choice; conversation: talk; width: 600 }
    SignalSpy { id: sent; target: form; signalName: "submit" }
    TestCase {
        name: "Keys"
        when: windowShown
        function rows(): Item {
            return findChild(form.contentItem, "rows");
        }
        function fields() {
            return rows().children.filter(item => item.visible && !!item.placeholderText)
                .map(item => item.placeholderText);
        }
        function cleanup() {
            form.close();
            tryCompare(form, "visible", false);
            sent.clear();
        }
        function test_club() {
            form.fill({name: "Demo", page: "https://example.org/free", url: "https://api.example.org/v1",
                       model: "known", expires: "", warn: "сохраняет переписку"});
            tryCompare(form, "opened", true);
            compare(fields(), ["Ключ"]);
            const key = rows().children.find(item => item.placeholderText === "Ключ");
            verify(key.activeFocus);
            key.text = "test-only";
            compare(sent.count, 0);
            rows().children.find(item => item.text === "Подробнее").click();
            compare(fields().length, 5);
            findChild(form.contentItem, "submitKey").click();
            compare(sent.count, 1);
            compare(JSON.parse(sent.signalArguments[0][0]).model, "known");
        }
        function test_search_data() {
            return [{tag: "found", found: true}, {tag: "missing", found: false}];
        }
        function test_search(data) {
            form.fill({name: "Demo", page: "https://example.org/" + data.tag, url: "", model: "", expires: ""});
            tryCompare(form, "opened", true);
            tryCompare(form, "pending", "");
            compare(sent.count, 0);
            compare(form.showAddress, !data.found);
            compare(form.baseUrl, data.found ? "https://api.example.org/v1" : "");
            const key = rows().children.find(item => item.placeholderText === "Ключ");
            key.text = "test-only";
            const button = findChild(form.contentItem, "submitKey");
            compare(button.enabled, data.found);
            if (data.found) {
                button.click();
                compare(JSON.parse(sent.signalArguments[0][0]).model, "");
            } else {
                verify(rows().children.some(item => item.visible && item.text === "Открыть страницу сервиса"));
            }
        }
        function test_choice_data() {
            return [{tag: "known", models: ["a"], required: false, answer: "0"},
                    {tag: "unknown", models: ["a"], required: true, answer: "1"},
                    {tag: "manual", models: [], required: true, answer: "org/model"}];
        }
        function test_choice(data) {
            talk.response = "";
            talk.hear(JSON.stringify(data));
            verify(choice.visible);
            compare(choice.manual, !data.models.length);
            const row = choice.children.find(item => item.children.some(child => child.text === "Сохранить"));
            if (choice.manual)
                row.children.find(item => item.placeholderText === "Имя модели").text = data.answer;
            row.children.find(item => item.text === "Сохранить").click();
            compare(talk.response, data.answer);
            verify(!choice.visible);
        }
        function test_choice_enter() {
            talk.response = "";
            talk.hear(JSON.stringify({models: [], required: true}));
            const row = choice.children.find(item => item.children.some(child => child.text === "Сохранить"));
            const name = row.children.find(item => item.placeholderText === "Имя модели");
            tryVerify(() => name.activeFocus);
            keyClick(Qt.Key_Return);
            compare(talk.response, "");
            name.text = "org/model";
            keyClick(Qt.Key_Return);
            compare(talk.response, "org/model");
        }
        function test_manual() {
            form.open();
            tryCompare(form, "opened", true);
            compare(fields(), ["Имя", "Адрес сервиса (https://…)", "Ключ"]);
        }
    }
}
