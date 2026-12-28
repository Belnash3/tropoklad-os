pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts

ColumnLayout {
    id: choice
    required property Talk conversation
    property color labelColor: hint.palette.text
    readonly property var request: conversation.selection
    readonly property var names: request?.models ?? []
    readonly property bool manual: names.length === 0
    Layout.fillWidth: true
    visible: !!request
    onVisibleChanged: {
        if (!visible)
            field.clear();
        else
            Qt.callLater(() => {
                if (choice.visible)
                    (choice.manual ? field : models).forceActiveFocus();
            });
    }
    QQC.Label {
        id: hint
        color: choice.labelColor
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        text: choice.manual ? "Сервис не дал список. Введи имя модели из поля model в примере запроса."
                            : "Выбери модель для проверки."
    }
    RowLayout {
        QQC.TextField {
            id: field
            visible: choice.manual
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            maximumLength: 120
            placeholderText: "Имя модели"
            Accessible.name: placeholderText
            onAccepted: if (save.enabled) save.clicked()
        }
        QQC.ComboBox {
            id: models
            visible: !choice.manual
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            Accessible.name: "Модель сервиса"
            model: choice.request?.required ? choice.names : ["Оставить введённую модель"].concat(choice.names)
        }
        QQC.Button {
            id: save
            text: "Сохранить"
            enabled: choice.manual ? !!field.text.trim() : models.currentIndex >= 0
            onClicked: choice.conversation.choose(choice.manual ? field.text.trim()
                : String(models.currentIndex + (choice.request.required ? 1 : 0)))
        }
        QQC.Button {
            text: "Отмена"
            onClicked: choice.conversation.choose("нет")
        }
    }
}
