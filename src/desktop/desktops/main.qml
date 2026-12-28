// Рабочие столы круглыми кнопками. Нажал или прокрутил колесо, перешёл на другой стол.
pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Layouts
import org.kde.plasma.plasma5support as P5
import org.kde.plasma.plasmoid
import org.kde.taskmanager as TaskManager

PlasmoidItem {
    id: root

    readonly property int count: desks.numberOfDesktops
    readonly property int current: desks.desktopIds.indexOf(desks.currentDesktop)

    function go(i: int) {
        shell.connectSource("qdbus6 org.kde.KWin /KWin org.kde.KWin.setCurrentDesktop " + (i + 1));
    }

    preferredRepresentation: fullRepresentation

    TaskManager.VirtualDesktopInfo {
        id: desks
    }

    P5.DataSource {
        id: shell
        engine: "executable"
        onNewData: source => disconnectSource(source)
    }

    fullRepresentation: Item {
        id: strip

        readonly property bool upright: Plasmoid.formFactor === 3      // панель стоит сбоку
        readonly property int cell: 32
        readonly property int whole: root.count * cell + 8

        Layout.minimumWidth: upright ? 0 : whole
        Layout.maximumWidth: upright ? Infinity : whole
        Layout.minimumHeight: upright ? whole : 0
        Layout.maximumHeight: upright ? whole : Infinity

        Grid {
            anchors.centerIn: parent
            flow: strip.upright ? Grid.TopToBottom : Grid.LeftToRight
            rows: strip.upright ? root.count : 1
            columns: strip.upright ? 1 : root.count

            Repeater {
                model: root.count

                delegate: MouseArea {
                    id: key

                    required property int index
                    readonly property bool here: index === root.current

                    width: strip.cell
                    height: strip.cell
                    hoverEnabled: true
                    cursorShape: Qt.PointingHandCursor
                    activeFocusOnTab: true
                    Keys.onSpacePressed: root.go(index)
                    Keys.onReturnPressed: root.go(index)
                    Keys.onEnterPressed: root.go(index)
                    Accessible.selected: here
                    Accessible.role: Accessible.Button
                    Accessible.name: "Рабочий стол " + (index + 1)
                    Accessible.onPressAction: root.go(index)
                    onClicked: root.go(index)
                    onWheel: wheel => root.go((root.current + root.count + (wheel.angleDelta.y > 0 ? -1 : 1)) % root.count)

                    Rectangle {
                        anchors.centerIn: parent
                        width: 25
                        height: 25
                        radius: width / 2
                        scale: key.pressed ? 0.91 : key.containsMouse ? 1.1 : 1
                        Behavior on scale { NumberAnimation { duration: 145; easing.type: Easing.OutCubic } }
                        color: key.here ? "#69edac" : key.containsMouse ? "#245841" : "#112e24"
                        border.width: key.activeFocus ? 3 : 1
                        border.color: key.activeFocus ? "#ffffff" : key.here ? "#adffda" : key.containsMouse ? "#69edac" : "#35604d"
                        Behavior on color { ColorAnimation { duration: 120 } }

                        Text {
                            anchors.centerIn: parent
                            text: key.index + 1
                            color: key.here ? "#082218" : "#b7dfcc"
                            font { family: "JetBrains Mono"; pixelSize: 13; bold: true }
                        }
                    }
                }
            }
        }
    }
}
