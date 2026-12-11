# 오프라인 설치 묶음 구성도 (C4)

```mermaid
---
title: 오프라인 설치 묶음 구성도 (C4)
---
flowchart LR
  user["<b>운영자</b><br/>[Person]"]
  subgraph net["인터넷 PC [Software System]"]
    maker["<b>download.py</b><br/>[Container: Python]<br/>묶음 생성"]
    zip[("<b>offline zip</b><br/>[Container: zip]<br/>OS별 묶음")]
  end
  dist["<b>dist Release</b><br/>[External System]<br/>wheel·install"]
  uvrel["<b>uv Release</b><br/>[External System]<br/>uv 바이너리"]
  pbs["<b>Python 배포본</b><br/>[External System]<br/>3.15 압축"]
  pypi["<b>PyPI·색인</b><br/>[External System]<br/>제3자 wheel"]
  subgraph off["오프라인 PC [Software System]"]
    wrap["<b>install-offline</b><br/>[Container: sh·ps1]<br/>환경 설정"]
    inst["<b>install.sh·ps1</b><br/>[Container: 기존]<br/>uv tool install"]
  end
  user -->|"실행 [--tag --os]"| maker
  maker -->|"받기 [HTTPS·sha256]"| dist
  maker -->|"받기 [HTTPS·sha256]"| uvrel
  maker -->|"받기 [HTTPS]"| pbs
  maker -->|"uv pip compile·받기"| pypi
  maker -->|"쓰기"| zip
  zip -.->|"USB 복사"| wrap
  wrap -->|"UV_* 환경 [파일]"| inst
```
