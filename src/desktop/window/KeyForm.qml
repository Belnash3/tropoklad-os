pragma ComponentBehavior: Bound

import QtQuick
import QtQuick.Controls as QQC
import QtQuick.Layouts
import org.kde.plasma.plasma5support as P5
import org.kde.kirigami as Kirigami

QQC.Dialog {
    id: dialog

    // Без рамки пустое поле сливается с тёмным окном.
    component Field: QQC.TextField {
        id: field
        Layout.fillWidth: true
        Accessible.name: placeholderText
        background: Rectangle {
            color: Kirigami.Theme.backgroundColor
            radius: Kirigami.Units.cornerRadius
            border.width: 1
            border.color: field.activeFocus ? Kirigami.Theme.focusColor : Qt.alpha(Kirigami.Theme.textColor, 0.35)
        }
    }

    signal submit(string payload)
    property bool keepModel: false      // В «Знакомстве» оставляем модель, которую проверил человек
    property string page: ""
    property string guessed: ""
    property string pending: ""
    readonly property bool showAddress: !page || details.checked

    P5.DataSource {
        id: lookup
        engine: "executable"
        onNewData: (source, data) => {
            disconnectSource(source);
            if (source !== dialog.pending)
                return;
            dialog.pending = "";
            try {
                dialog.guessed = JSON.parse(data.stdout).url || "";
            } catch (e) { dialog.guessed = ""; }
            address.text = dialog.guessed;
            if (!dialog.guessed || dialog.addressProblem || !service.text.trim()) {
                details.checked = true;
                if (!secret.activeFocus || !secret.text)
                    address.forceActiveFocus();
            }
        }
    }
    readonly property string baseUrl: address.text.trim().replace(/\/+$/, "").replace(/\/chat\/completions$/, "")
    readonly property string addressProblem: {
        if (baseUrl && (!/^https:\/\//i.test(baseUrl) && !/^http:\/\/(localhost|127\.0\.0\.1)(:|\/|$)/.test(baseUrl)))
            return "Вставь адрес API, который начинается с https://";
        if (baseUrl && (baseUrl === page.replace(/\/+$/, "")
                || /^https:\/\/(docs|console|dashboard)\./i.test(baseUrl)
                || /\/(docs?|documentation|pricing|dashboard|console|quickstart|settings|api-keys|login|playground)(\/|$)|\.html?$|[?#]/i.test(baseUrl)))
            return "Это похоже на страницу сайта. Вставь Base URL.";
        return "";
    }
    readonly property string problem: {
        if (addressProblem)
            return addressProblem;
        if (/['"«»“”‘’]/.test(secret.text))
            return "Убери кавычки вокруг ключа.";
        if (/\s/.test(secret.text.trim()))
            return "Внутри ключа есть пробел или перенос строки.";
        return "";
    }
    property string caution: ""         // что сервис делает с перепиской, если об этом надо знать

    parent: QQC.Overlay.overlay
    anchors.centerIn: parent
    width: Math.min(parent.width - Kirigami.Units.gridUnit * 2, Kirigami.Units.gridUnit * 24)
    height: Math.min(implicitHeight, parent.height - Kirigami.Units.gridUnit)
    title: "Добавить ключ"
    modal: true
    focus: true
    function guessCommand(link: string): string {
        return "tropo keys guess '" + link.replace(/'/g, "'\\''") + "'";
    }
    function fill(data: var) {
        page = data.page ?? "";
        service.text = data.name;
        address.text = data.url;
        modelName.text = data.model;
        expires.text = data.expires;
        caution = data.warn ?? "";
        if (page && !address.text) {
            pending = guessCommand(page);
            lookup.connectSource(pending);
        } else if (problem || !service.text.trim()) {
            details.checked = true;
        }
        open();
    }
    onOpened: page ? secret.forceActiveFocus() : service.forceActiveFocus()
    onClosed: {
        pending = "";
        guessed = "";
        details.checked = false;
        secret.clear();
        service.clear();
        address.clear();
        modelName.clear();
        expires.clear();
        caution = "";
        page = "";
    }
    contentItem: FocusScroll {
        id: scroll
        ColumnLayout {
            objectName: "rows"
            width: scroll.availableWidth
            spacing: Kirigami.Units.smallSpacing
            QQC.Label {
                Layout.fillWidth: true
                visible: !!dialog.page
                text: service.text
                textFormat: Text.PlainText
                font.bold: true
                wrapMode: Text.Wrap
            }
            QQC.Label {
                id: destination
                Layout.fillWidth: true
                visible: !!text
                text: dialog.pending ? "Ищу адрес сервиса без ключа…"
                    : !dialog.baseUrl ? (dialog.page ? "Адрес не найден. Введи его в разделе «Подробнее»." : "")
                    : dialog.guessed === dialog.baseUrl ? "Похоже, адрес такой: " + dialog.baseUrl + ". Ключ уйдёт сюда"
                    : "Ключ уйдёт на " + dialog.baseUrl
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
            }
            QQC.Button {
                id: details
                text: "Подробнее"
                checkable: true
                enabled: !dialog.pending
            }
            Field {
                id: service
                visible: dialog.showAddress
                placeholderText: "Имя"
                maximumLength: 60
            }
            Field {
                id: address
                visible: dialog.showAddress
                placeholderText: "Адрес сервиса (https://…)"
            }
            QQC.Label {
                Layout.fillWidth: true
                visible: dialog.showAddress
                text: "На сайте сервиса открой раздел API или Quickstart. Скопируй адрес из поля Base URL. Он начинается с https://"
                wrapMode: Text.Wrap
                font: Kirigami.Theme.smallFont
            }
            QQC.Button {
                visible: !!dialog.page && details.checked
                text: "Открыть страницу сервиса"
                onClicked: Qt.openUrlExternally(dialog.page)
            }
            Field {
                id: modelName
                visible: details.checked
                placeholderText: "Модель (необязательно)"
                maximumLength: 120
            }
            QQC.Label {
                Layout.fillWidth: true
                visible: details.checked
                text: "Оставь поле пустым для выбора из списка или возьми имя модели из поля model в примере запроса."
                wrapMode: Text.Wrap
                font: Kirigami.Theme.smallFont
            }
            Field {
                id: expires
                visible: details.checked
                placeholderText: "Последний день (ГГГГ-ММ-ДД), если известен"
            }
            QQC.Label {
                id: warning
                Layout.fillWidth: true
                text: "Когда агент работает, этот сервис видит журналы и настройки компьютера."
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                font: Kirigami.Theme.smallFont
            }
            QQC.Label {
                Layout.fillWidth: true
                visible: dialog.caution !== ""
                text: "Осторожно: сервис " + dialog.caution + "."
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                color: Kirigami.Theme.neutralTextColor
                font: Kirigami.Theme.smallFont
            }
            Field {
                id: secret
                placeholderText: "Ключ"
                Accessible.description: destination.text + " " + warning.text
                echoMode: TextInput.Password
                passwordMaskDelay: 0
                inputMethodHints: Qt.ImhSensitiveData | Qt.ImhNoPredictiveText
                maximumLength: 4000
                onAccepted: if (send.enabled) send.clicked()
            }
            QQC.Label {
                Layout.fillWidth: true
                visible: text !== ""
                text: dialog.problem
                color: Kirigami.Theme.negativeTextColor
                wrapMode: Text.Wrap
            }
            RowLayout {
                QQC.Button {
                    id: send
                    objectName: "submitKey"
                    text: "Проверить и добавить"
                    Accessible.name: text
                    highlighted: true
                    enabled: !dialog.problem && service.text.trim().length > 0 && address.text.trim().length > 0
                        && !dialog.pending && !!dialog.baseUrl && secret.text.trim().length > 0
                    onClicked: {
                        const payload = JSON.stringify({name: service.text.trim(), url: dialog.baseUrl, page: dialog.page,
                            model: modelName.text.trim(), keepModel: dialog.keepModel, expires: expires.text.trim(), key: secret.text.trim()});
                        secret.clear();
                        dialog.close();
                        dialog.submit(payload);
                    }
                }
                QQC.Button {
                    text: "Отмена"
                    Accessible.name: text
                    onClicked: dialog.close()
                }
            }
        }
    }
}
