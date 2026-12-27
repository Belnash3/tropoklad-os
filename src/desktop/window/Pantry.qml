pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.plasma5support as P5

ColumnLayout {
    id: pantry
    required property var stock
    required property string fallback
    readonly property var rows: stock.services
    readonly property var nextService: rows.find(row => row.state === "живой")
    readonly property int spare: rows.filter(row => row.state === "отдыхает" || (row.state === "живой" && row.id !== nextService?.id)).length
    signal run(var args, string title, string payload)

    spacing: Kirigami.Units.smallSpacing

    RowLayout {
        Layout.fillWidth: true
        QQC.Label {
            Layout.fillWidth: true
            visible: !pantry.rows.length
            text: "Запасных ключей нет"
        }
        QQC.Button {
            id: toggle
            visible: pantry.rows.length > 0
            checkable: true
            flat: true
            icon.name: checked ? "arrow-down" : "arrow-right"
            text: "Кладовая"
            Accessible.name: text + ". " + summary.text
            onVisibleChanged: if (!visible) checked = false
        }
        QQC.Label {
            id: summary
            Layout.fillWidth: true
            visible: toggle.visible
            text: "Сейчас «" + (pantry.nextService?.name ?? pantry.fallback) + "» · Запасных: " + pantry.spare
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
        }
        QQC.Button {
            text: "Добавить ключ"
            Accessible.name: text
            onClicked: form.open()
        }
    }

    RowLayout {
        id: gate
        readonly property bool on: pantry.stock.gate?.active ?? false
        visible: pantry.rows.length > 0 || on
        Layout.fillWidth: true
        QQC.Switch {
            text: "Для малыша и других программ"
            checked: gate.on
            checkable: false
            onClicked: pantry.run(["gate", gate.on ? "off" : "on"], text, "")
        }
        QQC.TextField {
            id: address
            visible: gate.on
            Layout.fillWidth: true
            readOnly: true
            text: pantry.stock.gate?.address ?? ""
            Accessible.name: "Местный адрес"
        }
        QQC.Button {
            visible: gate.on
            icon.name: "edit-copy"
            text: "Адрес"
            Accessible.name: "Скопировать адрес"
            onClicked: {
                address.selectAll();
                address.copy();
                address.deselect();
            }
        }
        QQC.Button {
            visible: gate.on
            icon.name: "edit-copy"
            text: "Пароль"
            Accessible.name: "Скопировать пароль"
            onClicked: password.connectSource("/usr/lib/tropo/copy-password")
        }
    }
    P5.DataSource {
        id: password
        engine: "executable"
        onNewData: (source, data) => {
            disconnectSource(source);
        }
    }

    QQC.Button {
        visible: !!pantry.stock.alert && !toggle.checked
        text: pantry.stock.alert ?? ""
        Layout.fillWidth: true
        onClicked: toggle.checked = true
    }

    QQC.ScrollView {
        id: list
        Layout.fillWidth: true
        Layout.preferredHeight: Math.min(entries.implicitHeight, pantry.Window.height * 0.35)
        visible: toggle.checked
        clip: true
        contentWidth: availableWidth

        ColumnLayout {
            id: entries
            width: list.availableWidth
            spacing: Kirigami.Units.smallSpacing
            QQC.Label {
                Layout.fillWidth: true
                visible: text !== ""
                text: pantry.stock.alert ?? ""
                font.bold: true
                wrapMode: Text.Wrap
            }
            Repeater {
                model: list.visible ? (pantry.stock.offers ?? []) : []
                RowLayout {
                    id: offer
                    required property var modelData
                    Layout.fillWidth: true
                    QQC.Label {
                        Layout.fillWidth: true
                        text: offer.modelData.name + " · " + offer.modelData.note
                        textFormat: Text.PlainText
                        wrapMode: Text.Wrap
                    }
                    QQC.Button {
                        text: "Сайт"
                        Accessible.name: text + " «" + offer.modelData.name + "»"
                        onClicked: Qt.openUrlExternally(offer.modelData.page)
                    }
                    QQC.Button {
                        text: "Подключить"
                        Accessible.name: text + " «" + offer.modelData.name + "»"
                        onClicked: pantry.openFind(offer.modelData)
                    }
                }
            }
            Repeater {
                model: list.visible ? pantry.rows : []
                ColumnLayout {
                    id: entry
                    required property var modelData
                    required property int index
                    property bool confirming: false
                    Layout.fillWidth: true
                    spacing: Kirigami.Units.smallSpacing

                    function act(action: string, title: string) {
                        pantry.run(["keys", action, String(modelData.id)], title + " «" + modelData.name + "»", "");
                        toggle.checked = false;
                    }

                    Kirigami.Separator { Layout.fillWidth: true }
                    RowLayout {
                        Layout.fillWidth: true
                        QQC.Label {
                            Layout.fillWidth: true
                            text: entry.modelData.name + " · " + entry.modelData.model
                            textFormat: Text.PlainText
                            wrapMode: Text.Wrap
                            font.bold: true
                        }
                        QQC.Label {
                            text: entry.modelData.state
                            textFormat: Text.PlainText
                            color: text === "живой" ? Kirigami.Theme.positiveTextColor
                                : text === "отдыхает" ? Kirigami.Theme.neutralTextColor : Kirigami.Theme.negativeTextColor
                        }
                    }
                    QQC.Label {
                        Layout.fillWidth: true
                        text: (entry.modelData.expires ? "Последний день: " + entry.modelData.expires + " · " : "")
                            + entry.modelData.forecast
                            + (pantry.stock.last === entry.modelData.id ? " · Использован последним" : "")
                        textFormat: Text.PlainText
                        font: Kirigami.Theme.smallFont
                        opacity: 0.8
                        wrapMode: Text.Wrap
                    }
                    RowLayout {
                        visible: !entry.confirming
                        QQC.Button {
                            text: "Проверить"
                            Accessible.name: text + " ключ «" + entry.modelData.name + "»"
                            onClicked: entry.act("check", "Проверить ключ")
                        }
                        QQC.Button {
                            text: "Выше"
                            enabled: entry.index > 0
                            Accessible.name: "Поднять ключ «" + entry.modelData.name + "» выше"
                            onClicked: entry.act("up", "Поднять ключ")
                        }
                        QQC.Button {
                            id: remove
                            text: "Удалить"
                            Accessible.name: text + " ключ «" + entry.modelData.name + "»"
                            onClicked: {
                                entry.confirming = true;
                                cancel.forceActiveFocus();
                            }
                        }
                    }
                    RowLayout {
                        visible: entry.confirming
                        QQC.Label { text: "Точно удалить?" }
                        QQC.Button {
                            id: cancel
                            text: "Отмена"
                            Accessible.name: text
                            onClicked: {
                                entry.confirming = false;
                                remove.forceActiveFocus();
                            }
                        }
                        QQC.Button {
                            text: "Да, удалить"
                            Accessible.name: text + " ключ «" + entry.modelData.name + "»"
                            onClicked: entry.act("remove", "Удалить ключ")
                        }
                    }
                }
            }
        }
    }

    function replaceKey() {
        if (stock.offers?.length)
            toggle.checked = true;
        else
            form.open();
    }

    function openFind(data: var) {
        form.fill(data);
    }

    KeyForm {
        id: form
        enabled: pantry.enabled
        onSubmit: payload => {
            toggle.checked = false;
            pantry.run(["keys", "add", "--lines"], "Добавить ключ", payload);
        }
    }
}
