// Табличка на стене над головой Тропо: температура и нагрузка железа. Показания даёт служба датчиков KDE (ksystemstats).
// Железо у всех разное, поэтому датчики находит сама. Чего у компьютера нет, того на табличке нет.
pragma ComponentBehavior: Bound

import QtQml
import QtQuick
import org.kde.ksysguard.sensors as Sensors
import org.kde.plasma.plasma5support as P5

Rectangle {
    id: board

    required property int px                       // сторона одного пикселя рисунка
    property bool shown: true
    property var ids: []                           // все датчики этого компьютера
    readonly property var gpus: [...new Set(ids.map(i => /^gpu\/(gpu\d+)\//.exec(i)?.[1]).filter(Boolean))].sort()
    readonly property var disks: drives(ids)
    property string picked: ""                     // какую из нескольких видеокарт показываем
    readonly property string gpu: gpus.length > 1 ? picked : gpus[0] ?? ""
    property bool laptop: false
    property real diskHeat: NaN
    readonly property int lines: [cpu, video, memory, disk].filter(l => l.known).length

    // Диск с Windows рядом бывает SATA, а система на NVMe: греется обычно он. Нет NVMe, тогда SATA.
    function drives(all: var): var {
        const nvme = all.filter(i => /^lmsensors\/nvme-[^\/]+\/temp1$/.test(i));
        return nvme.length ? nvme : all.filter(i => /^lmsensors\/drivetemp-[^\/]+\/temp1$/.test(i));
    }

    // Большая видеокарта это та, где больше памяти. На ноутбуке берём встроенную: опрос не давал бы большой уснуть и сажал батарею.
    function best(cards: var): string {
        const row = cards.slice().sort((a, b) => (a.size || 0) - (b.size || 0));
        return (laptop ? row[0] : row[row.length - 1]).name;
    }

    function walk(parent: var, found: var): var {
        for (let row = 0; row < tree.rowCount(parent); row++) {
            const spot = tree.index(row, 0, parent), id = tree.data(spot, Sensors.SensorTreeModel.SensorId);
            if (id)
                found.push(id);
            walk(spot, found);
        }
        return found;
    }

    function look() {
        const now = walk(tree.index(-1, -1), []);
        if (now.length !== ids.length)
            ids = now;
    }

    function feel() {
        let most = NaN;
        for (let i = 0; i < heats.count; i++) {
            const one = heats.objectAt(i)?.number ?? NaN;
            if (one > 0 && !(most > one))
                most = one;
        }
        diskHeat = most;
    }

    visible: shown && lines > 0
    height: (6 * lines + 2) * px
    color: "#030e0b"
    border { width: 1; color: "#1b5a48" }

    Sensors.SensorTreeModel {
        id: tree
        onRowsInserted: Qt.callLater(board.look)
        onRowsRemoved: Qt.callLater(board.look)
        onModelReset: Qt.callLater(board.look)
    }

    component Probe: Sensors.Sensor {
        readonly property real number: value === undefined || value === null || value === "" ? NaN : Number(value)
        enabled: board.shown && sensorId !== ""
        updateRateLimit: 2000
    }

    Probe { id: cpuTemp; sensorId: "cpu/all/maximumTemperature" }
    Probe { id: cpuLoad; sensorId: "cpu/all/usage" }
    Probe { id: gpuTemp; sensorId: board.gpu && `gpu/${board.gpu}/temperature` }
    Probe { id: gpuLoad; sensorId: board.gpu && `gpu/${board.gpu}/usage` }
    Probe { id: memLoad; sensorId: "memory/physical/usedPercent" }
    Probe { id: diskLoad; sensorId: "disk/all/usedPercent" }
    Instantiator {
        id: heats
        model: board.disks
        delegate: Probe {
            required property string modelData
            sensorId: modelData
            onNumberChanged: Qt.callLater(board.feel)
        }
    }

    // Видеокарт несколько: один раз спрашиваем, сколько у каждой памяти и ноутбук ли это.
    Instantiator {
        id: sizes
        model: board.gpus.length > 1 && !board.picked ? board.gpus : []
        delegate: Probe {
            required property string modelData
            sensorId: `gpu/${modelData}/totalVram`
        }
    }
    P5.DataSource {
        engine: "executable"
        // Батарейка мыши тоже числится батареей, у неё scope Device.
        connectedSources: sizes.count ? ["for d in /sys/class/power_supply/*; do " +
            "grep -qs Battery $d/type && ! grep -qs Device $d/scope && echo $d; done"] : []
        onNewData: (source, data) => board.laptop = data.stdout.length > 0
    }
    Timer {
        interval: 5000
        running: sizes.count > 0
        onTriggered: board.picked = board.best(board.gpus.map((name, i) => ({ name, size: sizes.objectAt(i)?.number })))
    }

    component Word: Text {
        textFormat: Text.PlainText
        color: "#7df5bb"
        font { family: "JetBrains Mono"; pixelSize: Math.max(9, 3 * board.px) }
    }
    component Line: Item {
        id: line

        required property string title
        required property real load                // 0..100
        property real heat: NaN
        property real warm: 80
        property real hot: 90
        readonly property bool hasHeat: heat > 0    // в виртуальной машине датчик есть, а градусника нет: он отвечает нулём
        readonly property bool known: hasHeat || !isNaN(load)
        readonly property int lit: isNaN(load) ? 0 : Math.max(load > 0 ? 1 : 0, Math.round(load / 10))

        visible: known
        width: parent.width
        height: 6 * board.px

        Word { text: line.title; color: "#5f9a82" }
        Word {
            visible: line.hasHeat
            anchors { right: parent.right; rightMargin: 9 * board.px }
            text: Math.round(line.heat) + "°"
            color: line.heat >= line.hot ? "#ff7b6b" : line.heat >= line.warm ? "#ffd479" : "#7df5bb"
            font.bold: true
        }
        Word {
            visible: !isNaN(line.load)
            anchors.right: parent.right
            text: Math.round(line.load) + "%"
            color: line.lit > 9 ? "#ffd479" : "#a9dcc5"
        }
        Row {
            visible: !isNaN(line.load)
            anchors { left: parent.left; bottom: parent.bottom; bottomMargin: board.px }
            spacing: 2
            Repeater {
                model: 10
                delegate: Rectangle {
                    required property int index
                    width: (line.width - 18) / 10
                    height: Math.max(2, Math.floor(board.px * 0.8))
                    color: index >= line.lit ? "#123a2f" : line.lit > 9 ? "#ffd479" : "#2fae7d"
                }
            }
        }
    }

    Column {
        anchors { fill: parent; leftMargin: 2 * board.px; rightMargin: 2 * board.px; topMargin: board.px }

        Line { id: cpu; title: "Проц"; heat: cpuTemp.number; load: cpuLoad.number }
        Line { id: video; title: "Видео"; heat: gpuTemp.number; load: gpuLoad.number; warm: 75; hot: 84 }
        Line { id: memory; title: "Память"; load: memLoad.number }
        Line { id: disk; title: "Диск"; heat: board.diskHeat; load: diskLoad.number; warm: 65; hot: 74 }
    }
}
