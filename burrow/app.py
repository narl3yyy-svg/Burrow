"""Application start-up: Qt, QML engine, system tray and single-instance guard."""

from __future__ import annotations

import argparse
import os
import signal
import sys
from pathlib import Path

from PyQt6.QtCore import QObject, Qt, QTimer, QUrl, pyqtProperty, pyqtSlot
from PyQt6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PyQt6.QtNetwork import QLocalServer, QLocalSocket
from PyQt6.QtQml import QQmlApplicationEngine
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import __version__
from .controller import ACTIVE, ACTIVATING, DEACTIVATING, Controller
from .minimize import MinimizeToTray

HERE = Path(__file__).resolve().parent
APP_ID = "io.github.narl3yyy_svg.Burrow"


def _icon_path() -> Path:
    return HERE.parent / "data" / "burrow.svg"


class AppBridge(QObject):
    """Small object exposed to QML as ``App``."""

    def __init__(self, tray_available: bool, parent=None):
        super().__init__(parent)
        self._tray = tray_available

    @pyqtProperty(str, constant=True)
    def version(self):
        return __version__

    @pyqtProperty(bool, constant=True)
    def trayAvailable(self):
        return self._tray

    @pyqtProperty(str, constant=True)
    def iconUrl(self):
        return QUrl.fromLocalFile(str(_icon_path())).toString()

    @pyqtSlot()
    def quit(self):
        QApplication.quit()


class Tray(QObject):
    def __init__(self, controller: Controller, base_icon: QIcon, show_window, parent=None):
        super().__init__(parent)
        self._c = controller
        self._show = show_window
        self._idle = base_icon
        self._active = _badged(base_icon, QColor("#27ae60"))
        self._tray = QSystemTrayIcon(self._idle, self)
        self._tray.setToolTip("Burrow")
        self._menu = QMenu()
        self._tray.setContextMenu(self._menu)
        self._tray.activated.connect(self._on_activated)
        self._state = None
        controller.statusChanged.connect(self._rebuild)
        controller.tunnelsChanged.connect(self._rebuild)
        controller.tunnelEvent.connect(self._on_event)
        self._rebuild()
        self._tray.show()

    def _on_activated(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self._show(toggle=True)

    def _rebuild(self):
        model = self._c.tunnels
        state = [(n, model.status(n)) for n in model.names()]
        if state == self._state:
            return  # unchanged: don't rebuild (and close) an open menu
        self._state = state
        menu = self._menu
        menu.clear()
        active = [n for n in model.names() if model.status(n) == ACTIVE]
        self._tray.setIcon(self._active if active else self._idle)
        self._tray.setToolTip(f"Burrow: connected to {active[0]}" if active else "Burrow: not connected")
        if not model.names():
            none = menu.addAction("No tunnels yet")
            none.setEnabled(False)
        for name in model.names():
            status = model.status(name)
            label = name
            if status == ACTIVATING:
                label += "  (connecting…)"
            elif status == DEACTIVATING:
                label += "  (disconnecting…)"
            act = QAction(label, menu, checkable=True)
            act.setChecked(status in (ACTIVE, ACTIVATING))
            act.triggered.connect(lambda _=False, n=name: self._c.toggle(n))
            menu.addAction(act)
        menu.addSeparator()
        menu.addAction(QIcon.fromTheme(APP_ID, self._idle), "Show Burrow", lambda: self._show())
        menu.addAction(QIcon.fromTheme("application-exit"), "Quit", QApplication.quit)

    def _on_event(self, name, event):
        text = {
            "connected": f"Connected to {name}",
            "disconnected": f"Disconnected from {name}",
            "failed": f"Could not connect to {name}",
        }.get(event)
        if text:
            self._tray.showMessage("Burrow", text, self._active if event == "connected" else self._idle, 3000)


def _badged(icon: QIcon, color: QColor) -> QIcon:
    out = QIcon()
    for size in (16, 22, 24, 32, 48, 64):
        pm = icon.pixmap(size, size)
        if pm.isNull():
            pm = QPixmap(size, size)
            pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        d = max(size * 0.42, 6)
        p.setPen(QColor("white"))
        p.setBrush(color)
        p.drawEllipse(int(size - d), int(size - d), int(d) - 1, int(d) - 1)
        p.end()
        out.addPixmap(pm)
    return out


def _server_name() -> str:
    return f"burrow-{os.getuid()}"


def _signal_running_instance() -> bool:
    sock = QLocalSocket()
    sock.connectToServer(_server_name())
    if not sock.waitForConnected(300):
        return False
    sock.write(b"show\n")
    sock.flush()
    sock.waitForBytesWritten(300)
    sock.disconnectFromServer()
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="burrow", description="WireGuard tunnels for KDE Plasma.")
    parser.add_argument("--minimized", action="store_true", help="start hidden in the system tray")
    parser.add_argument("--version", action="version", version=f"Burrow {__version__}")
    args, qt_args = parser.parse_known_args(argv if argv is not None else sys.argv[1:])

    # Native Plasma look for Qt Quick Controls (Breeze, accent colour, fonts).
    os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "org.kde.desktop")
    QApplication.setApplicationName("burrow")
    QApplication.setApplicationDisplayName("Burrow")
    QApplication.setApplicationVersion(__version__)
    QApplication.setOrganizationDomain("github.com/narl3yyy-svg")
    QApplication.setDesktopFileName(APP_ID)
    app = QApplication([sys.argv[0], *qt_args])
    app.setQuitOnLastWindowClosed(False)

    if _signal_running_instance():
        return 0
    server = QLocalServer()
    QLocalServer.removeServer(_server_name())
    server.listen(_server_name())

    icon = QIcon.fromTheme(APP_ID, QIcon(str(_icon_path())))
    app.setWindowIcon(icon)

    controller = Controller()
    tray_ok = QSystemTrayIcon.isSystemTrayAvailable()
    bridge = AppBridge(tray_ok)

    engine = QQmlApplicationEngine()
    engine.rootContext().setContextProperty("Burrow", controller)
    engine.rootContext().setContextProperty("App", bridge)
    engine.load(QUrl.fromLocalFile(str(HERE / "qml" / "Main.qml")))
    if not engine.rootObjects():
        print("burrow: failed to load the interface (is Kirigami 6 installed?)", file=sys.stderr)
        return 1
    window = engine.rootObjects()[0]

    def show_window(toggle: bool = False):
        if toggle and window.isVisible() and window.isActive():
            window.hide()
            return
        window.showNormal()
        window.raise_()
        window.requestActivate()

    def on_connection():
        sock = server.nextPendingConnection()
        if sock is not None:
            sock.readyRead.connect(lambda: (sock.readAll(), show_window()))
            sock.disconnected.connect(sock.deleteLater)

    server.newConnection.connect(on_connection)

    tray = Tray(controller, icon, show_window) if tray_ok else None
    minimizer = MinimizeToTray(APP_ID, window.hide) if tray_ok else None
    if not (args.minimized and tray_ok):
        show_window()
    if not tray_ok:
        app.setQuitOnLastWindowClosed(True)

    # Ctrl+C in a terminal quits cleanly.
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    signal.signal(signal.SIGTERM, lambda *_: app.quit())
    heartbeat = QTimer(interval=500)
    heartbeat.timeout.connect(lambda: None)  # lets Python handle signals
    heartbeat.start()

    app.aboutToQuit.connect(controller.shutdown)
    if minimizer is not None:
        app.aboutToQuit.connect(minimizer.stop)
    controller.start()
    code = app.exec()
    server.close()
    del tray, minimizer, engine
    return code
