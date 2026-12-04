#!/usr/bin/env bash
# Runs inside reactivecircus/android-emulator-runner: installs the debug APK
# and its tests, runs them against the CI WireGuard peer, then checks that the
# signed release APK (if there is one) installs and starts.
#
#   APK_DIR        where the build job's APKs were downloaded
#   SOAK_MINUTES   how long the soak test runs
set -euo pipefail
PKG=io.github.narl3yyy_svg.burrow
RUNNER=$PKG.test/androidx.test.runner.AndroidJUnitRunner
LOGS="${LOGS:-$PWD/emulator-logs}"
mkdir -p "$LOGS"

adb wait-for-device
adb shell settings put global package_verifier_user_consent -1 >/dev/null 2>&1 || true
adb logcat -c
adb logcat -v time > "$LOGS/logcat.txt" 2>&1 &
LOGCAT=$!
trap 'kill $LOGCAT 2>/dev/null || true' EXIT

adb install -r -t "$(ls "$APK_DIR"/debug/*-debug.apk)"
adb install -r -t "$(ls "$APK_DIR"/androidTest/*-androidTest.apk)"
adb shell appops set $PKG ACTIVATE_VPN allow

run() { # class [extra am args...]
  local cls=$1; shift
  echo "::group::$cls"
  local out="$LOGS/${cls##*.}.txt"
  adb shell am instrument -w \
    -e class "$cls" \
    -e peerPublicKey "$PEER_PUBLIC_KEY" \
    -e clientPrivateKey "$CLIENT_PRIVATE_KEY" \
    -e requirePeer true \
    "$@" $RUNNER | tee "$out"
  echo "::endgroup::"
  if ! grep -q '^OK (' "$out"; then
    echo "::error::$cls failed (see $out)"
    return 1
  fi
}

status=0
run $PKG.UiSmokeTest || status=1
run $PKG.TunnelEndToEndTest || status=1
run $PKG.SoakTest -e soakMinutes "${SOAK_MINUTES:-15}" || status=1
grep -h 'BurrowTest' "$LOGS/logcat.txt" | grep -E 'soak|cycles' > "$LOGS/soak-summary.txt" || true
cat "$LOGS/soak-summary.txt" || true
grep -n 'FATAL EXCEPTION\|ANR in '"$PKG" "$LOGS/logcat.txt" && { echo "::error::crash or ANR in the log"; status=1; }

# The release APK: replaces the debug build (different signature), must start.
if ls "$APK_DIR"/release/Burrow-*.apk >/dev/null 2>&1; then
  echo "::group::release APK"
  adb uninstall $PKG.test || true
  adb uninstall $PKG || true
  adb install "$(ls "$APK_DIR"/release/Burrow-*.apk | grep -v sha256 | head -1)"
  adb shell am start -W -n $PKG/.MainActivity
  sleep 5
  adb shell pidof $PKG || { echo "::error::the release APK isn't running"; status=1; }
  adb shell dumpsys activity activities | grep -q "$PKG/.MainActivity" || { echo "::error::MainActivity isn't shown"; status=1; }
  adb exec-out screencap -p > "$LOGS/release-start.png" || true
  echo "::endgroup::"
fi
exit $status
