# Burrow for Android

The Android app lives in [`android/`](../android). It is a native Kotlin app with a
Jetpack Compose interface, built on the official WireGuard library
(`com.wireguard.android:tunnel`), which runs wireguard-go inside Android's `VpnService`.
Its version always matches the desktop app's (`burrow/__init__.py`).

| File | What it does |
|:--|:--|
| `ConfigCheck.kt` | Parses and checks `.conf` text with the desktop app's rules and messages |
| `TunnelStore.kt` | Configs as files in the app's private storage, written atomically |
| `TunnelManager.kt` | Brings tunnels up and down on one background thread, one at a time |
| `BootReceiver.kt` | Reconnects the last tunnel after a restart (if enabled) |
| `ui/BurrowUi.kt` | The tunnel list, details with live statistics, and the editor |

Statistics are only read while a tunnel's details are on screen; nothing polls in the
background. The tunnel itself is kept alive by Android's VPN service, so it keeps running
when the app is closed or the phone sleeps.

## Building

You need JDK 17 and the Android SDK (platform 34). From `android/`:

```bash
./gradlew testDebugUnitTest lintDebug assembleDebug
```

The debug APK is `app/build/outputs/apk/debug/Burrow-<version>-debug.apk`.

A release build is signed with the key given in the environment:

```bash
BURROW_KEYSTORE=/path/to/burrow-release.jks BURROW_KEYSTORE_PASSWORD=… ./gradlew assembleRelease
```

## Tests

- **Unit tests** (`app/src/test`): the config checker, with the same cases as the desktop
  app's `tests/test_config.py`.
- **On an emulator** (`app/src/androidTest`), run by
  [`.github/workflows/android.yml`](../.github/workflows/android.yml) on every change.
  The CI runner is the WireGuard server ([`android/ci/peer-up.sh`](../android/ci/peer-up.sh)),
  with an HTTP server that only answers through the tunnel:
  - `TunnelEndToEndTest`: traffic and 1 MiB downloads through the tunnel, full-tunnel
    routing (the VPN becomes the default network, DNS and the internet go through it),
    switching tunnels, editing and renaming a connected tunnel, a broken config, and
    40 on/off cycles that must not leak threads, file descriptors or memory.
  - `SoakTest`: a tunnel left on (15 minutes on every push, 60 or more when run by hand
    from *Actions → Android → Run workflow*), probed every 5 seconds, with the app's
    screen shown and hidden, the tunnel switched off and on every 15 minutes, and Doze.
    At least 99 % of probes must succeed, traffic must come back by itself after Doze,
    and memory, threads and file descriptors are sampled every minute and must stay flat.
  - `UiSmokeTest`: adding a tunnel, a config error, and deleting it.

  The logs, including the per-minute soak samples, are kept as the run's
  `emulator-logs` artifact.

## Releases

`release.yml` calls `android.yml` for the tag, which builds the release APK signed with
the `BURROW_KEYSTORE_BASE64` / `BURROW_KEYSTORE_PASSWORD` secrets, tests it on the
emulator, and attaches `Burrow-<version>.apk` and its `.sha256` to the release. The APK
is also listed in the signed `SHA256SUMS`. Every APK must be signed with the same key,
or Android refuses to update the installed app.
