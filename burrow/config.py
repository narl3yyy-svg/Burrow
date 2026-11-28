"""Parsing, validation and serialisation of WireGuard ``.conf`` files.

The text the user typed is always kept as the source of truth (comments and
formatting survive). :func:`parse` turns it into a :class:`TunnelConfig`
for display and validation, and :meth:`TunnelConfig.to_networkmanager`
produces the clean file that is handed to NetworkManager.
"""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass, field

from . import keys

# Same rule as the official WireGuard apps: the tunnel name is the interface name.
NAME_RE = re.compile(r"^[A-Za-z0-9_=+.-]{1,15}$")
_HOST_RE = re.compile(
    r"^(?=.{1,253}$)(?!-)[A-Za-z0-9-]{1,63}(?<!-)(\.(?!-)[A-Za-z0-9-]{1,63}(?<!-))*\.?$"
)

# wg-quick options NetworkManager cannot apply. They are accepted (so files
# exported from other tools import cleanly) but reported and left out.
_IGNORED_INTERFACE_KEYS = {
    "preup", "postup", "predown", "postdown", "saveconfig", "table",
}


class ConfigError(ValueError):
    """Raised by :func:`parse_strict` with every problem found."""

    def __init__(self, issues: list[Issue]):
        self.issues = issues
        super().__init__("; ".join(str(i) for i in issues))


@dataclass(frozen=True)
class Issue:
    line: int  # 1-based, 0 when not tied to a line
    message: str
    warning: bool = False

    def __str__(self) -> str:
        return f"Line {self.line}: {self.message}" if self.line else self.message


@dataclass
class Peer:
    public_key: str = ""
    preshared_key: str = ""
    allowed_ips: list[str] = field(default_factory=list)
    endpoint: str = ""
    persistent_keepalive: int = 0


@dataclass
class TunnelConfig:
    private_key: str = ""
    addresses: list[str] = field(default_factory=list)
    dns: list[str] = field(default_factory=list)
    listen_port: int | None = None
    mtu: int | None = None
    fwmark: str = ""
    peers: list[Peer] = field(default_factory=list)
    issues: list[Issue] = field(default_factory=list)

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if not i.warning]

    @property
    def warnings(self) -> list[Issue]:
        return [i for i in self.issues if i.warning]

    @property
    def ok(self) -> bool:
        return not self.errors

    @property
    def public_key(self) -> str:
        return keys.public_key(self.private_key) or ""

    @property
    def dns_servers(self) -> list[str]:
        return [d for d in self.dns if _is_ip(d)]

    @property
    def routes_all_ipv4(self) -> bool:
        return any(_is_default(a, 4) for p in self.peers for a in p.allowed_ips)

    @property
    def routes_all_ipv6(self) -> bool:
        return any(_is_default(a, 6) for p in self.peers for a in p.allowed_ips)

    @property
    def full_tunnel(self) -> bool:
        return self.routes_all_ipv4 or self.routes_all_ipv6

    def to_networkmanager(self) -> str:
        """Serialise only the options NetworkManager's importer understands."""
        out = ["[Interface]", f"PrivateKey = {self.private_key}"]
        if self.addresses:
            out.append(f"Address = {', '.join(self.addresses)}")
        if self.dns:
            out.append(f"DNS = {', '.join(self.dns)}")
        if self.listen_port is not None:
            out.append(f"ListenPort = {self.listen_port}")
        if self.mtu is not None:
            out.append(f"MTU = {self.mtu}")
        if self.fwmark:
            out.append(f"FwMark = {self.fwmark}")
        for p in self.peers:
            out += ["", "[Peer]", f"PublicKey = {p.public_key}"]
            if p.preshared_key:
                out.append(f"PresharedKey = {p.preshared_key}")
            if p.allowed_ips:
                out.append(f"AllowedIPs = {', '.join(p.allowed_ips)}")
            if p.endpoint:
                out.append(f"Endpoint = {p.endpoint}")
            if p.persistent_keepalive:
                out.append(f"PersistentKeepalive = {p.persistent_keepalive}")
        return "\n".join(out) + "\n"


# --------------------------------------------------------------------- helpers
def _is_ip(text: str) -> bool:
    try:
        ipaddress.ip_address(text)
    except ValueError:
        return False
    return True


def _is_default(cidr: str, version: int) -> bool:
    try:
        net = ipaddress.ip_network(cidr, strict=False)
    except ValueError:
        return False
    return net.version == version and net.prefixlen == 0


def _split_list(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


def valid_endpoint(value: str) -> bool:
    if value.startswith("["):
        host, sep, port = value[1:].partition("]:")
        if not sep or not _is_ip(host) or ":" not in host:
            return False
    else:
        host, sep, port = value.rpartition(":")
        if not sep or not host or ":" in host:
            return False
        if not (_is_ip(host) or _HOST_RE.match(host)):
            return False
    return port.isdigit() and 1 <= int(port) <= 65535


def valid_name(name: str) -> bool:
    return bool(NAME_RE.match(name)) and name not in {".", ".."}


# --------------------------------------------------------------------- parser
def parse(text: str) -> TunnelConfig:
    """Parse a config. Problems are collected in ``.issues``; never raises."""
    cfg = TunnelConfig()
    issues = cfg.issues
    section: str | None = None
    peer: Peer | None = None
    seen: set[str] = set()
    interface_line = 0
    peer_lines: list[int] = []

    def err(n: int, msg: str) -> None:
        issues.append(Issue(n, msg))

    def warn(n: int, msg: str) -> None:
        issues.append(Issue(n, msg, warning=True))

    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        if line.startswith("[") and line.endswith("]"):
            name = line[1:-1].strip().lower()
            if name == "interface":
                if interface_line:
                    err(n, "Only one [Interface] section is allowed.")
                interface_line = interface_line or n
                section, peer = "interface", None
            elif name == "peer":
                peer = Peer()
                cfg.peers.append(peer)
                peer_lines.append(n)
                section = "peer"
            else:
                err(n, f"Unknown section [{line[1:-1].strip()}].")
                section, peer = None, None
            seen = set()
            continue

        key, sep, value = line.partition("=")
        key, value = key.strip(), value.strip()
        lkey = key.lower()
        if not sep or not key:
            err(n, f"Expected “Key = Value”, found “{line}”.")
            continue
        if section is None:
            err(n, f"“{key}” must be inside an [Interface] or [Peer] section.")
            continue
        if lkey in seen and lkey not in {"address", "dns", "allowedips"}:
            err(n, f"“{key}” is set more than once in this section.")
            continue
        seen.add(lkey)

        if section == "interface":
            _interface_key(cfg, n, key, lkey, value, err, warn)
        else:
            assert peer is not None
            _peer_key(peer, n, key, lkey, value, err)

    if not interface_line:
        err(0, "An [Interface] section is required.")
    elif not cfg.private_key:
        err(interface_line, "[Interface] needs a PrivateKey.")

    seen_keys: dict[str, int] = {}
    for line_no, p in zip(peer_lines, cfg.peers):
        if not p.public_key:
            err(line_no, "Each [Peer] needs a PublicKey.")
        elif p.public_key in seen_keys:
            err(line_no, "Two peers have the same PublicKey.")
        else:
            seen_keys[p.public_key] = line_no
        if p.public_key and p.public_key == cfg.public_key:
            err(line_no, "A peer cannot use this tunnel's own public key.")

    if cfg.ok:
        if not cfg.addresses:
            warn(0, "No Address is set, so the tunnel will carry no traffic.")
        if not cfg.peers:
            warn(0, "No [Peer] sections yet.")
    return cfg


def _interface_key(cfg, n, key, lkey, value, err, warn) -> None:
    if lkey == "privatekey":
        if not keys.is_valid_key(value):
            err(n, "PrivateKey is not a valid WireGuard key.")
        else:
            cfg.private_key = value
    elif lkey == "address":
        for a in _split_list(value):
            try:
                ipaddress.ip_interface(a)
                cfg.addresses.append(a)
            except ValueError:
                err(n, f"“{a}” is not a valid address.")
    elif lkey == "dns":
        for d in _split_list(value):
            if _is_ip(d) or _HOST_RE.match(d):
                cfg.dns.append(d)
            else:
                err(n, f"“{d}” is not a valid DNS server or search domain.")
    elif lkey == "listenport":
        if value.isdigit() and int(value) <= 65535:
            cfg.listen_port = int(value)
        else:
            err(n, "ListenPort must be a number from 0 to 65535.")
    elif lkey == "mtu":
        if value.isdigit() and 576 <= int(value) <= 65535:
            cfg.mtu = int(value)
        else:
            err(n, "MTU must be a number from 576 to 65535.")
    elif lkey == "fwmark":
        if value.lower() == "off":
            pass
        elif re.fullmatch(r"0x[0-9a-fA-F]{1,8}", value) or (
            re.fullmatch(r"\d{1,10}", value) and int(value) < 2**32
        ):
            cfg.fwmark = value
        else:
            err(n, "FwMark must be a 32-bit number or “off”.")
    elif lkey in _IGNORED_INTERFACE_KEYS:
        warn(n, f"“{key}” is a wg-quick option that Burrow does not run; it will be ignored.")
    else:
        err(n, f"Unknown [Interface] option “{key}”.")


def _peer_key(peer: Peer, n, key, lkey, value, err) -> None:
    if lkey == "publickey":
        if not keys.is_valid_key(value):
            err(n, "PublicKey is not a valid WireGuard key.")
        else:
            peer.public_key = value
    elif lkey == "presharedkey":
        if not keys.is_valid_key(value):
            err(n, "PresharedKey is not a valid WireGuard key.")
        else:
            peer.preshared_key = value
    elif lkey == "allowedips":
        for a in _split_list(value):
            try:
                ipaddress.ip_network(a, strict=False)
                peer.allowed_ips.append(a)
            except ValueError:
                err(n, f"“{a}” is not a valid IP range.")
    elif lkey == "endpoint":
        if valid_endpoint(value):
            peer.endpoint = value
        else:
            err(n, "Endpoint must look like host:port or [IPv6]:port.")
    elif lkey == "persistentkeepalive":
        if value.lower() == "off":
            peer.persistent_keepalive = 0
        elif value.isdigit() and int(value) <= 65535:
            peer.persistent_keepalive = int(value)
        else:
            err(n, "PersistentKeepalive must be a number of seconds or “off”.")
    else:
        err(n, f"Unknown [Peer] option “{key}”.")


def parse_strict(text: str) -> TunnelConfig:
    cfg = parse(text)
    if not cfg.ok:
        raise ConfigError(cfg.errors)
    return cfg


def template(private_key: str | None = None) -> str:
    """Starting text for “Add empty tunnel”, like the official apps."""
    return f"[Interface]\nPrivateKey = {private_key or keys.generate_private_key()}\n"
