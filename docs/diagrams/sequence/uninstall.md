# 프로그램 제거 흐름

```mermaid
---
title: 프로그램 제거 흐름
---
sequenceDiagram
  actor U as 운영자
  participant X as uninstall
  participant S as 서비스 관리자
  participant P as 실행 중 프로그램
  participant V as uv tool
  U->>X: 실행
  X->>S: 등록된 서비스 조회
  alt 조회·해제 권한 없음
    X-->>U: 종료 1, 프로그램 유지
  else 해제 가능
    X->>S: 모든 이름 등록 해제
    X->>P: 정상 종료 요청
    X->>V: 프로그램 삭제
    X-->>U: 남긴 폴더 경로
  end
```
