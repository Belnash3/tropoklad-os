pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

QQC.Frame {
    id: card
    required property Talk conversation
    required property var warning
    signal run(var args, string title)
    readonly property bool updating: conversation.live[0] === "Проверяю обновления Arch…"
    readonly property string details: updating ?
        (conversation.question || conversation.result || conversation.live[conversation.live.length - 1]) :
        warning ? warning.text : "Arch и Тропо"
    contentItem: ColumnLayout {
        RowLayout {
            Kirigami.Icon { source: "system-software-update" }
            QQC.Label {
                Layout.fillWidth: true
                text: "Обновления"
                font.bold: true
            }
            QQC.Button {
                enabled: !card.conversation.busy
                visible: !!card.warning && !card.updating
                text: "Вернуть снимок"
                onClicked: card.run(["rollback", String(card.warning.snapshot), "--lines"], text)
            }
            QQC.Button {
                enabled: !card.conversation.busy
                visible: !card.conversation.question || !card.updating
                text: "Проверить"
                onClicked: card.run(["update", "--lines"], text)
            }
            QQC.Button {
                visible: card.updating && !!card.conversation.question
                highlighted: true
                text: "Обновить"
                onClicked: card.conversation.answer(true)
            }
            QQC.Button {
                visible: card.updating && !!card.conversation.question
                text: "Не надо"
                onClicked: card.conversation.answer(false)
            }
        }
        QQC.ProgressBar {
            visible: card.updating && card.conversation.busy && !card.conversation.question
            Layout.fillWidth: true
            indeterminate: visible
        }
        QQC.ScrollView {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.min(info.implicitHeight, Kirigami.Units.gridUnit * 7)
            contentWidth: availableWidth
            clip: true
            QQC.TextArea {
                id: info
                readOnly: true
                selectByMouse: true
                textFormat: TextEdit.PlainText
                text: card.details
                wrapMode: TextEdit.Wrap
                background: null
                color: card.updating ? (card.conversation.failed ? Kirigami.Theme.negativeTextColor : Kirigami.Theme.textColor) : card.warning ? Kirigami.Theme.negativeTextColor : Kirigami.Theme.textColor
            }
        }
    }
}
