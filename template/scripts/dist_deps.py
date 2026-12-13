"""의존 dist wheel 목록: pyproject ``[tool.uv.sources]`` 의 git 태그 고정 의존(비공개 소스 저장소).

- 소스 저장소 ``<조직>/<이름>`` 의 정식판 wheel 은 공개 배포 저장소 ``<조직>/<이름>-dist`` 에
  같은 태그로 있다(E4-Actions ``dist_repo`` 규칙). 그래서 목록은 pyproject 한 곳에서 계산한다
- 설치 스크립트(install.sh·install.ps1)에는 같은 목록이 적혀 있고 태그 자리표시
  ``__TAG_<의존 이름>__`` 를 ``fill_install_tags.py`` 가 채운다.
- 표준 라이브러리만 쓴다(이미지 빌드·CI 공용)
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass

GITHUB_RE = re.compile(r"https://github\.com/(?P<repo>[\w.-]+/[\w.-]+?)(?:\.git)?/?")
# 플랫폼: linux-x86_64·linux-arm64·windows. ``linux`` 는 linux-x86_64 의 별칭
PLATFORM_SUFFIXES = {
    "linux-x86_64": "-*-cp315-cp315-*manylinux*x86_64*.whl",
    "linux-arm64": "-*-cp315-cp315-*manylinux*aarch64*.whl",
    "windows": "-*-cp315-cp315-win_amd64.whl",
}
PLATFORM_ALIASES = {"linux": "linux-x86_64"}
PLATFORMS = (*PLATFORM_SUFFIXES, *PLATFORM_ALIASES)


@dataclass(frozen=True)
class DistDep:
    """의존 하나: 이름·wheel 파일 이름 앞부분·소스/배포 저장소·고정 태그."""

    name: str  # pyproject 의존 이름(예 rtsp-endpoint)
    wheel: str  # wheel 파일 이름 앞부분(예 rtsp_endpoint)
    repo: str  # 비공개 소스 저장소(예 E4-Python/rtsp-endpoint)
    dist_repo: str  # 공개 배포 저장소(예 E4-Python/rtsp-endpoint-dist)
    tag: str  # 고정 태그(예 v0.1.1)

    @property
    def placeholder(self) -> str:
        """설치 스크립트의 태그 자리표시."""
        return f"__TAG_{self.name}__"

    def pattern(self, platform: str) -> str:
        """플랫폼 wheel 파일 이름 패턴(fnmatch)."""
        return f"{self.wheel}{PLATFORM_SUFFIXES[PLATFORM_ALIASES.get(platform, platform)]}"

    def to_dict(self) -> dict[str, str]:
        """JSON 출력용 사전."""
        return {
            "name": self.name,
            "wheel": self.wheel,
            "repo": self.repo,
            "dist_repo": self.dist_repo,
            "tag": self.tag,
        }


def dist_deps(pyproject_text: str) -> list[DistDep]:
    """pyproject 본문에서 git 태그 고정 의존 목록(적힌 순서). 태그 없는 git 의존은 ValueError."""
    data = tomllib.loads(pyproject_text)
    sources = data.get("tool", {}).get("uv", {}).get("sources", {})
    deps: list[DistDep] = []
    for name, source in sources.items():
        if not isinstance(source, dict) or "git" not in source:
            continue
        match = GITHUB_RE.fullmatch(str(source["git"]))
        tag = source.get("tag")
        if match is None or not isinstance(tag, str) or not tag.startswith("v"):
            raise ValueError(
                f"pyproject.toml {name} 읽기 실패: "
                "[tool.uv.sources] 에 github 주소와 tag(vX.Y.Z) 필요"
            )
        repo = match.group("repo")
        deps.append(
            DistDep(
                name=name,
                wheel=re.sub(r"[-_.]+", "_", name).lower(),
                repo=repo,
                dist_repo=f"{repo}-dist",
                tag=tag,
            )
        )
    return deps
