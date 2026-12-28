// Стол Следопыта: монитор и он сам. Двигается, только пока есть что показать, потом замирает.
pragma ComponentBehavior: Bound

import QtQuick

Rectangle {
    id: desk

    required property string mood
    required property string said
    property bool small: false
    property var live: null                        // руки за работой: картинка экрана Тропо, курсор и слова
    readonly property int px: Math.max(1, Math.floor(Math.min(width / 128, height / 72)))      // сторона одного пикселя рисунка
    readonly property bool hovered: hover.hovered

    property string draft: ""                      // что пишут в поле у рук
    property string asked: ""                      // о чём спросили и что он ответил
    property string reply: ""
    property bool asking: false                    // под ответом кнопки «Да» и «Нет»
    property bool canStop: false                   // малыш работает мышью по просьбе: под картинкой кнопка «Стоп»
    readonly property bool wantsKeys: sheet.hovered || sheet.writing
        || response.visible && (hovered || response.activeFocus)
        || stopButton.visible && (hovered || stopButton.activeFocus)

    signal drafted(text: string)
    signal wrote(text: string)
    signal closed
    signal decided(yes: bool)
    signal halted
    signal opened
    signal folded
    signal removed

    // Ряд рисунка, кадров, пауза, повторов (0 без конца), ряд и кадр покоя.
    readonly property var moves: ({
        work: [0, 8, 110, 0, 0, 0],
        hands: [1, 6, 160, 0, 1, 0],
        ask: [2, 6, 130, 2, 1, 0],
        listen: [2, 6, 130, 1, 1, 0],
        happy: [3, 8, 130, 3, 2, 2],
        hungry: [4, 2, 900, 4, 4, 0],
        trouble: [1, 1, 100, 1, 1, 0],
        sleep: [5, 6, 500, 1, 6, 0]
    })
    readonly property var move: moves[mood] ?? moves.sleep
    property int step: move[1] * move[3]
    readonly property bool moving: move[3] === 0 || step < move[1] * move[3]

    onMoodChanged: step = 0

    radius: 5 * px
    color: small ? "transparent" : "#f204180f"
    border { width: small ? 0 : 1; color: "#1b5a48" }
    clip: true

    Timer {
        interval: desk.move[2]
        repeat: true
        running: desk.moving && desk.visible
        onTriggered: desk.step = desk.move[3] === 0 ? (desk.step + 1) % desk.move[1] : desk.step + 1
    }
    HoverHandler { id: hover }
    MouseArea {
        anchors.fill: parent
        onClicked: desk.small ? desk.folded() : desk.opened()
    }
    Item {
        visible: !desk.small
        width: 128 * desk.px
        height: 72 * desk.px

        Rectangle {
            x: 6 * desk.px
            y: 6 * desk.px
            width: 80 * desk.px
            height: 50 * desk.px
            color: "#030e0b"

            Loader {
                anchors.fill: parent
                active: desk.live !== null && desk.visible
                source: "Live.qml"
                onLoaded: item.live = Qt.binding(() => desk.live)
            }
            Text {
                anchors.fill: parent
                anchors.margins: 4 * desk.px
                visible: desk.live === null && !desk.reply && (desk.mood !== "sleep" || desk.hovered)
                text: desk.said
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                elide: Text.ElideRight
                maximumLineCount: 5
                horizontalAlignment: Text.AlignHCenter
                verticalAlignment: Text.AlignVCenter
                color: ["hungry", "ask", "trouble"].includes(desk.mood) ? "#ffd479" : desk.mood === "sleep" ? "#5f9a82" : "#7df5bb"
                font.pixelSize: Math.max(12, 5 * desk.px)
            }
            Rectangle {
                id: stopButton
                visible: desk.live !== null && desk.canStop
                z: 1
                anchors { right: parent.right; bottom: parent.bottom; margins: 2 * desk.px }
                width: halt.implicitWidth + 6 * desk.px
                height: halt.implicitHeight + 1.6 * desk.px
                color: haltArea.containsMouse ? "#c0392b" : "#e6103024"
                border { width: activeFocus ? 2 : 1; color: activeFocus ? "#ffffff" : "#ffd479" }
                Accessible.role: Accessible.Button
                activeFocusOnTab: true
                Keys.onSpacePressed: desk.halted()
                Keys.onReturnPressed: desk.halted()
                Keys.onEnterPressed: desk.halted()
                Accessible.name: halt.text
                Accessible.onPressAction: desk.halted()

                Text {
                    id: halt
                    anchors.centerIn: parent
                    text: "Стоп"
                    color: "#ffd479"
                    font.pixelSize: Math.max(9, Math.round(2.6 * desk.px))
                }
                MouseArea {
                    id: haltArea
                    objectName: "stop"
                    anchors.fill: parent
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    onClicked: desk.halted()
                }
            }
            Answer {
                id: response
                anchors { fill: parent; margins: 3 * desk.px }
                visible: desk.live === null && desk.reply !== ""
                px: desk.px
                asked: desk.asked
                reply: desk.reply
                asking: desk.asking
                onClosed: desk.closed()
                onDecided: yes => desk.decided(yes)
            }
        }
        Image {
            anchors.fill: parent
            source: "desk.png"
            smooth: false
        }
    }
    Gauges {
        objectName: "gauges"
        shown: !desk.small && desk.visible
        px: desk.px
        x: 90 * px
        y: 3 * px
        width: 36 * px
    }
    Image {
        x: desk.small ? desk.width - 26 * desk.px : 88 * desk.px
        y: desk.small ? desk.height - 63 * desk.px : 0
        width: 40 * desk.px
        height: 72 * desk.px
        source: "hero.png"
        smooth: false
        sourceClipRect: desk.moving ? Qt.rect(40 * (desk.step % desk.move[1]), 72 * desk.move[0], 40, 72)
                                    : Qt.rect(40 * desk.move[5], 72 * desk.move[4], 40, 72)
    }
    Letter {
        id: sheet
        visible: !desk.small
        px: desk.px
        x: 4 * px
        y: 64 * px
        width: 86 * px
        height: 7 * px
        draft: desk.draft
        onDrafted: text => desk.drafted(text)
        onSent: text => desk.wrote(text)
    }
    Row {
        visible: desk.hovered && !desk.small
        anchors { right: parent.right; top: parent.top; margins: 6 }
        spacing: 4

        Repeater {
            model: [["–", "Свернуть"], ["×", "Убрать со стола"]]
            delegate: Rectangle {
                id: button

                required property int index
                required property var modelData

                width: 26
                height: 26
                radius: 13
                color: area.containsMouse ? "#2fae7d" : "#1b5a48"
                Accessible.role: Accessible.Button
                Accessible.name: modelData[1]
                Accessible.onPressAction: area.clicked(null)

                Text {
                    anchors.centerIn: parent
                    text: button.modelData[0]
                    color: "#e2fff0"
                    font.pixelSize: 15
                }
                MouseArea {
                    id: area
                    anchors.fill: parent
                    hoverEnabled: true
                    onClicked: button.index ? desk.removed() : desk.folded()
                }
            }
        }
    }
}
