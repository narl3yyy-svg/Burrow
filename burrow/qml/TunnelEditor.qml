import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

// Create or edit a tunnel as a WireGuard text block, like the official apps.
Kirigami.Dialog {
    id: dialog

    property string original: ""          // "" when creating a new tunnel
    property var check: ({ ok: false, errors: [], warnings: [], publicKey: "" })
    property string nameProblem: ""
    property string saveError: ""
    readonly property bool canSave: nameProblem === "" && check.ok

    signal saved(string name)

    title: original ? "Edit Tunnel" : "New Tunnel"
    preferredWidth: Kirigami.Units.gridUnit * 36
    padding: Kirigami.Units.largeSpacing
    standardButtons: Kirigami.Dialog.NoButton

    function openNew() {
        original = ""
        nameField.text = Burrow.suggestName()
        textArea.text = Burrow.newTemplate()
        prepare()
    }

    function openEdit(name) {
        original = name
        nameField.text = name
        textArea.text = Burrow.configText(name)
        prepare()
    }

    function prepare() {
        saveError = ""
        revalidate()
        open()
        textArea.forceActiveFocus()
        textArea.cursorPosition = textArea.length
    }

    function revalidate() {
        nameProblem = Burrow.nameError(nameField.text.trim(), original)
        check = Burrow.validate(textArea.text)
    }

    function save() {
        if (!canSave) return
        const name = nameField.text.trim()
        const err = Burrow.saveTunnel(original, name, textArea.text)
        if (err) {
            saveError = err
            return
        }
        close()
        saved(name)
    }

    Timer {
        id: debounce
        interval: 150
        onTriggered: dialog.revalidate()
    }

    customFooterActions: [
        Kirigami.Action {
            text: "Save"
            icon.name: "document-save"
            enabled: dialog.canSave
            onTriggered: dialog.save()
        },
        Kirigami.Action {
            text: "Cancel"
            icon.name: "dialog-cancel"
            onTriggered: dialog.close()
        }
    ]

    Shortcut {
        sequences: [StandardKey.Save]
        enabled: dialog.opened
        onActivated: dialog.save()
    }

    ColumnLayout {
        spacing: Kirigami.Units.largeSpacing

        Kirigami.FormLayout {
            Layout.fillWidth: true

            QQC2.TextField {
                id: nameField
                Kirigami.FormData.label: "Name:"
                Layout.fillWidth: true
                maximumLength: 15
                placeholderText: "e.g. home or work-vpn"
                onTextChanged: debounce.restart()
                onAccepted: dialog.save()
            }
            QQC2.Label {
                Kirigami.FormData.label: "Public key:"
                Layout.fillWidth: true
                text: dialog.check.publicKey || "–"
                font.family: "monospace"
                textFormat: Text.PlainText
                elide: Text.ElideMiddle
            }
        }

        QQC2.ScrollView {
            Layout.fillWidth: true
            Layout.preferredHeight: Math.max(Kirigami.Units.gridUnit * 5,
                Math.min(Kirigami.Units.gridUnit * 13, applicationWindow().height - Kirigami.Units.gridUnit * 21))

            QQC2.TextArea {
                id: textArea
                font.family: "monospace"
                textFormat: TextEdit.PlainText
                wrapMode: TextEdit.NoWrap
                selectByMouse: true
                persistentSelection: true
                placeholderText: "[Interface]\nPrivateKey = …\nAddress = 10.0.0.2/32\nDNS = 1.1.1.1\n\n[Peer]\nPublicKey = …\nAllowedIPs = 0.0.0.0/0, ::/0\nEndpoint = vpn.example.com:51820"
                onTextChanged: debounce.restart()
            }
        }

        QQC2.Label {
            Layout.fillWidth: true
            Layout.preferredWidth: Kirigami.Units.gridUnit * 20  // stops wrap/size feedback
            wrapMode: Text.Wrap
            font: Kirigami.Theme.smallFont
            color: Kirigami.Theme.disabledTextColor
            text: "Paste the configuration from your VPN provider or server, or add an Address and a [Peer] below. "
                  + "A peer with AllowedIPs = 0.0.0.0/0, ::/0 sends all of your traffic through the tunnel."
        }

        Kirigami.InlineMessage {
            Layout.fillWidth: true
            Layout.preferredWidth: Kirigami.Units.gridUnit * 20
            visible: text !== ""
            type: Kirigami.MessageType.Error
            text: dialog.saveError || dialog.nameProblem
                  || dialog.check.errors.map(e => e.text).join("\n")
        }

        Kirigami.InlineMessage {
            Layout.fillWidth: true
            Layout.preferredWidth: Kirigami.Units.gridUnit * 20
            visible: dialog.check.ok && dialog.check.warnings.length > 0 && !dialog.saveError
            type: Kirigami.MessageType.Information
            text: dialog.check.warnings.map(e => e.text).join("\n")
        }
    }
}
