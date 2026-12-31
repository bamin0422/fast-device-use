#!/bin/sh
# Android 글자 붙여넣기 도우미(native/android/FduPaste.java)를 dex 로 빌드해 패키지에 넣는다.
# 결과 src/fast_device_use/fdu_paste.dex 는 모든 OS 에서 같은 파일이라 저장소에 커밋한다. 소스를 고치면 다시 실행한다.
# 필요한 것: JDK 17 이상(javac), Android SDK 의 platforms/android-35/android.jar 와 build-tools 의 d8.
#   ANDROID_HOME=~/Library/Android/sdk JAVA_HOME=/opt/homebrew/opt/openjdk@17 sh scripts/build_android_paste.sh
set -eu
cd "$(dirname "$0")/.."
SDK="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-$HOME/Library/Android/sdk}}"
JAR="$SDK/platforms/android-35/android.jar"
D8="$(ls -d "$SDK"/build-tools/*/d8 | sort -V | tail -n 1)"
JAVAC="${JAVA_HOME:+$JAVA_HOME/bin/}javac"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
"$JAVAC" --release 11 -classpath "$JAR" -d "$tmp/classes" native/android/FduPaste.java
PATH="${JAVA_HOME:+$JAVA_HOME/bin:}$PATH" "$D8" --release --min-api 21 --lib "$JAR" --output "$tmp" "$tmp"/classes/*.class
cp "$tmp/classes.dex" src/fast_device_use/fdu_paste.dex
echo "빌드 완료: src/fast_device_use/fdu_paste.dex $(shasum -a 256 src/fast_device_use/fdu_paste.dex | cut -c1-12)"
