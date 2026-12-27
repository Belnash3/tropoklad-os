// Рамка окна: дуга сверху, круглые кнопки, у активного окна мягкое свечение.
import QtQuick
import org.kde.kwin.decoration

Decoration {
    id: root

    readonly property bool full: decoration.client.maximized
    readonly property bool active: decoration.client.active
    readonly property int arc: full ? 0 : 16       // скругление сверху
    readonly property int foot: full ? 0 : 10      // и снизу
    readonly property int edge: 6                  // меньше нельзя: угол окна вылезет за скругление
    readonly property int halo: 18
    readonly property int key: 26
    readonly property int head: key + (full ? 8 : 16)

    alpha: true

    Component.onCompleted: {
        padding.setAllBorders(halo);
        borders.setBorders(edge);
        borders.setTitle(key + 16);
        maximizedBorders.setTitle(key + 8);
    }

    DecorationOptions {
        id: options
        deco: decoration
    }

    Repeater {
        model: root.full ? 0 : root.halo / 2
        Rectangle {
            required property int index
            readonly property int out: index * 2
            anchors.fill: parent
            anchors.margins: root.halo - out
            radius: root.foot + out
            topLeftRadius: root.arc + out
            topRightRadius: root.arc + out
            color: "transparent"
            border.width: 3
            border.color: root.active ? "#36ef97" : "#000000"
            opacity: (root.active ? 0.16 : 0.24) * Math.pow(1 - index / (root.halo / 2), 2)
        }
    }

    Rectangle {
        anchors.fill: parent
        anchors.margins: root.full ? 0 : root.halo
        radius: root.foot
        topLeftRadius: root.arc
        topRightRadius: root.arc
        color: root.active ? "#0c261c" : "#0a1c16"
        border.width: root.full ? 0 : 2
        border.color: root.active ? "#47de99" : "#2c5a48"

        Item {
            id: bar
            anchors { left: parent.left; right: parent.right; top: parent.top }
            anchors.leftMargin: root.full ? 6 : 10
            anchors.rightMargin: anchors.leftMargin
            height: root.head
            Component.onCompleted: decoration.installTitleItem(bar)

            Buttons {
                id: left
                anchors { left: parent.left; verticalCenter: parent.verticalCenter }
                buttons: options.titleButtonsLeft
            }

            Text {
                anchors { left: left.right; right: right.left; verticalCenter: parent.verticalCenter; margins: 8 }
                text: decoration.client.caption
                textFormat: Text.PlainText      // заголовок пишет программа, разметку из него не исполняем
                font: options.titleFont
                color: root.active ? "#d9f7e6" : "#86a897"
                elide: Text.ElideMiddle
                horizontalAlignment: Text.AlignHCenter
                renderType: Text.NativeRendering
            }

            Buttons {
                id: right
                anchors { right: parent.right; verticalCenter: parent.verticalCenter }
                buttons: options.titleButtonsRight
            }
        }
    }

    component Buttons: ButtonGroup {
        height: root.key         // своей высоты у группы нет, без неё кнопки съезжают вниз
        spacing: 6
        explicitSpacer: root.key
        menuButton: Component { MenuButton { width: root.key; height: root.key } }
        appMenuButton: Component { Key { buttonType: DecorationOptions.DecorationButtonApplicationMenu; sign: "≡" } }
        allDesktopsButton: Component { Key { buttonType: DecorationOptions.DecorationButtonOnAllDesktops; shape: "ring" } }
        minimizeButton: Component { Key { buttonType: DecorationOptions.DecorationButtonMinimize; shape: "line" } }
        maximizeButton: Component { Key { objectName: "maximizeButton"; buttonType: DecorationOptions.DecorationButtonMaximizeRestore; shape: "square" } }
        closeButton: Component { Key { buttonType: DecorationOptions.DecorationButtonClose; shape: "cross" } }
        keepAboveButton: Component { Key { buttonType: DecorationOptions.DecorationButtonKeepAbove; sign: "↑" } }
        keepBelowButton: Component { Key { buttonType: DecorationOptions.DecorationButtonKeepBelow; sign: "↓" } }
        shadeButton: Component { Key { buttonType: DecorationOptions.DecorationButtonShade; sign: "▴" } }
        helpButton: Component { Key { buttonType: DecorationOptions.DecorationButtonQuickHelp; sign: "?" } }
    }
}
