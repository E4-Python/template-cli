# template-cli

e4cli(`E4-Python/cli-base`) 기반 배포용 CLI 프로그램 저장소를 만드는 [copier](https://copier.readthedocs.io/) 템플릿.

생성되는 저장소는 다음을 갖춘다.

- CLI 공통 틀: `-v` 판 출력, 종료 코드(0·1·2·130), 로그 옵션, 질문에 따라 설정 찾기·`init`·service/background·`--health-check`
- 배포: Cython wheel(Windows·manylinux) 개발판 자동·정식판 수동 릴리스, 공개 배포 저장소(`<이름>-dist`) 복사, 설치 스크립트
  (`install.sh`·`install.ps1`, SHA256SUMS 대조), 선택으로 컨테이너 이미지(GHCR)
- 저장소 규칙: main 직접 push 차단 hook, PR 제목 검사, 개발판 정리, AGENTS.md

## 사용

```bash
uvx copier copy gh:E4-Python/template-cli my-app      # 질문에 답해 생성
cd my-app && uvx copier update                         # 템플릿 새 태그 받기
```

생성 뒤 할 일은 생성된 README 의 "새 저장소 체크리스트" 에 있다(git init·`uv lock`·secret·배포 저장소).

## 질문

| 질문 | 기본값 | 뜻 |
|---|---|---|
| `app_name` | | 명령·배포 이름(소문자·숫자·하이픈) |
| `package_name` | `app_name` 의 `-` → `_` | import 패키지 이름 |
| `description` | | 한 줄 설명 |
| `dist_repo` | `E4-Python/<app_name>-dist` | 공개 배포 저장소 |
| `has_config` | `true` | 설정 파일(`--config`·설정 찾기·`init`·`config.example.yaml`) |
| `has_service` | `false` | 계속 도는 프로그램(service·background·`--health-check`). `has_config` 필요 |
| `has_docker` | `false` | 컨테이너 이미지(`Dockerfile`·이미지 검증·GHCR 워크플로) |
| `dist_deps` | e4cli `v0.1.0` | 의존 dist wheel 목록(`name`·`repo`·`tag`), e4cli 필수 |

`dist_deps` 는 비공개 소스 저장소의 git 태그 의존이다. 정식판 wheel 은 공개 `<repo>-dist` 에 같은 태그로 있어야 한다.

## 앱 고유 구간

템플릿 파일 안의 `# --- 앱 고유: <설명> ---` … `# --- 앱 고유 끝 ---` 구간만 앱에서 고친다. 그 밖을 고치면 `copier update` 가
충돌한다. 앱마다 달라야 하는 것이 구간 밖에 있으면 이 템플릿에 구간을 먼저 추가한다.

## 검사

```bash
git config core.hooksPath .githooks
scripts/check_generated.sh                 # 조합 4개 전부(minimal·config·service·docker)
scripts/check_generated.sh docker          # 하나만
```

조합마다 생성 → 셸 문법(`bash -n`·shellcheck)·워크플로 YAML·남은 템플릿 문법 검사 → 공개 `E4-Python/cli-base-dist` 의 e4cli
wheel(SHA256SUMS 대조, Python 3.15) 설치 → `ruff check`·`ruff format --check`·`pytest` 를 돌린다. 토큰을 쓰지 않는다.
CI(`.github/workflows/ci.yml`)도 같은 스크립트를 조합별 job 으로 돌린다.

## 판

git 태그 `vX.Y.Z` 다. `copier update` 는 태그 기준으로 받으므로 병합 뒤 main 에 태그를 단다.
