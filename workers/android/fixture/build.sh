#!/usr/bin/env bash
set -euo pipefail
umask 077

sdk=${1:?Usage: build.sh ANDROID_SDK NEW_BUILD_DIRECTORY}
output=${2:?Usage: build.sh ANDROID_SDK NEW_BUILD_DIRECTORY}
fixture=$(cd -- "$(dirname -- "$0")" && pwd)
tools="$sdk/build-tools/35.0.0"
platform="$sdk/platforms/android-35/android.jar"

mkdir -- "$output"
mkdir -- "$output/classes" "$output/dex"
javac -source 8 -target 8 -bootclasspath "$platform" -d "$output/classes" "$fixture/MainActivity.java"
"$tools/d8" --min-api 28 --lib "$platform" --output "$output/dex" \
  "$output/classes/inc/nexvary/mq/smoke/MainActivity.class"
"$tools/aapt2" link -I "$platform" --manifest "$fixture/AndroidManifest.xml" \
  -o "$output/unsigned.apk"
(
  cd -- "$output/dex"
  zip -q ../unsigned.apk classes.dex
)
"$tools/zipalign" -f 4 "$output/unsigned.apk" "$output/aligned.apk"
keytool -genkeypair -keystore "$output/test.p12" -storetype PKCS12 \
  -storepass android -keypass android -alias mq-smoke -keyalg RSA -keysize 2048 \
  -validity 365 -dname 'CN=Nexvary MQ disposable test fixture'
"$tools/apksigner" sign --ks "$output/test.p12" --ks-pass pass:android \
  --out "$output/mq-smoke.apk" "$output/aligned.apk"
"$tools/apksigner" verify "$output/mq-smoke.apk"
