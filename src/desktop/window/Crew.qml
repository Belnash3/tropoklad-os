pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

ColumnLayout {
    id: crew
    required property bool busy
    required property string message
    required property string nightTime
    required property bool nightEnabled
    property var rows: []
    property bool loaded: false
    property bool sending: false
    readonly property bool active: expanded && rows.some(row => row.state === "работает" || row.state === "в очереди")
    readonly property bool expanded: toggle.checked
    signal replaceKey()
    signal run(var args, string title, string payload)
    spacing: Kirigami.Units.smallSpacing
    visible: expanded || rows.length > 0        // поручений нет: первой в окне стоит просьба, сюда ведёт «Настроить»

    function open() {
        toggle.checked = true;
        request.forceActiveFocus();
    }

    function receive(items: var) {
        rows = items;
        loaded = true;
        if (sending)
            request.clear();
        sending = false;
    }

    RowLayout {
        Layout.fillWidth: true
        QQC.Button {
            id: toggle
            checkable: true
            flat: true
            enabled: !crew.busy
            icon.name: checked ? "arrow-down" : "arrow-right"
            text: "Поручения"
            Accessible.name: summary.text ? text + ". " + summary.text : text
        }
        QQC.Label {
            id: summary
            readonly property int waiting: crew.rows.filter(row => row.state === "ждёт тебя" || row.state?.startsWith("ждёт ключ")).length
            readonly property int working: crew.rows.filter(row => row.state === "работает" || row.state === "в очереди").length
            Layout.fillWidth: true
            text: crew.expanded ? "" : waiting ? "Ждут тебя: " + waiting : working ? "В работе: " + working : ""
            color: waiting ? Kirigami.Theme.neutralTextColor : Kirigami.Theme.textColor
        }
        QQC.Switch {
            visible: crew.expanded
            text: "Ночная очередь"
            enabled: !crew.busy
            checked: crew.nightEnabled
            checkable: false
            onClicked: crew.run(["crew", "--night", crew.nightEnabled ? "off" : "on", "--lines"], text, "")
        }
    }
    RowLayout {
        visible: crew.expanded
        Layout.fillWidth: true
        enabled: !crew.busy
        QQC.ComboBox {
            id: whenToRun
            model: ["Сейчас", "Когда не жалко"]
            Accessible.name: "Когда выполнить"
        }
        Item { Layout.fillWidth: true }
        QQC.Label { text: "Ночной час" }
        QQC.TextField {
            id: clock
            Accessible.name: "Местное время начала ночной очереди"
            text: crew.nightTime
            maximumLength: 5
            validator: RegularExpressionValidator { regularExpression: /([01][0-9]|2[0-3]):[0-5][0-9]/ }
            Layout.preferredWidth: Kirigami.Units.gridUnit * 4
            onActiveFocusChanged: if (activeFocus) selectAll()
        }
        QQC.Button {
            icon.name: "document-save"
            Accessible.name: "Сохранить ночной час"
            enabled: clock.acceptableInput && clock.text !== crew.nightTime
            onClicked: crew.run(["night-time", "--lines", clock.text], "Сохранить ночной час", "")
        }
    }
    RowLayout {
        visible: crew.expanded
        Layout.fillWidth: true
        QQC.TextArea {
            id: request
            Layout.fillWidth: true
            Layout.maximumHeight: Kirigami.Units.gridUnit * 5
            placeholderText: "Что сделать?"
            Accessible.name: placeholderText
            wrapMode: TextEdit.Wrap
            clip: true
            KeyNavigation.priority: KeyNavigation.BeforeItem
            KeyNavigation.tab: order.enabled ? order : null
            enabled: !crew.busy
            Keys.onPressed: event => {      // Enter отправляет, как в нижнем поле. Новая строка: Shift+Enter
                if (![Qt.Key_Return, Qt.Key_Enter].includes(event.key) || event.modifiers & Qt.ShiftModifier)
                    return;
                event.accepted = true;
                if (order.enabled)
                    order.clicked();
            }
            background: Rectangle {
                color: Kirigami.Theme.backgroundColor
                radius: Kirigami.Units.cornerRadius
                border.width: 1
                border.color: request.activeFocus ? Kirigami.Theme.focusColor : Qt.alpha(Kirigami.Theme.textColor, 0.35)
            }
        }
        QQC.Button {
            id: order
            highlighted: true
            enabled: request.enabled && request.text.trim().length > 0
                && (whenToRun.currentIndex === 0 || clock.text === crew.nightTime)
            text: "Поручить"
            onClicked: {
                crew.sending = true;
                const args = ["crew", "--lines"];
                if (whenToRun.currentIndex === 1)
                    args.push("--night");
                crew.run(args, text, JSON.stringify(request.text));
            }
        }
    }
    component Line: QQC.Label {
        Layout.fillWidth: true
        textFormat: Text.PlainText
        wrapMode: Text.Wrap
        visible: text !== ""
    }
    Line {
        visible: crew.expanded && text !== ""
        text: crew.busy ? "Подожди…" : crew.message || (crew.loaded && !crew.rows.length ? "Например, почини звук и поставь VLC" : "")
        opacity: 0.8
    }
    QQC.ScrollView {
        id: list
        visible: crew.expanded
        Layout.fillWidth: true
        Layout.fillHeight: true
        clip: true
        contentWidth: availableWidth
        ColumnLayout {
            width: list.availableWidth
            spacing: Kirigami.Units.smallSpacing
            Repeater {
                model: crew.rows
                ColumnLayout {
                    id: entry
                    required property var modelData
                    Layout.fillWidth: true
                    spacing: Kirigami.Units.smallSpacing
                    enabled: !crew.busy
                    Kirigami.Separator { Layout.fillWidth: true }
                    Line {
                        text: entry.modelData.request
                        font.bold: true
                    }
                    Line {
                        text: [entry.modelData.state, entry.modelData.roles].filter(Boolean).join(" · ")
                        color: entry.modelData.state === "готово" ? Kirigami.Theme.positiveTextColor
                            : entry.modelData.state === "отменено тобой" ? Kirigami.Theme.textColor
                            : entry.modelData.state === "не вышло" ? Kirigami.Theme.negativeTextColor : Kirigami.Theme.neutralTextColor
                    }
                    Line { text: entry.modelData.details }
                    QQC.Button {
                        visible: entry.modelData.state.startsWith("ждёт ключ")
                        text: "Подключить другой"
                        onClicked: {
                            toggle.checked = false;
                            crew.replaceKey();
                        }
                    }
                    Repeater {
                        model: entry.modelData.actions
                        ColumnLayout {
                            id: proposal
                            required property var modelData
                            Layout.fillWidth: true
                            function act(command: string, title: string) {
                                if (command === "yes")
                                    toggle.checked = false;
                                crew.run([command, "--lines", String(modelData.id)], title, "");
                            }
                            Line {
                                text: (proposal.modelData.offer ? "Предлагает: " : proposal.modelData.real ? "Сделано: " : "Не получилось: ")
                                    + proposal.modelData.title
                            }
                            Line {
                                text: proposal.modelData.tech ?? ""
                                font: Kirigami.Theme.smallFont
                                opacity: 0.6
                            }
                            RowLayout {
                                QQC.Button {
                                    text: proposal.modelData.offer ? "Сделать" : "Отменить"
                                    highlighted: proposal.modelData.offer
                                    onClicked: proposal.act(proposal.modelData.offer ? "yes" : "undo", text)
                                }
                                QQC.Button {
                                    visible: proposal.modelData.offer
                                    text: "Не надо"
                                    onClicked: proposal.act("no", text)
                                }
                            }
                        }
                    }
                    RowLayout {
                        visible: entry.modelData.paused
                        Layout.fillWidth: true
                        Line { text: entry.modelData.question || "Достигнут предел токенов. Продолжить?" }
                        QQC.Button {
                            text: "Да"
                            highlighted: true
                            onClicked: crew.run(["crew-more", "--lines", String(entry.modelData.id)], "Продолжить", "")
                        }
                    }
                }
            }
        }
    }
}
