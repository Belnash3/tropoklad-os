// Слышит службу голоса. Отдельно от окна: не будет её модуля, окно всё равно откроется.
import QtQuick
import org.kde.plasma.workspace.dbus as DBus

Item {
    signal heard

    DBus.SignalWatcher {
        busType: DBus.BusType.Session
        service: "org.tropoklad.Voice"
        path: "/org/tropoklad/Voice"
        iface: "org.tropoklad.Voice"
        function dbusHeard() { heard(); }
        function dbusNow() {}
    }
}
