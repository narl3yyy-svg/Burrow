"""scripts/release_sign.py and tools/verify-release.sh: signed release checksums."""

import importlib.util
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_release_sign():
    spec = importlib.util.spec_from_file_location("release_sign", ROOT / "scripts" / "release_sign.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ReleaseSignTest(unittest.TestCase):
    def setUp(self):
        self.rs = _load_release_sign()
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.key, self.pub = self.rs.keygen(self.tmp / "keys")

    def tearDown(self):
        self._tmp.cleanup()

    def test_round_trip_and_tampering(self):
        sums = self.tmp / "SHA256SUMS"
        sums.write_text("00  Burrow-1.0.0.tar.gz\n")
        self.rs.sign(sums, self.key.read_text())
        self.assertIn("file:SHA256SUMS", self.rs.verify(sums, self.pub.read_text()))
        sums.write_text("11  Burrow-1.0.0.tar.gz\n")
        with self.assertRaises(Exception):
            self.rs.verify(sums, self.pub.read_text())

    def test_secret_key_is_private_and_not_overwritten(self):
        self.assertEqual(os.stat(self.key).st_mode & 0o777, 0o600)
        with self.assertRaises(FileExistsError):
            self.rs.keygen(self.tmp / "keys")

    def test_other_key_is_rejected(self):
        other_key, _ = self.rs.keygen(self.tmp / "other")
        sums = self.tmp / "SHA256SUMS"
        sums.write_text("00  Burrow-1.0.0.tar.gz\n")
        self.rs.sign(sums, other_key.read_text())
        with self.assertRaises(ValueError):
            self.rs.verify(sums, self.pub.read_text())

    def test_repository_key_is_the_one_the_checker_uses(self):
        release_key = (ROOT / "burrow-release.pub").read_text().splitlines()[1]
        self.rs._load_public((ROOT / "burrow-release.pub").read_text())
        self.assertIn(f'RELEASE_KEY="{release_key}"', (ROOT / "tools" / "verify-release.sh").read_text())


@unittest.skipUnless(shutil.which("bash") and shutil.which("sha256sum"), "needs bash and sha256sum")
class VerifyReleaseScriptTest(unittest.TestCase):
    """tools/verify-release.sh against a release signed with a throwaway key."""

    def setUp(self):
        self.rs = _load_release_sign()
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        key, pub = self.rs.keygen(self.tmp / "keys")
        self.pub_b64 = pub.read_text().splitlines()[1]
        script = (ROOT / "tools" / "verify-release.sh").read_text()
        real = (ROOT / "burrow-release.pub").read_text().splitlines()[1]
        self.script = self.tmp / "verify-release.sh"
        self.script.write_text(script.replace(real, self.pub_b64))
        self.dist = self.tmp / "dist"
        self.dist.mkdir()
        (self.dist / "Burrow-1.0.0.tar.gz").write_bytes(b"release bytes")
        sums = subprocess.run(["sha256sum", "Burrow-1.0.0.tar.gz"], cwd=self.dist,
                              capture_output=True, text=True, check=True).stdout
        (self.dist / "SHA256SUMS").write_text(sums)
        self.rs.sign(self.dist / "SHA256SUMS", key.read_text())

    def tearDown(self):
        self._tmp.cleanup()

    def _run(self, path_dirs=None):
        env = dict(os.environ)
        if path_dirs is not None:
            env["PATH"] = path_dirs
        return subprocess.run([shutil.which("bash"), str(self.script), str(self.dist)], capture_output=True, text=True, env=env)

    def _path_without_minisign(self):
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir(exist_ok=True)
        for tool in ("openssl", "sha256sum", "base64", "head", "tail", "sed", "od", "tr",
                     "stat", "wc", "mktemp", "rm", "cat", "grep"):
            found = shutil.which(tool)
            if found and not (bin_dir / tool).exists():
                (bin_dir / tool).symlink_to(found)
        return str(bin_dir)

    def _openssl3(self):
        if not shutil.which("openssl"):
            return False
        out = subprocess.run(["openssl", "version"], capture_output=True, text=True).stdout
        return out.startswith("OpenSSL ") and out.split()[1][0] in "3456789"

    def test_good_release_passes_with_openssl(self):
        if not self._openssl3():
            self.skipTest("needs OpenSSL 3")
        result = self._run(self._path_without_minisign())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Signature OK", result.stdout)
        self.assertIn("Checksum OK: Burrow-1.0.0.tar.gz", result.stdout)

    def test_good_release_passes_with_minisign(self):
        if not shutil.which("minisign"):
            self.skipTest("minisign isn't installed")
        result = self._run()
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_changed_file_is_rejected(self):
        if not (shutil.which("minisign") or self._openssl3()):
            self.skipTest("needs minisign or OpenSSL 3")
        (self.dist / "Burrow-1.0.0.tar.gz").write_bytes(b"tampered bytes")
        result = self._run()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("doesn't match the signed checksum", result.stderr)

    def test_changed_checksums_are_rejected(self):
        if not (shutil.which("minisign") or self._openssl3()):
            self.skipTest("needs minisign or OpenSSL 3")
        sums = self.dist / "SHA256SUMS"
        sums.write_text(sums.read_text().replace("Burrow", "Burrov"))
        result = self._run()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("NOT signed with Burrow's release key", result.stderr)


if __name__ == "__main__":
    unittest.main()
