# 설치·제거 구성도 (C4)

```mermaid
---
title: 설치·제거 구성도 (C4)
---
flowchart LR
  user["<b>운영자</b><br/>[Person]"]
  subgraph net["인터넷 PC [Software System]"]
    maker["<b>download.py</b><br/>[Container: Python]<br/>묶음 생성"]
    zip[("<b>offline zip</b><br/>[Container: zip]<br/>setup·uninstall")]
  end
  dist["<b>dist Release</b><br/>[External System]<br/>wheel·스크립트"]
  uvrel["<b>uv Release</b><br/>[External System]<br/>uv 바이너리"]
  pbs["<b>Python 배포본</b><br/>[External System]<br/>3.15 압축"]
  pypi["<b>PyPI·색인</b><br/>[External System]<br/>제3자 wheel"]
  subgraph off["설치 PC [Software System]"]
    wrap["<b>setup</b><br/>[Container: sh·ps1]<br/>오프라인 설치"]
    inst["<b>install</b><br/>[Container: sh·ps1]<br/>설치·업데이트"]
    unin["<b>uninstall</b><br/>[Container: sh·ps1]<br/>제거"]
    venv["<b>프로그램</b><br/>[Container: uv tool]<br/>독립 가상환경"]
    svc["<b>서비스 등록</b><br/>[Container: OS]<br/>systemd·스케줄러"]
    conf[("<b>config.yaml</b><br/>[Container: YAML]<br/>기본 폴더")]
  end
  user -->|"실행 [--tag --os]"| maker
  maker -->|"받기 [HTTPS·sha256]"| dist
  maker -->|"받기 [HTTPS·sha256]"| uvrel
  maker -->|"받기 [HTTPS]"| pbs
  maker -->|"받기 [uv pip compile]"| pypi
  maker -->|"쓰기"| zip
  user -->|"온라인 설치 [HTTPS]"| inst
  zip -.->|"USB 복사"| wrap
  wrap -->|"UV_* 환경 [파일]"| inst
  inst -->|"설치 [uv tool]"| venv
  inst -->|"첫 설치 때 생성 [init]"| conf
  user -->|"제거"| unin
  unin -->|"1. 해제"| svc
  unin -->|"2. 삭제 [uv tool]"| venv
```

## 설치 확인(CI)

생성되는 앱의 `offline-check.yml` 이 `scripts/offline_check.py` 로 공개 dist Release 미러 → 묶음 → 인터넷 차단 설치를 돌린다
(Linux: `docker --network none`, Windows: 프로그램별 방화벽 차단 + 격리 사용자 폴더). VC++ 런타임 없는 PC 의 안내(종료 3)·표준 사용자 SSH·비관리자 실행은 CI 로 못 보고 검증 VM 으로 확인한다.
