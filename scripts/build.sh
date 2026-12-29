#!/bin/sh
# 네이티브 도우미(스트림, 커서 효과, 음성 인식)를 빌드한다. 산출물은 native/bin/ 에 두며 커밋하지 않는다.
set -eu
cd "$(dirname "$0")/.."
mkdir -p native/bin
swiftc -O -swift-version 5 native/fast_device_use_stream.swift -o native/bin/fast_device_use_stream
swiftc -O -swift-version 5 native/fx/scu_fx.swift -o native/bin/scu_fx
app=native/bin/FastDeviceUseSTT.app/Contents
mkdir -p "$app/MacOS"
cp native/Info.plist "$app/Info.plist"
swiftc -O -swift-version 5 native/stt.swift -o "$app/MacOS/fast-device-use-stt"
codesign -s - -f native/bin/FastDeviceUseSTT.app >/dev/null 2>&1
echo "빌드 완료: native/bin"
