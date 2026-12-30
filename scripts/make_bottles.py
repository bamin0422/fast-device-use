"""릴리스 압축 파일로 Homebrew bottle 과 formula 를 만든다.

    python3 scripts/make_bottles.py <릴리스 파일 폴더> <태그 v0.1.3> [--base-url URL]

bottle 이 없는 formula 는 Homebrew 가 소스 빌드로 보고 Xcode·Command Line Tools 최소 버전을 검사한다.
이미 만들어진 실행 파일을 옮기기만 하는데도 Xcode 가 낡았으면 설치가 멈추므로, 같은 내용을 bottle 로도 올린다.
macOS 의 Homebrew 는 같은 아키텍처의 더 오래된 macOS 용 bottle 을 새 macOS 에도 쓴다(find_older_compatible_tag).
그래서 최소 지원 판(Sequoia) 태그 하나씩만 만든다.

결과: 폴더 안에 fast-device-use-<버전>.<태그>.bottle.tar.gz 와 fast-device-use.rb(체크섬을 채운 formula).
표준 라이브러리만 쓴다(릴리스 작업의 ubuntu 러너에서 돈다).
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import posixpath
import tarfile
from pathlib import Path

NAME = "fast-device-use"
REPO = "https://github.com/bamin0422/fast-device-use"
MIN_MACOS = "sequoia"  # native/bin 도우미의 최소 macOS 가 15.0 이다(vtool -show-build)
# 릴리스 파일 → bottle 태그. Intel macOS 태그에는 아키텍처 접두어가 없다.
ASSETS = {
    "fast-device-use-macos-arm64.tar.gz": f"arm64_{MIN_MACOS}",
    "fast-device-use-macos-x64.tar.gz": MIN_MACOS,
    "fast-device-use-linux-x64.tar.gz": "x86_64_linux",
}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _add(out: tarfile.TarFile, info: tarfile.TarInfo, data: bytes | None = None) -> None:
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    info.mtime = 0  # 같은 입력이면 같은 bottle 이 나오게 한다
    out.addfile(info, io.BytesIO(data) if data is not None else None)


def _dir(name: str) -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.type, info.mode = tarfile.DIRTYPE, 0o755
    return info


def _inside(rel: str, link: str) -> bool:
    target = posixpath.normpath(posixpath.join(posixpath.dirname(rel), link))
    return not link.startswith("/") and not target.startswith("..")


def make_bottle(asset: Path, tag: str, version: str, dest: Path) -> Path:
    """formula 의 install(libexec 에 풀고 bin 에 링크)과 같은 배치로 keg 를 만든다."""
    prefix = f"{NAME}/{version}"
    bottle = dest / f"{NAME}-{version}.{tag}.bottle.tar.gz"
    # gzip 머리글의 시각도 0 으로 둔다. tarfile 의 "w:gz" 는 지금 시각을 넣어 매번 체크섬이 달라진다.
    with tarfile.open(asset) as src, open(bottle, "wb") as raw, \
            gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz, \
            tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as out:
        for d in (NAME, prefix, f"{prefix}/bin", f"{prefix}/libexec"):
            _add(out, _dir(d))
        link = tarfile.TarInfo(f"{prefix}/bin/{NAME}")
        link.type, link.linkname, link.mode = tarfile.SYMTYPE, f"../libexec/{NAME}", 0o755
        _add(out, link)
        # INSTALL_RECEIPT.json 은 넣지 않는다. 없으면 Homebrew 가 붓는 때에 새로 쓴다(Utils::Bottles.load_tab).
        for m in src.getmembers():
            if not (m.name == NAME or m.name.startswith(NAME + "/")):
                raise SystemExit(f"{asset.name}: 예상하지 못한 경로 {m.name}")
            rel = m.name[len(NAME):].lstrip("/")
            if not rel:
                continue
            if (m.issym() or m.islnk()) and not _inside(rel, m.linkname):
                raise SystemExit(f"{asset.name}: 폴더 밖을 가리키는 링크 {m.name} -> {m.linkname}")
            if m.islnk():
                m.linkname = f"{prefix}/libexec/{m.linkname[len(NAME):].lstrip('/')}"
            m.name = f"{prefix}/libexec/{rel}"
            # 원본의 PAX 머리글(긴 경로, 시각 등)은 새 이름과 mtime 0 을 덮어쓰므로 버린다. 긴 이름은 쓸 때 다시 만든다.
            m.pax_headers = {}
            _add(out, m, src.extractfile(m).read() if m.isfile() else None)
    return bottle


FORMULA = '''class FastDeviceUse < Formula
  desc "Operate other phones, tablets and computers fast (CLI, HTTP and MCP server)"
  homepage "{repo}"
  version "{version}"
  license "MIT"

  bottle do
    root_url "{base}"
{bottles}
  end

  # native/bin 의 스트림·커서 도우미가 macOS 15.0 이상용으로 빌드된다.
  depends_on macos: :{min_macos}

  on_macos do
    on_arm do
      url "{base}/fast-device-use-macos-arm64.tar.gz"
      sha256 "{sha_mac_arm}"
    end
    on_intel do
      url "{base}/fast-device-use-macos-x64.tar.gz"
      sha256 "{sha_mac_x64}"
    end
  end

  on_linux do
    on_intel do
      url "{base}/fast-device-use-linux-x64.tar.gz"
      sha256 "{sha_linux}"
    end
  end

  def install
    libexec.install Dir["*"]
    bin.install_symlink libexec/"fast-device-use"
  end

  def caveats
    <<~EOS
      On macOS, allow Screen Recording and Accessibility for your terminal on first run.
    EOS
  end

  test do
    assert_match version.to_s, shell_output("#{{bin}}/fast-device-use --version")
  end
end
'''


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("tag", help="릴리스 태그, 예: v0.1.3")
    ap.add_argument("--base-url", help="파일을 받을 주소(기본: 그 태그의 GitHub Release)")
    args = ap.parse_args()
    version = args.tag.removeprefix("v")
    base = (args.base_url or f"{REPO}/releases/download/{args.tag}").rstrip("/")
    lines, shas = [], {}
    for name, tag in ASSETS.items():
        asset = args.folder / name
        shas[name] = sha256(asset)
        bottle = make_bottle(asset, tag, version, args.folder)
        lines.append(f'    sha256 cellar: :any_skip_relocation, {tag}: "{sha256(bottle)}"')
        print(f"{bottle.name} {bottle.stat().st_size // 1024} KB")
    formula = FORMULA.format(repo=REPO, version=version, base=base, bottles="\n".join(lines), min_macos=MIN_MACOS,
                             sha_mac_arm=shas["fast-device-use-macos-arm64.tar.gz"],
                             sha_mac_x64=shas["fast-device-use-macos-x64.tar.gz"],
                             sha_linux=shas["fast-device-use-linux-x64.tar.gz"])
    (args.folder / f"{NAME}.rb").write_text(formula, encoding="utf-8")
    print(f"{NAME}.rb")


if __name__ == "__main__":
    main()
