// Отчёт о поломке без личного. Команда собирает его без прав и только за журнал служб спрашивает пароль.
// Перед сохранением показываем отчёт целиком: человек сам проверяет, что личного в нём нет.
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.plasma5support as P5

QQC.Frame {
    id: card

    required property Talk conversation
    readonly property alias prompt: ask
    readonly property bool mine: conversation.live[0] === "Собираю отчёт…"      // этот разговор и есть отчёт
    readonly property bool showing: mine && conversation.busy
    readonly property bool asking: showing && conversation.question !== ""
    signal collect(string words)

    function reveal() {
        show.connectSource("dolphin --select '" + conversation.reportPath.replace(/'/g, "'\\''") + "'");
    }

    P5.DataSource {
        id: show
        engine: "executable"
        onNewData: (source, data) => disconnectSource(source)
    }

    contentItem: ColumnLayout {
        spacing: Kirigami.Units.smallSpacing

        RowLayout {
            Layout.fillWidth: true
            Kirigami.Icon { source: "document-export" }
            QQC.Label {
                Layout.fillWidth: true
                text: "Отчёт о поломке"
                font.bold: true
            }
            QQC.Button {
                objectName: "collectReport"
                visible: !card.showing
                enabled: !card.conversation.busy
                text: "Собрать отчёт"
                icon.name: "document-export"
                onClicked: ask.open()
            }
        }
        RowLayout {
            objectName: "savedReport"
            visible: card.conversation.reportPath !== "" && !card.showing
            QQC.Label {
                Layout.fillWidth: true
                text: "Отчёт: " + card.conversation.reportPath
                textFormat: Text.PlainText
                elide: Text.ElideMiddle
                font: Kirigami.Theme.smallFont
            }
            QQC.Button {
                objectName: "openReport"
                text: "Открыть"
                Accessible.name: text + " отчёт"
                icon.name: "document-open"
                onClicked: Qt.openUrlExternally("file://" + card.conversation.reportPath)
            }
            QQC.Button {
                objectName: "showReportFolder"
                text: "Показать в папке"
                icon.name: "folder-open"
                onClicked: card.reveal()
            }
        }

        // Пока собирает: что говорит команда, затем отчёт целиком и вопрос.
        ColumnLayout {
            objectName: "reportProgress"
            visible: card.showing
            Layout.fillWidth: true
            spacing: Kirigami.Units.smallSpacing

            QQC.Label {
                Layout.fillWidth: true
                text: card.conversation.live.length ? card.conversation.live[card.conversation.live.length - 1] : ""
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                opacity: 0.8
            }
            QQC.ScrollView {
                visible: card.asking
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(report.implicitHeight + Kirigami.Units.gridUnit, Kirigami.Units.gridUnit * 14)
                contentWidth: availableWidth
                clip: true
                QQC.TextArea {
                    id: report
                    objectName: "reportText"
                    readOnly: true
                    selectByMouse: true
                    textFormat: TextEdit.PlainText
                    text: card.conversation.question
                    wrapMode: TextEdit.Wrap
                    background: null
                }
            }
            RowLayout {
                objectName: "reportQuestion"
                visible: card.asking
                QQC.Button {
                    objectName: "saveReport"
                    text: "Сохранить"
                    highlighted: true
                    icon.name: "document-save"
                    onClicked: card.conversation.answer(true)
                }
                QQC.Button {
                    objectName: "keepReport"
                    text: "Не надо"
                    icon.name: "dialog-cancel"
                    onClicked: card.conversation.answer(false)
                }
            }
        }
    }

    // Слова человека. Едут команде личным файлом, как просьба: в команде их видно всем программам.
    QQC.Dialog {
        id: ask
        objectName: "reportAsk"

        parent: QQC.Overlay.overlay
        anchors.centerIn: parent
        width: Math.min(parent.width - Kirigami.Units.gridUnit * 2, Kirigami.Units.gridUnit * 24)
        title: "Что случилось?"
        modal: true
        focus: true
        onOpened: words.forceActiveFocus()
        onClosed: words.clear()
        contentItem: ColumnLayout {
            spacing: Kirigami.Units.smallSpacing

            QQC.Label {
                Layout.fillWidth: true
                text: "Напиши своими словами, что не работает, или оставь пустым. Получится один текстовый файл без имён, адресов и ключей. "
                    + "Никуда не уходит: отправишь сам, если захочешь."
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                font: Kirigami.Theme.smallFont
            }
            QQC.TextArea {
                id: words
                objectName: "reportWords"

                Layout.fillWidth: true
                Layout.maximumHeight: Kirigami.Units.gridUnit * 6
                placeholderText: "Например: после обновления пропал звук"
                Accessible.name: "Что случилось"
                wrapMode: TextEdit.Wrap
                clip: true
                KeyNavigation.priority: KeyNavigation.BeforeItem
                KeyNavigation.tab: collect
                Keys.onPressed: event => {      // Enter собирает отчёт, как в нижнем поле. Новая строка: Shift+Enter
                    if (![Qt.Key_Return, Qt.Key_Enter].includes(event.key) || event.modifiers & Qt.ShiftModifier)
                        return;
                    event.accepted = true;
                    if (collect.enabled) collect.click();
                }
                background: Rectangle {
                    color: Kirigami.Theme.backgroundColor
                    radius: Kirigami.Units.cornerRadius
                    border.width: 1
                    border.color: words.activeFocus ? Kirigami.Theme.focusColor : Qt.alpha(Kirigami.Theme.textColor, 0.35)
                }
            }
            RowLayout {
                QQC.Button {
                    id: collect
                    objectName: "collectWords"
                    enabled: ask.opened && !card.conversation.busy

                    text: "Собрать отчёт"
                    highlighted: true
                    onClicked: {
                        const said = words.text.trim();
                        ask.close();
                        card.collect(said);
                    }
                }
                QQC.Button {
                    text: "Отмена"
                    icon.name: "dialog-cancel"
                    onClicked: ask.close()
                }
            }
        }
    }
}
