# 오프라인 설치 묶음 구성도 (C4)

```mermaid
---
title: 오프라인 설치 묶음 구성도 (C4)
---
flowchart LR
  user["<b>운영자</b><br/>[Person]"]
  subgraph net["인터넷 PC [Software System]"]
    maker["<b>download.py</b><br/>[Container: Python]<br/>묶음 생성"]
    zip[("<b>offline zip</b><br/>[Container: zip]<br/>플랫폼별 묶음(setup·uninstall·files/)")]
  end
  dist["<b>dist Release</b><br/>[External System]<br/>wheel·install"]
  uvrel["<b>uv Release</b><br/>[External System]<br/>uv 바이너리"]
  pbs["<b>Python 배포본</b><br/>[External System]<br/>3.15 압축"]
  pypi["<b>PyPI·색인</b><br/>[External System]<br/>제3자 wheel"]
  subgraph off["오프라인 PC [Software System]"]
    wrap["<b>setup</b><br/>[Container: sh·ps1]<br/>환경 설정"]
    inst["<b>files/install.*</b><br/>[Container: sh·ps1]<br/>uv tool install"]
  end
  user -->|"실행 [--tag --os all·linux-x86_64·linux-arm64·windows]"| maker
  maker -->|"받기 [HTTPS·sha256]"| dist
  maker -->|"받기 [HTTPS·sha256]"| uvrel
  maker -->|"받기 [HTTPS]"| pbs
  maker -->|"uv pip compile·받기"| pypi
  maker -->|"쓰기 [플랫폼마다 zip]"| zip
  zip -.->|"USB 복사"| wrap
  wrap -->|"UV_* 환경 [files/]"| inst
```

## 설치 확인(CI)

생성되는 앱의 `offline-check.yml` 이 `scripts/offline_check.py` 로 공개 dist Release 미러 → 묶음 → 인터넷 차단 설치를 돌린다
(Linux: `docker --network none`, Windows: 프로그램별 방화벽 차단 + 격리 사용자 폴더). VC++ 런타임 없는 PC 의 안내(종료 3)·표준 사용자 SSH·비관리자 실행은 CI 로 못 보고 검증 VM 으로 확인한다.
