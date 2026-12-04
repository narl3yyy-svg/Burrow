<div align="center">

<img src="assets/burrow.svg" alt="Burrow" width="112" height="112">

# Burrow for Android

**WireGuard on your phone: add a tunnel, flip the switch, you're connected.**

[![Download APK](https://img.shields.io/github/v/release/narl3yyy-svg/Burrow?label=Download%20APK&logo=android&logoColor=white&color=3ddc84)](https://github.com/narl3yyy-svg/Burrow/releases/latest)
![Android 8.0+](https://img.shields.io/badge/Android-8.0%2B-3ddc84?logo=android&logoColor=white)
![Kotlin](https://img.shields.io/badge/Kotlin-Compose-7f52ff?logo=kotlin&logoColor=white)
![WireGuard](https://img.shields.io/badge/WireGuard-official%20library-88171a?logo=wireguard&logoColor=white)
[![License: GPL-3.0-or-later](https://img.shields.io/badge/license-GPL--3.0--or--later-blue)](LICENSE)

[Install](#install) · [Quick start](#quick-start) · [Features](#features) · [Privacy](#privacy) · [Build](#build-it-yourself) · [Testing](#how-its-tested)

</div>

---

Burrow is a small, native WireGuard client for Android, and the companion to
[Burrow for KDE Plasma](https://github.com/narl3yyy-svg/Burrow#readme). Your tunnels are plain WireGuard configs: paste
or import one, switch it on, and your traffic goes through it. It runs on the **official
WireGuard library** (wireguard-go inside Android's VPN service). There are no accounts,
trackers or ads, and no servers of its own.

## Install

1. Download **`Burrow-<version>.apk`** from the
   [latest release](https://github.com/narl3yyy-svg/Burrow/releases/latest).
2. Open it on your phone. The first time, Android asks you to allow installs from your
   browser or file manager.
3. Updates install over the previous version and keep your tunnels.

Requires **Android 8.0 (API 26) or newer**. One APK works on every phone, tablet and
Chromebook (arm64, armv7, x86, x86_64).

<details>
<summary><b>Check the download (optional)</b></summary>

Each APK is signed with Burrow's release key. Its certificate's SHA-256 is:

```
B6:AC:DE:FF:A1:17:01:9B:1C:49:DC:7C:39:CD:8F:DE:46:30:CD:E5:24:ED:A1:AA:B1:F8:A9:92:5F:B8:45:9E
```

```bash
apksigner verify --print-certs Burrow-<version>.apk
```

The APK is also listed in the release's signed `SHA256SUMS`. Check that file with
[`tools/verify-release.sh`](https://github.com/narl3yyy-svg/Burrow/blob/main/tools/verify-release.sh).

</details>

## Quick start

| | |
|:--|:--|
| **Add a tunnel** | Tap **+ → Add empty tunnel** for a new key pair, or **+ → Import from file…** for your provider's `.conf`. |
| **Connect** | Flip the switch. The first time, Android asks once whether Burrow may set up a VPN. |
| **See how it's doing** | Tap the tunnel to see connected time, data in and out with live rates, and the latest handshake. |
| **Share your key** | Tap the public key to copy it, then give it to your server's admin. |
| **Stay connected** | **⋮ → Reconnect after restart**, or Android's **Settings → Network → VPN → Burrow → Always-on VPN**. |

## Features

- **Live config checks.** Errors and warnings show as you type, with line numbers. The
  rules are the same as in the desktop editor.
- **One tunnel at a time.** Turning one on turns the other off, so routes never overlap.
- **Full tunnel or split.** `AllowedIPs = 0.0.0.0/0, ::/0` sends everything through the
  tunnel, DNS included. Narrower ranges send only those networks.
- **Per-app routing.** With `IncludedApplications` or `ExcludedApplications`, only some apps
  use the tunnel, or every app except some (comma-separated package names).
- **Always-on ready.** Works with Android's *Always-on VPN* and *Block connections without
  VPN*, and can reconnect by itself after a reboot or an update.
- **Light on the battery.** Statistics are only read while a tunnel's details are on
  screen. Nothing polls in the background, and the tunnel itself runs in Android's VPN
  service.
- **Material You.** Follows your wallpaper colours and dark mode, and has a themed icon.

<details>
<summary><b>Supported config options</b></summary>

| Section | Options |
|:--|:--|
| `[Interface]` | `PrivateKey`, `Address`, `DNS` (servers and search domains), `ListenPort`, `MTU`, `IncludedApplications`, `ExcludedApplications` |
| `[Peer]` | `PublicKey`, `PresharedKey`, `AllowedIPs`, `Endpoint`, `PersistentKeepalive` |
| Accepted, ignored | `PreUp`, `PostUp`, `PreDown`, `PostDown`, `SaveConfig`, `Table`, `FwMark` (a warning says so) |

Tunnel names are 1–15 letters, digits or `_ = + . -`, the same rule as the official apps.

</details>

## Privacy

- Configs and keys stay in the app's private storage. Other apps can't read them, and they
  are **never** included in Android backups or device transfers.
- Burrow asks for only three permissions: **network access** (for the tunnel), **network
  state**, and **run at startup** (only used if you turn on *Reconnect after restart*).
- Burrow has no analytics, no crash reporting and no network traffic of its own. The only
  traffic is your tunnel.

## Build it yourself

You need JDK 17 and the Android SDK (platform 34). Then:

```bash
./gradlew testDebugUnitTest lintDebug assembleDebug
```

The APK is written to `app/build/outputs/apk/debug/`. For a signed release build:

```bash
BURROW_KEYSTORE=/path/to/burrow-release.jks BURROW_KEYSTORE_PASSWORD=… ./gradlew assembleRelease
```

The version is `burrowVersion` in `gradle.properties`, always the same as the desktop app's.

<details>
<summary><b>Project layout</b></summary>

| Path | What it does |
|:--|:--|
| `app/src/main/…/ConfigCheck.kt` | Parses and checks `.conf` text, with the desktop app's rules and messages |
| `app/src/main/…/TunnelStore.kt` | Configs as files in private storage, written atomically |
| `app/src/main/…/TunnelManager.kt` | Brings tunnels up and down, in order, on one background thread |
| `app/src/main/…/BootReceiver.kt` | Reconnects after a restart or an update, if enabled |
| `app/src/main/…/ui/BurrowUi.kt` | Tunnel list, details with live stats, and the editor (Jetpack Compose) |
| `ci/` | The WireGuard test server and the emulator test script for CI |

</details>

## How it's tested

Every change on this branch is built and tested by
[`.github/workflows/android.yml`](.github/workflows/android.yml). Every release APK is
built and tested the same way before it's published.

- **Unit tests:** the config checker, with the same cases as the desktop app.
- **Real tunnels on an emulator:** the CI runner is a real WireGuard server, and its test
  server only answers requests that come through the tunnel. The tests cover:
  - split and full tunnels (DNS and the internet through the VPN)
  - switching between tunnels
  - editing and renaming a connected tunnel
  - a broken config
  - 60 on/off cycles that must not leak threads, file descriptors or memory
- **Soak test:** a tunnel stays up for a long time (90 minutes when a commit asks for `[long soak]`) and is probed
  every 5 seconds. Meanwhile the app goes to the background and comes back, the tunnel is
  switched off and on, and the phone goes into Doze. At least 99 % of probes must succeed,
  traffic must come back by itself after Doze, and memory, threads and file descriptors
  must stay flat.
- **UI smoke test:** add a tunnel, see a config error, delete it.

## License

GPL-3.0-or-later, like the rest of Burrow. WireGuard is a registered trademark of
Jason A. Donenfeld.
