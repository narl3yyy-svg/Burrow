# Burrow Release Notes

## v1.1.0 (2026-12-04)

Burrow for Android.

- **New: the Android app** (`Burrow-1.1.0.apk`, Android 8.0 or newer). The same tunnels
  as on the desktop: add an empty tunnel with a generated key or import a `.conf` file,
  switch it on, and see live transfer and handshake status. One tunnel at a time, full
  tunnel or split, and the same config checks with line numbers as the desktop editor.
  It runs on the official WireGuard library (wireguard-go in Android's VPN service), can
  reconnect after a restart, and works with Android's *Always-on VPN*.
- Every APK is tested on an Android emulator against a real WireGuard server: traffic
  through the tunnel, full-tunnel routing and DNS, switching tunnels, editing and renaming
  a connected tunnel, 40 on/off cycles, and a long soak test (with Doze) in which memory,
  threads and file descriptors must stay flat.
- Desktop: the window is only created when it is first shown, statistics are only
  polled while it is visible, and freed memory is returned to the system after the
  window is hidden, so Burrow in the tray uses much less memory.
- Desktop: the NetworkManager monitor restarts by itself if it ever stops.

## v1.0.0 (2026-12-01)

The first release: a WireGuard client for KDE Plasma.

- Kirigami interface: tunnel list, live status, transfer stats and a system tray icon.
- Add tunnels as a WireGuard text block with a generated key, or import `.conf` files.
- Tunnels run on NetworkManager's built-in WireGuard support: no root, no `wg-quick`.
- Full-tunnel routing and DNS through the tunnel when a peer allows `0.0.0.0/0` or `::/0`.
- Closing or minimizing the window keeps Burrow in the tray only, without a taskbar entry.
- `run.sh` for a portable run, `install.sh` for a user install with login autostart.
- Signed releases: `SHA256SUMS` is signed with Burrow's release key; check a download
  with `tools/verify-release.sh`.
