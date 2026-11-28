"""Tunnel storage: one ``<name>.conf`` per tunnel, readable only by the user."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

from .config import valid_name


def config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "burrow"


class StoreError(Exception):
    pass


class TunnelStore:
    def __init__(self, root: Path | None = None):
        self.root = Path(root) if root else config_dir() / "tunnels"

    def _ensure(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.root, 0o700)

    def path(self, name: str) -> Path:
        if not valid_name(name):
            raise StoreError(f"“{name}” is not a valid tunnel name.")
        return self.root / f"{name}.conf"

    def names(self) -> list[str]:
        if not self.root.is_dir():
            return []
        found = (p.stem for p in self.root.glob("*.conf") if p.is_file())
        return sorted((n for n in found if valid_name(n)), key=str.casefold)

    def exists(self, name: str) -> bool:
        return self.path(name).is_file()

    def load(self, name: str) -> str:
        try:
            return self.path(name).read_text(encoding="utf-8")
        except OSError as e:
            raise StoreError(f"Could not read tunnel “{name}”: {e.strerror}") from e

    def save(self, name: str, text: str) -> None:
        """Write atomically with mode 0600 so a crash never leaves half a key."""
        target = self.path(name)
        self._ensure()
        if not text.endswith("\n"):
            text += "\n"
        fd, tmp = tempfile.mkstemp(dir=self.root, prefix=".tmp-", suffix=".conf")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, target)
        except OSError as e:
            Path(tmp).unlink(missing_ok=True)
            raise StoreError(f"Could not save tunnel “{name}”: {e.strerror}") from e

    def rename(self, old: str, new: str) -> None:
        if old == new:
            return
        src, dst = self.path(old), self.path(new)
        # Case-only renames are allowed on case-insensitive file systems.
        if dst.exists() and old.casefold() != new.casefold():
            raise StoreError(f"A tunnel named “{new}” already exists.")
        os.replace(src, dst)

    def delete(self, name: str) -> None:
        self.path(name).unlink(missing_ok=True)
