"""NetworkManager backend.

Burrow hands each tunnel to NetworkManager's built-in WireGuard support
(kernel WireGuard, no ``wg-quick`` and no root needed for a desktop user).
NetworkManager then does what ``wg-quick`` does: it creates the interface,
adds addresses and DNS, and when a peer allows ``0.0.0.0/0`` or ``::/0`` it
routes *all* traffic through the tunnel with policy routing, so the
endpoint itself is still reached over the normal connection.

A profile only exists while its tunnel is up: connecting imports a fresh
profile from the saved config, disconnecting deletes it. The saved
``.conf`` files are therefore always the single source of truth.
"""

from __future__ import annotations

import getpass
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .config import TunnelConfig

ID_PREFIX = "Burrow: "
NMCLI = "nmcli"
_ENV = {**os.environ, "LC_ALL": "C"}


class NMError(Exception):
    pass


@dataclass(frozen=True)
class ActiveTunnel:
    name: str
    uuid: str
    device: str
    state: str  # "activating" | "activated" | "deactivating"


def available() -> bool:
    return shutil.which(NMCLI) is not None


def split_terse(line: str) -> list[str]:
    """Split one line of ``nmcli -t`` output, honouring ``\\:`` escapes."""
    fields, cur, esc = [], [], False
    for ch in line:
        if esc:
            cur.append(ch)
            esc = False
        elif ch == "\\":
            esc = True
        elif ch == ":":
            fields.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    fields.append("".join(cur))
    return fields


def _run(*args: str, timeout: float = 45) -> str:
    try:
        proc = subprocess.run(
            [NMCLI, *args], capture_output=True, text=True, env=_ENV, timeout=timeout
        )
    except FileNotFoundError as e:
        raise NMError("NetworkManager (nmcli) is not installed.") from e
    except subprocess.TimeoutExpired as e:
        raise NMError("NetworkManager did not respond in time.") from e
    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout).strip().removeprefix("Error: ")
        raise NMError(msg or f"nmcli exited with status {proc.returncode}.")
    return proc.stdout


def _profiles() -> list[tuple[str, str]]:
    """(tunnel name, uuid) for every Burrow-owned profile, active or not."""
    out = _run("-t", "-f", "NAME,UUID,TYPE", "connection", "show")
    found = []
    for line in out.splitlines():
        f = split_terse(line)
        if len(f) >= 3 and f[2] == "wireguard" and f[0].startswith(ID_PREFIX):
            found.append((f[0][len(ID_PREFIX):], f[1]))
    return found


def active_tunnels() -> dict[str, ActiveTunnel]:
    out = _run("-t", "-f", "NAME,UUID,TYPE,DEVICE,STATE", "connection", "show", "--active")
    result = {}
    for line in out.splitlines():
        f = split_terse(line)
        if len(f) >= 5 and f[2] == "wireguard" and f[0].startswith(ID_PREFIX):
            name = f[0][len(ID_PREFIX):]
            result[name] = ActiveTunnel(name, f[1], f[3], f[4])
    return result


def remove_stale_profiles() -> None:
    """Delete inactive Burrow profiles left behind by a crash or the Plasma applet."""
    active = {t.uuid for t in active_tunnels().values()}
    for _name, uuid in _profiles():
        if uuid not in active:
            try:
                _run("connection", "delete", "uuid", uuid)
            except NMError:
                pass


def deactivate(name: str) -> None:
    for pname, uuid in _profiles():
        if pname == name:
            _run("connection", "delete", "uuid", uuid)


def activate(name: str, cfg: TunnelConfig) -> None:
    """Bring a tunnel up, replacing any older profile with the same name."""
    deactivate(name)
    runtime = os.environ.get("XDG_RUNTIME_DIR") or None
    with tempfile.TemporaryDirectory(prefix="burrow-", dir=runtime) as tmp:
        # NetworkManager names the interface after the file.
        path = Path(tmp) / f"{name}.conf"
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(cfg.to_networkmanager())
        out = _run("connection", "import", "type", "wireguard", "file", str(path))

    uuid = _uuid_from_import(out)
    try:
        settings = [
            "connection.id", ID_PREFIX + name,
            "connection.autoconnect", "no",
            "connection.permissions", f"user:{getpass.getuser()}",
        ]
        if cfg.full_tunnel:
            # Send every DNS lookup through the tunnel (no DNS leaks), like
            # wg-quick does when it rewrites resolv.conf. NetworkManager files
            # each server under ipv4 or ipv6, so set it where servers exist.
            families = {"ipv6" if ":" in d else "ipv4" for d in cfg.dns_servers}
            families &= {"ipv6" if ":" in a else "ipv4" for a in cfg.addresses}
            for family in sorted(families):
                settings += [f"{family}.dns-priority", "-50", f"+{family}.dns-search", "~."]
        _run("connection", "modify", "uuid", uuid, *settings)
        _run("--wait", "30", "connection", "up", "uuid", uuid, timeout=40)
    except NMError:
        try:
            _run("connection", "delete", "uuid", uuid)
        except NMError:
            pass
        raise


def _uuid_from_import(out: str) -> str:
    # "Connection 'name' (uuid) successfully added."
    start, end = out.rfind("("), out.rfind(")")
    if start == -1 or end <= start:
        raise NMError(f"Unexpected reply from NetworkManager: {out.strip()}")
    return out[start + 1:end]


def interface_stats(device: str) -> tuple[int, int] | None:
    """(received, sent) byte counters straight from the kernel."""
    base = Path("/sys/class/net") / device / "statistics"
    try:
        rx = int((base / "rx_bytes").read_text())
        tx = int((base / "tx_bytes").read_text())
    except (OSError, ValueError):
        return None
    return rx, tx
