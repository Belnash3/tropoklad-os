// Ответ Тропо на его же мониторе: вопрос, ответ с прокруткой и кнопки.
pragma ComponentBehavior: Bound

import QtQuick

FocusScope {
    id: page

    required property int px
    required property string asked
    required property string reply
    property bool asking: false

    signal closed
    signal decided(yes: bool)

    MouseArea { anchors.fill: parent }             // клик по ответу не открывает окно Тропо
    Text {
        id: head
        anchors { left: parent.left; right: parent.right; top: parent.top }
        text: page.asked
        textFormat: Text.PlainText
        elide: Text.ElideRight
        color: "#5f9a82"
        font.pixelSize: Math.max(9, Math.round(2.6 * page.px))
    }
    Flickable {
        id: roll
        anchors { left: parent.left; right: parent.right; top: head.bottom; bottom: keys.top; topMargin: page.px; bottomMargin: page.px }
        contentHeight: words.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        acceptedButtons: Qt.NoButton               // мышью выделяют текст, листают колесом

        TextEdit {
            id: words
            objectName: "words"
            width: roll.width
            text: page.reply
            onTextChanged: roll.contentY = 0
            textFormat: TextEdit.PlainText
            wrapMode: TextEdit.Wrap
            readOnly: true
            selectByMouse: true
            color: "#c8f7df"
            selectionColor: "#2fae7d"
            font.pixelSize: Math.max(10, 3 * page.px)
        }
    }
    Row {
        id: keys
        anchors { right: parent.right; bottom: parent.bottom }
        spacing: 2 * page.px

        Repeater {
            model: page.asking ? ["Да", "Нет"] : ["Убрать"]
            delegate: Rectangle {
                id: key

                required property int index
                required property string modelData

                width: label.implicitWidth + (page.asking ? 8 : 4) * page.px
                height: label.implicitHeight + 1.6 * page.px
                color: area.containsMouse ? "#2fae7d" : page.asking && index === 0 ? "#1b5a48" : "#103024"
                border { width: activeFocus ? 2 : 1; color: activeFocus ? "#ffffff" : page.asking && index === 0 ? "#69edac" : "#1b5a48" }
                Accessible.role: Accessible.Button
                Accessible.name: modelData
                activeFocusOnTab: true
                function activate() { page.asking ? page.decided(index === 0) : page.closed(); }
                Accessible.onPressAction: activate()
                Keys.onReturnPressed: activate()
                Keys.onEnterPressed: activate()
                Keys.onSpacePressed: activate()

                Text {
                    id: label
                    anchors.centerIn: parent
                    text: key.modelData
                    color: "#e2fff0"
                    font.pixelSize: Math.max(9, Math.round(2.6 * page.px))
                }
                MouseArea {
                    id: area
                    objectName: page.asking ? key.index ? "no" : "yes" : "close"
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: key.activate()
                }
            }
        }
    }
}
