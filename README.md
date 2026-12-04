<div align="center">

<img src="data/burrow.svg" alt="Burrow" width="128" height="128">

# Burrow

**WireGuard tunnels for KDE Plasma: add a tunnel, click Activate, you're connected.**

[![License: GPL-3.0-or-later](https://img.shields.io/badge/license-GPL--3.0--or--later-blue)](LICENSE)
![Qt 6](https://img.shields.io/badge/Qt-6-41cd52?logo=qt&logoColor=white)
![KDE Plasma 6](https://img.shields.io/badge/KDE_Plasma-6-1d99f3?logo=kde&logoColor=white)
![WireGuard](https://img.shields.io/badge/WireGuard-kernel-88171a?logo=wireguard&logoColor=white)

[Features](#features) · [Install](#install) · [Android](#android) · [Usage](#usage) · [How it works](#how-it-works) · [Troubleshooting](#troubleshooting)

<img src="docs/screenshot.png" alt="Burrow showing an active tunnel" width="760">

</div>

---

Burrow is a native WireGuard client for Kubuntu and other KDE Plasma desktops. It works
like the official WireGuard apps for Windows and macOS: you keep a list of tunnels, each one
is a plain WireGuard configuration, and one click brings it up or down. When a tunnel's peer
allows `0.0.0.0/0` or `::/0`, **all of your traffic is routed through it** for as long as it
is connected, DNS included.

It is built with Qt 6 and Kirigami, so it follows your Plasma theme, accent colour, fonts
and dark mode. There are no password prompts and no background daemon of its own, and
`wireguard-tools` is not needed.

## Features

- **Paste and go.** *Add Empty Tunnel* opens a text block with a freshly generated private
  key, exactly like the official apps. Paste your provider's config or fill in the
  `[Peer]` yourself. Errors and warnings show live, with line numbers.
- **Import and export** `.conf` files, or simply drop them onto the window.
- **Full-tunnel routing.** Peers with `AllowedIPs = 0.0.0.0/0, ::/0` carry all of your
  traffic. The VPN server itself is still reached over your normal connection, and DNS
  lookups go through the tunnel too, so they can't leak.
- **One tunnel at a time.** Activating a tunnel switches off the one that was running.
- **Live status:** connection time, data received and sent with current rates, and when
  data last arrived. You get a warning if the peer never answers.
- **System tray.** Connect and disconnect from the tray menu, and see at a glance
  whether you're connected. Closing or minimizing the window keeps Burrow in the tray only,
  without a taskbar entry.
- **Starts with your session** (optional) and can reconnect your last tunnel at login.
- **Android too.** The same tunnels on your phone, with the signed `Burrow-<version>.apk`
  from each release. See [Android](#android).
- **Private by default.** Configs are stored with `0600` permissions in a `0700` folder
  and written atomically, so a crash never leaves half a key on disk.

<div align="center">
<img src="docs/editor.png" alt="Adding a tunnel as a text block" width="640">
</div>

## Install

Burrow needs **Kubuntu 25.04 or newer**, or any distribution with **Plasma 6**, Qt 6 and
NetworkManager. Clone the repository first:

```bash
git clone https://github.com/narl3yyy-svg/Burrow.git
cd Burrow
```

### Run it without installing

```bash
./run.sh
```

This checks that the required packages are present (and offers to install any that are
missing), runs the self-tests and starts Burrow. Nothing is copied anywhere.

| Option | What it does |
|---|---|
| `./run.sh --no-test` | start immediately, skipping the self-tests |
| `./run.sh --test` | only run the self-tests |
| `./run.sh --minimized` | start hidden in the system tray |

### Install it for your user

```bash
./install.sh
```

The installer copies Burrow to `~/.local/share/burrow`, adds it to the application
launcher, puts a `burrow` command in `~/.local/bin` and **starts Burrow in the system tray
every time you log in**. No root access is needed for Burrow itself.

| Option | What it does |
|---|---|
| `./install.sh --no-autostart` | install or update without starting at login |
| `./install.sh --uninstall` | remove Burrow and keep your tunnels |
| `./install.sh --purge` | remove Burrow and every saved tunnel (asks first) |

Run `./install.sh` again after a `git pull` to update.

### Checking a release download

Each [GitHub release](https://github.com/narl3yyy-svg/Burrow/releases) has a `SHA256SUMS`
file signed with Burrow's release key (`SHA256SUMS.minisig`). Put the files you downloaded
and both of those in one folder, then from a copy of this repository run:

```bash
tools/verify-release.sh ~/Downloads/burrow-release
```

It checks the signature with `minisign` if it's installed, otherwise with OpenSSL 3, then
checks each file against `SHA256SUMS`. With minisign alone:

```bash
minisign -Vm SHA256SUMS -P RWRhOMD0EYkFiUolG6Q/nBIYK7zm9h3aNEReWok4acV1fBTFu+LPDyyn
sha256sum -c --ignore-missing SHA256SUMS
```

The public key is also in [`burrow-release.pub`](burrow-release.pub). See
[docs/RELEASE_SIGNING.md](docs/RELEASE_SIGNING.md) for how releases are signed.

### Dependencies

All of them come from the Kubuntu archive, and the scripts install any that are missing:

```
python3-pyqt6 python3-cryptography network-manager
qml6-module-org-kde-kirigami qml6-module-org-kde-kirigamiaddons-formcard
qml6-module-org-kde-desktop qml6-module-qtquick-controls qml6-module-qtquick-layouts
qml6-module-qtquick-dialogs qml6-module-qtcore
```


## Android

Each [release](https://github.com/narl3yyy-svg/Burrow/releases) has a signed
`Burrow-<version>.apk` for **Android 8.0 or newer**. Open it on your phone to install it
(Android asks once to allow installs from your browser or file manager). Updates install
over the previous version.

- **+ → Add empty tunnel** opens the same text editor as the desktop, with a new private
  key, live errors and warnings. **+ → Import from file…** reads a `.conf` file.
- The switch next to a tunnel connects it; Android asks once for permission to set up a VPN.
  Turning on another tunnel turns off the one that was on.
- Tap a tunnel for its status (connected time, data received and sent, latest handshake),
  its public key (tap to copy), and to edit, export or delete it.
- **⋮ → Reconnect after restart** brings the tunnel that was on back after the phone
  restarts. For a tunnel that is always on, use Android's *Settings → Network → VPN →
  Burrow → Always-on VPN* (and *Block connections without VPN* if you want).
- Configs are stored in the app's private storage and are never backed up.
- Android-only `[Interface]` options: `IncludedApplications` or `ExcludedApplications`
  (comma-separated package names) send only those apps, or every app except those,
  through the tunnel.

The APK is signed with Burrow's Android release key; its certificate's SHA-256 is

```
B6:AC:DE:FF:A1:17:01:9B:1C:49:DC:7C:39:CD:8F:DE:46:30:CD:E5:24:ED:A1:AA:B1:F8:A9:92:5F:B8:45:9E
```

(`apksigner verify --print-certs Burrow-<version>.apk` shows it). The APK is also listed in
the signed `SHA256SUMS`. Building it yourself and how it is tested:
[docs/ANDROID.md](docs/ANDROID.md).

## Usage

1. Click **Add Tunnel → Add Empty Tunnel…** (<kbd>Ctrl</kbd>+<kbd>N</kbd>), or
   **Import from File…** (<kbd>Ctrl</kbd>+<kbd>O</kbd>).
2. Give the tunnel a name. As in WireGuard, the name is also the network interface name:
   up to 15 letters, digits and `_ = + . -`.
3. Paste or type the configuration and press **Save** (<kbd>Ctrl</kbd>+<kbd>S</kbd>):

   ```ini
   [Interface]
   PrivateKey = <generated for you>
   Address = 10.8.0.2/32
   DNS = 10.8.0.1

   [Peer]
   PublicKey = <your server's public key>
   AllowedIPs = 0.0.0.0/0, ::/0
   Endpoint = vpn.example.com:51820
   PersistentKeepalive = 25
   ```

   Give the **public key** shown above the text block to your server.
4. Click **Activate**. You can also double-click the tunnel, press <kbd>Enter</kbd>, or
   use the tray menu.

Editing an active tunnel applies the changes straight away by reconnecting it. Quitting
Burrow leaves the current tunnel connected, the same as the official apps. Deactivate it
first if you want it closed.

## How it works

Burrow hands the tunnel to the **WireGuard support built into NetworkManager** and the
Linux kernel, which Plasma already uses for every other network connection.

- **Activate** writes a clean copy of the config to a private temporary file, imports it
  as a NetworkManager profile named `Burrow: <name>`, sets it not to autoconnect and to
  belong to your user only, and brings it up.
- **Deactivate** deletes that profile. Burrow's own `.conf` files are always the single
  source of truth, so nothing goes stale.
- **Routing:** when a peer allows `0.0.0.0/0` or `::/0`, NetworkManager installs policy
  routes, just as `wg-quick` does. All traffic goes through the tunnel except the
  encrypted WireGuard packets to the endpoint.
- **DNS:** for full tunnels Burrow gives the tunnel's DNS servers priority and the `~.`
  routing domain, so `systemd-resolved` sends every lookup through the tunnel.
- **No root:** on a desktop session, NetworkManager lets your user manage connections
  through polkit, so you never get a password prompt.

The tunnel also shows up in Plasma's network applet. Disconnecting it there works too.

| What | Where |
|---|---|
| Tunnels | `~/.config/burrow/tunnels/<name>.conf` |
| Settings | `~/.config/burrow/settings.json` |
| Installed program | `~/.local/share/burrow` |
| Login item | `~/.config/autostart/io.github.narl3yyy_svg.Burrow.desktop` |

### Supported options

`[Interface]`: `PrivateKey`, `Address`, `DNS` (servers and search domains),
`ListenPort`, `MTU`, `FwMark`.
`[Peer]`: `PublicKey`, `PresharedKey`, `AllowedIPs`, `Endpoint`, `PersistentKeepalive`.

`wg-quick` hooks (`PreUp`, `PostUp`, `PreDown`, `PostDown`), `Table` and `SaveConfig` are
accepted so that existing files import cleanly. Burrow lists them as notes and does not
run them.

## Troubleshooting

**"No reply from the peer yet."** The tunnel is up locally but nothing has come back from
the server. Check the endpoint address and port, that the server has your public key,
and that UDP traffic to that port isn't blocked.

**I have internet but my IP didn't change.** The peer's `AllowedIPs` doesn't include
`0.0.0.0/0`. The tunnel details show *Routing: Only the peers' Allowed IPs…* in that case.

**Nothing happens when I activate.** Look at the error banner at the top of the window, or
run `journalctl -u NetworkManager -n 50` to see NetworkManager's side.

**The tray icon is missing.** Burrow needs a system tray (Plasma always has one). Without a
tray, closing the window quits Burrow instead of hiding it.

## Development

```bash
./run.sh --test                       # self-tests (no network changes)
python3 -m burrow                     # run from the source tree
```

```
burrow/
  app.py          start-up, system tray, single-instance guard
  controller.py   QML bridge; NetworkManager work runs on one worker thread
  config.py       WireGuard .conf parser and validator
  keys.py         Curve25519 key generation (RFC 7748)
  minimize.py     minimize to the tray (KWin script hook on Wayland)
  nm.py           NetworkManager backend (nmcli)
  store.py        tunnel files on disk
  qml/            Kirigami interface
  kwin/           KWin script loaded while Burrow runs
tests/            unit tests for every module
scripts/release_sign.py   signs a release's SHA256SUMS (minisign format)
tools/verify-release.sh   checks a downloaded release against Burrow's key
```

## License

[GPL-3.0-or-later](LICENSE). WireGuard is a registered trademark of Jason A. Donenfeld.
Burrow is an independent project and is not affiliated with or endorsed by the WireGuard
project.
