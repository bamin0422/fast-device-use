#!/bin/sh
# 네이티브 도우미(Mac 창 스트림, Android 연속 화면 디코더, 커서 효과, 음성 인식)를 빌드한다. 산출물은 native/bin/ 에 두며 커밋하지 않는다.
set -eu
cd "$(dirname "$0")/.."
mkdir -p native/bin
# 배포 대상을 정하지 않으면 빌드한 기기의 macOS 판이 최소 판(minos)이 되어, 더 낮은 macOS 에서 도우미가
# dyld "Symbol not found" 로 뜨지 못하고 스트림·커서 효과가 조용히 꺼진다. 최소 판을 고정한다.
min_macos="${FAST_DEVICE_USE_MACOS_MIN:-15.0}"
swift_target="-target $(uname -m)-apple-macos$min_macos"
swiftc -O -swift-version 5 $swift_target native/fast_device_use_stream.swift -o native/bin/fast_device_use_stream
swiftc -O -swift-version 5 $swift_target native/fast_device_use_h264.swift -o native/bin/fast_device_use_h264
swiftc -O -swift-version 5 $swift_target native/fx/scu_fx.swift -o native/bin/scu_fx
app=native/bin/FastDeviceUseSTT.app/Contents
mkdir -p "$app/MacOS"
cp native/Info.plist "$app/Info.plist"
swiftc -O -swift-version 5 $swift_target native/stt.swift -o "$app/MacOS/fast-device-use-stt"
codesign -s - -f native/bin/FastDeviceUseSTT.app || echo "경고: 음성 인식 앱 서명에 실패했습니다(음성 입력만 영향)"
# iPhone 화면 도우미(카메라 권한을 이 앱 이름으로 받는다). 서명이 빌드마다 바뀌면 macOS 가 권한을 다시 물을 수 있으므로,
# WDA 를 서명한 개발 인증서가 있으면 그것으로 서명한다(FAST_DEVICE_USE_SIGN_ID 로 지정 가능). 10초 안에 끝나지 않으면
# (키체인 창이 뜬 경우) 멈추고 ad-hoc 으로 한다. 인증서 이름·팀 ID 는 출력하지 않는다.
scr=native/bin/FastDeviceUseiPhoneScreen.app
rm -rf "$scr"
mkdir -p "$scr/Contents/MacOS" "$scr/Contents/Resources"
cp native/ios_screen/Info.plist "$scr/Contents/Info.plist"
cp -R native/ios_screen/*.lproj "$scr/Contents/Resources/"
swiftc -O -swift-version 5 $swift_target native/ios_screen/main.swift -o "$scr/Contents/MacOS/fast-device-use-iphone-screen"
sign_id="${FAST_DEVICE_USE_SIGN_ID:-}"
if [ -z "$sign_id" ]; then
  wda=$(ls -d "$HOME"/.fast-device-use/ios/build/device/Build/Products/*/WebDriverAgentRunner-Runner.app 2>/dev/null | head -1 || true)
  if [ -n "$wda" ]; then
    tmp=$(mktemp -d)
    if codesign -d --extract-certificates="$tmp/c" "$wda" 2>/dev/null && [ -f "$tmp/c0" ]; then
      h=$(shasum -a 1 "$tmp/c0" | awk '{print toupper($1)}')
      security find-identity -v -p codesigning | grep -q "$h" && sign_id="$h"
    fi
    rm -rf "$tmp"
  fi
fi
signed=adhoc
if [ -n "$sign_id" ]; then
  codesign -s "$sign_id" -f "$scr" >/dev/null 2>&1 &
  pid=$!
  i=0
  while kill -0 "$pid" 2>/dev/null && [ "$i" -lt 100 ]; do sleep 0.1; i=$((i + 1)); done
  if kill -0 "$pid" 2>/dev/null; then
    kill "$pid" 2>/dev/null || true
    echo "경고: 개발 인증서 서명이 10초 안에 끝나지 않아 ad-hoc 으로 서명합니다(권한을 다시 물을 수 있습니다)"
  elif wait "$pid"; then
    signed=developer
  fi
fi
[ "$signed" = developer ] || codesign -s - -f "$scr" || echo "경고: iPhone 화면 도우미 서명에 실패했습니다"
echo "iPhone 화면 도우미 서명: $signed"
# 빌드한 도우미 전부의 최소 판을 확인한다. 하나라도 다르면 실패한다.
bad=0
for bin in native/bin/fast_device_use_stream native/bin/fast_device_use_h264 native/bin/scu_fx \
  "$app/MacOS/fast-device-use-stt" "$scr/Contents/MacOS/fast-device-use-iphone-screen"; do
  got=$(otool -l "$bin" | awk '/LC_BUILD_VERSION/{f=1} f&&$1=="minos"{print $2; exit}')
  if [ "$got" != "$min_macos" ]; then
    echo "오류: $bin 의 minos 가 $got 입니다(기대값 $min_macos)" >&2
    bad=1
  fi
done
[ "$bad" = 0 ] || exit 1
echo "최소 macOS 판 확인: $min_macos"
echo "빌드 완료: native/bin"
