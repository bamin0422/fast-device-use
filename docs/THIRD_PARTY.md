# 사용한 라이브러리와 라이선스

확인일은 2026-12-30입니다. 이 저장소의 코드는 MIT이며, AI 모델 가중치는 포함하지 않습니다. OCR과 음성 인식은 macOS에 내장된 기능을 호출합니다.

| 구성 요소 | 라이선스 | 배포 범위 |
|---|---|---|
| mcp, pydantic, PyYAML, anyio, jsonschema, attrs, PyJWT, pyobjc | MIT | 실행 파일에 포함 |
| httpx, httpcore, starlette, uvicorn, sse-starlette, idna, click, python-dotenv | BSD-3-Clause | 실행 파일에 포함 |
| numpy | BSD-3-Clause 외(0BSD, MIT, Zlib, CC0-1.0) | 실행 파일에 포함 |
| Pillow | MIT-CMU | 실행 파일에 포함 |
| python-multipart, cryptography | Apache-2.0 (cryptography는 BSD-3-Clause 선택 가능) | 실행 파일에 포함 |
| certifi | MPL-2.0 | 실행 파일에 포함 |
| typing_extensions, Python 인터프리터 | PSF-2.0 | 실행 파일에 포함 |
| pynput | LGPL-3.0 | Windows·Linux 실행 파일에 포함 |
| python-xlib | LGPL-2.1 이상 | Linux 실행 파일에 포함 |
| evdev | BSD-3-Clause | Linux 실행 파일에 포함 |
| PyInstaller | GPL-2.0, 부트로더 예외 있음 | 빌드 도구. 예외 조항에 따라 만든 실행 파일에는 GPL이 적용되지 않습니다. |
| WebDriverAgent v16.15.3 (appium/WebDriverAgent, 커밋 02cb92f0e9) | BSD-3-Clause (Copyright (c) 2015-present, Facebook, Inc.) | 배포물에 포함하지 않습니다. `fast-device-use ios setup` 이 사용자 컴퓨터에 받고 sha256·커밋으로 확인합니다. 받은 소스와 미리 빌드된 앱에는 원문 LICENSE 가 들어 있습니다. iPhone 조작에만 씁니다(`docs/IOS.md`). |
| Remotion | Remotion 라이선스(개인과 소규모 회사는 무료, 그 밖의 회사는 유료) | `docs/motion/`에서 README 도표를 만들 때만 사용. 배포물에 포함하지 않습니다. |

pynput과 python-xlib은 LGPL입니다. 수정하지 않고 사용하며, 사용자는 이 저장소의 `scripts/package.py`로 원하는 버전을 넣어 실행 파일을 다시 만들 수 있습니다.

## 취약점 점검

2026-12-30 기준으로 `pip-audit`는 Pillow 13.0.0의 GHSA-rr9w-vmjp-9cg9(CVE-2026-137940, 심각도 MODERATE) 1건을 보고했습니다. `ImageMath`의 정수 나눗셈 문제이며 이 프로젝트는 `ImageMath`를 쓰지 않습니다. 13.0.0이 최신 버전이라 올릴 수 있는 수정판이 아직 없습니다. `docs/motion/`의 `npm audit`는 취약점 0건입니다.
