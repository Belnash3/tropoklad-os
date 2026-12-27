// Пример своей игры: поймай монетку. Запуск: qml6 monetka.qml
import QtQuick
import QtQuick.Window

Window {
    id: root

    property int caught: 0

    function hop() {
        coin.x = Math.random() * (width - coin.width);
        coin.y = 60 + Math.random() * (height - coin.height - 60);
    }

    width: 480
    height: 360
    visible: true
    title: "Поймай монетку"
    color: "#04180f"

    Text {
        x: 20
        y: 16
        text: "Поймано: " + root.caught
        color: "#7df5bb"
        font { pixelSize: 22; bold: true }
    }
    Rectangle {
        id: coin

        x: 220
        y: 160
        width: 44
        height: 44
        radius: 22
        color: "#ffd479"
        border { width: 4; color: "#f0a840" }

        MouseArea {
            anchors.fill: parent
            onPressed: {
                root.caught++;
                root.hop();
            }
        }
    }
    Timer {
        interval: Math.max(500, 1500 - root.caught * 50)        // чем больше поймал, тем быстрее она прыгает
        running: true
        repeat: true
        onTriggered: root.hop()
    }
}
