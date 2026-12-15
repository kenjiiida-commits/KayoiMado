#!/bin/sh
# かよい窓 スマホ版の APK を作る（初回は Flutter のひな形も作る）
#   使い方：sh build_apk.sh
set -e
cd "$(dirname "$0")"

FLUTTER=$(command -v flutter || echo "$HOME/development/flutter/bin/flutter")
DART="$(dirname "$FLUTTER")/dart"
VERSION=$(sed -n 's/^version: *\([0-9.]*\).*/\1/p' pubspec.yaml)

if [ ! -d android ]; then
  echo "== はじめてなので、Flutter のひな形を作ります =="
  "$FLUTTER" create --org io.github.kenjiiida --project-name kayoimado_phone --platforms android .
fi

echo "== Android の設定（ネットの許可・名前）を整えます =="
python3 - <<'PY'
import re
p = "android/app/src/main/AndroidManifest.xml"
s = open(p, encoding="utf-8").read()
if "android.permission.INTERNET" not in s:
    s = s.replace("<application", '<uses-permission android:name="android.permission.INTERNET"/>\n    <application', 1)
s = re.sub(r'android:label="[^"]*"', 'android:label="かよい窓"', s, count=1)
if "usesCleartextTraffic" not in s:
    s = s.replace("<application", '<application\n        android:usesCleartextTraffic="true"', 1)
open(p, "w", encoding="utf-8").write(s)
PY

"$FLUTTER" pub get
"$DART" run flutter_launcher_icons
"$FLUTTER" build apk --release

mkdir -p dist
cp build/app/outputs/flutter-apk/app-release.apk "dist/kayoimado-phone_${VERSION}.apk"
echo "できあがり: phone/dist/kayoimado-phone_${VERSION}.apk"
