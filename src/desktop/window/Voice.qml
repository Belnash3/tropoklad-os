// Слышит службу голоса. Отдельно от окна: не будет её модуля, окно всё равно откроется.
import QtQuick
import org.kde.plasma.workspace.dbus as DBus

Item {
    id: voice
    signal heard

    DBus.SignalWatcher {
        busType: DBus.BusType.Session
        service: "org.tropoklad.Voice"
        path: "/org/tropoklad/Voice"
        iface: "org.tropoklad.Voice"
        function dbusHeard() { voice.heard(); }
        function dbusNow() {}
    }
}
