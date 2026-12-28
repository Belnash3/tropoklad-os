// При переходе по Tab прокручиваем форму до поля или кнопки с фокусом.
import QtQuick
import QtQuick.Controls as QQC

QQC.ScrollView {
    id: scroll
    contentWidth: availableWidth
    clip: true

    readonly property Item current: Window.activeFocusItem
    onCurrentChanged: Qt.callLater(reveal)
    onAvailableHeightChanged: Qt.callLater(reveal)
    onContentHeightChanged: Qt.callLater(reveal)

    function reveal() {
        const view = contentItem as Flickable;
        if (!view || !visible || !current)
            return;
        let item = current;
        while (item && item !== view)
            item = item.parent;
        if (!item)
            return;
        const y = current.mapToItem(view.contentItem, 0, 0).y;
        if (y < view.contentY)
            view.contentY = y;
        else if (y + current.height > view.contentY + view.height)
            view.contentY = y + current.height - view.height;
    }
}
