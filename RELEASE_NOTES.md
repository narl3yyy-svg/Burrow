# Burrow Release Notes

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
