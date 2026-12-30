"""네 README의 수치, 명령, 링크를 서로 대조하고 도표 데이터(src/data.json)와 맞는지 확인합니다.

    python3 docs/motion/check_readme.py

어긋난 곳이 있으면 목록을 찍고 1로 끝납니다.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
READMES = ["README.md", "README.ko.md", "README.ja.md", "README.zh-CN.md"]
DATA = json.loads((Path(__file__).parent / "src" / "data.json").read_text())


def facts(text):
    code = re.findall(r"```(?:bash|sh|powershell|python)\n.*?```", text, flags=re.S)
    body = re.sub(r"```.*?```", "", text, flags=re.S)
    body = re.sub(r"<!--.*?-->", "", body, flags=re.S)
    body = re.sub(r"\]\([^)]*\)", "]", body)  # 링크 주소 안의 숫자(앵커, 날짜)는 링크 비교에서 본다
    nums = set(re.findall(r"(?<![\w.\-])\d[\d,]*(?:\.\d+)?(?!\d)", body))
    nums = {n.rstrip(",.") for n in nums}
    ticks = set(re.findall(r"`[^`\n]+`", body))
    cmds = {line.split("#")[0].strip() for block in code for line in block.splitlines()[1:-1] if line.strip()}
    links = set(re.findall(r"\]\(((?!#)[^)#]+)", text)) | set(re.findall(r"<(https?://[^>]+)>", text))
    links = {re.sub(r"README\.(ko|ja|zh-CN)\.md", "README.md", re.sub(r"docs/media/[^/]+/", "docs/media/*/", l)) for l in links}
    images = set(re.findall(r"!\[[^\]]*\]\(docs/media/[^/]+/([^)]+)\)", text))
    return {"수치": nums, "백틱": ticks, "명령": cmds, "링크": links, "도표": images}


def expected_numbers():
    out = set()
    f = DATA["flow"]
    out |= {str(f["calls_before"]), str(f["calls_after"]), f"{f['tokens_before']:,}", f"{f['tokens_after']:,}"}
    for r in DATA["bars"]["rows"]:
        for v in (r["before"], r["after"]):
            out.add(f"{v:.{r.get('digits', 2)}f}" if r["unit"] == "s" else f"{v:,}")
    s = DATA["settle"]
    out |= {str(s["quiet_s"]), str(s["android_extra_s"])}
    return out


def main():
    texts = {name: (ROOT / name).read_text() for name in READMES}
    got = {name: facts(t) for name, t in texts.items()}
    bad = 0
    base = got["README.md"]
    for name in READMES[1:]:
        for key in base:
            # 링크 주소는 언어별 앵커와 문서 절이 달라 절 이름(#...)을 떼고 비교한다.
            a, b = base[key], got[name][key]
            if a != b:
                bad += 1
                print(f"[{name} / {key}] 영어에만: {sorted(a - b)}  이 언어에만: {sorted(b - a)}")
    need = expected_numbers()
    for name, g in got.items():
        miss = sorted(n for n in need if n not in g["수치"] and not (n.endswith(".0") or n in ("2", "5")))
        if miss:
            bad += 1
            print(f"[{name}] data.json 값이 README에 없음: {miss}")
    print("어긋난 곳:", bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
