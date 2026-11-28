import stat
import tempfile
import unittest
from pathlib import Path

from burrow.store import StoreError, TunnelStore


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = TunnelStore(Path(self.tmp.name) / "tunnels")

    def tearDown(self):
        self.tmp.cleanup()

    def test_save_load_permissions(self):
        self.store.save("home", "[Interface]")
        self.assertEqual(self.store.load("home"), "[Interface]\n")
        mode = stat.S_IMODE(self.store.path("home").stat().st_mode)
        self.assertEqual(mode, 0o600)
        self.assertEqual(stat.S_IMODE(self.store.root.stat().st_mode), 0o700)
        self.assertEqual(list(self.store.root.glob(".tmp-*")), [])

    def test_names_sorted_and_filtered(self):
        for n in ["Zeta", "alpha", "beta"]:
            self.store.save(n, "x")
        (self.store.root / "not valid name.conf").write_text("x")
        (self.store.root / "notes.txt").write_text("x")
        self.assertEqual(self.store.names(), ["alpha", "beta", "Zeta"])

    def test_rename_and_delete(self):
        self.store.save("a", "1")
        self.store.save("b", "2")
        with self.assertRaises(StoreError):
            self.store.rename("a", "b")
        self.store.rename("a", "c")
        self.assertEqual(self.store.names(), ["b", "c"])
        self.store.delete("c")
        self.store.delete("missing")  # no error
        self.assertEqual(self.store.names(), ["b"])

    def test_rejects_path_tricks(self):
        for bad in ["../evil", "a/b", "", "x" * 16]:
            with self.assertRaises(StoreError):
                self.store.save(bad, "x")
        with self.assertRaises(StoreError):
            self.store.load("missing")


if __name__ == "__main__":
    unittest.main()
