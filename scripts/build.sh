#!/bin/sh
# 네이티브 도우미(Mac 창 스트림, Android 연속 화면 디코더, 커서 효과, 음성 인식)를 빌드한다. 산출물은 native/bin/ 에 두며 커밋하지 않는다.
set -eu
cd "$(dirname "$0")/.."
mkdir -p native/bin
swiftc -O -swift-version 5 native/fast_device_use_stream.swift -o native/bin/fast_device_use_stream
swiftc -O -swift-version 5 native/fast_device_use_h264.swift -o native/bin/fast_device_use_h264
swiftc -O -swift-version 5 native/fx/scu_fx.swift -o native/bin/scu_fx
app=native/bin/FastDeviceUseSTT.app/Contents
mkdir -p "$app/MacOS"
cp native/Info.plist "$app/Info.plist"
swiftc -O -swift-version 5 native/stt.swift -o "$app/MacOS/fast-device-use-stt"
codesign -s - -f native/bin/FastDeviceUseSTT.app || echo "경고: 음성 인식 앱 서명에 실패했습니다(음성 입력만 영향)"
echo "빌드 완료: native/bin"
