import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QCoreApplication, QUrl  # noqa: E402

from burrow import config, keys, nm  # noqa: E402
from burrow.controller import Controller  # noqa: E402
from burrow.store import TunnelStore  # noqa: E402

APP = QCoreApplication.instance() or QCoreApplication([])
PEER = keys.public_key(keys.generate_private_key())


def conf(allowed="0.0.0.0/0"):
    return (f"[Interface]\nPrivateKey = {keys.generate_private_key()}\nAddress = 10.0.0.2/32\n"
            f"[Peer]\nPublicKey = {PEER}\nAllowedIPs = {allowed}\nEndpoint = 1.2.3.4:51820\n")


class FakeBackend:
    """Stands in for burrow.nm; records calls and keeps a set of active tunnels."""

    NMError = nm.NMError

    def __init__(self):
        self.active = {}
        self.calls = []
        self.fail_activate = False
        self.lock = threading.Lock()

    def available(self):
        return True

    def remove_stale_profiles(self):
        self.calls.append(("cleanup",))

    def active_tunnels(self):
        with self.lock:
            return dict(self.active)

    def activate(self, name, cfg):
        self.calls.append(("activate", name))
        if self.fail_activate:
            raise nm.NMError("Connection activation failed")
        with self.lock:
            self.active[name] = nm.ActiveTunnel(name, "uuid-" + name, name, "activated")

    def deactivate(self, name):
        self.calls.append(("deactivate", name))
        with self.lock:
            self.active.pop(name, None)

    def interface_stats(self, device):
        return (1000, 500)


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        os.environ["XDG_CONFIG_HOME"] = self.tmp.name
        self.store = TunnelStore(Path(self.tmp.name) / "burrow" / "tunnels")
        self.backend = FakeBackend()
        self.c = Controller(self.store, self.backend)
        self.messages = []
        self.c.message.connect(lambda text, kind: self.messages.append((kind, text)))
        self.c._monitor = None
        mock.patch.object(Controller, "start", lambda self: None).start()

    def tearDown(self):
        mock.patch.stopall()
        self.c.shutdown()
        self.tmp.cleanup()

    def wait(self, predicate, timeout=3.0):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            APP.processEvents()
            if predicate():
                return True
            time.sleep(0.01)
        self.fail("condition not reached")

    def test_create_validate_and_rename(self):
        self.assertEqual(self.c.saveTunnel("", "home", conf()), "")
        self.assertEqual(self.c.names(), ["home"])
        self.assertIn("already exists", self.c.saveTunnel("", "home", conf()))
        self.assertIn("15 letters", self.c.saveTunnel("", "bad name", conf()))
        self.assertIn("PrivateKey", self.c.saveTunnel("", "x", "[Interface]\n"))
        self.assertEqual(self.c.saveTunnel("home", "office", conf()), "")
        self.assertEqual(self.c.names(), ["office"])
        self.assertEqual(self.c.saveTunnel("office", "office", conf("10.0.0.0/8")), "")
        self.assertFalse(self.c.details("office")["fullTunnel"])

    def test_activate_switches_tunnels_and_reports_stats(self):
        self.c.saveTunnel("", "a", conf())
        self.c.saveTunnel("", "b", conf())
        self.c.activate("a")
        self.assertEqual(self.c.status("a"), "activating")
        self.wait(lambda: self.c.status("a") == "active")
        self.wait(lambda: "a" in self.c.stats)
        self.assertEqual(self.c.stats["a"]["rx"], 1000)
        self.c.activate("b")  # only one tunnel at a time
        self.wait(lambda: self.c.status("b") == "active" and self.c.status("a") == "inactive")
        self.assertIn(("deactivate", "a"), self.backend.calls)
        self.c.toggle("b")
        self.wait(lambda: self.c.status("b") == "inactive")
        self.wait(lambda: self.c.stats == {})

    def test_stats_are_only_signalled_while_the_window_is_shown(self):
        emitted = []
        self.c.statsChanged.connect(lambda: emitted.append(1))
        self.c.saveTunnel("", "a", conf())
        self.c.activate("a")
        self.wait(lambda: "a" in self.c.stats)  # still gathered while hidden...
        self.assertEqual(emitted, [])  # ...but nothing in the interface is woken up
        self.assertEqual(self.c._stats_timer.interval(), 10000)
        self.c.setViewActive(True)
        self.assertTrue(emitted)
        self.assertEqual(self.c._stats_timer.interval(), 1000)
        self.c.setViewActive(False)
        self.assertEqual(self.c._stats_timer.interval(), 10000)

    def test_monitor_is_restarted_when_it_exits(self):
        bindir = Path(self.tmp.name) / "bin"
        bindir.mkdir()
        exits = bindir / "exits"
        exits.write_text("#!/bin/sh\nexit 0\n")
        stays = bindir / "stays"
        stays.write_text("#!/bin/sh\nexec sleep 30\n")
        for f in (exits, stays):
            f.chmod(0o755)
        starts = []
        real = Controller._on_monitor_started
        mock.patch.object(Controller, "_on_monitor_started",
                          lambda self: (starts.append(1), real(self))).start()
        mock.patch.object(nm, "NMCLI", str(exits)).start()
        self.c._monitor_backoff = 20
        self.c._start_monitor()
        self.wait(lambda: len(starts) >= 3)  # gave up and came back, more than once
        self.wait(lambda: self.c._poll_timer.interval() == 5000)  # polls often while it's down
        mock.patch.object(nm, "NMCLI", str(stays)).start()
        self.assertGreater(self.c._monitor_backoff, 20)  # backs off while it keeps failing
        self.wait(lambda: self.c._poll_timer.interval() == 60000, timeout=10)  # monitored again
        self.c.shutdown()
        self.assertFalse(self.c._monitor_retry.isActive())

    def test_failed_activation_is_reported(self):
        self.c.saveTunnel("", "a", conf())
        self.backend.fail_activate = True
        self.c.activate("a")
        self.wait(lambda: any(k == "error" for k, _ in self.messages))
        self.wait(lambda: self.c.status("a") == "inactive")
        self.assertIn("activation failed", self.messages[-1][1])

    def test_invalid_config_is_not_activated(self):
        self.store.save("broken", "[Interface]\n")
        self.c.reload()
        self.c.activate("broken")
        self.assertEqual(self.backend.calls, [])
        self.assertEqual(self.messages[-1][0], "error")

    def test_delete_active_tunnel_disconnects_first(self):
        self.c.saveTunnel("", "a", conf())
        self.c.activate("a")
        self.wait(lambda: self.c.status("a") == "active")
        self.c.deleteTunnel("a")
        self.wait(lambda: self.c.names() == [])
        self.assertIn(("deactivate", "a"), self.backend.calls)

    def test_import_files_and_unique_names(self):
        src = Path(self.tmp.name) / "src"
        src.mkdir()
        (src / "mullvad-se1.conf").write_text(conf())
        (src / "bad.conf").write_text("not a config")
        (src / "a very long file name.conf").write_text(conf())
        (src / "!!!.conf").write_text(conf())
        urls = [QUrl.fromLocalFile(str(p)) for p in sorted(src.iterdir())]
        self.c.importFiles(urls)
        self.c.importFiles([str(src / "mullvad-se1.conf")])
        self.assertEqual(sorted(self.c.names()), ["a-very-long-fil", "mullvad-se1", "mullvad-se1-2", "tunnel"])
        self.assertTrue(any("bad.conf" in t for k, t in self.messages if k == "error"))

    def test_export(self):
        text = conf()
        self.c.saveTunnel("", "a", text)
        out = Path(self.tmp.name) / "out.conf"
        self.assertEqual(self.c.exportTunnel("a", QUrl.fromLocalFile(str(out)).toString()), "")
        self.assertEqual(out.read_text(), text)
        self.assertEqual(out.stat().st_mode & 0o777, 0o600)

    def test_validate_and_helpers(self):
        res = self.c.validate(config.template())
        self.assertTrue(res["ok"])
        self.assertTrue(res["publicKey"])
        self.assertEqual(self.c.formatBytes(512), "512 B")
        self.assertEqual(self.c.formatBytes(1536), "1.50 KiB")
        self.assertEqual(self.c.formatDuration(3725), "1h 2m 5s")
        self.assertEqual(self.c.formatDuration(90061), "1d 1h 1m")
        self.assertEqual(self.c.suggestName(), "wg0")


if __name__ == "__main__":
    unittest.main()
