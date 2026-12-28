// Живая картинка экрана Тропо. Курсор рисуем сами поверх неё: так он крупный. Картинка приближается к месту работы.
import QtQuick
import org.kde.pipewire as PipeWire

Item {
    id: view

    property var live: null                        // node, x, y, ms, clicks, said, near

    clip: true

    Item {
        id: world

        property real zoom: view.live?.near ? 1.6 : 1
        readonly property real unit: view.width / 1024 * zoom        // экран Тропо 1024 на 640

        width: view.width * zoom
        height: view.height * zoom
        x: Math.min(0, Math.max(view.width - width, view.width / 2 - hand.at.x * unit))
        y: Math.min(0, Math.max(view.height - height, view.height / 2 - hand.at.y * unit))
        Behavior on zoom { NumberAnimation { duration: 700; easing.type: Easing.InOutQuad } }

        PipeWire.PipeWireSourceItem {
            anchors.fill: parent
            nodeId: view.live?.node ?? 0
        }
        Item {
            id: hand

            property point at: Qt.point(view.live?.x ?? 40, view.live?.y ?? 40)

            x: at.x * world.unit
            y: at.y * world.unit
            Behavior on at { PropertyAnimation { duration: view.live?.ms ?? 400; easing.type: Easing.InOutQuad } }

            Rectangle {
                id: wave

                readonly property int clicks: view.live?.clicks ?? 0

                x: -18
                y: -18
                width: 36
                height: 36
                radius: 18
                color: "transparent"
                border { width: 3; color: "#69edac" }
                opacity: 0
                onClicksChanged: if (clicks) spread.restart()
                ParallelAnimation {
                    id: spread
                    NumberAnimation { target: wave; property: "scale"; from: 0.3; to: 1.3; duration: 420 }
                    NumberAnimation { target: wave; property: "opacity"; from: 1; to: 0; duration: 420 }
                }
            }
            Image {
                width: 24
                height: 30
                source: "cursor.png"
                smooth: false
            }
            Rectangle {
                visible: words.text !== ""
                x: Math.max(4 - hand.x - world.x, Math.min(22, view.width - world.x - hand.x - width - 4))
                y: Math.max(4 - hand.y - world.y, hand.y + world.y + height + 28 > view.height ? -height - 4 : 24)
                width: Math.min(view.width - 8, words.implicitWidth + 16)
                height: Math.min(view.height - 8, words.implicitHeight + 8)
                color: "#e6103024"
                border.color: "#69edac"
                Text {
                    id: words
                    anchors.centerIn: parent
                    width: parent.width - 16
                    height: parent.height - 8
                    elide: Text.ElideRight
                    wrapMode: Text.Wrap
                    text: view.live?.said ?? ""
                    textFormat: Text.PlainText
                    color: "#e2fff0"
                    font.pixelSize: 13
                }
            }
        }
    }
}
