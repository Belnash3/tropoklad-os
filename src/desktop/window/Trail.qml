// Кусок тропы: пунктир входит сверху посередине, проходит через точку шага и уходит вниз посередине.
import QtQuick
import QtQuick.Shapes

Item {
    id: trail

    property bool east: false          // точка справа или слева от середины
    property bool first: false          // самый новый шаг, выше тропы нет
    property bool last: false           // начало пути, ниже тропы нет
    property color tint: "#22e06a"
    property real nodeY: 26
    readonly property real middle: width / 2
    readonly property real nodeX: middle + (east ? 1 : -1) * width * 0.26
    readonly property real lean: (nodeX - middle) * 0.5

    Shape {
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer

        ShapePath {
            strokeColor: trail.first ? "transparent" : trail.tint
            strokeWidth: 3
            strokeStyle: ShapePath.DashLine
            dashPattern: [3, 2.4]
            capStyle: ShapePath.RoundCap
            fillColor: "transparent"
            startX: trail.middle
            startY: 0
            PathCubic {
                x: trail.nodeX
                y: trail.nodeY
                control1X: trail.middle + trail.lean
                control1Y: trail.nodeY * 0.35
                control2X: trail.nodeX
                control2Y: trail.nodeY * 0.6
            }
        }
        ShapePath {
            strokeColor: trail.last ? "transparent" : trail.tint
            strokeWidth: 3
            strokeStyle: ShapePath.DashLine
            dashPattern: [3, 2.4]
            capStyle: ShapePath.RoundCap
            fillColor: "transparent"
            startX: trail.nodeX
            startY: trail.nodeY
            PathCubic {
                x: trail.middle
                y: trail.height
                control1X: trail.nodeX
                control1Y: trail.nodeY + (trail.height - trail.nodeY) * 0.55
                control2X: trail.middle + trail.lean
                control2Y: trail.height - (trail.height - trail.nodeY) * 0.2
            }
        }
    }
}
