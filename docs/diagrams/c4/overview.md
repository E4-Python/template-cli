# E4-Python CI 러너 배정 구성도 (C4)

```mermaid
---
title: E4-Python CI 러너 배정 구성도 (C4)
---
flowchart LR
  gh["<b>GitHub Actions</b><br/>[External System]<br/>비공개 저장소 CI"]
  hosted["<b>GitHub 호스트 러너</b><br/>[External System]<br/>*-latest"]
  var[("<b>저장소 변수</b><br/>[Container: GitHub]<br/>RUNNER_LIGHT")]

  subgraph tmpl["template-cli·소비 저장소 [Software System]"]
    front["<b>앞단 job</b><br/>[Container: YAML]<br/>runner·version"]
    build["<b>빌드·시험 job</b><br/>[Container: YAML]<br/>역할 map 사용"]
  end

  subgraph hub["허브 클러스터 [Software System]"]
    status["<b>arc-status</b><br/>[Container: Python]<br/>역할→라벨"]
    arc["<b>ARC 러너</b><br/>[Container: k8s]<br/>arc-linux-xs·low"]
  end

  winvm["<b>Windows VM 러너</b><br/>[Container: VM 210]<br/>win-vm"]

  gh -->|"job 배정"| front
  var -.->|"값 있으면 [label]"| front
  front -->|"runs-on [arc-linux-xs]"| arc
  front -.->|"변수 없을 때"| hosted
  front -->|"역할 조회 [HTTPS]"| status
  status -->|"map [JSON]"| build
  build -->|"linux"| arc
  build -->|"windows"| winvm
  build -.->|"VM 불가 시"| hosted
```
