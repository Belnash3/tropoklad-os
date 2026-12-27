// Круглая кнопка окна. Рисунок задаёт shape, редкие кнопки обходятся одним знаком sign.
import QtQuick
import org.kde.kwin.decoration

DecorationButton {
    id: key

    property string shape: ""
    property string sign: ""
    readonly property bool danger: shape === "cross"
    readonly property bool full: decoration.client.maximized
    readonly property color ink: hovered ? "#ffffff" : danger ? "#ffb6af" : "#bbf6d8"

    width: 26
    height: 26
    opacity: !enabled ? 0.32 : decoration.client.active || hovered ? 1 : 0.74

    component Line: Rectangle {
        anchors.centerIn: parent
        width: 12
        height: 2
        radius: 1
        color: key.ink
    }

    Rectangle {
        id: disc
        anchors.fill: parent
        radius: width / 2
        scale: key.pressed ? 0.9 : 1
        color: key.danger ? (key.hovered ? "#cd4852" : "#502c30") : (key.hovered || key.toggled ? "#22845c" : "#194534")
        Behavior on color { ColorAnimation { duration: 100 } }

        Line { visible: key.shape === "line" }
        Line { visible: key.danger; rotation: 45 }
        Line { visible: key.danger; rotation: -45 }
        Rectangle {
            visible: key.shape === "square" && key.full     // задний лист: окно можно вернуть к прежнему размеру
            x: 11; y: 7; width: 9; height: 9; radius: 3
            color: "transparent"
            border { width: 2; color: key.ink }
        }
        Rectangle {
            visible: key.shape === "square" || key.shape === "ring"
            x: key.shape === "square" && key.full ? 7 : 8
            y: key.shape === "square" && key.full ? 10 : 8
            width: 10; height: 10
            radius: key.shape === "ring" ? 5 : 3
            color: key.shape === "ring" && key.toggled ? key.ink : disc.color
            border { width: 2; color: key.ink }
        }
        Text {
            visible: text !== ""
            anchors.centerIn: parent
            text: key.sign
            color: key.ink
            font { pixelSize: 15; bold: true }
        }
    }
}
