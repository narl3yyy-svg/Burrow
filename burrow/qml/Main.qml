import QtCore
import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Dialogs
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

Kirigami.ApplicationWindow {
    id: root

    title: "Burrow"
    width: Kirigami.Units.gridUnit * 50
    height: Kirigami.Units.gridUnit * 34
    minimumWidth: Kirigami.Units.gridUnit * 30
    minimumHeight: Kirigami.Units.gridUnit * 22
    visible: false  // shown from Python (it may start in the tray)

    property string selected: ""
    readonly property string selectedStatus: selected ? statusOf(selected) : "inactive"

    // Bumped whenever statuses change so bindings that call statusOf() update.
    property int statusRevision: 0
    function statusOf(name) { statusRevision; return Burrow.status(name) }

    pageStack.globalToolBar.style: Kirigami.ApplicationHeaderStyle.ToolBar
    pageStack.initialPage: mainPage

    onClosing: (close) => {
        if (App.trayAvailable) {
            close.accepted = false
            root.hide()
        }
    }

    // Minimize goes to the tray only, not the taskbar. This covers X11; on
    // Wayland KWin reports the minimize instead (burrow/minimize.py).
    onVisibilityChanged: (visibility) => {
        if (visibility === Window.Minimized && App.trayAvailable)
            Qt.callLater(root.hide)
    }

    Connections {
        target: Burrow
        function onStatusChanged() { root.statusRevision++ }
        function onTunnelsChanged() { root.ensureSelection() }
        function onMessage(text, kind) {
            if (kind === "error") {
                errorBanner.text = text
                errorBanner.visible = true
            } else {
                root.showPassiveNotification(text)
            }
        }
    }

    function ensureSelection() {
        const names = Burrow.names()
        if (names.length === 0)
            selected = ""
        else if (names.indexOf(selected) < 0)
            selected = names[0]
        list.currentIndex = names.indexOf(selected)
        details.reload()
    }

    function select(name) {
        if (Burrow.names().indexOf(name) < 0) return
        selected = name
        ensureSelection()
    }

    function addEmptyTunnel() { editor.openNew() }
    function editSelected() { if (selected) editor.openEdit(selected) }

    Kirigami.Action {
        id: addEmptyAction
        text: "Add Empty Tunnel…"
        icon.name: "list-add"
        shortcut: StandardKey.New
        onTriggered: root.addEmptyTunnel()
    }
    Kirigami.Action {
        id: importAction
        text: "Import from File…"
        icon.name: "document-import"
        shortcut: StandardKey.Open
        onTriggered: importDialog.open()
    }

    Component.onCompleted: ensureSelection()

    // ---------------------------------------------------------------- page
    Kirigami.Page {
        id: mainPage

        title: "Tunnels"
        padding: 0

        actions: [
            Kirigami.Action {
                text: "Add Tunnel"
                icon.name: "list-add"
                Kirigami.Action {
                    text: addEmptyAction.text
                    icon.name: addEmptyAction.icon.name
                    onTriggered: addEmptyAction.trigger()
                }
                Kirigami.Action {
                    text: importAction.text
                    icon.name: importAction.icon.name
                    onTriggered: importAction.trigger()
                }
            },
            Kirigami.Action {
                text: "Edit"
                icon.name: "document-edit"
                enabled: root.selected !== ""
                shortcut: "Ctrl+E"
                onTriggered: root.editSelected()
            },
            Kirigami.Action {
                text: "Menu"
                icon.name: "application-menu"
                displayHint: Kirigami.DisplayHint.IconOnly

                Kirigami.Action {
                    text: "Export…"
                    icon.name: "document-export"
                    enabled: root.selected !== ""
                    onTriggered: exportDialog.open()
                }
                Kirigami.Action {
                    text: "Delete…"
                    icon.name: "edit-delete"
                    enabled: root.selected !== ""
                    shortcut: StandardKey.Delete
                    onTriggered: deletePrompt.open()
                }
                Kirigami.Action {
                    text: "Reconnect Last Tunnel on Start"
                    icon.name: "view-refresh"
                    checkable: true
                    checked: Burrow.reconnectOnStart
                    onToggled: Burrow.reconnectOnStart = checked
                }
                Kirigami.Action {
                    text: "About Burrow"
                    icon.name: "help-about"
                    onTriggered: aboutPrompt.open()
                }
                Kirigami.Action {
                    text: "Quit"
                    icon.name: "application-exit"
                    shortcut: StandardKey.Quit
                    onTriggered: App.quit()
                }
            }
        ]

        ColumnLayout {
            anchors.fill: parent
            spacing: 0

            Kirigami.InlineMessage {
                id: errorBanner
                Layout.fillWidth: true
                type: Kirigami.MessageType.Error
                position: Kirigami.InlineMessage.Position.Header
                showCloseButton: true
                visible: false
            }

            Kirigami.InlineMessage {
                Layout.fillWidth: true
                type: Kirigami.MessageType.Warning
                position: Kirigami.InlineMessage.Position.Header
                visible: !Burrow.networkManagerAvailable
                text: "NetworkManager was not found. Burrow uses it to bring tunnels up and down."
            }

            RowLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 0

                // ---------------------------------------------------- sidebar
                QQC2.ScrollView {
                    Layout.preferredWidth: Kirigami.Units.gridUnit * 14
                    Layout.fillHeight: true
                    visible: Burrow.count > 0

                    Kirigami.Theme.colorSet: Kirigami.Theme.View
                    Kirigami.Theme.inherit: false
                    background: Rectangle { color: Kirigami.Theme.backgroundColor }

                    ListView {
                        id: list
                        model: Burrow.tunnels
                        clip: true
                        keyNavigationEnabled: true
                        activeFocusOnTab: true
                        topMargin: Kirigami.Units.smallSpacing
                        bottomMargin: Kirigami.Units.smallSpacing
                        onCurrentIndexChanged: {
                            const name = Burrow.names()[currentIndex]
                            if (name && name !== root.selected) {
                                root.selected = name
                                details.reload()
                            }
                        }

                        delegate: QQC2.ItemDelegate {
                            id: row
                            required property string name
                            required property string status
                            required property int index

                            width: ListView.view.width
                            highlighted: ListView.isCurrentItem
                            onClicked: { list.currentIndex = index; list.forceActiveFocus() }
                            onDoubleClicked: Burrow.toggle(name)

                            contentItem: RowLayout {
                                spacing: Kirigami.Units.largeSpacing
                                StatusDot { status: row.status; Layout.leftMargin: Kirigami.Units.smallSpacing }
                                QQC2.Label {
                                    Layout.fillWidth: true
                                    text: row.name
                                    elide: Text.ElideRight
                                    font.weight: row.status === "active" ? Font.DemiBold : Font.Normal
                                }
                            }
                        }

                        Keys.onReturnPressed: if (root.selected) Burrow.toggle(root.selected)
                        Keys.onSpacePressed: if (root.selected) Burrow.toggle(root.selected)
                    }
                }

                Kirigami.Separator {
                    Layout.fillHeight: true
                    visible: Burrow.count > 0
                }

                // ---------------------------------------------------- details
                TunnelDetails {
                    id: details
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    visible: Burrow.count > 0
                    name: root.selected
                    status: root.selectedStatus
                    onEditRequested: root.editSelected()
                }

                Kirigami.PlaceholderMessage {
                    Layout.fillWidth: true
                    Layout.alignment: Qt.AlignCenter
                    Layout.margins: Kirigami.Units.gridUnit * 2
                    visible: Burrow.count === 0
                    icon.source: App.iconUrl
                    text: "No tunnels yet"
                    explanation: "Paste a WireGuard configuration into a new tunnel, or import a .conf file. You can also drop .conf files onto this window."
                    helpfulAction: addEmptyAction
                    QQC2.Button {
                        Layout.alignment: Qt.AlignHCenter
                        action: importAction
                    }
                }
            }
        }

        DropArea {
            anchors.fill: parent
            keys: ["text/uri-list"]
            onDropped: (drop) => {
                if (drop.hasUrls) {
                    const added = Burrow.importFiles(drop.urls)
                    if (added) root.select(added)
                    drop.acceptProposedAction()
                }
            }
        }
    }

    // ---------------------------------------------------------------- dialogs
    TunnelEditor {
        id: editor
        onSaved: (name) => root.select(name)
    }

    FileDialog {
        id: importDialog
        title: "Import WireGuard Tunnels"
        fileMode: FileDialog.OpenFiles
        nameFilters: ["WireGuard configuration (*.conf)", "All files (*)"]
        onAccepted: {
            const added = Burrow.importFiles(selectedFiles)
            if (added) root.select(added)
        }
    }

    FileDialog {
        id: exportDialog
        title: "Export Tunnel"
        fileMode: FileDialog.SaveFile
        defaultSuffix: "conf"
        nameFilters: ["WireGuard configuration (*.conf)"]
        currentFile: StandardPaths.writableLocation(StandardPaths.DocumentsLocation) + "/" + root.selected + ".conf"
        onAccepted: {
            const err = Burrow.exportTunnel(root.selected, selectedFile.toString())
            if (err) { errorBanner.text = err; errorBanner.visible = true }
        }
    }

    Kirigami.PromptDialog {
        id: deletePrompt
        title: "Delete “" + root.selected + "”?"
        subtitle: root.selectedStatus === "active"
                  ? "The tunnel will be disconnected and its configuration removed. This cannot be undone."
                  : "Its configuration, including the private key, will be removed. This cannot be undone."
        standardButtons: Kirigami.Dialog.NoButton
        customFooterActions: [
            Kirigami.Action {
                text: "Delete"
                icon.name: "edit-delete"
                onTriggered: { Burrow.deleteTunnel(root.selected); deletePrompt.close() }
            },
            Kirigami.Action {
                text: "Cancel"
                icon.name: "dialog-cancel"
                onTriggered: deletePrompt.close()
            }
        ]
    }

    Kirigami.PromptDialog {
        id: aboutPrompt
        title: "Burrow " + App.version
        subtitle: "WireGuard tunnels for KDE Plasma.\nTunnels are run by NetworkManager's built-in WireGuard support.\n\nhttps://github.com/narl3yyy-svg/Burrow"
        standardButtons: Kirigami.Dialog.Close
    }
}
