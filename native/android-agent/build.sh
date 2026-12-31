#!/bin/sh
# 기기 상주 에이전트를 dex 로 빌드한다. 결과: src/fast_device_use/assets/fdu-agent.dex (저장소에 함께 넣는다)
# 필요: JDK 17(javac), Android SDK(platforms/android-35, build-tools/35.0.0 의 d8)
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
SDK=${ANDROID_HOME:-$HOME/Library/Android/sdk}
JAVA_HOME=${JAVA_HOME:-/opt/homebrew/opt/openjdk@17}
export JAVA_HOME PATH="$JAVA_HOME/bin:$PATH"
OUT="$HERE/build"
rm -rf "$OUT" && mkdir -p "$OUT/classes"
javac -source 8 -target 8 -Xlint:-options -bootclasspath "$SDK/platforms/android-35/android.jar" \
  -d "$OUT/classes" "$HERE"/src/fdu/*.java
"$SDK/build-tools/35.0.0/d8" --min-api 26 --output "$OUT" "$OUT"/classes/fdu/*.class
DEST="$HERE/../../src/fast_device_use/assets/fdu-agent.dex"
mkdir -p "$(dirname "$DEST")"
cp "$OUT/classes.dex" "$DEST"
echo "built $DEST"
