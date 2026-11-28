#!/usr/bin/env bash
# Burrow installer - installs for the current user (no root needed for Burrow
# itself; apt asks for your password only if a dependency is missing).
#
#   ./install.sh                  install or update, and start Burrow at login
#   ./install.sh --no-autostart   install or update without starting at login
#   ./install.sh --uninstall      remove Burrow (keeps your tunnels)
#   ./install.sh --purge          remove Burrow and every saved tunnel
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE"
# shellcheck source=tools/common.sh
source tools/common.sh

APP_ID="io.github.narl3yyy_svg.Burrow"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
APP_DIR="$DATA_HOME/burrow"
BIN_DIR="$HOME/.local/bin"
DESKTOP_FILE="$DATA_HOME/applications/$APP_ID.desktop"
ICON_FILE="$DATA_HOME/icons/hicolor/scalable/apps/$APP_ID.svg"
AUTOSTART_FILE="$CONFIG_HOME/autostart/$APP_ID.desktop"
TUNNEL_DIR="$CONFIG_HOME/burrow"

refresh_menus() {
    command -v update-desktop-database >/dev/null 2>&1 \
        && update-desktop-database -q "$DATA_HOME/applications" 2>/dev/null || true
    command -v gtk-update-icon-cache >/dev/null 2>&1 \
        && gtk-update-icon-cache -q -t "$DATA_HOME/icons/hicolor" 2>/dev/null || true
    command -v kbuildsycoca6 >/dev/null 2>&1 && kbuildsycoca6 >/dev/null 2>&1 || true
}

stop_running() {
    pkill -u "$(id -u)" -f '^python3 (-P )?-m burrow( |$)' 2>/dev/null || true
}

disconnect_tunnels() {
    command -v nmcli >/dev/null 2>&1 || return 0
    local name uuid type
    while IFS=: read -r name uuid type; do
        if [ "$type" = "wireguard" ] && [[ "$name" == 'Burrow\:'* ]]; then
            nmcli connection delete uuid "$uuid" >/dev/null 2>&1 || true
        fi
    done < <(nmcli -t -f NAME,UUID,TYPE connection show 2>/dev/null)
}

uninstall() {
    local purge="${1:-}"
    say "uninstalling…"
    stop_running
    disconnect_tunnels
    rm -rf -- "$APP_DIR"
    rm -f -- "$BIN_DIR/burrow" "$DESKTOP_FILE" "$ICON_FILE" "$AUTOSTART_FILE"
    ok "Removed the program, menu entry, icon and login item"
    if [ "$purge" = "--purge" ]; then
        if [ -t 0 ]; then
            local ans
            read -r -p "  Also delete every saved tunnel and its private key? [y/N] " ans
            [[ "$ans" =~ ^[Yy]$ ]] || { echo "  Tunnels kept in $TUNNEL_DIR"; refresh_menus; exit 0; }
        fi
        rm -rf -- "$TUNNEL_DIR"
        ok "Deleted saved tunnels and settings"
    else
        echo "  Your tunnels were kept in $TUNNEL_DIR"
    fi
    refresh_menus
    exit 0
}

AUTOSTART=1
case "${1:-}" in
    --uninstall)    uninstall ;;
    --purge)        uninstall --purge ;;
    --no-autostart) AUTOSTART=0 ;;
    -h|--help)      sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    "") ;;
    *) fail "Unknown option: $1"; exit 2 ;;
esac

say "installing for $(id -un)"
ensure_deps
run_tests || { fail "Not installing."; exit 1; }

# ---------------------------------------------------------------- files
stop_running
rm -rf -- "$APP_DIR"
mkdir -p "$APP_DIR" "$BIN_DIR" "$(dirname "$DESKTOP_FILE")" "$(dirname "$ICON_FILE")"
cp -r burrow data "$APP_DIR/"
cp LICENSE README.md "$APP_DIR/"
find "$APP_DIR" -name '__pycache__' -type d -prune -exec rm -rf {} +
ok "Program installed to $APP_DIR"

cat > "$BIN_DIR/burrow" <<LAUNCH
#!/usr/bin/env bash
PYTHONPATH="$APP_DIR\${PYTHONPATH:+:\$PYTHONPATH}" exec python3 -P -m burrow "\$@"
LAUNCH
chmod 755 "$BIN_DIR/burrow"
ok "Command installed: $BIN_DIR/burrow"

install -m 644 data/burrow.svg "$ICON_FILE"
sed "s|^Exec=.*|Exec=$BIN_DIR/burrow|" "data/$APP_ID.desktop" > "$DESKTOP_FILE"
chmod 644 "$DESKTOP_FILE"
ok "Added Burrow to the application launcher"

if [ "$AUTOSTART" = 1 ]; then
    mkdir -p "$(dirname "$AUTOSTART_FILE")"
    sed -e "s|^Exec=.*|Exec=$BIN_DIR/burrow --minimized|" \
        -e '/^\[Desktop Entry\]/a X-KDE-autostart-phase=2\nX-GNOME-Autostart-enabled=true' \
        "data/$APP_ID.desktop" > "$AUTOSTART_FILE"
    ok "Burrow will start in the system tray when you log in"
else
    rm -f -- "$AUTOSTART_FILE"
    ok "Burrow will not start at login"
fi

refresh_menus

if [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
    nohup "$BIN_DIR/burrow" >/dev/null 2>&1 &
    ok "Burrow is running"
fi
echo
say "done. Open it from the launcher, or run: burrow"
