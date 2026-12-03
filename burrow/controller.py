"""The bridge between the QML interface and the tunnel store / NetworkManager.

All NetworkManager calls run one at a time on a single worker thread, so the
interface never blocks and two operations can never race each other.
Results come back to the GUI thread through a queued Qt signal.
"""

from __future__ import annotations

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

from PyQt6.QtCore import (
    QAbstractListModel,
    QByteArray,
    QModelIndex,
    QObject,
    QProcess,
    Qt,
    QTimer,
    QUrl,
    pyqtProperty,
    pyqtSignal,
    pyqtSlot,
)

from PyQt6.QtGui import QGuiApplication

from . import config, keys, nm
from .store import StoreError, TunnelStore, config_dir

INACTIVE, ACTIVATING, ACTIVE, DEACTIVATING = "inactive", "activating", "active", "deactivating"
NO_REPLY_AFTER = 12.0  # seconds without a single received byte before we warn

STATS_SHOWN_MS = 1000     # transfer stats while the window is open
STATS_HIDDEN_MS = 10000   # only keeps "last data received" roughly current
POLL_MONITORED_MS = 60000  # safety-net status check while `nmcli monitor` runs
POLL_UNMONITORED_MS = 5000  # ...and while it isn't
MONITOR_RETRY_MS = (2000, 60000)  # restart `nmcli monitor` with backoff
MONITOR_STABLE_AFTER = 30.0  # seconds up before the backoff starts over


def _local_path(value) -> Path:
    """Accept a QUrl, a file:// URL string or a plain path."""
    if isinstance(value, QUrl):
        return Path(value.toLocalFile())
    text = str(value)
    return Path(QUrl(text).toLocalFile()) if text.startswith("file:") else Path(text)


class TunnelModel(QAbstractListModel):
    NameRole = Qt.ItemDataRole.UserRole + 1
    StatusRole = Qt.ItemDataRole.UserRole + 2

    def __init__(self, parent=None):
        super().__init__(parent)
        self._rows: list[list[str]] = []  # [name, status]

    def roleNames(self):
        return {self.NameRole: QByteArray(b"name"), self.StatusRole: QByteArray(b"status")}

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._rows):
            return None
        if role in (self.NameRole, Qt.ItemDataRole.DisplayRole):
            return self._rows[index.row()][0]
        if role == self.StatusRole:
            return self._rows[index.row()][1]
        return None

    def names(self) -> list[str]:
        return [r[0] for r in self._rows]

    def status(self, name: str) -> str:
        for r in self._rows:
            if r[0] == name:
                return r[1]
        return INACTIVE

    def set_names(self, names: list[str]) -> None:
        if names == self.names():
            return
        old = {r[0]: r[1] for r in self._rows}
        self.beginResetModel()
        self._rows = [[n, old.get(n, INACTIVE)] for n in names]
        self.endResetModel()

    def set_statuses(self, statuses: dict[str, str]) -> bool:
        changed = False
        for i, row in enumerate(self._rows):
            new = statuses.get(row[0], INACTIVE)
            if row[1] != new:
                row[1] = new
                changed = True
                idx = self.index(i)
                self.dataChanged.emit(idx, idx, [self.StatusRole])
        return changed


class Controller(QObject):
    tunnelsChanged = pyqtSignal()
    statusChanged = pyqtSignal()
    statsChanged = pyqtSignal()
    message = pyqtSignal(str, str, arguments=["text", "kind"])  # kind: info|error
    tunnelEvent = pyqtSignal(str, str, arguments=["name", "event"])  # connected|disconnected|failed
    _done = pyqtSignal(object)

    def __init__(self, store: TunnelStore | None = None, backend=nm, parent=None):
        super().__init__(parent)
        self._store = store or TunnelStore()
        self._nm = backend
        self._model = TunnelModel(self)
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="burrow-nm")
        self._active: dict[str, nm.ActiveTunnel] = {}
        self._pending: dict[str, str] = {}
        self._stats: dict[str, dict] = {}
        self._counters: dict[str, tuple[float, int, int]] = {}
        self._since: dict[str, float] = {}
        self._last_rx: dict[str, float] = {}
        self._refresh_queued = False
        self._closing = False
        self._view_active = False  # is the window showing? (no stats work otherwise)
        self._settings_path = config_dir() / "settings.json"
        self._settings = self._load_settings()
        self._done.connect(lambda fn: fn())

        self._stats_timer = QTimer(self, interval=STATS_HIDDEN_MS)
        self._stats_timer.timeout.connect(self._update_stats)
        self._poll_timer = QTimer(self, interval=POLL_UNMONITORED_MS)  # safety net besides `nmcli monitor`
        self._poll_timer.timeout.connect(self.refresh)
        self._debounce = QTimer(self, singleShot=True, interval=250)
        self._debounce.timeout.connect(self.refresh)
        self._monitor: QProcess | None = None
        self._monitor_retry = QTimer(self, singleShot=True)
        self._monitor_retry.timeout.connect(self._start_monitor)
        self._monitor_backoff = MONITOR_RETRY_MS[0]
        self._monitor_since = 0.0

        self.reload()

    # ------------------------------------------------------------ lifecycle
    def start(self) -> None:
        if not self._nm.available():
            self.message.emit(
                "NetworkManager is not available, so tunnels cannot be connected.", "error"
            )
            return
        self._submit(self._nm.remove_stale_profiles, lambda _: self._after_startup())
        self._poll_timer.start()
        self._start_monitor()

    def _start_monitor(self) -> None:
        """Follow NetworkManager's changes; restarted if it exits (e.g. NetworkManager restarts)."""
        if self._closing:
            return
        if self._monitor is not None:
            self._monitor.deleteLater()
        proc = QProcess(self)
        proc.setProgram(nm.NMCLI)
        proc.setArguments(["monitor"])
        proc.setStandardErrorFile(QProcess.nullDevice())
        proc.readyReadStandardOutput.connect(self._on_monitor)
        proc.started.connect(self._on_monitor_started)
        proc.finished.connect(self._on_monitor_lost)
        proc.errorOccurred.connect(self._on_monitor_error)
        self._monitor = proc
        proc.start()

    def _on_monitor_started(self) -> None:
        self._monitor_since = time.monotonic()
        self._poll_timer.setInterval(POLL_MONITORED_MS)
        self.refresh()  # catch anything missed while it wasn't running

    def _on_monitor_error(self, error) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            self._on_monitor_lost()

    def _on_monitor_lost(self, *_args) -> None:
        if self._closing or self._monitor_retry.isActive():
            return
        self._poll_timer.setInterval(POLL_UNMONITORED_MS)
        if self._monitor_since and time.monotonic() - self._monitor_since >= MONITOR_STABLE_AFTER:
            self._monitor_backoff = MONITOR_RETRY_MS[0]  # it had been fine: retry soon
        self._monitor_since = 0.0
        self._monitor_retry.start(self._monitor_backoff)
        self._monitor_backoff = min(self._monitor_backoff * 2, MONITOR_RETRY_MS[1])
        self.refresh()

    def _after_startup(self) -> None:
        self.refresh()
        last = self._settings.get("lastTunnel", "")
        if not (self._settings.get("reconnect") and last in self._model.names()):
            return

        def maybe_connect(active):
            if not active:  # never fight a tunnel that is already up
                self.activate(last)

        self._submit(self._nm.active_tunnels, maybe_connect)

    def shutdown(self) -> None:
        """Stop background work. Tunnels stay up, like the official apps."""
        self._closing = True
        self._stats_timer.stop()
        self._poll_timer.stop()
        self._monitor_retry.stop()
        if self._monitor is not None:
            monitor, self._monitor = self._monitor, None
            monitor.finished.disconnect(self._on_monitor_lost)
            monitor.kill()
            monitor.waitForFinished(500)
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _on_monitor(self) -> None:
        proc = self.sender()
        if isinstance(proc, QProcess):
            proc.readAllStandardOutput()  # only the fact that something changed matters
        if not self._closing:
            self._debounce.start()

    def setViewActive(self, active: bool) -> None:
        """The window was shown or hidden: live stats only while it can be seen."""
        active = bool(active)
        if active == self._view_active:
            return
        self._view_active = active
        self._stats_timer.setInterval(STATS_SHOWN_MS if active else STATS_HIDDEN_MS)
        if active:
            self._update_stats()
            self.statsChanged.emit()  # what was gathered while hidden

    # ------------------------------------------------------------ worker plumbing
    def _submit(self, job: Callable, done: Callable | None = None,
                fail: Callable[[Exception], None] | None = None) -> None:
        def run():
            try:
                result = job()
            except Exception as exc:  # reported on the GUI thread
                if not self._closing:
                    handler = fail or self._report
                    self._done.emit(lambda err=exc: handler(err))
                return
            if done and not self._closing:
                self._done.emit(lambda res=result: done(res))
        try:
            self._pool.submit(run)
        except RuntimeError:  # pool already shut down
            pass

    def _report(self, e: Exception) -> None:
        self.message.emit(str(e), "error")

    # ------------------------------------------------------------ state
    @pyqtSlot()
    def refresh(self) -> None:
        if self._refresh_queued or self._closing:
            return
        self._refresh_queued = True

        def done(active):
            self._refresh_queued = False
            self._apply_active(active)

        def fail(e):
            self._refresh_queued = False

        self._submit(self._nm.active_tunnels, done, fail)

    def _apply_active(self, active: dict) -> None:
        self._active = active
        now = time.monotonic()
        for name in list(self._since):
            if name not in active:
                self._forget(name)
        for name, t in active.items():
            if t.state == "activated":
                self._since.setdefault(name, now)
        self._push_statuses()
        if any(t.state == "activated" for t in active.values()):
            if not self._stats_timer.isActive():
                self._stats_timer.start()
            self._update_stats()
        elif self._stats_timer.isActive():
            self._stats_timer.stop()
            self._update_stats()

    def _forget(self, name: str) -> None:
        for d in (self._since, self._counters, self._last_rx):
            d.pop(name, None)

    def _push_statuses(self) -> None:
        statuses = {}
        for name, t in self._active.items():
            statuses[name] = {"activating": ACTIVATING, "activated": ACTIVE,
                              "deactivating": DEACTIVATING}.get(t.state, INACTIVE)
        statuses.update(self._pending)
        if self._model.set_statuses(statuses):
            self.statusChanged.emit()

    def _update_stats(self) -> None:
        now = time.monotonic()
        wall = time.time()
        stats = {}
        for name, t in self._active.items():
            if t.state != "activated" or not t.device:
                continue
            counters = self._nm.interface_stats(t.device)
            if counters is None:
                continue
            rx, tx = counters
            prev = self._counters.get(name)
            rx_rate = tx_rate = 0.0
            if prev:
                dt = max(now - prev[0], 1e-3)
                rx_rate = max(rx - prev[1], 0) / dt
                tx_rate = max(tx - prev[2], 0) / dt
                if rx > prev[1]:
                    self._last_rx[name] = wall
            elif rx > 0:
                self._last_rx[name] = wall
            self._counters[name] = (now, rx, tx)
            up_for = now - self._since.get(name, now)
            stats[name] = {
                "device": t.device,
                "rx": rx, "tx": tx,
                "rxRate": rx_rate, "txRate": tx_rate,
                "connectedFor": int(up_for),
                "lastReceived": self._last_rx.get(name, 0.0),
                "noReply": rx == 0 and up_for >= NO_REPLY_AFTER,
            }
        if stats != self._stats:
            self._stats = stats
            if self._view_active:  # nobody looks at them otherwise
                self.statsChanged.emit()

    # ------------------------------------------------------------ properties
    @pyqtProperty(QObject, constant=True)
    def tunnels(self):
        return self._model

    @pyqtProperty(int, notify=tunnelsChanged)
    def count(self):
        return self._model.rowCount()

    @pyqtProperty("QVariantMap", notify=statsChanged)
    def stats(self):
        return self._stats

    @pyqtProperty(bool, constant=True)
    def networkManagerAvailable(self):
        return self._nm.available()

    @pyqtProperty(bool, notify=tunnelsChanged)
    def reconnectOnStart(self):
        return bool(self._settings.get("reconnect", False))

    @reconnectOnStart.setter
    def reconnectOnStart(self, value):
        self._settings["reconnect"] = bool(value)
        self._save_settings()
        self.tunnelsChanged.emit()

    # ------------------------------------------------------------ queries
    @pyqtSlot(result="QStringList")
    def names(self):
        return self._model.names()

    @pyqtSlot(str)
    def copyText(self, text):
        QGuiApplication.clipboard().setText(text)

    @pyqtSlot(str, result=str)
    def status(self, name):
        return self._model.status(name)

    @pyqtSlot(result=str)
    def newTemplate(self):
        return config.template()

    @pyqtSlot(result=str)
    def suggestName(self):
        names = {n.casefold() for n in self._model.names()}
        i = 0
        while f"wg{i}" in names:
            i += 1
        return f"wg{i}"

    @pyqtSlot(str, result=str)
    def configText(self, name):
        try:
            return self._store.load(name)
        except StoreError as e:
            self.message.emit(str(e), "error")
            return ""

    @pyqtSlot(str, result="QVariantMap")
    def validate(self, text):
        cfg = config.parse(text)
        issue = lambda i: {"line": i.line, "text": str(i)}  # noqa: E731
        return {
            "ok": cfg.ok,
            "publicKey": cfg.public_key,
            "errors": [issue(i) for i in cfg.errors],
            "warnings": [issue(i) for i in cfg.warnings],
        }

    @pyqtSlot(str, str, result=str)
    def nameError(self, name, original=""):
        if not name:
            return "Enter a name."
        if not config.valid_name(name):
            return "Use up to 15 letters, numbers and _ = + . -"
        if name.casefold() != original.casefold() and name.casefold() in {
            n.casefold() for n in self._model.names()
        }:
            return f"A tunnel named “{name}” already exists."
        return ""

    @pyqtSlot(str, result="QVariantMap")
    def details(self, name):
        try:
            cfg = config.parse(self._store.load(name))
        except StoreError as e:
            return {"name": name, "ok": False, "errors": [str(e)]}
        return {
            "name": name,
            "ok": cfg.ok,
            "errors": [str(i) for i in cfg.errors],
            "warnings": [str(i) for i in cfg.warnings],
            "publicKey": cfg.public_key,
            "addresses": ", ".join(cfg.addresses),
            "dns": ", ".join(cfg.dns),
            "listenPort": "" if cfg.listen_port is None else str(cfg.listen_port),
            "mtu": "" if cfg.mtu is None else str(cfg.mtu),
            "fullTunnel": cfg.full_tunnel,
            "peers": [
                {
                    "publicKey": p.public_key,
                    "presharedKey": bool(p.preshared_key),
                    "endpoint": p.endpoint,
                    "allowedIps": ", ".join(p.allowed_ips),
                    "keepalive": p.persistent_keepalive,
                }
                for p in cfg.peers
            ],
        }

    # ------------------------------------------------------------ editing
    def reload(self) -> None:
        self._model.set_names(self._store.names())
        self.tunnelsChanged.emit()
        self._push_statuses()
        self.statusChanged.emit()

    @pyqtSlot(str, str, str, result=str)
    def saveTunnel(self, original, name, text):
        """Create or update a tunnel. Returns an error message, or "" on success."""
        name = name.strip()
        problem = self.nameError(name, original)
        if problem:
            return problem
        cfg = config.parse(text)
        if not cfg.ok:
            return str(cfg.errors[0])
        was_up = bool(original) and self._model.status(original) in (ACTIVE, ACTIVATING)
        if original and original != name and was_up:
            self.deactivate(original)
        try:
            if original and original != name:
                self._store.rename(original, name)
            self._store.save(name, text)
        except (StoreError, OSError) as e:
            return str(e)
        if original and self._settings.get("lastTunnel") == original:
            self._settings["lastTunnel"] = name
            self._save_settings()
        self.reload()
        if was_up:
            self.activate(name)  # apply the new settings
        return ""

    @pyqtSlot(str)
    def deleteTunnel(self, name):
        def gone(_=None):
            try:
                self._store.delete(name)
            except (StoreError, OSError) as e:
                self.message.emit(str(e), "error")
            self.reload()
            self.refresh()
            self.message.emit(f"Deleted “{name}”.", "info")
        if name in self._active or name in self._pending:
            self._submit(lambda: self._nm.deactivate(name), gone,
                         lambda e: (self._report(e), gone()))
        else:
            gone()

    @pyqtSlot("QVariantList", result=str)
    def importFiles(self, urls):
        added, problems = [], []
        for u in urls:
            path = _local_path(u)
            stem = re.sub(r"[^A-Za-z0-9_=+.-]+", "-", path.stem)[:15].strip("-.")
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as e:
                problems.append(f"{path.name}: {getattr(e, 'strerror', None) or 'not a text file'}")
                continue
            cfg = config.parse(text)
            if not cfg.ok:
                problems.append(f"{path.name}: {cfg.errors[0]}")
                continue
            name = self._unique_name(stem if stem and config.valid_name(stem) else "tunnel")
            try:
                self._store.save(name, text)
            except StoreError as e:
                problems.append(str(e))
                continue
            added.append(name)
        self.reload()
        if added:
            self.message.emit(
                f"Imported {', '.join(added)}." if len(added) < 4 else f"Imported {len(added)} tunnels.",
                "info")
        if problems:
            self.message.emit("Could not import " + "; ".join(problems), "error")
        return added[-1] if added else ""

    def _unique_name(self, base: str) -> str:
        taken = {n.casefold() for n in self._model.names()} | {
            n.casefold() for n in self._store.names()}
        if base.casefold() not in taken:
            return base
        for i in range(2, 1000):
            suffix = f"-{i}"
            cand = base[: 15 - len(suffix)] + suffix
            if cand.casefold() not in taken:
                return cand
        return base

    @pyqtSlot(str, str, result=str)
    def exportTunnel(self, name, url):
        path = _local_path(url)
        try:
            text = self._store.load(name)
            path.write_text(text, encoding="utf-8")
            path.chmod(0o600)
        except (StoreError, OSError) as e:
            return str(getattr(e, "strerror", None) or e)
        self.message.emit(f"Saved “{name}” to {path}.", "info")
        return ""

    # ------------------------------------------------------------ connecting
    @pyqtSlot(str)
    def toggle(self, name):
        if self._model.status(name) in (ACTIVE, ACTIVATING):
            self.deactivate(name)
        else:
            self.activate(name)

    @pyqtSlot(str)
    def activate(self, name):
        if name in self._pending:
            return
        try:
            cfg = config.parse_strict(self._store.load(name))
        except (StoreError, config.ConfigError) as e:
            self.message.emit(f"“{name}” cannot be activated: {e}", "error")
            return
        others = [n for n in set(self._active) | set(self._pending) if n != name]
        for other in others:  # one tunnel at a time, like the official apps
            self._pending[other] = DEACTIVATING
        self._pending[name] = ACTIVATING
        self._push_statuses()
        self._settings["lastTunnel"] = name
        self._save_settings()

        def job():
            for other in others:
                self._nm.deactivate(other)
            self._nm.activate(name, cfg)

        def done(_):
            self._clear_pending([name, *others])
            self.tunnelEvent.emit(name, "connected")

        def fail(e):
            self._clear_pending([name, *others])
            self.message.emit(f"Could not activate “{name}”: {e}", "error")
            self.tunnelEvent.emit(name, "failed")

        self._submit(job, done, fail)

    @pyqtSlot(str)
    def deactivate(self, name):
        if self._pending.get(name) == DEACTIVATING:
            return
        self._pending[name] = DEACTIVATING
        self._push_statuses()

        def done(_):
            self._clear_pending([name])
            self.tunnelEvent.emit(name, "disconnected")

        def fail(e):
            self._clear_pending([name])
            self.message.emit(f"Could not deactivate “{name}”: {e}", "error")

        self._submit(lambda: self._nm.deactivate(name), done, fail)

    @pyqtSlot()
    def deactivateAll(self):
        for name in list(self._active):
            self.deactivate(name)

    def _clear_pending(self, names) -> None:
        for n in names:
            self._pending.pop(n, None)
        self._push_statuses()
        self.refresh()

    # ------------------------------------------------------------ helpers for QML
    @pyqtSlot(result=str)
    def generatePrivateKey(self):
        return keys.generate_private_key()

    @pyqtSlot(float, result=str)
    def formatBytes(self, n):
        units = ["B", "KiB", "MiB", "GiB", "TiB"]
        i = 0
        while n >= 1024 and i < len(units) - 1:
            n /= 1024
            i += 1
        return f"{n:.0f} {units[i]}" if i == 0 else f"{n:.2f} {units[i]}"

    @pyqtSlot(int, result=str)
    def formatDuration(self, seconds):
        seconds = max(int(seconds), 0)
        d, rem = divmod(seconds, 86400)
        h, rem = divmod(rem, 3600)
        m, s = divmod(rem, 60)
        parts = [f"{d}d"] if d else []
        if d or h:
            parts.append(f"{h}h")
        if d or h or m:
            parts.append(f"{m}m")
        parts.append(f"{s}s")
        return " ".join(parts[:3])

    # ------------------------------------------------------------ settings
    def _load_settings(self) -> dict:
        try:
            data = json.loads(self._settings_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_settings(self) -> None:
        try:
            self._settings_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            tmp = self._settings_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._settings, indent=2), encoding="utf-8")
            tmp.replace(self._settings_path)
        except OSError:
            pass
