"""Minimize to the tray: hide the window when it is minimized, so it leaves the taskbar.

On X11 Qt reports the minimized state itself (handled in Main.qml). On Wayland the
compositor does not tell clients, so on Plasma a small KWin script watches the window
and calls ``hideToTray`` on Burrow's session D-Bus object.
"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QObject, pyqtClassInfo, pyqtSlot
from PyQt6.QtDBus import QDBusConnection, QDBusInterface

SCRIPT = Path(__file__).resolve().parent / "kwin" / "minimize_to_tray.js"
SCRIPT_NAME = "burrow-minimize-to-tray"


@pyqtClassInfo("D-Bus Interface", "io.github.narl3yyy_svg.Burrow")
class _Service(QObject):
    def __init__(self, hide, parent=None):
        super().__init__(parent)
        self._hide = hide

    @pyqtSlot()
    def hideToTray(self):
        self._hide()


class MinimizeToTray(QObject):
    """Registers the D-Bus hook and loads the KWin script; ``stop()`` unloads it."""

    def __init__(self, app_id: str, hide, parent=None):
        super().__init__(parent)
        self._bus = QDBusConnection.sessionBus()
        self._service = _Service(hide, self)
        self._loaded = False
        if not self._bus.isConnected():
            return
        if not self._bus.registerService(app_id):
            return
        self._bus.registerObject("/Burrow", self._service, QDBusConnection.RegisterOption.ExportAllSlots)
        self._loaded = self._load_kwin_script()

    def _scripting(self) -> QDBusInterface:
        return QDBusInterface("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting", self._bus)

    def _load_kwin_script(self) -> bool:
        kwin = self._scripting()
        if not kwin.isValid():
            return False  # not running under KWin
        kwin.call("unloadScript", SCRIPT_NAME)  # left over from a crashed run
        reply = kwin.call("loadScript", str(SCRIPT), SCRIPT_NAME)
        args = reply.arguments()
        if not args or not isinstance(args[0], int) or args[0] < 0:
            return False
        script = QDBusInterface("org.kde.KWin", f"/Scripting/Script{args[0]}", "org.kde.kwin.Script", self._bus)
        if not script.isValid():
            script = QDBusInterface("org.kde.KWin", f"/{args[0]}", "org.kde.kwin.Script", self._bus)
        script.call("run")
        return True

    def stop(self):
        if self._loaded:
            self._scripting().call("unloadScript", SCRIPT_NAME)
            self._loaded = False
