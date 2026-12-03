"""Application start-up: Qt, QML engine, system tray and single-instance guard."""

from __future__ import annotations

import argparse
import ctypes
import ctypes.util
import gc
import os
import signal
import socket
import sys
import traceback
from pathlib import Path

from PyQt6.QtCore import (
    QObject,
    QSocketNotifier,
    Qt,
    QTimer,
    QUrl,
    pyqtProperty,
    pyqtSlot,
)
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


def _release_free_memory() -> None:
    """Hand memory freed by Python and Qt back to the system (glibc keeps it otherwise)."""
    gc.collect()
    try:
        libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6")
        libc.malloc_trim(0)
    except (OSError, AttributeError):
        pass


class WindowHost(QObject):
    """Owns the QML window, which is only created the first time it is shown.

    Burrow usually starts hidden in the tray at login, and the interface (Qt
    Quick, Kirigami and the graphics stack) is most of its memory, so a session
    that never opens the window never pays for it. Once created, the window is
    kept: tearing a Qt Quick window down and creating it again leaks memory in
    Qt and the graphics driver, while hiding and showing it does not.
    """

    TRIM_AFTER_HIDE_MS = 15000

    def __init__(self, controller: Controller, bridge: AppBridge, parent=None):
        super().__init__(parent)
        self._controller = controller
        self._bridge = bridge
        self._engine: QQmlApplicationEngine | None = None
        self._window = None
        self._trim_timer = QTimer(self, singleShot=True, interval=self.TRIM_AFTER_HIDE_MS)
        self._trim_timer.timeout.connect(_release_free_memory)

    @property
    def loaded(self) -> bool:
        return self._window is not None

    def load(self) -> bool:
        if self._window is not None:
            return True
        engine = QQmlApplicationEngine()  # no parent: dispose() destroys it at a known time
        engine.rootContext().setContextProperty("Burrow", self._controller)
        engine.rootContext().setContextProperty("App", self._bridge)
        engine.load(QUrl.fromLocalFile(str(HERE / "qml" / "Main.qml")))
        if not engine.rootObjects():
            print("burrow: failed to load the interface (is Kirigami 6 installed?)", file=sys.stderr)
            engine.deleteLater()
            return False
        self._engine = engine
        self._window = engine.rootObjects()[0]
        self._window.visibleChanged.connect(self._on_visible)
        return True

    def show(self, toggle: bool = False) -> None:
        w = self._window
        if toggle and w is not None and w.isVisible() and w.isActive():
            w.hide()
            return
        if not self.load():
            return
        w = self._window
        w.showNormal()
        w.raise_()
        w.requestActivate()

    def hide(self) -> None:
        if self._window is not None:
            self._window.hide()

    def dispose(self) -> None:
        """Destroy the interface while the objects it shows are still alive."""
        self._trim_timer.stop()
        self._window = None
        self._engine = None  # the last reference: the engine and its window go now

    def _on_visible(self, visible: bool) -> None:
        self._controller.setViewActive(visible)
        if visible:
            self._trim_timer.stop()
        else:
            self._trim_timer.start()  # give back what the open window no longer needs


def _excepthook(kind, value, tb) -> None:
    """Report an error in a callback instead of aborting (PyQt's default)."""
    traceback.print_exception(kind, value, tb, file=sys.stderr)


def _handle_unix_signals(app: QApplication):
    """Quit cleanly on Ctrl+C / SIGTERM without waking up on a timer.

    Python only runs signal handlers when it gets control back, so the
    signal writes to a socket that Qt's event loop watches.
    """
    rsock, wsock = socket.socketpair()
    rsock.setblocking(False)
    wsock.setblocking(False)
    signal.set_wakeup_fd(wsock.fileno())
    notifier = QSocketNotifier(rsock.fileno(), QSocketNotifier.Type.Read, app)

    def drain():
        try:
            while rsock.recv(64):
                pass
        except OSError:
            pass

    notifier.activated.connect(drain)
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    signal.signal(signal.SIGTERM, lambda *_: app.quit())
    return rsock, wsock, notifier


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
    sys.excepthook = _excepthook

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
    host = WindowHost(controller, bridge)

    def on_connection():
        sock = server.nextPendingConnection()
        if sock is not None:
            sock.readyRead.connect(lambda: (sock.readAll(), host.show()))
            sock.disconnected.connect(sock.deleteLater)

    server.newConnection.connect(on_connection)

    tray = Tray(controller, icon, host.show) if tray_ok else None
    minimizer = MinimizeToTray(APP_ID, host.hide) if tray_ok else None
    if not (args.minimized and tray_ok):
        if not host.load():
            return 1
        host.show()
    if not tray_ok:
        app.setQuitOnLastWindowClosed(True)

    signals = _handle_unix_signals(app)

    app.aboutToQuit.connect(controller.shutdown)
    if minimizer is not None:
        app.aboutToQuit.connect(minimizer.stop)
    controller.start()
    code = app.exec()
    host.dispose()
    server.close()
    del tray, minimizer, host, signals
    return code
