# Android APK build guide (Kali Linux + Flutter)

The Flutter project lives in `mobile/`. The Dart code is complete; the Android platform shell
(`android/`) is generated locally by `flutter create` because it depends on your Flutter SDK version.

## 1. Install Flutter on Kali (one time)

Follow the official Linux steps (no paid account, no card):

```bash
sudo apt update && sudo apt install -y git curl unzip xz-utils zip libglu1-mesa openjdk-17-jdk
mkdir -p ~/development && cd ~/development
git clone https://github.com/flutter/flutter.git -b stable
echo 'export PATH="$PATH:$HOME/development/flutter/bin"' >> ~/.bashrc
source ~/.bashrc
flutter doctor
```

Accept Android licenses once:

```bash
flutter doctor --android-licenses
```

If Android Studio / the SDK isn't installed, `flutter doctor` will tell you. The SDK command-line
tools are free and suffice (Android Studio is optional).

## 2. Bootstrap the platform shell + build

```bash
cd crypto-opportunity-hunter/mobile
bash scripts/bootstrap_android.sh
flutter pub get
flutter build apk --release
```

What `bootstrap_android.sh` does:

1. runs `flutter create --platforms=android --org com.sub1200 --project-name crypto_opportunity_hunter .`
   (only if `android/` does not exist — it keeps existing `lib/` untouched);
2. enables core library desugaring + multidex in the generated Gradle file
   (required by `flutter_local_notifications`);
3. adds `POST_NOTIFICATIONS` and `INTERNET` permissions to `AndroidManifest.xml`.

Output:

```
mobile/build/app/outputs/flutter-apk/app-release.apk
```

Copy it to your phone (USB: `adb install -r build/app/outputs/flutter-apk/app-release.apk`, or send
the APK file to the phone and open it). On Android 8+ allow "install unknown apps" for your file
manager. On first launch, allow notifications when asked.

### Debug build / fast iteration

```bash
flutter run                 # with a USB-connected phone (USB debugging on)
flutter build apk --debug   # faster build, bigger APK
```

## 3. Configure the app after install

Open **Settings** tab:

| Setting | Value |
|---|---|
| Language | English / العربية (full RTL layout switch) |
| Data source | **GitHub artifacts** (default, free, no server) or **Analysis engine API** |
| Artifacts base URL | default `https://raw.githubusercontent.com/SUB1200/crypto-opportunity-hunter/main/docs/data` |
| Server URL (API mode) | `http://192.168.1.20:8000` (Kali LAN IP) — emulator: `http://10.0.2.2:8000` |
| Auto-refresh interval | default 60 seconds (minimum 15) |

In **Alert settings** you can turn notifications on/off, set the minimum score (60–95) and see the
in-app notification history.

## 4. What works in each data mode

| Feature | GitHub artifacts mode | API mode (Kali) |
|---|---|---|
| Opportunities, signals, history, performance | ✅ | ✅ |
| Multi-timeframe detail (analyses up to 20 symbols) | ✅ | ✅ live for any symbol |
| Interactive chart (candles) | 1h for top 10 symbols | any symbol, 15m / 1h / 4h |
| News | ✅ | ✅ |
| Backtest statistics + equity curve | ✅ | ✅ |
| Live re-analysis on demand | — | ✅ |

If a symbol has no stored analysis you will see an honest empty state ("No detailed analysis stored
for this symbol") — no placeholder charts or fake signals are ever shown.

## 5. Project structure (mobile/)

```
mobile/
├── pubspec.yaml
├── analysis_options.yaml
├── scripts/bootstrap_android.sh
└── lib/
    ├── main.dart, app.dart
    ├── core/        config.dart · theme.dart · i18n.dart · format.dart
    ├── models/      models.dart
    ├── services/    prefs.dart · repository.dart · notifier.dart
    ├── state/       app_state.dart
    ├── widgets/     common.dart · signal_card.dart · opportunity_tile.dart · candle_chart.dart · line_chart.dart
    └── screens/     root_shell · dashboard · opportunities · coin_detail · signal_detail · scanner ·
                     exchange_settings · alert_settings · watchlist · history · performance ·
                     risk_management · settings · notifications
```

## 6. Troubleshooting

| Problem | Fix |
|---|---|
| `flutter: command not found` | add Flutter to PATH: `export PATH="$PATH:$HOME/development/flutter/bin"` |
| `Android license status unknown` | `flutter doctor --android-licenses` and accept |
| Gradle error mentioning `desugar_jdk_libs` | re-run `bash scripts/bootstrap_android.sh` (it patches the Gradle file) |
| `flutter pub get` version conflict on `flutter_local_notifications` | run `flutter pub upgrade` (or change the version in `pubspec.yaml` to the newest) |
| `Execution failed for task ':app:processDebugMainManifest'` | ensure `flutter clean` then rebuild after re-running the bootstrap script |
| Build runs out of memory | `flutter build apk --release --split-per-abi` or allocate more RAM to Gradle |
| App shows "Error" / empty | check the artifacts URL opens in the phone browser; or switch to API mode and verify the server is reachable |
| No system notifications | Android 13+: allow notifications for the app; check Alert settings toggle |

## 7. CI build

`.github/workflows/ci.yml` has a `flutter-analyze` job that runs the same bootstrap, `flutter analyze`
and `flutter build apk --debug` on every push, so build breakage is caught without a local setup.

## 8. Verified build (2026-12-31)

Toolchain used for the first successful release build:

| Component | Version |
|---|---|
| Flutter | 3.50.4 (stable) |
| Dart | 3.14.4 |
| JDK | 17 |
| Gradle | 9.5 (wrapper from `flutter create`) |
| compileSdk / targetSdk | 36 |
| minSdk | 24 |
| NDK | 28.2.13676358 |

`flutter build apk --release` produced `app-release.apk` (53.3 MB, debug-key signed so it installs
directly for personal use). The build needed:
- `coreLibraryDesugaring("com.android.tools:desugar_jdk_libs:2.1.4")` in `android/app/build.gradle.kts`
  (added by `scripts/bootstrap_android.sh`; if your generated file has no `dependencies {}` block, the
  script now appends one);
- Android SDK platform 36 + build-tools 36 + NDK 28.2.13676358 installed via `sdkmanager`
  (`flutter doctor --android-licenses` once).

For a release build you publish on a store, replace the debug signing config with your own keystore
(see `android/app/build.gradle.kts` → `buildTypes.release.signingConfig`).
