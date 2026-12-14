# E4-Python CI 러너 배정 구성도 (C4)

```mermaid
---
title: E4-Python CI 러너 배정 구성도 (C4)
---
flowchart LR
  gh["<b>GitHub Actions</b><br/>[External System]<br/>비공개 저장소 CI"]
  var[("<b>저장소 변수</b><br/>[Container: GitHub]<br/>RUNNER_LIGHT(필수)")]

  subgraph app["프로그램 저장소 [Software System]"]
    caller["<b>호출 파일</b><br/>[Container: YAML]<br/>시작 조건·권한"]
  end

  subgraph shared["E4-Actions/workflows v1 [Software System]"]
    front["<b>앞단 job</b><br/>[Container: YAML]<br/>runner·version"]
    build["<b>빌드·시험 job</b><br/>[Container: YAML]<br/>역할 map 사용"]
  end

  subgraph hub["자체 호스팅 러너 클러스터 [Software System]"]
    status["<b>arc-status</b><br/>[Container: Python]<br/>역할→라벨"]
    arc["<b>ARC 러너</b><br/>[Container: k8s]<br/>arc-linux-xs·low"]
  end

  winvm["<b>Windows 러너</b><br/>[Container: VM]<br/>Windows 빌드 VM"]

  gh -->|"이벤트"| caller
  caller -->|"uses"| front
  var -.->|"라벨 [필수]"| front
  front -->|"runs-on [arc-linux-xs]"| arc
  front -->|"역할 조회 [HTTPS]"| status
  status -->|"map [JSON]"| build
  build -->|"linux"| arc
  build -->|"windows"| winvm
```
