#!/usr/bin/env bash
# Standalone debug-only fallback using official Android SDK tools.
# Not an AAB or production signing workflow.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
SDK="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}"
[[ -n "$SDK" ]] || { echo "Set ANDROID_HOME"; exit 2; }
BT="$SDK/build-tools/36.0.0"
JAR="$SDK/platforms/android-36/android.jar"
[[ -f "$JAR" && -x "$BT/aapt2" && -x "$BT/d8" && -x "$BT/apksigner" ]] || { echo "Install official Android SDK 36 and build-tools 36.0.0"; exit 2; }
W="$(mktemp -d "${TMPDIR:-/tmp}/cw-android-debug.XXXXXX")"
# Only clean exact freshly allocated directory.
trap '[[ -n "$W" && -d "$W" && "$(basename "$W")" == cw-android-debug.* ]] && rm -rf -- "$W"' EXIT
mkdir -p "$W"/{res,gen,classes,dex}
cp -a app/src/main/res/. "$W/res/"
cp -a app/src/debug/res/. "$W/res/"
python3 - "$W/AndroidManifest.xml" <<'PY'
import sys
import xml.etree.ElementTree as E
ns='http://schemas.android.com/apk/res/android'
E.register_namespace('android',ns)
p=E.parse('app/src/main/AndroidManifest.xml')
r=p.getroot();r.set('package','kr.rockmed.computewar.debug')
a=r.find('application');a.set('{'+ns+'}debuggable','true')
a.find('activity').set('{'+ns+'}name','kr.rockmed.computewar.MainActivity')
p.write(sys.argv[1],encoding='utf-8',xml_declaration=True)
PY
"$BT/aapt2" compile --dir "$W/res" -o "$W/resources.zip"
"$BT/aapt2" link -I "$JAR" --manifest "$W/AndroidManifest.xml" --min-sdk-version 26 --target-sdk-version 36 --version-code 40002 --version-name '4.0.1-local' --custom-package kr.rockmed.computewar --java "$W/gen" -o "$W/base.apk" "$W/resources.zip"
mkdir -p "$W/gen/kr/rockmed/computewar"
cat > "$W/gen/kr/rockmed/computewar/BuildConfig.java" <<'JAVA'
package kr.rockmed.computewar;
public final class BuildConfig {
    public static final boolean DEBUG = true;
    public static final String GAME_ORIGIN = "http://127.0.0.1:8000";
    public static final String APPLICATION_ID = "kr.rockmed.computewar.debug";
}
JAVA
mapfile -t sources < <(find app/src/main/java "$W/gen" -name '*.java')
if command -v javac >/dev/null; then
  javac -source 17 -target 17 -cp "$JAR" -d "$W/classes" "${sources[@]}"
else
  java --add-modules jdk.compiler com.sun.tools.javac.Main -source 17 -target 17 -cp "$JAR" -d "$W/classes" "${sources[@]}"
fi
(cd "$W/classes" && zip -q -r "$W/program.jar" .)
"$BT/d8" --lib "$JAR" --min-api 26 --output "$W/dex" "$W/program.jar"
cp "$W/base.apk" "$W/unsigned.apk"
(cd "$W/dex" && zip -q "$W/unsigned.apk" classes.dex)
"$BT/zipalign" -f -P 16 4 "$W/unsigned.apk" "$W/aligned.apk"
KEYSTORE="${DEBUG_KEYSTORE:-$W/debug.keystore}"
if [[ ! -f "$KEYSTORE" ]]; then
 keytool -genkeypair -keystore "$KEYSTORE" -storepass android -keypass android -alias androiddebugkey -keyalg RSA -keysize 2048 -validity 10000 -dname 'CN=Android Debug,O=Android,C=US'
fi
mkdir -p ../artifacts
OUT="$ROOT/../artifacts/Compute_War_Play_Android_Debug_4.0.1_Landscape.apk"
"$BT/apksigner" sign --ks "$KEYSTORE" --ks-pass pass:android --key-pass pass:android --ks-key-alias androiddebugkey --out "$W/signed.apk" "$W/aligned.apk"
"$BT/apksigner" verify --verbose "$W/signed.apk"
"$BT/zipalign" -c -P 16 4 "$W/signed.apk"
"$BT/aapt2" dump badging "$W/signed.apk" | sed -n '1,18p'
cp "$W/signed.apk" "$OUT"
echo "Debug-only APK: $OUT (not a Play release)."
