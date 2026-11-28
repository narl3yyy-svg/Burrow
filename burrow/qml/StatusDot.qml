import QtQuick
import org.kde.kirigami as Kirigami

// A small coloured dot for a tunnel status: green when active,
// pulsing amber while changing, grey when inactive.
Rectangle {
    id: dot

    property string status: "inactive"
    readonly property bool busy: status === "activating" || status === "deactivating"

    implicitWidth: Kirigami.Units.gridUnit * 0.6
    implicitHeight: implicitWidth
    radius: width / 2
    color: status === "active" ? Kirigami.Theme.positiveTextColor
         : busy ? Kirigami.Theme.neutralTextColor
         : Qt.rgba(Kirigami.Theme.textColor.r, Kirigami.Theme.textColor.g, Kirigami.Theme.textColor.b, 0.3)

    Behavior on color { ColorAnimation { duration: Kirigami.Units.shortDuration } }

    SequentialAnimation on opacity {
        running: dot.busy
        loops: Animation.Infinite
        onRunningChanged: if (!running) dot.opacity = 1
        NumberAnimation { to: 0.35; duration: 600; easing.type: Easing.InOutQuad }
        NumberAnimation { to: 1; duration: 600; easing.type: Easing.InOutQuad }
    }
}
