import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.kirigamiaddons.formcard as FormCard

// Right-hand pane: status, interface and peer information for one tunnel.
QQC2.ScrollView {
    id: pane

    property string name: ""
    property string status: "inactive"
    property var info: ({})
    readonly property var live: name ? (Burrow.stats[name] || null) : null
    readonly property bool up: status === "active"
    readonly property bool busy: status === "activating" || status === "deactivating"

    signal editRequested()

    function reload() { info = name ? Burrow.details(name) : ({}) }
    onNameChanged: reload()

    function statusText() {
        switch (status) {
        case "active": return "Active"
        case "activating": return "Activating…"
        case "deactivating": return "Deactivating…"
        default: return "Inactive"
        }
    }

    function lastReceived() {
        if (!live || !live.lastReceived) return "Never"
        const secs = Math.max(0, Math.round(Date.now() / 1000 - live.lastReceived))
        return secs < 2 ? "Just now" : Burrow.formatDuration(secs) + " ago"
    }

    contentWidth: availableWidth
    QQC2.ScrollBar.horizontal.policy: QQC2.ScrollBar.AlwaysOff

    ColumnLayout {
        width: pane.availableWidth
        spacing: 0

        // ------------------------------------------------------------ header
        RowLayout {
            Layout.fillWidth: true
            Layout.maximumWidth: Kirigami.Units.gridUnit * 30
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: Kirigami.Units.gridUnit
            Layout.leftMargin: Kirigami.Units.largeSpacing
            Layout.rightMargin: Kirigami.Units.largeSpacing
            spacing: Kirigami.Units.largeSpacing

            ColumnLayout {
                Layout.fillWidth: true
                spacing: Kirigami.Units.smallSpacing

                Kirigami.Heading {
                    Layout.fillWidth: true
                    text: pane.name
                    level: 1
                    elide: Text.ElideRight
                }
                RowLayout {
                    spacing: Kirigami.Units.smallSpacing
                    StatusDot { status: pane.status }
                    QQC2.Label {
                        text: pane.statusText()
                              + (pane.up && pane.live ? " · " + Burrow.formatDuration(pane.live.connectedFor) : "")
                        color: Kirigami.Theme.disabledTextColor
                    }
                }
            }

            QQC2.Button {
                id: toggleButton
                text: pane.up || pane.status === "activating" ? "Deactivate" : "Activate"
                icon.name: pane.up || pane.status === "activating" ? "network-disconnect" : "network-connect"
                enabled: !pane.busy && pane.info.ok === true && Burrow.networkManagerAvailable
                highlighted: !pane.up
                onClicked: Burrow.toggle(pane.name)
            }
        }

        Kirigami.InlineMessage {
            Layout.fillWidth: true
            Layout.maximumWidth: Kirigami.Units.gridUnit * 30
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: Kirigami.Units.largeSpacing
            Layout.leftMargin: Kirigami.Units.largeSpacing
            Layout.rightMargin: Kirigami.Units.largeSpacing
            visible: pane.up && pane.live !== null && pane.live.noReply
            type: Kirigami.MessageType.Warning
            text: "No reply from the peer yet. Check the endpoint, the keys and that the server is reachable."
        }

        Kirigami.InlineMessage {
            Layout.fillWidth: true
            Layout.maximumWidth: Kirigami.Units.gridUnit * 30
            Layout.alignment: Qt.AlignHCenter
            Layout.topMargin: Kirigami.Units.largeSpacing
            Layout.leftMargin: Kirigami.Units.largeSpacing
            Layout.rightMargin: Kirigami.Units.largeSpacing
            visible: pane.info.ok === false
            type: Kirigami.MessageType.Error
            text: "This configuration has problems: " + (pane.info.errors || []).join(" ")
            actions: Kirigami.Action {
                text: "Edit"
                icon.name: "document-edit"
                onTriggered: pane.editRequested()
            }
        }

        // ------------------------------------------------------------ interface
        FormCard.FormHeader { title: "Interface" }
        FormCard.FormCard {
            FormCard.FormTextDelegate {
                text: "Public key"
                description: pane.info.publicKey || "–"
                descriptionItem.font.family: "monospace"
                descriptionItem.textFormat: Text.PlainText
                trailing: QQC2.ToolButton {
                    icon.name: "edit-copy"
                    display: QQC2.AbstractButton.IconOnly
                    text: "Copy public key"
                    enabled: !!pane.info.publicKey
                    QQC2.ToolTip.text: text
                    QQC2.ToolTip.visible: hovered
                    QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
                    onClicked: {
                        Burrow.copyText(pane.info.publicKey)
                        applicationWindow().showPassiveNotification("Public key copied")
                    }
                }
            }
            FormCard.FormDelegateSeparator {}
            FormCard.FormTextDelegate {
                text: "Addresses"
                description: pane.info.addresses || "None"
            }
            FormCard.FormDelegateSeparator { visible: !!pane.info.dns }
            FormCard.FormTextDelegate {
                visible: !!pane.info.dns
                text: "DNS servers"
                description: pane.info.dns || ""
            }
            FormCard.FormDelegateSeparator { visible: !!pane.info.listenPort }
            FormCard.FormTextDelegate {
                visible: !!pane.info.listenPort
                text: "Listen port"
                description: pane.info.listenPort || ""
            }
            FormCard.FormDelegateSeparator { visible: !!pane.info.mtu }
            FormCard.FormTextDelegate {
                visible: !!pane.info.mtu
                text: "MTU"
                description: pane.info.mtu || ""
            }
            FormCard.FormDelegateSeparator {}
            FormCard.FormTextDelegate {
                text: "Routing"
                description: pane.info.fullTunnel
                             ? "All traffic goes through this tunnel while it is active"
                             : "Only the peers' Allowed IPs go through this tunnel"
                leading: Kirigami.Icon {
                    source: pane.info.fullTunnel ? "security-high" : "network-wired"
                    implicitWidth: Kirigami.Units.iconSizes.smallMedium
                    implicitHeight: implicitWidth
                }
            }
        }

        // ------------------------------------------------------------ transfer
        FormCard.FormHeader {
            title: "Transfer"
            visible: pane.up && pane.live !== null
        }
        FormCard.FormCard {
            visible: pane.up && pane.live !== null
            FormCard.FormTextDelegate {
                text: "Received"
                description: pane.live ? Burrow.formatBytes(pane.live.rx) + "   ·   "
                                         + Burrow.formatBytes(pane.live.rxRate) + "/s" : ""
                leading: Kirigami.Icon {
                    source: "arrow-down"
                    implicitWidth: Kirigami.Units.iconSizes.smallMedium
                    implicitHeight: implicitWidth
                }
            }
            FormCard.FormDelegateSeparator {}
            FormCard.FormTextDelegate {
                text: "Sent"
                description: pane.live ? Burrow.formatBytes(pane.live.tx) + "   ·   "
                                         + Burrow.formatBytes(pane.live.txRate) + "/s" : ""
                leading: Kirigami.Icon {
                    source: "arrow-up"
                    implicitWidth: Kirigami.Units.iconSizes.smallMedium
                    implicitHeight: implicitWidth
                }
            }
            FormCard.FormDelegateSeparator {}
            FormCard.FormTextDelegate {
                text: "Last data received"
                description: pane.live ? pane.lastReceived() : ""
            }
        }

        // ------------------------------------------------------------ peers
        Repeater {
            model: pane.info.peers || []

            delegate: ColumnLayout {
                id: peerBlock
                required property var modelData
                required property int index
                Layout.fillWidth: true
                spacing: 0

                FormCard.FormHeader {
                    title: (pane.info.peers || []).length > 1 ? "Peer " + (peerBlock.index + 1) : "Peer"
                }
                FormCard.FormCard {
                    FormCard.FormTextDelegate {
                        text: "Public key"
                        description: peerBlock.modelData.publicKey
                        descriptionItem.font.family: "monospace"
                        descriptionItem.textFormat: Text.PlainText
                    }
                    FormCard.FormDelegateSeparator { visible: peerBlock.modelData.presharedKey }
                    FormCard.FormTextDelegate {
                        visible: peerBlock.modelData.presharedKey
                        text: "Preshared key"
                        description: "Enabled"
                    }
                    FormCard.FormDelegateSeparator {}
                    FormCard.FormTextDelegate {
                        text: "Endpoint"
                        description: peerBlock.modelData.endpoint || "None (waits for the peer)"
                    }
                    FormCard.FormDelegateSeparator {}
                    FormCard.FormTextDelegate {
                        text: "Allowed IPs"
                        description: peerBlock.modelData.allowedIps || "None"
                    }
                    FormCard.FormDelegateSeparator { visible: peerBlock.modelData.keepalive > 0 }
                    FormCard.FormTextDelegate {
                        visible: peerBlock.modelData.keepalive > 0
                        text: "Persistent keepalive"
                        description: "Every " + peerBlock.modelData.keepalive + " seconds"
                    }
                }
            }
        }

        // ------------------------------------------------------------ warnings
        FormCard.FormHeader {
            title: "Notes"
            visible: (pane.info.warnings || []).length > 0
        }
        FormCard.FormCard {
            visible: (pane.info.warnings || []).length > 0
            Repeater {
                model: pane.info.warnings || []
                delegate: FormCard.FormTextDelegate {
                    required property string modelData
                    text: modelData
                    textItem.wrapMode: Text.Wrap
                    leading: Kirigami.Icon {
                        source: "dialog-warning"
                        implicitWidth: Kirigami.Units.iconSizes.smallMedium
                        implicitHeight: implicitWidth
                    }
                }
            }
        }

        Item { Layout.preferredHeight: Kirigami.Units.gridUnit }
    }
}
