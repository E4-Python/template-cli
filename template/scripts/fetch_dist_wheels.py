#!/usr/bin/env python3
"""의존 dist wheel(rtsp-endpoint·e4cli 등)을 공개 배포 저장소 Release 에서 받기(표준 라이브러리만).

- 목록·태그: pyproject.toml ``[tool.uv.sources]`` 의 git 태그 고정 의존(``dist_deps.py``),
  배포 저장소는 ``<소스 저장소>-dist``. ``--print-deps`` 로 목록 JSON 만 출력
- 받기: ``<기준>/<태그>/SHA256SUMS`` → 플랫폼 wheel 줄이 정확히 하나인지 확인 → wheel 받기
  → sha256 대조(다르면 지우고 실패).
- 공개 저장소라 토큰이 필요 없다(설치 스크립트와 같은 경로·같은 파일)
- 기준 주소: ``https://github.com/<배포 저장소>/releases/download``. ``--base-url`` 로 바꾸면
  ``<기준>/<wheel 이름>/<태그>/…`` 에서 받음(시험·미러용)
- 결과는 stdout JSON, 진행·오류는 stderr. 종료 코드 0 성공, 1 실패, 2 사용법 오류
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from dist_deps import PLATFORMS, DistDep, dist_deps  # noqa: E402

TIMEOUT = 60
ROOT = Path(__file__).resolve().parent.parent


def release_url(dep: DistDep, base_url: str | None) -> str:
    """의존 하나의 Release 파일 기준 주소(뒤에 /<파일> 을 붙임)."""
    if base_url:
        return f"{base_url.rstrip('/')}/{dep.wheel}/{dep.tag}"
    return f"https://github.com/{dep.dist_repo}/releases/download/{dep.tag}"


def pick_sum(sums_text: str, pattern: str) -> tuple[str, str]:
    """SHA256SUMS(`<해시>  <파일>`, 파일 앞 `*` 허용)에서 패턴에 맞는 유일한 줄의 (해시, 파일)."""
    hits: list[tuple[str, str]] = []
    for line in sums_text.splitlines():
        parts = line.strip().split(maxsplit=1)
        if len(parts) != 2:
            continue
        digest, name = parts[0].lower(), parts[1].lstrip("*")
        if "/" in name or not fnmatch.fnmatch(name, pattern):
            continue
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError(f"SHA256SUMS 형식 오류: {name} 해시가 64자리 16진수 아님")
        hits.append((digest, name))
    if len(hits) != 1:
        raise LookupError(f"SHA256SUMS 에서 {pattern} 에 맞는 줄 {len(hits)}개(정확히 1개 필요)")
    return hits[0]


def _get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=TIMEOUT) as resp:
        return resp.read()


def fetch(dep: DistDep, platform: str, out_dir: Path, base_url: str | None = None) -> Path:
    """의존 wheel 하나를 받아 sha256 대조 뒤 out_dir 에 두고 경로 반환."""
    base = release_url(dep, base_url)
    sums = _get(f"{base}/SHA256SUMS").decode("utf-8")
    want, name = pick_sum(sums, dep.pattern(platform))
    data = _get(f"{base}/{name}")
    got = hashlib.sha256(data).hexdigest()
    if got != want:
        raise ValueError(f"sha256 불일치: {name}(기대 {want}, 실제 {got})")
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / name
    tmp = target.with_name(f"{name}.part")
    tmp.write_bytes(data)
    os.replace(tmp, target)
    print(f"sha256 확인: {name}", file=sys.stderr)
    return target


def build_parser() -> argparse.ArgumentParser:
    """명령행 인자 정의."""
    parser = argparse.ArgumentParser(
        description="의존 dist wheel 을 공개 배포 저장소 Release 에서 받기(sha256 대조)",
        epilog=(
            "예: python scripts/fetch_dist_wheels.py --platform linux-arm64 --out /tmp/wheels\n"
            "    python scripts/fetch_dist_wheels.py --print-deps\n"
            "종료 코드: 0 성공, 1 실패, 2 사용법 오류"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--platform",
        choices=PLATFORMS,
        default="linux-x86_64",
        help="linux-x86_64·linux-arm64·windows (linux 는 linux-x86_64 의 별칭)",
    )
    parser.add_argument("--out", type=Path, default=Path("dist/wheels"), help="저장 폴더")
    parser.add_argument("--base-url", help="기준 주소(<기준>/<wheel 이름>/<태그>/…, 시험·미러용)")
    parser.add_argument(
        "--pyproject",
        type=Path,
        default=ROOT / "pyproject.toml",
        help="목록·태그를 읽을 pyproject.toml",
    )
    parser.add_argument("--print-deps", action="store_true", help="의존 목록 JSON 만 출력하고 끝냄")
    return parser


def main(argv: list[str] | None = None) -> int:
    """wheel 받기 실행 후 결과 JSON 출력."""
    args = build_parser().parse_args(argv)
    try:
        deps = dist_deps(args.pyproject.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"의존 목록 읽기 실패: {exc}", file=sys.stderr)
        return 2
    if args.print_deps:
        print(json.dumps([d.to_dict() for d in deps], ensure_ascii=False))
        return 0
    wheels = []
    for dep in deps:
        try:
            path = fetch(dep, args.platform, args.out, args.base_url)
        except (OSError, ValueError, LookupError, UnicodeDecodeError) as exc:
            print(f"{dep.name} wheel 받기 실패({dep.tag}): {exc}", file=sys.stderr)
            return 1
        wheels.append({**dep.to_dict(), "wheel_path": str(path)})
    print(json.dumps({"ok": True, "platform": args.platform, "wheels": wheels}, ensure_ascii=False))
    return 0


def _utf8_streams() -> None:
    """표준 스트림 UTF-8 고정(로캘 기본 인코딩 의존 방지)."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


if __name__ == "__main__":
    _utf8_streams()
    sys.exit(main())
