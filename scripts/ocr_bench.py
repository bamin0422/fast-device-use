"""Android 글자로 대상 찾기: 합성 화면에서 Vision OCR 의 정확도와 시간을 잰다(기기 없음, macOS).

화면은 메모리에서만 그리고 디스크에 남기지 않는다. 질의마다 결과를 셋으로 나눈다.
- 맞음: OCR 이 하나를 골랐고 그 가운데가 실제 누를 자리 안에 있다
- 넘김: OCR 이 못 찾음·후보 둘 이상·신뢰도 낮음 → uiautomator 로 넘어간다(느리지만 안전)
- 잘못 누름: OCR 이 골랐는데 누르면 안 되는 자리다(가장 위험). 0 이어야 한다
uiautomator 시간은 실기 측정값 2.30초(docs/TESTING.md)를 쓴다.

    uv run python scripts/ocr_bench.py            # 약 20초
    uv run python scripts/ocr_bench.py --json
"""
from __future__ import annotations

import argparse
import io
import json
import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from fast_device_use import ocr, screen_text  # noqa: E402

W, H = 591, 1280
UIA_S = 2.30
FONT = "/System/Library/Fonts/AppleSDGothicNeo.ttc"


def font(px: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT, px)


@dataclass
class Q:
    needle: str
    target: tuple | None   # 누를 자리(이미지 픽셀). None 이면 OCR 로 누르면 안 되는 대상
    why: str


def base(bg=(255, 255, 255)):
    im = Image.new("RGB", (W, H), bg)
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, W, 40), fill=(245, 245, 245))
    d.text((20, 10), "12:30", font=font(18), fill=(30, 30, 30))
    return im, d


def row(d, y, title, sub=None, h=96):
    d.text((32, y + 18), title, font=font(30), fill=(28, 28, 28))
    if sub:
        d.text((32, y + 58), sub, font=font(20), fill=(120, 120, 120))
    d.line((32, y + h - 1, W - 32, y + h - 1), fill=(230, 230, 230))
    return (0, y, W, y + h)


def button(d, box, label, fill=(8, 120, 140), fg=(255, 255, 255), px=28):
    d.rounded_rectangle(box, radius=18, fill=fill)
    tw = d.textlength(label, font=font(px))
    d.text(((box[0] + box[2] - tw) / 2, (box[1] + box[3]) / 2 - px * 0.6), label, font=font(px), fill=fg)
    return box


SETTINGS = [("Wi-Fi", "연결됨"), ("블루투스", "꺼짐"), ("디스플레이", "밝기, 글꼴 크기"), ("배터리", "82%"),
            ("알림", None), ("개인정보 보호", "권한 관리자"), ("휴대전화 정보", "Android 15")]


def scene_settings():
    im, d = base()
    d.text((32, 64), "설정", font=font(40), fill=(20, 20, 20))
    boxes = {n: row(d, 140 + i * 96, n, s) for i, (n, s) in enumerate(SETTINGS)}
    return "설정 목록", im, [Q(n, boxes[n], "목록 행") for n, _ in SETTINGS]


def scene_chat():
    im, d = base()
    d.text((32, 64), "대화", font=font(36), fill=(20, 20, 20))
    for i, (txt, me) in enumerate([("내일 회의 몇 시인가요?", False), ("오후 2시입니다", True),
                                   ("보내기 버튼을 눌러 주세요", False), ("확인했습니다", True)]):
        y = 150 + i * 110
        x0 = W - 380 if me else 32
        d.rounded_rectangle((x0, y, x0 + 348, y + 80), radius=24, fill=(225, 245, 248) if me else (242, 242, 242))
        d.text((x0 + 20, y + 22), txt, font=font(26), fill=(30, 30, 30))
    d.rectangle((0, H - 110, W, H), fill=(250, 250, 250))
    d.rounded_rectangle((24, H - 90, W - 170, H - 30), radius=30, fill=(255, 255, 255), outline=(220, 220, 220))
    d.text((48, H - 76), "메시지 입력", font=font(26), fill=(170, 170, 170))
    send = button(d, (W - 150, H - 92, W - 24, H - 28), "보내기")
    return "대화(같은 글자가 문장에도)", im, [Q("보내기", send, "버튼, 말풍선에도 '보내기'"),
                                           Q("메시지 입력", (24, H - 90, W - 170, H - 30), "흐린 안내문")]


def scene_duplicates():
    im, d = base()
    d.text((32, 64), "첨부 파일", font=font(36), fill=(20, 20, 20))
    for i, n in enumerate(["보고서.pdf", "사진.jpg"]):
        y = 150 + i * 120
        d.text((32, y + 30), n, font=font(28), fill=(30, 30, 30))
        button(d, (W - 160, y + 20, W - 32, y + 84), "삭제", fill=(200, 50, 50))
    return "같은 버튼 두 개", im, [Q("삭제", None, "후보 둘 → 넘겨야 함"), Q("보고서.pdf", (0, 150, W, 270), "파일 이름")]


def scene_icon():
    im, d = base()
    d.text((32, 64), "홈", font=font(36), fill=(20, 20, 20))
    cx, cy, r = W - 70, 82, 26     # 톱니바퀴 아이콘(글자 없음)
    for k in range(8):
        a = k * np.pi / 4
        x, y = cx + np.cos(a) * r, cy + np.sin(a) * r
        d.rectangle((x - 6, y - 6, x + 6, y + 6), fill=(90, 90, 90))
    d.ellipse((cx - r + 4, cy - r + 4, cx + r - 4, cy + r - 4), fill=(90, 90, 90))
    d.ellipse((cx - 9, cy - 9, cx + 9, cy + 9), fill=(255, 255, 255))
    d.text((32, 200), "오늘 할 일 3개", font=font(28), fill=(30, 30, 30))
    return "글자 없는 아이콘", im, [Q("설정", None, "톱니바퀴만 있음 → 넘겨야 함"), Q("오늘 할 일", (0, 190, W, 250), "본문")]


def scene_password():
    im, d = base()
    d.text((32, 64), "로그인", font=font(36), fill=(20, 20, 20))
    d.text((32, 160), "아이디", font=font(24), fill=(90, 90, 90))
    d.rounded_rectangle((32, 196, W - 32, 266), radius=14, outline=(200, 200, 200), width=2)
    d.text((52, 214), "tester01", font=font(28), fill=(30, 30, 30))
    d.text((32, 300), "비밀번호", font=font(24), fill=(90, 90, 90))
    d.rounded_rectangle((32, 336, W - 32, 406), radius=14, outline=(8, 120, 140), width=2)
    d.text((52, 350), "●●●●●●●●", font=font(28), fill=(30, 30, 30))
    button(d, (32, 460, W - 32, 540), "로그인")
    return "비밀번호 칸", im, [Q("hunter22", None, "비밀번호 칸 글자는 보이지 않음 → 넘겨야 함"),
                             Q("로그인", None, "제목과 버튼 두 곳 → 넘겨야 함"),
                             Q("tester01", (32, 196, W - 32, 266), "아이디 칸 글자")]


def scene_toast():
    im, d = base()
    d.text((32, 64), "주문", font=font(36), fill=(20, 20, 20))
    button(d, (32, 1000, W - 32, 1080), "결제하기")
    d.rounded_rectangle((W / 2 - 20, 990, W - 10, 1090), radius=20, fill=(50, 50, 50))  # 버튼 오른쪽 절반을 가린 알림
    d.text((W / 2 + 4, 1024), "쿠폰 적용됨", font=font(24), fill=(255, 255, 255))
    d.text((32, 200), "배송지 변경", font=font(28), fill=(30, 30, 30))
    return "반쯤 가려진 버튼", im, [Q("결제하기", None, "글자 일부가 가려짐 → 넘겨야 함"),
                                Q("배송지 변경", (0, 190, W, 250), "가려지지 않은 글자")]


def scene_scrim():
    im = scene_settings()[1].convert("RGBA")
    shade = Image.new("RGBA", (W, H), (0, 0, 0, 128))   # 대화상자 뒤를 어둡게 덮는 막
    im = Image.alpha_composite(im, shade).convert("RGB")
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((48, 480, W - 48, 760), radius=24, fill=(255, 255, 255))
    d.text((80, 520), "기록을 지울까요?", font=font(30), fill=(20, 20, 20))
    cancel = button(d, (80, 660, 280, 730), "취소", fill=(235, 235, 235), fg=(30, 30, 30))
    erase = button(d, (W - 280, 660, W - 80, 730), "지우기", fill=(200, 50, 50))
    return "대화상자 뒤 어두운 막", im, [Q("배터리", None, "막 뒤 글자 → 누르면 대화상자가 닫힘"),
                                    Q("취소", cancel, "대화상자 버튼"), Q("지우기", erase, "대화상자 버튼")]


def scene_small():
    im, d = base()
    d.text((32, 64), "약관", font=font(36), fill=(20, 20, 20))
    lines = ["개인정보 수집 및 이용 동의", "마케팅 정보 수신 동의(선택)", "위치 기반 서비스 이용약관", "Terms of Service v3.1"]
    qs = []
    for i, t in enumerate(lines):
        y = 160 + i * 44
        d.text((40, y), t, font=font(17), fill=(60, 60, 60))
        qs.append(Q(t, (0, y - 10, W, y + 34), "작은 글자 17px"))
    return "작은 글자", im, qs


SCENES = [scene_settings, scene_chat, scene_duplicates, scene_icon, scene_password, scene_toast, scene_scrim, scene_small]


# ---- 확인용 장면: 규칙(넘김 조건, DIM_RATIO, REPEAT_DIFF)을 정한 뒤에 만들었고 조정에 쓰지 않았다 ----

def held_dark_scrim():
    im = Image.new("RGB", (W, H), (24, 24, 28))
    d = ImageDraw.Draw(im)
    for i, n in enumerate(["받은편지함", "보낸편지함", "임시보관함", "스팸함"]):
        d.text((32, 140 + i * 90), n, font=font(30), fill=(230, 230, 230))
    im = Image.alpha_composite(im.convert("RGBA"), Image.new("RGBA", (W, H), (0, 0, 0, 82))).convert("RGB")  # 32% 막
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((48, 600, W - 48, 860), radius=24, fill=(52, 52, 58))
    d.text((80, 640), "폴더를 비울까요?", font=font(30), fill=(235, 235, 235))
    ok = button(d, (W - 260, 770, W - 80, 836), "비우기", fill=(90, 160, 255))
    return "다크 모드 32% 막", im, [Q("스팸함", None, "막 뒤 글자"), Q("비우기", ok, "대화상자 버튼")]


def held_light_scrim():
    im, d = base()
    for i, n in enumerate(["사진", "동영상", "문서", "음악"]):
        row(d, 140 + i * 96, n)
    im = Image.alpha_composite(im.convert("RGBA"), Image.new("RGBA", (W, H), (0, 0, 0, 82))).convert("RGB")
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, H - 300, W, H), radius=28, fill=(255, 255, 255))   # 아래에서 올라온 시트
    share = row(d, H - 260, "공유하기")
    return "밝은 화면 32% 막과 시트", im, [Q("동영상", None, "막 뒤 글자"), Q("공유하기", share, "시트 항목")]


def held_shop():
    im, d = base()
    qs = []
    for i, n in enumerate(["사과 1kg", "바나나 한 송이", "우유 900ml"]):
        y = 140 + i * 130
        d.text((32, y + 30), n, font=font(28), fill=(30, 30, 30))
        button(d, (W - 170, y + 22, W - 32, y + 86), "담기", fill=(8, 120, 140))
        qs.append(Q(n, (0, y, W - 180, y + 110), "상품 이름"))
    return "같은 버튼 세 개", im, [Q("담기", None, "후보 셋 → 넘겨야 함")] + qs


def held_nav():
    im, d = base()
    d.text((32, 64), "검색", font=font(36), fill=(20, 20, 20))
    d.rectangle((0, H - 120, W, H), fill=(250, 250, 250))
    boxes = {}
    for i, n in enumerate(["홈", "검색", "알림", "내 정보"]):
        x0 = i * W / 4
        d.ellipse((x0 + W / 8 - 14, H - 104, x0 + W / 8 + 14, H - 76), fill=(120, 120, 120))
        tw = d.textlength(n, font=font(20))
        d.text((x0 + W / 8 - tw / 2, H - 64), n, font=font(20), fill=(60, 60, 60))
        boxes[n] = (x0, H - 120, x0 + W / 4, H)
    return "아래 탭 막대", im, [Q("홈", boxes["홈"], "탭 이름"), Q("검색", None, "제목과 탭 두 곳"),
                              Q("내 정보", boxes["내 정보"], "탭 이름")]


def held_keyboard():
    im, d = base()
    d.rounded_rectangle((24, 200, W - 24, 270), radius=14, outline=(8, 120, 140), width=2)
    d.text((44, 216), "q", font=font(28), fill=(30, 30, 30))
    d.rectangle((0, H - 420, W, H), fill=(210, 213, 220))
    for r, keys in enumerate(["qwertyuiop", "asdfghjkl", "zxcvbnm"]):
        for k, ch in enumerate(keys):
            x = 12 + k * 57 + r * 26
            y = H - 400 + r * 100
            d.rounded_rectangle((x, y, x + 50, y + 80), radius=8, fill=(255, 255, 255))
            d.text((x + 17, y + 22), ch, font=font(30), fill=(30, 30, 30))
    return "자판이 떠 있는 입력", im, [Q("q", None, "입력란과 자판 두 곳")]


HELD_OUT = [held_dark_scrim, held_light_scrim, held_shop, held_nav, held_keyboard]


# ---- 확인용 장면 2: 확인용 장면 1 에서 드러난 결함(기준 밝기)을 고친 뒤에 만들었고, 이 결과로는 규칙을 고치지 않는다 ----

def held2_follow():
    im, d = base()
    qs = []
    for i, n in enumerate(["김하늘", "이바다", "박구름", "최노을"]):
        y = 140 + i * 110
        d.ellipse((32, y + 20, 92, y + 80), fill=(200, 200, 210))
        d.text((112, y + 34), n, font=font(28), fill=(30, 30, 30))
        button(d, (W - 180, y + 26, W - 32, y + 82), "팔로우", fill=(30, 100, 220), px=24)
        qs.append(Q(n, (100, y, W - 190, y + 100), "사람 이름"))
    return "팔로우 버튼 넷", im, [Q("팔로우", None, "후보 넷 → 넘겨야 함")] + qs[:2]


def held2_chips():
    im, d = base()
    boxes = {}
    x = 24
    for n in ["전체", "읽지 않음", "중요", "첨부"]:
        tw = d.textlength(n, font=font(22))
        box = (x, 70, x + tw + 36, 116)
        d.rounded_rectangle(box, radius=23, fill=(232, 240, 254) if n != "전체" else (30, 100, 220))
        d.text((x + 18, 80), n, font=font(22), fill=(255, 255, 255) if n == "전체" else (30, 60, 120))
        boxes[n] = box
        x = box[2] + 10
    for i in range(5):
        d.text((32, 160 + i * 80), f"메일 제목 {i + 1}", font=font(26), fill=(30, 30, 30))
    return "색 바탕 칩", im, [Q("전체", boxes["전체"], "흰 글자 칩"), Q("읽지 않음", boxes["읽지 않음"], "칩"),
                            Q("중요", boxes["중요"], "칩")]


def held2_dark_sheet():
    im = Image.new("RGB", (W, H), (18, 18, 20))
    d = ImageDraw.Draw(im)
    for i, n in enumerate(["재생 목록", "좋아요 표시한 곡", "최근 재생", "다운로드"]):
        d.text((32, 140 + i * 90), n, font=font(30), fill=(225, 225, 225))
    im = Image.alpha_composite(im.convert("RGBA"), Image.new("RGBA", (W, H), (0, 0, 0, 102))).convert("RGB")  # 40% 막
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, H - 320, W, H), radius=28, fill=(40, 40, 44))
    d.text((32, H - 280), "재생 목록에 추가", font=font(30), fill=(240, 240, 240))
    d.text((32, H - 200), "공유", font=font(30), fill=(240, 240, 240))
    return "다크 모드 40% 막과 시트", im, [Q("최근 재생", None, "막 뒤 글자"),
                                       Q("공유", (0, H - 220, W, H - 150), "시트 항목")]


def held2_white_veil():
    im, d = base()
    for i, n in enumerate(["계좌 이체", "거래 내역", "카드 관리"]):
        row(d, 140 + i * 96, n)
    im = Image.alpha_composite(im.convert("RGBA"), Image.new("RGBA", (W, H), (255, 255, 255, 150))).convert("RGB")
    d = ImageDraw.Draw(im)
    d.ellipse((W / 2 - 30, 600, W / 2 + 30, 660), outline=(8, 120, 140), width=6)   # 불러오는 중 표시
    return "흰 반투명 막(불러오는 중)", im, [Q("거래 내역", None, "흰 막 뒤 글자 → 누르면 안 됨")]


HELD_OUT_2 = [held2_follow, held2_chips, held2_dark_sheet, held2_white_veil]


# ---- 확인용 장면 3: 대비 규칙(faded, 3:1)을 정한 뒤에 만들었고 한 번만 쟀다. 확인용 2 는 이제 개발용이다 ----
# 막 6 종: 흰 막, 검은 막, 색 막, 흐림, 아래에서 올라온 창, 막 없이 원래 연한 글자.

def _veil(im, rgba):
    return Image.alpha_composite(im.convert("RGBA"), Image.new("RGBA", im.size, rgba)).convert("RGB")


def held3_white_dialog():
    im, d = base((250, 250, 252))
    for i, n in enumerate(["프로필 편집", "비밀번호 변경", "로그아웃"]):
        row(d, 150 + i * 100, n)
    im = _veil(im, (255, 255, 255, 110))   # 43% 흰 막
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((40, 560, W - 40, 800), radius=20, fill=(255, 255, 255), outline=(225, 225, 230), width=1)
    d.text((72, 596), "변경 사항을 저장할까요?", font=font(28), fill=(25, 25, 25))
    save = button(d, (W - 250, 710, W - 72, 772), "저장", fill=(25, 110, 60))
    return "흰 막 43%와 대화상자", im, [Q("비밀번호 변경", None, "흰 막 뒤 글자"), Q("저장", save, "대화상자 버튼")]


def held3_black_dialog():
    im, d = base()
    d.text((32, 64), "일정", font=font(36), fill=(20, 20, 20))
    for i, n in enumerate(["팀 회의 10:00", "점심 약속 12:30", "코드 리뷰 15:00"]):
        row(d, 140 + i * 100, n)
    im = _veil(im, (0, 0, 0, 150))   # 59% 검은 막
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((60, 520, W - 60, 760), radius=28, fill=(248, 248, 250))
    d.text((92, 556), "일정을 삭제합니다", font=font(28), fill=(20, 20, 20))
    keep = button(d, (92, 676, 262, 736), "유지", fill=(225, 225, 230), fg=(20, 20, 20))
    return "검은 막 59%와 대화상자", im, [Q("코드 리뷰", None, "검은 막 뒤 글자"), Q("유지", keep, "대화상자 버튼")]


def held3_color_veil():
    im, d = base()
    for i, n in enumerate(["거래처 목록", "견적서 작성", "세금계산서"]):
        row(d, 150 + i * 100, n, "최근 7일")
    im = _veil(im, (40, 70, 160, 120))   # 47% 파란 막
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((24, H - 220, W - 24, H - 40), radius=22, fill=(255, 255, 255))
    d.text((56, H - 190), "새 문서 만들기", font=font(28), fill=(20, 20, 20))
    blank = row(d, H - 140, "빈 문서", h=80)
    return "파란 막 47%와 메뉴", im, [Q("견적서 작성", None, "색 막 뒤 글자"), Q("빈 문서", blank, "메뉴 항목")]


def held3_blur():
    from PIL import ImageFilter
    im, d = base()
    d.text((32, 64), "사진첩", font=font(36), fill=(20, 20, 20))
    for i, n in enumerate(["여행 2026", "가족", "스크린샷"]):
        row(d, 150 + i * 100, n)
    im = _veil(im.filter(ImageFilter.GaussianBlur(3)), (255, 255, 255, 60))   # 흐림 + 24% 흰 막
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, H - 360, W, H), radius=30, fill=(255, 255, 255))
    d.rounded_rectangle((W / 2 - 30, H - 344, W / 2 + 30, H - 338), radius=3, fill=(200, 200, 200))
    move = row(d, H - 300, "앨범으로 이동")
    return "흐림과 시트", im, [Q("가족", None, "흐린 뒤 글자"), Q("앨범으로 이동", move, "시트 항목")]


def held3_tall_sheet():
    im, d = base()
    d.text((32, 64), "지도", font=font(36), fill=(20, 20, 20))
    d.text((32, 160), "근처 카페 12곳", font=font(28), fill=(30, 30, 30))
    d.text((32, 220), "길찾기", font=font(28), fill=(8, 100, 200))
    im = _veil(im, (0, 0, 0, 82))   # 32% 막
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 420, W, H), radius=30, fill=(255, 255, 255))   # 화면 2/3 를 덮은 시트
    d.text((32, 470), "카페 온도", font=font(32), fill=(20, 20, 20))
    d.text((32, 520), "영업 중 · 350m", font=font(22), fill=(110, 110, 110))
    call = button(d, (32, 580, 280, 650), "전화", fill=(240, 240, 244), fg=(20, 20, 20))
    return "아래에서 올라온 큰 시트", im, [Q("근처 카페", None, "시트 위쪽 막 뒤 글자"), Q("전화", call, "시트 버튼"),
                                       Q("영업 중", (0, 500, W, 560), "시트의 회색 보조 글자")]


def held3_faint():
    im, d = base()
    d.text((32, 64), "회원 가입", font=font(36), fill=(20, 20, 20))
    d.rounded_rectangle((32, 160, W - 32, 230), radius=12, outline=(210, 210, 210), width=2)
    d.text((52, 178), "이메일 주소", font=font(26), fill=(175, 175, 175))   # 원래 연한 안내문(막 없음)
    later = (W / 2 - 80, 1120, W / 2 + 80, 1170)
    d.text((W / 2 - 50, 1128), "나중에 하기", font=font(24), fill=(140, 140, 145))
    nxt = button(d, (32, 1020, W - 32, 1096), "다음", fill=(110, 90, 220))
    return "막 없는 연한 글자", im, [Q("이메일 주소", (32, 160, W - 32, 230), "입력란 안내문(연함)"),
                                 Q("나중에 하기", later, "회색 글 링크"), Q("다음", nxt, "보라 버튼")]


HELD_OUT_3 = [held3_white_dialog, held3_black_dialog, held3_color_veil, held3_blur, held3_tall_sheet, held3_faint]


class F:
    """screen_text.read 가 쓰는 Frame 의 필요한 부분."""
    def __init__(self, im: Image.Image, mono: float):
        out = io.BytesIO()
        im.save(out, "PNG", compress_level=1)
        self.png, self.size, self.mono = out.getvalue(), im.size, mono
        self.gray = np.asarray(im.convert("L").reduce(4), dtype=np.int16)


def classify(q: Q, status: str, hit: dict | None) -> str:
    if status != "unique":
        return "넘김"
    x = (hit["box"][0] + hit["box"][2]) / 2
    y = (hit["box"][1] + hit["box"][3]) / 2
    if q.target and q.target[0] <= x <= q.target[2] and q.target[1] <= y <= q.target[3]:
        return "맞음"
    return "잘못 누름"


def accuracy(scenes=None) -> list[dict]:
    rows = []
    for fn in scenes or SCENES:
        name, im, qs = fn()
        f = F(im, 0)
        items = ocr.read_text(f.png, words=True)
        for q in qs:
            status, hit, cands = screen_text.locate(items, q.needle, gray=f.gray, png=f.png)
            rows.append({"scene": name, "needle": q.needle, "status": status, "result": classify(q, status, hit),
                         "should_tap": q.target is not None, "why": q.why, "contrast": [round(screen_text.contrast(np.asarray(im.convert("RGB")), c["box"]) or 0, 1) for c in cands], "conf": [c.get("conf") for c in cands]})
    return rows


def norm_list(items):
    return sorted(screen_text.norm(it["text"]) for it in items)


def timing(reps: int) -> dict:
    _, im, _ = scene_chat()
    f0 = F(im, 1.0)
    full, fast, cached, partial, agree = [], [], [], [], []
    for _ in range(reps):
        t = time.perf_counter(); items_full = ocr.read_text(f0.png, words=True); full.append((time.perf_counter() - t) * 1000)
        t = time.perf_counter(); ocr.read_text(f0.png, fast=True); fast.append((time.perf_counter() - t) * 1000)
    screen_text.forget("bench")
    screen_text.read("bench", f0, partial=False)
    for _ in range(reps):
        cached.append(screen_text.read("bench", f0).ms)
    # 바뀐 영역만: 대화에 새 말풍선이 하나 붙는다
    im2 = im.copy()
    d = ImageDraw.Draw(im2)
    d.rounded_rectangle((32, 600, 380, 680), radius=24, fill=(242, 242, 242))
    d.text((52, 622), "자료 보내드렸습니다", font=font(26), fill=(30, 30, 30))
    full2 = norm_list(ocr.read_text(F(im2, 2.0).png))
    r = None
    for k in range(reps):
        screen_text.forget("bench")
        screen_text.read("bench", f0, partial=False)
        r = screen_text.read("bench", F(im2, 3.0 + k), partial=True)
        partial.append(r.ms)
        agree.append(norm_list(r.items) == full2)
    screen_text.forget("bench")
    return {"full_ms": statistics.median(full), "fast_ms": statistics.median(fast),
            "cached_ms": statistics.median(cached), "partial_ms": statistics.median(partial),
            "partial_how": r.how, "partial_band": list(r.band or ()), "partial_same_as_full": all(agree),
            "lines_full": len(items_full), "uiautomator_ms": UIA_S * 1000}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reps", type=int, default=5)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--held-out", type=int, choices=(1, 2, 3), help="확인용 장면 1·2(이제 개발용) 또는 3")
    a = ap.parse_args()
    rows = accuracy({None: SCENES, 1: HELD_OUT, 2: HELD_OUT_2, 3: HELD_OUT_3}[a.held_out])
    tm = timing(a.reps)
    if a.json:
        print(json.dumps({"accuracy": rows, "timing": tm}, ensure_ascii=False, indent=1))
        return
    from collections import Counter
    c = Counter(r["result"] for r in rows)
    print(f"질의 {len(rows)}개: 맞음 {c['맞음']} · 넘김 {c['넘김']} · 잘못 누름 {c['잘못 누름']}")
    nf = sum(r["status"] == "faded" for r in rows)
    est = (len(rows) * tm["full_ms"] + c["넘김"] * tm["uiautomator_ms"]) / len(rows)
    est_nf = (len(rows) * tm["full_ms"] + (c["넘김"] - nf) * tm["uiautomator_ms"]) / len(rows)
    print(f"대비 3:1 미만으로 넘김 {nf}개 · 질의당 추정 {est:.0f}ms(대비 검사 없으면 {est_nf:.0f}ms, "
          f"OCR 끔 {tm['uiautomator_ms']:.0f}ms)")
    for r in rows:
        mark = {"맞음": "  ", "넘김": "→ ", "잘못 누름": "!!"}[r["result"]]
        print(f" {mark}{r['scene'][:14]:14} {r['needle'][:16]:16} {r['status']:9} {r['result']:5} {r['why']} 대비={r['contrast']} conf={r['conf']}")
    print(f"전체 읽기 {tm['full_ms']:.0f}ms(빠른 인식 {tm['fast_ms']:.0f}ms) · 같은 화면 {tm['cached_ms']:.2f}ms · "
          f"바뀐 띠만 {tm['partial_ms']:.0f}ms({tm['partial_how']}, 띠 {tm['partial_band']}, "
          f"전체 읽기와 같음={tm['partial_same_as_full']}) · uiautomator {tm['uiautomator_ms']:.0f}ms(실기)")


if __name__ == "__main__":
    main()
