// Поле у рук Тропо: написал, нажал Enter, ответ придёт на его монитор.
import QtQuick

Rectangle {
    id: sheet

    required property int px                       // сторона одного пикселя рисунка
    property string draft: ""                      // черновик общий: стол и его копия поверх окон показывают одно
    readonly property bool writing: field.activeFocus
    readonly property bool hovered: hover.hovered

    signal drafted(text: string)
    signal sent(text: string)

    function send() {
        const text = field.text.trim();
        if (text)
            sent(text);
    }

    onDraftChanged: if (field.text !== draft) field.text = draft

    color: "#030e0b"
    border { width: 1; color: writing ? "#69edac" : hovered ? "#2fae7d" : "#1b5a48" }

    HoverHandler { id: hover; cursorShape: Qt.IBeamCursor }
    TextInput {
        id: field
        objectName: "field"
        anchors { fill: parent; leftMargin: 2 * sheet.px; rightMargin: 9 * sheet.px }
        verticalAlignment: TextInput.AlignVCenter
        clip: true
        maximumLength: 500
        selectByMouse: true
        color: "#e2fff0"
        selectionColor: "#2fae7d"
        font.pixelSize: Math.max(10, Math.round(3.2 * sheet.px))
        Accessible.name: "Написать Тропо"
        onTextEdited: sheet.drafted(text)
        onAccepted: sheet.send()
        Keys.onEscapePressed: focus = false
    }
    Text {
        anchors { fill: field }
        visible: field.text === ""
        verticalAlignment: Text.AlignVCenter
        text: "Напиши Тропо…"
        color: "#5f9a82"
        font.pixelSize: field.font.pixelSize
    }
    Text {
        anchors { right: parent.right; rightMargin: 2 * sheet.px; verticalCenter: parent.verticalCenter }
        text: "↵"
        Accessible.role: Accessible.Button
        Accessible.name: "Отправить просьбу"
        Accessible.onPressAction: sheet.send()
        color: field.text.trim() ? "#69edac" : "#1b5a48"
        font { pixelSize: Math.max(12, 4 * sheet.px); bold: true }
        MouseArea {
            anchors { fill: parent; margins: -sheet.px }
            cursorShape: Qt.PointingHandCursor
            onClicked: sheet.send()
        }
    }
}
