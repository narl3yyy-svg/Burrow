#!/usr/bin/env bash
# Burrow - run straight from this folder without installing anything.
#
#   ./run.sh              run the self-tests, then start Burrow
#   ./run.sh --no-test    start Burrow immediately
#   ./run.sh --test       only run the self-tests
#   ./run.sh --minimized  start hidden in the system tray
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE"
# shellcheck source=tools/common.sh
source tools/common.sh

MODE=run
ARGS=()
for a in "$@"; do
    case "$a" in
        --no-test) MODE=notest ;;
        --test)    MODE=testonly ;;
        -h|--help) sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) ARGS+=("$a") ;;
    esac
done

say "v$(python3 -c 'import burrow; print(burrow.__version__)' 2>/dev/null || echo '?')  ${dim}(portable run, nothing is installed)${reset}"
ensure_deps

case "$MODE" in
    testonly) run_tests; exit $? ;;
    run)      run_tests || exit 1 ;;
esac

say "starting…"
exec python3 -m burrow "${ARGS[@]+"${ARGS[@]}"}"
