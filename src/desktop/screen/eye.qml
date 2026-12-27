// Экран Тропо изнутри: его обои, живая картинка для Следопыта и список открытых окон. Всё это строками в файл, их читает hands.py.
import QtQuick
import QtQuick.Window
import org.kde.layershell as LayerShell
import org.kde.taskmanager as TaskManager

Window {
    id: eye

    width: 1024
    height: 640
    visible: true
    color: "#04140f"
    title: "Обои"
    LayerShell.Window.layer: LayerShell.Window.LayerBackground
    LayerShell.Window.anchors: LayerShell.Window.AnchorTop | LayerShell.Window.AnchorBottom | LayerShell.Window.AnchorLeft | LayerShell.Window.AnchorRight
    LayerShell.Window.exclusionZone: -1
    LayerShell.Window.keyboardInteractivity: LayerShell.Window.KeyboardInteractivityNone

    function tell() {
        const rows = [];
        for (let i = 0; i < tasks.count; ++i) {
            const at = tasks.index(i, 0), box = tasks.data(at, TaskManager.AbstractTasksModel.Geometry);
            rows.push({ title: String(tasks.data(at, Qt.DisplayRole)), box: [box.x, box.y, box.width, box.height] });
        }
        console.warn("WINDOWS " + JSON.stringify(rows));
    }

    Image {
        anchors.fill: parent
        source: "file:///usr/share/wallpapers/TropokladGory/contents/images/3840x2160.png"
        sourceSize.width: 1024
        fillMode: Image.PreserveAspectCrop
    }
    TaskManager.ScreencastingRequest {
        id: cast
        outputName: Qt.application.screens[0].name
        onNodeIdChanged: console.warn("NODE " + cast.nodeId)
    }
    TaskManager.TasksModel {
        id: tasks
        groupMode: TaskManager.TasksModel.GroupDisabled
        onCountChanged: settle.restart()
        onDataChanged: settle.restart()
    }
    Timer { id: settle; interval: 200; onTriggered: eye.tell() }
}
