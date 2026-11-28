# Shared helpers for run.sh and install.sh. Sourced, not executed.
# shellcheck shell=bash

bold=$'\e[1m'; dim=$'\e[2m'; green=$'\e[32m'; red=$'\e[31m'; yellow=$'\e[33m'; reset=$'\e[0m'
if [ ! -t 1 ]; then bold=""; dim=""; green=""; red=""; yellow=""; reset=""; fi
say()  { printf '%s\n' "${bold}Burrow${reset}  $*"; }
ok()   { printf '  %s✓%s %s\n' "$green" "$reset" "$*"; }
warn() { printf '  %s!%s %s\n' "$yellow" "$reset" "$*"; }
fail() { printf '  %s✗%s %s\n' "$red" "$reset" "$*"; }

# Everything Burrow needs ships in the Kubuntu archive (Plasma 6 / Kubuntu 25.04 and newer).
DEPS=(
    python3
    python3-pyqt6
    python3-cryptography
    network-manager
    qml6-module-org-kde-kirigami
    qml6-module-org-kde-kirigamiaddons-formcard
    qml6-module-org-kde-desktop
    qml6-module-qtquick-controls
    qml6-module-qtquick-layouts
    qml6-module-qtquick-dialogs
    qml6-module-qtcore
)

missing_deps() {
    local pkg out=()
    if command -v dpkg-query >/dev/null 2>&1; then
        for pkg in "${DEPS[@]}"; do
            dpkg-query -W -f='${Status}' "$pkg" 2>/dev/null | grep -q "install ok installed" \
                || out+=("$pkg")
        done
    else
        command -v python3 >/dev/null 2>&1 || out+=(python3)
        python3 -c 'import PyQt6.QtQml' 2>/dev/null || out+=(PyQt6)
        command -v nmcli >/dev/null 2>&1 || out+=(NetworkManager)
    fi
    printf '%s\n' "${out[@]}"
}

ensure_deps() {
    local missing
    mapfile -t missing < <(missing_deps)
    if [ ${#missing[@]} -eq 0 ] || [ -z "${missing[0]}" ]; then
        ok "Dependencies found"
        return 0
    fi
    fail "Missing packages: ${missing[*]}"
    echo
    echo "  Install them with:"
    echo "      sudo apt install ${missing[*]}"
    echo
    if command -v apt-get >/dev/null 2>&1 && [ -t 0 ]; then
        local ans
        read -r -p "  Install them now? [y/N] " ans
        if [[ "$ans" =~ ^[Yy]$ ]]; then
            sudo apt-get update && sudo apt-get install -y "${missing[@]}"
            ok "Dependencies installed"
            return 0
        fi
    fi
    exit 1
}

run_tests() {
    local out
    if out=$(QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests 2>&1); then
        ok "Self-tests passed ($(printf '%s\n' "$out" | grep -E '^Ran ' | sed 's/^Ran //'))"
        return 0
    fi
    printf '%s\n' "$out" | tail -n 25
    fail "Self-tests failed."
    return 1
}
