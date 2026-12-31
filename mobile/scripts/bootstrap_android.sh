#!/usr/bin/env bash
# Generates the Android platform shell for the Flutter app and patches it so
# flutter_local_notifications works (core library desugaring + POST_NOTIFICATIONS).
#
# Usage (from the mobile/ directory):
#   bash scripts/bootstrap_android.sh
set -euo pipefail

cd "$(dirname "$0")/.."

if [ ! -d android ]; then
  echo "› Creating Android platform shell (flutter create)…"
  flutter create --platforms=android --org com.sub1200 --project-name crypto_opportunity_hunter .
else
  echo "› android/ already exists — skipping flutter create"
fi

python3 - <<'PY'
from pathlib import Path

# ---- 1. core library desugaring (required by flutter_local_notifications)
gradle_kts = Path("android/app/build.gradle.kts")
gradle_groovy = Path("android/app/build.gradle")

if gradle_kts.exists():
    s = gradle_kts.read_text()
    if "isCoreLibraryDesugaringEnabled" not in s:
        s = s.replace(
            "compileOptions {",
            "compileOptions {\n        isCoreLibraryDesugaringEnabled = true",
            1,
        )
        if "multiDexEnabled" not in s:
            s = s.replace(
                "defaultConfig {",
                "defaultConfig {\n        multiDexEnabled = true",
                1,
            )
        if "desugar_jdk_libs" not in s:
            if "dependencies {" in s:
                s = s.replace(
                    "dependencies {",
                    'dependencies {\n    coreLibraryDesugaring("com.android.tools:desugar_jdk_libs:2.1.4")',
                    1,
                )
            else:
                s = s.rstrip() + '\n\ndependencies {\n    coreLibraryDesugaring("com.android.tools:desugar_jdk_libs:2.1.4")\n}\n'
        gradle_kts.write_text(s)
        print("› patched android/app/build.gradle.kts")
elif gradle_groovy.exists():
    s = gradle_groovy.read_text()
    if "coreLibraryDesugaringEnabled" not in s:
        s = s.replace(
            "compileOptions {",
            "compileOptions {\n        coreLibraryDesugaringEnabled true",
            1,
        )
        if "multiDexEnabled" not in s:
            s = s.replace(
                "defaultConfig {",
                "defaultConfig {\n        multiDexEnabled true",
                1,
            )
        if "desugar_jdk_libs" not in s:
            s = s.replace(
                "dependencies {",
                "dependencies {\n    coreLibraryDesugaring 'com.android.tools:desugar_jdk_libs:2.1.4'",
                1,
            )
        gradle_groovy.write_text(s)
        print("› patched android/app/build.gradle")
else:
    print("!! No Gradle app file found — did flutter create run?")

# ---- 2. POST_NOTIFICATIONS permission (Android 13+)
manifest = Path("android/app/src/main/AndroidManifest.xml")
if manifest.exists():
    m = manifest.read_text()
    if "POST_NOTIFICATIONS" not in m:
        m = m.replace(
            "<application",
            '    <uses-permission android:name="android.permission.POST_NOTIFICATIONS"/>\n'
            '    <uses-permission android:name="android.permission.INTERNET"/>\n\n'
            "    <application",
            1,
        )
        manifest.write_text(m)
        print("› patched AndroidManifest.xml")
PY

echo "› Done. Now run: flutter pub get && flutter build apk --release"
