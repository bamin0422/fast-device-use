---
name: fast-device-use
description: 이 Mac의 창, adb로 연결한 Android, iPhone 미러링 창을 대신 조작하거나 YAML 시나리오로 화면 검수를 돌릴 때 쓴다. "화면에서 직접 눌러 봐", "폰에서 눌러 줘", "시나리오 돌려 줘", "음성으로 시켜 볼게" 요청에 해당한다.
---

# fast-device-use 사용법

fast-device-use MCP 서버의 도구로 기기 화면을 보고 조작합니다. Mac 창을 조작할 때는 실제 포인터가 움직이고, 화면 위쪽 가운데에 조작 중이라는 배너가 뜹니다.

## 기본 순서

1. `status`로 권한, 연결된 Android, 중지 여부를 봅니다. 권한이 꺼져 있으면 사용자에게 켜 달라고 요청합니다(직접 누르지 않음).
2. `list_targets`로 대상 창이나 기기를 고릅니다.
3. `observe`로 봅니다. 대상마다 도는 relay의 최신 프레임에서 바뀐 영역만 잘려 오고, 바뀐 것이 없으면 이미지가 오지 않습니다. 접근성 트리 요약이 필요하면 `include_ax=true`를 줍니다(기본은 읽지 않음).
4. `act`에 아는 동작을 한꺼번에 넘깁니다. 대상이 확실하면 좌표 대신 `element`(접근성 이름)나 `text`(화면 글자)를 씁니다.
5. 결과는 `act(observe=true)`로 함께 받습니다. 조작 뒤의 화면만 오며, `changed_after_action: false`면 화면이 바뀌지 않은 것입니다. `relay.used`가 `false`면 단발 캡처로 받은 것입니다.

## 지킬 것

- 로그인·비밀번호 입력은 하지 않습니다. 사용자에게 넘깁니다.
- 메신저·메일 창에 입력하려면 `confirm_target`에 받는 방 이름을 넣어야 합니다.
- 입력할 때는 `expect_title`로 창 제목을 확인합니다. 클릭 뒤 창 내용이 바뀌면 입력이 거부됩니다.
- 사용자가 Esc를 길게 누르거나 "정지"라고 말하면 모든 동작이 거부됩니다. 사용자가 원할 때만 `resume`을 부릅니다.
- 시연·검수는 `run_scenario`의 `launch_browser`(로그인 없는 별도 브라우저 프로필)로 합니다.
- Android 입력은 영문·숫자만 됩니다. Android와 iPhone 미러링은 실제 기기로 확인하지 못했으므로, 결과를 `observe`로 꼭 확인합니다.

## 시나리오

`run_scenario(path="scenarios/demo-ddg-search.yaml")`처럼 부르면 단계별 합격·불합격, 영상(`recording.mp4`), 보고서(`report.md`)가 `runs/` 아래에 남습니다.
